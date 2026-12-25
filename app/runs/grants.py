"""Mở, dùng, thu hồi phiên cấp quyền."""

import time
from datetime import timedelta
from hashlib import sha256
from importlib import import_module

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.db import transaction
from django.utils import timezone

from access.catalog import DENY, EDIT
from access.rights import rights_of
from accounts.middleware import SIGNED_IN_AT
from connect.models import DeviceAccount
from playbooks.rules import Level
from vault.client import SecretLost, vault

from . import seal
from .models import Grant

SPARE = 60


def mark_of(session_key):
    """Mã băm của mã phiên đăng nhập, đúng cách tính của view nen_chay.django_session."""
    return sha256(session_key.encode()).hexdigest()


def _signs_out_at(session_key):
    """Dù thao tác liên tục thì phiên cũng hết hạn sau 12 giờ, quyền không được sống lâu hơn."""
    data = import_module(settings.SESSION_ENGINE).SessionStore(session_key).load()
    left = data.get(SIGNED_IN_AT, time.time()) + settings.SESSION_LIFETIME.total_seconds()
    return timezone.now() + timedelta(seconds=left - time.time())


def may_run(user, devices, level):
    """Còn được chạy lệnh ở mọi thiết bị này không. Lệnh làm thay đổi thì phải xin duyệt riêng, xem
    runs/views.py, ở đây chỉ chặn người bị cấm hẳn.
    """
    rights = rights_of(user)
    return all(
        rights.level("cl", device.site_id) >= EDIT
        and (level == Level.READ or rights.risk("cl", device.site_id) != DENY)
        for device in devices
    )


def _is_signed_in(grant, now):
    """Chỉ gọi trong bộ chạy lệnh. Nó không có DJANGO_SECRET_KEY nên không đọc được phiên, chỉ thấy
    mã băm của phiên còn hạn qua view, xem core/dbroles.py. Đăng xuất, đổi mật khẩu thì web đã
    đóng quyền ngay lúc đó.
    """
    user = get_user_model().objects.filter(pk=grant.user_id, is_active=True).first()
    return (
        user is not None
        and may_run(user, grant.devices.all(), grant.level)
        and Session.objects.filter(session_key=grant.login, expire_date__gt=now).exists()
    )


def cover(login, devices, level):
    """Quyền đang mở của phiên đăng nhập này đủ cho mọi thiết bị, đúng mức. Không có thì None."""
    wanted = {device.pk for device in devices}
    for grant in Grant.objects.open().filter(login=mark_of(login)).prefetch_related("devices"):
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
    grant = Grant(user=user, login=mark_of(login), level=level, starts_at=now)
    grant.expires_at = min(now + timedelta(minutes=minutes), _signs_out_at(login))
    grant.save()
    grant.devices.set(devices)
    seconds = int((grant.expires_at - now).total_seconds()) + SPARE
    ticket = _pack(devices, seconds, extra) if level == Level.CHANGE else ""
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
    if not _is_signed_in(grant, now):
        return "Người được cấp quyền đã đăng xuất"
    return ""


def sweep(now=None):
    """Đóng quyền hết giờ, quyền của người đã đăng xuất, rồi huỷ phiếu của mọi quyền đã đóng."""
    now = now or timezone.now()
    live = Grant.objects.filter(ended_at=None)
    end(live.filter(expires_at__lte=now), "Hết giờ", now)
    for grant in live.filter(expires_at__gt=now):
        if not _is_signed_in(grant, now):
            end(Grant.objects.filter(pk=grant.pk), "Đã đăng xuất", now)
    for grant in Grant.objects.exclude(ended_at=None).exclude(token=""):
        if ticket := seal.unlock(grant.token, grant.pk):
            vault().ticket_drop(ticket)
        Grant.objects.filter(pk=grant.pk).update(token="")
