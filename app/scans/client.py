"""Gọi bộ quét. Chỉ canh-bao có đường mạng tới nó."""

import json
from http.client import HTTPConnection, HTTPException
from urllib.parse import urlsplit

from django.conf import settings

WAIT = 5
MOST_BYTES = 20_000_000


class ScannerDown(Exception):
    """Bộ quét không trả lời. Chưa biết lượt đang chạy ra sao."""


class ScannerRefused(Exception):
    """Bộ quét không nhận yêu cầu, ví dụ có địa chỉ không phải IP nội bộ."""


def call(name, wait=WAIT, **data):
    address = urlsplit(settings.SCANNER_URL)
    line = HTTPConnection(address.hostname, address.port, timeout=wait)
    try:
        line.request("POST", f"/{name}", json.dumps(data), {"Content-Type": "application/json"})
        answer = line.getresponse()
        if answer.status == 400:
            raise ScannerRefused
        value = json.loads(answer.read(MOST_BYTES))
        if answer.status != 200 or not isinstance(value, dict):
            raise ScannerDown
        return value
    except (OSError, HTTPException, ValueError):
        raise ScannerDown from None
    finally:
        line.close()
