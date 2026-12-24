"""Container tro-ly: lấy câu hỏi anh đã bấm Gửi, chuyển cho cổng AI, ghi câu trả lời.

Mỗi lần một câu. Web không chờ AI nên trang không bị treo, đóng trình duyệt thì câu trả lời vẫn còn.
"""

import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from gateway.net import AiError

from . import answers, calling, prompts
from .models import AiSettings, Ask, State

log = logging.getLogger("eve.tro-ly")
TICK = timedelta(seconds=1)
# Dừng lâu rồi mới chạy lại thì không tự gửi câu cũ, anh có thể đã đổi ý.
STALE = timedelta(minutes=10)

BAD = "AI trả về sai khuôn nên EveSystem đã bỏ câu trả lời này. Bấm Hỏi lại để thử lần nữa"


def recover():
    """Khởi động lại giữa chừng: câu đang hỏi coi như hỏng, tiền giữ ở mức tốn nhất đã ghi trước."""
    for ask in Ask.objects.filter(state=State.RUNNING):
        _finish(ask, State.FAILED, "Bộ trợ lý khởi động lại khi đang hỏi. Bấm Hỏi lại")


def _finish(ask, state, error=""):
    """Anh đã bấm Dừng trong lúc chờ thì giữ trạng thái đó, chỉ ghi số token, tiền."""
    used = {name: getattr(ask, name) for name in ("tokens_in", "tokens_out", "cost")}
    said = {"state": state, "error": error[:300], "done_at": timezone.now()}
    said |= {"answer": ask.answer, "result": ask.result}
    if not Ask.objects.filter(pk=ask.pk, state=State.RUNNING).update(**used, **said):
        Ask.objects.filter(pk=ask.pk).update(**used)


def _take(now):
    with transaction.atomic():
        ask = (
            Ask.objects.select_for_update(skip_locked=True)
            .filter(state=State.WAITING)
            .order_by("sent_at", "pk")
            .first()
        )
        if ask:
            ask.state, ask.started_at = State.RUNNING, now
            ask.save(update_fields=["state", "started_at"])
        return ask


def _check(ask, now):
    if ask.is_blocked:
        raise AiError("stopped", "Còn chỗ giống mật khẩu nên không gửi")
    if ask.sent_at < now - STALE:
        raise AiError("stopped", "Chờ quá lâu nên chưa gửi. Bấm Hỏi lại nếu vẫn cần")


def _hear(setup, ask, most):
    """Hỏi AI. Hỏng giữa chừng thì phần đã nghe, số tiền vẫn được ghi lại."""
    heard, problem = calling.Heard(), None

    def keep():
        # Chỉ ghi khi câu này vẫn đang chạy: anh bấm Dừng thì không ghi nữa.
        return Ask.objects.filter(pk=ask.pk, state=State.RUNNING).update(answer=heard.text)

    turn = {"role": "user", "text": prompts.message(ask.masked_question, ask.masked_data)}
    try:
        calling.listen(setup, ask, heard, keep, rules=ask.rules, turns=[turn])
    except Exception as error:
        problem = error
        raise
    finally:
        ask.answer = heard.text
        ask.tokens_in, ask.tokens_out = heard.tokens_in, heard.tokens_out
        ask.cost = calling.price(ask, heard, most, problem)


def _answer(ask, now):
    setup = AiSettings.load()
    state, error = State.DONE, ""
    try:
        _check(ask, now)
        ask.cost = most = calling.prepare(setup, ask, ask.letters)
        ask.save(update_fields=["way", "model", "cost"])
        _hear(setup, ask, most)
        ask.result = answers.read(ask)
    except calling.Stopped:
        state, error = State.FAILED, "Đã dừng theo yêu cầu"
    except AiError as problem:
        state, error = State.FAILED, calling.said(problem)
    except answers.BadAnswer:
        state, error = State.FAILED, BAD
    except Exception:
        log.exception("Không đọc được câu trả lời %s", ask.pk)
        state, error = State.FAILED, BAD
    _finish(ask, state, error)
    log.info("Câu hỏi %s: %s", ask.pk, state)
    calling.warn(setup, now)


def tick():
    now = timezone.now()
    while ask := _take(now):
        _answer(ask, now)
        now = timezone.now()
