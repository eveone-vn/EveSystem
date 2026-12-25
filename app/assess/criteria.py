"""Bộ tiêu chí. Mỗi tiêu chí tự tìm bằng chứng trong EveSystem, thiếu dữ liệu thì trả lời Chưa rõ.

Căn cứ đã đối chiếu với bản gốc TCVN 14423:2026. Điều nào chuẩn chỉ đòi ở cấp độ 3 thì ghi rõ.
"""

import re
from collections import deque
from dataclasses import dataclass, field
from datetime import date, timedelta

from django.urls import reverse
from django.utils import timezone

from backups.models import BackupJob
from diagram import checks
from diagram.checks import names
from diagram.models import Zone
from directory.models import Controller
from hardening.models import State as Rule
from inventory.models import Device
from monitor.models import SnmpAccount
from security import products
from security.models import Feed

from .facts import Kind

GOOD, BAD, UNKNOWN, NONE = "dat", "chua", "ro", "khong"
STATES = {
    GOOD: ("Đạt", "ok"),
    BAD: ("Chưa đạt", "danger"),
    UNKNOWN: ("Chưa rõ", "warning"),
    NONE: ("Không áp dụng", ""),
}
# (mã, tên, tỉ trọng, biểu tượng)
GROUPS = [
    ("kien", "Kiến trúc, dự phòng", 25, "topology"),
    ("vung", "Phân vùng mạng", 20, "zone"),
    ("vong", "Vòng đời thiết bị", 15, "expiry"),
    ("may", "Máy chủ, lưu trữ", 15, "server"),
    ("bak", "Backup, khôi phục", 15, "backup"),
    ("dien", "Nguồn điện, phòng máy", 5, "ups"),
    ("qt", "Quản trị an toàn", 5, "security"),
]
TCVN, ISO = "TCVN 14423:2026", "ISO/IEC 27001:2022"
SOON = timedelta(days=90)
YEAR, TEST_VALID = timedelta(days=365), timedelta(days=92)
DATABASE = re.compile(r"\b(?:sql|mysql|mssql|mariadb|postgres\w*|oracle|database|csdl)\b|sql", re.I)
CONTROLLER = re.compile(r"\b(?:dc\d*|domain controller|ad ds|active directory)\b", re.I)
UNSAFE = {
    "telnet",
    "http",
    "ssh-1",
    "snmp-v1-v2c",
    "snmp-cong-khai",
    "dich-vu-khong-ma-hoa",
    "quan-tri-khong-ma-hoa",
}


@dataclass
class Found:
    state: str
    text: str
    # Thiết bị có lỗi, để khoanh trên sơ đồ, để đề xuất đúng máy.
    devices: list = field(default_factory=list)
    # (chữ trên nút, địa chỉ) của nơi bổ sung dữ liệu.
    help: tuple = ()


def good(text):
    return Found(GOOD, text)


def bad(text, devices=()):
    return Found(BAD, text, list(devices))


def unknown(text, label="", url=""):
    return Found(UNKNOWN, text, help=(label, url) if label else ())


def skip(text):
    return Found(NONE, text)


def day(value):
    return f"{value:%d/%m/%Y}"


def num(value, digits=1):
    """1234,5 viết là 1.234,5, số tròn thì bỏ phần lẻ."""
    text = f"{value:,.{digits}f}".translate(str.maketrans(",.", ".,"))
    return text.rstrip("0").rstrip(",") if "," in text else text


def _of_site(name, facts):
    return f"{reverse(name)}?dia-diem={facts.site.pk}"


def _need(facts):
    return "Điền phiếu nhu cầu", reverse("danh-gia-nhu-cau", args=[facts.site.pk])


def _device(device, label="Mở thiết bị"):
    return label, reverse("thiet-bi-sua", args=[device.pk])


# ---- Kiến trúc, dự phòng


def net2(facts):
    lines = facts.net.lines
    if not lines:
        where = f"{reverse('internet-them')}?dia-diem={facts.site.pk}"
        return unknown("Sơ đồ chưa khai đường Internet nào.", "Thêm đường Internet", where)
    listed = "; ".join(f"{row}{f', {row.speed}' if row.speed else ''}" for row in lines)
    if len(lines) == 1:
        return bad(f"Chỉ có {listed}. Đứt thì cả {facts.site} mất Internet.", [lines[0].device])
    return good(f"Có {len(lines)} đường: {listed}.")


def fwha(facts):
    edge = facts.edge
    if edge is None:
        return unknown(
            "Chưa biết tường lửa hoặc router nào đang đứng ở cửa ngõ.",
            "Mở Sơ đồ mạng",
            _of_site("so-do", facts),
        )
    pair = [row for row in facts.hardware if row.labels["part"] == "ha"]
    pair = [row for row in pair if row.device_id == edge.pk]
    if pair:
        if any(row.value for row in pair):
            return bad(f"{edge} chạy đôi (HA) nhưng hai máy đang không đồng bộ.", [edge])
        return good(f"{edge} đang chạy đôi (HA), hai máy đồng bộ.")
    if facts.says(edge, "set mode a-p", "set mode a-a"):
        return good(f"Cấu hình của {edge} đang bật chạy đôi (HA).")
    if spare := facts.spare_edge:
        if facts.need.is_cold or facts.wires.get(spare.pk):
            return good(f"{edge} có {spare} cùng hãng nhận việc thay.")
        text = f"Có {spare} cùng hãng nhưng chưa nối vào mạng, chưa thấy {edge} bật chạy đôi (HA)."
        return bad(text, [edge])
    return bad(f"Chỉ có một {edge}. Hỏng thì cả {facts.site} mất Internet, mất VPN.", [edge])


