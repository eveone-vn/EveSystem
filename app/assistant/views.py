import hashlib

from django.contrib import messages
from django.core.exceptions import ObjectDoesNotExist
from django.core.paginator import Paginator
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from audit.log import record
from audit.models import AuditEvent
from brain.models import Kind
from brain.sources import BY_KIND
from core.params import choice_param, query_without_page
from diagram import advice, graphs
from diagram.views import icon_names
from inventory.models import Device, Site
from monitor import tuning
from monitor.pages import data_page
from playbooks.rules import Platform

from . import calling, gather
from .forms import (
    DraftForm,
    EditForm,
    HideForm,
    PasteForm,
    PeriodForm,
    QuestionForm,
)
from .models import AiSettings, Ask, Job, State

PER_PAGE = 15
# Các việc bắt đầu từ trang Trợ lý AI. Giải thích kết quả kiểm tra thì bấm ở trang Bảo mật.
JOBS = {
    "hoi": Job.QUESTION,
    "giai-thich": Job.EXPLAIN,
    "dich": Job.TRANSLATE,
    "goi-y": Job.SUGGEST,
    "soan-nhap": Job.DRAFT,
    "tom-tat": Job.SUMMARIZE,
}
ABOUT = {
    Job.QUESTION: "Đọc thiết bị, quy trình, việc đã ghi, sự cố, tài liệu rồi trả lời.",
    Job.EXPLAIN: "Nói lỗi nghĩa là gì, nguyên nhân có thể, kiểm tra gì trước.",
    Job.TRANSLATE: "Tên lệnh, mã lỗi, con số giữ nguyên. Bản gốc hiện cạnh bản dịch.",
    Job.SUGGEST: "Chọn trong các kịch bản anh đã duyệt, điền sẵn giá trị đọc được.",
    Job.DRAFT: "Viết nháp để anh sửa. Bản nháp vẫn phải đạt quy tắc, vẫn chờ anh duyệt.",
    Job.SUMMARIZE: "Gom các việc đã ghi thành vài ý chính để đưa vào báo cáo.",
}
# Việc nào hỏi được thẳng từ trang nào.
FROM = {
    Kind.INCIDENT: (Job.EXPLAIN, Job.SUGGEST, Job.BRIEF),
    Kind.FINDING: (Job.FINDING,),
    Kind.DIAGRAM: (Job.LAYOUT, Job.ASSESS),
    Kind.DEVICE: (Job.PACE,),
}


def _about(request):
    """Trang đang được hỏi, dạng ve=device:12. Trả về (loại, mã, tên) hoặc rỗng."""
    kind, _, pk = request.GET.get("ve", "").partition(":")
    if kind not in Kind.values or not pk or len(pk) > 36:
        return "", "", ""
    try:
        _, title, _ = gather.source(kind, pk)
    except gather.NotAllowed as problem:
        messages.warning(request, str(problem))
        return "", "", ""
    except (ValueError, ObjectDoesNotExist):
        return "", "", ""
    return kind, pk, title


def _form(job, data):
    if job == Job.QUESTION:
        return QuestionForm(data)
    if job == Job.DRAFT:
        return DraftForm(data)
    if job == Job.SUMMARIZE:
        return PeriodForm(data)
    return PasteForm(data, job=job)


def _make(job, data, about):
    if job == Job.QUESTION:
        return gather.question(data["text"], *about[:2])
    if job == Job.DRAFT:
        return gather.draft(data["platform"], data["text"])
    if job == Job.SUMMARIZE:
        return gather.summary(data["days"])
    return gather.pasted(job, data["text"])


def _stored(ask, request):
    ask.user = request.user
    ask.save()
    return redirect(ask)


@never_cache
@require_http_methods(["GET", "POST"])
def home(request):
    slug = choice_param(request, "viec", JOBS) or "hoi"
    job, setup = JOBS[slug], AiSettings.load()
    about = _about(request) if job == Job.QUESTION else ("", "", "")
    form = _form(job, request.POST or None)
    if request.method == "POST" and setup.is_on and form.is_valid():
        try:
            return _stored(_make(job, form.cleaned_data, about), request)
        except gather.NotAllowed as problem:
            form.add_error(None, str(problem))
    asks = Ask.objects.exclude(state=State.DROPPED).defer("data", "masked_data", "answer")
    spent = setup.spent()
    context = {
        "setup": setup,
        "jobs": [(value, name.label) for value, name in JOBS.items()],
        "slug": slug,
        "job": job,
        "about_job": ABOUT[job],
        "about": about,
        "form": form,
        "page": Paginator(asks, PER_PAGE).get_page(request.GET.get("trang")),
        "query": query_without_page(request),
        "spent": spent,
        "is_near": setup.is_near_limit(spent),
    }
    return render(request, "assistant/home.html", context)


