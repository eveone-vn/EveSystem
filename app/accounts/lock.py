"""Tạm khoá khi nhập sai nhiều lần, dùng cho đăng nhập, mọi chỗ phải nhập lại mật khẩu.

Mỗi địa chỉ sai 5 lần thì khoá địa chỉ đó. Sai gộp từ nhiều địa chỉ lạ thì khoá mọi địa chỉ lạ, xem
accounts/places.py.
"""

from axes.handlers.proxy import AxesProxyHandler
from django.contrib.auth.signals import user_login_failed
from django.dispatch import receiver

from .places import is_guessed
from .signals import guessed

LOCKED = "Nhập sai quá nhiều lần. Chờ 15 phút, hoặc dùng máy đã từng đăng nhập."


def is_locked(request, username):
    return AxesProxyHandler.is_locked(request, {"username": username}) or is_guessed(
        request, username
    )


def fail(request, user, reason):
    request.login_failure = reason
    user_login_failed.send(
        sender=__name__, credentials={"username": user.get_username()}, request=request
    )


@receiver(user_login_failed)
def on_failed(credentials, request=None, **_):
    """Chạy sau axes nên lần sai này đã được đếm."""
    username = credentials.get("username") or ""
    if request is not None and is_guessed(request, username):
        guessed.send(sender=__name__, username=username)
