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

from . import excel
from .forms import DeviceForm, SiteForm, UploadForm
from .models import Device, ImportDraft, Site

PER_PAGE = 50


@never_cache
@require_safe
def device_list(request):
    get = request.GET.get
    text = get("tim", "").replace("\0", "").strip()[:100]
    chosen = {"dia_diem": "", "loai": "", "bao_hanh": "", "ngung": ""}
    devices = Device.objects.select_related("site").search(text)
    if get("dia-diem", "").isdecimal() and len(get("dia-diem")) < 10:
        chosen["dia_diem"] = int(get("dia-diem"))
        devices = devices.filter(site=chosen["dia_diem"])
    if get("loai") in Device.Kind.values:
        chosen["loai"] = get("loai")
        devices = devices.filter(kind=chosen["loai"])
    if get("bao-hanh") in ("sap", "het"):
        chosen["bao_hanh"] = get("bao-hanh")
        devices = devices.warranty(chosen["bao_hanh"])
    chosen["ngung"] = get("ngung") == "1"
    devices = devices.filter(is_active=not chosen["ngung"])
    query = request.GET.copy()
    query.pop("trang", None)
    return render(
        request,
        "inventory/device_list.html",
        {
            "page": Paginator(devices, PER_PAGE).get_page(get("trang")),
            "sites": Site.objects.all(),
            "kinds": Device.Kind.choices,
            "text": text,
            "chosen": chosen,
            "filtering": bool(text) or any(chosen.values()),
            "query": query.urlencode(),
        },
    )


@never_cache
@require_safe
def device_detail(request, pk):
    device = get_object_or_404(Device.objects.select_related("site"), pk=pk)
    return render(request, "inventory/device_detail.html", {"device": device})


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
        messages.error(request, f"{site.name} còn thiết bị nên chưa xoá được")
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