def core(facts):
    switches = facts.of(Kind.SWITCH)
    if not switches:
        return skip("Địa điểm này chưa có switch nào.")
    where = _of_site("so-do", facts)
    if facts.net.gateway is None:
        text = "Chưa biết thiết bị nào ra Internet nên chưa xét được đường đi."
        return unknown(text, "Mở Sơ đồ mạng", where)
    weak = [(device, lost) for device, lost, _ in facts.weak if device.kind == Kind.SWITCH]
    if weak:
        text = " ".join(
            f"{device} hỏng thì {len(lost)} thiết bị mất kết nối: {names(lost)}."
            for device, lost in weak
        )
        return bad(text, [device for device, _ in weak])
    loose = [device for device in switches if not facts.wires.get(device.pk)]
    if loose:
        return unknown(f"Sơ đồ chưa có đường nối của {names(loose)}.", "Thêm đường nối", where)
    return good("Không có switch nào mà hỏng thì mất quá nửa mạng.")


def _depths(facts):
    """{mã thiết bị: số chặng tới cửa ngõ}."""
    start = facts.net.gateway or facts.edge
    if start is None:
        return {}
    found, queue = {start.pk: 0}, deque([start.pk])
    while queue:
        pk = queue.popleft()
        for other in facts.wires.get(pk, {}):
            if other not in found:
                found[other] = found[pk] + 1
                queue.append(other)
    return found


def day2(facts):
    if not facts.access:
        return skip("Không có switch tầng, mọi thứ cắm vào một switch.")
    depth, thin, loose = _depths(facts), [], []
    for device in facts.access:
        if device.pk not in depth:
            loose.append(device)
            continue
        near = facts.wires[device.pk].items()
        if sum(count for pk, count in near if depth.get(pk, 0) < depth[device.pk]) < 2:
            thin.append(device)
    if thin:
        each = "mỗi máy " if len(thin) > 1 else ""
        return bad(f"{names(thin)} {each}chỉ có một dây lên tầng trên.", thin)
    if loose:
        text = f"Sơ đồ chưa có đường nối của {names(loose)} về cửa ngõ."
        return unknown(text, "Mở Sơ đồ mạng", _of_site("so-do", facts))
    return good(f"{names(facts.access)} có từ hai dây lên tầng trên.")


def stp(facts):
    switches = facts.of(Kind.SWITCH)
    if len(switches) < 2:
        return skip("Có ít hơn hai switch.")
    off, blind = [], []
    for device in switches:
        lines = facts.config.get(device.pk)
        if lines is None:
            blind.append(device)
        elif any(re.match(r"no spanning-tree(?: vlan .*)?$", line) for line in lines) or any(
            "protocol-mode=none" in line for line in lines
        ):
            off.append(device)
        elif not any(line.startswith("spanning-tree") for line in lines):
            blind.append(device)
    if off:
        return bad(f"Cấu hình của {names(off)} đang tắt STP.", off)
    if blind:
        return unknown(f"Chưa thấy dòng bật STP trong cấu hình đã lưu của {names(blind)}.")
    return good(f"{names(switches)} đang bật STP.")


def cong(facts):
    wanted, need = facts.ports_needed, facts.need
    if wanted is None:
        return unknown("Phiếu nhu cầu chưa có số máy cắm dây.", *_need(facts))
    switches = facts.access or facts.of(Kind.SWITCH)
    if not switches:
        return bad(f"Cần {num(wanted)} cổng, chưa có switch nào.")
    blind = [device for device in switches if device.pk not in facts.sockets]
    if blind:
        text = f"Cần {num(wanted)} cổng. Chưa đọc được số cổng của {names(blind)}."
        return unknown(text, *_monitor(blind[0]))
    have = sum(facts.sockets[device.pk] for device in switches)
    math = f"({need.wired} máy + {need.cameras} camera + {need.aps} AP) × {num(need.times, 2)}"
    text = f"Cần {math} = {num(wanted)} cổng, đang có {num(have)} cổng ở {names(switches)}."
    return good(text) if have >= wanted else bad(text)


def ap(facts):
    if not facts.need.aps:
        return skip("Phiếu nhu cầu ghi không có AP Wi-Fi nào.")
    wanted = facts.aps_needed
    if wanted is None:
        return unknown("Phiếu nhu cầu chưa có số người dùng.", *_need(facts))
    each = num(facts.factor("moi-ap"))
    text = f"Cần {wanted} AP với {each} thiết bị mỗi AP, đang có {facts.need.aps}."
    return good(text) if facts.need.aps >= wanted else bad(text, facts.of(Kind.WIFI)[:1])


# ---- Phân vùng mạng

T = Zone.Trust
FIVE = {
    T.OUTSIDE: "vùng biên",
    T.PUBLIC: "DMZ",
    T.GUEST: "Wi-Fi khách",
    T.USER: "người dùng",
    T.CORE: "máy chủ, quản trị",
}


def missing_zones(facts):
    have = {zone.trust for zone in facts.zones}
    return [trust for trust in FIVE if trust not in have and (trust != T.GUEST or facts.need.aps)]


