"""Nội dung từng khối trên màn hình giám sát. Số liệu lấy từ Bàn điều hành của trang Tổng quan."""

from types import SimpleNamespace

from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.functional import cached_property

from alerts import flows
from alerts.thresholds import Thresholds
from expiry.items import due_soon
from internet import quality
from internet.models import NetSettings, latest
from internet.views import speed_stat
from monitor import infra, status
from monitor.charts import busiest_port, scale_of
from monitor.desk import Desk
from monitor.prometheus import query, query_range, quote

from . import plot
from .hide import hide_addresses, without_address
from .layout import ALERTS, KINDS, pixels

# Phần tên khối, lề trong khung chiếm chừng này, còn lại dành cho nội dung.
FRAME = 62
SIDES = 34
# Chiều cao một dòng của từng kiểu danh sách.
LINE, SHORT_LINE = 64, 46
SPEED = "toc-do"


class Source:
    """Số liệu của một lượt tính. Khối nào cũng dùng chung một Desk nên mỗi câu chỉ hỏi một lần."""

    def __init__(self, site=None):
        # Quản trị viên đã chọn khối nào được hiện, nên ở đây đọc đủ mọi phần.
        self.desk = Desk(SimpleNamespace(is_superuser=True, is_active=True, pk=None), site)
        self._tiles = None

    @cached_property
    def infra(self):
        return infra.read()

    @cached_property
    def thresholds(self):
        return Thresholds()

    def tile(self, key):
        if self._tiles is None:
            self._tiles = {row.key: row for row in self.desk.tiles()}
        return self._tiles[key]

    def alerts(self):
        return self.desk.blind_tiles()[0]


