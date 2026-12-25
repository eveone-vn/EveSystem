"""Tem QR dán lên thiết bị. Trên tem, trong mã QR đều không có IP."""

import re
from functools import cache, lru_cache

import segno
from django.conf import settings
from django.urls import reverse
from PIL import ImageFont

from core.net import host_is_ip
from core.pdf import FONTS, render

SIZES = [(50, 30), (40, 30), (62, 29)]
CUSTOM = "khac"
COOKIE = "eve_tem"
MIN_SIDE, MAX_SIDE = 20, 110
MARGIN = 2
GAP = 1.5
CODE_LINE = 3.6
SMALLEST = 6
LINE = 1.2
MM_PER_POINT = 25.4 / 72
MAX_DEVICES = 200
MAX_PAGES = 500
DOMAIN = "eve.internal"


def link(device):
    """Dùng số thứ tự chứ không dùng mã tài sản: sửa mã tài sản thì tem cũ vẫn quét được."""
    host = DOMAIN if host_is_ip() else settings.EVE_HOST
    return f"https://{host}{reverse('tem', args=[device.pk])}"


@lru_cache(maxsize=2048)
def _qr_svg(address):
    """Vẽ một mã mất khoảng 4 ms, trang tem có tới 200 mã nên giữ lại mã đã vẽ."""
    code = segno.make(address, error="m", micro=False)
    return code.svg_inline(border=2, omitsize=True, light="#fff")


def qr(device):
    return _qr_svg(link(device))


def parse_size(text):
    """Khổ nhãn dạng 50x30, tính bằng mm."""
    width, _, height = text.partition("x")
    if width.isascii() and width.isdecimal() and height.isascii() and height.isdecimal():
        size = int(width[:4]), int(height[:4])
        if all(MIN_SIDE <= side <= MAX_SIDE for side in size):
            return size
    return SIZES[0]


@cache
def _font():
    return ImageFont.truetype(FONTS / "BeVietnamPro-SemiBold.ttf", 100)


def _lines(name, size, width):
    """Số dòng khi in tên bằng cỡ chữ này. Rỗng nếu có một từ dài hơn bề ngang."""
    limit = width / (size * MM_PER_POINT) * 100
    lines, line = 1, ""
    for word in re.findall(r"[^\s-]+-*\s*|\S+\s*", name):
        if _font().getlength(word.rstrip()) > limit:
            return None
        if _font().getlength((line + word).rstrip()) > limit:
            lines, line = lines + 1, ""
        line += word
    return lines


def name_size(name, width, height):
    """Cỡ chữ lớn nhất để tên nằm gọn mà không bị cắt giữa từ."""
    for size in range(12, SMALLEST, -1):
        lines = _lines(name, size, width)
        if lines and lines * size * LINE * MM_PER_POINT <= height:
            return size
    return SMALLEST


def pdf(devices, size, copies):
    width, height = size
    inside = width - 2 * MARGIN, height - 2 * MARGIN
    # Nhãn đứng hoặc gần vuông thì mã QR nằm trên, chữ nằm dưới.
    is_tall = width < height * 1.25
    if is_tall:
        side = min(inside[0], height * 0.58)
        room = inside[0], inside[1] - side - GAP - CODE_LINE
    else:
        side = min(inside[1], width * 0.5)
        room = inside[0] - side - GAP, inside[1] - CODE_LINE
    labels = [
        {
            "device": device,
            "qr": qr(device),
            # Chừa một chút vì hai thư viện đo chữ lệch nhau rất nhỏ.
            "font": name_size(device.name, room[0] - 0.4, room[1]),
            "lines": max(1, int(room[1] / (SMALLEST * LINE * MM_PER_POINT))),
        }
        for device in devices
    ]
    return render(
        "inventory/label_pdf.html",
        {
            "labels": [label for label in labels for _ in range(copies)],
            "width": width,
            "height": height,
            "margin": MARGIN,
            "inside": inside[1],
            "gap": GAP,
            "side": f"{side:.1f}",
            "is_tall": is_tall,
            "fonts": range(SMALLEST, 13),
            "line": LINE,
        },
    )