def _zone_help(facts):
    return "Mở Vùng an ninh", _of_site("so-do-vung", facts)


def vung5(facts):
    if not facts.zones:
        return unknown("Chưa khai vùng an ninh nào.", *_zone_help(facts))
    if missing := missing_zones(facts):
        listed = ", ".join(FIVE[trust] for trust in missing)
        return bad(f"Mới có {len(facts.zones)} vùng. Thiếu: {listed}.")
    return good(f"Có đủ vùng: {', '.join(zone.name for zone in facts.zones)}.")


def vlan(facts):
    count = len(facts.vlans)
    if not count:
        text = "Chưa khai VLAN nào ở mục IP, VLAN."
        return unknown(text, "Thêm VLAN", reverse("vlan-them"))
    listed = ", ".join(str(row) for row in facts.vlans[:6])
    if count == 1:
        return bad(f"Chỉ có {listed}, mọi thiết bị chung một mạng.")
    return good(f"Có {count} VLAN: {listed}{', còn nữa' if count > 6 else ''}.")


def _trusts(facts):
    """{mã VLAN: mức tin cậy của vùng}."""
    return {vlan.pk: zone.trust for zone in facts.zones for vlan in zone.vlans.all()}


def tach(facts):
    things = facts.of(Kind.CAMERA, Kind.PRINTER)
    if not things and not facts.need.cameras:
        return skip("Không có camera, máy in trong danh mục.")
    trusts = _trusts(facts)
    others = {
        facts.subnet_of[device.pk].pk
        for device in facts.devices
        if device.pk in facts.subnet_of and device.kind in (Kind.SERVER, Kind.VM, Kind.STORAGE)
    }
    mixed, blind = [], []
    for device in things:
        subnet = facts.subnet_of.get(device.pk)
        if subnet is None:
            blind.append(device)
        elif subnet.pk in others or trusts.get(subnet.vlan_id) in (T.USER, T.CORE):
            mixed.append(device)
    if mixed:
        where = ", ".join(sorted({str(_place(facts, device)) for device in mixed}))
        return bad(f"{names(mixed)} chung mạng với máy người dùng hoặc máy chủ: {where}.", mixed)
    if not things or blind:
        text = f"Chưa biết {names(blind)} nằm ở dải IP nào." if blind else ""
        return unknown(
            text or f"Phiếu nhu cầu ghi {facts.need.cameras} camera, danh mục chưa có camera nào.",
            *(_device(blind[0]) if blind else ("Thêm thiết bị", reverse("thiet-bi-them"))),
        )
    if T.USER not in trusts.values():
        return unknown("Chưa khai VLAN nào thuộc vùng Người dùng để so.", *_zone_help(facts))
    return good(f"{names(things)} nằm ở mạng riêng.")


def _place(facts, device):
    subnet = facts.subnet_of[device.pk]
    return subnet.vlan or subnet.name or "dải chưa đặt tên"


def mgmt(facts):
    gear = [device for device in facts.network_devices if device != facts.edge]
    if not gear:
        return skip("Không có thiết bị mạng nào ngoài cửa ngõ.")
    blind = [device for device in gear if device.pk not in facts.subnet_of]
    places = {facts.subnet_of[device.pk].pk for device in gear if device not in blind}
    trusts = _trusts(facts)
    plain = (Kind.VM, Kind.CAMERA, Kind.PRINTER, Kind.OTHER)
    guests = [
        device
        for device in facts.devices
        if device.kind in plain
        and device.pk in facts.subnet_of
        and facts.subnet_of[device.pk].pk in places
    ]
    mixed = [
        device
        for device in gear
        if device not in blind
        and trusts.get(facts.subnet_of[device.pk].vlan_id) in (T.USER, T.GUEST, T.PUBLIC)
    ]
    if guests or mixed:
        text = f"Dải quản trị có lẫn {names(guests)}." if guests else ""
        if mixed:
            text += f" {names(mixed)} có IP quản trị trong vùng người dùng, khách hoặc DMZ."
        return bad(text.strip(), mixed or gear)
    if blind:
        text = f"Chưa biết IP quản trị của {names(blind)} thuộc dải nào."
        return unknown(text, *_device(blind[0]))
    return good(f"{names(gear)} có IP quản trị ở dải riêng.")


def chieu(facts):
    count = len(facts.zones)
    if count < 2:
        return unknown("Chưa khai đủ hai vùng an ninh.", *_zone_help(facts))
    wide = [
        facts.by_pk[pk]
        for pk, found in facts.rules.items()
        if found.get("policy-mo-het") == Rule.BAD
    ]
    if wide:
        return bad(f"{names(wide)} còn policy cho phép tất cả.", wide)
    if wrong := checks.zones(facts.zones, facts.policies):
        more = f", còn {len(wrong) - 1} policy khác" if len(wrong) > 1 else ""
        return bad(f"{wrong[0].title}{more}.", [facts.edge] if facts.edge else [])
    total = count * (count - 1)
    declared = sum(len(zone.zonerules_out.all()) for zone in facts.zones)
    if declared < total:
        text = f"{total - declared} trên {total} chiều giữa các vùng chưa khai quy định."
        return unknown(text, "Khai quy định", _of_site("so-do-vung", facts))
    if not facts.policies:
        text = "Đã khai đủ quy định, chưa khai policy nào đang mở trên tường lửa để so."
        return unknown(text, "Khai policy đang mở", _of_site("so-do-vung", facts))
    return good(f"Đủ {total} chiều có quy định, {len(facts.policies)} policy đang mở đều khớp.")


