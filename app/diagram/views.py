import json

from django.contrib import messages
from django.db import IntegrityError, transaction
from django.http import FileResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from accounts.roles import can_open
from audit.log import record
from audit.models import AuditEvent
from core.params import id_param
from core.pdf import render as render_pdf
from core.pictures import PhotoProblem, read_jpeg, to_jpeg
from inventory.models import Device, Rack, Site
from monitor import status
from monitor.models import Monitor
from monitor.prometheus import PrometheusDown
from monitor.trial import NotReady

from . import checks, graphs, lldp
from .forms import CopyForm, InternetForm, LinkForm, PolicyForm, RuleForm, ServerForm, ZoneForm
from .health import Health
from .models import (
    BackupCopy,
    InternetLine,
    Link,
    LldpRead,
    Neighbour,
    OpenPolicy,
    ServerRole,
    Spot,
    Zone,
    ZoneRule,
)

MAX_SPOTS = 2000
FAR = 100_000
PDF_SIDE = 6000
HINTS = 5
SIGNS = ("ok", "warn", "bad")
TABS = [
    ("so-do", "Mạng"),
    ("so-do-dia-diem", "Liên địa điểm"),
    ("so-do-may-chu", "Máy chủ"),
    ("so-do-vung", "Vùng an ninh"),
    ("so-do-rack", "Tủ rack"),
    # Phần đánh giá nêu rõ điểm yếu của hệ thống nên cần thêm quyền xem Bảo mật.
    ("danh-gia", "Đánh giá"),
]


def pick_site(request):
    """Địa điểm đang xem. Không chọn thì lấy nơi có nhiều thiết bị nhất."""
    sites = list(Site.objects.order_by("name"))
    wanted = id_param(request, "dia-diem")
    site = next((row for row in sites if row.pk == wanted), None)
    if site is None and sites:
        counts = dict.fromkeys((row.pk for row in sites), 0)
        for pk in Device.objects.filter(is_active=True).values_list("site_id", flat=True):
            counts[pk] += 1
        site = max(sites, key=lambda row: counts[row.pk])
    return site, sites


def show_page(request, template, tab, site=None, sites=(), **context):
    tabs = [
        {
            "url": f"{reverse(name)}{f'?dia-diem={site.pk}' if site else ''}",
            "label": label,
            "current": name == tab,
        }
        for name, label in TABS
        if can_open(request.user, reverse(name))
    ]
    context |= {"tabs": tabs, "site": site, "sites": sites}
    if graph := context.get("graph"):
        # Trang chỉ mang theo các hình dùng tới, trình duyệt vẽ lại lên từng ô.
        context["icon_names"] = icon_names(graph)
    return render(request, template, context)


def icon_names(graph):
    return {*SIGNS, *(node["icon"] for node in graph.nodes)}


def _back(site, name="so-do"):
    return redirect(f"{reverse(name)}?dia-diem={site.pk}")


@never_cache
@require_safe
def network_page(request):
    site, sites = pick_site(request)
    if site is None:
        return show_page(request, "diagram/network.html", "so-do")
    net = graphs.network(site)
    # Mở từ cảnh báo thì chọn sẵn đúng thiết bị đang lỗi.
    chosen = id_param(request, "thiet-bi")
    if chosen in net.states:
        net.graph.start = graphs.device_key(chosen)
    known, strange = lldp.hints(site)
    ends = {}
    for link in net.links:
        for device_id in (link.a_id, link.b_id):
            port, other, other_port = link.other(device_id)
            ends.setdefault(device_id, []).append(
                {"port": port, "other": other, "other_port": other_port, "link": link}
            )
    lines = {}
    for line in net.lines:
        lines.setdefault(line.device_id, []).append(line)
    accounts = dict(
        Monitor.objects.filter(device__in=net.devices, account__isnull=False).values_list(
            "device_id", "account__name"
        )
    )
    try:
        loads = status.loads(net.health.watched & {device.pk for device in net.devices})
    except PrometheusDown:
        loads = {}
    panels = [
        {
            "key": graphs.device_key(device.pk),
            "device": device,
            "state": net.states[device.pk],
            "load": loads.get(device.pk),
            "snmp": accounts.get(device.pk, ""),
            "ends": ends.get(device.pk, []),
            "lines": lines.get(device.pk, []),
        }
        for device in net.devices
    ]
    reads = LldpRead.objects.filter(device__site=site)
    return show_page(
        request,
        "diagram/network.html",
        "so-do",
        site,
        sites,
        graph=net.graph,
        panels=panels,
        links=net.links,
        lines=net.lines,
        findings=checks.network(net),
        hints=known[:HINTS],
        hint_count=len(known),
        strange=strange,
        read_at=reads.order_by("-at").values_list("at", flat=True).first(),
        can_read=lldp.readable().filter(device__site=site).exists(),
        is_down=net.health.is_down,
    )


