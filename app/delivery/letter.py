"""Bản có định dạng của email. Nội dung lấy đúng từ bản chữ, không thêm số liệu nào khác."""

import re

from django.conf import settings
from django.template.loader import render_to_string

BUTTON = re.compile(r"^(.{1,60}): (https://\S+)$")


def _tone(head):
    """(màu nhấn, màu nền nhạt) theo chữ đứng đầu tin."""
    head = head.upper()
    if "KHẨN CẤP" in head:
        return "#c5161d", "#ffe3dc"
    if "CẢNH BÁO" in head:
        return "#8a5300", "#fff0c9"
    if head.startswith(("ĐÃ HẾT", "HẾT SỰ CỐ")):
        return "#0b6b3a", "#dcf5e4"
    return "#0862d0", "#dbeafd"


def _blocks(lines):
    """Gộp các dòng gạch đầu dòng liền nhau thành một khối."""
    found = []
    for line in lines:
        button = BUTTON.match(line)
        if button and button[2].startswith(f"https://{settings.EVE_HOST}/"):
            found.append({"kind": "button", "text": button[1], "url": button[2]})
        elif line.startswith("- "):
            if not found or found[-1]["kind"] != "list":
                found.append({"kind": "list", "rows": []})
            found[-1]["rows"].append(line[2:])
        elif line.strip():
            found.append({"kind": "text", "text": line})
    return found


def html(subject, text):
    head, *rest = text.split("\n")
    if not rest:
        head, rest = subject, [text]
    ink, soft = _tone(head)
    context = {"subject": subject, "head": head, "blocks": _blocks(rest), "ink": ink, "soft": soft}
    return render_to_string("delivery/mail.html", context)