def databases(facts):
    return [row for row in facts.machines if DATABASE.search(f"{row.name} {row.job.role}")]


def csdl(facts):
    rows = databases(facts)
    if not rows:
        if not facts.machines:
            return skip("Địa điểm này không có máy chủ.")
        text = "Chưa thấy máy nào ghi vai trò là cơ sở dữ liệu."
        return unknown(text, "Khai vai trò máy chủ", _of_site("so-do-may-chu", facts))
    blind = [row for row in rows if row.pk not in facts.subnet_of]
    if blind:
        return unknown(f"Chưa biết {names(blind)} nằm ở dải IP nào.", *_device(blind[0]))
    places = {facts.subnet_of[row.pk].pk for row in rows}
    mixed = [
        device
        for device in facts.devices
        if device not in rows
        and device.kind not in Device.NETWORK
        and device.pk in facts.subnet_of
        and facts.subnet_of[device.pk].pk in places
    ]
    if mixed:
        return bad(f"{names(rows)} cùng dải mạng với {names(mixed)}.", rows)
    return good(f"{names(rows)} nằm ở dải mạng riêng.")


# ---- Vòng đời


def _hardware_devices(facts):
    return facts.of(*Device.NETWORK, Kind.SERVER, Kind.STORAGE)


def eos(facts):
    devices = _hardware_devices(facts)
    if not devices:
        return skip("Chưa có thiết bị mạng, máy chủ, lưu trữ nào.")
    limit = facts.today + SOON
    old = [
        device for device in devices if (row := facts.life.get(device.pk)) and row.ends_on <= limit
    ]
    if old:
        listed = "; ".join(
            f"{device} ({' '.join(filter(None, (device.vendor, device.model)))}) hết hỗ trợ ngày "
            f"{day(facts.life[device.pk].ends_on)}"
            for device in old
        )
        return bad(f"{listed}.", old)
    blind = [device for device in devices if device.pk not in facts.life]
    if blind:
        text = f"Bảng vòng đời chưa có model của {names(blind)}."
        return unknown(text, "Mở bảng vòng đời", reverse("danh-gia-vong-doi"))
    return good(f"{len(devices)} thiết bị đều còn được hãng hỗ trợ.")


def fwm(facts):
    feeds = {row.name: row.data for row in Feed.objects.exclude(fetched_at=None)}
    devices = _hardware_devices(facts)
    if not devices:
        return skip("Chưa có thiết bị mạng, máy chủ, lưu trữ nào.")
    old, fine, blind = [], [], []
    for device in devices:
        product = products.of_device(device)
        cycles = feeds.get(product.cycle_list) if product and product.cycle_list else None
        cycle = products.cycle_of(product, device, cycles) if cycles else None
        if cycle is None:
            blind.append(device)
            continue
        end = date.fromisoformat(cycle["end"]) if cycle["end"] else None
        is_over = end <= facts.today if end else cycle["is_over"]
        (old if is_over else fine).append(device)
    if old:
        listed = "; ".join(
            f"{device} đang chạy {device.firmware or device.model}" for device in old
        )
        return bad(f"Nhánh firmware không còn bản vá: {listed}.", old)
    if blind:
        text = f"{len(fine)} trên {len(devices)} thiết bị ở nhánh còn bản vá. Chưa đối chiếu được: "
        return unknown(f"{text}{names(blind)}.", *_device(blind[0], "Ghi firmware"))
    return good(f"{len(devices)} trên {len(devices)} thiết bị ở nhánh còn bản vá.")


def swcu(facts):
    limit = facts.factor("cpu")
    devices = [device for device in facts.network_devices if device.pk in facts.monitors]
    devices = [device for device in devices if device.kind != Kind.WIFI]
    if not devices:
        if not facts.network_devices:
            return skip("Chưa có thiết bị mạng nào.")
        return unknown("Chưa giám sát thiết bị mạng nào.", *_monitor(facts.network_devices[0]))
    busy = [device for device in devices if facts.busy.get(device.pk, 0) >= limit]
    if busy:
        listed = "; ".join(f"{device} {facts.busy[device.pk]:.0f}%" for device in busy)
        text = f"95% thời gian trong 30 ngày qua, CPU lên tới: {listed}. Ngưỡng {num(limit)}%."
        return bad(text, busy)
    blind = [device for device in devices if device.pk not in facts.busy]
    if blind:
        return unknown(f"Chưa có số liệu CPU của {names(blind)}.", *_monitor(blind[0]))
    top = max(devices, key=lambda device: facts.busy[device.pk])
    return good(f"Cao nhất là {top}, CPU {facts.busy[top.pk]:.0f}%. Ngưỡng {num(limit)}%.")


def _monitor(device):
    return "Mở giám sát", reverse("giam-sat", args=[device.pk])


def main_devices(facts):
    rows = [facts.edge, facts.core, *(host.device for host in facts.hosts)]
    rows += facts.of(Kind.STORAGE)
    return list(dict.fromkeys(device for device in rows if device))