@never_cache
@require_safe
def site_page(request):
    graph, rows, pairs, health = graphs.sites()
    names = {site.pk: site for site in rows}
    links = [link for found in pairs.values() for link in found]
    return show_page(
        request,
        "diagram/sites.html",
        "so-do-dia-diem",
        graph=graph,
        rows=[{"key": f"s{pk}", "site": site} for pk, site in names.items()],
        links=links,
        findings=checks.sites(rows, pairs),
        is_down=health.is_down,
    )


@never_cache
@require_safe
def server_page(request):
    site, sites = pick_site(request)
    if site is None:
        return show_page(request, "diagram/servers.html", "so-do-may-chu")
    graph, hosts, stores, machines, health = graphs.servers(site)
    return show_page(
        request,
        "diagram/servers.html",
        "so-do-may-chu",
        site,
        sites,
        graph=graph,
        hosts=hosts,
        stores=stores,
        findings=checks.servers(hosts, stores, machines),
        is_down=health.is_down,
    )


@never_cache
@require_safe
def zone_page(request):
    site, sites = pick_site(request)
    if site is None:
        return show_page(request, "diagram/zones.html", "so-do-vung")
    graph, rows = graphs.zones(site)
    policies = list(OpenPolicy.objects.filter(source__site=site).select_related("source", "target"))
    return show_page(
        request,
        "diagram/zones.html",
        "so-do-vung",
        site,
        sites,
        graph=graph,
        zones=rows,
        rules=ZoneRule.objects.filter(source__site=site).select_related("source", "target"),
        policies=policies,
        findings=checks.zones(rows, policies),
    )


@never_cache
@require_safe
def rack_page(request):
    racks = list(Rack.objects.select_related("site"))
    wanted, place = id_param(request, "tu"), id_param(request, "dia-diem")
    rack = next((row for row in racks if row.pk == wanted), None)
    rack = rack or next((row for row in racks if row.site_id == place), racks[0] if racks else None)
    context = {"racks": racks, "rack": rack}
    if rack:
        health = Health()
        devices = list(rack.devices.filter(is_active=True).order_by("-rack_unit", "name"))
        for device in devices:
            device.state = health.of(device)
            device.site = rack.site
        context |= _rack_picture(rack, [row for row in devices if row.rack_unit])
        context["loose"] = [row for row in devices if not row.rack_unit]
        chosen = id_param(request, "thiet-bi")
        context["chosen"] = chosen
        context["is_down"] = health.is_down
    return show_page(
        request, "diagram/rack.html", "so-do-rack", rack.site if rack else None, **context
    )


UNIT = 30


def _parts(kind, y, units):
    """Cổng, khay ổ đĩa, màn hình vẽ trên mặt thiết bị cho dễ nhận ra loại máy."""
    Kind = Device.Kind
    parts = []
    if kind in (Kind.SWITCH, Kind.ROUTER, Kind.FIREWALL):
        count = 12 if kind == Kind.SWITCH else 6
        for column in range(count):
            for row in range(2):
                parts.append(("port", 262 + column * 14, y + 5 + row * 10, 10, 7))
        parts += [("fiber", 440 + side * 24, y + 8, 18, 11) for side in range(2)]
    elif kind in (Kind.SERVER, Kind.STORAGE):
        count, wide = (6, 34) if kind == Kind.SERVER else (4, 52)
        for unit in range(units):
            for column in range(count):
                parts.append(
                    ("bay", 262 + column * (wide + 3), y + 5 + unit * UNIT, wide, UNIT - 12)
                )
    elif kind == Kind.UPS:
        parts.append(("screen", 262, y + 5, 56, units * UNIT - 12))
        parts += [("vent", 340, y + 7 + row * 5, 140, 2) for row in range(units * 5)]
    else:
        parts += [("vent", 262, y + 7 + row * 5, 220, 2) for row in range(units * 5)]
    return [dict(zip(("kind", "x", "y", "w", "h"), part, strict=True)) for part in parts]


