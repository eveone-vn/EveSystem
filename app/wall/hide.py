"""Bỏ địa chỉ IP, MAC khỏi mọi thứ gửi xuống màn hình lớn, vì ai đi ngang qua cũng nhìn thấy."""

import ipaddress
import re

HIDDEN = "(ẩn IP)"
MAC = re.compile(r"\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b")
IPV4 = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?:/\d{1,2})?(?![\d.]*\d)")
IPV6 = re.compile(r"(?<![0-9A-Fa-f:])[0-9A-Fa-f:]*:[0-9A-Fa-f:]*:[0-9A-Fa-f:.]*(?:/\d{1,3})?")


def _if_address(found):
    text = found[0]
    try:
        ipaddress.ip_interface(text)
    except ValueError:
        # Giờ phút giây, số phiên bản cũng có dấu chấm, dấu hai chấm.
        return text
    return HIDDEN


def hide_addresses(text):
    text = MAC.sub("(ẩn MAC)", text)
    return IPV6.sub(_if_address, IPV4.sub(_if_address, text))
