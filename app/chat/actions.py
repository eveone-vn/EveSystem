"""Những gì người dùng bấm: gửi câu hỏi, cho đọc trang, đồng ý, hoàn tác, dừng."""

import json
import re

from django.db import transaction
from django.utils import timezone
from django.utils.text import Truncator

from assistant import calling, gather
from masking.mask import Masker
from runs.models import Run

from . import reading, tools
from .models import Chat, Step, Turn
from .room import Room

State = Turn.State
# Đoạn dài thường là nhật ký, cấu hình dán vào, có thể chứa câu cài bẫy.
PASTED_LINES, PASTED_LETTERS = 8, 1000


class Refused(Exception):
    """Chưa gửi được, chữ trong lỗi hiện thẳng cho người dùng."""


def _is_pasted(text):
    return len(text) > PASTED_LETTERS or text.count("\n") >= PASTED_LINES


def is_open(chat):
    """Còn câu đang trả lời hoặc đang chờ người dùng."""
    return chat.turns.filter(state__in=[State.WAITING, State.RUNNING, State.HELD]).exists()


def ask(
    user, text, chat=None, is_planning=False, image=None, about=None,
    pick=None, folder=None, files=(), wants_hint=False, instead=None,
):  # fmt: skip
    """Che rồi xếp hàng một câu. Trả về câu vừa tạo.

    about: (loại, mã) của trang đang mở. pick: (thẻ, model, mức suy nghĩ) chọn cho cuộc này.
    files: file đã xem bản che. instead: câu cũ bị thay, câu đó cùng các câu sau vào thùng rác.
    """
    with transaction.atomic():
        if chat:
            chat = Chat.objects.select_for_update().get(pk=chat.pk)
            if is_open(chat):
                raise Refused("Câu trước chưa xong. Chờ trả lời hoặc bấm Dừng rồi gửi")
        masker = Masker(known=gather.known_names(), labels=chat.labels if chat else {})
        masked = masker.mask(gather.unfence(text))
        if masked.blocked:
            raise Refused("Có chỗ giống mật khẩu hoặc khoá nên chưa gửi. Bỏ chỗ đó rồi gửi lại")
        text = masker.reveal(masked.text)
        for file in files:
            file.masked = _cover_file(masker, file)
        if not chat:
            title = Truncator(" ".join(text.split())).chars(80)
            chat = Chat(user=user, title=title, folder=folder)
        chat.labels, chat.updated_at = masker.labels, timezone.now()
        chat.read_outside |= bool(image or files) or _is_pasted(text)
        # Hỏi tiếp trong cuộc đã lưu trữ thì cuộc đó trở lại danh sách.
        chat.archived_at, chat.is_unread = None, False
        if pick:
            chat.way, chat.model, chat.effort = pick
        chat.save()
        if instead:
            chat.turns.filter(pk__gte=instead.pk).update(deleted_at=timezone.now())
        turn = chat.turns.create(
            text=text,
            masked=masked.text,
            image=image,
            has_image=bool(image),
            is_planning=is_planning,
            wants_hint=wants_hint,
        )
        for file in files:
            # Sửa câu hỏi thì câu mới giữ một bản riêng, câu cũ trong thùng rác vẫn đủ file.
            file.pk = None if file.turn_id else file.pk
            file.turn = turn
            file.save()
        if about:
            turn.steps.create(name="doc_trang", arguments=_about(about))
        return turn


def _cover_file(masker, file):
    masked = masker.mask(gather.unfence(f"{file.name}\n{file.text}"))
    if masked.blocked:
        raise Refused(f"File {file.name} còn chỗ giống mật khẩu nên chưa gửi")
    return masked.text


def ask_again(turn, text, **more):
    """Sửa một câu đã hỏi rồi gửi lại. Ảnh, file, trang đang hỏi của câu cũ được giữ."""
    opened = turn.steps.filter(round=0, name="doc_trang").first()
    about = json.loads(opened.arguments)["trang"].split(":")[:2] if opened else None
    return ask(
        turn.chat.user,
        text,
        turn.chat,
        is_planning=turn.is_planning,
        image=turn.image,
        about=about,
        files=list(turn.files.all()),
        wants_hint=turn.wants_hint,
        instead=turn,
        **more,
    )


def _about(about):
    kind, pk = about
    return f'{{"trang": "{kind}:{pk}"}}'


def held(user, pk):
    """Khoá câu, bước đang chờ người này trả lời. Bấm hai lần thì lần sau không làm gì."""
    found = Step.objects.filter(pk=pk, turn__chat__user=user).values_list("turn", flat=True)
    turn = Turn.objects.select_for_update().filter(pk__in=found, state=State.HELD).first()
    if turn is None:
        return None, None
    return turn, turn.steps.select_for_update().filter(pk=pk, state__in=Step.WAITS).first()


def go_on(turn):
    """Trả lời xong mọi bước đang chờ thì trợ lý làm tiếp."""
    if not turn.steps.filter(state__in=Step.WAITS).exists():
        turn.state, turn.sent_at = State.WAITING, timezone.now()
        turn.save(update_fields=["state", "sent_at"])


@transaction.atomic
def agree(user, pk):
    """Đồng ý làm đúng việc ghi trên thẻ. Trả về bước, hoặc None khi không còn chờ."""
    turn, step = held(user, pk)
    if step is None or step.state != Step.State.ASK:
        return None
    room = Room(turn)
    tools.handle(room, step, is_sure=True)
    step.save()
    room.save()
    go_on(turn)
    return step


