"""Tin sáng: cảnh báo ngoài giờ, việc hôm nay, mục sắp hết hạn."""

from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from backups.models import BackupResult
from core.models import JobRun
from expiry.items import due_soon
from reports.mail import due_report
from stock.models import Item
from work.models import Task

from .models import TOLD_ONCE, Incident, Message
from .words import clock, link

JOB = "tin-sang"
# Bật máy trễ hơn thì bỏ tin sáng, cảnh báo giữ lại được gửi như tin thường.
LATE = timedelta(hours=3)
SHOWN = 5
SOON = 30
DAYS = ["Hai", "Ba", "Tư", "Năm", "Sáu", "Bảy"]


def is_due(quiet):
    opened = quiet.hours.opened_at(quiet.now)
    if not (quiet.setup.is_morning_on and opened and quiet.now < opened + LATE):
        return False
    if not quiet.setup.ready_channels():
        return False
    last = JobRun.objects.filter(name=JOB).values_list("last_success_at", flat=True).first()
    return not last or timezone.localdate(last) != timezone.localdate(quiet.now)


def _list(title, lines, total=None):
    total = len(lines) if total is None else total
    if not total:
        return [f"{title}: không có"]
    more = [f"- còn {total - SHOWN} mục nữa"] if total > SHOWN else []
    return [f"{title}: {total}", *(f"- {line}" for line in lines[:SHOWN]), *more]


def _incident(row, now):
    state = f"đã hết lúc {clock(row.ended_at, now)}" if row.ended_at else "đang mở"
    return f"{row.title}, từ {clock(row.started_at, now)}, {state}"


def _backups(now):
    """Kết quả cuối của từng job trong 24 giờ qua."""
    rows = BackupResult.objects.filter(
        at__gt=now - timedelta(days=1), job__is_watched=True
    ).order_by("at", "pk")
    last = {row.job_id: row.state for row in rows}
    if not last:
        return []
    good = sum(state == BackupResult.State.OK for state in last.values())
    bad = f", {len(last) - good} chưa đạt" if good < len(last) else ""
    return [f"Backup 24 giờ qua: {good} job đạt{bad}"]


def _report_line(now):
    """Tin sáng đầu tiên của tháng nhắc gửi báo cáo tháng trước."""
    last = JobRun.objects.filter(name=JOB).values_list("last_success_at", flat=True).first()
    if last and timezone.localdate(last).replace(day=1) == timezone.localdate(now).replace(day=1):
        return []
    if not (month := due_report(timezone.localdate(now))):
        return []
    url = link(f"{reverse('bao-cao')}?thang={month:%Y-%m}")
    return [f"Báo cáo tháng {month:%m/%Y} chưa gửi, viết nhận xét rồi bấm Gửi: {url}"]


def compose(held, now):
    today = timezone.localdate(now)
    day = "Chủ nhật" if today.weekday() == 6 else f"thứ {DAYS[today.weekday()]}"
    subject = f"Tin sáng {day}, {today:%d/%m/%Y}"
    lines = [subject, *_list("Cảnh báo ngoài giờ", [_incident(row, now) for row in held])]
    before = Incident.objects.open().filter(acked_at=None).exclude(kind__in=TOLD_ONCE)
    before = before.exclude(pk__in=[row.pk for row in held])
    if waiting := before.count():
        lines.append(f"Sự cố trước đó chưa ai nhận: {waiting}")
    lines += _backups(now)
    due = Task.objects.filter(closed_at=None, due_on=today)
    lines += _list("Việc hôm nay", list(due.values_list("title", flat=True)[:SHOWN]), due.count())
    if late := Task.objects.state("qua-han", today).count():
        lines.append(f"Việc quá hạn: {late}")
    soon = [item for item in due_soon(today) if 0 <= item.left <= SOON]
    names = [f"{item.name}, {item.text[0].lower()}{item.text[1:]}" for item in soon]
    lines += _list("Sắp hết hạn trong 30 ngày", names)
    low = [f"{item.name}, còn {item.stock} {item.unit.lower()}" for item in Item.objects.low()]
    if low:
        lines += _list("Vật tư sắp hết", low)
    lines += _report_line(now)
    lines.append(f"Mở EveSystem: {link(reverse('hom-nay'))}")
    return subject, "\n".join(lines)


def build(quiet):
    """Trả về tin sáng kèm các sự cố nằm trong đó."""
    now = quiet.now
    held = [
        row
        for row in Incident.objects.filter(is_held=True).order_by("started_at")
        if not row.is_critical and not quiet.maintenance_of(row)
    ]
    subject, text = compose(held, now)
    message = Message.objects.create(
        kind=Message.Kind.MORNING, due_at=now, released_at=now, subject=subject, text=text
    )
    message.incidents.set(held)
    JobRun.objects.update_or_create(name=JOB, defaults={"last_run_at": now, "last_success_at": now})
    return message, held