def bh(facts):
    devices = main_devices(facts)
    if not devices:
        return skip("Chưa có thiết bị quan trọng nào.")
    old = [row for row in devices if row.warranty_until and row.warranty_until < facts.today]
    if old:
        listed = "; ".join(f"{row} hết ngày {day(row.warranty_until)}" for row in old)
        return bad(f"Hết bảo hành: {listed}.", old)
    if blind := [row for row in devices if not row.warranty_until]:
        text = f"{names(blind)} chưa ghi ngày bảo hành."
        return unknown(text, *_device(blind[0], "Ghi ngày bảo hành"))
    return good(f"{names(devices)} đều còn bảo hành.")


# ---- Máy chủ, lưu trữ


def _servers_help(facts):
    return "Mở Sơ đồ máy chủ", _of_site("so-do-may-chu", facts)


def n1(facts):
    if not facts.of(Kind.VM):
        return skip("Không có máy ảo nào.")
    hosts = facts.hosts
    if not hosts or any(host.device is None for host in facts.plant[1]):
        return unknown("Có máy ảo chưa chọn máy chủ.", *_servers_help(facts))
    if len(hosts) == 1:
        # Máy chủ còn trống máy ảo thì vẫn nhận việc thay được.
        host = hosts[0]
        text = f"{len(host.guests)} máy ảo cùng chạy trên {host.device}."
        return bad(text, [host.device])
    ram = {row.device_id: row.value for row in facts.ask("eve:ram:percent")}
    blind = [host.device for host in hosts if host.device.pk not in ram]
    if blind:
        return unknown(f"Chưa có số liệu RAM của {names(blind)}.", *_monitor(blind[0]))
    total, room = sum(ram[host.device.pk] for host in hosts), 90 * (len(hosts) - 1)
    text = (
        f"{len(hosts)} máy chủ đang dùng tổng {total:.0f}% RAM. Hỏng một máy thì còn chứa được "
        f"{room}%, tính khi các máy có RAM bằng nhau."
    )
    return good(text) if total <= room else bad(text, [host.device for host in hosts])


def dl(facts):
    if not facts.of(Kind.SERVER, Kind.STORAGE, Kind.VM):
        return skip("Không có máy chủ, lưu trữ nào.")
    if not facts.disks:
        first = facts.of(Kind.SERVER, Kind.STORAGE, Kind.VM)[0]
        return unknown("Chưa có số liệu dung lượng ổ.", *_monitor(first))
    limit = facts.factor("o-dia")
    full = [row for row in facts.disks if row[2] >= limit]
    if full:
        listed = "; ".join(f"{device} ổ {disk} {used:.0f}%" for device, disk, used in full[:4])
        more = f", còn {len(full) - 4} ổ khác" if len(full) > 4 else ""
        devices = list(dict.fromkeys(row[0] for row in full))
        return bad(f"Đã dùng từ {num(limit)}%: {listed}{more}.", devices)
    device, disk, used = facts.disks[0]
    return good(f"Đầy nhất là {device} ổ {disk}, {used:.0f}%. Ngưỡng {num(limit)}%.")


def raid(facts):
    devices = facts.of(Kind.SERVER, Kind.STORAGE)
    if not devices:
        return skip("Không có máy chủ, lưu trữ nào.")
    known, broken = set(), {}
    for row in facts.hardware:
        device = facts.by_pk[row.device_id]
        if device not in devices or row.labels["part"] not in ("disk", "disk-health", "raid"):
            continue
        if row.value:
            broken.setdefault(device, []).append(row.labels.get("name", ""))
        elif row.labels["part"] == "raid":
            known.add(device)
    if broken:
        listed = "; ".join(f"{device}: {', '.join(rows)}" for device, rows in broken.items())
        return bad(f"Ổ cứng hoặc RAID đang có lỗi. {listed}.", list(broken))
    if blind := [device for device in devices if device not in known]:
        return unknown(f"Chưa đọc được tình trạng RAID của {names(blind)}.", *_monitor(blind[0]))
    return good(f"{names(devices)} có RAID, mọi ổ đang tốt.")


def controllers(facts):
    chosen = set(Controller.objects.values_list("device_id", flat=True))
    return [
        row for row in facts.machines if row.pk in chosen or CONTROLLER.search(row.job.role or "")
    ]


def dc(facts):
    if not facts.machines:
        return skip("Địa điểm này không có máy chủ.")
    rows = controllers(facts)
    if not rows:
        return unknown("Chưa thấy máy nào ghi vai trò Domain Controller.", *_servers_help(facts))
    if len(rows) == 1:
        return bad(f"Chỉ có {rows[0]}. Hỏng thì không đăng nhập được máy trong domain.", rows)
    places = {row.job.host_id or row.pk for row in rows}
    if len(places) == 1:
        host = facts.by_pk.get(places.pop())
        return bad(f"{names(rows)} cùng chạy trên {host}, máy này hỏng thì mất cả hai.", rows)
    return good(f"Có {names(rows)} trên các máy chủ khác nhau.")


# ---- Backup


def _to_save(facts):
    """Máy cần backup: máy ảo, máy chủ không chạy máy ảo."""
    busy = {host.device.pk for host in facts.hosts}
    return [row for row in facts.machines if row.pk not in busy]


def _backup_help(facts):
    return "Mở sơ đồ Máy chủ", _of_site("so-do-may-chu", facts)


