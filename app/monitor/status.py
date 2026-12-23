"""Tình trạng hiện tại của thiết bị, đọc từ Prometheus."""

from collections import defaultdict
from dataclasses import dataclass, field

from alerts.thresholds import Thresholds

from . import forecast
from .charts import natural, readable
from .models import Monitor
from .prometheus import query

# Mất kết nối khi đủ 90 giây không có lần nào trả lời. Máy chủ Windows thường chặn ping
# nên đọc được số liệu cũng tính là còn kết nối.
REACHABLE = (
    'max by (device) (max_over_time(probe_success{job="ket-noi"%(one)s}[90s])'
    ' or max_over_time(up{job=~"snmp|agent"%(one)s}[90s]))'
)
PARTS = {
    "disk": "Ổ cứng",
    "disk-health": "Sức khoẻ ổ cứng",
    "raid": "RAID",
    "system": "Hệ thống",
    "power": "Nguồn",
    "fan": "Quạt",
    "sensor": "Cảm biến",
    "ha": "Đồng bộ HA",
    "battery": "Pin của card RAID",
    "memory": "Thanh RAM",
    "ap": "Access Point",
}


def reachable():
    """{mã thiết bị: còn kết nối hay không}. Thiết bị chưa có số liệu thì không có mặt."""
    return {row.device_id: row.value > 0 for row in query(REACHABLE % {"one": ""})}


@dataclass
class Disk:
    name: str
    percent: float
    used: float = 0
    size: float = 0
    device: object = None
    # Ngưỡng Cảnh báo, Khẩn cấp của thiết bị này.
    limits: tuple = (80, 90)
    forecast: object = None

    @property
    def title(self):
        return readable(self.name)

    @property
    def level(self):
        warning, critical = self.limits
        if self.percent >= critical:
            return "danger"
        return "warning" if self.percent >= warning else ""

    @property
    def shown(self):
        # Làm tròn xuống: 89,6% mà ghi 90% thì tưởng đã vượt ngưỡng.
        return int(self.percent)


@dataclass
class Port:
    name: str
    alias: str = ""
    is_up: bool | None = None
    in_bps: float | None = None
    out_bps: float | None = None
    speed_bps: float | None = None
    errors: float = 0


@dataclass
class Now:
    """Mọi số liệu hiện có của một thiết bị."""

    online: bool | None = None
    # Còn kết nối nhưng SNMP hoặc agent không trả lời.
    is_unread: bool = False
    uptime: float | None = None
    latency: float | None = None
    availability: float | None = None
    version: str = ""
    cpu: float | None = None
    ram: float | None = None
    clients: float | None = None
    disks: list = field(default_factory=list)
    hardware: list = field(default_factory=list)
    vpns: list = field(default_factory=list)
    services: list = field(default_factory=list)
    ports: list = field(default_factory=list)

    @property
    def broken(self):
        return [item for item in self.hardware if item["state"]]

    @property
    def fine(self):
        return [item for item in self.hardware if not item["state"]]

    @property
    def ports_down(self):
        return sum(port.is_up is False for port in self.ports)


