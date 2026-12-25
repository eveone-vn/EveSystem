from django.contrib import messages
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, ProtectedError, Q, Sum
from django.db.models.functions import Coalesce
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from accounts.roles import super_admin_only
from alerts.fixes import PARAM as FROM_INCIDENT
from audit.log import record
from audit.models import AuditEvent
from brain.index import together
from configs.views import device_context as config_context
from core.look import ONE_YEAR
from core.net import host_is_ip
from core.params import choice_param, id_param, query_without, query_without_page, text_param
from core.sheets import FileProblem
from diagram.health import GROUPS, Health
from expiry.items import of_device
from monitor import agent, status
from monitor.models import Monitor
from monitor.pages import device_context
from monitor.prometheus import PrometheusDown
from stock.models import Handover

from . import excel, labels
from .forms import DeviceForm, LabelForm, ModuleForm, RackForm, SiteForm, UploadForm
from .models import Device, ImportDraft, ModuleMove, Rack, Site

PER_PAGE = 50
HISTORY = 10
DRAFT = ImportDraft.Kind.DEVICE


def _filtered(request):
    """Thiết bị theo bộ lọc trên địa chỉ trang. Danh sách, trang in tem cùng dùng."""
    text = text_param(request, "tim")
    chosen = {
        "dia_diem": id_param(request, "dia-diem"),
        "loai": choice_param(request, "loai", Device.Kind.values),
        "bao_hanh": choice_param(request, "bao-hanh", ("sap", "het")),
        "tu_rack": id_param(request, "tu-rack"),
        "ngung": request.GET.get("ngung") == "1",
    }
    devices = (
        Device.objects.select_related("site", "parent").search(text).warranty(chosen["bao_hanh"])
    )
    if chosen["dia_diem"] is not None:
        devices = devices.filter(site=chosen["dia_diem"])
    if chosen["loai"]:
        devices = devices.filter(kind=chosen["loai"])
    if chosen["tu_rack"] is not None:
        devices = devices.filter(rack=chosen["tu_rack"]).order_by("-rack_unit", "name")
    devices = devices.filter(is_active=not chosen["ngung"])
    return devices, chosen, text


def _numbers(rows, wants_trend):
    """Gắn CPU, RAM hiện tại, đường CPU 24 giờ vào từng thiết bị của trang đang xem."""
    keys = [row.pk for row in rows]
    try:
        loads = status.loads(keys)
        trends = status.cpu_trends(loads) if wants_trend else {}
    except PrometheusDown:
        return
    for row in rows:
        row.load, row.trend = loads.get(row.pk), trends.get(row.pk)


@never_cache
@require_safe
def device_list(request):
    devices, chosen, text = _filtered(request)
    health = Health()
    state = "" if chosen["ngung"] else choice_param(request, "tinh-trang", GROUPS)
    groups = (
        health.split(devices.select_related(None).only("is_active")) if not chosen["ngung"] else {}
    )
    if state:
        devices = devices.filter(pk__in=groups[state])
    page = Paginator(devices, PER_PAGE).get_page(request.GET.get("trang"))
    rows = list(page.object_list)
    for row in rows:
        row.state = health.of(row)
    if health.watched and not health.is_down:
        _numbers([row for row in rows if row.pk in health.watched], not chosen["bao_hanh"])
    page.object_list = rows
    filter_count = sum(value not in ("", None, False) for value in chosen.values())
    return render(
        request,
        "inventory/device_list.html",
        {
            "page": page,
            "groups": [(key, label, len(groups[key])) for key, label in GROUPS.items() if groups],
            "group_total": sum(map(len, groups.values())),
            "group_query": query_without(request, "trang", "tinh-trang"),
            "state": state,
            "is_down": health.is_down,
            "sites": Site.objects.all(),
            "racks": Rack.objects.select_related("site"),
            "kinds": Device.Kind.choices,
            "text": text,
            "chosen": chosen,
            "filtering": bool(text or state) or filter_count > 0,
            "filter_count": filter_count,
            "query": query_without_page(request),
        },
    )


