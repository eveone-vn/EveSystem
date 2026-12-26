"""Đăng nhập từ đâu: các địa chỉ quen của từng tài khoản, nơi mở của từng phiên."""

import re
from datetime import timedelta
from hashlib import sha256

from axes.models import AccessAttempt
from django.conf import settings
from django.db.models import Sum
from django.utils import timezone

from core.net import client_ip

from .models import KnownPlace

KEEP = timedelta(days=90)
# Tổng số lần sai từ mọi địa chỉ lạ, trong thời gian khoá của một địa chỉ.
MAX_STRANGE = 10
BOUND = "noi_mo"
WARNED = "noi_la"


def remember_place(user, request):
    """Gọi sau khi đăng nhập đúng cả mật khẩu lẫn MFA."""
    now = timezone.now()
    KnownPlace.objects.update_or_create(user=user, ip=client_ip(request), defaults={"seen_at": now})
    KnownPlace.objects.filter(user=user, seen_at__lt=now - KEEP).delete()


def is_guessed(request, username):
    """Tài khoản này đang bị dò từ nhiều địa chỉ, còn yêu cầu này đến từ địa chỉ lạ.

    Mỗi địa chỉ được sai 5 lần, nên kẻ có nhiều địa chỉ vẫn dò tiếp được nếu không đếm gộp. Địa chỉ
    quen không bị tính, không bị khoá lây, để người dùng thật luôn vào được.
    """
    since = timezone.now() - KEEP
    known = KnownPlace.objects.filter(user__username=username, seen_at__gt=since)
    known = set(known.values_list("ip", flat=True))
    if client_ip(request) in known:
        return False
    tries = AccessAttempt.objects.filter(
        username=username, attempt_time__gt=timezone.now() - settings.AXES_COOLOFF_TIME
    ).exclude(ip_address__in=known)
    return (tries.aggregate(n=Sum("failures_since_start"))["n"] or 0) >= MAX_STRANGE


def _here(request):
    # Bỏ số phiên bản, để trình duyệt tự cập nhật giữa phiên không bị coi là máy khác.
    browser = re.sub(r"[\d.]+", "", request.headers.get("User-Agent", ""))
    return [client_ip(request), sha256(browser.encode()).hexdigest()[:16]]


def bind(request):
    request.session[BOUND] = _here(request)
    request.session.pop(WARNED, None)


def has_moved(request):
    """Phiên đang được dùng từ địa chỉ hoặc trình duyệt khác với lúc đăng nhập."""
    return request.session.get(BOUND) != _here(request)


def is_new_place(request):
    """Lần đầu thấy phiên này ở nơi lạ đó, để chỉ ghi nhật ký một dòng."""
    here = _here(request)
    if request.session.get(WARNED) == here:
        return False
    request.session[WARNED] = here
    return True
