"""Trạng thái backup.

Container backup ghi trạng thái ra một ổ chung mà ứng dụng chỉ được đọc. Chiều ngược lại,
ứng dụng chỉ đặt được một file yêu cầu, không chạm được vào kho backup.
"""

import json
from dataclasses import dataclass
from datetime import datetime, timedelta

from django.conf import settings
from django.utils import timezone

from audit.models import AuditEvent

TRIAL = "Thử khôi phục thành công"
LATE = timedelta(days=2)
STUCK = timedelta(hours=6)
ERRORS = {
    "khong-mo-duoc-kho": (
        "Không mở được kho backup. Kiểm tra ổ đĩa chứa backup còn kết nối không, "
        "đã chạy lệnh tạo kho chưa."
    ),
    "backup-loi": "Lần backup gần nhất bị lỗi. Xem bằng lệnh: docker compose logs backup",
}


@dataclass(frozen=True)
class Status:
    label: str
    level: str
    last: datetime | None = None
    size: int = 0
    problem: str = ""
    waiting: bool = False


def _moment(value):
    if not isinstance(value, int) or value <= 0:
        return None
    return datetime.fromtimestamp(value, tz=timezone.get_current_timezone())


def _request_file():
    return settings.BACKUP_REQUEST_DIR / "backup"


def request_backup():
    _request_file().touch()


def _requested_at():
    try:
        return _moment(int(_request_file().stat().st_mtime))
    except OSError:
        return None


def status(now=None):
    now = now or timezone.now()
    try:
        data = json.loads((settings.BACKUP_STATE_DIR / "backup.json").read_text())
        last, started = _moment(data["last_success"]), _moment(data["last_run"])
    except (OSError, ValueError, KeyError, TypeError):
        return Status("Chưa rõ", "chip-warning", problem="Container backup chưa chạy.")
    size = data.get("size", 0)
    asked = _requested_at()
    if data.get("running") and started and now - started < STUCK:
        return Status("Đang chạy", "chip-primary", last, size, waiting=True)
    if asked and (started is None or asked > started):
        return Status("Đang chờ", "chip-primary", last, size, waiting=True)
    if data.get("error"):
        problem = ERRORS.get(data["error"], ERRORS["backup-loi"])
        return Status("Lỗi", "chip-danger", last, size, problem)
    if last is None:
        return Status("Chưa có", "chip-warning", problem="Chưa có bản backup nào.")
    if now - last > LATE:
        return Status("Đã cũ", "chip-warning", last, size, "Quá 2 ngày chưa backup được.")
    return Status("Thành công", "chip-ok", last, size)


def last_trial():
    return AuditEvent.objects.filter(
        action=AuditEvent.Action.BACKUP, summary__startswith=TRIAL
    ).first()
