from datetime import datetime
from pathlib import Path

from django.contrib import messages
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from accounts.roles import super_admin_only
from audit.log import record
from audit.models import AuditEvent
from core.stats import stat
from inventory.models import Device
from monitor.pages import data_page
from security.models import CLOSED, Source

from .models import Check, Controller

SCRIPT = Path(__file__).parent / "dc" / "EveJEA.ps1"
OLD_CHECKS = 6


def _with_dates(result):
    """Ngày giờ trong kết quả lưu dạng chữ, mẫu trang cần dạng ngày."""

    def day(text):
        return datetime.fromisoformat(text) if text else None

    idle = [row | {"last": day(row["last"]), "made": day(row["made"])} for row in result["idle"]]
    rows = [row | {"good_at": day(row["good_at"])} for row in result["sync"]["rows"]]
    return result | {"idle": idle, "sync": result["sync"] | {"rows": rows}}


@data_page
def controller_list(request):
    rows = list(Controller.objects.select_related("device__site").order_by("device__name"))
    for row in rows:
        row.last = row.device.ad_checks.filter(kind=Check.Kind.READ, state=Check.State.DONE).first()
    servers = Device.objects.filter(
        is_active=True, kind__in=(Device.Kind.SERVER, Device.Kind.VM), controller=None
    )
    context = {"rows": rows, "servers": servers.select_related("site").order_by("name")}
    return render(request, "directory/list.html", context)


def _stats(counts, result):
    idle, risky, sync = counts["idle"], counts.get("idle_admins"), counts["sync"]
    text = "có tài khoản quản trị" if risky else "hỏi lại rồi khoá" if idle else "không có"
    return [
        stat(
            "off",
            "Lâu không dùng",
            idle,
            text,
            "danger" if risky else "warning" if idle else "ok",
            unit="tài khoản",
        ),
        stat(
            "shield", "Có quyền quản trị", counts["admins"], "xem lại từng người", unit="tài khoản"
        ),
        stat("maintenance", "Lỗi đồng bộ", "Chưa rõ", "chưa đọc được", "warning")
        if sync is None
        else stat(
            "maintenance",
            "Lỗi đồng bộ",
            sync,
            "xem bảng bên dưới" if sync else "các DC khớp nhau",
            "danger" if sync else "ok",
        ),
        stat("server", "Đang bật", result["users"], "trong domain", unit="tài khoản"),
    ]


@super_admin_only
@data_page
def controller_detail(request, device_pk):
    """Trang này tự tải lại khi lần đang chạy xong."""
    device = get_object_or_404(Device.objects.select_related("site"), pk=device_pk)
    checks = device.ad_checks.select_related("user")
    good = checks.filter(kind=Check.Kind.READ, state=Check.State.DONE)
    last = good.exclude(result={}).first()
    context = {
        "device": device,
        "controller": Controller.objects.filter(device=device).first(),
        "newest": checks.first(),
        "proof": checks.filter(kind=Check.Kind.PROVE).first(),
        "last": last,
        "result": _with_dates(last.result) if last else None,
        "history": good[:OLD_CHECKS],
        "findings": device.findings.filter(source=Source.AD).exclude(state__in=CLOSED),
    }
    if context["result"]:
        context["stats"] = _stats(last.counts, context["result"])
    response = render(
        request,
        "directory/live.html" if request.headers.get("HX-Request") else "directory/detail.html",
        context,
    )
    if request.headers.get("HX-Request") and not (context["newest"] and context["newest"].is_live):
        response["HX-Refresh"] = "true"
    return response


@super_admin_only
@require_POST
def controller_remove(request, device_pk):
    controller = get_object_or_404(Controller, pk=device_pk)
    record(AuditEvent.Action.DELETE, f"Gỡ khai báo {controller}", obj=controller.device)
    controller.delete()
    messages.success(request, "Đã gỡ khai báo. Điểm kết nối trên DC vẫn còn, gỡ bằng script")
    return redirect("ad-danh-sach")


@require_GET
def script(request):
    return FileResponse(SCRIPT.open("rb"), as_attachment=True, filename=SCRIPT.name)
