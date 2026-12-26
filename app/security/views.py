import ipaddress
from datetime import timedelta

from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from accounts.proof import ProofForm, prove
from audit.log import record
from audit.models import AuditEvent
from core.params import choice_param, query_without_page
from core.stats import stat
from masking.secrets import redact
from work.kinds import Kind as TaskKind
from work.models import Task

from . import patches
from .feeds import NAMES, STALE
from .forms import DAYS, AcceptForm, CloseForm, DueForm, ExclusionForm, RangeForm, WindowForm
from .models import (
    CLOSED,
    DAYS_TO_FIX,
    Feed,
    Finding,
    Level,
    ScanExclusion,
    ScanRange,
    ScanSettings,
    Source,
    State,
)
from .scope import Scope, consent_problem

PER_PAGE = 20
STATES = [
    ("", "Cần xử lý", (State.OPEN, State.WAITING)),
    ("cho-xac-nhan", "Chờ xác nhận", (State.WAITING,)),
    ("chap-nhan", "Chấp nhận rủi ro", (State.ACCEPTED,)),
    ("da-dong", "Đã đóng", CLOSED),
]


def _feeds():
    """Tình trạng của hai danh sách tải từ Internet."""
    rows = {feed.name: feed for feed in Feed.objects.defer("data")}
    old = timezone.now() - STALE
    fetched = [rows[name].fetched_at for name in NAMES if name in rows and rows[name].fetched_at]
    return {
        "oldest": min(fetched) if len(fetched) == len(NAMES) else None,
        "is_stale": len(fetched) < len(NAMES) or min(fetched) < old,
        "errors": sorted({feed.error for feed in rows.values() if feed.error}),
    }


def _stats(today):
    """Hàng ô đầu trang, bấm vào mức nào thì bảng bên dưới lọc theo mức đó."""
    still = Finding.objects.filter(state=State.OPEN)
    counts = dict(still.order_by().values_list("level").annotate(count=Count("pk")))
    late = still.filter(due_on__lt=today).count()
    levels = [
        (Level.CRITICAL, "bad", "danger", "sửa ngay trong ngày"),
        (Level.HIGH, "warn", "warning", f"sửa trong {DAYS_TO_FIX[Level.HIGH]} ngày"),
        (Level.MEDIUM, "security", "", f"sửa trong {DAYS_TO_FIX[Level.MEDIUM]} ngày"),
        (Level.LOW, "shield", "", f"sửa trong {DAYS_TO_FIX[Level.LOW]} ngày"),
    ]
    found = [
        stat(icon, level.label, counts[level], text, color, f"?muc={level.value}")
        if counts.get(level)
        else stat(icon, level.label, 0, "không có mục nào", "ok" if color else "")
        for level, icon, color, text in levels
    ]
    text = "mục đã qua hạn sửa" if late else "không mục nào quá hạn"
    return [*found, stat("clock", "Quá hạn", late, text, "danger" if late else "ok")]


@never_cache
@require_safe
def finding_list(request):
    state = choice_param(request, "trang-thai", [slug for slug, _, _ in STATES])
    level = choice_param(request, "muc", Level.values)
    source = choice_param(request, "nguon", Source.values)
    states = next(states for slug, _, states in STATES if slug == state)
    found = Finding.objects.filter(state__in=states).select_related("device")
    if level:
        found = found.filter(level=level)
    if source:
        found = found.filter(source=source)
    found = found.by_level().order_by("weight", "due_on", "pk")
    scope = Scope.load()
    today = timezone.localdate()
    ready = [row for row in scope.ranges if not consent_problem(row, today)]
    context = {
        "page": Paginator(found, PER_PAGE).get_page(request.GET.get("trang")),
        "query": query_without_page(request),
        "stats": _stats(today),
        "states": [(slug, label) for slug, label, _ in STATES],
        "levels": Level.choices,
        "sources": Source.choices,
        "state": state,
        "level": level,
        "source": source,
        "filtering": bool(state or level or source),
        "feeds": _feeds(),
        "unknown": patches.unknown_devices(),
        "ranges": scope.ranges,
        "ready": ready,
    }
    return render(request, "security/list.html", context)


