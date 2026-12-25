"""Lưu lượng của từng cổng so với mức thường cùng giờ của các ngày trước.

Prometheus tính sẵn mức thường (nhóm muc-thuong trong rules.yml). Lưu lượng lúc này lấy mức mà
8 phần 10 thời gian của 10 phút qua đều đạt, nên một đợt tăng vài phút không bị báo.
"""

import math
import time
from dataclasses import dataclass
from datetime import timedelta

from diagram.models import Link, port_key
from inventory.models import Device
from monitor.prometheus import query, query_range

from .models import NormalFlow

MINUTES = 10
LEARN_DAYS = 7
# Bấm Bình thường thì chấp nhận mức đó tới khi máy đã tự học được nó.
ACCEPTED_FOR = timedelta(days=LEARN_DAYS + 1)
# Xuống dưới chừng này của ngưỡng mới tính là hết, để không báo đi báo lại quanh ngưỡng.
CALM = 2 / 3
WAYS = {"in": "vào", "out": "ra"}
KINDS = (Device.Kind.SWITCH, Device.Kind.ROUTER, Device.Kind.FIREWALL)
NETWORK = {*KINDS, Device.Kind.WIFI}
SHOWN = 8
DAY = 24 * 3600


@dataclass(frozen=True)
class Flow:
    device_id: int
    port: str
    way: str
    bps: float
    usual: float

    @property
    def times(self):
        return self.bps / self.usual if self.usual else math.inf

    @property
    def extra(self):
        return self.bps - self.usual

    def is_over(self, times, floor):
        return self.bps >= floor and self.bps >= times * self.usual


def read(now):
    """Mọi cổng đã có mức thường. Cổng còn đang học thì không có mặt."""
    usual = {
        (row.device_id, row.labels.get("port", ""), row.labels.get("way")): row.value
        for row in query("last_over_time(eve:port:usual_bps[15m])")
    }
    for row in NormalFlow.objects.filter(at__gt=now - ACCEPTED_FOR):
        key = row.device_id, row.port, row.way
        if key in usual:
            usual[key] = max(usual[key], row.bps)
    found = []
    for way in WAYS:
        for row in query(f"quantile_over_time(0.2, eve:port:{way}_bps[{MINUTES}m])"):
            key = row.device_id, row.labels.get("port", ""), way
            if key in usual:
                found.append(Flow(*key, row.value, usual[key]))
    return found


def days_left(now=None):
    """Còn bao nhiêu ngày nữa mới học xong. 0 là đã học đủ."""
    end = int(now or time.time())
    rows = query_range("count(eve:port:in_bps)", end - LEARN_DAYS * DAY, end, DAY)
    oldest = min(rows[0][1], default=end) if rows else end
    return max(0, LEARN_DAYS - round((end - oldest) / DAY))


def other_ends(device_ids):
    """{(mã thiết bị, tên cổng rút gọn): thiết bị ở đầu kia} khai trên sơ đồ."""
    found = {}
    links = Link.objects.shown().exclude(kind=Link.Kind.VPN).select_related("a", "b")
    for link in links:
        for device_id, port, other in (
            (link.a_id, link.a_port, link.b),
            (link.b_id, link.b_port, link.a),
        ):
            if port and device_id in device_ids:
                found[device_id, port_key(port)] = other
    return found


def nearest(rows, ends, kinds):
    """Xếp cổng gần máy gây ra nhất lên đầu.

    Một máy tải nhiều làm tăng lưu lượng ở mọi cổng trên đường đi. Cổng switch không nối tới
    thiết bị mạng khác là gần máy đó nhất, sau đó mới tới cổng tăng nhiều nhất.
    """

    def order(row):
        other = ends.get((row.device_id, port_key(row.port)))
        is_uplink = other is not None and other.kind in NETWORK
        is_far = is_uplink or kinds.get(row.device_id) != Device.Kind.SWITCH
        return is_far, -row.extra

    return sorted(rows, key=order)


def describe(rows, ends, names):
    """Số liệu giữ lại cùng sự cố, để lịch sử vẫn đọc được khi Prometheus đã xoá số cũ."""
    found = []
    for row in rows[:SHOWN]:
        other = ends.get((row.device_id, port_key(row.port)))
        found.append(
            {
                "device": row.device_id,
                "name": names.get(row.device_id, ""),
                "port": row.port,
                "way": row.way,
                "bps": round(row.bps),
                "usual": round(row.usual),
                "to": other.name if other else "",
            }
        )
    return found
