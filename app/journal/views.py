"""Trang Nhật ký thay đổi. Chỉ đọc cơ sở dữ liệu, các dòng cấu hình đã che bí mật từ lúc ghi."""

from datetime import datetime, time, timedelta

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe

from audit.log import record
from audit.models import AuditEvent
from configs.compare import Row
from core.params import date_param, id_param, query_without_page, text_param
from inventory.models import Device

from . import write
from .forms import ReasonForm
from .models import Entry, Seen

PER_PAGE = 25
MOST_SEEN = 60


def _people():
    """Người trong EveSystem, tài khoản trên thiết bị đã từng sửa."""
    rows = Entry.objects.order_by().values_list("user__username", "usernames").distinct()
    return sorted({name for user, names in rows for name in (user, *names) if name}, key=str.lower)


def _day_start(day):
    return timezone.make_aware(datetime.combine(day, time.min))


@never_cache
@require_safe
def entry_list(request):
    text, person = text_param(request, "tim"), text_param(request, "nguoi", 64)
    device, start, end = (
        id_param(request, "thiet-bi"),
        *(date_param(request, name) for name in ("tu", "den")),
    )
    waiting = request.GET.get("chua-ro") == "1"
    found = Entry.objects.search(text)
    if person:
        found = found.filter(Q(user__username=person) | Q(usernames__contains=[person]))
    if device:
        found = found.filter(device=device)
    if start:
        found = found.filter(ended_at__gte=_day_start(start))
    if end:
        found = found.filter(began_at__lt=_day_start(end + timedelta(days=1)))
    unexplained = Entry.objects.unexplained().count()
    if waiting:
        found = found.unexplained()
    context = {
        "page": Paginator(
            found.select_related("device", "user", "change", "after").defer("rows", "search"),
            PER_PAGE,
        ).get_page(request.GET.get("trang")),
        "query": query_without_page(request),
        "text": text,
        "person": person,
        "people": _people(),
        "device_id": device,
        "devices": Device.objects.filter(edits__isnull=False).distinct().order_by("name"),
        "start": start,
        "end": end,
        "waiting": waiting,
        "unexplained": unexplained,
        "is_filtered": any((text, person, device, start, end, waiting)),
    }
    return render(request, "journal/list.html", context)


@never_cache
@require_http_methods(["GET", "POST"])
def entry_page(request, pk):
    rows = Entry.objects.select_related(
        "device",
        "user",
        "session",
        "target__run__version",
        "change",
        "before",
        "after",
        "reason_by",
        "rollback__device",
    )
    entry = get_object_or_404(rows, pk=pk)
    form = ReasonForm(request.POST or None, initial={"reason": entry.reason})
    if request.method == "POST" and form.is_valid():
        write.explain(entry, form.cleaned_data["reason"], request.user)
        record(AuditEvent.Action.UPDATE, f"Ghi lý do {entry}: {entry.reason}"[:500], obj=entry)
        messages.success(request, "Đã ghi lý do")
        return redirect(entry)
    seen = entry.seen.all()
    context = {
        "entry": entry,
        "form": form,
        "rows": [Row(*row) for row in entry.rows],
        "rollbacks": entry.rollbacks.all(),
        "seen": seen[:MOST_SEEN],
        "seen_more": max(seen.count() - MOST_SEEN, 0),
        "is_edit": Seen.Kind.EDIT,
        "is_open": bool(entry.reason) and request.method == "GET",
    }
    return render(request, "journal/entry.html", context)
