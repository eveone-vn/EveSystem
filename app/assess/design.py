"""Sơ đồ đề xuất: lấy sơ đồ mạng đang có, đánh dấu máy cần sửa, thêm ô, thêm dây theo hạng mục."""

from collections import defaultdict
from dataclasses import dataclass, field

from diagram import layout
from diagram.graphs import CARD, INTERNET, Graph, device_key, edge, node
from diagram.health import State
from diagram.models import Link, Zone

from .criteria import BAD, FIVE
from .items import REPLACE

NEW, FIX = "ok", "danger"
T = Zone.Trust
REACH = {
    T.OUTSIDE: "Không được đi thẳng vào trong",
    T.PUBLIC: "Chỉ tới máy chủ qua cổng đã khai",
    T.GUEST: "Chỉ ra Internet",
    T.USER: "Tới máy chủ theo dịch vụ đã khai",
    T.CORE: "Ra Internet theo danh sách cho phép, chỉ máy của IT được vào quản trị",
}


@dataclass
class Panel:
    """Phần giải thích khi bấm vào một ô."""

    key: str
    title: str
    about: str
    state: State
    # Tiêu chí thiết bị này đang làm cho chưa đạt.
    lacks: list = field(default_factory=list)
    items: list = field(default_factory=list)
    is_new: bool = False


def item_key(item):
    return f"t-{item.key}"


def _lacks(study):
    found = defaultdict(list)
    for row in study.results:
        if row.state == BAD:
            for device in row.found.devices:
                found[device.pk].append(row)
    return found


def _touching(study):
    """{mã thiết bị: các hạng mục đụng tới thiết bị đó}."""
    found = defaultdict(list)
    for item in study.items:
        for device in item.devices:
            found[device.pk].append(item)
        # Mua thêm đường Internet thì tường lửa không đổi, nhưng vẫn là cách sửa cho tường lửa.
        for key in item.solves:
            for device in study.by_key[key].found.devices:
                if item not in found[device.pk]:
                    found[device.pk].append(item)
    return found


def _state_now(lacks):
    return State(f"Cần sửa: {len(lacks)} mục", FIX) if lacks else State("")


def _state_later(study, lacks, items):
    if any(item.act == REPLACE and item.key.startswith("thay-") for item in items):
        return State("Thay", "warning")
    left = [row for row in lacks if row.key not in study.after.solved]
    if left:
        return State(f"Còn {len(left)} mục chưa đạt", FIX)
    return State("Cấu hình lại" if items else "")


# Ô trên sơ đồ hẹp nên tên hạng mục dài thì có tên ngắn.
SHORT = {
    "internet-2": "Internet thứ hai",
    "tuong-lua-2": "Tường lửa thứ hai",
    "core-2": "",
    "may-chu-them": "",
    "luu-tru": "Lưu trữ mới",
    "nas-1": "NAS giữ backup",
    "nas-ngoai": "Backup nơi khác",
    "switch-them": "Switch tầng mới",
    "ap-them": "AP Wi-Fi mới",
    "ups": "UPS mới",
}


def _new_node(item):
    name = SHORT.get(item.key) or item.title.removeprefix("Thêm ")
    title = name[:1].upper() + name[1:]
    about = f"{item.count} {item.unit}, {item.stage_name.lower().removeprefix('trong ')}"
    return node(item_key(item), item.icon, title, [about], State("Thêm", NEW))


def _new_edges(items, here):
    """Dây nối của các ô mới."""
    shown = {item_key(item) for item in items}
    for item in items:
        me = item_key(item)
        ends = [device_key(device.pk) for device in item.joins]
        ends += [f"t-{key}" for key in item.joins_items]
        if item.key == "tuong-lua-2" and ends:
            ends.append(INTERNET)
        for number, other in enumerate(dict.fromkeys(ends)):
            if other not in here and other not in shown:
                continue
            more = {"wire": Link.Kind.COPPER, "label": ""}
            if item.key == "nas-ngoai":
                more = {"wire": Link.Kind.VPN, "label": "Chép qua VPN"}
            elif item.key == "ups":
                more["label"] = "Nguồn điện"
            elif INTERNET in (other, me) or item.key == "internet-2":
                more["wire"] = "internet"
            yield edge(f"{me}-{number}", other, me, level=NEW, **more)


