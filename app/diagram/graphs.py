"""Dữ liệu của từng sơ đồ: ô, đường nối, vị trí. Trang web, file xuất cùng dùng."""

from dataclasses import dataclass, field

from django.db.models import Count, F, Q

from backups.models import BackupJob
from inventory.models import Device, Site
from ipam.models import Subnet
from monitor.models import Monitor

from . import layout
from .health import GOOD, Health, State
from .models import InternetLine, Link, ServerRole, Zone

CARD = {"w": 200, "h": 88}
BIG = {"w": 268, "h": 136}
ICONS = {
    Device.Kind.FIREWALL: "shield",
    Device.Kind.ROUTER: "ip",
    Device.Kind.SWITCH: "ip",
    Device.Kind.WIFI: "wifi",
    Device.Kind.STORAGE: "backup",
    Device.Kind.CAMERA: "camera",
    Device.Kind.VM: "panel",
}
INTERNET = "net"
SLOW_MS = 100


@dataclass
class Graph:
    key: str
    title: str
    nodes: list = field(default_factory=list)
    edges: list = field(default_factory=list)
    can_move: bool = True

    start: str = ""

    def place(self, roots=()):
        self.is_arranged = layout.apply(self.key, self.nodes, self.edges, roots)
        return self

    @property
    def data(self):
        """Phần gửi cho trình duyệt vẽ."""
        return {
            "key": self.key,
            "title": self.title,
            "nodes": self.nodes,
            "edges": self.edges,
            "start": self.start,
        }


def node(key, icon, title, lines, state, size=None, **more):
    return {
        "id": key,
        "icon": icon,
        "title": title,
        "lines": [line for line in lines if line],
        "state": state.text,
        "level": state.level,
        **(size or CARD),
        **more,
    }


def device_key(pk):
    return f"d{pk}"


def device_node(device, state, line=""):
    model = " ".join(part for part in (device.vendor, device.model) if part)
    return node(
        device_key(device.pk),
        ICONS.get(device.kind, "device"),
        device.name,
        [line or model or device.get_kind_display()],
        state,
    )


def edge(key, a, b, label="", **more):
    return {"id": key, "a": a, "b": b, "label": label} | more


@dataclass
class Network:
    """Sơ đồ mạng của một địa điểm, kèm dữ liệu để kiểm tra theo quy tắc."""

    site: Site
    graph: Graph
    devices: list
    links: list
    lines: list
    gateway: Device | None
    states: dict
    health: Health


def network(site):
    health = Health()
    # Module nằm trong thiết bị chính, máy ảo nằm trong máy chủ nên không có dây mạng riêng.
    devices = list(
        Device.objects.filter(site=site, is_active=True, parent=None)
        .exclude(kind=Device.Kind.VM)
        .select_related("site", "rack")
    )
    links = list(
        Link.objects.shown()
        .filter(Q(a__site=site) | Q(b__site=site))
        .select_related("a__site", "b__site")
    )
    lines = list(InternetLine.objects.filter(device__in=devices).select_related("device"))
    row = Monitor.objects.filter(device__in=devices, is_gateway=True).first()
    here = {device.pk: device for device in devices}
    gateway = here.get(row.device_id) if row else None
    if gateway is None and lines:
        gateway = here[lines[0].device_id]
    states = {device.pk: health.of(device) for device in devices}
    nodes = [device_node(device, states[device.pk]) for device in devices]
    edges = []
    if lines:
        text = f"{len(lines)} đường truyền" if len(lines) > 1 else lines[0].name
        nodes.append(node(INTERNET, "cloud", "Internet", [text], State("")))
        by_device = {}
        for line in lines:
            by_device.setdefault(line.device_id, []).append(line)
        for pk, rows in by_device.items():
            ports = ", ".join(line.port or line.name for line in rows)
            edges.append(edge(f"i{pk}", INTERNET, device_key(pk), ports))
    far = {}
    for link in links:
        ends = []
        for device in (link.a, link.b):
            if device.pk in here:
                ends.append(device_key(device.pk))
            else:
                far.setdefault(device.site_id, device.site)
                ends.append(f"s{device.site_id}")
        if ends[0] == ends[1]:
            continue
        edges.append(_link_edge(link, *ends, states))
    for pk, other in far.items():
        nodes.append(node(f"s{pk}", "place", other.name, ["Địa điểm khác"], State("")))
    roots = [INTERNET, device_key(gateway.pk) if gateway else ""]
    graph = Graph(f"mang-{site.pk}", f"Sơ đồ mạng {site.name}", nodes, edges).place(roots)
    graph.start = roots[1]
    return Network(site, graph, devices, links, lines, gateway, states, health)


