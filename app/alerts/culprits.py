"""Tìm máy làm lưu lượng tăng: cộng dung lượng từng máy trong nhật ký tường lửa đúng lúc đó."""

import ipaddress
from collections import defaultdict
from dataclasses import dataclass
from datetime import timedelta

from diagram.models import Link
from inventory.models import Device
from ipam.models import ArpSeen, IpAddress
from logs import store
from logs.views import owners

from .flows import MINUTES

SHOWN = 5
INSIDE = [
    ipaddress.ip_network(text)
    for text in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")
]


@dataclass
class Host:
    address: str
    size: float
    share: float = 0
    peer: str = ""
    device: Device | None = None
    mac: str = ""
    switch: Device | None = None
    port: str = ""


def _address(text):
    try:
        address = ipaddress.ip_address(text)
    except ValueError:
        return None
    return None if getattr(address, "scope_id", None) else address


def _is_inside(text):
    address = _address(text)
    return address is not None and any(address in network for network in INSIDE)


def _where(device):
    """(switch, cổng) mà thiết bị này đang cắm vào, theo sơ đồ."""
    for link in Link.objects.shown().of_device(device).select_related("a", "b"):
        _, other, port = link.other(device.pk)
        if other.kind == Device.Kind.SWITCH and port:
            return other, port
    return None, ""


def window(incident):
    start = incident.started_at
    return start, start + timedelta(minutes=MINUTES)


def firewalls(site_id):
    """Địa chỉ gửi nhật ký của tường lửa ở địa điểm này."""
    rows = Device.objects.filter(site=site_id, kind=Device.Kind.FIREWALL, is_active=True)
    own = rows.exclude(mgmt_ip=None).values_list("mgmt_ip", flat=True)
    more = IpAddress.objects.filter(device__in=rows).values_list("address", flat=True)
    return tuple(sorted({*map(str, own), *map(str, more)}))


def hosts(incident):
    """Các máy trong mạng dùng nhiều nhất, nhiều trước. Có thể raise store.StoreDown, TooWide."""
    addresses = firewalls(incident.site_id)
    if not addresses:
        return []
    start, end = map(store.stamp, window(incident))
    sizes, peers = defaultdict(float), defaultdict(lambda: defaultdict(float))
    for source, target, size in store.talkers(store.Look(start, end, addresses=addresses)):
        # Kết nối từ Internet vào thì máy trong mạng là đầu nhận.
        inside, outside = (source, target) if _is_inside(source) else (target, source)
        # Dòng syslog có thể bị giả mạo, chỗ ghi IP lại là chữ khác.
        if _address(inside) is None:
            continue
        sizes[inside] += size
        peers[inside][outside] += size
    total = sum(sizes.values())
    if not total:
        return []
    known = owners()
    top = sorted(sizes, key=sizes.get, reverse=True)[:SHOWN]
    seen = ArpSeen.objects.filter(site=incident.site_id, address__in=top)
    macs = dict(seen.values_list("address", "mac"))
    found = []
    for address in top:
        host = Host(address, sizes[address], sizes[address] / total * 100)
        host.peer = max(peers[address], key=peers[address].get)
        host.device, host.mac = known.get(address), macs.get(address, "")
        if host.device:
            host.switch, host.port = _where(host.device)
        found.append(host)
    return found
