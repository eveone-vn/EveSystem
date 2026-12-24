"""Luật của từng bước trong phiếu thay đổi."""

from dataclasses import dataclass

from django.db import transaction
from django.utils import timezone

from configs import runner
from configs.models import ConfigCopy, ConfigRun

from .models import Change


class NotReady(Exception):
    """Nội dung hiện thẳng cho người dùng."""


@dataclass(frozen=True)
class Check:
    name: str
    text: str
    is_ok: bool


def last_backups(change, since):
    """Bản sao lưu cấu hình mới nhất của từng thiết bị, lấy từ mốc since trở đi."""
    found = {}
    devices = change.devices.all()
    for copy in ConfigCopy.objects.filter(device__in=devices, taken_at__gte=since):
        found.setdefault(copy.device_id, copy.taken_at)
    runs = ConfigRun.objects.filter(
        device__in=devices, what=ConfigRun.What.CONFIG, done_at__gte=since, copy__isnull=False
    )
    for run in runs:
        found[run.device_id] = max(found.get(run.device_id, run.done_at), run.done_at)
    return found


def _backup_check(change, since):
    found, devices = last_backups(change, since), list(change.devices.all())
    lack = [device.name for device in devices if device.pk not in found]
    name = "Bản sao lưu cấu hình"
    if change.backup_note:
        return Check(name, change.backup_note, True)
    if lack:
        return Check(name, f"Chưa có của {', '.join(lack)}", False)
    times = [
        f"{device.name} lúc {timezone.localtime(found[device.pk]):%H:%M %d/%m}"
        for device in devices
    ]
    return Check(name, ", ".join(times), bool(devices))


def checks(change, now=None):
    """Bốn mục phải đủ. Đã duyệt thì bản sao lưu còn phải mới trong vòng 24 giờ."""
    now, since = now or timezone.now(), change.created_at
    if change.approved_at and not change.started_at:
        since = max(since, now - Change.BACKUP_FRESH)
    typed = [
        ("Cách quay về như cũ", change.rollback),
        ("Đã báo người bị ảnh hưởng", change.notified),
        ("Đường vào dự phòng khi mất kết nối", change.way_in),
    ]
    return [
        _backup_check(change, since),
        *(Check(name, text or "Chưa ghi", bool(text)) for name, text in typed),
    ]


def ask_backup(change, why, user):
    """Nhờ doc-cau-hinh lấy cấu hình các thiết bị đã khai báo tài khoản đọc."""
    return [
        runner.ask(account.device, why, user=user, change=change) for account in readable(change)
    ]


def readable(change):
    return runner.accounts().filter(device__in=change.devices.all())


def _lack(change, now):
    return [check.name for check in checks(change, now) if not check.is_ok]


@transaction.atomic
def move(change_pk, action, user, **data):
    """Chuyển bước. Khoá dòng để bấm hai lần liền không chạy hai lần."""
    change = Change.objects.select_for_update().get(pk=change_pk)
    now = timezone.now()
    if change.is_over:
        raise NotReady("Phiếu đã đóng hoặc đã huỷ.")
    ACTIONS[action](change, now, user, **data)
    change.save()
    return change


def _approve(change, now, user):
    if change.approved_at:
        raise NotReady("Phiếu đã duyệt rồi.")
    if lack := _lack(change, now):
        raise NotReady(f"Chưa duyệt được, còn thiếu: {', '.join(lack)}.")
    change.approved_at, change.approver = now, user


def _start(change, now, user):
    if change.started_at:
        raise NotReady("Phiếu đã bắt đầu rồi.")
    lack = _lack(change, now)
    if change.is_urgent:
        change.missing = ", ".join(lack)
        if not change.approved_at:
            change.approved_at, change.approver = now, user
    elif not change.approved_at:
        raise NotReady("Duyệt phiếu trước rồi mới bắt đầu.")
    elif lack:
        raise NotReady(
            f"Chưa bắt đầu được, còn thiếu: {', '.join(lack)}. "
            "Bản sao lưu phải lấy trong 24 giờ gần đây."
        )
    change.started_at, change.performer = now, user


def _finish(change, now, user):
    if not change.started_at or change.finished_at:
        raise NotReady("Phiếu không ở bước Thực hiện.")
    change.finished_at = now
    ask_backup(change, ConfigRun.Why.AFTER, user)


def _close(change, now, user, outcome, result):
    if not change.finished_at:
        raise NotReady("Bấm Đã làm xong trước rồi mới đóng phiếu.")
    change.closed_at, change.outcome, change.result = now, outcome, result


def _cancel(change, now, user, reason):
    if change.started_at:
        raise NotReady("Phiếu đã bắt đầu làm nên không huỷ được. Quay về như cũ rồi đóng phiếu.")
    change.cancel_reason = reason


ACTIONS = {
    "duyet": _approve,
    "bat-dau": _start,
    "xong": _finish,
    "dong": _close,
    "huy": _cancel,
}
