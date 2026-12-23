"""Hỏi số liệu Prometheus. Chỉ dùng truy vấn viết sẵn trong code, không nhận từ trình duyệt."""

import json
from dataclasses import dataclass
from http.client import HTTPException
from urllib.parse import urlencode
from urllib.request import urlopen

from django.conf import settings

TIMEOUT = 10


class PrometheusDown(Exception):
    """Không hỏi được Prometheus. Khác với thiết bị mất kết nối."""


@dataclass(frozen=True)
class Sample:
    labels: dict
    value: float

    @property
    def device_id(self):
        return int(self.labels["device"])


def _get(path, **params):
    url = f"{settings.PROMETHEUS_URL}/api/v1/{path}?{urlencode(params)}"
    try:
        with urlopen(url, timeout=TIMEOUT) as answer:  # noqa: S310 (địa chỉ cố định trong cấu hình)
            body = json.load(answer)
    except (OSError, HTTPException, ValueError) as error:
        raise PrometheusDown(type(error).__name__) from error
    return body["data"]["result"]


def query(expression):
    """Giá trị hiện tại của từng thiết bị."""
    return [
        Sample(row["metric"], float(row["value"][1])) for row in _get("query", query=expression)
    ]


def is_up():
    try:
        return bool(query('up{job="he-thong", instance="localhost:9090"} == 1'))
    except PrometheusDown:
        return False
