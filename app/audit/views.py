import tempfile

from django.core.paginator import Paginator
from django.http import FileResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_safe

from accounts import mfa
from core.xlsx import add_table, workbook

from .log import record
from .models import AuditEvent

PER_PAGE = 25


def _filtered(params):
    events = AuditEvent.objects.all()
    action = params.get("hanh-dong", "")
    if action in AuditEvent.Action.values:
        return events.filter(action=action), action
    return events, ""


@never_cache
@require_safe
def settings_view(request):
    if "hanh-dong" in request.GET:
        # Tin đã gửi qua Zalo, email trước v0.1.7 trỏ tới đây, lúc đó nhật ký nằm chung trang.
        return redirect(f"{reverse('kiem-toan')}?{request.GET.urlencode()}")
    return render(request, "audit/settings.html", {"codes_left": mfa.codes_left(request.user)})


@never_cache
@require_safe
def event_list(request):
    events, action = _filtered(request.GET)
    if not request.user.is_superuser:
        # Tài khoản thường chỉ xem việc của chính mình, nhật ký cả hệ thống dành cho Super Admin.
        events = events.filter(actor=request.user)
    return render(
        request,
        "audit/events.html",
        {
            "page": Paginator(events, PER_PAGE).get_page(request.GET.get("trang")),
            "actions": AuditEvent.Action.choices,
            "action": action,
        },
    )


@never_cache
@require_POST
def export_view(request):
    events, action = _filtered(request.POST)
    count = events.count()
    # Ghi trước khi xuất, vì vậy chính lần xuất này cũng có trong file.
    what = AuditEvent.Action(action).label if action else "tất cả hành động"
    record(AuditEvent.Action.EXPORT, f"Nhật ký kiểm toán, Excel, {what}, {count} dòng")
    file = tempfile.TemporaryFile()  # noqa: SIM115 (FileResponse tự đóng)
    columns = [
        ("Thời gian", 20),
        ("Người làm", 18),
        ("Hành động", 18),
        ("Nội dung", 60),
        ("Thay đổi", 60),
        ("Từ địa chỉ", 18),
    ]
    rows = (
        (
            event.at,
            event.actor_name,
            event.get_action_display(),
            event.summary,
            "; ".join(f"{k}: {a} → {b}" for k, (a, b) in event.changes.items()),
            event.ip,
        )
        for event in events.iterator(chunk_size=500)
    )
    with workbook(file) as book:
        add_table(book, "Nhật ký", columns, rows)
    file.seek(0)
    name = f"nhat-ky-kiem-toan-{timezone.localdate():%Y-%m-%d}.xlsx"
    return FileResponse(file, as_attachment=True, filename=name)
