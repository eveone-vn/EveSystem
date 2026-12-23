from django.contrib.auth import logout


class RequireMfaMiddleware:
    """Phiên nào chưa qua MFA thì coi như chưa đăng nhập.

    Màn hình đăng nhập chỉ tạo phiên sau khi mã MFA đúng. Lớp này chặn thêm
    trường hợp một đoạn code khác về sau tạo phiên mà quên bước MFA.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated and not request.user.is_verified():
            logout(request)
        return self.get_response(request)
