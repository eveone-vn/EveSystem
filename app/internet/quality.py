"""Đường Internet đang tốt hay xấu: ping các nơi ngoài Internet, số liệu cổng WAN của tường lửa."""

import time
from dataclasses import dataclass

from django.utils import timezone

from alerts import flows
from diagram.models import InternetLine, port_key
from inventory.models import Device
from monitor.charts import DAY
from monitor.prometheus import query, query_range

from .models import NetSettings

# Gọi điện, họp trực tuyến bắt đầu bị vấp từ các mức này.
LOSS_WARNING, LOSS_DANGER = 1, 5
SLOW_MS = 150
JITTER_MS = 30
METRICS = {"ms": "eve:net:ms", "loss": "eve:net:loss_percent", "jitter": "eve:net:jitter_ms"}
CHARTS = {"tra-loi": ("Thời gian trả lời", "ms", "ms"), "mat-goi": ("Mất gói", "%", "loss")}


@dataclass
class Target:
    address: str
    name: str
    ms: float | None = None
    loss: float | None = None
    jitter: float | None = None

    @property
    def level(self):
        if self.loss is None:
            return ""
        if self.loss >= LOSS_DANGER:
            return "danger"
        slow = (self.ms or 0) >= SLOW_MS or (self.jitter or 0) >= JITTER_MS
        return "warning" if slow or self.loss >= LOSS_WARNING else "ok"


def targets(setup=None):
    setup = setup or NetSettings.load()
    found = {address: Target(address, setup.name_of(address)) for address in setup.targets}
    for field, metric in METRICS.items():
        for row in query(metric):
            if target := found.get(row.labels.get("target")):
                setattr(target, field, row.value)
    return list(found.values())


def best(rows):
    """Nơi trả lời tốt nhất nói thay cho đường truyền: một nơi hỏng không phải là mất Internet."""
    seen = [row for row in rows if row.loss is not None]
    return min(seen, key=lambda row: (row.loss, row.ms or 1e9), default=None)


def said(target):
    """Một câu ngắn cho người trực."""
    if target is None:
        return "Chưa có số liệu"
    if target.loss >= 100:
        return "Mất Internet"
    if target.loss >= LOSS_WARNING:
        return "Đang mất gói"
    if (target.ms or 0) >= SLOW_MS:
        return "Trả lời chậm"
    return "Độ trễ dao động" if target.level == "warning" else "Đang tốt"


@dataclass
class Line:
    line: InternetLine
    is_up: bool | None = None
    down: float | None = None
    up: float | None = None


def lines():
    """Các đường Internet khai trên Sơ đồ, kèm số liệu cổng của tường lửa, router."""
    rows = list(InternetLine.objects.filter(device__is_active=True).select_related("device__site"))
    if not rows:
        return []
    found = {}
    names = {"is_up": "eve:port:up", "down": "eve:port:in_bps", "up": "eve:port:out_bps"}
    for field, metric in names.items():
        for row in query(metric):
            key = row.device_id, port_key(row.labels.get("port", ""))
            found.setdefault(key, {})[field] = row.value
    seen = []
    for line in rows:
        values = found.get((line.device_id, port_key(line.port)), {}) if line.port else {}
        is_up = values.get("is_up")
        seen.append(
            Line(
                line,
                None if is_up is None else is_up > 0,
                values.get("down"),
                values.get("up"),
            )
        )
    return seen


def flow_table(limit=5):
    """Cổng đang cao nhất so với mức thường: (các dòng, số ngày còn phải học)."""
    left = flows.days_left()
    rows = [row for row in flows.read(timezone.now()) if row.bps >= 1e6]
    rows.sort(key=lambda row: row.times, reverse=True)
    names = Device.objects.in_bulk([row.device_id for row in rows[:limit]])
    return [(names[row.device_id], row) for row in rows[:limit] if row.device_id in names], left


def chart(key, period=DAY, now=None):
    """Số liệu cho charts.js, mỗi nơi ping tới là một đường."""
    _, unit, field = CHARTS[key]
    setup = NetSettings.load()
    end = int(now or time.time()) // period.step * period.step
    times = list(range(end - period.seconds, end + 1, period.step))
    expression = METRICS[field]
    if period.step > 60:
        expression = f"avg_over_time({expression}[{period.step}s])"
    rows = {
        labels.get("target"): values
        for labels, values in query_range(expression, times[0], end, period.step)
    }
    return {
        "times": times,
        "lines": [
            {
                "name": setup.name_of(address),
                "values": [
                    round(value, 2) if (value := rows[address].get(at)) is not None else None
                    for at in times
                ],
            }
            for address in setup.targets
            if address in rows
        ],
        "unit": unit,
        "digits": 1,
        "top": None,
        "limit": None,
        "day": period.seconds <= DAY.seconds,
    }


def percent_of_plan(test, setup):
    """Tải xuống đạt bao nhiêu phần trăm gói cước. None khi chưa khai gói cước."""
    if test is None or not setup.plan_down or test.down is None:
        return None
    return test.down / setup.plan_down * 100
