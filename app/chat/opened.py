"""Nhận ra trang đang mở là thiết bị, sự cố, quy trình nào để trợ lý biết đang nói về gì."""

from django.core.exceptions import ObjectDoesNotExist
from django.urls import Resolver404, resolve

from assistant import gather
from brain.models import Kind
from brain.sources import SOURCES

from . import reading

# Trang nào đang mở thì hỏi được thẳng về thứ đó. Thêm trang riêng của thiết bị, địa điểm.
PAGES = {source.url: source.kind for source in SOURCES} | {
    "thiet-bi-chi-tiet": Kind.DEVICE,
    "thiet-bi-sua": Kind.DEVICE,
    "sb-trang-sua": Kind.PAGE,
    "dia-diem-sua": Kind.SITE,
}
LONGEST = 300


def at(path):
    """(loại, mã) theo địa chỉ, không nhận ra thì hai chuỗi trống."""
    if not path.startswith("/"):
        return "", ""
    try:
        found = resolve(path[:LONGEST])
    except Resolver404:
        return "", ""
    return PAGES.get(found.url_name, ""), str(found.kwargs.get("pk", ""))


def titled(kind, pk, user):
    """Thêm tên của trang. Không có trang đó thì None, trang không gửi AI thì báo NotAllowed."""
    if kind not in Kind.values or not reading.ENTRY_KEY.fullmatch(f"{kind}:{pk}"):
        return None
    try:
        _, title, _ = gather.source(kind, pk, user)
    except (ValueError, ObjectDoesNotExist):
        return None
    return {"kind": kind, "pk": pk, "title": title, "key": f"{kind}:{pk}"}
