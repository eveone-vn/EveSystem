"""Ô nhập của kịch bản: mỗi kiểu có cách kiểm tra riêng, sau đó còn một lớp chặn ký tự chung."""

import ipaddress
import re

from django.db import models


class InputType(models.TextChoices):
    IP = "ip", "Địa chỉ IP"
    PUBLIC_IP = "public-ip", "IP ngoài Internet"
    NETWORK = "network", "Dải mạng"
    VLAN = "vlan", "Số VLAN"
    PORT = "port", "Tên cổng"
    SERVICE = "service", "Tên dịch vụ"
    ACCOUNT = "account", "Tên tài khoản AD"
    NOTE = "note", "Ghi chú không dấu"
    CHOICE = "choice", "Chọn trong danh sách"


class BadValue(Exception):
    pass


# Giá trị mẫu để thử câu lệnh lúc soạn. NOTE có dấu cách để lộ ra chỗ thiếu dấu nháy kép.
SAMPLES = {
    InputType.IP: "192.0.2.10",
    InputType.PUBLIC_IP: "203.0.113.10",
    InputType.NETWORK: "192.0.2.0/24",
    InputType.VLAN: "10",
    InputType.PORT: "ether1",
    InputType.SERVICE: "nginx",
    InputType.ACCOUNT: "nguyen.van.a",
    InputType.NOTE: "ghi chu 1",
}
# Tên cổng mỗi hãng một kiểu.
PORT_SAMPLES = {
    "fortigate": "port1",
    "cisco": "GigabitEthernet1/0/1",
    "ruijie": "GigabitEthernet 0/1",
    "aruba-cx": "1/1/1",
    "aruba-s": "1",
}
MAX_LENGTH = 80
_SAFE = re.compile(r"[A-Za-z0-9 .:,/_@+-]+")
_WORDS = {
    # Danh mục cổng của từng thiết bị có từ v0.1.2, lúc đó đối chiếu thêm tên cổng có thật.
    InputType.PORT: (re.compile(r"[A-Za-z0-9][A-Za-z0-9 ./_-]{0,39}"), "Tên cổng chưa đúng"),
    InputType.SERVICE: (
        re.compile(r"[A-Za-z0-9][A-Za-z0-9@_-]{0,60}(\.service)?"),
        "Tên dịch vụ chưa đúng",
    ),
    InputType.ACCOUNT: (re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,19}"), "Tên tài khoản chưa đúng"),
    InputType.NOTE: (
        re.compile(r"[A-Za-z0-9][A-Za-z0-9 .:,/_-]*"),
        "Ghi chú chỉ gồm chữ không dấu, số, dấu cách",
    ),
}
CHOICE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,39}")


def _ip(value):
    try:
        return ipaddress.ip_address(value)
    except ValueError:
        raise BadValue("Không phải địa chỉ IP. Ví dụ đúng: 10.10.0.1") from None


def clean(kind, value, choices=()):
    """Giá trị đã đưa về dạng chuẩn. Sai kiểu hoặc có ký tự lạ thì raise BadValue."""
    if not isinstance(value, str) or value != value.strip():
        raise BadValue("Bỏ khoảng trắng, dấu xuống dòng ở hai đầu")
    if not value:
        raise BadValue("Chưa nhập")
    if len(value) > MAX_LENGTH:
        raise BadValue(f"Dài quá {MAX_LENGTH} ký tự")
    # Nháy, chấm phẩy, xuống dòng... chèn được lệnh khác. Báo riêng để người nhập biết vì sao.
    if not _SAFE.fullmatch(value):
        raise BadValue("Không dùng dấu nháy, chấm phẩy, xuống dòng, chữ có dấu, ký hiệu đặc biệt")
    if kind == InputType.CHOICE:
        if value not in choices:
            raise BadValue("Chọn một giá trị trong danh sách")
        return value
    if kind in (InputType.IP, InputType.PUBLIC_IP):
        address = _ip(value)
        if address.is_unspecified or address.is_multicast or address.is_loopback:
            raise BadValue("IP này không phải của một thiết bị")
        if kind == InputType.PUBLIC_IP and not (address.is_global or _is_example(address)):
            raise BadValue("Đây là IP nội bộ, không dùng được ở ô này")
        return str(address)
    if kind == InputType.NETWORK:
        try:
            network = ipaddress.ip_network(value)
        except ValueError:
            raise BadValue("Không phải dải mạng. Ví dụ đúng: 10.10.0.0/24") from None
        if network.prefixlen == 0:
            raise BadValue("Dải này là toàn bộ Internet")
        return str(network)
    if kind == InputType.VLAN:
        if not value.isdecimal() or not 1 <= int(value) <= 4094:
            raise BadValue("VLAN là số từ 1 tới 4094")
        return str(int(value))
    pattern, message = _WORDS[kind]
    if not pattern.fullmatch(value):
        raise BadValue(message)
    return value


def _is_example(address):
    """Dải IP dành cho ví dụ, thử nghiệm (RFC 5737). Không có trên Internet, chặn cũng vô hại."""
    return any(
        address in ipaddress.ip_network(net)
        for net in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24")
    )


def sample(field, platform):
    kind = field["type"]
    if kind == InputType.CHOICE:
        return field["choices"][0]
    if kind == InputType.PORT:
        return PORT_SAMPLES.get(platform, SAMPLES[kind])
    return SAMPLES[kind]
