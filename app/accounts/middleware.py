import time

from django.conf import settings
from django.contrib.auth import logout
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.http import urlencode

from access.rights import is_ended
from audit.log import record
from audit.models import AuditEvent

from .places import has_moved, is_new_place

SIGNED_IN_AT = "luc_vao"
# Mở được khi phiên đang chờ xác minh lại.
WHILE_MOVED = {"xac-minh-lai", "xac-minh-hoi", "dang-xuat", "dang-nhap", "healthz"}


class RequireMfaMiddleware:
    """Phiên nào chưa qua MFA thì coi như chưa đăng nhập, quá 12 giờ thì phải đăng nhập lại.

    Màn hình đăng nhập chỉ tạo phiên sau khi mã MFA đúng. Lớp này chặn thêm
    trường hợp một đoạn code khác về sau tạo phiên mà quên bước MFA.
    Giới hạn 12 giờ để cookie bị lấy cắp không dùng được mãi nhờ thao tác đều đặn.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            started = request.session.get(SIGNED_IN_AT, 0)
            if not request.user.is_verified():
                logout(request)
            elif time.time() - started > settings.SESSION_LIFETIME.total_seconds():
                request.logout_reason = "Tự đăng xuất vì đã quá thời gian tối đa của phiên"
                logout(request)
            elif is_ended(request.user, started):
                request.logout_reason = "Quản trị viên kết thúc phiên, hoặc tài khoản hết hạn dùng"
                logout(request)
        return self.get_response(request)

    def process_view(self, request, view, args, kwargs):
        """Cookie bị chép sang máy khác thì ở đó phải có thêm MFA mới dùng tiếp được."""
        if (
            not request.user.is_authenticated
            or request.resolver_match.url_name in WHILE_MOVED
            or not has_moved(request)
        ):
            return None
        if is_new_place(request):
            text = f"Phiên của {request.user} được mở từ máy khác, phải xác minh lại"
            record(AuditEvent.Action.BLOCKED, text, request=request, obj=request.user)
        url = reverse("xac-minh-lai")
        if request.headers.get("HX-Request"):
            return HttpResponse(headers={"HX-Redirect": url})
        if request.method != "GET":
            return HttpResponseForbidden("Phiên này phải xác minh lại, mở lại trang")
        return redirect(f"{url}?{urlencode({'next': request.get_full_path()})}")
