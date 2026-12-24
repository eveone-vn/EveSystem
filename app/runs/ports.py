"""Chặn lệnh cắt mạng vào nhầm cổng nối giữa các thiết bị mạng (uplink, trunk)."""

import re

from diagram.models import Link, Neighbour, port_key
from inventory.models import Device

Kind = Device.Kind
NETWORK = {Kind.FIREWALL, Kind.ROUTER, Kind.SWITCH, Kind.WIFI}
ENTER = re.compile(r'(?:interface|edit) "?([^"]+)"?')
# Tắt cổng, đổi VLAN. Bật cổng, đổi mô tả thì không làm mất mạng.
CUTS = re.compile(r"shutdown|set status down|(?:no )?(?:switchport access vlan|vlan access)\b.*")
MIKROTIK = re.compile(r"/interface disable (.+)")


def cut_ports(command):
    """Những cổng mà lệnh này tắt hoặc đổi VLAN."""
    port, found = "", []
    for line in command.split("\n"):
        if direct := MIKROTIK.fullmatch(line):
            found.append(direct[1])
        elif enter := ENTER.fullmatch(line):
            port = enter[1]
        elif port and CUTS.fullmatch(line):
            found.append(port)
    return found


def refusal(device, lines):
    """Vì sao không được làm trên các cổng này. Chuỗi rỗng là được."""
    ports = {port_key(port): port for line in lines for port in cut_ports(line["command"])}
    if not ports:
        return ""
    for link in Link.objects.shown().of_device(device).select_related("a", "b"):
        mine, other, _ = link.other(device.pk)
        if other.kind in NETWORK and port_key(mine) in ports:
            return f"Cổng {mine} đang nối tới {other.name}, tắt hoặc đổi VLAN sẽ mất mạng phía sau"
    for row in Neighbour.objects.filter(device=device, is_ignored=False):
        if port_key(row.port) in ports:
            return (
                f"LLDP thấy cổng {row.port} đang nối với {row.name or row.address or 'thiết bị lạ'}"
                ". Nếu không phải switch, router thì bỏ qua gợi ý này ở Sơ đồ mạng rồi chạy lại"
            )
    return ""
