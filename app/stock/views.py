from urllib.parse import urlencode

from django.contrib import messages
from django.core.files.storage import default_storage
from django.core.paginator import Paginator
from django.db import transaction
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from audit.log import record
from audit.models import AuditEvent
from core.params import id_param, text_param
from core.pdf import render as render_pdf
from core.stats import stat
from inventory.models import Device
from work import photos
from work.views import photo_file

from . import rules
from .forms import CancelForm, CountForm, HandoverForm, ItemForm, LineForm, SlipForm
from .models import Handover, HandoverLine, HandoverPhoto, Item, Slip

PER_PAGE = 50
RECENT = 8


def _stats(kinds, low):
    unsigned = Handover.objects.filter(signed_at=None, cancel_reason="").count()
    month = timezone.localdate().replace(day=1)
    slips = Slip.objects.filter(day__gte=month).count()
    text = "chưa có bản đã ký" if unsigned else "đã ký đủ"
    return [
        stat("stock", "Loại vật tư", kinds, "đang dùng"),
        stat(
            "warn",
            "Sắp hết",
            low,
            "đã chạm mức báo" if low else "đủ dùng",
            "warning" if low else "ok",
        ),
        stat(
            "report",
            "Biên bản chờ ký",
            unsigned,
            text,
            "warning" if unsigned else "ok",
            reverse("ban-giao"),
        ),
        stat("history", "Phiếu nhập, xuất", slips, "trong tháng này"),
    ]


@never_cache
@require_safe
def stock_home(request):
    text = text_param(request, "tim")
    items = Item.objects.filter(is_active=True).search(text).with_stock().order_by("name", "pk")
    page = Paginator(items, PER_PAGE).get_page(request.GET.get("trang"))
    kinds, low = Item.objects.filter(is_active=True).count(), Item.objects.low().count()
    context = {
        "stats": _stats(kinds, low),
        "kinds": kinds,
        "page": page,
        "query": urlencode({"tim": text}),
        "text": text,
        "stopped": Item.objects.filter(is_active=False),
        "handovers": Handover.objects.prefetch_related("lines")[:RECENT],
        "handover_count": Handover.objects.count(),
    }
    return render(request, "stock/home.html", context)


@never_cache
@require_safe
def item_detail(request, pk):
    item = get_object_or_404(Item.objects.with_stock(), pk=pk)
    slips = item.slips.select_related("device", "handover", "by")
    page = Paginator(slips, PER_PAGE).get_page(request.GET.get("trang"))
    context = {"item": item, "page": page, "query": "", "form": CountForm()}
    return render(request, "stock/item_detail.html", context)


@never_cache
@require_http_methods(["GET", "POST"])
def item_edit(request, pk=None):
    item = get_object_or_404(Item, pk=pk) if pk else None
    form = ItemForm(request.POST or None, instance=item)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        messages.success(request, f"Đã lưu {saved}")
        return redirect(saved)
    return render(request, "stock/item_form.html", {"form": form, "item": item})


@never_cache
@require_http_methods(["GET", "POST"])
def slip_new(request, kind):
    if not Item.objects.filter(is_active=True).exists():
        messages.warning(request, "Thêm vật tư trước, sau đó mới nhập, xuất kho được.")
        return redirect("vat-tu-them")
    form = SlipForm(
        request.POST or None,
        instance=Slip(kind=kind, by=request.user),
        initial={"item": id_param(request, "vat-tu"), "device": id_param(request, "thiet-bi")},
    )
    if request.method == "POST" and form.is_valid():
        slip = form.save(commit=False)
        try:
            rules.write_slip(slip)
        except rules.NotEnough as problem:
            form.add_error("quantity", str(problem))
        else:
            left = rules.stock_of(slip.item)
            unit = slip.item.unit.lower()
            messages.success(
                request,
                f"Đã lập phiếu {slip.code}: {slip.get_kind_display().lower()} {slip.quantity} "
                f"{unit} {slip.item}. Tồn {left} {unit}",
            )
            return redirect(slip.item)
    context = {"form": form, "kind": kind, "title": "Nhập kho" if kind == "in" else "Xuất kho"}
    return render(request, "stock/slip_form.html", context)


@require_POST
def item_count(request, pk):
    item = get_object_or_404(Item, pk=pk)
    form = CountForm(request.POST)
    if not form.is_valid():
        messages.error(request, form.errors["counted"][0])
        return redirect(item)
    slip = rules.count_stock(item, form.cleaned_data["counted"], request.user)
    if slip:
        messages.success(request, f"Đã lập phiếu {slip.code} cho phần chênh lệch")
    else:
        messages.success(request, "Số đếm khớp với sổ, không cần lập phiếu")
    return redirect(item)


@never_cache
@require_safe
def handover_list(request):
    text = text_param(request, "tim")
    found = Handover.objects.search(text).prefetch_related("lines")
    page = Paginator(found, PER_PAGE).get_page(request.GET.get("trang"))
    context = {"page": page, "query": urlencode({"tim": text}), "text": text}
    return render(request, "stock/handover_list.html", context)


def _open(pk):
    """Biên bản còn sửa được. Gọi trong transaction, khoá dòng để không bị ký giữa chừng."""
    return Handover.objects.select_for_update().get(pk=pk)


