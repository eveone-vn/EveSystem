import tempfile

import xlsxwriter
from django.core.paginator import Paginator
from django.http import FileResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_safe

from accounts import mfa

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
    events, action = _filtered(request.GET)
    return render(
        request,
        "audit/settings.html",
        {
            "page": Paginator(events, PER_PAGE).get_page(request.GET.get("trang")),
            "actions": AuditEvent.Action.choices,
            "action": action,
            "codes_left": mfa.codes_left(request.user),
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
    # Tắt mọi kiểu tự chuyển đổi để chữ bắt đầu bằng dấu = không thành công thức.
    options = {
        "constant_memory": True,
        "strings_to_formulas": False,
        "strings_to_urls": False,
        "strings_to_numbers": False,
        "tmpdir": tempfile.gettempdir(),
    }
    with xlsxwriter.Workbook(file, options) as book:
        sheet = book.add_worksheet("Nhật ký")
        bold = book.add_format({"bold": True})
        when = book.add_format({"num_format": "dd/mm/yyyy hh:mm:ss"})
        heads = ["Thời gian", "Người làm", "Hành động", "Nội dung", "Thay đổi", "Từ địa chỉ"]
        for col, (head, width) in enumerate(zip(heads, [20, 18, 18, 60, 60, 18], strict=True)):
            sheet.set_column(col, col, width)
            sheet.write_string(0, col, head, bold)
        sheet.freeze_panes(1, 0)
        for row, event in enumerate(events.iterator(chunk_size=500), start=1):
            local = timezone.localtime(event.at).replace(tzinfo=None)
            sheet.write_datetime(row, 0, local, when)
            changes = "; ".join(f"{k}: {a} → {b}" for k, (a, b) in event.changes.items())
            texts = [event.actor_name, event.get_action_display(), event.summary, changes]
            for col, text in enumerate([*texts, event.ip or ""], start=1):
                sheet.write_string(row, col, text)
    file.seek(0)
    name = f"nhat-ky-kiem-toan-{timezone.localdate():%Y-%m-%d}.xlsx"
    return FileResponse(file, as_attachment=True, filename=name)
