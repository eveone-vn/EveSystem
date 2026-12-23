import time

from django.conf import settings
from django.contrib.auth import logout

SIGNED_IN_AT = "luc_vao"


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
        return self.get_response(request)
