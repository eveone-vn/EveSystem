from django.contrib import messages
from django.core.exceptions import ObjectDoesNotExist
from django.core.paginator import Paginator
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import Resolver404, resolve, reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from assistant import gather
from assistant.models import AiSettings
from brain.models import Kind
from brain.sources import SOURCES
from core.params import id_param
from monitor.pages import data_page
from work import photos
from work.models import Task

from . import actions, commands, reading, tools
from .forms import CoverForm, PhotoForm, TalkForm
from .models import Chat, Step, Turn

PER_LIST = 12
SHOWN_TURNS = 20
DRAFT = "tro-chuyen-nhap"
# Trang nào đang mở thì hỏi được thẳng về thứ đó. Thêm trang riêng của thiết bị, địa điểm.
OPENED = {source.url: source.kind for source in SOURCES} | {
    "thiet-bi-chi-tiet": Kind.DEVICE,
    "thiet-bi-sua": Kind.DEVICE,
    "sb-trang-sua": Kind.PAGE,
    "dia-diem-sua": Kind.SITE,
}
LESSON = (
    "Rút giúp anh bài học từ việc đang mở để lần sau làm nhanh hơn: nguyên nhân, cách đã xử lý, "
    "dấu hiệu nhận biết sớm. Chỉ dựa vào nội dung của việc này, ngắn gọn."
)


def _chat(request, pk):
    """Ai chỉ thấy cuộc của người đó."""
    return get_object_or_404(Chat, pk=pk, user=request.user)


def _about(request):
    """Trang đang được hỏi, theo ve=device:12 hoặc tu=/thiet-bi/12. Không nhận ra thì bỏ qua."""
    kind, _, pk = (request.POST.get("ve") or request.GET.get("ve", "")).partition(":")
    if not kind and (path := request.GET.get("tu", "")[:300]):
        try:
            found = resolve(path)
        except Resolver404:
            return None
        kind, pk = OPENED.get(found.url_name, ""), str(found.kwargs.get("pk", ""))
    if kind not in Kind.values or not reading.ENTRY_KEY.fullmatch(f"{kind}:{pk}"):
        return None
    try:
        _, title, _ = gather.source(kind, pk)
    except gather.NotAllowed as problem:
        messages.warning(request, str(problem))
        return None
    except (ValueError, ObjectDoesNotExist):
        return None
    return {"kind": kind, "pk": pk, "title": title, "key": f"{kind}:{pk}"}


def _sent(turn):
    return redirect(f"{turn.chat.get_absolute_url()}#cuoi")


def _send(request, form, chat=None, image=None):
    """Gửi câu trong biểu mẫu. Trả về trang chuyển tới, hoặc None khi biểu mẫu có lỗi."""
    about = _about(request)
    try:
        return _sent(
            actions.ask(
                request.user,
                form.cleaned_data["text"],
                chat,
                is_planning=form.cleaned_data["planning"],
                image=image,
                about=about and (about["kind"], about["pk"]),
            )
        )
    except actions.Refused as problem:
        form.add_error("text", str(problem))


def _page(request, chat, form):
    setup = AiSettings.load()
    chats = Chat.objects.filter(user=request.user).order_by("-is_pinned", "-updated_at")
    turns, is_open, hidden = [], False, 0
    if chat:
        rows = chat.turns.defer("image").prefetch_related("steps")
        turns = list(rows)
        is_open = bool(turns) and turns[-1].is_open
        if "het" not in request.GET and len(turns) > SHOWN_TURNS:
            hidden = len(turns) - SHOWN_TURNS
            turns = turns[-SHOWN_TURNS:]
    spent = setup.spent()
    context = {
        "chat": chat,
        "turns": turns,
        "hidden": hidden,
        "is_open": is_open,
        "form": form,
        "about": None if chat else _about(request),
        "chats": Paginator(chats, PER_LIST).get_page(request.GET.get("trang")),
        "setup": setup,
        "spent": spent,
        "is_near": setup.is_near_limit(spent),
    }
    return render(request, "chat/home.html", context)


