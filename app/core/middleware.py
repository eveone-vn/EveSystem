from functools import wraps

from django.conf import settings
from django.contrib.sessions.middleware import SessionMiddleware
from django.http import HttpResponseNotFound

CONTENT_SECURITY_POLICY = "; ".join(
    [
        "default-src 'none'",
        "script-src 'self'",
        "style-src 'self'",
        "font-src 'self'",
        "img-src 'self' blob: data:",
        "connect-src 'self'",
        "form-action 'self'",
        "base-uri 'none'",
        "frame-ancestors 'none'",
    ]
)


# EveSystem không dùng các phần này, tắt hẳn để mã lạ nếu lọt vào trang cũng không dùng được.
# Nút chụp ảnh trên điện thoại mở ứng dụng camera của máy nên không bị ảnh hưởng.
PERMISSIONS_POLICY = ", ".join(
    f"{name}=()"
    for name in (
        "accelerometer",
        "camera",
        "display-capture",
        "geolocation",
        "gyroscope",
        "magnetometer",
        "microphone",
        "midi",
        "payment",
        "serial",
        "usb",
    )
)


class RoleMiddleware:
    """Container cong đọc được kho mật khẩu nên chỉ trả lời /cong/, bớt đường vào."""

    PREFIX = "/cong/"

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        role = settings.EVE_ROLE
        inside = request.path_info.startswith(self.PREFIX) or request.path_info == "/healthz"
        if (role == "cong" and not inside) or (
            role == "web" and request.path_info.startswith(self.PREFIX)
        ):
            return HttpResponseNotFound()
        return self.get_response(request)


class BrowserPolicyMiddleware:
    """Chỉ cho trình duyệt tải tài nguyên từ chính EveSystem, không cho dùng thiết bị của máy."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.headers.setdefault("Content-Security-Policy", CONTENT_SECURITY_POLICY)
        response.headers.setdefault("Permissions-Policy", PERMISSIONS_POLICY)
        return response


def quiet(view):
    """Trang tự làm mới gọi địa chỉ này, không tính là người dùng đang thao tác."""

    @wraps(view)
    def inner(request, *args, **kwargs):
        request.is_quiet = True
        return view(request, *args, **kwargs)

    return inner


class EveSessionMiddleware(SessionMiddleware):
    """Mỗi lần mở trang thì phiên kéo dài thêm 30 phút, trừ các địa chỉ gắn @quiet.

    Nhờ vậy màn hình Tổng quan để mở cả ngày vẫn tự đăng xuất đúng giờ.
    """

    def process_response(self, request, response):
        if getattr(request, "is_quiet", False) and not request.session.modified:
            return response
        return super().process_response(request, response)