@transaction.atomic
def decline(user, pk):
    turn, step = held(user, pk)
    if step is None or step.state != Step.State.ASK:
        return None
    step.state = Step.State.DECLINED
    step.save()
    go_on(turn)
    return step


# Xem bản đã che, từng trang một


def next_page(step):
    """Trang tiếp theo phải xem của bước này: (mục, thứ tự, tổng số). Hết thì None."""
    if step.state != Step.State.LOOK or "look" not in step.result:
        return None
    pages = step.result["look"]
    for number, page in enumerate(pages, start=1):
        entry = reading.Desk(step.turn.chat.user).open(page["kind"], page["id"], page["part"])
        if entry is None or reading.is_closed(entry) or reading.is_seen(entry):
            continue
        if reading.key_of(entry) not in step.turn.chat.refused:
            return entry, number, len(pages)
    return None


def _looked(turn, step):
    """Xem hết các trang thì cho bước này chạy lại từ đầu."""
    step.turn.chat.refresh_from_db()
    if next_page(step) is None:
        step.state, step.result = Step.State.NEW, {}
        step.save()
        go_on(turn)


def _looking(user, pk, key):
    turn, step = held(user, pk)
    found = next_page(step) if step else None
    if not found or reading.key_of(found[0]) != key:
        return None, None, None
    return turn, step, found[0]


@transaction.atomic
def allow_page(user, pk, key, digest):
    """Cho gửi đúng bản đang xem. Trang vừa đổi thì phải xem lại."""
    turn, step, entry = _looking(user, pk, key)
    if entry is None:
        return False
    seen, masked, now = reading.preview(entry)
    if masked.blocked or digest != now:
        return False
    seen.digest, seen.user, seen.at = now, user, timezone.now()
    seen.save()
    _looked(turn, step)
    return True


@transaction.atomic
def refuse_page(user, pk, key):
    turn, step, entry = _looking(user, pk, key)
    if entry is None:
        return False
    chat = Chat.objects.select_for_update().get(pk=turn.chat_id)
    chat.refused = [*chat.refused, key]
    chat.save(update_fields=["refused"])
    _looked(turn, step)
    return True


@transaction.atomic
def hide_more(user, pk, key, text):
    """Che thêm một đoạn ở trang này, nhớ cho những lần sau. Trả về số chỗ khớp."""
    _, _, entry = _looking(user, pk, key)
    if entry is None:
        return None
    seen, _, _ = reading.preview(entry)
    count = len(re.findall(re.escape(text), reading.whole(entry, seen.hide), re.IGNORECASE))
    if count:
        seen.hide, seen.digest = [*seen.hide, text], ""
        seen.user, seen.at = user, timezone.now()
        seen.save()
    return count


# Hoàn tác, dừng


@transaction.atomic
def undo(user, pk):
    """Trả về bước đã hoàn tác. Không còn làm được thì raise tools.Wrong."""
    step = _done(user, pk, Step.State.DONE)
    tools.undo(user, step)
    step.save()
    return step


@transaction.atomic
def redo(user, pk):
    """Làm lại việc vừa hoàn tác. Người dùng bấm nên coi như đã đồng ý."""
    step = _done(user, pk, Step.State.UNDONE)
    room = Room(step.turn)
    tools.handle(room, step, is_sure=True)
    if step.state != Step.State.DONE:
        raise tools.Wrong(step.result["error"])
    step.save()
    room.save()
    return step


def _done(user, pk, state):
    rows = Step.objects.select_for_update(of=("self",)).select_related("turn__chat__user")
    step = rows.filter(pk=pk, turn__chat__user=user, state=state).first()
    if step is None:
        raise tools.Wrong("Bước này vừa được đổi ở nơi khác")
    if step.turn.is_busy:
        raise tools.Wrong("Chờ trợ lý trả lời xong rồi bấm lại")
    return step


def stop(chat):
    """Dừng câu đang trả lời, lệnh đang chạy, bỏ bước đang chờ. Việc đã làm thì hoàn tác riêng."""
    calling.halt(Turn, chat=chat)
    with transaction.atomic():
        steps = Step.objects.filter(turn__chat=chat, state=Step.State.RUN)
        asked = [step.result["run"] for step in steps]
        Run.objects.live().filter(pk__in=asked).update(stop_asked=True)
        steps.update(state=Step.State.DECLINED)
        held = chat.turns.select_for_update().filter(state=State.HELD)
        Step.objects.filter(turn__in=held, state__in=Step.WAITS).update(state=Step.State.DECLINED)
        held.update(state=State.FAILED, error=calling.STOPPED, done_at=timezone.now())


def throw_away(chat, user):
    """Vào thùng rác 90 ngày. Người dùng thường chỉ thấy cuộc này không còn trong danh sách."""
    stop(chat)
    Chat.objects.filter(pk=chat.pk).update(deleted_at=timezone.now(), deleted_by=user)


def bring_back(chat):
    """Lấy lại từ thùng rác. Ghi ngày dùng là hôm nay để bộ dọn không bỏ đi lần nữa."""
    Chat.every.filter(pk=chat.pk).update(
        deleted_at=None, deleted_by=None, updated_at=timezone.now()
    )