@never_cache
@require_http_methods(["GET", "POST"])
def home(request, pk=None):
    chat = _chat(request, pk) if pk else None
    form = TalkForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if done := _send(request, form, chat):
            return done
    return _page(request, chat, form)


@data_page
def live(request, pk):
    """Trang đang chờ gọi lại mỗi giây. Đổi trạng thái thì bảo trình duyệt tải lại cả trang."""
    turn = _chat(request, pk).turns.defer("image").last()
    if turn is None:
        raise Http404
    response = render(request, "chat/live.html", {"turn": turn, "chat": turn.chat})
    if not turn.is_busy:
        response["HX-Refresh"] = "true"
    return response


@require_POST
def stop(request, pk):
    chat = _chat(request, pk)
    actions.stop(chat)
    return redirect(chat)


@require_POST
def pin(request, pk):
    chat = _chat(request, pk)
    chat.is_pinned = request.POST.get("ghim") == "1"
    chat.save(update_fields=["is_pinned"])
    messages.success(request, "Đã ghim, cuộc này không tự xoá" if chat.is_pinned else "Đã bỏ ghim")
    return redirect(chat)


def _step(request, pk):
    rows = Step.objects.select_related("turn__chat")
    return get_object_or_404(rows, pk=pk, turn__chat__user=request.user)


def _say(request, step):
    """Báo kết quả của bước vừa đồng ý, vừa làm lại."""
    if step.state == Step.State.WRONG:
        messages.error(request, f"Không làm được. {step.result['error']}")


@require_POST
def answer(request, pk, choice):
    step = _step(request, pk)
    if choice in ("dong-y", "khong"):
        done = (actions.agree if choice == "dong-y" else actions.decline)(request.user, pk)
        if done is None:
            messages.warning(request, "Bước này không còn chờ trả lời")
        else:
            _say(request, done)
    elif choice in ("hoan-tac", "lam-lai"):
        try:
            (actions.undo if choice == "hoan-tac" else actions.redo)(request.user, pk)
        except tools.Wrong as problem:
            messages.warning(request, str(problem))
    else:
        raise Http404
    return redirect(f"{step.turn.chat.get_absolute_url()}#buoc-{pk}")


@data_page
def run_live(request, pk):
    """Thẻ đang chạy trên thiết bị gọi lại mỗi giây, xong thì tải lại cả trang."""
    step = _step(request, pk)
    context = {"step": step, "turn": step.turn, "chat": step.turn.chat}
    response = render(request, "chat/step.html", context)
    if step.state != Step.State.RUN:
        response["HX-Refresh"] = "true"
    return response


# Xem bản đã che của trang trợ lý xin đọc, của kết quả vừa chạy trên thiết bị


def _look_reply(request, step):
    form, here = CoverForm(), redirect("tro-chuyen-xem-trang", step.pk)
    back = redirect(f"{step.turn.chat.get_absolute_url()}#cuoi")
    if request.method == "POST":
        if "che" in request.POST:
            form = CoverForm(request.POST)
            if form.is_valid():
                count = commands.hide_more(request.user, step.pk, form.cleaned_data["text"])
                if count:
                    messages.success(request, f"Đã che thêm {count} chỗ")
                    return here
                form.add_error("text", "Không thấy đoạn này trong kết quả")
        elif "gui" in request.POST:
            if commands.allow(request.user, step.pk, request.POST.get("ban", "")):
                return back
            messages.warning(request, "Kết quả vừa thay đổi, xem lại bản mới dưới đây")
            return here
        else:
            commands.refuse(request.user, step.pk)
            return back
    if step.state != Step.State.LOOK or step.turn.state != Turn.State.HELD:
        return back
    original, masked, digest = commands.preview(step)
    context = {
        "step": step,
        "chat": step.turn.chat,
        "link": {"title": step.result["title"]},
        "is_reply": True,
        "masked": masked,
        "digest": digest,
        "original": original,
        "form": form,
        "setup": AiSettings.load(),
    }
    return render(request, "chat/look.html", context)


