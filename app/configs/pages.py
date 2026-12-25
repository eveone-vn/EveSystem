"""Trang Backup thiết bị: thiết bị nào có bản, bản cũ bao lâu, lần nào lỗi."""

from datetime import timedelta

from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Max, OuterRef, Q, Subquery
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_safe

from audit.log import record
from audit.models import AuditEvent
from core.params import choice_param, query_without_page
from core.stats import stat
from inventory.models import Device
from rescue.models import warning

from . import runner
from .forms import PinForm
from .models import ConfigCopy, ConfigRun

PER_PAGE = 25
RUNS = 15
ROLLBACKS = 5
# Mỗi đêm đọc một lần, quá mức này là đêm qua chưa đọc được.
OLD = timedelta(hours=26)
SHOWN = {"can-xem": "Cần xử lý", "dat": "Đạt"}


def _state(device, has_reader, now):
    """(lớp màu, chữ, có cần xử lý không)."""
    if not has_reader:
        if device.newest:
            return "", "Nạp file bằng tay", False
        return "chip-warning", "Chưa khai tài khoản", True
    if not device.newest:
        if device.last_error:
            return "chip-danger", "Chưa có bản nào", True
        return "chip-warning", "Chờ lần backup đầu tiên", True
    if device.last_error:
        return "chip-danger", "Lần gần nhất lỗi", True
    if now - device.newest > OLD:
        return "chip-warning", "Bản đã cũ", True
    return "chip-ok", "Đạt", False


def _devices():
    last = ConfigRun.objects.filter(
        device=OuterRef("pk"), what=ConfigRun.What.CONFIG, done_at__isnull=False
    ).order_by("-id")
    return (
        Device.objects.annotate(
            newest=Max("configs__last_seen"),
            copies=Count("configs"),
            last_error=Subquery(last.values("error")[:1]),
            last_at=Subquery(last.values("done_at")[:1]),
        )
        .select_related("site", "ear")
        .order_by("name")
    )


def _stats(rows, bad):
    start = timezone.now() - timedelta(days=1)
    good, alone = len(rows) - bad, sum(not row["can_read"] for row in rows)
    copies = sum(row["device"].copies for row in rows)
    fresh = ConfigCopy.objects.filter(taken_at__gte=start, is_first=False).count()
    return [
        stat("backupnet", "Đã có bản mới", good, "thiết bị đạt", "ok", "?xem=dat", f"/ {len(rows)}")
        if good
        else stat(
            "backupnet", "Đã có bản mới", 0, "chưa thiết bị nào đạt", "", "", f"/ {len(rows)}"
        ),
        stat("warn", "Cần xử lý", bad, "xem cột Tình trạng", "warning", "?xem=can-xem")
        if bad
        else stat("warn", "Cần xử lý", 0, "không có", "ok"),
        stat("vault", "Chưa khai tài khoản", alone, "EveSystem chưa tự backup được", "warning")
        if alone
        else stat("vault", "Chưa khai tài khoản", 0, "đã khai đủ", "ok"),
        stat(
            "change",
            "Cấu hình đổi",
            fresh,
            "bản mới trong 24 giờ qua",
            url=reverse("nhat-ky-thay-doi"),
        ),
        stat("history", "Bản đang giữ", copies, f"tự xoá sau {ConfigCopy.KEEP.days} ngày"),
    ]


@never_cache
@require_safe
def device_list(request):
    now, readers = timezone.now(), set(runner.accounts().values_list("device_id", flat=True))
    wanted = Q(kind__in=Device.NETWORK, parent=None) | Q(copies__gt=0) | Q(pk__in=readers)
    rows = []
    for device in _devices().filter(wanted, is_active=True):
        chip, state, is_bad = _state(device, device.pk in readers, now)
        row = {"device": device, "chip": chip, "state": state, "is_bad": is_bad}
        rows.append(row | {"can_read": device.pk in readers})
    rows.sort(key=lambda row: not row["is_bad"])
    bad = sum(row["is_bad"] for row in rows)
    shown = choice_param(request, "xem", SHOWN)
    context = {
        "rows": [row for row in rows if not shown or row["is_bad"] == (shown == "can-xem")],
        "total": len(rows),
        "bad": bad,
        "stats": _stats(rows, bad),
        "shown": shown,
        "tabs": [("", "Tất cả", len(rows)), ("can-xem", "Cần xử lý", bad)]
        + [("dat", "Đạt", len(rows) - bad)],
        "can_ask": bool(readers),
        "outside": warning(),
    }
    return render(request, "configs/device_list.html", context)


@never_cache
@require_safe
def device_page(request, device_pk):
    device = get_object_or_404(_devices(), pk=device_pk)
    can_read = runner.accounts().filter(device=device).exists()
    chip, state, _ = _state(device, can_read, timezone.now())
    copies = device.configs.select_related("change", "restore")
    runs = device.config_runs.filter(what=ConfigRun.What.CONFIG)
    context = {
        "device": device,
        "chip": chip,
        "state": state,
        "can_read": can_read,
        "page": Paginator(copies, PER_PAGE).get_page(request.GET.get("trang")),
        "query": query_without_page(request),
        "runs": runs.select_related("session", "change", "asked_by")[:RUNS],
        "keep_days": ConfigCopy.KEEP.days,
        "rollbacks": device.rollbacks.select_related("user")[:ROLLBACKS],
    }
    return render(request, "configs/device_page.html", context)


@require_POST
def ask_all(request):
    accounts = list(runner.accounts())
    for account in accounts:
        runner.ask(account.device, ConfigRun.Why.ALL, user=request.user)
    messages.success(
        request, f"Đang backup {len(accounts)} thiết bị. Tải lại trang để xem kết quả."
    )
    return redirect("backup-thiet-bi")


@require_POST
def pin(request, pk):
    form = PinForm(request.POST)
    with transaction.atomic():
        rows = ConfigCopy.objects.select_for_update(of=("self",)).select_related("device")
        copy = get_object_or_404(rows, pk=pk)
        if form.is_valid():
            copy.is_pinned = form.cleaned_data["ghim"]
            copy.pin_note = form.cleaned_data["note"] if copy.is_pinned else ""
            copy.save(update_fields=["is_pinned", "pin_note"])
            text = f"{'Ghim' if copy.is_pinned else 'Bỏ ghim'} {copy}"
            record(AuditEvent.Action.UPDATE, text, obj=copy.device)
            messages.success(
                request, "Đã ghim, bản này không tự xoá" if copy.is_pinned else "Đã bỏ ghim"
            )
        else:
            messages.error(request, "Ghi chú dài quá 200 ký tự")
    return redirect("backup-tb", copy.device_id)