@never_cache
@require_safe
def device_detail(request, pk):
    device = get_object_or_404(Device.objects.select_related("site", "rack", "parent"), pk=pk)
    history = device.tasks.with_day().kept().order_by("-day", "-id")
    monitor = Monitor.objects.select_related("account", "device").filter(device=device).first()
    accounts = list(device.accounts.all())
    return render(
        request,
        "inventory/device_detail.html",
        {
            "device": device,
            "modules": device.modules.all(),
            "moves": device.moves.select_related("before", "after", "by")[:HISTORY],
            "history": history[:HISTORY],
            "history_count": history.count(),
            "plans": device.plans.filter(is_active=True) if device.is_active else [],
            "expiries": of_device(device),
            "handovers": Handover.objects.filter(lines__device=device, cancel_reason="")[:3],
            "accounts": accounts,
            "protocols": {
                a.protocol: a.get_protocol_display() for a in accounts if a.protocol in a.PORTS
            }.items(),
            "changes": device.changes.all()[:HISTORY],
            "host_keys": device.host_keys.select_related("confirmed_by"),
            "monitor": monitor,
            # Sự cố mở trang này đã có dải hướng dẫn ở đầu trang, không nhắc lại lần nữa.
            "open_incidents": device.incidents.open()
            .exclude(pk=id_param(request, FROM_INCIDENT) or 0)
            .select_related("site", "acked_by"),
            "incidents": device.incidents.all()[:HISTORY],
            "incident_total": device.incidents.count(),
            "agent_problem": agent.problem(device) if monitor and monitor.uses_agent else "",
        }
        | device_context(request, monitor)
        | config_context(device),
    )


@never_cache
@require_http_methods(["GET", "POST"])
def device_edit(request, pk=None):
    device = get_object_or_404(Device, pk=pk) if pk else None
    parent = None
    if device is None and (parent_id := id_param(request, "gan-vao")) is not None:
        parent = get_object_or_404(Device, pk=parent_id, parent=None, is_active=True)
    if device is None and not Site.objects.exists():
        messages.warning(request, "Thêm địa điểm trước, sau đó mới thêm được thiết bị.")
        return redirect("dia-diem-them")
    if parent:
        blank = Device(parent=parent, site=parent.site, kind=Device.Kind.MODULE)
        form = DeviceForm(request.POST or None, instance=blank, user=request.user)
    else:
        form = DeviceForm(request.POST or None, instance=device, user=request.user)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                saved = form.save()
                if parent:
                    ModuleMove.objects.create(module=saved, after=parent, by=request.user)
        except IntegrityError:
            # Hai lần bấm lưu cùng lúc đều qua được bước kiểm tra tên, mã, chỗ trong tủ.
            form.add_error(None, "Tên, mã tài sản hoặc vị trí U vừa có thiết bị khác dùng")
        else:
            messages.success(request, f"Đã lưu {saved.name}")
            return redirect(parent or saved)
    return render(
        request,
        "inventory/device_form.html",
        {"form": form, "device": device, "parent": parent},
    )


@never_cache
@require_http_methods(["GET", "POST"])
def module_attach(request, pk):
    """Mở từ thiết bị chính thì chọn module để gắn, mở từ module thì chọn thiết bị chính mới."""
    device = get_object_or_404(Device.objects.select_related("parent"), pk=pk, is_active=True)
    moving = device.parent_id is not None
    form = ModuleForm(
        request.POST or None,
        module=device if moving else None,
        parent=None if moving else device,
    )
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        module, parent = (device, data["parent"]) if moving else (data["module"], device)
        _move_module(request, module, parent, data["note"])
        messages.success(request, f"Đã gắn {module.name} vào {parent.name}")
        return redirect(device)
    return render(
        request, "inventory/module_form.html", {"form": form, "device": device, "moving": moving}
    )


@require_POST
def module_detach(request, pk):
    module = get_object_or_404(Device, pk=pk, parent__isnull=False)
    before = module.parent
    _move_module(request, module, None, "")
    messages.success(request, f"Đã tháo {module.name} khỏi {before.name}")
    return redirect(module)


def _move_module(request, module, parent, note):
    with transaction.atomic():
        module = Device.objects.select_for_update(of=("self",)).get(pk=module.pk)
        before = module.parent
        module.parent = parent
        if parent:
            module.site = parent.site
            module.place = ""
            module.rack = module.rack_unit = None
        module.save()
        ModuleMove.objects.create(
            module=module, before=before, after=parent, by=request.user, note=note
        )


