"""Cổng của switch, router, tường lửa: vẽ mặt trước, tìm cổng cần xem.

Thiết bị chỉ trả lời về các cổng đang bật. Số cổng thiếu trong dãy thường là cổng đã tắt.
"""

import re
from collections import defaultdict
from dataclasses import dataclass, field

from diagram.models import Link, port_key
from inventory.models import Device

from .charts import natural
from .status import Port, ports_of

KINDS = (Device.Kind.SWITCH, Device.Kind.ROUTER, Device.Kind.FIREWALL)

# Tên cổng của Cisco, Ruijie, Aruba, UniFi, FortiGate, MikroTik. Tên khác không vẽ, chỉ ghi ở bảng.
NAME = re.compile(r"([a-z][a-z-]*)?[ ]?(\d+(?:/\d+)*)(?:[-_ ].*)?", re.IGNORECASE)
COPPER = set(
    "gi gigabitethernet fa fastethernet tw twogigabitethernet eth ethernet ether port wan "
    "internal lan".split()
)
FIBER = set(
    "te tengigabitethernet twe twentyfivegige fo fortygigabitethernet hu hundredgige "
    "sfp sfp-sfpplus sfpplus qsfp qsfpplus combo xe".split()
)
MAX_GAP = 60
SLOW = 1e9

# Toạ độ trong hình mặt trước.
TITLE, PITCH, EVERY, BREAK, FIBER_PITCH = 132, 44, 6, 12, 56
TOP, BOTTOM, HEIGHT = 34, 84, 150


@dataclass
class Socket:
    """Một ổ cắm trên mặt trước."""

    number: str
    name: str
    is_fiber: bool
    port: Port | None = None
    to: str = ""
    level: str = "off"
    text: str = ""
    x: int = 0
    is_top: bool = True

    @property
    def y(self):
        return TOP if self.is_top else BOTTOM

    @property
    def label_y(self):
        return TOP - 8 if self.is_top else BOTTOM + 48


@dataclass
class Face:
    """Mặt trước của một máy, hoặc một máy trong stack."""

    number: str
    sockets: list
    width: int = 0
    height: int = HEIGHT


@dataclass
class Row:
    """Một dòng ở bảng cổng."""

    port: Port
    level: str
    text: str
    to: str = ""
    link: Device | None = None


@dataclass
class Board:
    faces: list = field(default_factory=list)
    rows: list = field(default_factory=list)
    # Khai trên sơ đồ là có dây nhưng thiết bị không trả lời về cổng đó.
    silent: list = field(default_factory=list)

    @property
    def alerts(self):
        order = {"danger": 0, "warning": 1}
        rows = [row for row in [*self.rows, *self.silent] if row.level in order]
        return sorted(rows, key=lambda row: order[row.level])

    @property
    def total(self):
        return len(self.rows)

    @property
    def up(self):
        return sum(row.port.is_up is not False for row in self.rows)

    @property
    def level(self):
        return self.alerts[0].level if self.alerts else "ok" if self.rows else ""


def split(name):
    """(tên trước số, [các số]) của cổng vẽ được, không thì None."""
    match = NAME.fullmatch(name.strip())
    if not match:
        return None
    word = (match[1] or "").lower()
    if word and word not in COPPER and word not in FIBER:
        return None
    return match[1] or "", match[2].split("/")


def judge(port, link):
    """(mức, chữ) của một cổng. link là thiết bị sơ đồ ghi đang cắm vào cổng này."""
    if port.is_up is False:
        if link:
            return "danger", "Mất tín hiệu"
        return "", "Chưa cắm dây"
    if port.errors:
        return "danger" if port.errors >= 1 else "warning", "Có gói lỗi"
    parts = split(port.name)
    is_fast = parts and parts[0].lower() in ("fa", "fastethernet")
    if port.speed_bps and port.speed_bps < SLOW and not is_fast:
        return "warning", f"Nối ở {port.speed_bps / 1e6:.0f} Mbps"
    return "ok", "Đang nối"


