"""Bỏ địa chỉ IP, MAC khỏi mọi thứ gửi xuống màn hình lớn, vì ai đi ngang qua cũng nhìn thấy."""

import ipaddress
import re

HIDDEN = "(ẩn IP)"
MAC = re.compile(r"\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b")
IPV4 = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?:/\d{1,2})?(?![\d.]*\d)")
IPV6 = re.compile(r"(?<![0-9A-Fa-f:])[0-9A-Fa-f:]*:[0-9A-Fa-f:]*:[0-9A-Fa-f:.]*(?:/\d{1,3})?")


def _if_address(found):
    text = found[0]
    # Địa chỉ IPv6 đứng cuối câu thì dính cả dấu chấm.
    address = text.rstrip(".")
    try:
        ipaddress.ip_interface(address)
    except ValueError:
        # Giờ phút giây, số phiên bản cũng có dấu chấm, dấu hai chấm.
        return text
    return HIDDEN + text[len(address) :]


def hide_addresses(text):
    text = MAC.sub("(ẩn MAC)", text)
    text = IPV6.sub(_if_address, IPV4.sub(_if_address, text))
    # "FW-01 (10.0.0.1) mất kết nối" thành "FW-01 mất kết nối".
    return text.replace(f" ({HIDDEN})", "")


def without_address(name, spare):
    """ "Kho 10.1.0.0/24" thành "Kho". Tên chỉ có địa chỉ thì dùng tên spare."""
    return hide_addresses(name).replace(HIDDEN, "").strip(" ,()-") or spare