@require_POST
@super_admin_only
def device_retire(request, pk):
    device = get_object_or_404(Device, pk=pk)
    device.is_active = request.POST.get("dang-dung") == "1"
    if device.is_active and (taken := device.unit_clashes().first()):
        messages.warning(
            request,
            f"{device.units_text} của tủ {device.rack} đã có {taken}. "
            f"Xếp lại chỗ cho {device.name}.",
        )
        device.rack_unit = None
    device.save()
    if device.is_active:
        messages.success(request, f"{device.name} đã dùng trở lại")
    else:
        messages.success(request, f"{device.name} đã ngừng dùng, lịch sử vẫn giữ nguyên")
    return redirect(device)


@never_cache
@require_safe
def site_list(request):
    sites = Site.objects.annotate(
        active=Count("devices", filter=Q(devices__is_active=True)), total=Count("devices")
    )
    return render(request, "inventory/site_list.html", {"sites": sites})


@never_cache
@require_http_methods(["GET", "POST"])
def site_edit(request, pk=None):
    site = get_object_or_404(Site, pk=pk) if pk else None
    form = SiteForm(request.POST or None, instance=site)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                saved = form.save()
        except IntegrityError:
            form.add_error("name", "Đã có địa điểm này")
        else:
            messages.success(request, f"Đã lưu {saved.name}")
            return redirect("dia-diem")
    return render(request, "inventory/site_form.html", {"form": form, "site": site})


@require_POST
def site_delete(request, pk):
    site = get_object_or_404(Site, pk=pk)
    try:
        site.delete()
    except ProtectedError:
        messages.error(
            request,
            f"{site.name} đang được dùng ở thiết bị, tủ rack, việc, kế hoạch, ngày hết hạn "
            "hoặc báo cáo nên chưa xoá được",
        )
    else:
        messages.success(request, f"Đã xoá {site.name}")
    return redirect("dia-diem")


@never_cache
@require_safe
def rack_list(request):
    active = Q(devices__is_active=True)
    racks = Rack.objects.select_related("site").annotate(
        active=Count("devices", filter=active),
        used=Coalesce(
            Sum("devices__rack_height", filter=active & Q(devices__rack_unit__isnull=False)), 0
        ),
        total=Count("devices"),
    )
    return render(
        request,
        "inventory/rack_list.html",
        {"racks": racks, "has_site": Site.objects.exists()},
    )


@never_cache
@require_http_methods(["GET", "POST"])
def rack_edit(request, pk=None):
    rack = get_object_or_404(Rack, pk=pk) if pk else None
    if rack is None and not Site.objects.exists():
        messages.warning(request, "Thêm địa điểm trước, sau đó mới thêm được tủ rack.")
        return redirect("dia-diem-them")
    form = RackForm(request.POST or None, instance=rack)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                saved = form.save()
        except IntegrityError:
            form.add_error("name", "Địa điểm này đã có tủ cùng tên")
        else:
            messages.success(request, f"Đã lưu {saved.name}")
            return redirect("tu-rack")
    return render(request, "inventory/rack_form.html", {"form": form, "rack": rack})


@require_POST
def rack_delete(request, pk):
    rack = get_object_or_404(Rack, pk=pk)
    try:
        rack.delete()
    except ProtectedError:
        messages.error(request, f"{rack.name} còn thiết bị, kể cả thiết bị đã ngừng dùng")
    else:
        messages.success(request, f"Đã xoá {rack.name}")
    return redirect("tu-rack")


@never_cache
@require_http_methods(["GET", "POST"])
def import_upload(request):
    form = UploadForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        file = form.cleaned_data["file"]
        try:
            rows = excel.read(file)
        except FileProblem as problem:
            form.add_error("file", str(problem))
        else:
            draft = ImportDraft.start(request.user, DRAFT, file.name, rows)
            return redirect("nhap-excel-xem", draft.pk)
    return render(
        request, "inventory/import_upload.html", {"form": form, "has_site": Site.objects.exists()}
    )


@never_cache
@require_safe
def import_template(request):
    return FileResponse(
        excel.template_file(), as_attachment=True, filename="mau-danh-sach-thiet-bi.xlsx"
    )


def _update_chosen(params):
    return params.get("cap-nhat") == "1"


@never_cache
@require_safe
def import_preview(request, pk):
    draft = ImportDraft.objects.filter(pk=pk, user=request.user, kind=DRAFT).first()
    if draft is None:
        messages.warning(request, "Bản xem trước không còn. Chọn lại file.")
        return redirect("nhap-excel")
    update = _update_chosen(request.GET)
    rows = excel.check(draft.rows, request.user, update)
    good = [r for r in rows if not r.errors]
    return render(
        request,
        "inventory/import_preview.html",
        {
            "draft": draft,
            "update": update,
            "good": good,
            "good_new": sum(not r.updates for r in good),
            "good_update": sum(r.updates for r in good),
            "bad": [r for r in rows if r.errors],
        },
    )