def nap(facts):
    machines = _to_save(facts)
    if not machines:
        return skip("Địa điểm này không có máy chủ, máy ảo.")
    bare = [row for row in machines if row.job.backup_to_id is None]
    # Chưa máy nào khai thì là thiếu dữ liệu, không kết luận là không có backup.
    if len(bare) == len(machines):
        return unknown("Chưa khai máy nào backup về đâu.", *_backup_help(facts))
    if bare:
        return bad(f"Chưa khai nơi backup của {names(bare)}.", bare)
    near = [row for row in machines if row.job.backup_to_id == row.job.host_id]
    if near:
        return bad(f"{names(near)} backup về ngay máy chủ đang chạy nó.", near)
    failed = [job for job in facts.jobs if job.last_state == BackupJob.State.FAILED]
    failed += [job for job in facts.jobs if job not in failed and job.is_late(facts.now)]
    if failed:
        listed = ", ".join(str(job) for job in failed[:4])
        return bad(f"{len(failed)} job backup đang lỗi hoặc trễ: {listed}.")
    boxes = names([store.device for store in facts.stores])
    return good(f"{len(machines)} máy backup về {boxes}, tách khỏi máy đang chạy.")


def b321(facts):
    if not _to_save(facts):
        return skip("Địa điểm này không có máy chủ, máy ảo.")
    if not facts.stores:
        return unknown("Chưa khai NAS hoặc máy nào giữ backup.", *_backup_help(facts))
    if facts.far_copies:
        listed = ", ".join(str(row) for row in facts.far_copies[:3])
        return good(f"Có bản nằm ngoài {facts.site}: {listed}.")
    return bad(
        f"Chưa có bản backup nào nằm ngoài {facts.site}.", [row.device for row in facts.stores]
    )


def khoa(facts):
    if not _to_save(facts):
        return skip("Địa điểm này không có máy chủ, máy ảo.")
    return unknown("EveSystem không đọc được kho backup có bản khoá, không xoá được hay không.")


def thu(facts):
    if not _to_save(facts):
        return skip("Địa điểm này không có máy chủ, máy ảo.")
    task = facts.restore_test
    if task is None:
        return unknown("Chưa thấy việc thử khôi phục nào đã chốt trong Sổ việc.")
    done = task.worked_on or timezone.localdate(task.closed_at)
    text = f"Lần gần nhất ngày {day(done)}, việc “{task.title}”."
    return good(text) if facts.today - done <= TEST_VALID else bad(f"{text} Đã quá 3 tháng.")


# ---- Nguồn điện


def bare_racks(facts):
    """Tủ có thiết bị chính mà chưa có UPS nào. {tủ: [thiết bị]}."""
    racks, with_ups = {}, set()
    for device in facts.devices:
        if not device.rack:
            continue
        if device.kind == Kind.UPS:
            with_ups.add(device.rack)
        elif device.kind in (*Device.NETWORK, Kind.SERVER, Kind.STORAGE):
            racks.setdefault(device.rack, []).append(device)
    return {rack: rows for rack, rows in racks.items() if rack not in with_ups}


def ups(facts):
    if not _hardware_devices(facts):
        return skip("Chưa có thiết bị mạng, máy chủ, lưu trữ nào.")
    if bare := bare_racks(facts):
        listed = ", ".join(rack.name for rack in bare)
        return bad(
            f"Tủ {listed} chưa khai UPS nào.", [row for rows in bare.values() for row in rows]
        )
    if not any(device.rack for device in _hardware_devices(facts)):
        where = "Mở Tủ rack", reverse("so-do-rack")
        return unknown("Chưa xếp thiết bị vào tủ rack nên chưa biết máy nào có UPS.", *where)
    return good(f"Mọi tủ có thiết bị chính đều có UPS: {names(facts.of(Kind.UPS))}.")


def nhiet(facts):
    if not facts.heat:
        return unknown("Chưa đọc được nhiệt độ của thiết bị nào.")
    limit = facts.factor("nhiet")
    top = max(facts.heat, key=lambda row: row.value)
    device = facts.by_pk[top.device_id]
    text = f"Cao nhất {top.value:.0f}°C ở {device}, ngưỡng {num(limit)}°C."
    hot = [facts.by_pk[row.device_id] for row in facts.heat if row.value >= limit]
    return bad(text, dict.fromkeys(hot)) if hot else good(text)


# ---- Quản trị


def _gear(facts):
    """AP do bộ điều khiển quản lý nên không xét riêng."""
    return [device for device in facts.network_devices if device.kind != Kind.WIFI]


def snmp(facts):
    devices = _gear(facts)
    if not devices:
        return skip("Chưa có thiết bị mạng nào.")
    old, open_door, blind = [], [], []
    for device in devices:
        monitor, rules = facts.monitors.get(device.pk), facts.rules.get(device.pk)
        account = monitor.account if monitor else None
        if account and account.version == SnmpAccount.Version.V2:
            old.append(device)
        if rules and any(rules.get(code) == Rule.BAD for code in UNSAFE):
            open_door.append(device)
        elif rules is None:
            blind.append(device)
    if old or open_door:
        parts = [f"{names(old)} còn dùng SNMP v2c." if old else ""]
        if open_door:
            parts.append(f"{names(open_door)} còn mở giao thức quản trị không mã hoá.")
        return bad(" ".join(filter(None, parts)), dict.fromkeys([*old, *open_door]))
    if blind:
        text = f"Chưa kiểm tra cấu hình của {names(blind)}."
        return unknown(text, "Kiểm tra cấu hình", reverse("kiem-cau-hinh", args=[blind[0].pk]))
    return good(f"{names(devices)} quản trị bằng giao thức có mã hoá.")