def _finding(pk):
    return get_object_or_404(Finding.objects.select_related("device__site", "task"), pk=pk)


def _show(request, finding, accept=None, close=None, due=None):
    shown = {name: redact(getattr(finding, name)) for name in ("evidence", "why", "fix")}
    context = {
        "finding": finding,
        "shown": shown,
        "events": finding.events.select_related("user")[:50],
        "accept": accept or AcceptForm(auto_id="chap-nhan-%s"),
        "close": close or CloseForm(auto_id="dong-%s"),
        "due": due or DueForm(initial={"due_on": finding.due_on}, auto_id="han-%s"),
    }
    return render(request, "security/detail.html", context)


@never_cache
@require_safe
def finding_detail(request, pk):
    return _show(request, _finding(pk))


def _change(request, pk, allowed, change):
    """Khoá, đổi trạng thái, ghi lịch sử. change trả về câu ghi lại."""
    with transaction.atomic():
        finding = get_object_or_404(Finding.objects.select_for_update(), pk=pk)
        if finding.state not in allowed:
            messages.warning(request, "Mục này vừa đổi trạng thái, xem lại rồi làm tiếp.")
            return redirect(finding)
        said = change(finding)
        finding.save()
        finding.tell(said, timezone.now(), request.user)
        record(AuditEvent.Action.UPDATE, f"Phát hiện {finding}: {said}", obj=finding)
    messages.success(request, said)
    return redirect(finding)


ACTIVE = (State.OPEN, State.WAITING, State.ACCEPTED)


@require_POST
def finding_task(request, pk):
    with transaction.atomic():
        finding = get_object_or_404(Finding.objects.select_for_update(), pk=pk)
        if finding.task and not finding.task.closed_at:
            messages.warning(request, "Mục này đã có việc đang làm.")
            return redirect("viec", finding.task_id)
        if finding.is_closed:
            messages.warning(request, "Mục này đã đóng. Mở lại trước khi tạo việc.")
            return redirect(finding)
        finding.task = Task.objects.create(
            kind=TaskKind.REPAIR,
            title=f"Xử lý bảo mật: {finding.title}"[:200],
            device=finding.device,
            site=finding.device.site if finding.device else None,
            assignee=request.user,
            giver=request.user,
            due_on=max(finding.due_on, timezone.localdate()),
        )
        finding.save()
        finding.tell("Đã tạo việc trong Sổ việc", timezone.now(), request.user)
    messages.success(request, "Đã tạo việc. Xong việc thì quay lại mục bảo mật để xác nhận.")
    return redirect("viec", finding.task_id)


@require_POST
def finding_due(request, pk):
    form = DueForm(request.POST, auto_id="han-%s")
    if not form.is_valid():
        return _show(request, _finding(pk), due=form)

    def change(finding):
        finding.due_on = form.cleaned_data["due_on"]
        return f"Đổi hạn xử lý thành {finding.due_on:%d/%m/%Y}"

    return _change(request, pk, (State.OPEN,), change)


@require_POST
def finding_accept(request, pk):
    form = AcceptForm(request.POST, auto_id="chap-nhan-%s")
    if not form.is_valid():
        return _show(request, _finding(pk), accept=form)

    def change(finding):
        finding.state = State.ACCEPTED
        finding.reason = form.cleaned_data["reason"]
        finding.review_on = form.cleaned_data["review_on"]
        return (
            f"Chấp nhận rủi ro, xem lại ngày {finding.review_on:%d/%m/%Y}. Lý do: {finding.reason}"
        )

    return _change(request, pk, (State.OPEN,), change)


@require_POST
def finding_close(request, pk):
    """Xác nhận đã sửa, hoặc ghi là không ảnh hưởng. Cả hai đều phải có lý do."""
    form = CloseForm(request.POST, auto_id="dong-%s")
    if not form.is_valid():
        return _show(request, _finding(pk), close=form)
    state = State.HARMLESS if request.POST.get("ket-qua") == State.HARMLESS else State.FIXED

    def change(finding):
        finding.state, finding.review_on = state, None
        finding.reason = form.cleaned_data["reason"]
        return f"{state.label}. {finding.reason}"

    return _change(request, pk, ACTIVE, change)


