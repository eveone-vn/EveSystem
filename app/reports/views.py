from datetime import date, timedelta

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
from delivery.models import DeliverySettings
from inventory.models import Site
from monitor.pages import data_page

from . import export, mail
from .figures import Report, month_name, months
from .forms import NoteForm, SendForm
from .models import ReportMail, ReportNote

FILES = {"xem": "xem trước PDF", "pdf": "PDF", "excel": "Excel"}
SENT_SHOWN = 6
# Vừa bấm gửi thì hiện kết quả ngay trong khung Gửi báo cáo.
JUST_NOW = timedelta(minutes=10)


def _month(request, choices):
    """Mặc định là tháng trước vì đó là tháng gần nhất đã đủ số liệu."""
    try:
        month = date.fromisoformat(f"{request.GET.get('thang', '')}-01")
    except ValueError:
        return choices[1]
    return month if month in choices else choices[1]


def _download(request, report, note, kind):
    name = export.file_name(report)
    if kind in ("xem", "pdf"):
        file, name = export.pdf(report, note, request.user.get_username()), f"{name}.pdf"
    else:
        file, name = export.excel(report, note), f"{name}.xlsx"
    record(AuditEvent.Action.EXPORT, f"{report.title}, {report.place}, {FILES[kind]}"[:255])
    return FileResponse(file, as_attachment=kind != "xem", filename=name)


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
        if request.POST.get("gui") not in ("hoi", "dong-y"):
            messages.success(request, "Đã lưu nhận xét")
            return redirect(request.get_full_path())
    setup = DeliverySettings.load()
    sending = SendForm(
        request.POST if valid else None,
        initial={"to": setup.report_to, "subject": mail.default_subject(report)},
    )
    asking = valid and setup.can_mail and sending.is_valid()
    if asking and request.POST["gui"] == "dong-y":
        if not mail.ask(report, note.text, request.user, **sending.cleaned_data):
            messages.warning(request, "Báo cáo này đang được gửi, chờ vài giây")
        return redirect(f"{request.get_full_path()}#gui")
    sent = ReportMail.objects.filter(month=report.month, site=site)
    return render(
        request,
        "reports/monthly.html",
        {
            "report": report,
            "form": form,
            "months": [(f"{month:%Y-%m}", month_name(month), month) for month in choices],
            "sites": Site.objects.all(),
            "sending": sending,
            "asking": asking,
            "can_mail": setup.can_mail,
            "file": export.file_name(report),
            "sent": ReportMail.objects.sent().select_related("site")[:SENT_SHOWN],
            **_result(sent.filter(created_at__gt=timezone.now() - JUST_NOW).first()),
        },
    )


def _result(row):
    """Kết quả lần gửi, dùng chung khung với nút Gửi thử của Kênh gửi."""
    if not row:
        return {}
    context = {"url_name": "bao-cao-gui-xem", "row": row, "error": row.error}
    if row.is_sent:
        at = timezone.localtime(row.done_at)
        context["done"] = f"Đã gửi lúc {at:%H:%M} tới {row.to}. Đã ghi vào nhật ký kiểm toán"
    elif not row.done_at and row.created_at < timezone.now() - mail.STALE:
        context["error"] = mail.TOO_LATE
    context["waiting"] = not (context.get("done") or context["error"])
    return context


@data_page
def mail_result(request, pk):
    row = get_object_or_404(ReportMail, pk=pk)
    return render(request, "delivery/result.html", _result(row))