def cfg(facts):
    devices = _gear(facts)
    if not devices:
        return skip("Chưa có thiết bị mạng nào.")
    bare = [device for device in devices if device.pk not in facts.backed_up]
    text = f"{len(devices) - len(bare)} trên {len(devices)} thiết bị có bản cấu hình trong 2 ngày."
    return bad(f"{text} Còn thiếu: {names(bare)}.", bare) if bare else good(text)


def log(facts):
    devices = _gear(facts)
    if not devices:
        return skip("Chưa có thiết bị mạng nào.")
    if facts.senders is None:
        return unknown("Chưa hỏi được kho nhật ký. Mở lại trang này để chấm lại.")
    blind = [device for device in devices if not device.mgmt_ip]
    quiet = [device for device in devices if device.mgmt_ip and device.mgmt_ip not in facts.senders]
    if quiet:
        return bad(f"24 giờ qua chưa nhận nhật ký của {names(quiet)}.", quiet)
    if blind:
        return unknown(f"{names(blind)} chưa ghi IP quản trị để so.", *_device(blind[0]))
    return good(
        f"{len(devices)} thiết bị gửi nhật ký về EveSystem, giữ tối đa 365 ngày hoặc 20 GB."
    )


def dot1x(facts):
    switches = facts.access or facts.of(Kind.SWITCH)
    if not switches:
        return skip("Địa điểm này chưa có switch nào.")
    words = "dot1x", "aaa port-access", "aaa authentication port-access"
    off = [device for device in switches if facts.says(device, *words) is False]
    if off:
        return bad(f"Cấu hình của {names(off)} chưa có xác thực cổng.", off)
    if blind := [device for device in switches if facts.says(device, *words) is None]:
        return unknown(f"Chưa có bản cấu hình của {names(blind)} để xem.")
    return good(f"{names(switches)} có bật xác thực cổng.")


@dataclass(frozen=True)
class Criterion:
    key: str
    group: str
    title: str
    weight: int
    check: object
    source: str
    basis: str
    # Cấp độ thấp nhất áp dụng, cấp độ thấp nhất coi là bắt buộc. 0 là không bắt buộc.
    rank: int = 1
    must_from: int = 0
    # Quản trị viên khai tay được khi EveSystem không tự biết. 0 là không cho khai.
    valid: timedelta | None = None
    # Khai tay thì trả lời câu này.
    ask: str = ""


