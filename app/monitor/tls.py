"""Đọc ngày hết hạn của chứng chỉ SSL qua blackbox_exporter."""

import re
from datetime import datetime
from urllib.parse import urlencode

from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone

from .trial import NotReady, _fetch, _named, errors_in

WAIT = 12
HOST = re.compile(r"(?=.{1,253}\Z)[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?", re.IGNORECASE)


class Unreadable(Exception):
    """Không đọc được chứng chỉ, nội dung là lý do để hiện cho người dùng."""


def clean_address(text):
    """https://mail.congty.example/owa thành mail.congty.example:443."""
    text = re.sub(r"^https?://", "", text.strip(), flags=re.IGNORECASE)
    host, _, port = re.split(r"[/?#]", text)[0].partition(":")
    port = port or "443"
    if not HOST.fullmatch(host) or not re.fullmatch(r"\d{1,5}", port) or not 0 < int(port) < 65536:
        raise ValidationError("Nhập tên miền hoặc IP, ví dụ mail.congty.example hoặc 10.0.0.5:8443")
    return f"{host.lower()}:{int(port)}"


def _reason(body):
    text = errors_in(body)
    if "lookup" in text:
        return "Không tìm thấy tên này trong DNS mà EveSystem đang dùng"
    if "refused" in text:
        return "Máy chủ từ chối kết nối, kiểm tra lại cổng"
    if "timeout" in text or "deadline" in text or "no route" in text or "unreachable" in text:
        return "Máy chủ không trả lời, kiểm tra địa chỉ, tường lửa"
    return "Cổng này không dùng SSL"


def expiry_of(address):
    """Ngày hết hạn sớm nhất trong các chứng chỉ máy chủ gửi về."""
    query = urlencode({"target": address, "module": "ssl", "debug": "true"})
    try:
        _, body = _fetch(f"{settings.BLACKBOX_URL}/probe?{query}", WAIT)
    except NotReady:
        raise Unreadable("Bộ đọc số liệu của EveSystem chưa chạy") from None
    moment = _named(body, "probe_ssl_earliest_cert_expiry")
    if _named(body, "probe_success") != "1" or not moment:
        raise Unreadable(_reason(body))
    return datetime.fromtimestamp(float(moment), tz=timezone.get_default_timezone()).date()