@never_cache
@require_safe
def import_errors(request, pk):
    draft = get_object_or_404(ImportDraft, pk=pk, user=request.user, kind=DRAFT)
    rows = excel.check(draft.rows, request.user, _update_chosen(request.GET))
    name = f"dong-loi-{timezone.localdate():%Y-%m-%d}.xlsx"
    return FileResponse(excel.errors_file(rows), as_attachment=True, filename=name)


@require_POST
def import_confirm(request, pk):
    update = _update_chosen(request.POST)
    try:
        # Lỗi giữa chừng thì bỏ toàn bộ, không để lại danh sách nhập dở.
        with transaction.atomic():
            drafts = ImportDraft.objects.select_for_update()
            draft = drafts.filter(pk=pk, user=request.user, kind=DRAFT).first()
            if draft is None:
                messages.warning(request, "File này đã nhập rồi hoặc đã hết hạn.")
                return redirect("thiet-bi")
            rows = excel.check(draft.rows, request.user, update)
            good = [r for r in rows if not r.errors]
            with together():
                for row in good:
                    row.form.save()
            if good:
                record(
                    AuditEvent.Action.IMPORT,
                    f"Thiết bị từ Excel {draft.file_name[:120]}: {len(good)} dòng, "
                    f"bỏ {len(rows) - len(good)} dòng lỗi",
                )
                draft.delete()
    except IntegrityError:
        messages.error(request, "Danh sách thiết bị vừa thay đổi. Xem trước lại rồi nhập.")
        return redirect("nhap-excel-xem", pk)
    if not good:
        messages.error(request, "Chưa có dòng nào đúng để nhập")
        return redirect("nhap-excel-xem", pk)
    messages.success(request, f"Đã nhập {len(good)} thiết bị")
    return redirect("thiet-bi")


def _label_page(request, form, chosen=None):
    """Một thiết bị hoặc cả danh sách đang lọc. chosen: các ô đang đánh dấu, rỗng là tất cả."""
    if (pk := id_param(request, "thiet-bi")) is not None:
        devices = Device.objects.filter(pk=pk)
    else:
        devices = _filtered(request)[0]
    context = {
        "form": form,
        "items": [
            {"device": row, "qr": labels.qr(row), "on": chosen is None or row.pk in chosen}
            for row in devices[: labels.MAX_DEVICES]
        ],
        "total": devices.count(),
        "query": request.GET.urlencode(),
        "host_is_ip": host_is_ip(),
        "domain": labels.DOMAIN,
    }
    return render(request, "inventory/labels.html", context)


@never_cache
@require_safe
def label_page(request):
    size = labels.parse_size(request.COOKIES.get(labels.COOKIE, ""))
    return _label_page(request, LabelForm(size=size))


@never_cache
@require_POST
def label_pdf(request):
    form = LabelForm(request.POST)
    ids = [int(pk) for pk in request.POST.getlist("thiet-bi") if pk.isdecimal() and len(pk) < 10]
    if not form.is_valid():
        return _label_page(request, form, ids)
    devices = list(Device.objects.filter(pk__in=ids[: labels.MAX_DEVICES]))
    copies, size = form.cleaned_data["copies"], form.cleaned_data["mm"]
    if not devices:
        form.add_error(None, "Chọn ít nhất một thiết bị")
    elif len(devices) * copies > labels.MAX_PAGES:
        form.add_error("copies", f"Mỗi lần in tối đa {labels.MAX_PAGES} tem")
    if form.errors:
        return _label_page(request, form, ids)
    record(AuditEvent.Action.EXPORT, f"Tem QR, {len(devices)} thiết bị")
    file = labels.pdf(devices, size, copies)
    response = FileResponse(file, as_attachment=True, filename="tem-qr.pdf")
    # Mỗi máy tính nối một máy in riêng nên nhớ khổ nhãn trên từng trình duyệt.
    value = f"{size[0]}x{size[1]}"
    response.set_cookie(
        labels.COOKIE, value, max_age=ONE_YEAR, secure=True, httponly=True, samesite="Lax"
    )
    return response


@require_safe
def label_open(request, pk):
    """Địa chỉ trong mã QR."""
    return redirect(get_object_or_404(Device, pk=pk))
