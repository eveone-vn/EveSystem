"""Đọc tham số trên địa chỉ trang. Giá trị lạ thì bỏ qua, không báo lỗi."""

from datetime import date

from .forms import nfc


def text_param(request, name, limit=100):
    return nfc(request.GET.get(name, "")).replace("\0", "").strip()[:limit]


def id_param(request, name):
    value = request.GET.get(name, "")
    return int(value) if value.isascii() and value.isdecimal() and len(value) < 10 else None


def choice_param(request, name, choices):
    value = request.GET.get(name, "")
    return value if value in choices else ""


def date_param(request, name):
    try:
        return date.fromisoformat(request.GET.get(name, ""))
    except ValueError:
        return None


def query_without(request, *names):
    query = request.GET.copy()
    for name in names:
        query.pop(name, None)
    return query.urlencode()


def query_without_page(request):
    return query_without(request, "trang")
