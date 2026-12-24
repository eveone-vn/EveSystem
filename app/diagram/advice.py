"""Gợi ý của AI cho sơ đồ mạng: viết sơ đồ thành chữ, đọc gợi ý, nhận, hoàn tác.

AI chỉ nhắc tới nút, đường nối bằng mã. Mã nào không có thật trên sơ đồ thì bỏ gợi ý đó.
Nhận gợi ý chỉ đổi sơ đồ trong EveSystem, không đổi gì trên thiết bị.
"""

import re
from collections import Counter

from django.db import transaction

from inventory.models import Device, Site

from . import checks, graphs
from .layout import GAP_X, GAP_Y
from .models import Link, Spot

ADD, MOVE, ROWS = "noi_them", "chuyen", "xep_hang"
NEW, TAKEN, SKIPPED = "new", "taken", "skipped"
MOST = 8
FEWEST = 3
ROW = 8
WAITING = "AI gợi ý, chưa nối dây thật"
KEYS = {"nut": "d", "noi": "s"}
KEY = re.compile(r"(nut|noi)-(\d{1,9})", re.ASCII)
WIRE = re.compile(r"day-(\d{1,9})", re.ASCII)


class Stale(Exception):
    """Sơ đồ đã khác lúc hỏi AI. Chữ trong lỗi hiện thẳng cho người dùng."""


# Viết sơ đồ thành chữ


def _name_of(key):
    """Mã nút trên sơ đồ đổi thành mã đưa cho AI, dài hơn để không trùng với tên thiết bị."""
    if key == graphs.INTERNET:
        return "internet"
    return next(f"{name}-{key[1:]}" for name, first in KEYS.items() if key.startswith(first))


def _key_of(name):
    if name == "internet":
        return graphs.INTERNET
    found = KEY.fullmatch(name) if isinstance(name, str) else None
    return KEYS[found[1]] + found[2] if found else None


def describe(net):
    """Nút, đường nối, điểm EveSystem đã thấy. Không có IP. Tên thiết bị được che ở bước sau."""
    here = {device.pk: device for device in net.devices}
    used = Counter(pk for link in net.links for pk in (link.a_id, link.b_id))
    rows = ["Các nút:"]
    for device in net.devices:
        facts = [device.name, device.get_kind_display(), f"{device.vendor} {device.model}".strip()]
        facts.append(f"{used[device.pk]} đường nối")
        if net.gateway and device.pk == net.gateway.pk:
            facts.append("là cửa ngõ ra Internet")
        rows.append(f"nut-{device.pk}: {', '.join(fact for fact in facts if fact)}")
    for node in net.graph.nodes:
        if node["id"] not in {graphs.device_key(pk) for pk in here}:
            rows.append(f"{_name_of(node['id'])}: {node['title']}, {', '.join(node['lines'])}")
    rows.append("Các đường nối:")
    for link in net.links:
        ends = [f"nut-{d.pk}" if d.pk in here else f"noi-{d.site_id}" for d in (link.a, link.b)]
        note = ", cần xác nhận lại" if link.needs_check else ""
        rows.append(f"day-{link.pk}: {ends[0]} với {ends[1]}, {link.get_kind_display()}{note}")
    rows += [f"internet với nut-{line.device_id}, đường Internet" for line in net.lines]
    if found := checks.network(net):
        rows.append("EveSystem kiểm tra theo quy tắc cố định đã thấy:")
        rows += [f"{item.title}. {item.detail}" for item in found]
    return "\n".join(rows)


# Đọc gợi ý


def _device(net, name):
    found = KEY.fullmatch(name) if isinstance(name, str) else None
    if not found or found[1] != "nut":
        return None
    return next((device for device in net.devices if device.pk == int(found[2])), None)


def _joined(net, a, b):
    return any({link.a_id, link.b_id} == {a.pk, b.pk} for link in net.links)


def _add(net, raw):
    a, b = _device(net, raw.get("tu")), _device(net, raw.get("toi"))
    if not a or not b or a == b or _joined(net, a, b):
        return None
    return {"a": a.pk, "b": b.pk, "title": f"Nối thêm {a} với {b}"}


def _move(net, raw):
    wire = WIRE.fullmatch(raw["day"]) if isinstance(raw.get("day"), str) else None
    link = next((link for link in net.links if wire and link.pk == int(wire[1])), None)
    old, new = _device(net, raw.get("tu")), _device(net, raw.get("toi"))
    if not link or not old or not new or old.pk not in (link.a_id, link.b_id):
        return None
    _, kept, _ = link.other(old.pk)
    if new in (old, kept) or _joined(net, new, kept):
        return None
    title = f"Chuyển {kept} từ {old} sang {new}"
    return {"link": link.pk, "a": kept.pk, "b": new.pk, "old": old.pk, "title": title}


def _rows(net, raw):
    rows = raw.get("hang")
    if not isinstance(rows, list) or not all(isinstance(row, list) for row in rows):
        return None
    left, kept = {node["id"]: node["title"] for node in net.graph.nodes}, []
    names = []
    for row in rows:
        keys = [key for key in dict.fromkeys(map(_key_of, row)) if key in left]
        if keys:
            names.append(", ".join(left.pop(key) for key in keys))
            kept.append(keys)
    if len(kept) < 2:
        return None
    # AI bỏ sót nút nào thì nút đó xuống các hàng cuối, không được biến mất.
    rest = list(left)
    if rest:
        names.append(", ".join(left.values()))
        kept += [rest[at : at + ROW] for at in range(0, len(rest), ROW)]
    return {"rows": kept, "names": names, "title": f"Xếp lại sơ đồ thành {len(kept)} hàng"}


