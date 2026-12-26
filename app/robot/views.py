"""Hộp thoại của Trợ lý Eve, trang tuỳ chọn robot."""

from datetime import timedelta

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.safestring import mark_safe
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from assistant import gather
from brain.models import Kind
from chat import actions, opened
from chat.models import Chat
from core.forms import nfc
from inventory.models import Device
from monitor.pages import data_page
from work.models import Task

from .answers import BUTTONS, alerts, kind_of, understand
from .forms import ContactForm
from .models import Choice, Contact
from .talk import TASK, TURN, Talk, ai_ready, buttons_of

LONGEST = 4000
TITLE = Task._meta.get_field("title").max_length
UNDONE = "Hoàn tác ngay sau khi thêm từ Trợ lý Eve"


@never_cache
@require_safe
def panel(request):
    """Phần bên trong hộp thoại, đọc lúc bấm vào robot."""
    talk = Talk(request)
    context = {
        "buttons": buttons_of(request.user),
        "has_ai": ai_ready(request.user),
        # Từng dòng đã qua template của EveSystem nên chữ người dùng nhập đã được mã hoá.
        "rows": mark_safe(talk.html()),  # noqa: S308
        "due": Task.objects.filter(
            closed_at=None, assignee=request.user, due_on__lte=timezone.localdate()
        ).count(),
        "alerts": alerts(request.user),
    }
    return render(request, "robot/panel.html", context)


@never_cache
@require_POST
def say(request):
    """Bấm nút hoặc gõ một câu. Việc quen thuộc trả lời ngay, còn lại chuyển cho trợ lý AI."""
    talk = Talk(request)
    name, more = request.POST.get("nut", ""), nfc(request.POST.get("them", ""))[:TITLE]
    text = nfc(request.POST.get("text", "")).strip()[:LONGEST]
    has_ai = ai_ready(request.user)
    if not name and text:
        name, more = understand(text, request.user, is_loose=not has_ai)
    if name:
        button = BUTTONS.get(name)
        if not button or not button.can_use(request.user):
            raise Http404
        if name == "them-viec" and more.strip():
            task = _new_task(request, more.strip())
            return HttpResponse(talk.draw(talk.add(TASK, task.pk)))
        return HttpResponse(talk.draw(talk.add(name, more)))
    if not text:
        return HttpResponse(status=204)
    if not has_ai:
        return render(request, "robot/no_ai.html", {"text": text})
    return _ask(request, talk, text)


def _here(request):
    """Trang đang mở trên trình duyệt: loại, mã, tên. Trang không gửi AI thì bỏ qua."""
    try:
        return opened.titled(*opened.at(request.POST.get("trang", "")), request.user)
    except gather.NotAllowed:
        return None


def _ask(request, talk, text):
    chat = Chat.objects.filter(pk=talk.state.get("chat"), user=request.user).first()
    here = _here(request)
    # Trang này trợ lý đã đọc trong cuộc rồi thì không gửi lại lần nữa.
    is_new = here and not (chat and talk.state.get("about") == here["key"])
    about = (here["kind"], here["pk"]) if is_new else None
    try:
        turn = actions.ask(request.user, text, chat, about=about)
    except actions.Refused as problem:
        return render(request, "robot/refused.html", {"problem": problem}, status=422)
    talk.save(chat=turn.chat_id, about=here["key"] if here else talk.state.get("about", ""))
    return HttpResponse(talk.draw(talk.add(TURN, turn.pk)))


def _new_task(request, title):
    """Đang mở trang của một thiết bị thì việc gắn luôn với thiết bị đó."""
    task = Task(assignee=request.user, giver=request.user, title=title[:TITLE], kind=kind_of(title))
    kind, pk = opened.at(request.POST.get("trang", ""))
    if kind == Kind.DEVICE and pk.isdecimal():
        task.device = Device.objects.filter(pk=pk, is_active=True).first()
        task.site = task.device.site if task.device else None
    task.save()
    return task


@data_page
def turn_view(request, pk):
    """Câu trợ lý đang trả lời, trình duyệt gọi lại mỗi giây tới khi xong."""
    html = Talk(request).draw(f"{TURN}:{pk}")
    if not html:
        raise Http404
    return HttpResponse(html)


@never_cache
@require_POST
def task_change(request, pk):
    """Hoàn tác, dời sang mai. Chỉ với việc vừa thêm trong hộp thoại này."""
    talk, key = Talk(request), f"{TASK}:{pk}"
    if not talk.has(key):
        raise Http404
    with transaction.atomic():
        found = Task.objects.select_for_update().filter(assignee=request.user)
        task = get_object_or_404(found, pk=pk)
        if not task.is_closed:
            if request.POST.get("lam") == "bo":
                task.cancel(UNDONE, request.user)
            elif request.POST.get("lam") == "mai":
                task.due_on = timezone.localdate() + timedelta(days=1)
                task.save()
    return HttpResponse(talk.draw(key))


@require_POST
def clear(request):
    """Bắt đầu cuộc mới. Các câu đã hỏi AI vẫn còn trong Trò chuyện."""
    Talk(request).clear()
    return HttpResponse(status=204)


# Tuỳ chọn


def _arranged(user, post):
    """Thứ tự mới sau khi bấm bật, tắt, lên, xuống một nút."""
    choice, _ = Choice.objects.get_or_create(user=user)
    keys = list(BUTTONS) if choice.buttons is None else [k for k in choice.buttons if k in BUTTONS]
    if "robot" in post:
        choice.is_on = post["robot"] == "bat"
    elif (key := post.get("bat")) in BUTTONS and key not in keys:
        keys.append(key)
    elif (key := post.get("tat")) in keys:
        keys.remove(key)
    else:
        step = -1 if "len" in post else 1
        key = post.get("len") or post.get("xuong")
        if key in keys:
            at = keys.index(key)
            to = min(max(at + step, 0), len(keys) - 1)
            keys[at], keys[to] = keys[to], keys[at]
    choice.buttons = keys
    choice.save()


@never_cache
@require_http_methods(["GET", "POST"])
def settings_view(request):
    """Ai cũng chọn được nút của mình. Nơi liên hệ dùng chung nên chỉ Super Admin sửa."""
    is_contact = "lien-he" in request.POST
    if is_contact and not request.user.is_superuser:
        raise PermissionDenied
    form = ContactForm(request.POST if is_contact else None, instance=Contact.load())
    if request.method == "POST":
        if not is_contact:
            _arranged(request.user, request.POST)
            return redirect("robot-cai-dat")
        if form.is_valid():
            form.save()
            messages.success(request, "Đã lưu nơi liên hệ")
            return redirect("robot-cai-dat")
    choice = Choice.objects.filter(user=request.user).first()
    chosen = buttons_of(request.user)
    rest = [row for row in BUTTONS.values() if row not in chosen and row.can_use(request.user)]
    return render(
        request,
        "robot/settings.html",
        {
            "is_on": choice is None or choice.is_on,
            "chosen": chosen,
            "rest": rest,
            "form": form if request.user.is_superuser else None,
        },
    )