def of_device(device_id):
    chosen = f'device="{int(device_id)}"'
    values = defaultdict(list)
    for row in query(f'{{__name__=~"eve:.+", {chosen}}}'):
        values[row.labels["__name__"]].append(row)

    def single(name):
        return values[name][0].value if values[name] else None

    now = Now(
        uptime=single("eve:uptime:seconds"),
        latency=single("eve:latency:ms"),
        cpu=single("eve:cpu:percent"),
        ram=single("eve:ram:percent"),
        clients=single("eve:clients:count"),
    )
    if values["eve:version:info"]:
        now.version = values["eve:version:info"][0].labels["version"]
    for row in query(REACHABLE % {"one": f", {chosen}"}):
        now.online = row.value > 0
    for row in query(f'max(max_over_time(up{{job=~"snmp|agent", {chosen}}}[3m]))'):
        now.is_unread = bool(now.online) and not row.value
    for row in query(f"100 * avg_over_time(eve:reachable:bool{{{chosen}}}[1d])"):
        now.availability = row.value
    used = {row.labels["disk"]: row.value for row in values["eve:disk:used_bytes"]}
    size = {row.labels["disk"]: row.value for row in values["eve:disk:size_bytes"]}
    limits = Thresholds().disk(device_id)
    guesses = {}
    if values["eve:disk:percent"]:
        guesses = forecast.of_devices([device_id]).get(device_id, {})
    now.disks = [
        Disk(
            name,
            row.value,
            used.get(name, 0),
            size.get(name, 0),
            limits=limits,
            forecast=guesses.get(name),
        )
        for row in values["eve:disk:percent"]
        for name in [row.labels["disk"]]
    ]
    now.disks.sort(key=lambda disk: natural(disk.name))
    now.hardware = [
        {
            "part": PARTS.get(row.labels["part"], row.labels["part"]),
            "name": row.labels.get("name", ""),
            "state": int(row.value),
        }
        for row in values["eve:hardware:state"]
    ]
    now.hardware.sort(key=lambda item: (-item["state"], item["part"], natural(item["name"])))
    now.vpns = [
        {"name": row.labels["name"], "is_up": row.value > 0} for row in values["eve:vpn:up"]
    ]
    now.vpns.sort(key=lambda item: (item["is_up"], natural(item["name"])))
    now.services = sorted(row.labels["name"] for row in values["eve:service:stopped"])
    now.ports = _ports(values, chosen)
    return now


def _ports(values, chosen):
    ports = {}
    fields = {
        "eve:port:in_bps": "in_bps",
        "eve:port:out_bps": "out_bps",
        "eve:port:speed_bps": "speed_bps",
        "eve:port:errors_per_second": "errors",
        "eve:port:up": "is_up",
    }
    for metric, name in fields.items():
        for row in values[metric]:
            port = ports.setdefault(row.labels["port"], Port(row.labels["port"]))
            setattr(port, name, row.value > 0 if name == "is_up" else row.value)
    if ports:
        for row in query(f'ifAlias{{{chosen}, ifAlias!=""}}'):
            port = ports.get(row.labels.get("ifName"))
            if port:
                port.alias = row.labels["ifAlias"]
    return sorted(ports.values(), key=lambda port: natural(port.name))


# Phần dưới dùng cho trang Tổng quan: gộp nhiều thiết bị.


def watched():
    """Thiết bị đang được giám sát, theo mã."""
    rows = Monitor.objects.running().select_related("device__site")
    return {row.device_id: row.device for row in rows}


def highest(metric, count):
    """Thiết bị có số liệu cao nhất: [(thiết bị, giá trị)]."""
    devices = watched()
    rows = [row for row in query(metric) if row.device_id in devices]
    rows.sort(key=lambda row: -row.value)
    return [(devices[row.device_id], row.value) for row in rows[:count]]


def fullest_disks(count):
    devices = watched()
    limits = Thresholds()
    rows = [
        Disk(
            row.labels["disk"],
            row.value,
            device=devices[row.device_id],
            limits=limits.disk(row.device_id),
        )
        for row in query("eve:disk:percent")
        if row.device_id in devices
    ]
    rows.sort(key=lambda disk: -disk.percent)
    rows = rows[:count]
    if rows:
        guesses = forecast.of_devices({disk.device.pk for disk in rows})
        for disk in rows:
            disk.forecast = guesses.get(disk.device.pk, {}).get(disk.name)
    return rows


def broken_parts():
    devices = watched()
    rows = [row for row in query("eve:hardware:state > 0") if row.device_id in devices]
    rows.sort(key=lambda row: (-row.value, devices[row.device_id].name))
    return [
        {
            "device": devices[row.device_id],
            "part": PARTS.get(row.labels["part"], row.labels["part"]),
            "name": row.labels.get("name", ""),
            "state": int(row.value),
        }
        for row in rows
    ]


def by_site():
    """Từng địa điểm: bao nhiêu thiết bị còn kết nối, thiết bị nào mất kết nối."""
    online = reachable()
    sites = {}
    for device in watched().values():
        place = sites.setdefault(
            device.site_id,
            {"site": device.site, "total": 0, "online": 0, "lost": [], "unknown": []},
        )
        place["total"] += 1
        state = online.get(device.pk)
        if state:
            place["online"] += 1
        else:
            place["unknown" if state is None else "lost"].append(device)
    return sorted(sites.values(), key=lambda place: (not place["lost"], place["site"].name))