_READERS = {ADD: _add, MOVE: _move, ROWS: _rows}


def read(net, raws, why_of):
    """(gợi ý dùng được, số gợi ý bỏ đi). why_of: hàm đọc phần lý do, tự báo lỗi khi sai khuôn."""
    found, seen = [], set()
    for raw in raws[:MOST]:
        kind = raw.get("loai") if isinstance(raw, dict) else None
        item = _READERS[kind](net, raw) if isinstance(kind, str) and kind in _READERS else None
        why = why_of(raw) if item else ""
        if item and why and item["title"] not in seen:
            seen.add(item["title"])
            found.append({"kind": kind, "state": NEW, "why": why} | item)
    return found, len(raws) - len(found)


# Nhận, hoàn tác


def _both(item):
    devices = checks.can_have_link(Device.objects.all()).in_bulk([item["a"], item["b"]])
    if len(devices) < 2:
        raise Stale("Một trong hai thiết bị không còn dùng")
    a, b = devices[item["a"]], devices[item["b"]]
    if Link.objects.filter(a=a, b=b).exists() or Link.objects.filter(a=b, b=a).exists():
        raise Stale(f"{a} với {b} đã có đường nối")
    return a, b


def _take_add(site_id, item):
    a, b = _both(item)
    link = Link.objects.create(a=a, b=b, note=WAITING, source=Link.Source.AI, needs_check=True)
    return {"link": link.pk}


FIELDS = ("a_id", "a_port", "b_id", "b_port", "note", "source", "needs_check")


def _take_move(site_id, item):
    kept, new = _both(item)
    link = Link.objects.select_for_update().filter(pk=item["link"]).first()
    if link is None or {link.a_id, link.b_id} != {kept.pk, item["old"]}:
        raise Stale("Đường nối này đã được sửa sau lúc hỏi AI")
    was = {name: getattr(link, name) for name in FIELDS}
    end = "a" if link.a_id == item["old"] else "b"
    setattr(link, end, new)
    setattr(link, f"{end}_port", "")
    link.note, link.source, link.needs_check = WAITING, Link.Source.AI, True
    link.save()
    return {"link": link.pk, "was": was}


def _take_rows(site_id, item):
    key = f"mang-{site_id}"
    graph = graphs.network(Site.objects.get(pk=site_id)).graph
    size = {node["id"]: (node["w"], node["h"]) for node in graph.nodes}
    rows = [[node for node in row if node in size] for row in item["rows"]]
    placed = {node for row in rows for node in row}
    if fresh := [node for node in size if node not in placed]:
        rows.append(fresh)
    was = list(Spot.objects.filter(diagram=key).values_list("node", "x", "y"))
    spots, y = [], 0
    for row in filter(None, rows):
        x = -sum(size[node][0] + GAP_X for node in row) / 2
        for node in row:
            spots.append(Spot(diagram=key, node=node, x=round(x + size[node][0] / 2), y=round(y)))
            x += size[node][0] + GAP_X
        y += max(size[node][1] for node in row) + GAP_Y
    _put(key, spots)
    return {"spots": [list(spot) for spot in was]}


def _put(key, spots):
    Spot.objects.filter(diagram=key).delete()
    Spot.objects.bulk_create(spots)


_TAKERS = {ADD: _take_add, MOVE: _take_move, ROWS: _take_rows}


@transaction.atomic
def take(site_id, item):
    """Áp dụng một gợi ý. Ghi lại cách quay về ngay trong gợi ý đó."""
    item["undo"] = _TAKERS[item["kind"]](site_id, item)
    item["state"] = TAKEN


@transaction.atomic
def undo(site_id, item):
    back = item["undo"]
    if item["kind"] == ROWS:
        key = f"mang-{site_id}"
        _put(key, [Spot(diagram=key, node=node, x=x, y=y) for node, x, y in back["spots"]])
    else:
        link = Link.objects.select_for_update().filter(pk=back["link"]).first()
        # Đã xác nhận nối dây thật, đã sửa tay thì không được tự xoá.
        if link is None or link.source != Link.Source.AI:
            raise Stale("Đường nối này đã được xác nhận hoặc sửa, đổi lại ở trang Sơ đồ")
        if "was" in back:
            ends = {back["was"]["a_id"], back["was"]["b_id"]}
            if Device.objects.filter(pk__in=ends).count() < 2:
                raise Stale("Thiết bị cũ của đường nối này không còn")
            for name, value in back["was"].items():
                setattr(link, name, value)
            link.save()
        else:
            link.delete()
    item["state"], item["undo"] = NEW, None


def draw(graph, items):
    """Vẽ thêm gợi ý chưa nhận bằng nét đứt, đánh số như trong danh sách."""
    here = {node["id"] for node in graph.nodes}
    for number, item in enumerate(items, 1):
        if item["kind"] == ROWS or item["state"] != NEW:
            continue
        a, b = graphs.device_key(item["a"]), graphs.device_key(item["b"])
        if {a, b} <= here:
            label = f"Gợi ý {number}"
            line = graphs.edge(f"goi-y-{number}", a, b, label, level="primary", dash=True)
            graph.edges.append(line | {"suggested": True})
    return graph