@never_cache
@require_http_methods(["GET", "POST"])
def handover_edit(request, pk=None):
    handover = get_object_or_404(Handover, pk=pk) if pk else None
    if handover and handover.is_locked:
        messages.error(request, "Biên bản đã khoá nên không sửa được")
        return redirect(handover)
    device = None
    if handover is None:
        device = Device.objects.filter(pk=id_param(request, "thiet-bi"), is_active=True).first()
    initial = {}
    if handover is None:
        user = request.user
        initial = {"staff": user.get_full_name() or user.get_username()}
        if device and device.holder and request.GET.get("loai") == "thu-hoi":
            initial |= {"kind": Handover.Kind.RETURN, "person": device.holder}
    form = HandoverForm(request.POST or None, instance=handover or Handover(), initial=initial)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            if handover and _open(handover.pk).is_locked:
                messages.error(request, "Biên bản vừa khoá nên không sửa được")
                return redirect(handover)
            saved = form.save()
            if device:
                line = HandoverLine(handover=saved, device=device)
                line.fill()
                line.save()
        messages.success(request, f"Đã lưu biên bản {saved}")
        return redirect(saved)
    context = {"form": form, "handover": handover, "device": device}
    return render(request, "stock/handover_form.html", context)


def _page(request, handover, line_form=None):
    pictures = list(handover.photos.all())
    lines = list(handover.lines.select_related("device", "item"))
    if line_form is None and not handover.is_locked:
        line_form = LineForm(instance=HandoverLine(handover=handover))
    context = {
        "handover": handover,
        "lines": lines,
        "line_form": line_form,
        "slips": handover.slips.select_related("item"),
        "before": [photo for photo in pictures if not photo.is_signed],
        "signed": [photo for photo in pictures if photo.is_signed],
        "max_photos": min(photos.MAX_PER_SEND, photos.MAX_PER_RECORD - len(pictures)),
        "cancel": CancelForm(),
    }
    return render(request, "stock/handover_detail.html", context)


@never_cache
@require_safe
def handover_detail(request, pk):
    return _page(request, get_object_or_404(Handover, pk=pk))


@never_cache
@require_POST
def line_add(request, pk):
    with transaction.atomic():
        handover = get_object_or_404(Handover.objects.select_for_update(), pk=pk)
        if handover.is_locked:
            messages.error(request, "Biên bản đã khoá nên không thêm được")
            return redirect(handover)
        form = LineForm(request.POST, instance=HandoverLine(handover=handover))
        if not form.is_valid():
            return _page(request, handover, form)
        form.save()
    return redirect(handover)


@require_POST
def line_delete(request, pk):
    line = get_object_or_404(HandoverLine, pk=pk)
    with transaction.atomic():
        handover = _open(line.handover_id)
        if handover.is_locked:
            messages.error(request, "Biên bản đã khoá nên không bỏ dòng được")
        else:
            for line in handover.lines.filter(pk=pk):
                line.delete()
    return redirect(handover)


@require_POST
def handover_sign(request, pk):
    handover = get_object_or_404(Handover, pk=pk)
    try:
        handover = rules.sign(pk, request.user)
    except (rules.CannotSign, rules.NotEnough) as problem:
        messages.error(request, str(problem))
    else:
        messages.success(request, f"Đã khoá biên bản {handover}, cập nhật người giữ, kho vật tư")
    return redirect(handover)


@require_POST
def handover_cancel(request, pk):
    form = CancelForm(request.POST)
    with transaction.atomic():
        handover = get_object_or_404(Handover.objects.select_for_update(), pk=pk)
        if handover.is_locked:
            messages.error(request, "Biên bản này đã khoá")
        elif not form.is_valid():
            messages.error(request, form.errors["reason"][0])
        else:
            handover.cancel_reason = form.cleaned_data["reason"]
            handover.save()
            messages.success(request, f"Đã huỷ biên bản {handover}")
    return redirect(handover)


@never_cache
@require_safe
def handover_pdf(request, pk):
    handover = get_object_or_404(Handover, pk=pk)
    file = render_pdf(
        "stock/handover_pdf.html",
        {
            "handover": handover,
            "lines": handover.lines.all(),
            "photo_count": handover.photos.filter(is_signed=False).count(),
            "made_at": timezone.now(),
        },
    )
    record(AuditEvent.Action.EXPORT, f"Tải biên bản {handover}", request=request)
    name = f"bien-ban-{handover.code.lower()}.pdf"
    return FileResponse(file, as_attachment=True, filename=name)


@require_POST
def handover_photo_add(request, pk):
    uploads = request.FILES.getlist("photos")
    signed = request.POST.get("ban-ky") == "1"
    with transaction.atomic():
        handover = get_object_or_404(Handover.objects.select_for_update(), pk=pk)
        try:
            if handover.cancel_reason:
                raise photos.PhotoProblem("Biên bản đã huỷ nên không thêm ảnh được")
            if handover.signed_at and not signed:
                raise photos.PhotoProblem("Biên bản đã ký, chỉ thêm được ảnh bản đã ký")
            if not uploads:
                raise photos.PhotoProblem("Chọn ít nhất một ảnh")
            cleaned = photos.clean_all(uploads, handover.photos.count(), "biên bản")
            photos.store(handover.photos, cleaned, is_signed=signed)
        except photos.PhotoProblem as problem:
            messages.error(request, str(problem))
        else:
            messages.success(request, f"Đã thêm {len(cleaned)} ảnh")
    return redirect(handover)


@never_cache
@require_safe
def handover_photo(request, pk):
    return photo_file(request, pk, HandoverPhoto)


@require_POST
def handover_photo_delete(request, pk):
    with transaction.atomic():
        photo = get_object_or_404(HandoverPhoto, pk=pk)
        handover = _open(photo.handover_id)
        if handover.is_locked:
            messages.error(request, "Biên bản đã khoá nên không xoá ảnh được")
        elif HandoverPhoto.objects.filter(pk=pk).exists():
            default_storage.delete(photo.file)
            photo.delete()
            messages.success(request, "Đã xoá ảnh")
    return redirect(handover)
