from django.contrib import messages
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, ProtectedError, Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from audit.log import record
from audit.models import AuditEvent
from core.params import choice_param, id_param, query_without_page, text_param
from expiry.items import of_device
from monitor import agent
from monitor.models import Monitor
from monitor.pages import device_context

from . import excel
from .forms import DeviceForm, SiteForm, UploadForm
from .models import Device, ImportDraft, Site

PER_PAGE = 50
HISTORY = 10


@never_cache
@require_safe
def device_list(request):
    text = text_param(request, "tim")
    chosen = {
        "dia_diem": id_param(request, "dia-diem"),
        "loai": choice_param(request, "loai", Device.Kind.values),
        "bao_hanh": choice_param(request, "bao-hanh", ("sap", "het")),
        "ngung": request.GET.get("ngung") == "1",
    }
    devices = Device.objects.select_related("site").search(text).warranty(chosen["bao_hanh"])
    if chosen["dia_diem"] is not None:
        devices = devices.filter(site=chosen["dia_diem"])
    if chosen["loai"]:
        devices = devices.filter(kind=chosen["loai"])
    devices = devices.filter(is_active=not chosen["ngung"])
    filter_count = sum(value not in ("", None, False) for value in chosen.values())
    return render(
        request,
        "inventory/device_list.html",
        {
            "page": Paginator(devices, PER_PAGE).get_page(request.GET.get("trang")),
            "sites": Site.objects.all(),
            "kinds": Device.Kind.choices,
            "text": text,
            "chosen": chosen,
            "filtering": bool(text) or filter_count > 0,
            "filter_count": filter_count,
            "query": query_without_page(request),
        },
    )


@never_cache
@require_safe
def device_detail(request, pk):
    device = get_object_or_404(Device.objects.select_related("site"), pk=pk)
    history = device.tasks.with_day().kept().order_by("-day", "-id")
    monitor = Monitor.objects.select_related("account", "device").filter(device=device).first()
    return render(
        request,
        "inventory/device_detail.html",
        {
            "device": device,
            "history": history[:HISTORY],
            "history_count": history.count(),
            "plans": device.plans.filter(is_active=True) if device.is_active else [],
            "expiries": of_device(device),
            "monitor": monitor,
            "open_incidents": device.incidents.open().select_related("site", "acked_by"),
            "incidents": device.incidents.all()[:HISTORY],
            "incident_total": device.incidents.count(),
            "agent_problem": agent.problem(device) if monitor and monitor.uses_agent else "",
        }
        | device_context(request, monitor),
    )


@never_cache
@require_http_methods(["GET", "POST"])
def device_edit(request, pk=None):
    device = get_object_or_404(Device, pk=pk) if pk else None
    if device is None and not Site.objects.exists():
        messages.warning(request, "Thêm địa điểm trước, sau đó mới thêm được thiết bị.")
        return redirect("dia-diem-them")
    form = DeviceForm(request.POST or None, instance=device)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                saved = form.save()
        except IntegrityError:
            # Hai lần bấm lưu cùng lúc đều qua được bước kiểm tra tên.
            form.add_error("name", "Tên này đã có")
        else:
            messages.success(request, f"Đã lưu {saved.name}")
            return redirect(saved)
    return render(request, "inventory/device_form.html", {"form": form, "device": device})


@require_POST
def device_retire(request, pk):
    device = get_object_or_404(Device, pk=pk)
    device.is_active = request.POST.get("dang-dung") == "1"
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
            f"{site.name} đang được dùng ở thiết bị, việc, kế hoạch, ngày hết hạn hoặc báo cáo "
            "nên chưa xoá được",
        )
    else:
        messages.success(request, f"Đã xoá {site.name}")
    return redirect("dia-diem")


@never_cache
@require_http_methods(["GET", "POST"])
def import_upload(request):
    form = UploadForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        file = form.cleaned_data["file"]
        try:
            rows = excel.read(file)
        except excel.FileProblem as problem:
            form.add_error("file", str(problem))
        else:
            ImportDraft.objects.filter(user=request.user).delete()
            draft = ImportDraft.objects.create(
                user=request.user, file_name=file.name[:255], rows=rows
            )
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
    draft = ImportDraft.objects.filter(pk=pk, user=request.user).first()
    if draft is None:
        messages.warning(request, "Bản xem trước không còn. Chọn lại file.")
        return redirect("nhap-excel")
    update = _update_chosen(request.GET)
    rows = excel.check(draft.rows, update)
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
    draft = get_object_or_404(ImportDraft, pk=pk, user=request.user)
    rows = excel.check(draft.rows, _update_chosen(request.GET))
    name = f"dong-loi-{timezone.localdate():%Y-%m-%d}.xlsx"
    return FileResponse(excel.errors_file(rows), as_attachment=True, filename=name)


@require_POST
def import_confirm(request, pk):
    update = _update_chosen(request.POST)
    try:
        # Lỗi giữa chừng thì bỏ toàn bộ, không để lại danh sách nhập dở.
        with transaction.atomic():
            draft = ImportDraft.objects.select_for_update().filter(pk=pk, user=request.user).first()
            if draft is None:
                messages.warning(request, "File này đã nhập rồi hoặc đã hết hạn.")
                return redirect("thiet-bi")
            rows = excel.check(draft.rows, update)
            good = [r for r in rows if not r.errors]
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
