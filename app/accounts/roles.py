"""Hỏi quyền từ nơi chỉ có tài khoản, không có request. Bảng quyền ở access/needs.py."""

from functools import lru_cache
from urllib.parse import urlsplit

from django.urls import Resolver404, resolve


@lru_cache(maxsize=4096)
def _name(path):
    try:
        return resolve(path).url_name
    except Resolver404:
        return None


def can_open(user, url):
    """Có mở được trang này không, để khỏi đưa ra link bấm vào chỉ thấy báo thiếu quyền."""
    from access.guard import can_reach
    from access.rights import rights_of

    name = _name(urlsplit(url).path)
    return name is None or can_reach(rights_of(user), name)


def allows(user, part, level=1):
    """Có đủ mức ở mọi chi nhánh trang này đang thấy không."""
    from access.rights import rights_of

    return rights_of(user).has(part, level)
