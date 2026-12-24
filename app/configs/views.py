"""Các trang cấu hình thiết bị.

Trang nằm dưới /cong/ cần khoá mã hoá file nên chạy trong container cong. Trang còn lại chỉ đọc
cơ sở dữ liệu, chạy trong container web.
"""

from urllib.parse import urlencode

from django.contrib import messages
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import content_disposition_header, url_has_allowed_host_and_scheme
from django.utils.text import slugify
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from accounts.confirm import is_confirmed
from accounts.roles import super_admin_only
from audit.log import record
from audit.models import AuditEvent
from connect.forms import guess_platform
from connect.models import DeviceAccount
from hardening.check import check
from inventory.models import Device
from vault.client import SecretLost, VaultProblem
from vault.signals import secret_revealed

from . import bundle, compare, devices, files, guides, runner
from .forms import ConfigUploadForm, DownloadForm
from .models import ConfigCopy, ConfigRun

SHOWN = 5
BROKEN = "Không đọc được file cấu hình này. File bị hỏng, bị mất hoặc khoá mã hoá đã đổi."
TOO_BIG = "File lớn hơn 2 MB nên không so sánh trên trang. Tải hai bản về máy để so sánh."
NOT_READY = "Kho mật khẩu chưa sẵn sàng, thử lại sau một phút."


def device_context(device):
    """Phần Cấu hình đã lưu trên trang thiết bị."""
    last = device.config_runs.filter(what=ConfigRun.What.CONFIG, done_at__isnull=False).first()
    return {
        "configs": device.configs.select_related("change")[:SHOWN],
        "config_total": device.configs.count(),
        "can_read": runner.accounts().filter(device=device).exists(),
        "last_run": last,
    }


@require_POST
@super_admin_only
def ask(request, device_pk):
    """Nút Lưu cấu hình ngay. Trả về một mẩu trang, mẩu này tự hỏi lại tới khi xong."""
    device = get_object_or_404(Device, pk=device_pk, is_active=True)
    run = runner.ask(device, ConfigRun.Why.HAND, user=request.user)
    return _status(request, run)


@never_cache
@require_safe
@super_admin_only
def run_status(request, pk):
    return _status(request, get_object_or_404(ConfigRun.objects.select_related("copy"), pk=pk))


def _status(request, run):
    return render(request, "configs/run.html", {"run": run})


@require_POST
@super_admin_only
def reviewed(request, pk):
    copy = get_object_or_404(ConfigCopy.objects.select_related("device"), pk=pk)
    with transaction.atomic():
        rows = ConfigCopy.objects.filter(pk=pk, reviewed_at=None)
        if rows.update(reviewed_at=timezone.now(), reviewed_by=request.user):
            record(AuditEvent.Action.UPDATE, f"Đã xem thay đổi của {copy}", obj=copy.device)
    messages.success(request, "Đã đánh dấu đã xem")
    back = request.POST.get("ve", "")
    if url_has_allowed_host_and_scheme(back, {request.get_host()}, request.is_secure()):
        return redirect(back)
    return redirect(copy.device)


def _pick(copies, text):
    return next((copy for copy in copies if str(copy.pk) == text), None)


def _text(copy):
    return devices.comparable(copy.platform, files.read(copy).decode("utf-8", "replace"))


@never_cache
@require_safe
@super_admin_only
def compare_page(request, device_pk):
    device = get_object_or_404(Device, pk=device_pk)
    copies = list(device.configs.select_related("change", "reviewed_by"))
    if not copies:
        messages.info(request, f"{device} chưa có bản cấu hình nào.")
        return redirect(device)
    new = _pick(copies, request.GET.get("moi")) or copies[0]
    texts = [copy for copy in copies if copy.is_text]
    older = [copy for copy in texts if copy.taken_at < new.taken_at]
    old = _pick(older, request.GET.get("cu")) or (older[0] if older else None)
    whole = request.GET.get("ca-file") == "1"
    context = {
        "device": device,
        "copies": copies,
        "older": older,
        "new": new,
        "old": old,
        "whole": whole or old is None,
        "here": urlencode({"moi": new.pk, **({"cu": old.pk} if old else {})}),
        "keep_days": ConfigCopy.KEEP.days,
    }
    if new.is_text:
        try:
            after, before = _text(new), "" if whole or old is None else _text(old)
            if compare.is_too_big(before, after):
                context["error"] = TOO_BIG
            else:
                context |= _rows(before, after, whole or old is None)
        except files.FileBroken:
            context["error"] = BROKEN
        except (VaultProblem, SecretLost):
            context["error"] = NOT_READY
    return render(request, "configs/compare.html", context)