def _fit(room, line):
    return max(1, int(room // line))


def _tile(key):
    def build(source, width, room):
        if key == SPEED:
            return {"tile": speed_stat(latest(), NetSettings.load(), reverse("internet"))}
        return {"tile": source.alerts() if key == ALERTS else source.tile(key)}

    return build


def incidents(source, width, room):
    late = source.desk.lately()
    foot = [late["ended"], late["coming"]]
    # Đủ chỗ mới hiện phần sự cố vừa hết, giờ bảo trì.
    with_foot = room > 260 and any(foot)
    count = _fit(room - (76 if with_foot else 0), 66)
    rows = source.desk.incidents
    return late | {
        "title": f"Sự cố đang mở: {len(rows)}",
        "rows": rows[:count],
        "more": len(rows) - count,
        "with_foot": with_foot,
    }


def path(source, width, room):
    return source.desk.path()


def _busiest(device):
    port = busiest_port(device.pk)
    return f'device="{device.pk}", port={quote(port)}' if port else ""


def bandwidth(source, width, room):
    gateways = source.desk.gateways
    chosen = _busiest(gateways[0]) if gateways else ""
    if not chosen:
        return {"plot": None}
    start, end = plot.window(3 * 3600, 60)
    lines = []
    for way in ("in", "out"):
        rows = query_range(f"eve:port:{way}_bps{{{chosen}}}", start, end, 60)
        lines.append(rows[0][1] if rows else {})
    divide, unit = scale_of(max((v for row in lines for v in row.values()), default=0))
    lines = [{at: value / divide for at, value in row.items()} for row in lines]
    names = zip(("Vào", "Ra"), lines, strict=True)
    return {
        "title": f"Băng thông {gateways[0].name}, {unit}",
        "names": [(name, row[max(row)] if row else None) for name, row in names],
        "speed": latest(),
        "days_left": flows.days_left(),
        "plot": plot.draw(lines, start, end, 60, width - SIDES, room - 34),
    }


def day(source, width, room):
    rows = source.desk.day()["rows"]
    return {"rows": rows[: _fit(room - 30, 34)]}


def delay(source, width, room):
    gateways = source.desk.gateways
    if not gateways:
        return {"plot": None}
    start, end = plot.window(24 * 3600, 600)
    chosen = f'eve:latency:ms{{device="{gateways[0].pk}"}}'
    rows = query_range(f"avg_over_time({chosen}[10m])", start, end, 600)
    values = rows[0][1] if rows else {}
    now = query(chosen)
    return {
        "title": f"Thời gian trả lời {gateways[0].name}, ms",
        "now": now[0].value if now else None,
        "most": max(values.values(), default=None),
        "plot": plot.draw([values], start, end, 600, width - SIDES, room - 34),
    }


def quality_of(source, width, room):
    setup = NetSettings.load()
    target = quality.best(quality.targets(setup))
    if target is None:
        return {"plot": None}
    start, end = plot.window(24 * 3600, 600)
    chosen = f"eve:net:ms{{target={quote(target.address)}}}"
    rows = query_range(f"avg_over_time({chosen}[10m])", start, end, 600)
    values = rows[0][1] if rows else {}
    return {
        "target": target,
        "said": quality.said(target),
        "plot": plot.draw([values], start, end, 600, width - SIDES, room - 34),
    }


def load(source, width, room):
    return {"rows": source.desk.load()["rows"][: _fit(room - 32, 40)]}


def disks(source, width, room):
    return {"rows": status.fullest_disks(_fit(room, 62), source.desk.devices)}


def week(source, width, room):
    found = source.desk.week()
    return found | {"jobs": found["jobs"][: _fit(room - 60 - 44 * bool(found["configs"]), 46)]}


def hardware(source, width, room):
    found = source.desk.hardware()
    left = room - (76 if found["warm"] else 0)
    return found | {"rows": found["rows"][: _fit(left - LINE * bool(found["fine"]), LINE)]}


def _by_device(source, found):
    """[(thiết bị, số liệu)] của các thiết bị đang xem, theo tên."""
    devices = source.desk.devices
    rows = [(devices[key], row) for key, row in found.items() if key in devices]
    return sorted(rows, key=lambda pair: pair[0].name)


def power(source, width, room):
    rows = _by_device(source, source.infra.ups)
    rows.sort(key=lambda pair: (not pair[1].on_battery, pair[1].battery or 100))
    return {"rows": rows[: _fit(room, LINE)]}


def leases(source, width, room):
    rows = [
        {
            "device": device,
            "scope": scope,
            "name": without_address(scope.name, f"dải thứ {number}"),
        }
        for device, scopes in _by_device(source, source.infra.scopes)
        for number, scope in enumerate(status.graded(scopes, source.thresholds), start=1)
    ]
    rows.sort(key=lambda row: -row["scope"].percent)
    return {"rows": rows[: _fit(room, SHORT_LINE)]}


def directories(source, width, room):
    """Chỉ có số lượng. Tên tài khoản không bao giờ xuống màn hình này."""
    rows = _by_device(source, source.infra.ad)
    fresh = [row for _, row in rows if not row.is_stale()]
    late = [
        {"name": device.name, "partner": partner, "level": partner.level()}
        for device, row in rows
        if not row.is_stale()
        for partner in row.partners
        if partner.level()
    ]
    stale = [device.name for device, row in rows if row.is_stale()]
    # Khoá tài khoản được chép sang mọi DC của domain, nên lấy số lớn nhất của từng domain.
    domains = {}
    for row in fresh:
        domains[row.domain] = max(domains.get(row.domain, 0), row.locked)
    count = _fit(room - LINE, LINE)
    return {
        "is_empty": not rows,
        "has_count": bool(fresh),
        "locked": sum(domains.values()),
        "limit": source.thresholds.default.ad_locked,
        "stale": stale[:count],
        "late": late[: max(0, count - len(stale))],
        "total": len(rows),
    }


def findings(source, width, room):
    rows = source.desk._findings.select_related("device").by_level()
    count = _fit(room, LINE)
    rows = list(rows.order_by("weight", "due_on")[: count + 1])
    return {"rows": rows[:count]}


def expiries(source, width, room):
    site = source.desk.site
    rows = [
        row for row in due_soon(source.desk.today) if not (site and row.site not in (None, site))
    ]
    coming = [row for row in rows if row.left >= 0] + [row for row in rows if row.left < 0]
    return {"rows": coming[: _fit(room, LINE)]}


def changes(source, width, room):
    found = source.desk.changes()
    count = _fit(room, LINE)
    coming = found["coming"][:count]
    return found | {"coming": coming, "rows": list(found["rows"])[: count - len(coming)]}


BUILDERS = {
    "su-co": incidents,
    "duong": path,
    "bang-thong": bandwidth,
    "ket-noi-24h": day,
    "tra-loi": delay,
    "chat-luong": quality_of,
    "tai": load,
    "dung-luong": disks,
    "backup-7-ngay": week,
    "phan-cung": hardware,
    "ups": power,
    "dhcp": leases,
    "ad": directories,
    "can-va": findings,
    "het-han": expiries,
    "thay-doi": changes,
}
# Khối vẫn hiện được khi Prometheus dừng.
WITHOUT_METRICS = {ALERTS, SPEED, "su-co", "can-va", "het-han", "thay-doi"}


def render(source, key, w, h):
    """HTML của một khối, đã bỏ mọi địa chỉ IP."""
    kind = KINDS[key]
    width, height = pixels(w, h)
    context = {"kind": kind, "title": kind.title, "w": w, "h": h}
    if kind.is_number:
        name = "so"
        context |= _tile(key)(source, width, height)
        context["is_big"] = w > 1 and h > 1
    else:
        name = key
        context |= BUILDERS[key](source, width, height - FRAME)
    return hide_addresses(render_to_string(f"wall/blocks/{name}.html", context))
