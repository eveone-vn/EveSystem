"""Số liệu của báo cáo tháng. Trang xem, PDF, Excel cùng lấy từ đây nên luôn khớp nhau.

Việc thuộc tháng nào thì tính theo ngày làm, chưa làm thì theo hạn, giống bộ lọc ở Sổ việc.
"""

from dataclasses import dataclass, field
from datetime import date
from functools import cached_property
from urllib.parse import urlencode

from django.db.models import Count, F, Max, Min
from django.urls import reverse
from django.utils import timezone

from expiry.items import due_soon
from inventory.models import Device, Site
from work.models import Task
from work.views import period_range

MOST_REPAIRED = 10
MAX_MONTHS = 60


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

    def __post_init__(self):
        self.start, self.end = period_range("thang", self.month)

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

    @cached_property
    def expiring(self):
        """Tính tới hôm nay, không tính tới cuối tháng báo cáo."""
        found = due_soon(self.today)
        return [item for item in found if item.site == self.site] if self.site else found
