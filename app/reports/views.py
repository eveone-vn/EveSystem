from datetime import date, timedelta
from io import BytesIO

from django.contrib import messages
from django.db import transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import urlencode
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from access.catalog import FULL
from accounts.roles import allows
from alerts.models import Incident
from assistant.models import Ask, Job, State
from audit.log import record
from audit.models import AuditEvent
from core.params import id_param
from delivery.models import DeliverySettings
from inventory.models import Site
from monitor.pages import data_page

from . import briefs, export, fields, mail, package, samples
from .figures import Report, month_name, months
from .forms import BriefForm, NoteForm, SendForm, TemplateForm
from .models import IncidentBrief, ReportMail, ReportNote, ReportTemplate

FILES = {"xem": "xem trước PDF", "pdf": "PDF", "excel": "Excel", "mau": "theo mẫu công ty"}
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
    if kind != "xem":
        target = f"{request.path}?{urlencode({'thang': f'{report.month:%Y-%m}', 'tep': kind})}"
        if report.site:
            target += f"&dia-diem={report.site.pk}"
        text = f"{report.title}, {report.place}, {FILES[kind]}"
        request.access.spend("xd", target, text, *([report.site.pk] if report.site else []))
    if kind == "mau":
        values = fields.of_month(report, note, request.user)
        form, content = fields.render(ReportTemplate.Kind.MONTHLY, values)
        file, name = BytesIO(content), f"{name}-mau.{form}"
    elif kind in ("xem", "pdf"):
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
    sites = Site.objects.all()
    limited = request.access.rights.shown is not None
    if site is None and limited:
        # Số liệu "mọi địa điểm" của người chỉ thấy vài nơi sẽ dễ bị hiểu nhầm là cả công ty.
        site = sites.first()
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
    if valid and request.POST.get("gui"):
        request.access.require("bc", FULL, site.pk if site else None)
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
            "sites": sites,
            "one_site": limited,
            "sending": sending,
            "asking": asking,
            "can_mail": setup.can_mail,
            "file": export.file_name(report),
            "template": _templates().get(ReportTemplate.Kind.MONTHLY),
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


# Tóm tắt sự cố


def _from_ai(request, incident):
    """Bản AI vừa viết cho đúng sự cố này. Chỉ điền vào ô, người trực đọc lại rồi mới lưu."""
    pk = id_param(request, "tu-ai")
    if pk is None or not allows(request.user, "tl"):
        return None
    found = Ask.objects.filter(
        pk=pk, job=Job.BRIEF, state=State.DONE, origin_id=str(incident.pk)
    ).first()
    return found and found.result


@never_cache
@require_http_methods(["GET", "POST"])
def brief_edit(request, pk):
    incident = get_object_or_404(
        Incident.objects.select_related("site", "device", "task", "acked_by"), pk=pk
    )
    with transaction.atomic():
        # Khoá sự cố chứ không khoá bản tóm tắt, vì lần đầu chưa có bản nào.
        Incident.objects.select_for_update().get(pk=pk)
        brief = IncidentBrief.objects.select_related("author").filter(incident=incident).first()
        made = None
        if request.method == "GET":
            made = _from_ai(request, incident)
        first = made or (None if brief else briefs.first_draft(incident, request.user))
        form = BriefForm(
            request.POST or None,
            instance=brief or IncidentBrief(incident=incident),
            initial=first,
        )
        if request.method == "POST" and form.is_valid():
            row = form.save(commit=False)
            row.author, row.saved_at = request.user, timezone.now()
            row.save()
            messages.success(request, "Đã lưu bản tóm tắt")
            return redirect("su-co-tom-tat", pk)
    context = {"incident": incident, "brief": brief, "form": form, "by_ai": bool(made)}
    return render(request, "reports/brief.html", context)


@never_cache
@require_safe
def brief_file(request, pk):
    rows = IncidentBrief.objects.select_related(
        "author", "incident__site", "incident__device", "incident__acked_by"
    )
    brief = get_object_or_404(rows, incident=pk)
    values = fields.of_brief(brief, request.user)
    form, content = fields.render(ReportTemplate.Kind.BRIEF, values)
    record(AuditEvent.Action.EXPORT, f"Tóm tắt sự cố {pk}: {brief}"[:255], obj=brief.incident)
    name = f"su-co-{pk}-{timezone.localdate(brief.incident.started_at):%Y-%m-%d}.{form}"
    return FileResponse(BytesIO(content), as_attachment=True, filename=name)


# File mẫu của công ty


def _templates():
    rows = ReportTemplate.objects.defer("content").select_related("by")
    return {row.kind: row for row in rows}


@never_cache
@require_http_methods(["GET", "POST"])
def template_list(request):
    form = TemplateForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        with transaction.atomic():
            row = ReportTemplate.objects.select_for_update().filter(kind=data["kind"]).first()
            row = row or ReportTemplate(kind=data["kind"])
            row.name, row.format, row.content = data["file"].name, data["format"], data["content"]
            row.at, row.by = timezone.now(), request.user
            row.save()
        messages.success(request, f"Đã nhận mẫu {row.get_kind_display()}, dùng cho lần xuất sau.")
        return redirect("mau-bao-cao")
    rows, sent = _templates(), request.POST.get("kind")
    kinds = [
        {
            "kind": kind,
            "label": label,
            "row": rows.get(kind),
            "form": form if sent == kind else TemplateForm(initial={"kind": kind}),
            "plain": fields.FIELDS[kind][0],
            "groups": fields.FIELDS[kind][1],
        }
        for kind, label in ReportTemplate.Kind.choices
    ]
    return render(request, "reports/templates.html", {"kinds": kinds})


@never_cache
@require_safe
def template_file(request, kind, which):
    """Tải mẫu đang dùng, hoặc mẫu có sẵn để sửa lại."""
    if kind not in ReportTemplate.Kind.values or which not in ("co-san", "dang-dung"):
        raise Http404
    if which == "co-san":
        content, name = samples.build(kind), f"mau-{kind}.{package.WORD}"
    else:
        row = get_object_or_404(ReportTemplate, kind=kind)
        content, name = bytes(row.content), f"mau-{kind}.{row.format}"
    return FileResponse(BytesIO(content), as_attachment=True, filename=name)


@require_POST
def template_drop(request, kind):
    row = get_object_or_404(ReportTemplate, kind=kind)
    row.delete()
    messages.success(request, f"Đã bỏ mẫu {row.get_kind_display()}, dùng lại mẫu có sẵn.")
    return redirect("mau-bao-cao")
