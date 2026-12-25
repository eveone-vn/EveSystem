"""Địa chỉ do quản trị viên nhập: Ollama, hai cổng tương thích.

Chỉ nhận IP nội bộ, hoặc tên miền ngoài Internet qua HTTPS cổng 443. Tường lửa của container
(fence.py) vẫn chặn mọi máy nội bộ không ghi trong file .env, nên đây chỉ là lớp kiểm tra đầu.
"""

import ipaddress
import re
import socket
from urllib.parse import urlsplit

from .net import AiError

INNER = [
    ipaddress.ip_network(net)
    for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10")
]
HOST = re.compile(r"(?=.{4,200}$)[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?\.[a-z]{2,24}")
PATH = re.compile(r"(?:/[A-Za-z0-9._~-]{1,60}){0,6}")
BAD = (
    "Địa chỉ phải là https:// của một tên miền, hoặc IP nội bộ kèm cổng, "
    "ví dụ http://10.0.0.5:8000/v1"
)


def _ip(text):
    try:
        return ipaddress.IPv4Address(text)
    except ValueError:
        return None


def is_inside(url):
    """Địa chỉ trỏ thẳng vào mạng nội bộ."""
    ip = _ip(urlsplit(url).hostname or "")
    return ip is not None and any(ip in net for net in INNER)


def check(url):
    """Trả về địa chỉ gọn, hoặc raise AiError."""
    if not isinstance(url, str) or len(url) > 300:
        raise AiError("refused", BAD)
    url = url.strip().rstrip("/")
    try:
        parts, port = urlsplit(url), urlsplit(url).port
    except ValueError:
        raise AiError("refused", BAD) from None
    odd = parts.username or parts.password or parts.query or parts.fragment
    if odd or parts.scheme not in ("http", "https") or not PATH.fullmatch(parts.path):
        raise AiError("refused", BAD)
    host = parts.hostname or ""
    if _ip(host):
        good = is_inside(url) and port
    else:
        good = parts.scheme == "https" and port in (None, 443) and HOST.fullmatch(host)
    if not good:
        raise AiError("refused", BAD)
    return url


def check_open(url):
    """Kiểm tra lại ngay trước khi gọi: tên miền không được trỏ về IP nội bộ."""
    url = check(url)
    host = urlsplit(url).hostname
    if _ip(host):
        return url
    try:
        found = {row[4][0] for row in socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)}
    except OSError:
        raise AiError("down", "Không tìm thấy tên miền này. Kiểm tra lại địa chỉ, DNS") from None
    if not all(ipaddress.ip_address(ip).is_global for ip in found):
        raise AiError("refused", "Tên miền này trỏ về địa chỉ nội bộ nên bị chặn")
    return url