def _ends(links, device_id):
    """{tên cổng rút gọn: (tên cổng, thiết bị đầu kia)} khai trên sơ đồ."""
    found = {}
    for link in links:
        for mine, port, other in (
            (link.a_id, link.a_port, link.b),
            (link.b_id, link.b_port, link.a),
        ):
            if mine == device_id and port and link.kind != Link.Kind.VPN:
                found[port_key(port)] = (port, other)
    return found


def _is_fiber(word, numbers, has_main):
    # Cisco, Ruijie: khe mở rộng 1/1/x chứa module quang, kể cả khi tên cổng là Gi.
    return word.lower() in FIBER or (has_main and len(numbers) == 3 and numbers[1] != "0")


def _faces(rows):
    groups = defaultdict(list)
    for row in rows:
        if parts := split(row.port.name):
            word, numbers = parts
            groups[numbers[0] if len(numbers) == 3 else ""].append((word, numbers, row))
    # Cổng quản trị riêng như Fa0 không phải một máy trong stack.
    biggest = max(map(len, groups.values()), default=0)
    groups = {key: rows for key, rows in groups.items() if len(rows) > 1 or biggest < 2}
    is_stack = sum(key != "" for key in groups) > 1
    return [
        _face(key if is_stack else "", members)
        for key, members in sorted(groups.items(), key=lambda item: natural(item[0]))
    ]


def _face(number, members):
    has_main = any(len(numbers) == 3 and numbers[1] == "0" for _, numbers, _ in members)
    lines = defaultdict(dict)
    for word, numbers, row in members:
        key = (_is_fiber(word, numbers, has_main), word, tuple(numbers[:-1]))
        lines[key][int(numbers[-1])] = row
    sockets, x = [], TITLE
    for (is_fiber, word, head), found in sorted(lines.items()):
        low, high = min(found), max(found)
        numbers = range(min(low, 1), high + 1) if high <= MAX_GAP else sorted(found)
        pitch = FIBER_PITCH if is_fiber else PITCH
        for at, index in enumerate(numbers):
            row = found.get(index)
            name = word + "/".join([*head, str(index)])
            column = at // 2
            sockets.append(
                Socket(
                    str(index),
                    row.port.name if row else name,
                    is_fiber,
                    port=row.port if row else None,
                    to=row.to if row else "",
                    level=row.level or "down" if row else "off",
                    text=row.text if row else "Không có số liệu, thường là cổng đã tắt",
                    x=x + column * pitch + (0 if is_fiber else column // EVERY * BREAK),
                    is_top=at % 2 == 0,
                )
            )
        x = sockets[-1].x + pitch + 20
    return Face(number, sockets, x + 4)


def _board(device_id, ports, links):
    ends = _ends(links, device_id)
    board = Board()
    for port in ports:
        _, other = ends.pop(port_key(port.name), ("", None))
        level, text = judge(port, other)
        board.rows.append(Row(port, level, text, other.name if other else port.alias, other))
    if ports:
        for name, other in ends.values():
            text = "Sơ đồ ghi có dây, không thấy cổng"
            board.silent.append(Row(Port(name), "warning", text, other.name, other))
    board.faces = _faces(board.rows)
    return board


def boards(ids):
    """{mã thiết bị: Board} của các thiết bị đọc được cổng."""
    found = ports_of(ids)
    links = defaultdict(list)
    for link in Link.objects.shown().select_related("a", "b"):
        for key in {link.a_id, link.b_id} & found.keys():
            links[key].append(link)
    return {key: _board(key, ports, links[key]) for key, ports in found.items()}


def declared(device):
    """Các dây khai trên sơ đồ, dùng khi thiết bị chưa có số liệu cổng."""
    links = Link.objects.shown().of_device(device).select_related("a", "b")
    return sorted(_ends(links, device.pk).values(), key=lambda row: natural(row[0]))
