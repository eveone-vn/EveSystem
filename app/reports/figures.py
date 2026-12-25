"""Số liệu của báo cáo tháng. Trang xem, PDF, Excel cùng lấy từ đây nên luôn khớp nhau.

Việc thuộc tháng nào thì tính theo ngày làm, chưa làm thì theo hạn, giống bộ lọc ở Sổ việc.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from functools import cached_property
from urllib.parse import urlencode

from django.db.models import Count, F, Max, Min, Q
from django.urls import reverse
from django.utils import timezone

from alerts.models import Incident, Kind, Level
from backups.models import BackupResult
from expiry.items import due_soon
from inventory.models import Device, Site
from work.models import Task
from work.views import period_range

from . import briefs
from .models import IncidentBrief

MOST_REPAIRED = 10
MAX_MONTHS = 60
LOST = (Kind.ALL, Kind.SITE, Kind.LOST)


def month_name(month):
    return f"tháng {month:%m/%Y}"


def months(today):
    """Các tháng chọn được: từ việc đầu tiên tới tháng này, mới nhất đứng trước."""
    first = Task.objects.with_day().aggregate(first=Min("day"))["first"] or today
    found, month = [], today.replace(day=1)
    while len(found) < MAX_MONTHS and (month >= first.replace(day=1) or len(found) < 2):
        found.append(month)
        month = month.replace(
            year=month.year - (month.month == 1), month=(month.month - 2) % 12 + 1
        )
    return found


@dataclass
class Report:
    month: date
    site: Site | None = None
    today: date = field(default_factory=timezone.localdate)
    # Báo cáo ngày, tuần của Trợ lý Eve tính bằng cùng công thức với báo cáo tháng.
    period: str = "thang"

    def __post_init__(self):
        self.start, self.end = period_range(self.period, self.month)

    @property
    def title(self):
        return f"Báo cáo {month_name(self.month)}"

    @property
    def place(self):
        return self.site.name if self.site else "Tất cả địa điểm"

    @property
    def is_running(self):
        return self.start <= self.today <= self.end

    @property
    def tasks(self):
        found = Task.objects.with_day().kept().filter(day__range=(self.start, self.end))
        return found.filter(site=self.site) if self.site else found

    def work_url(self, **extra):
        """Địa chỉ Sổ việc với cùng bộ lọc, để đối chiếu từng con số."""
        query = {"thoi-gian": "tu-chon", "tu": self.start, "den": self.end}
        if self.site:
            query["dia-diem"] = self.site.pk
        return f"{reverse('viec-danh-sach')}?{urlencode(query | extra)}"

    @cached_property
    def total(self):
        return self.tasks.count()

    @cached_property
    def closed(self):
        return self.tasks.state("da-chot").count()

    @cached_property
    def overdue(self):
        return self.tasks.state("qua-han", self.today).count()

    @cached_property
    def closed_late(self):
        return self.tasks.state("da-chot").filter(worked_on__gt=F("due_on")).count()

    @cached_property
    def kinds(self):
        counted = self.tasks.values_list("kind").annotate(count=Count("pk")).order_by()
        counts = dict(counted)
        rows = [
            {"name": label, "count": counts.get(kind, 0), "url": self.work_url(loai=kind)}
            for kind, label in Task.Kind.choices
        ]
        return sorted(rows, key=lambda row: -row["count"])

    @property
    def largest_kind(self):
        return max(1, self.kinds[0]["count"])

    @cached_property
    def overdue_tasks(self):
        rows = self.tasks.state("qua-han", self.today).select_related("device", "site")
        return list(rows.order_by("due_on", "pk"))

    @cached_property
    def repaired(self):
        """Thiết bị phải sửa nhiều nhất trong tháng."""
        rows = list(
            self.tasks.filter(kind=Task.Kind.REPAIR, device__isnull=False)
            .values("device")
            .annotate(count=Count("pk"), last=Max("day"))
            .order_by("-count", "-last", "device")[:MOST_REPAIRED]
        )
        devices = Device.objects.select_related("site").in_bulk([row["device"] for row in rows])
        for row in rows:
            row["url"] = self.work_url(**{"loai": Task.Kind.REPAIR, "thiet-bi": row["device"]})
            row["device"] = devices[row["device"]]
        return rows

    # Sự cố, gián đoạn, backup

    @cached_property
    def hours(self):
        """Từ đầu tháng tới hết tháng, hoặc tới lúc này nếu tháng chưa hết."""
        first, last = (
            timezone.make_aware(datetime.combine(day, time()))
            for day in (self.start, self.end + timedelta(days=1))
        )
        return first, max(first, min(last, timezone.now()))

    @cached_property
    def incidents(self):
        """Sự cố còn mở lúc nào đó trong tháng, nặng trước, lâu trước. Bỏ qua giờ bảo trì."""
        start, end = self.hours
        found = (
            Incident.objects.filter(started_at__lt=end)
            .filter(Q(ended_at=None) | Q(ended_at__gt=start))
            .exclude(maintenance__isnull=False, alerted_at=None)
            .exclude(kind=Kind.NO_DATA)
            .select_related("site")
        )
        if self.site:
            # Mất kết nối mọi địa điểm thì địa điểm nào cũng bị.
            found = found.filter(Q(site=self.site) | Q(kind=Kind.ALL))
        rows = list(found)
        for row in rows:
            row.inside = min(row.ended_at or end, end) - max(row.started_at, start)
        return sorted(rows, key=lambda row: (row.level != Level.CRITICAL, -row.inside))

    @cached_property
    def briefs(self):
        """Bản tóm tắt được đưa vào báo cáo, theo thứ tự xảy ra."""
        found = IncidentBrief.objects.filter(incident__in=self.incidents, in_monthly=True)
        found = found.select_related("incident__site", "author")
        return list(found.order_by("incident__started_at", "pk"))

    @cached_property
    def unwritten(self):
        """Sự cố Khẩn cấp đã hết mà chưa có bản tóm tắt."""
        return briefs.missing(self.incidents)

    @cached_property
    def outage(self):
        """Số giây có ít nhất một thiết bị chính mất kết nối. Hai thiết bị cùng lúc chỉ tính một."""
        start, end = self.hours
        lost = [row for row in self.incidents if row.kind in LOST and row.is_critical]
        total, reached = timedelta(0), start
        for row in sorted(lost, key=lambda row: row.started_at):
            stop = min(row.ended_at or end, end)
            if stop > reached:
                total += stop - max(row.started_at, reached)
                reached = stop
        return total.total_seconds()

    @cached_property
    def backups(self):
        """Từng job: số lần chạy, số lần đạt, lần đạt cuối cùng trong tháng."""
        start, end = self.hours
        found = BackupResult.objects.filter(at__gte=start, at__lt=end, job__isnull=False)
        if self.site:
            found = found.filter(source__device__site=self.site)
        jobs = defaultdict(lambda: {"total": 0, "good": 0, "last": None})
        for result in found.order_by("at", "pk").select_related("job__source__device"):
            row = jobs[result.job]
            row["total"] += 1
            if result.state == BackupResult.State.OK:
                row["good"] += 1
                row["last"] = result.at
        rows = [{"job": job, "place": job.source.device.name, **row} for job, row in jobs.items()]
        return sorted(rows, key=lambda row: (row["good"] / row["total"], row["job"].name))

    @property
    def backup_percent(self):
        """Làm tròn xuống để 99,6% không thành 100%. None là chưa có kết quả nào."""
        total = sum(row["total"] for row in self.backups)
        return 100 * sum(row["good"] for row in self.backups) // total if total else None

    @cached_property
    def expiring(self):
        """Tính tới hôm nay, không tính tới cuối tháng báo cáo."""
        found = due_soon(self.today)
        return [item for item in found if item.site == self.site] if self.site else found
