"""Bảng màu, nền sáng tối, cỡ chữ, độ dày bảng.

Mặc định lưu theo tài khoản nên máy nào cũng giống nhau. Máy nào chọn "chỉ máy này" thì giữ riêng
trong cookie. Cookie còn cho trang đăng nhập biết phải hiện bảng màu nào khi chưa biết là ai.
"""

import re
from dataclasses import asdict, dataclass
from datetime import time

from django.utils import timezone
from django.utils.functional import SimpleLazyObject

LIGHT, DARK, BY_SYSTEM, BY_HOUR = "sang", "toi", "may", "gio"
PALETTES = [
    ("eve-blue", "Eve Blue", "Trắng, xanh dương. Màu của Eve One"),
    ("fiber-aqua", "Fiber Aqua", "Xanh ngọc. Màu vỏ cáp quang OM3, OM4"),
    ("forest-mint", "Forest Mint", "Xanh lá. Màu đèn link trên switch"),
    ("graphite-amber", "Graphite Amber", "Nâu than, hổ phách. Màu đèn ổ đĩa"),
    ("carbon-copper", "Carbon Copper", "Than chì, cam đồng. Màu lõi cáp mạng"),
    ("titan-steel", "Titan Steel", "Xám thép. Màu khung tủ rack"),
]
BACKGROUNDS = [
    (LIGHT, "Sáng"),
    (DARK, "Tối"),
    (BY_SYSTEM, "Theo máy"),
    (BY_HOUR, "Tự động theo giờ"),
]
# Tên ngắn cho dãy nút, kèm hình.
BACKGROUND_BUTTONS = [
    (LIGHT, "sun", "Sáng"),
    (DARK, "moon", "Tối"),
    (BY_SYSTEM, "pc", "Hệ thống"),
    (BY_HOUR, "clock", "Theo giờ"),
]
SIZES = [("nho", "Nhỏ"), ("chuan", "Vừa"), ("lon", "Lớn")]
ROWS = [("gon", "Gọn"), ("chuan", "Chuẩn"), ("thoang", "Thoáng")]

ONE_YEAR = 365 * 24 * 3600
COOKIE = "eve_look"
# Các cookie dưới do eve.js ghi, máy chủ chỉ đọc để trang hiện đúng ngay từ đầu.
MENU_COOKIE = "eve_menu"
GROUP_COOKIE = "eve_nhom"
# Windows của máy này đang sáng hay tối, dùng khi chọn nền theo hệ thống.
SYSTEM_COOKIE = "eve_may"
# Đã đóng dòng nhắc menu mới của v0.1.6.
TOLD_COOKIE = "eve_nhac"
TOLD = "016"
OWN, SHARED = "rieng", "chung"


@dataclass(frozen=True)
class Choice:
    """Một bộ lựa chọn giao diện."""

    palette: str = "eve-blue"
    background: str = BY_HOUR
    size: str = "chuan"
    rows: str = "chuan"
    light_from: time = time(6)
    dark_from: time = time(18)

    def is_dark(self, now=None, system=LIGHT):
        if self.background == BY_SYSTEM:
            return system == DARK
        if self.background != BY_HOUR:
            return self.background == DARK
        now = timezone.localtime(now).time()
        if self.light_from < self.dark_from:
            return not self.light_from <= now < self.dark_from
        return self.dark_from <= now < self.light_from

    def pack(self, scope):
        hours = (f"{value:%H%M}" for value in (self.light_from, self.dark_from))
        return ".".join((scope, self.palette, self.background, self.size, self.rows, *hours))


def _names(pairs):
    return "|".join(row[0] for row in pairs)


HOUR = r"([01]\d|2[0-3])([0-5]\d)"
PACKED = re.compile(
    rf"({OWN}|{SHARED})\.({_names(PALETTES)})\.({_names(BACKGROUNDS)})"
    rf"\.({_names(SIZES)})\.({_names(ROWS)})\.{HOUR}\.{HOUR}"
)


def _from_cookie(request):
    """(chỉ máy này hay không, lựa chọn). Cookie lạ, cookie hỏng thì coi như chưa chọn."""
    found = PACKED.fullmatch(request.COOKIES.get(COOKIE, ""))
    if not found:
        return False, Choice()
    scope, palette, background, size, rows, *hours = found.groups()
    first, second, third, fourth = map(int, hours)
    return scope == OWN, Choice(
        palette, background, size, rows, time(first, second), time(third, fourth)
    )


def current(request):
    """(chỉ máy này hay không, lựa chọn) của trang đang mở."""
    own, choice = _from_cookie(request)
    user = getattr(request, "user", None)
    if own or user is None or not user.is_authenticated:
        return own, choice
    # Nạp trễ vì core có mặt trong mọi container, có container không dùng bảng tài khoản.
    from accounts.models import Look

    row = Look.objects.filter(user=user).first()
    return False, row.choice if row else Choice()


def _for_page(request):
    own, choice = current(request)
    now = timezone.now()
    if not own:
        # Để trang đăng nhập của máy này hiện đúng bảng màu tài khoản vừa dùng.
        request.look_cookie = choice.pack(SHARED)
    return {
        **asdict(choice),
        "own": own,
        "tone": DARK if choice.is_dark(now, request.COOKIES.get(SYSTEM_COOKIE)) else LIGHT,
        "by_hour": choice.background == BY_HOUR,
        "by_system": choice.background == BY_SYSTEM,
        "stamp": f"{now.timestamp() * 1000:.0f}",
        "menu": "gon" if request.COOKIES.get(MENU_COOKIE) == "gon" else "",
        "is_told": request.COOKIES.get(TOLD_COOKIE) == TOLD,
        "palettes": [{"key": key, "name": name, "about": about} for key, name, about in PALETTES],
        "backgrounds": BACKGROUND_BUTTONS,
        "sizes": SIZES,
        "row_sizes": ROWS,
    }


def look(request):
    """Đưa lựa chọn vào mọi trang. Mẩu trang nào không dùng tới thì không phải đọc bảng."""
    return {"look": SimpleLazyObject(lambda: _for_page(request))}


def _write(response, value):
    response.set_cookie(COOKIE, value, max_age=ONE_YEAR, secure=True, httponly=True, samesite="Lax")


def save(request, response, choice, own):
    """Lưu cho mọi máy của tài khoản hoặc chỉ cho máy đang dùng."""
    from accounts.models import Look

    if not own:
        Look.objects.update_or_create(user=request.user, defaults=asdict(choice))
    _write(response, choice.pack(OWN if own else SHARED))
    request.look_cookie = None
    return response


class LookMiddleware:
    """Ghi lại bảng màu của tài khoản vào cookie khi khác lần trước, dùng cho trang đăng nhập."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        value = getattr(request, "look_cookie", None)
        if value and value != request.COOKIES.get(COOKIE):
            _write(response, value)
        return response
