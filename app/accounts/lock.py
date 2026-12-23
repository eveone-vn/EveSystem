"""Tạm khoá khi nhập sai nhiều lần, dùng cho đăng nhập, mọi chỗ phải nhập lại mật khẩu."""

from axes.handlers.proxy import AxesProxyHandler
from django.contrib.auth.signals import user_login_failed

LOCKED = "Đã nhập sai 5 lần. Chờ 15 phút rồi thử lại."


def is_locked(request, username):
    return AxesProxyHandler.is_locked(request, {"username": username})


def fail(request, user, reason):
    request.login_failure = reason
    user_login_failed.send(
        sender=__name__, credentials={"username": user.get_username()}, request=request
    )
