"""Gọi container đo tốc độ. Chỉ canh-bao có đường mạng tới nó."""

import json
from http.client import HTTPConnection, HTTPException
from urllib.parse import urlsplit

from django.conf import settings

WAIT = 5
MOST_BYTES = 200_000


class BoxDown(Exception):
    """Container đo không trả lời."""


def _call(method, path, **data):
    address = urlsplit(settings.SPEED_URL)
    line = HTTPConnection(address.hostname, address.port, timeout=WAIT)
    try:
        body = json.dumps(data) if data else None
        line.request(method, path, body, {"Content-Type": "application/json"})
        answer = line.getresponse()
        value = json.loads(answer.read(MOST_BYTES))
        if answer.status >= 500 or not isinstance(value, dict):
            raise BoxDown
        return answer.status, value
    except (OSError, HTTPException, ValueError):
        raise BoxDown from None
    finally:
        line.close()


def state():
    return _call("GET", "/xem")[1]


def measure(job, server):
    """Giao một lượt đo. False là đang bận việc khác."""
    return _call("POST", "/do", job=job, server=server)[0] == 202


def list_servers(job):
    return _call("POST", "/may-chu", job=job)[0] == 202
