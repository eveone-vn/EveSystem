from datetime import date

from django.contrib import messages
from django.db import transaction
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from audit.log import record
from audit.models import AuditEvent
from core.params import id_param
from inventory.models import Site

from . import export
from .figures import Report, month_name, months
from .forms import NoteForm
from .models import ReportNote

FILES = {"pdf": "PDF", "excel": "Excel"}


def _month(request, choices):
    """Mặc định là tháng trước vì đó là tháng gần nhất đã đủ số liệu."""
    try:
        month = date.fromisoformat(f"{request.GET.get('thang', '')}-01")
    except ValueError:
        return choices[1]
    return month if month in choices else choices[1]


def _download(request, report, note, kind):
    name = f"bao-cao-{report.month:%Y-%m}"
    if report.site:
        name += f"-dia-diem-{report.site.pk}"
    if kind == "pdf":
        file, name = export.pdf(report, note, request.user.get_username()), f"{name}.pdf"
    else:
        file, name = export.excel(report, note), f"{name}.xlsx"
    record(AuditEvent.Action.EXPORT, f"{report.title}, {report.place}, {FILES[kind]}"[:255])
    return FileResponse(file, as_attachment=True, filename=name)


@never_cache
@require_http_methods(["GET", "POST"])
def monthly(request):
    today = timezone.localdate()
    choices = months(today)
    site_id = id_param(request, "dia-diem")
    site = get_object_or_404(Site, pk=site_id) if site_id is not None else None
    report = Report(_month(request, choices), site, today)
    with transaction.atomic():
        note = (
            ReportNote.objects.select_for_update().filter(month=report.month, site=site).first()
        ) or ReportNote(month=report.month, site=site)
        form = NoteForm(request.POST or None, instance=note)
        valid = request.method == "POST" and form.is_valid()
        # Tải file cũng lưu nhận xét đang gõ, chữ trong file luôn giống chữ trên trang.
        if valid and form.has_changed():
            form.save()
    if valid:
        kind = request.POST.get("tep")
        if kind in FILES:
            return _download(request, report, note.text, kind)
        messages.success(request, "Đã lưu nhận xét")
        return redirect(request.get_full_path())
    return render(
        request,
        "reports/monthly.html",
        {
            "report": report,
            "form": form,
            "months": [(f"{month:%Y-%m}", month_name(month), month) for month in choices],
            "sites": Site.objects.all(),
        },
    )