@require_POST
def ask_from(request, job, kind, pk):
    """Nút hỏi AI ở trang sự cố, phát hiện bảo mật."""
    if job not in Job.values or job not in FROM.get(kind, ()) or not pk.isdecimal():
        raise Http404
    back = redirect(BY_KIND[kind].url, pk)
    if job == Job.LAYOUT:
        back = redirect(reverse("so-do", query={"dia-diem": pk}))
    elif job == Job.ASSESS:
        back = redirect(reverse("danh-gia", query={"dia-diem": pk}))
    elif job == Job.BRIEF:
        back = redirect("su-co-tom-tat", pk)
    elif job == Job.PACE:
        get_object_or_404(Device, pk=pk)
        back = redirect("giam-sat", pk)
    if not AiSettings.load().is_on:
        messages.warning(request, "AI đang tắt. Bật lại ở Trợ lý, Kết nối Model AI")
        return back
    try:
        if job == Job.LAYOUT:
            return _stored(gather.diagram(pk), request)
        if job == Job.ASSESS:
            return _stored(gather.assessment(int(pk)), request)
        if job == Job.PACE:
            return _stored(gather.pace(int(pk)), request)
        if job == Job.BRIEF:
            return _stored(gather.brief(pk, request.user), request)
        return _stored(gather.from_source(Job(job), Kind(kind), pk), request)
    except gather.NotAllowed as problem:
        messages.warning(request, str(problem))
        return back


@require_POST
def ask_pace(request):
    """Nút ở trang Ngưỡng cảnh báo: mọi thiết bị đang đọc chập chờn trong một câu hỏi."""
    if not AiSettings.load().is_on:
        messages.warning(request, "AI đang tắt. Bật lại ở Trợ lý, Kết nối Model AI")
        return redirect("nguong")
    try:
        return _stored(gather.pace(), request)
    except gather.NotAllowed as problem:
        messages.warning(request, str(problem))
        return redirect("nguong")


def seen(ask):
    """Dấu của đúng bản đang xem: mở hai tab, sửa ở tab này thì tab kia không gửi nhầm bản cũ."""
    text = "\0".join([ask.rules, ask.masked_question, ask.masked_data])
    return hashlib.sha256(text.encode()).hexdigest()


def _origin(ask):
    if not ask.origin_kind:
        return None
    source = BY_KIND[ask.origin_kind]
    if not source.rows().filter(pk=ask.origin_id).exists():
        return None
    return {"url": source.url, "pk": ask.origin_id, "title": ask.title}


def _sources(ask):
    """Các trang đã đọc, kèm địa chỉ. Địa chỉ do EveSystem dựng, không lấy từ chữ của AI."""
    return [item | {"url": BY_KIND[item["kind"]].url} for item in ask.sources]


def _show(request, ask, hide=None, edit=None):
    setup = AiSettings.load()
    context = {
        "ask": ask,
        "setup": setup,
        "origin": _origin(ask),
        "sources": _sources(ask),
        "seen": seen(ask),
        "hide": hide or HideForm(),
        "edit": edit or EditForm(initial={"question": ask.question, "data": ask.data}),
        "platform": Platform(ask.platform).label if ask.platform else "",
    }
    if ask.state == State.REVIEW:
        context["steps"] = calling.places(calling.for_ask(setup, ask))
    if ask.job == Job.LAYOUT and ask.state == State.DONE:
        context |= _advice(ask)
    return render(request, "assistant/ask.html", context)


def _advice(ask):
    site = Site.objects.filter(pk=ask.origin_id).first()
    if site is None:
        return {}
    graph = advice.draw(graphs.network(site).graph, ask.result["items"])
    return {"site": site, "graph": graph, "icon_names": icon_names(graph)}


ADVICE = {
    "nhan": (advice.NEW, "take", "Đã nhận"),
    "hoan-tac": (advice.TAKEN, "undo", "Đã hoàn tác"),
}
ADVISERS = {Job.LAYOUT: advice, Job.PACE: tuning}


