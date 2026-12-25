"""Việc chỉ Super Admin được làm."""

from functools import wraps

from django.core.exceptions import PermissionDenied
from django.urls import resolve


def super_admin_only(view):
    @wraps(view)
    def inner(request, *args, **kwargs):
        if not request.user.is_superuser:
            raise PermissionDenied
        return view(request, *args, **kwargs)

    inner.super_admin_only = True
    return inner


def can_open(user, url):
    """Có mở được trang này không, để khỏi đưa ra link bấm vào chỉ thấy báo thiếu quyền."""
    if user.is_superuser:
        return True
    return not getattr(resolve(url.partition("?")[0]).func, "super_admin_only", False)
