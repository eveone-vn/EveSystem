"""Chọn người để giao việc, gửi tin."""

from django.contrib.auth import get_user_model

from .catalog import EDIT
from .rights import rights_of


def staff():
    """Tài khoản đang dùng được của nhân viên, của Super Admin."""
    return get_user_model().objects.filter(is_active=True)


def workers():
    """Người làm được việc ở ít nhất một chi nhánh."""
    return [user for user in staff() if rights_of(user).level("cv") >= EDIT]


def can_work(user, site):
    return rights_of(user).level("cv", site.pk if site else None) >= EDIT