def _link_edge(link, a, b, states):
    label, level = link.ports_text, ""
    if any(pk in states and states[pk].text == "Mất kết nối" for pk in (link.a_id, link.b_id)):
        level = "danger"
    if link.needs_check:
        label, level = "Cần xác nhận lại", "warning"
    elif link.kind == Link.Kind.VPN:
        name = link.a_port or link.b_port
        label = name if name.upper().startswith("VPN") else f"VPN {name}".strip()
    return edge(f"l{link.pk}", a, b, label, level=level, dash=link.needs_check or level == "danger")


def sites():
    """Các địa điểm, đường nối giữa chúng."""
    health = Health()
    rows = list(
        Site.objects.annotate(
            active=Count("devices", filter=Q(devices__is_active=True), distinct=True)
        ).filter(active__gt=0)
    )
    gateways = {
        row.device.site_id: row.device
        for row in Monitor.objects.running().filter(is_gateway=True).select_related("device")
    }
    networks, lines = {}, {}
    for subnet in Subnet.objects.filter(site__in=rows):
        networks.setdefault(subnet.site_id, []).append(str(subnet.network))
    for line in InternetLine.objects.filter(device__is_active=True).select_related("device"):
        lines.setdefault(line.device.site_id, []).append(line)
        # Chưa chọn cửa ngõ ở phần giám sát thì lấy thiết bị nhận đường Internet.
        gateways.setdefault(line.device.site_id, line.device)
    latency = health.values("eve:latency:ms")
    lost = {}
    for device in Device.objects.filter(pk__in=health.watched):
        if health.online.get(device.pk) is False:
            lost[device.site_id] = lost.get(device.site_id, 0) + 1
    nodes = []
    for site in rows:
        gateway = gateways.get(site.pk)
        delay = latency.get(gateway.pk) if gateway else None
        nodes.append(
            node(
                f"s{site.pk}",
                "place",
                site.name,
                [
                    _comma(gateway.name if gateway else "", _some(networks.get(site.pk, []))),
                    _comma(
                        f"{site.active} thiết bị",
                        f"{len(lines[site.pk])} đường Internet" if site.pk in lines else "",
                    ),
                ],
                _site_state(health, gateway, delay, lost.get(site.pk, 0)),
                BIG,
            )
        )
    pairs = {}
    links = Link.objects.shown().exclude(a__site=F("b__site"))
    for link in links.select_related("a", "b"):
        ends = tuple(sorted((link.a.site_id, link.b.site_id)))
        pairs.setdefault(ends, []).append(link)
    vpns = health.vpns()
    edges = [_pair_edge(ends, found, vpns) for ends, found in pairs.items()]
    graph = Graph("lien-dia-diem", "Sơ đồ liên địa điểm", nodes, edges)
    busy = sorted(rows, key=lambda site: -sum(site.pk in ends for ends in pairs))
    return graph.place([f"s{site.pk}" for site in busy[:1]]), rows, pairs, health


def _comma(*parts):
    return ", ".join(part for part in parts if part)


def _some(names, shown=1):
    if len(names) <= shown:
        return ", ".join(names)
    return f"{', '.join(names[:shown])}, thêm {len(names) - shown} dải"