def _rows(before, after, whole):
    if whole:
        rows = [compare.Row("giong", n, line) for n, line in enumerate(_masked(after), 1)]
        return {"rows": rows[: compare.MAX_ROWS], "is_cut": len(rows) > compare.MAX_ROWS}
    rows, is_cut = compare.rows(before, after)
    kinds = [row.kind for row in rows]
    return {
        "rows": rows,
        "is_cut": is_cut,
        "added": kinds.count("them"),
        "removed": kinds.count("bo"),
        "secrets": kinds.count("bi-mat"),
    }


def _masked(text):
    return compare.masked_lines(text.rstrip("\n"))


@never_cache
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
@super_admin_only
def download(request, pk):
    """File gốc có mật khẩu nên hỏi như lúc xem mật khẩu, có tin báo."""
    copy = get_object_or_404(ConfigCopy.objects.select_related("device"), pk=pk)
    form = DownloadForm(request, request.user)
    if request.method == "POST" and is_confirmed(form, f"tải {copy}"):
        reason, whole = form.cleaned_data["reason"], form.cleaned_data["what"] == form.WHOLE
        try:
            data = bundle.as_zip(copy) if whole else files.read(copy)
        except files.FileBroken:
            form.add_error(None, BROKEN)
        except (VaultProblem, SecretLost):
            form.add_error(None, NOT_READY)
        else:
            what = f"{'bộ khôi phục' if whole else 'file'} {copy}"
            text = f"Tải {what}, lý do: {reason}"
            record(AuditEvent.Action.REVEAL, text, obj=copy.device)
            secret_revealed.send(sender=ConfigCopy, what=what, reason=reason)
            return _attachment(copy, data, whole)
    return render(request, "configs/download.html", {"copy": copy, "form": form})


def _attachment(copy, data, whole):
    day = timezone.localtime(copy.taken_at)
    ending = "zip" if whole else guides.ending(copy)
    name = f"{slugify(copy.device.name)}_{day:%Y-%m-%d_%H%M}.{ending}"
    if copy.file_name and not whole:
        name = copy.file_name
    response = HttpResponse(data, content_type="application/octet-stream")
    response.headers["Content-Disposition"] = content_disposition_header(True, name)
    return response


def _is_text(data):
    try:
        text = data.decode()
    except UnicodeDecodeError:
        return False
    return not any(ord(letter) < 32 and letter not in "\t\r\n\f" for letter in text)


@never_cache
@require_http_methods(["GET", "POST"])
@super_admin_only
def upload(request, device_pk):
    """Cho loại thiết bị EveSystem chưa tự đọc được, ví dụ UniFi Controller."""
    device = get_object_or_404(Device, pk=device_pk, is_active=True)
    form = ConfigUploadForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        file, data = form.cleaned_data["file"], form.cleaned_data["file"].read()
        try:
            copy, is_new = runner.keep(
                device,
                data,
                is_text=_is_text(data),
                file_name=file.name,
                note=form.cleaned_data["note"],
            )
        except (VaultProblem, SecretLost):
            form.add_error(None, NOT_READY)
        else:
            # Windows, ESXi không có file cấu hình để nạp, nạp gì cũng không phải cài đặt bảo mật.
            if copy.is_text and guess_platform(device) not in DeviceAccount.API_PORTS:
                check(device, guess_platform(device), data.decode())
            if is_new:
                record(AuditEvent.Action.CREATE, f"Nạp file {file.name} làm {copy}", obj=device)
                messages.success(request, f"Đã lưu {file.name}, file được mã hoá.")
            else:
                messages.info(request, "File này giống hệt bản đang có nên không lưu thêm.")
            return redirect(device)
    return render(request, "configs/upload.html", {"form": form, "device": device})