def _double(study, edges):
    """Hai dây gộp LACP vẽ thành một đường, ghi rõ trên đường đó."""
    item = next((row for row in study.chosen if row.key == "uplink"), None)
    # Có core thứ hai thì dây thứ hai đi tới core đó, đã vẽ riêng.
    if item is None or "core-2" in study.keys:
        return
    switches = {device_key(device.pk) for device in item.devices}
    core = device_key(study.facts.core.pk) if study.facts.core else ""
    for row in edges:
        if core in (row["a"], row["b"]) and switches & {row["a"], row["b"]}:
            row |= {"label": "2 dây, LACP", "level": NEW}


def _beside(nodes, key, anchor):
    """Đặt ô ngang hàng với ô kia, chỗ trống gần nhất về bên phải."""
    spots = {row["id"]: row for row in nodes}
    me, near = spots[key], spots[anchor]
    me["y"], x = near["y"], near["x"]
    others = [row for row in nodes if row["id"] != key and abs(row["y"] - me["y"]) < CARD["h"]]
    step = CARD["w"] + layout.GAP_X
    x += step
    while any(abs(row["x"] - x) < step for row in others):
        x += step
    me["x"] = x


def build(study, is_later):
    """(sơ đồ, phần giải thích từng ô). is_later: sơ đồ sau khi làm theo đề xuất."""
    net, site = study.facts.net, study.site
    lacks, touching = _lacks(study), _touching(study)
    chosen = study.keys
    devices = {device_key(device.pk): device for device in net.devices}
    nodes, panels = [], []
    for row in net.graph.nodes:
        device = devices.get(row["id"])
        state = State("")
        if device:
            items = [
                item
                for item in touching[device.pk]
                if item.key in chosen and device in item.devices
            ]
            state = (
                _state_later(study, lacks[device.pk], items)
                if is_later
                else _state_now(lacks[device.pk])
            )
            panels.append(
                Panel(
                    row["id"],
                    device.name,
                    row["lines"][0] if row["lines"] else "",
                    state,
                    lacks[device.pk],
                    touching[device.pk],
                )
            )
        nodes.append({**row, "state": state.text, "level": state.level})
    edges = [{**row, "level": "", "dash": False} for row in net.graph.edges]
    added = []
    if is_later:
        added = [
            item
            for item in study.chosen
            if item.is_bought and item.act != REPLACE and item.key != "bao-hanh"
        ]
        for item in added:
            nodes.append(made := _new_node(item))
            panels.append(
                Panel(
                    made["id"],
                    made["title"],
                    "",
                    State("Thêm", NEW),
                    items=[item],
                    is_new=True,
                )
            )
        here = {row["id"] for row in nodes}
        _double(study, edges)
        # Dây mới vẽ trước để dây đang có nằm trên, chỗ đi chung vẫn thấy dây cũ.
        edges = [*_new_edges(added, here), *edges]
    graph = Graph(
        f"de-xuat-{site.pk}",
        f"{'Sơ đồ đề xuất' if is_later else 'Sơ đồ hiện tại'} {site.name}",
        nodes,
        edges,
        can_move=False,
        start=net.graph.start,
    )
    # Xếp lại từ đầu ở cả hai sơ đồ để so được với nhau.
    line = "t-internet-2"
    is_beside = {INTERNET, line} <= {row["id"] for row in nodes}
    drawn = [row for row in edges if not is_beside or line not in (row["a"], row["b"])]
    spots = layout.tree(nodes, drawn, [INTERNET, net.graph.start])
    for row in nodes:
        row["x"], row["y"] = spots[row["id"]]
    if is_beside:
        _beside(nodes, line, INTERNET)
    return graph, panels


def zones(study):
    """[(tên vùng, vùng đã khai, tình trạng nay, sau khi làm, được đi tới đâu)]."""
    facts = study.facts
    is_fixed = "vung5" in study.after.solved
    rows = []
    for trust, name in FIVE.items():
        have = [zone for zone in facts.zones if zone.trust == trust]
        if have:
            now = later = State("Đã có", "ok")
        elif trust == T.GUEST and not facts.need.aps:
            now = later = State("Không cần, chưa có Wi-Fi")
        elif not facts.zones:
            now = later = State("Chưa rõ", "warning")
        else:
            now = State("Chưa có", "danger")
            later = State("Thêm", "ok") if is_fixed else now
        title = name[:1].upper() + name[1:]
        rows.append(
            {"title": title, "have": have, "now": now, "later": later, "reach": REACH[trust]}
        )
    return rows
