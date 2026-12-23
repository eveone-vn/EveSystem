"""Hỏi số liệu Prometheus. Chỉ dùng truy vấn viết sẵn trong code, không nhận từ trình duyệt."""

import json
import math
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
    data = body["data"]
    return data["result"] if isinstance(data, dict) else data


def query(expression):
    """Giá trị hiện tại của từng thiết bị. Bỏ NaN, vô cực, coi như chưa có số liệu."""
    rows = [
        Sample(row["metric"], float(row["value"][1])) for row in _get("query", query=expression)
    ]
    return [row for row in rows if math.isfinite(row.value)]


def quote(text):
    """Đưa tên cổng, tên ổ đĩa vào truy vấn mà không làm hỏng câu lệnh."""
    return json.dumps(text, ensure_ascii=False)


def query_range(expression, start, end, step):
    """Giá trị theo thời gian: danh sách (nhãn, {thời điểm: giá trị})."""
    rows = _get("query_range", query=expression, start=start, end=end, step=step)
    return [
        (row["metric"], {int(moment): float(value) for moment, value in row["values"]})
        for row in rows
    ]


def series(selector, start, end):
    """Tên, nhãn của các số liệu từng có trong khoảng thời gian, không kèm giá trị."""
    return _get("series", **{"match[]": selector, "start": start, "end": end})


def is_up():
    try:
        return bool(query('up{job="he-thong", instance="localhost:9090"} == 1'))
    except PrometheusDown:
        return False