def _site_state(health, gateway, delay, lost):
    if gateway and health.online.get(gateway.pk) is False:
        return State("Mất kết nối", "danger")
    if lost:
        return State(f"{lost} thiết bị mất kết nối", "warning")
    if delay is not None:
        slow = delay >= SLOW_MS
        return State(
            f"Độ trễ {delay:.0f} ms{', chậm' if slow else ''}", "warning" if slow else "ok"
        )
    if gateway and health.online.get(gateway.pk):
        return GOOD
    return State("Chưa có số liệu" if gateway else "Chưa chọn thiết bị cửa ngõ")


def _pair_edge(ends, links, vpns):
    kinds = dict.fromkeys(link.get_kind_display() for link in links)
    state = {
        up
        for link in links
        for end in ((link.a_id, link.a_port.lower()), (link.b_id, link.b_port.lower()))
        if (up := vpns.get(end)) is not None
    }
    label, level = ", ".join(kinds), ""
    if any(link.needs_check for link in links):
        label, level = f"{label}, cần xác nhận lại", "warning"
    if False in state:
        label, level = f"{label}, đang đứt", "danger"
    return edge(
        f"p{ends[0]}-{ends[1]}", f"s{ends[0]}", f"s{ends[1]}", label, level=level, dash=bool(level)
    )


@dataclass
class Host:
    device: Device | None
    state: State
    load: str
    guests: list


@dataclass
class Nas:
    device: Device
    state: State
    protects: list
    copies: list
    jobs: int


def servers(site):
    """Máy chủ, máy ảo, NAS giữ backup, bản sao nữa."""
    health = Health()
    machines = list(
        Device.objects.filter(
            site=site, is_active=True, kind__in=(Device.Kind.SERVER, Device.Kind.VM)
        ).select_related("server_role__host", "server_role__backup_to")
    )
    for machine in machines:
        machine.job = getattr(machine, "server_role", None) or ServerRole(device=machine)
        machine.state = health.of(machine)
    cpu, ram = health.values("eve:cpu:percent"), health.values("eve:ram:percent")

    def load(device):
        parts = [("CPU", cpu.get(device.pk)), ("RAM", ram.get(device.pk))]
        return ", ".join(f"{name} {value:.0f}%" for name, value in parts if value is not None)

    guests = {}
    for machine in machines:
        if machine.kind == Device.Kind.VM:
            guests.setdefault(machine.job.host_id, []).append(machine)
    hosts = [
        Host(machine, machine.state, load(machine), guests.pop(machine.pk, []))
        for machine in machines
        if machine.kind == Device.Kind.SERVER
    ]
    # Máy ảo chưa chọn máy chủ.
    alone = [machine for rows in guests.values() for machine in rows]
    if alone:
        hosts.append(Host(None, State(""), "", alone))
    protects = {}
    for machine in machines:
        if machine.job.backup_to_id:
            protects.setdefault(machine.job.backup_to_id, []).append(machine)
    boxes = Device.objects.filter(
        Q(pk__in=protects) | Q(site=site, is_active=True, backup_copies__isnull=False)
    )
    jobs = dict(
        BackupJob.objects.watched()
        .values_list("source__device")
        .annotate(Count("pk"))
        .values_list("source__device", "pk__count")
    )
    stores = [
        Nas(
            box,
            health.of(box),
            protects.get(box.pk, []),
            list(box.backup_copies.all()),
            jobs.get(box.pk, 0),
        )
        for box in boxes.distinct().order_by("name").prefetch_related("backup_copies")
    ]
    graph = _server_graph(site, hosts, stores)
    return graph, hosts, stores, machines, health


