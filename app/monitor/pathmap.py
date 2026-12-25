"""Đường kết nối rút gọn: Internet, cửa ngõ, core switch, từng nhánh. Hỏng đoạn nào thấy ngay.

Đường nối lấy từ Sơ đồ mạng. Mỗi nhánh gộp mọi thứ nằm phía sau nó, lấy tình trạng xấu nhất.
"""

from collections import deque
from dataclasses import dataclass

from alerts.models import Level
from diagram.health import SHORT
from diagram.models import InternetLine, Link, ServerRole, port_key
from inventory.models import Device

WIDTH, HEIGHT = 480, 330
# Cột bên trái, cửa ngõ, core, cột nhánh bên phải.
LEFT, GATE, CORE, RIGHT = 46, 152, 254, 354
BRANCHES = 4
SITES = 3
NAME = 15
# Càng về sau càng nặng, dùng để lấy tình trạng xấu nhất.
WEIGHT = {"": 0, "ok": 1, "warning": 2, "danger": 3}
ICONS = {
    Device.Kind.OTHER: "server",
    Device.Kind.MODULE: "module",
}


@dataclass
class Node:
    x: int
    y: int
    icon: str
    name: str
    text: str
    level: str
    url: str = ""
    # Các nhánh xếp dọc sát nhau nên chữ nằm bên phải hình tròn.
    is_side: bool = False

    @property
    def label(self):
        most = NAME - 2 if self.is_side else NAME
        return self.name if len(self.name) <= most else f"{self.name[: most - 1]}…"


@dataclass
class Edge:
    path: str
    level: str
    is_vpn: bool = False


@dataclass
class Map:
    nodes: list
    edges: list
    title: str
    # Thiết bị cùng địa điểm nhưng chưa khai đường nối tới cửa ngõ.
    loose: int

    @property
    def view(self):
        """Khung nhìn. Ít nút thì vẫn giữ cỡ hình, chỉ dời nút vào giữa."""
        across = [node.x for node in self.nodes]
        # Chữ của nhánh nằm bên phải hình nên chiếm thêm chỗ.
        right = max(node.x + (80 if node.is_side else 0) for node in self.nodes)
        down = [node.y for node in self.nodes]
        x = (min(across) + right - WIDTH) // 2
        y = (min(down) + max(down) + 14 - HEIGHT) // 2
        return f"{x} {y} {WIDTH} {HEIGHT}"

    @property
    def spoken(self):
        """Câu đọc thay cho hình."""
        bad = [f"{node.name} {node.text.lower()}" for node in self.nodes if WEIGHT[node.level] > 1]
        return f"{self.title}: {', '.join(bad) if bad else 'mọi đoạn đều đang tốt'}"


def _curve(a, b):
    middle = (a.x + b.x) / 2
    return f"M{a.x} {a.y}C{middle} {a.y} {middle} {b.y} {b.x} {b.y}"


def _drop(a, b):
    """Đường VPN đi từ dưới cửa ngõ xuống hàng địa điểm."""
    x, y = a.x + (b.x - a.x) / 9, a.y + 58
    return f"M{x:.0f} {y}C{x:.0f} {y + 34} {b.x} {b.y - 54} {b.x} {b.y - 22}"


def _spread(count, first, last):
    if count == 1:
        return [round((first + last) / 2)]
    return [round(first + index * (last - first) / (count - 1)) for index in range(count)]


class _Reader:
    def __init__(self, desk):
        self.desk = desk
        self.worst = {}
        # incidents xếp Khẩn cấp trước nên lần gặp đầu tiên là nặng nhất.
        for row in desk.incidents:
            self.worst.setdefault(row.device_id, row)
        self.cpu = {row.device_id: row.value for row in desk._mine("eve:cpu:percent")}

    def state(self, device):
        """(mức, chữ ngắn)."""
        key = device.pk
        if self.desk.online.get(key) is False:
            return "danger", "Mất kết nối"
        if row := self.worst.get(key):
            level = "danger" if row.level == Level.CRITICAL else "warning"
            return level, SHORT.get(row.kind, row.get_kind_display())
        if self.desk.online.get(key):
            return "ok", f"{self.cpu[key]:.0f}% CPU" if key in self.cpu else "Đang tốt"
        return "", "Chưa có số liệu" if key in self.desk.devices else "Chưa giám sát"

    def node(self, device, x, y, behind=(), is_side=False):
        level, text = self.state(device)
        states = [self.state(row) for row in behind]
        bad = [state for state in states if WEIGHT[state[0]] > WEIGHT["ok"]]
        if bad and WEIGHT[level] <= WEIGHT["ok"]:
            level = max((state[0] for state in bad), key=WEIGHT.get)
            text = f"{len(bad)} máy sau có lỗi"
        elif behind and level == "ok":
            text = f"{len(behind)} thiết bị sau"
        icon = ICONS.get(device.kind, device.kind)
        return Node(x, y, icon, device.name, text, level, device.get_absolute_url(), is_side)


