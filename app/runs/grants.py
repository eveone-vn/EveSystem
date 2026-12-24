"""Mở, dùng, thu hồi phiên cấp quyền."""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from connect.live import login_of
from connect.models import DeviceAccount
from playbooks.rules import Level
from vault.client import SecretLost, vault

from . import seal
from .models import Grant

SPARE = 60


def cover(login, devices, level):
    """Quyền đang mở của phiên đăng nhập này đủ cho mọi thiết bị, đúng mức. Không có thì None."""
    wanted = {device.pk for device in devices}
    for grant in Grant.objects.open().filter(login=login).prefetch_related("devices"):
        enough = level == Level.READ or grant.level == Level.CHANGE
        if enough and wanted <= {device.pk for device in grant.devices.all()}:
            return grant
    return None


@transaction.atomic
def give(user, login, devices, level, minutes, extra=None):
    """Chỉ gọi sau khi prove() đã nhận mã MFA. Chạy trong container cong, nơi có khoá ký.

    extra: thứ khác cất cùng ngăn với mật khẩu quản trị, hết quyền là mất theo.
    """
    now = timezone.now()
    grant = Grant(user=user, login=login, level=level, starts_at=now)
    grant.expires_at = now + timedelta(minutes=minutes)
    grant.save()
    grant.devices.set(devices)
    ticket = _pack(devices, minutes * 60 + SPARE, extra) if level == Level.CHANGE else ""
    try:
        grant.token = seal.lock(ticket, grant.pk) if ticket else ""
        grant.signature = seal.sign("quyen", grant.facts)
        # Tài khoản cơ sở dữ liệu của web chỉ sửa được vài cột của quyền.
        grant.save(update_fields=["token", "signature"])
    except Exception:
        if ticket:
            vault().ticket_drop(ticket)
        raise
    return grant


def _pack(devices, seconds, extra):
    """Cất mật khẩu quản trị của đúng các thiết bị này vào ngăn riêng của một phiếu mới."""
    accounts = DeviceAccount.objects.filter(
        device__in=devices, purpose=DeviceAccount.Purpose.ADMIN
    ).exclude(kind=DeviceAccount.Kind.ASK)
    secrets = {
        f"{account.device_id}/{name}": account.secret(name)
        for account in accounts
        for name in account.names
    } | (extra or {})
    ticket = vault().new_ticket(min(seconds, 8 * 3600))
    try:
        for path, value in secrets.items():
            vault().ticket_put(ticket, path, value)
    except Exception:
        vault().ticket_drop(ticket)
        raise
    return ticket


def extra_from(grant, name):
    """Thứ cong đã cất kèm lúc cấp quyền."""
    ticket = seal.unlock(grant.token, grant.pk)
    if not ticket or (value := vault().ticket_get(ticket, name)) is None:
        raise SecretLost
    return value


def secret_from(grant, account):
    """Hàm lấy mật khẩu quản trị bằng phiếu của quyền này, cho configs.runner.target_of."""

    def read(name):
        ticket = seal.unlock(grant.token, grant.pk)
        value = ticket and vault().ticket_get(ticket, f"{account.device_id}/{name}")
        if not value:
            raise SecretLost
        return value

    return read


def end(grants, reason, now=None):
    """Từ lúc này không lần chạy nào dùng được quyền nữa. Bộ chạy lệnh huỷ phiếu ngay sau đó."""
    return grants.filter(ended_at=None).update(ended_at=now or timezone.now(), end_reason=reason)


def refusal(grant, devices, level, now=None):
    """Bộ chạy lệnh hỏi trước mỗi thiết bị. Chuỗi rỗng là được chạy."""
    now = now or timezone.now()
    if grant is None:
        return "Chưa được cấp quyền"
    if grant.ended_at or grant.expires_at <= now:
        return "Quyền đã hết"
    if not grant.is_signed:
        return "Quyền này không có chữ ký hợp lệ"
    if level == Level.CHANGE and grant.level != Level.CHANGE:
        return "Quyền này chỉ dùng được cho lệnh đọc"
    allowed = set(grant.devices.values_list("pk", flat=True))
    if not {device.pk for device in devices} <= allowed:
        return "Có thiết bị nằm ngoài quyền đã cấp"
    if login_of(grant.login, grant.user_id) is None:
        return "Người được cấp quyền đã đăng xuất"
    return ""


def sweep(now=None):
    """Đóng quyền hết giờ, quyền của người đã đăng xuất, rồi huỷ phiếu của mọi quyền đã đóng."""
    now = now or timezone.now()
    live = Grant.objects.filter(ended_at=None)
    end(live.filter(expires_at__lte=now), "Hết giờ", now)
    for grant in live.filter(expires_at__gt=now):
        if login_of(grant.login, grant.user_id) is None:
            end(Grant.objects.filter(pk=grant.pk), "Đã đăng xuất", now)
    for grant in Grant.objects.exclude(ended_at=None).exclude(token=""):
        if ticket := seal.unlock(grant.token, grant.pk):
            vault().ticket_drop(ticket)
        Grant.objects.filter(pk=grant.pk).update(token="")