def _server_graph(site, hosts, stores):
    nodes, edges, left = [], [], 0
    lowest = 0
    for index, host in enumerate(hosts):
        x = left + CARD["w"] / 2
        key = device_key(host.device.pk) if host.device else "rieng"
        if host.device:
            nodes.append(device_node(host.device, host.state, host.load) | {"x": x, "y": 44})
        else:
            text = "Chưa chọn máy chủ"
            nodes.append(node(key, "device", text, [], State("")) | {"x": x, "y": 44})
        before = key
        for row, guest in enumerate(host.guests, start=1):
            card = device_node(guest, guest.state, guest.job.role or "Máy ảo")
            card |= {"x": x, "y": 44 + row * 112}
            nodes.append(card)
            edges.append(edge(f"m{guest.pk}", before, card["id"]))
            before = card["id"]
        lowest = max(lowest, 44 + len(host.guests) * 112)
        host.last = before
        left = (index + 1) * (CARD["w"] + 48)
    room = max(left - 48, CARD["w"])
    for index, store in enumerate(stores):
        x = room * (index + 0.5) / len(stores)
        x = max(x, index * (CARD["w"] + 48) + CARD["w"] / 2)
        key = device_key(store.device.pk)
        if not any(item["id"] == key for item in nodes):
            text = f"Giữ backup của {len(store.protects)} máy" if store.protects else "NAS"
            card = device_node(store.device, store.state, text)
            nodes.append(card | {"x": x, "y": lowest + 180})
        for host in hosts:
            machines = [*([host.device] if host.device else []), *host.guests]
            count = sum(machine in store.protects for machine in machines)
            if count:
                edges.append(edge(f"b{key}-{host.last}", host.last, key, f"Backup {count} máy"))
        for number, copy in enumerate(store.copies):
            text = "Ngoài địa điểm" if copy.is_offsite else "Cùng địa điểm"
            card = node(f"c{copy.pk}", "cloud", copy.name, [text], State(""))
            nodes.append(card | {"x": x + number * (CARD["w"] + 32), "y": lowest + 340})
            edges.append(edge(f"c{copy.pk}", key, card["id"], "Chép tiếp"))
    title = f"Sơ đồ máy chủ {site.name}"
    return Graph(f"may-chu-{site.pk}", title, nodes, edges, can_move=False)


TONES = {
    Zone.Trust.OUTSIDE: "danger",
    Zone.Trust.PUBLIC: "warning",
    Zone.Trust.GUEST: "neutral",
    Zone.Trust.USER: "ok",
    Zone.Trust.CORE: "primary",
}


def zones(site):
    rows = list(Zone.objects.filter(site=site).prefetch_related("vlans", "zonerules_out"))
    nodes, edges = [], []
    for zone in rows:
        vlans = ", ".join(str(vlan.number) for vlan in zone.vlans.all())
        nodes.append(
            node(
                f"z{zone.pk}",
                "shield",
                zone.name,
                [zone.text, f"VLAN {vlans}" if vlans else ""],
                State(""),
                {"w": 280, "h": 116},
                tone=TONES[zone.trust],
            )
        )
        for rule in zone.zonerules_out.all():
            allowed = rule.is_allowed
            edges.append(
                edge(
                    f"r{rule.pk}",
                    f"z{rule.source_id}",
                    f"z{rule.target_id}",
                    rule.services if allowed else "Chặn",
                    arrow=True,
                    level="" if allowed else "danger",
                    dash=not allowed,
                )
            )
    graph = Graph(f"vung-{site.pk}", f"Sơ đồ vùng an ninh {site.name}", nodes, edges)
    order = {Zone.Trust.OUTSIDE: 0, Zone.Trust.CORE: 2}
    lanes = {0: [], 1: [], 2: []}
    for zone, card in zip(rows, nodes, strict=True):
        lanes[order.get(zone.trust, 1)].append(card)
    graph.place()
    if not graph.is_arranged:
        # Bên ngoài ở trên, máy chủ ở dưới, các vùng còn lại ở giữa.
        widest = max((len(lane) for lane in lanes.values()), default=1)
        for lane, cards in lanes.items():
            for index, card in enumerate(cards):
                card["x"] = round((index + 0.5) * widest / len(cards) * 360)
                card["y"] = 58 + lane * 240
    return graph, rows