def _rack_picture(rack, devices):
    """Số đo để vẽ mặt trước tủ, U1 ở dưới cùng."""
    taken = {unit for row in devices for unit in range(row.rack_unit, row.top_unit + 1)}
    free, run = [], []
    for unit in range(rack.units, -1, -1):
        if unit and unit not in taken:
            run.append(unit)
        elif run:
            free.append((run[-1], run[0]))
            run = []
    boxes = [
        {
            "device": row,
            "y": (rack.units - row.top_unit) * UNIT + 1,
            "h": row.rack_height * UNIT - 2,
            "middle": (rack.units - row.top_unit) * UNIT + row.rack_height * UNIT / 2,
            "parts": _parts(row.kind, (rack.units - row.top_unit) * UNIT + 1, row.rack_height),
        }
        for row in devices
    ]
    return {
        "boxes": boxes,
        "marks": [
            {
                "unit": unit,
                "y": (rack.units - unit) * UNIT,
                "text_y": (rack.units - unit + 0.5) * UNIT,
            }
            for unit in range(rack.units, 0, -1)
        ],
        "height": rack.units * UNIT,
        "used": len(taken),
        "used_percent": round(100 * len(taken) / rack.units),
        "trouble": [row for row in devices if row.state.level in ("danger", "warning")],
        "free": free,
        "longest": max((top - low + 1 for low, top in free), default=0),
        "graph_key": f"rack-{rack.pk}",
    }


# ---- Bố cục, xuất file


def _title(key):
    """Tên sơ đồ theo mã. Mã lạ thì trả về rỗng, không lưu gì."""
    if key == "lien-dia-diem":
        return "Sơ đồ liên địa điểm"
    kind, _, number = key.rpartition("-")
    names = {
        "mang": (Site, "Sơ đồ mạng"),
        "may-chu": (Site, "Sơ đồ máy chủ"),
        "vung": (Site, "Sơ đồ vùng an ninh"),
        "rack": (Rack, "Sơ đồ tủ"),
        "de-xuat": (Site, "Sơ đồ đề xuất"),
    }
    if kind not in names or not number.isascii() or not number.isdecimal() or len(number) > 9:
        return ""
    model, title = names[kind]
    row = model.objects.filter(pk=number).first()
    return f"{title} {row}" if row else ""


@require_POST
def spots_save(request):
    """Trình duyệt gửi chỗ mới của các ô vừa kéo. Gửi danh sách rỗng là xếp lại từ đầu."""
    key = request.POST.get("so-do", "")
    if not _title(key):
        return JsonResponse({"ok": False}, status=404)
    try:
        rows = json.loads(request.POST.get("cho", ""))
        spots = {
            str(row["id"])[:30]: (
                max(-FAR, min(FAR, round(row["x"]))),
                max(-FAR, min(FAR, round(row["y"]))),
            )
            for row in rows[:MAX_SPOTS]
        }
    except (ValueError, TypeError, KeyError, OverflowError, AttributeError):
        return JsonResponse({"ok": False}, status=400)
    with transaction.atomic():
        if spots:
            Spot.objects.bulk_create(
                [Spot(diagram=key, node=node, x=x, y=y) for node, (x, y) in spots.items()],
                update_conflicts=True,
                unique_fields=["diagram", "node"],
                update_fields=["x", "y"],
            )
        else:
            Spot.objects.filter(diagram=key).delete()
    return JsonResponse({"ok": True})


@require_POST
def export_pdf(request):
    """Trình duyệt gửi hình đã vẽ, máy chủ đặt vào trang A4 kèm danh sách đường nối."""
    key = request.POST.get("so-do", "")
    title, upload = _title(key), request.FILES.get("anh")
    if not title or upload is None:
        return JsonResponse({"ok": False}, status=400)
    try:
        picture = read_jpeg(upload, PDF_SIDE)
    except PhotoProblem as problem:
        return JsonResponse({"ok": False, "why": str(problem)}, status=400)
    links = []
    if key.startswith("mang-"):
        site = int(key.removeprefix("mang-"))
        links = Link.objects.shown().filter(a__site=site) | Link.objects.shown().filter(
            b__site=site
        )
        links = links.select_related("a", "b").distinct()
    now = timezone.localtime()
    context = {"title": title, "now": now, "links": links, "wide": picture.width > picture.height}
    file = render_pdf("diagram/pdf.html", context, {"so-do.jpg": to_jpeg(picture)})
    record(AuditEvent.Action.EXPORT, f"{title}, file PDF")
    return FileResponse(file, as_attachment=True, filename=f"so-do-{key}-{now:%Y-%m-%d}.pdf")


