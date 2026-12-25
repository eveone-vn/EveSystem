"""Tự gom những gì ca sau cần biết. Kết quả là chữ, số, địa chỉ nên lưu thẳng vào phiếu được."""

from datetime import timedelta

from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from alerts.models import Incident
from backups.models import BackupJob
from changes.models import Change
from configs.models import ConfigRun
from journal.models import Entry
from monitor.templatetags.so_lieu import khoang
from work.models import Task

SHOWN = 10
# Chưa có ca nào trước đó thì gom trong 24 giờ, để quá lâu mới giao thì cũng chỉ 7 ngày.
FIRST = timedelta(hours=24)
LONGEST = timedelta(days=7)


def start_of(duty, now):
    """Ca đang giao bắt đầu từ lúc nào."""
    return max(duty.received_at, now - LONGEST) if duty else now - FIRST


def _at(moment):
    return f"{timezone.localtime(moment):%H:%M %d/%m}"


def _row(text, note, url, level=""):
    return {"text": text, "note": note, "url": url, "level": level}


def _part(icon, title, rows, total, empty="", admin=False):
    return {
        "icon": icon,
        "title": title,
        "rows": rows,
        "total": total,
        "more": total - len(rows),
        "empty": empty,
        "admin": admin,
    }


def _open_incidents(began_at, now):
    rows = list(Incident.objects.open().urgent_first().select_related("site", "acked_by"))
    return _part(
        "incident",
        "Sự cố đang mở",
        [
            _row(
                row.title,
                ", ".join(
                    filter(
                        None,
                        [
                            row.site.name if row.site else "",
                            f"đã {khoang(row.lasted)}",
                            f"{row.acked_by.username} đã nhận" if row.acked_by else "chưa ai nhận",
                        ],
                    )
                ),
                row.get_absolute_url(),
                row.level,
            )
            for row in rows[:SHOWN]
        ],
        len(rows),
        "Không còn sự cố nào.",
    )


def _ended_incidents(began_at, now):
    found = Incident.objects.filter(ended_at__gte=began_at, ended_at__lte=now)
    return _part(
        "check",
        "Sự cố đã hết trong ca",
        [
            _row(
                row.title,
                f"kéo dài {khoang(row.lasted)}, hết lúc {_at(row.ended_at)}",
                row.get_absolute_url(),
            )
            for row in found.order_by("-ended_at")[:SHOWN]
        ],
        found.count(),
    )


def _tasks(began_at, now):
    today = timezone.localdate(now)
    found = Task.objects.filter(closed_at=None).filter(Q(due_on__lte=today) | Q(is_started=True))
    return _part(
        "work",
        "Việc còn dở",
        [
            _row(
                row.title,
                f"{row.assignee.username} làm, hạn {row.due_on:%d/%m}",
                row.get_absolute_url(),
                "warning" if row.due_on < today else "",
            )
            for row in found.select_related("assignee").order_by("due_on", "id")[:SHOWN]
        ],
        found.count(),
        "Không còn việc nào tới hạn.",
    )


def _server_backups(began_at, now):
    jobs = BackupJob.objects.watched().select_related("source")
    bad = [row for row in jobs if not row.is_ok or row.is_late(now)]
    return _part(
        "backupsrv",
        "Backup máy chủ cần xem lại",
        [
            _row(
                row.name,
                f"{row.get_last_state_display()}, báo lần cuối {_at(row.last_at)}",
                row.get_absolute_url(),
                "warning" if row.is_ok else "danger",
            )
            for row in bad[:SHOWN]
        ],
        len(bad),
        "Mọi job đều đạt.",
    )


def _changes(began_at, now):
    found = Change.objects.state("dang-mo")
    return _part(
        "change",
        "Phiếu thay đổi đang mở",
        [
            _row(str(row), f"{row.state[1]}, {row.performer.username} làm", row.get_absolute_url())
            for row in found.select_related("performer").order_by("plan_start")[:SHOWN]
        ],
        found.count(),
        admin=True,
    )


def _edits(began_at, now):
    found = Entry.objects.filter(ended_at__gte=began_at, ended_at__lte=now)
    return _part(
        "history",
        "Cấu hình đã đổi trong ca",
        [
            _row(
                row.device.name,
                f"{row.what}, {_at(row.ended_at)}" + ("" if row.reason else ", chưa ghi lý do"),
                row.get_absolute_url(),
                "" if row.reason else "warning",
            )
            for row in found.select_related("device")[:SHOWN]
        ],
        found.count(),
        admin=True,
    )


def _device_backups(began_at, now):
    """Thiết bị có lần đọc cấu hình gần nhất trong ca bị lỗi."""
    last = (
        ConfigRun.objects.filter(what=ConfigRun.What.CONFIG, done_at__gte=began_at)
        .order_by("device_id", "-asked_at")
        .distinct("device_id")
        .select_related("device")
    )
    bad = [row for row in last if row.result == ConfigRun.Result.ERROR]
    return _part(
        "backupnet",
        "Backup cấu hình bị lỗi trong ca",
        [
            _row(row.device.name, row.error, reverse("backup-tb", args=[row.device_id]), "danger")
            for row in bad[:SHOWN]
        ],
        len(bad),
        admin=True,
    )


PARTS = (
    _open_incidents,
    _tasks,
    _server_backups,
    _device_backups,
    _changes,
    _edits,
    _ended_incidents,
)


def build(began_at, now=None):
    """Phần không có gì thì bỏ, trừ ba phần chính vẫn ghi rõ là không có."""
    now = now or timezone.now()
    parts = [part(began_at, now) for part in PARTS]
    return [part for part in parts if part["total"] or part["empty"]]