def build(desk):
    """None là chưa đủ dữ liệu: chưa có cửa ngõ hoặc cửa ngõ chưa có đường nối nào."""
    if not desk.gateways:
        return None
    gateway = desk.gateways[0]
    near, vpns, devices = {}, [], {gateway.pk: gateway}
    for link in Link.objects.shown().select_related("a__site", "b__site"):
        if link.kind == Link.Kind.VPN:
            if gateway.pk in (link.a_id, link.b_id):
                vpns.append(link)
            continue
        if link.a.site_id == link.b.site_id == gateway.site_id:
            devices |= {link.a_id: link.a, link.b_id: link.b}
            near.setdefault(link.a_id, []).append(link.b_id)
            near.setdefault(link.b_id, []).append(link.a_id)
    if not near.get(gateway.pk) and not vpns:
        return None
    parent, order = {gateway.pk: None}, []
    waiting = deque([gateway.pk])
    while waiting:
        key = waiting.popleft()
        order.append(key)
        for other in dict.fromkeys(near.get(key, [])):
            if other not in parent:
                parent[other] = key
                waiting.append(other)
    children = {key: [k for k in order if parent[k] == key] for key in order}

    def below(key):
        found = list(children[key])
        for one in found:
            found += children[one]
        return found

    # Máy ảo không có dây mạng riêng, nằm sau máy chủ đang chạy nó.
    guests = {}
    roles = ServerRole.objects.filter(host__in=order, device__is_active=True)
    for role in roles.select_related("device"):
        guests.setdefault(role.host_id, []).append(role.device)

    def behind(key):
        rows = [devices[one] for one in below(key)]
        return rows + [guest for one in (key, *below(key)) for guest in guests.get(one, [])]

    reader = _Reader(desk)
    middle = 108 if vpns else 150
    top = reader.node(gateway, GATE, middle)
    nodes, edges = [], []
    lines = list(InternetLine.objects.filter(device=gateway).order_by("name"))[:2]
    ports = {}
    if lines:
        rows = desk._mine("eve:port:up")
        ports = {
            port_key(row.labels["port"]): row.value > 0
            for row in rows
            if row.device_id == gateway.pk
        }
    spots = _spread(len(lines), middle - 52, middle + 52) if lines else []
    for line, y in zip(lines, spots, strict=True):
        is_up = ports.get(port_key(line.port)) if line.port else None
        level = {True: "ok", False: "danger", None: ""}[is_up]
        text = "Đang đứt" if is_up is False else line.speed or line.port or "Internet"
        node = Node(LEFT, y, "internet", line.name, text, level)
        nodes.append(node)
        edges.append(Edge(_curve(node, top), level))
    # Core là thiết bị nối thẳng với cửa ngõ, có nhiều nhánh phía sau nhất.
    first = children[gateway.pk]
    core = max(first, key=lambda key: len(children[key]), default=None)
    heads = [(key, top) for key in first]
    if core is not None and children[core]:
        center = reader.node(devices[core], CORE, middle)
        nodes.append(center)
        edges.append(Edge(_curve(top, center), center.level))
        heads = [(key, center) for key in children[core]]
        heads += [(key, top) for key in first if key != core]
    branches = [
        (reader.node(devices[key], RIGHT, 0, behind(key), is_side=True), start)
        for key, start in heads
    ]
    branches.sort(key=lambda row: -WEIGHT[row[0].level])
    if len(branches) > BRANCHES:
        rest = branches[BRANCHES - 1 :]
        level = max((node.level for node, _ in rest), key=WEIGHT.get)
        name = f"{len(rest)} nhánh khác"
        more = Node(RIGHT, 0, "more", name, "Mở sơ đồ để xem", level, is_side=True)
        branches = [*branches[: BRANCHES - 1], (more, rest[0][1])]
    if branches:
        spots = _spread(len(branches), 34, HEIGHT - 34)
        for (node, start), y in zip(branches, spots, strict=True):
            node.y = y if len(branches) > 1 else middle
            nodes.append(node)
            edges.append(Edge(_curve(start, node), node.level))
    ups = {port_key(r.labels["name"]): r.value > 0 for r in desk._mine("eve:vpn:up")}
    for link, x in zip(vpns[:SITES], (62, 172, 282), strict=False):
        port, far, far_port = link.other(gateway.pk)
        # Hai đầu đặt tên đường VPN khác nhau, đầu nào có số liệu thì dùng đầu đó.
        states = [ups[key] for key in map(port_key, (port, far_port)) if key in ups]
        level = "" if not states else "ok" if all(states) else "danger"
        text = {"ok": "VPN đang nối", "danger": "VPN đang ngắt"}.get(level, "VPN")
        if level != "danger" and desk.online.get(far.pk) is False:
            level, text = "danger", "Mất kết nối"
        node = Node(x, HEIGHT - 60, "site", far.site.name, text, level, far.get_absolute_url())
        nodes.append(node)
        edges.append(Edge(_drop(top, node), level, is_vpn=True))
    nodes.append(top)
    loose = sum(
        row.site_id == gateway.site_id and row.kind != Device.Kind.VM and key not in parent
        for key, row in desk.devices.items()
    )
    return Map(nodes, edges, f"Đường kết nối {gateway.site.name}", loose)
