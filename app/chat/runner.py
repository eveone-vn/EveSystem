"""Phần trò chuyện của container tro-ly.

Một câu đi qua nhiều vòng: hỏi AI, AI xin dùng công cụ, EveSystem kiểm tra rồi làm, đưa kết quả
lại cho AI. Mọi thứ nằm trong cơ sở dữ liệu nên đóng trình duyệt, chờ anh đồng ý bao lâu cũng được.
"""

import logging
import re
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from access import scope
from access.catalog import EDIT
from access.rights import rights_of
from assistant import calling
from assistant.models import AiSettings
from gateway.net import AiError

from . import commands, hints, picks, prompts, tools
from .models import Chat, Step, Turn
from .room import Room

log = logging.getLogger("eve.tro-ly")
MOST_ROUNDS = 8
NAME = re.compile(r"[A-Za-z0-9_-]{1,100}")
STALE = timedelta(minutes=10)
State = Turn.State


def recover():
    """Khởi động lại giữa chừng: câu đang trả lời coi như hỏng, bước đã làm vẫn còn."""
    Turn.objects.filter(state=State.RUNNING).update(
        state=State.FAILED,
        error="Bộ trợ lý khởi động lại khi đang trả lời. Hỏi lại câu này",
        done_at=timezone.now(),
    )
    hints.recover()


def _take(now):
    with transaction.atomic():
        turn = (
            Turn.objects.select_for_update(skip_locked=True)
            .filter(state=State.WAITING)
            .order_by("sent_at", "pk")
            .first()
        )
        if turn:
            turn.state, turn.started_at = State.RUNNING, turn.started_at or now
            turn.save(update_fields=["state", "started_at"])
        return turn


def _still_running(turn):
    """Khoá câu này. Người dùng đã bấm Dừng thì không làm gì thêm."""
    if not Turn.objects.select_for_update().filter(pk=turn.pk, state=State.RUNNING).exists():
        raise calling.Stopped


def _do_steps(room):
    """Làm các bước AI vừa xin. Trả về False khi còn bước phải chờ người dùng."""
    for step in room.turn.steps.filter(state=Step.State.NEW):
        with transaction.atomic():
            _still_running(room.turn)
            tools.handle(room, step)
            step.save()
            room.save()
    return not room.turn.steps.filter(state__in=Step.WAITS).exists()


def _route(turn):
    chat = turn.chat
    if chat.way and not picks.is_connected(chat.way):
        # Không lặng lẽ đổi hãng: cuộc đang chọn model trong mạng nội bộ không được đi ra ngoài.
        raise AiError("auth", f"{chat.get_way_display()} không còn kết nối. Chọn model khác")
    return calling.for_chat(chat.way, chat.model, chat.effort)


def _hear(setup, turn):
    """Một vòng hỏi AI. Tiền cộng dồn qua các vòng."""
    turn.rounds += 1
    is_last = turn.rounds == MOST_ROUNDS
    question = {
        "rules": prompts.rules(turn),
        "tools": tools.offered(turn.is_planning, turn.chat.user),
        "turns": prompts.turns(turn, is_last),
    }
    turn.answer = ""
    turn.save(update_fields=["rounds", "answer"])
    heard = calling.Heard()

    def keep():
        rows = Turn.objects.filter(pk=turn.pk, state=State.RUNNING)
        return rows.update(answer=heard.text)

    try:
        calling.talk(setup, turn, heard, keep, _route(turn), prompts.letters(question), **question)
    finally:
        turn.answer = heard.text
        turn.tokens_in += heard.tokens_in
        turn.tokens_out += heard.tokens_out
        turn.context = heard.tokens_in + heard.tokens_out or turn.context
    return heard


def _note_calls(turn, heard):
    """Ghi lại những gì AI xin. Chưa làm gì cho tới khi từng bước được kiểm tra."""
    with transaction.atomic():
        _still_running(turn)
        for number, call in enumerate(heard.calls):
            # Tên lạ vẫn phải gửi lại được cho AI kèm lời từ chối.
            name = call["name"] if NAME.fullmatch(call["name"]) else "ten-khong-hop-le"
            turn.steps.create(
                round=turn.rounds,
                name=name,
                arguments=(call["arguments"] or "{}").replace("\0", ""),
                said=heard.text if number == 0 else "",
            )
        turn.answer = ""
        turn.save(update_fields=["answer", "tokens_in", "tokens_out", "cost", "context"])


def _work(setup, turn, now, desk):
    """Trả về trạng thái của câu sau khi làm hết phần làm được."""
    if turn.sent_at < now - STALE:
        raise AiError("stopped", "Chờ quá lâu nên chưa gửi. Hỏi lại nếu vẫn cần")
    if not turn.chat.user.is_active:
        raise AiError("stopped", "Tài khoản này đã khoá")
    room = Room(turn, desk)
    while _do_steps(room):
        heard = _hear(setup, turn)
        if not heard.calls:
            return State.DONE
        if turn.rounds >= MOST_ROUNDS:
            raise AiError("answer", f"Trợ lý dùng hết {MOST_ROUNDS} lượt mà chưa trả lời xong")
        _note_calls(turn, heard)
    return State.HELD


def _finish(turn, state, error):
    """Anh đã bấm Dừng thì giữ trạng thái đó, chỉ ghi số token, tiền."""
    counted = ("tokens_in", "tokens_out", "cost", "rounds", "context")
    used = {name: getattr(turn, name) for name in counted}
    said = {"state": state, "error": error[:300], "answer": turn.answer}
    if state != State.HELD:
        said["done_at"] = timezone.now()
    if not Turn.objects.filter(pk=turn.pk, state=State.RUNNING).update(**used, **said):
        Turn.every.filter(pk=turn.pk).update(**used)
    # Trang đang mở sẽ tải lại ngay rồi bỏ dấu này.
    Chat.objects.filter(pk=turn.chat_id).update(updated_at=timezone.now(), is_unread=True)
    if state == State.DONE and turn.wants_hint:
        hints.plan(turn)


def answer(turn, now, desk=None):
    setup = AiSettings.load()
    state, error = State.FAILED, ""
    try:
        rights = rights_of(turn.chat.user)
        if rights.level("tl") < EDIT:
            raise AiError("stopped", "Tài khoản này không còn quyền dùng trò chuyện")
        with scope.only(rights.places, rights):
            state = _work(setup, turn, now, desk)
    except calling.Stopped:
        error = calling.STOPPED
    except AiError as problem:
        error = calling.said(problem)
    except Exception:
        log.exception("Câu trò chuyện %s bị lỗi", turn.pk)
        error = "EveSystem gặp lỗi khi xử lý câu này. Hỏi lại, còn lỗi thì xem nhật ký của tro-ly"
    _finish(turn, state, error)
    log.info("Câu trò chuyện %s: %s", turn.pk, state)
    calling.warn(setup, now)


def tick():
    now = timezone.now()
    commands.collect(now)
    while turn := _take(now):
        answer(turn, now)
        now = timezone.now()
    hints.tick()