@require_POST
def advice_act(request, pk, number):
    """Nhận, bỏ qua, hoàn tác một gợi ý. Mỗi lần chỉ một gợi ý."""
    act = request.POST.get("viec")
    with transaction.atomic():
        rows = Ask.objects.select_for_update().filter(job__in=ADVISERS, state=State.DONE)
        ask = get_object_or_404(rows, pk=pk)
        items = ask.result["items"]
        if not 1 <= number <= len(items):
            raise Http404
        item, said = items[number - 1], ""
        if act in ADVICE and item["state"] == ADVICE[act][0]:
            _, work, said = ADVICE[act]
            try:
                getattr(ADVISERS[ask.job], work)(ask.origin_id, item)
            except advice.Stale as problem:
                messages.warning(request, str(problem))
                return redirect(ask)
        elif act in ("bo-qua", "xem-lai") and item["state"] != advice.TAKEN:
            item["state"] = advice.SKIPPED if act == "bo-qua" else advice.NEW
        ask.save(update_fields=["result"])
        if said:
            record(AuditEvent.Action.UPDATE, f"{said} gợi ý của AI: {item['title']}", obj=ask)
            messages.success(request, f"{said}: {item['title']}")
    return redirect(ask)


@never_cache
@require_safe
def ask_view(request, pk):
    return _show(request, get_object_or_404(Ask, pk=pk))


@data_page
def ask_live(request, pk):
    """Trang đang chờ gọi lại mỗi giây. Xong thì bảo trình duyệt tải lại cả trang."""
    ask = get_object_or_404(Ask, pk=pk)
    response = render(request, "assistant/live.html", {"ask": ask})
    if not ask.is_busy:
        response["HX-Refresh"] = "true"
    return response


def _reviewing(request, pk):
    return get_object_or_404(Ask.objects.select_for_update(), pk=pk, state=State.REVIEW)


@require_POST
def ask_hide(request, pk):
    form = HideForm(request.POST)
    with transaction.atomic():
        ask = _reviewing(request, pk)
        if not form.is_valid():
            return _show(request, ask, hide=form)
        count = gather.hide_more(ask, form.cleaned_data["text"])
        if not count:
            form.add_error("text", "Không thấy chữ này trong bản gốc")
            return _show(request, ask, hide=form)
        gather.cover(ask)
        ask.save()
    messages.success(request, f"Đã che thêm {count} chỗ")
    return redirect(ask)


@require_POST
def ask_edit(request, pk):
    form = EditForm(request.POST)
    with transaction.atomic():
        ask = _reviewing(request, pk)
        if not form.is_valid():
            return _show(request, ask, edit=form)
        ask.question, ask.data = form.cleaned_data["question"], form.cleaned_data["data"]
        gather.cover(ask)
        ask.save()
    messages.success(request, "Đã sửa, che lại từ đầu. Xem lại bản sẽ gửi")
    return redirect(ask)


@require_POST
def ask_send(request, pk):
    setup = AiSettings.load()
    with transaction.atomic():
        ask = _reviewing(request, pk)
        if request.POST.get("ban") != seen(ask):
            messages.warning(request, "Nội dung vừa đổi ở tab khác. Xem lại rồi bấm Gửi")
            return redirect(ask)
        if ask.is_blocked or not setup.is_on:
            messages.warning(request, "Chưa gửi được, xem lý do bên dưới")
            return redirect(ask)
        ask.state, ask.sent_at, ask.user = State.WAITING, timezone.now(), request.user
        ask.save()
        route = calling.for_ask(setup, ask).steps
        way = route[0].card.label if route else "thẻ chưa kết nối"
        record(
            AuditEvent.Action.EXPORT,
            f"Gửi cho AI qua {way}: {ask.get_job_display()}, "
            f"đã che {ask.hidden} chỗ, mã nội dung {seen(ask)[:12]}",
            obj=ask,
        )
    return redirect(ask)


@require_POST
def ask_drop(request, pk):
    with transaction.atomic():
        ask = _reviewing(request, pk)
        ask.state = State.DROPPED
        ask.save()
    messages.success(request, "Không gửi gì cho AI")
    origin = _origin(ask)
    return redirect(origin["url"], origin["pk"]) if origin else redirect("hoi-ai")


@require_POST
def ask_stop(request, pk):
    calling.halt(Ask, pk=pk)
    return redirect("hoi-ai-xem", pk)


@require_POST
def ask_again(request, pk):
    """Hỏi lại đúng nội dung cũ. Vẫn qua bước xem bản đã che."""
    old = get_object_or_404(Ask, pk=pk, state__in=[State.DONE, State.FAILED, State.DROPPED])
    kept = ("job", "title", "origin_kind", "origin_id", "platform", "sources", "question", "data")
    ask = Ask(rules=old.rules, **{name: getattr(old, name) for name in kept})
    gather.cover(ask)
    return _stored(ask, request)