@require_POST
def finding_reopen(request, pk):
    def change(finding):
        today = timezone.localdate()
        finding.state, finding.reason, finding.review_on = State.OPEN, "", None
        if finding.due_on < today:
            finding.due_on = today + timedelta(days=DAYS_TO_FIX[finding.level])
        return "Mở lại, đưa về Cần xử lý"

    return _change(request, pk, (State.ACCEPTED, State.WAITING, *CLOSED), change)


# Phạm vi được quét


def _window_text(setup):
    if not setup.days or setup.start is None or setup.end is None:
        return ""
    names = dict(DAYS)
    listed = ", ".join(names[day] for day in setup.days)
    over = " hôm sau" if setup.end < setup.start else ""
    return f"{listed}, từ {setup.start:%H:%M} tới {setup.end:%H:%M}{over}"


def _scope_page(request, window=None, exclusion=None):
    scope = Scope.load()
    today = timezone.localdate()
    for row in scope.ranges:
        row.problem = consent_problem(row, today)
        row.count = sum(network.num_addresses for network in scope.targets(row))
    setup = scope.settings
    initial = {"days": setup.days, "start": setup.start, "end": setup.end}
    context = {
        "ranges": scope.ranges,
        "exclusions": ScanExclusion.objects.all(),
        "window_text": _window_text(setup),
        "next_open": scope.next_open(),
        "window": window or WindowForm(initial=initial),
        "exclusion": exclusion or ExclusionForm(),
    }
    return render(request, "security/scope.html", context)


@never_cache
@require_safe
def scope_view(request):
    return _scope_page(request)


@never_cache
@require_http_methods(["GET", "POST"])
def range_edit(request, pk=None):
    """Mở rộng phạm vi quét là việc nhạy cảm nên lần nào lưu cũng hỏi mã MFA."""
    row = get_object_or_404(ScanRange, pk=pk) if pk else ScanRange()
    form = RangeForm(request.POST or None, instance=row)
    code = ProofForm(request, request.user)
    if (
        request.method == "POST"
        and form.is_valid()
        and code.is_valid()
        and prove(code, "sửa phạm vi quét")
    ):
        saved = form.save()
        messages.success(request, f"Đã lưu dải {saved.network}")
        return redirect("pham-vi")
    name = ScanRange.objects.values_list("network", flat=True).get(pk=pk) if pk else ""
    context = {"form": form, "code": code, "row": row if pk else None, "name": name}
    return render(request, "security/range_form.html", context)


@require_POST
def range_delete(request, pk):
    row = get_object_or_404(ScanRange, pk=pk)
    row.delete()
    messages.success(request, f"Đã bỏ dải {row.network}, từ giờ không quét dải này")
    return redirect("pham-vi")


@require_POST
def exclusion_add(request):
    form = ExclusionForm(request.POST)
    if not form.is_valid():
        return _scope_page(request, exclusion=form)
    row = form.save()
    messages.success(request, f"Đã loại trừ {row.network}")
    return redirect("pham-vi")


@never_cache
@require_http_methods(["GET", "POST"])
def exclusion_delete(request, pk):
    row = get_object_or_404(ScanExclusion, pk=pk)
    form = ProofForm(request, request.user)
    if form.is_valid() and prove(form, "bỏ IP loại trừ"):
        row.delete()
        messages.success(request, f"Đã bỏ {row.network} khỏi danh sách loại trừ")
        return redirect("pham-vi")
    network = ipaddress.ip_network(row.network)
    context = {"row": row, "form": form, "is_one": network.num_addresses == 1}
    return render(request, "security/exclusion_delete.html", context)


@require_POST
def window_save(request):
    form = WindowForm(request.POST)
    if not form.is_valid():
        return _scope_page(request, window=form)
    setup = ScanSettings.load()
    setup.days = sorted(form.cleaned_data["days"])
    setup.start, setup.end = form.cleaned_data["start"], form.cleaned_data["end"]
    setup.save()
    text = _window_text(setup)
    record(AuditEvent.Action.UPDATE, f"Khung giờ quét: {text}", obj=setup)
    messages.success(request, f"Đã lưu khung giờ: {text}")
    return redirect("pham-vi")
