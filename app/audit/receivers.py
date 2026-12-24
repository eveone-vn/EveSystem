"""Ghi mọi lần đăng nhập, đăng xuất, bị khoá. Theo dõi thay đổi của tài khoản."""

from axes.signals import user_locked_out
from django.contrib.auth import get_user_model
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver

from accounts.models import Passkey

from .log import record
from .models import AuditEvent
from .tracking import audited

Action = AuditEvent.Action
User = get_user_model()

audited(ignore=("last_login",), secret=("password",))(User)


def _known(username):
    # Người dùng hay gõ nhầm mật khẩu vào ô tên, vì vậy không ghi nguyên văn tên lạ.
    known = User.objects.filter(username=username or "").exists()
    return username if known else "tên không có trong hệ thống"


@receiver(user_logged_in)
def on_login(request, user, **_):
    device = getattr(user, "otp_device", None)
    how = f"xác minh bằng máy {device.name}" if isinstance(device, Passkey) else "có MFA"
    record(Action.LOGIN, f"Thành công, {how}", actor=user, request=request)


@receiver(user_login_failed)
def on_login_failed(credentials, request=None, **_):
    if request is None:
        return
    reason = getattr(request, "login_failure", "Sai mật khẩu")
    record(Action.LOGIN_FAILED, f"{reason}: {_known(credentials.get('username'))}", request=request)


@receiver(user_locked_out)
def on_locked_out(request, username, **_):
    record(Action.LOCKED, f"Sai nhiều lần, khoá 15 phút: {_known(username)}", request=request)


@receiver(user_logged_out)
def on_logout(request, user, **_):
    if user is not None:
        reason = getattr(request, "logout_reason", "Đăng xuất")
        record(Action.LOGOUT, reason, actor=user, request=request)
