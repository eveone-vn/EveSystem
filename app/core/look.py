"""Nền sáng tối, cỡ chữ. Lưu trong cookie vì mỗi máy, mỗi điện thoại có thể chọn khác nhau."""

BACKGROUNDS = [("", "Theo hệ thống"), ("sang", "Sáng"), ("toi", "Tối")]
SIZES = [("", "Chuẩn"), ("lon", "Lớn")]
COOKIES = {"nen": BACKGROUNDS, "chu": SIZES}
ONE_YEAR = 365 * 24 * 3600


def look(request):
    """Đưa lựa chọn vào mọi trang. Giá trị lạ thì coi như chưa chọn."""
    chosen = {name: request.COOKIES.get(f"eve_{name}", "") for name in COOKIES}
    return {
        "look": {
            name: value if value in dict(COOKIES[name]) else "" for name, value in chosen.items()
        }
    }


def save(response, data):
    for name, choices in COOKIES.items():
        value = data.get(name, "")
        if value in dict(choices):
            response.set_cookie(
                f"eve_{name}", value, max_age=ONE_YEAR, secure=True, httponly=True, samesite="Lax"
            )
    return response
