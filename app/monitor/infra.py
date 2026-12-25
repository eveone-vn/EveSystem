"""Bộ lưu điện, DHCP, Active Directory: đọc một lần từ Prometheus, dùng chung cho trang thiết bị,
bộ xét cảnh báo, màn hình giám sát.

Active Directory chỉ có số lượng, không có tên tài khoản. Tên chỉ xem ở trang Active Directory.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from django.utils import timezone

from .charts import natural
from .models import DhcpPool
from .prometheus import query

# Tác vụ trên Domain Controller chạy 5 phút một lần, lỡ vài lần liền là có vấn đề.
STALE = timedelta(minutes=30)
# Đồng bộ lỗi quá chừng này mới đáng báo, trễ vài phút là chuyện thường.
SYNC_LATE = timedelta(hours=1)
SYNC_LOST = timedelta(hours=24)
NAMELESS = "chưa đặt tên"


@dataclass
class Ups:
    device_id: int
    on_battery: bool = False
    battery: float | None = None
    minutes: float | None = None
    load: float | None = None
    volts: float | None = None
    model: str = ""

    @property
    def level(self):
        return "danger" if self.on_battery else ""


@dataclass
class Scope:
    device_id: int
    key: str
    name: str
    percent: float
    used: float | None = None
    size: float | None = None
    # MikroTik không cho biết dải rộng bao nhiêu, tính theo cấu hình đã backup.
    is_guess: bool = False
    level: str = ""

    @property
    def shown(self):
        return int(self.percent)


@dataclass
class Partner:
    """Một máy chủ mà Domain Controller này lấy dữ liệu về."""

    name: str
    failures: int = 0
    last: object = None

    def level(self, now=None):
        if self.failures < 2:
            return ""
        age = (now or timezone.now()) - self.last if self.last else None
        if age and age < SYNC_LATE:
            return ""
        return "danger" if age and age >= SYNC_LOST else "warning"


@dataclass
class Directory:
    device_id: int
    domain: str = ""
    locked: int = 0
    checked: object = None
    partners: list = field(default_factory=list)

    def is_stale(self, now=None):
        return not self.checked or (now or timezone.now()) - self.checked > STALE


@dataclass
class Infra:
    ups: dict = field(default_factory=dict)
    # {mã thiết bị: [Scope]}, gần đầy trước.
    scopes: dict = field(default_factory=dict)
    # {mã thiết bị: Directory}
    ad: dict = field(default_factory=dict)


def _time(value):
    return datetime.fromtimestamp(value, tz=timezone.get_current_timezone())


def _ups(values):
    found = {}
    names = {
        "eve:ups:battery_percent": "battery",
        "eve:ups:minutes_left": "minutes",
        "eve:ups:load_percent": "load",
        "eve:ups:input_volts": "volts",
    }
    for row in values["eve:ups:on_battery"]:
        found[row.device_id] = Ups(row.device_id, on_battery=row.value > 0)
    for metric, name in names.items():
        for row in values[metric]:
            if row.device_id in found:
                setattr(found[row.device_id], name, row.value)
    for row in values["eve:ups:info"]:
        if row.device_id in found:
            found[row.device_id].model = row.labels.get("model", "")
    return found


def _forti_name(pool, scope):
    """scope là "số VDOM.số DHCP server". Bản FortiOS cũ không cho biết số server nên là 0."""
    number = scope.rpartition(".")[2]
    names = pool.names if pool else {}
    if number == "0" and len(names) == 1:
        number = next(iter(names))
    if number in names:
        return names[number]
    return f"DHCP server {number}" if number not in ("", "0") else "DHCP server"


def _scopes(values):
    def by_scope(metric):
        return {(r.device_id, r.labels.get("scope", "")): r for r in values[metric]}

    used, size = by_scope("eve:dhcp:used"), by_scope("eve:dhcp:size")
    names = {key: row.labels.get("name", "") for key, row in by_scope("eve:dhcp:info").items()}
    percents = by_scope("eve:dhcp:percent")
    ids = {key for key, _ in percents} | {row.device_id for row in values["eve:dhcp:leases"]}
    pools = {pool.device_id: pool for pool in DhcpPool.objects.filter(device__in=ids)}
    found = defaultdict(list)
    for (device_id, scope), row in percents.items():
        key = (device_id, scope)
        if key in used:
            name = names.get(key) or f"Scope {NAMELESS}"
            counts = {"used": used[key].value, "size": size[key].value if key in size else None}
        else:
            name, counts = _forti_name(pools.get(device_id), scope), {}
        found[device_id].append(Scope(device_id, scope, name, row.value, **counts))
    for row in values["eve:dhcp:leases"]:
        pool = pools.get(row.device_id)
        if pool and pool.size:
            percent = min(100 * row.value / pool.size, 100)
            name = "Các dải DHCP" if len(pool.names) > 1 else "Dải DHCP"
            counts = {"used": row.value, "size": pool.size, "is_guess": True}
            found[row.device_id].append(Scope(row.device_id, "pool", name, percent, **counts))
    for rows in found.values():
        rows.sort(key=lambda scope: (-scope.percent, natural(scope.name)))
    return dict(found)


def _ad(values):
    found = {}
    for row in values["eve:ad:locked"]:
        found[row.device_id] = Directory(
            row.device_id, domain=row.labels.get("domain", ""), locked=int(row.value)
        )
    for row in values["eve:ad:checked"]:
        if row.device_id in found:
            found[row.device_id].checked = _time(row.value)
    partners = {}
    for row in values["eve:ad:replication_failures"]:
        if row.device_id in found:
            partner = Partner(row.labels.get("partner", ""), int(row.value))
            partners[row.device_id, partner.name] = partner
            found[row.device_id].partners.append(partner)
    for row in values["eve:ad:replication_last"]:
        partner = partners.get((row.device_id, row.labels.get("partner", "")))
        # 0 là chưa đồng bộ được lần nào.
        if partner and row.value > 0:
            partner.last = _time(row.value)
    for directory in found.values():
        directory.partners.sort(key=lambda partner: (-partner.failures, natural(partner.name)))
    return found


def sort_out(rows):
    """Từ các dòng eve:ups, eve:dhcp, eve:ad của Prometheus."""
    values = defaultdict(list)
    for row in rows:
        values[row.labels["__name__"]].append(row)
    return Infra(_ups(values), _scopes(values), _ad(values))


def read(only=""):
    """only: chỉ lấy một thiết bị, dạng device="5"."""
    chosen = f", {only}" if only else ""
    return sort_out(query(f'{{__name__=~"eve:(ups|dhcp|ad):.+"{chosen}}}'))
