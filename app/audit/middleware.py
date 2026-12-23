from .log import current_request


class AuditContextMiddleware:
    """Cho phần ghi nhật ký biết yêu cầu đang xử lý là của ai."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        token = current_request.set(request)
        try:
            return self.get_response(request)
        finally:
            current_request.reset(token)
