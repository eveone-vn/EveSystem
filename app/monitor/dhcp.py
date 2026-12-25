"""Đọc phần DHCP server trong cấu hình đã backup của MikroTik, FortiGate."""

import ipaddress
import logging

from connect.models import DeviceAccount
from hardening.parse import FortiConfig, MikrotikConfig

from .models import DhcpPool

log = logging.getLogger("eve.monitor")

Platform = DeviceAccount.Platform


def _width(text):
    """Số địa chỉ trong 192.168.1.10-192.168.1.99, 192.168.1.0/24 hoặc một địa chỉ."""
    first, _, last = text.strip().partition("-")
    try:
        if last:
            return max(int(ipaddress.ip_address(last)) - int(ipaddress.ip_address(first)) + 1, 0)
        return ipaddress.ip_network(first, strict=False).num_addresses
    except (ValueError, TypeError):
        return 0


def _mikrotik(text):
    config = MikrotikConfig(text)
    sizes = {
        row.get("name"): sum(_width(part) for part in row.get("ranges").split(","))
        for row in config.commands
        if row.menu == "ip pool" and row.verb == "add"
    }
    names, pools = {}, set()
    for row in config.commands:
        if row.menu == "ip dhcp-server" and row.verb == "add" and row.is_on:
            name = row.get("name") or row.get("interface")
            names[name] = name
            pools.add(row.get("address-pool"))
    # Hai server dùng chung một dải thì chỉ tính một lần.
    return sum(sizes.get(pool, 0) for pool in pools) or None, names


def _fortigate(text):
    names, repeated = {}, set()
    for row in FortiConfig(text).edits("system dhcp server"):
        if row.get("status") == "disable":
            continue
        # Nhiều VDOM thì số thứ tự trùng nhau, không biết là của VDOM nào.
        if row.name in names:
            repeated.add(row.name)
        names[row.name] = row.get("interface") or f"DHCP server {row.name}"
    return None, {key: name for key, name in names.items() if key not in repeated}


READERS = {Platform.MIKROTIK: _mikrotik, Platform.FORTIGATE: _fortigate}


def learn(device, platform, text):
    """Gọi sau mỗi lần cất cấu hình. Đọc hỏng thì ghi nhật ký, việc cất cấu hình vẫn phải xong."""
    reader = READERS.get(platform)
    if not reader:
        return
    try:
        size, names = reader(text)
    except (ValueError, KeyError, IndexError) as error:
        log.warning("Không đọc được phần DHCP của thiết bị số %s: %s", device.pk, error)
        return
    if not names:
        DhcpPool.objects.filter(device=device).delete()
        return
    values = {"size": size, "names": names}
    DhcpPool.objects.update_or_create(device=device, defaults=values)