# ---- Thêm, sửa, xoá


def _edit(request, form_class, row, back, title, note="", delete="", initial=None, **more):
    """Biểu mẫu chung của các mục trên sơ đồ. row: dòng đang sửa hoặc dòng mới."""
    form = form_class(request.POST or None, instance=row, initial=initial, **more)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                saved = form.save()
        except IntegrityError:
            form.add_error(None, "Vừa có dòng khác trùng với dòng này. Xem lại rồi lưu.")
        else:
            messages.success(request, f"Đã lưu {saved}")
            return redirect(back(saved) if callable(back) else back)
    context = {
        "form": form,
        "title": title,
        "note": note,
        "back": back(row) if callable(back) else back,
        "delete": delete if row.pk else "",
        "row": row,
    }
    return render(request, "diagram/form.html", context)


def _delete(request, row, back):
    name = str(row)
    row.delete()
    messages.success(request, f"Đã xoá {name}")
    return redirect(back)


def _network_of(row):
    """Quay lại sơ đồ của địa điểm có thiết bị này."""
    device_id = getattr(row, "a_id", None) or getattr(row, "device_id", None)
    place = Device.objects.filter(pk=device_id).values_list("site_id", flat=True).first()
    return f"{reverse('so-do')}?dia-diem={place}" if place else reverse("so-do")


@never_cache
@require_http_methods(["GET", "POST"])
def link_edit(request, pk=None):
    row = get_object_or_404(Link, pk=pk) if pk else Link()
    note = "Lưu lại là xác nhận đường nối này còn đúng." if row.needs_check else ""
    return _edit(
        request,
        LinkForm,
        row,
        _network_of,
        "Sửa đường nối" if pk else "Thêm đường nối",
        note,
        reverse("duong-noi-xoa", args=[pk]) if pk else "",
        initial={"a": id_param(request, "thiet-bi")} if not pk else None,
    )


@require_POST
def link_delete(request, pk):
    row = get_object_or_404(Link.objects.select_related("a", "b"), pk=pk)
    return _delete(request, row, _network_of(row))


@require_POST
def link_confirm(request, pk):
    row = get_object_or_404(Link.objects.select_related("a", "b"), pk=pk)
    row.confirm()
    row.save()
    messages.success(request, f"Đã xác nhận {row}")
    return redirect(_network_of(row))


@never_cache
@require_http_methods(["GET", "POST"])
def internet_edit(request, pk=None):
    row = get_object_or_404(InternetLine, pk=pk) if pk else InternetLine()
    return _edit(
        request,
        InternetForm,
        row,
        _network_of,
        "Sửa đường Internet" if pk else "Thêm đường Internet",
        delete=reverse("internet-xoa", args=[pk]) if pk else "",
        initial={"device": id_param(request, "thiet-bi")} if not pk else None,
        site=None if pk else id_param(request, "dia-diem"),
    )


@require_POST
def internet_delete(request, pk):
    row = get_object_or_404(InternetLine.objects.select_related("device"), pk=pk)
    return _delete(request, row, _network_of(row))


@require_POST
def lldp_read(request):
    site = get_object_or_404(Site, pk=id_param(request, "dia-diem"))
    try:
        good, failed = lldp.read_site(site)
    except NotReady:
        messages.error(request, "Phần đọc SNMP của EveSystem chưa chạy. Thử lại sau 1 phút.")
        return _back(site)
    text = f"Đã đọc LLDP của {good} thiết bị"
    if failed:
        messages.warning(request, f"{text}, {failed} thiết bị không trả lời.")
    else:
        messages.success(request, text)
    return _back(site)


@require_POST
def lldp_accept(request, pk):
    row = get_object_or_404(Neighbour.objects.select_related("device__site"), pk=pk)
    site = row.device.site
    hint = next((hint for hint in lldp.hints(site)[0] if hint.row.pk == row.pk), None)
    if hint is None:
        messages.info(request, "Gợi ý này đã có trên sơ đồ.")
        return _back(site)
    with transaction.atomic():
        link = lldp.accept(row, hint.other)
    messages.success(request, f"Đã đưa vào sơ đồ: {link}")
    return _back(site)