C = Criterion
CRITERIA = [
    C("net2", "kien", "Có hai đường Internet", 2, net2, "Sơ đồ mạng, đường Internet",
      f"{ISO} A.8.14"),
    C("fwha", "kien", "Tường lửa hỏng vẫn có thiết bị thay ngay", 3, fwha,
      "Sơ đồ mạng, giám sát, cấu hình", f"{TCVN} mục 4.12.2.2 a, {ISO} A.8.14", must_from=2,
      valid=YEAR, ask="Có thiết bị dự phòng cho tường lửa không, đang để ở đâu?"),
    C("core", "kien", "Switch core có dự phòng", 3, core, "Sơ đồ mạng, tính đường đi",
      f"{TCVN} mục 4.12.2.2 a, {ISO} A.8.14", must_from=2),
    C("day2", "kien", "Switch tầng nối lên bằng hai dây", 2, day2, "Sơ đồ mạng, LLDP",
      "Cisco Campus LAN Design Guide"),
    C("stp", "kien", "Đã chống vòng lặp giữa các switch", 2, stp, "Bản cấu hình đã lưu",
      "Cisco Campus LAN Design Guide", valid=YEAR,
      ask="Mọi switch đã bật STP hoặc cách chống vòng lặp tương đương chưa?"),
    C("cong", "kien", "Đủ cổng switch, còn dư để mở rộng", 1, cong, "Giám sát, phiếu nhu cầu",
      f"{ISO} A.8.6"),
    C("ap", "kien", "Đủ Wi-Fi cho số người dùng", 1, ap, "Phiếu nhu cầu", f"{ISO} A.8.6"),
    C("vung5", "vung", "Đủ vùng tối thiểu: máy chủ, DMZ, Wi-Fi, nội bộ, biên", 3, vung5,
      "Vùng an ninh", f"{TCVN} mục 4.12.2.2 b, {ISO} A.8.22", rank=2, must_from=2),
    C("vlan", "vung", "Có chia VLAN, không dùng một mạng chung", 2, vlan, "IP, VLAN",
      f"{TCVN} mục 3.12.2.1 b, {ISO} A.8.22"),
    C("tach", "vung", "Camera, máy in nằm ở VLAN riêng", 2, tach, "IP quản trị, vùng an ninh",
      "NSA Network Infrastructure Security Guide mục 2.2"),
    C("mgmt", "vung", "IP quản trị nằm ở vùng riêng", 2, mgmt, "IP quản trị của thiết bị",
      f"{TCVN} mục 5.12.2.2 b (cấp độ 3), nên có ở mọi cấp"),
    C("chieu", "vung", "Giữa các vùng chặn mặc định, chỉ mở dịch vụ cần", 3, chieu,
      "Vùng an ninh, kiểm tra cấu hình", f"{TCVN} mục 4.12.2.4 b, {ISO} A.8.20, A.8.22",
      must_from=1),
    C("csdl", "vung", "Cơ sở dữ liệu nằm ở vùng riêng", 2, csdl, "Sơ đồ máy chủ, IP, VLAN",
      f"{TCVN} mục 5.12.2.2 b (cấp độ 3)", rank=3, valid=YEAR,
      ask="Máy chủ cơ sở dữ liệu nằm ở vùng riêng chưa, hoặc không có cơ sở dữ liệu nào?"),
    C("eos", "vong", "Không dùng thiết bị hết hỗ trợ", 3, eos, "Hồ sơ thiết bị, bảng vòng đời",
      "NSA Network Infrastructure Security Guide mục 3.4, CIS Controls 12.1", must_from=1),
    C("fwm", "vong", "Firmware thuộc nhánh còn bản vá", 2, fwm, "Hồ sơ thiết bị, trang Bản vá",
      "CIS Controls 12.1", valid=YEAR,
      ask="Các thiết bị EveSystem chưa đối chiếu được có đang ở nhánh còn bản vá không?"),
    C("swcu", "vong", "Thiết bị mạng còn đủ sức chạy", 1, swcu, "Giám sát 30 ngày",
      f"{TCVN} mục 4.12.2.2 a, {ISO} A.8.6"),
    C("bh", "vong", "Thiết bị quan trọng còn bảo hành", 1, bh, "Hồ sơ thiết bị",
      f"{ISO} A.7.13"),
    C("n1", "may", "Một máy chủ hỏng, máy còn lại chạy hết máy ảo", 3, n1,
      "Sơ đồ máy chủ, giám sát", f"{ISO} A.8.14"),
    C("dl", "may", "Ổ lưu trữ còn trống", 2, dl, "Giám sát", f"{ISO} A.8.6"),
    C("raid", "may", "Ổ cứng có RAID, không có ổ hỏng", 2, raid, "Giám sát phần cứng",
      f"{ISO} A.8.14", valid=YEAR,
      ask="Các máy EveSystem chưa đọc được đã có RAID, không có ổ hỏng chưa?"),
    C("dc", "may", "Có hai Domain Controller", 2, dc, "Sơ đồ máy chủ, Active Directory",
      f"Tài liệu AD DS của Microsoft, {ISO} A.8.14", valid=YEAR,
      ask="Công ty có domain không? Có thì đã có Domain Controller thứ hai chưa?"),
    C("nap", "bak", "Backup nằm tách khỏi máy đang chạy", 2, nap, "Sơ đồ máy chủ, trang Backup",
      f"{TCVN} mục 4.11.2.4, {ISO} A.8.13", valid=YEAR,
      ask="Máy chủ, máy ảo đang backup về đâu, có tách khỏi máy đang chạy không?"),
    C("b321", "bak", "Đủ ba bản, một bản ở nơi khác (3-2-1)", 3, b321, "Sơ đồ máy chủ, bản sao",
      f"{TCVN} mục 5.11.2.3 a (cấp độ 3), nên có ở mọi cấp", must_from=1,
      valid=YEAR, ask="Đã có bản backup nào để ở địa điểm khác hoặc trên đám mây chưa?"),
    C("khoa", "bak", "Có bản backup không sửa, không xoá được", 3, khoa, "Quản trị viên khai",
      "Nguyên tắc 3-2-1-1-0", valid=YEAR,
      ask="Kho backup đã bật bản khoá (immutable snapshot, WORM) hoặc có bản để rời chưa?"),
    C("thu", "bak", "Đã thử khôi phục trong 3 tháng qua", 2, thu, "Sổ việc",
      f"{TCVN} mục 4.11.2.1, {ISO} A.8.13", valid=TEST_VALID,
      ask="Lần thử khôi phục gần nhất khôi phục được gì, có đạt không?"),
    C("ups", "dien", "Thiết bị chính chạy qua UPS", 2, ups, "Tủ rack, hồ sơ thiết bị",
      f"{TCVN} Phụ lục A.2.6 b, {ISO} A.7.11", valid=YEAR,
      ask="Thiết bị mạng chính, máy chủ quan trọng đã cắm qua UPS chưa?"),
    C("nhiet", "dien", "Nhiệt độ thiết bị trong mức cho phép", 1, nhiet, "Giám sát",
      f"{TCVN} Phụ lục A.2.5, {ISO} A.7.8", valid=YEAR,
      ask="Nơi đặt thiết bị có điều hoà, nhiệt độ có ổn định không?"),
    C("snmp", "qt", "Quản trị bằng giao thức có mã hoá", 2, snmp, "Giám sát, kiểm tra cấu hình",
      "CIS Controls 12.3, 12.6"),
    C("cfg", "qt", "Cấu hình thiết bị được sao lưu tự động", 2, cfg, "Backup thiết bị",
      f"{ISO} A.8.9, A.8.13"),
    C("log", "qt", "Nhật ký gửi về một nơi, giữ từ 1 tháng", 1, log, "Nhật ký thiết bị",
      f"{TCVN} mục 4.8.2.1, {ISO} A.8.15", rank=2),
    C("dot1x", "qt", "Máy lạ cắm dây không vào được mạng (802.1X)", 1, dot1x,
      "Bản cấu hình đã lưu", f"CIS Controls 12.6, {TCVN} mục 5.12.2.2 nêu kiểm soát thiết bị "
      "đầu cuối, không nêu tên 802.1X", rank=3, valid=YEAR,
      ask="Đã có cách chặn máy lạ cắm dây vào mạng chưa?"),
]  # fmt: skip
BY_KEY = {row.key: row for row in CRITERIA}