@never_cache
@require_http_methods(["GET", "POST"])
def look(request, pk):
    step = _step(request, pk)
    if "run" in step.result:
        return _look_reply(request, step)
    chat, form = step.turn.chat, CoverForm()
    if request.method == "POST":
        key = request.POST.get("trang", "")
        if "che" in request.POST:
            form = CoverForm(request.POST)
            if form.is_valid():
                count = actions.hide_more(request.user, pk, key, form.cleaned_data["text"])
                if count:
                    messages.success(request, f"Đã che thêm {count} chỗ")
                    return redirect("tro-chuyen-xem-trang", pk)
                form.add_error("text", "Không thấy đoạn này trong trang")
        else:
            if "gui" in request.POST:
                done = actions.allow_page(request.user, pk, key, request.POST.get("ban", ""))
            else:
                done = actions.refuse_page(request.user, pk, key)
            if not done:
                messages.warning(request, "Trang vừa thay đổi, xem lại bản mới dưới đây")
            return redirect("tro-chuyen-xem-trang", pk)
    step = _step(request, pk)
    found = actions.next_page(step) if step.turn.state == Turn.State.HELD else None
    if found is None:
        return redirect(f"{chat.get_absolute_url()}#cuoi")
    entry, number, count = found
    seen, masked, digest = reading.preview(entry)
    context = {
        "step": step,
        "chat": chat,
        "entry": entry,
        "link": reading.link_of(entry),
        "key": reading.key_of(entry),
        "is_first": not seen.pk or not seen.digest,
        "number": number,
        "count": count,
        "masked": masked,
        "digest": digest,
        "original": reading.whole(entry, seen.hide),
        "form": form,
        "setup": AiSettings.load(),
    }
    return render(request, "chat/look.html", context)


# Ảnh chụp màn hình


@never_cache
@require_http_methods(["GET", "POST"])
def photo(request):
    """Trình duyệt bôi kín, vẽ lại rồi mới gửi lên. Máy chủ vẽ lại lần nữa, bỏ mọi dữ liệu ẩn."""
    chat = _chat(request, pk) if (pk := id_param(request, "cuoc")) else None
    form = PhotoForm(request.POST or None)
    if request.method == "POST":
        upload, image = request.FILES.get("anh"), None
        try:
            if not upload:
                raise photos.PhotoProblem("Chọn ảnh trước, đợi ảnh hiện ra rồi gửi")
            image, _, _ = photos.clean(upload)
        except photos.PhotoProblem as problem:
            form.add_error(None, str(problem))
        if form.is_valid() and (done := _send(request, form, chat, image)):
            return done
    return render(request, "chat/photo.html", {"form": form, "chat": chat})


@never_cache
@require_safe
def photo_view(request, pk):
    turn = get_object_or_404(Turn, pk=pk, chat__user=request.user)
    if not turn.image:
        raise Http404
    return HttpResponse(turn.image, content_type="image/jpeg")


# Từ câu trả lời sang chỗ khác


@require_POST
def keep(request, pk):
    """Mở trang viết ghi chú với câu trả lời đã điền sẵn. Chưa lưu gì."""
    turn = get_object_or_404(Turn, pk=pk, chat__user=request.user, state=Turn.State.DONE)
    title = turn.chat.title.translate(str.maketrans("", "", "[]|"))
    request.session[DRAFT] = {
        "title": title,
        "body": reading.as_note(turn.chat.reveal(turn.answer)),
    }
    return redirect(reverse("sb-trang-them") + "?nhap=1")


@require_POST
def lesson(request, pk):
    """Nút Rút bài học ở việc đã chốt."""
    task = get_object_or_404(Task, pk=pk, closed_at__isnull=False)
    try:
        return _sent(actions.ask(request.user, LESSON, about=(Kind.TASK, task.pk)))
    except actions.Refused as problem:
        messages.warning(request, str(problem))
        return redirect(task)