@require_POST
def lldp_ignore(request, pk):
    row = get_object_or_404(Neighbour.objects.select_related("device__site"), pk=pk)
    row.is_ignored = True
    row.save(update_fields=["is_ignored"])
    messages.success(request, "Đã bỏ qua gợi ý này")
    return _back(row.device.site)


@never_cache
@require_http_methods(["GET", "POST"])
def server_edit(request, pk):
    device = get_object_or_404(
        Device, pk=pk, kind__in=(Device.Kind.SERVER, Device.Kind.VM), is_active=True
    )
    row = ServerRole.objects.filter(device=device).first() or ServerRole(device=device)
    back = f"{reverse('so-do-may-chu')}?dia-diem={device.site_id}"
    return _edit(request, ServerForm, row, back, f"Vai trò của {device}")


@never_cache
@require_http_methods(["GET", "POST"])
def copy_edit(request, pk=None):
    row = get_object_or_404(BackupCopy, pk=pk) if pk else BackupCopy()

    def back(saved):
        place = Device.objects.filter(pk=saved.nas_id).values_list("site_id", flat=True).first()
        return f"{reverse('so-do-may-chu')}{f'?dia-diem={place}' if place else ''}"

    return _edit(
        request,
        CopyForm,
        row,
        back,
        "Sửa bản sao backup" if pk else "Thêm bản sao backup",
        delete=reverse("ban-sao-xoa", args=[pk]) if pk else "",
        initial={"nas": id_param(request, "nas")} if not pk else None,
    )


@require_POST
def copy_delete(request, pk):
    row = get_object_or_404(BackupCopy.objects.select_related("nas"), pk=pk)
    return _delete(request, row, f"{reverse('so-do-may-chu')}?dia-diem={row.nas.site_id}")


def _zones_url(site_id):
    return f"{reverse('so-do-vung')}?dia-diem={site_id}"


@never_cache
@require_http_methods(["GET", "POST"])
def zone_edit(request, pk=None):
    if pk:
        row = get_object_or_404(Zone, pk=pk)
    else:
        row = Zone(site=get_object_or_404(Site, pk=id_param(request, "dia-diem")))
    return _edit(
        request,
        ZoneForm,
        row,
        _zones_url(row.site_id),
        f"Sửa vùng {row}" if pk else f"Thêm vùng ở {row.site}",
        delete=reverse("vung-xoa", args=[pk]) if pk else "",
    )


@require_POST
def zone_delete(request, pk):
    row = get_object_or_404(Zone, pk=pk)
    return _delete(request, row, _zones_url(row.site_id))


def _pair_edit(request, model, form_class, pk, word, delete):
    if pk:
        row = get_object_or_404(model.objects.select_related("source__site"), pk=pk)
        site = row.source.site
    else:
        row, site = model(), get_object_or_404(Site, pk=id_param(request, "dia-diem"))
        if site.zones.count() < 2:
            messages.warning(request, "Thêm ít nhất hai vùng trước.")
            return redirect(_zones_url(site.pk))
    return _edit(
        request,
        form_class,
        row,
        _zones_url(site.pk),
        f"{'Sửa' if pk else 'Thêm'} {word}",
        delete=reverse(delete, args=[pk]) if pk else "",
        site=site,
    )


@never_cache
@require_http_methods(["GET", "POST"])
def rule_edit(request, pk=None):
    return _pair_edit(request, ZoneRule, RuleForm, pk, "quy định", "quy-dinh-xoa")


@never_cache
@require_http_methods(["GET", "POST"])
def policy_edit(request, pk=None):
    return _pair_edit(request, OpenPolicy, PolicyForm, pk, "policy đang mở", "policy-xoa")


@require_POST
def rule_delete(request, pk):
    row = get_object_or_404(ZoneRule.objects.select_related("source", "target"), pk=pk)
    return _delete(request, row, _zones_url(row.source.site_id))


@require_POST
def policy_delete(request, pk):
    row = get_object_or_404(OpenPolicy.objects.select_related("source"), pk=pk)
    return _delete(request, row, _zones_url(row.source.site_id))
