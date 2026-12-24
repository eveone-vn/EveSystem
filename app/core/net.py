import ipaddress

from django.conf import settings


def client_ip(request):
    """IP của trình duyệt. Caddy bỏ giá trị trình duyệt tự gửi, chỉ ghi IP thật vào tiêu đề."""
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[-1].strip()
    for value in (forwarded, request.META.get("REMOTE_ADDR", "")):
        try:
            return str(ipaddress.ip_address(value))
        except ValueError:
            continue
    return None


def host_is_ip():
    """EveSystem đang mở bằng địa chỉ IP hay bằng tên miền."""
    try:
        ipaddress.ip_address(settings.EVE_HOST.strip("[]"))
    except ValueError:
        return False
    return True
