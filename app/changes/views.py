from datetime import timedelta
from urllib.parse import urlencode
from uuid import UUID

from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from audit.log import record
from audit.models import AuditEvent
from configs.models import ConfigCopy, ConfigRun
from connect.sessions import super_admin_only
from core.params import id_param, text_param
from inventory.models import Device
from work.models import Task

from . import steps
from .forms import CancelForm, ChangeForm, CloseForm
from .models import Change

PER_PAGE = 25
STATES = [("", "Tất cả"), ("dang-mo", "Đang mở"), ("da-dong", "Đã đóng"), ("da-huy", "Đã huỷ")]
UNEXPLAINED = 10


@never_cache
@require_safe
@super_admin_only
def change_list(request):
    text, state = text_param(request, "tim"), text_param(request, "trang-thai")
    found = Change.objects.search(text).state(state).prefetch_related("devices")
    unexplained = ConfigCopy.objects.unexplained().select_related("device")
    context = {
        "page": Paginator(found, PER_PAGE).get_page(request.GET.get("trang")),
        "query": urlencode({"tim": text, "trang-thai": state}),
        "text": text,
        "state": state,
        "states": STATES,
        "unexplained": unexplained[:UNEXPLAINED],
        "unexplained_total": unexplained.count(),
    }
    return render(request, "changes/list.html", context)


def _late_copy(request):
    """Phiếu bổ sung cho lần cấu hình đổi mà chưa có phiếu."""
    try:
        pk = UUID(request.GET.get("cau-hinh", ""))
    except ValueError:
        return None
    return ConfigCopy.objects.unexplained().select_related("device").filter(pk=pk).first()


def _first_values(request, copy):
    start = timezone.localtime().replace(second=0, microsecond=0)
    values = {"plan_start": start, "plan_end": start + timedelta(minutes=30), "devices": []}
    if copy:
        day = timezone.localtime(copy.taken_at)
        values |= {
            "title": f"Bổ sung: cấu hình {copy.device} đã đổi ngày {day:%d/%m/%Y}",
            "kind": Change.Kind.URGENT,
            "devices": [copy.device],
        }
    elif device := Device.objects.filter(pk=id_param(request, "thiet-bi"), is_active=True).first():
        values["devices"] = [device]
    if task := Task.objects.filter(pk=id_param(request, "viec"), closed_at=None).first():
        values |= {"task": task.pk, "title": task.title}
        if task.device_id and not values["devices"]:
            values["devices"] = [task.device]
    return values


@never_cache
@require_http_methods(["GET", "POST"])
@super_admin_only
def change_edit(request, pk=None):
    change = get_object_or_404(Change, pk=pk) if pk else None
    if change and (change.started_at or change.is_over):
        messages.error(request, "Phiếu đã bắt đầu làm nên không sửa nội dung được nữa.")
        return redirect(change)
    copy = None if change else _late_copy(request)
    initial = {} if change else _first_values(request, copy)
    form = ChangeForm(request.POST or None, instance=change, initial=initial, user=request.user)
    if request.method == "POST" and form.is_valid():
        saved = _save(request, form, change, copy)
        if saved:
            return redirect(saved)
        messages.error(request, "Phiếu vừa bắt đầu làm ở cửa sổ khác nên không sửa được nữa.")
        return redirect(change)
    return render(request, "changes/form.html", {"form": form, "change": change, "copy": copy})


@transaction.atomic
def _save(request, form, change, copy):
    before = set()
    if change:
        now = Change.objects.select_for_update().get(pk=change.pk)
        if now.started_at or now.is_over:
            return None
        before = {device.name for device in now.devices.all()}
        # Nội dung đổi thì phải duyệt lại.
        if now.approved_at and form.has_changed():
            form.instance.approved_at = None
            messages.info(request, "Nội dung đã đổi nên phiếu phải duyệt lại.")
    saved = form.save()
    after = {device.name for device in saved.devices.all()}
    if before != after:
        text = f"Thiết bị trong {saved.code}: {', '.join(sorted(after))}"
        record(AuditEvent.Action.UPDATE, text, obj=saved)
    if copy:
        ConfigCopy.objects.filter(pk=copy.pk, change=None).update(change=saved)
    if not change:
        steps.ask_backup(saved, ConfigRun.Why.BEFORE, request.user)
        messages.success(request, f"Đã lập phiếu {saved.code}")
    return saved


@never_cache
@require_safe
@super_admin_only
def change_page(request, pk):
    return _page(request, get_object_or_404(Change, pk=pk))


def _page(request, change, close_form=None, cancel_form=None):
    checks = steps.checks(change)
    runs = change.runs.select_related("device", "copy")
    context = {
        "change": change,
        "devices": change.devices.select_related("site"),
        "checks": checks,
        "ready": sum(check.is_ok for check in checks),
        "steps": _strip(change),
        "close_form": close_form or CloseForm(),
        "cancel_form": cancel_form or CancelForm(),
        "sessions": change.sessions.select_related("device", "user"),
        "configs": change.configs.select_related("device"),
        "runs": runs[:20],
        "waiting": any(run.done_at is None and not run.is_late for run in runs),
        "can_backup": bool(steps.readable(change)),
    }
    return render(request, "changes/detail.html", context)


def _strip(change):
    """Các bước kèm dấu xong, đang làm, chưa tới."""
    now = change.step
    return [
        {"name": name, "state": "xong" if i < now else "dang" if i == now else "chua"}
        for i, name in enumerate(Change.STEPS)
    ]


def _move(request, pk, action, done, **data):
    change = get_object_or_404(Change, pk=pk)
    try:
        change = steps.move(change.pk, action, request.user, **data)
    except steps.NotReady as problem:
        messages.error(request, str(problem))
    else:
        messages.success(request, done)
    return redirect(change)


@require_POST
@super_admin_only
def approve(request, pk):
    return _move(request, pk, "duyet", "Đã duyệt phiếu")


@require_POST
@super_admin_only
def start(request, pk):
    return _move(request, pk, "bat-dau", "Đã bắt đầu, giờ bắt đầu được ghi lại")


@require_POST
@super_admin_only
def finish(request, pk):
    return _move(request, pk, "xong", "Đã ghi giờ làm xong. Kiểm tra lại rồi đóng phiếu.")


@require_POST
@super_admin_only
def close(request, pk):
    change = get_object_or_404(Change, pk=pk)
    form = CloseForm(request.POST)
    if not form.is_valid():
        return _page(request, change, close_form=form)
    return _move(request, pk, "dong", f"Đã đóng phiếu {change.code}", **form.cleaned_data)


@require_POST
@super_admin_only
def cancel(request, pk):
    change = get_object_or_404(Change, pk=pk)
    form = CancelForm(request.POST)
    if not form.is_valid():
        return _page(request, change, cancel_form=form)
    return _move(request, pk, "huy", f"Đã huỷ phiếu {change.code}", **form.cleaned_data)


@require_POST
@super_admin_only
def backup(request, pk):
    """Lấy lại bản sao lưu cho mọi thiết bị trong phiếu."""
    change = get_object_or_404(Change, pk=pk)
    why = ConfigRun.Why.AFTER if change.finished_at else ConfigRun.Why.BEFORE
    if not change.is_over and not change.runs.waiting().exists():
        steps.ask_backup(change, why, request.user)
    return redirect(change)
