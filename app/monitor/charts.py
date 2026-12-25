"""Danh sách biểu đồ. Trình duyệt chỉ gửi tên biểu đồ, truy vấn luôn lấy từ đây."""

import math
import re
import time
from dataclasses import dataclass, field

from alerts.thresholds import NEVER, Thresholds

from .prometheus import query, query_range, quote, series


@dataclass(frozen=True)
class Period:
    key: str
    label: str
    seconds: int
    step: int

    @property
    def note(self):
        """Mỗi điểm trên biểu đồ là trung bình của bao lâu."""
        if self.step < 3600:
            return f"{self.step // 60} phút"
        return f"{self.step // 3600} giờ"


PERIODS = {
    item.key: item
    for item in (
        Period("1h", "1 giờ", 3600, 60),
        Period("24h", "24 giờ", 24 * 3600, 5 * 60),
        Period("7d", "7 ngày", 7 * 24 * 3600, 30 * 60),
        Period("90d", "90 ngày", 90 * 24 * 3600, 6 * 3600),
    )
}
DAY = PERIODS["24h"]


@dataclass(frozen=True)
class Chart:
    key: str
    title: str
    unit: str
    # Từng đường: chữ chú thích, tên số liệu.
    lines: tuple
    # Số liệu có nhiều mục (cổng, ổ đĩa, cảm biến) thì đây là tên nhãn để chọn.
    by: str = ""
    by_title: str = ""
    top: float | None = None
    digits: int = 0
    # Băng thông đổi sang Kbps, Mbps, Gbps cho dễ đọc.
    scaled: bool = False
    metrics: frozenset = field(init=False)

    def __post_init__(self):
        object.__setattr__(self, "metrics", frozenset(metric for _, metric in self.lines))


CHARTS = {
    chart.key: chart
    for chart in (
        Chart("cpu", "CPU", "%", (("CPU", "eve:cpu:percent"),), top=100),
        Chart("ram", "RAM", "%", (("RAM", "eve:ram:percent"),), top=100),
        Chart(
            "port",
            "Băng thông",
            "bps",
            (("Chiều vào", "eve:port:in_bps"), ("Chiều ra", "eve:port:out_bps")),
            by="port",
            by_title="Cổng",
            digits=1,
            scaled=True,
        ),
        Chart(
            "disk",
            "Dung lượng đã dùng",
            "%",
            (("Đã dùng", "eve:disk:percent"),),
            by="disk",
            by_title="Ổ đĩa",
            top=100,
        ),
        Chart("sessions", "Số phiên", "phiên", (("Số phiên", "eve:sessions:count"),)),
        Chart("clients", "Máy đang kết nối Wi-Fi", "máy", (("Số máy", "eve:clients:count"),)),
        Chart(
            "temperature",
            "Nhiệt độ",
            "°C",
            (("Nhiệt độ", "eve:temperature:celsius"),),
            by="name",
            by_title="Cảm biến",
        ),
        Chart("latency", "Thời gian trả lời", "ms", (("Trả lời", "eve:latency:ms"),), digits=1),
    )
}
SCALES = ((1e9, "Gbps"), (1e6, "Mbps"), (1e3, "Kbps"), (1, "bps"))


def scale_of(value):
    """(số chia, đơn vị). 999,96 Kbps làm tròn thành 1 Mbps, không viết 1.000 Kbps."""
    return next((scale for scale in SCALES if value >= scale[0] * 0.9995), SCALES[-1])


def _selector(metric, device_id, chart, item):
    labels = f'device="{int(device_id)}"'
    if chart.by:
        labels += f", {chart.by}={quote(item)}"
    return f"{metric}{{{labels}}}"


def available(device_id, period, now=None):
    """Biểu đồ nào của thiết bị có số liệu trong khoảng này: {tên biểu đồ: [các mục]}."""
    end = int(now or time.time())
    found = {}
    rows = series(f'{{__name__=~"eve:.+", device="{int(device_id)}"}}', end - period.seconds, end)
    for row in rows:
        for chart in CHARTS.values():
            if row["__name__"] in chart.metrics:
                found.setdefault(chart.key, set()).add(row.get(chart.by, "") if chart.by else "")
    return {key: sorted(found[key], key=natural) for key in CHARTS if key in found}


# ESXi chỉ cho biết mã của datastore VMFS qua SNMP, không cho biết tên.
VMFS = re.compile(r"([0-9a-f]{8})-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{12}")


def readable(item):
    """Tên cổng, ổ đĩa, cảm biến để hiện ra trang."""
    found = VMFS.fullmatch(item)
    return f"datastore {found[1]}" if found else item


def natural(text):
    """ether2 đứng trước ether10."""
    parts, number = [], ""
    for letter in text.lower():
        if letter.isdigit() and letter.isascii():
            number += letter
            continue
        if number:
            parts.append((0, int(number), ""))
            number = ""
        parts.append((1, 0, letter))
    if number:
        parts.append((0, int(number), ""))
    return parts


def busiest_port(device_id):
    """Cổng nhiều lưu lượng nhất trong 24 giờ. Không có số liệu thì trả về rỗng."""
    labels = f'device="{int(device_id)}"'
    rows = query(
        f"topk(1, sum by (port) (avg_over_time(eve:port:in_bps{{{labels}}}[1d])"
        f" + avg_over_time(eve:port:out_bps{{{labels}}}[1d])))"
    )
    return rows[0].labels["port"] if rows else ""


def _limit(device_id, chart):
    """Ngưỡng của chính thiết bị này. Thiết bị tắt báo thì không vẽ đường ngưỡng."""
    limits = Thresholds()
    if chart.key == "disk":
        limit = limits.disk(device_id)[1]
    elif chart.key in ("cpu", "ram"):
        limit = limits.percent(chart.key, device_id)
    else:
        return None
    return limit if limit < NEVER else None


def _finite(value):
    return value is not None and math.isfinite(value)


def read(device_id, chart, period, item="", now=None):
    """Số liệu của một biểu đồ, đã chia đều theo thời gian. Lúc không có số liệu là None."""
    end = int(now or time.time()) // period.step * period.step
    times = list(range(end - period.seconds, end + 1, period.step))
    lines = []
    for name, metric in chart.lines:
        expression = _selector(metric, device_id, chart, item)
        if period.step > 60:
            expression = f"avg_over_time({expression}[{period.step}s])"
        rows = query_range(expression, times[0], end, period.step)
        values = rows[0][1] if rows else {}
        lines.append((name, [values.get(moment) for moment in times]))
    unit, divide = chart.unit, 1
    highest = max((v for _, values in lines for v in values if _finite(v)), default=0)
    if chart.scaled:
        divide, unit = scale_of(highest)
    digits = chart.digits
    return {
        "times": times,
        "lines": [
            {
                "name": name,
                "values": [round(v / divide, digits + 1) if _finite(v) else None for v in values],
            }
            for name, values in lines
        ],
        "unit": unit,
        "digits": digits,
        "top": chart.top,
        "limit": _limit(device_id, chart),
        "day": period.seconds <= DAY.seconds,
    }
