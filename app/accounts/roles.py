"""Việc chỉ Super Admin được làm."""

from functools import wraps

from django.core.exceptions import PermissionDenied


def super_admin_only(view):
    @wraps(view)
    def inner(request, *args, **kwargs):
        if not request.user.is_superuser:
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return inner
