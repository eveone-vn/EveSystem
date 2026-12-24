"""Phần trò chuyện của container tro-ly.

Một câu đi qua nhiều vòng: hỏi AI, AI xin dùng công cụ, EveSystem kiểm tra rồi làm, đưa kết quả
lại cho AI. Mọi thứ nằm trong cơ sở dữ liệu nên đóng trình duyệt, chờ anh đồng ý bao lâu cũng được.
"""

import logging
import re
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from assistant import calling
from assistant.models import AiSettings
from gateway.net import AiError

from . import prompts, tools
from .models import Chat, Step, Turn
from .room import Room

log = logging.getLogger("eve.tro-ly")
MOST_ROUNDS = 8
NAME = re.compile(r"[A-Za-z0-9_-]{1,100}")
STALE = timedelta(minutes=10)
State = Turn.State
WAITS = (Step.State.LOOK, Step.State.ASK)


def recover():
    """Khởi động lại giữa chừng: câu đang trả lời coi như hỏng, bước đã làm vẫn còn."""
    Turn.objects.filter(state=State.RUNNING).update(
        state=State.FAILED,
        error="Bộ trợ lý khởi động lại khi đang trả lời. Hỏi lại câu này",
        done_at=timezone.now(),
    )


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
    return not room.turn.steps.filter(state__in=WAITS).exists()


def _hear(setup, turn):
    """Một vòng hỏi AI. Tiền cộng dồn, giữ mức tốn nhất cho tới khi biết số thật."""
    turn.rounds += 1
    is_last = turn.rounds == MOST_ROUNDS
    question = {
        "rules": prompts.rules(turn),
        "tools": tools.offered(turn.is_planning),
        "turns": prompts.turns(turn, is_last),
    }
    paid = turn.cost
    most = calling.prepare(setup, turn, prompts.letters(question))
    turn.cost = paid + most
    turn.answer = ""
    turn.save(update_fields=["way", "model", "cost", "rounds", "answer"])
    heard, problem = calling.Heard(), None

    def keep():
        rows = Turn.objects.filter(pk=turn.pk, state=State.RUNNING)
        return rows.update(answer=heard.text)

    try:
        calling.listen(setup, turn, heard, keep, **question)
    except Exception as error:
        problem = error
        raise
    finally:
        turn.answer = heard.text
        turn.tokens_in += heard.tokens_in
        turn.tokens_out += heard.tokens_out
        turn.cost = paid + calling.price(turn, heard, most, problem)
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
        turn.save(update_fields=["answer", "tokens_in", "tokens_out", "cost"])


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
    used = {name: getattr(turn, name) for name in ("tokens_in", "tokens_out", "cost", "rounds")}
    said = {"state": state, "error": error[:300], "answer": turn.answer}
    if state != State.HELD:
        said["done_at"] = timezone.now()
    if not Turn.objects.filter(pk=turn.pk, state=State.RUNNING).update(**used, **said):
        Turn.objects.filter(pk=turn.pk).update(**used)
    Chat.objects.filter(pk=turn.chat_id).update(updated_at=timezone.now())


def answer(turn, now, desk=None):
    setup = AiSettings.load()
    state, error = State.FAILED, ""
    try:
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
    while turn := _take(now):
        answer(turn, now)
        now = timezone.now()
