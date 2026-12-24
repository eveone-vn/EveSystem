"""Container tro-ly: lấy câu hỏi anh đã bấm Gửi, chuyển cho cổng AI, ghi câu trả lời.

Mỗi lần một câu. Web không chờ AI nên trang không bị treo, đóng trình duyệt thì câu trả lời vẫn còn.
"""

import logging
import time
from datetime import datetime, timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from delivery import outbox
from gateway.net import AiError

from . import answers, client, prices, prompts
from .models import AiSettings, Ask, State, Way

log = logging.getLogger("eve.tro-ly")
TICK = timedelta(seconds=1)
SAVE_EVERY = 0.7
# Dừng lâu rồi mới chạy lại thì không tự gửi câu cũ, anh có thể đã đổi ý.
STALE = timedelta(minutes=10)
LONGEST = timedelta(minutes=8)

OFF = "AI đang tắt nên không gửi gì đi"
BAD = "AI trả về sai khuôn nên EveSystem đã bỏ câu trả lời này. Bấm Hỏi lại để thử lần nữa"


class Stopped(Exception):
    pass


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


def _choose(setup):
    """Model sẽ dùng. Lần đầu dùng gói ChatGPT thì hỏi OpenAI xem gói có model nào."""
    if not setup.model:
        setup.listed = client.call("models")["models"]
        if not setup.model:
            raise AiError("model", "Gói ChatGPT này không có model nào dùng được")
        AiSettings.objects.filter(pk=setup.pk).update(listed=setup.listed)
    return setup.model


def _check(setup, ask, now):
    if not setup.is_on:
        raise AiError("stopped", OFF)
    if ask.is_blocked:
        raise AiError("stopped", "Còn chỗ giống mật khẩu nên không gửi")
    if ask.sent_at < now - STALE:
        raise AiError("stopped", "Chờ quá lâu nên chưa gửi. Bấm Hỏi lại nếu vẫn cần")
    ask.way, ask.model = setup.way, _choose(setup)
    if setup.way == Way.OPENAI:
        if ask.model not in prices.PRICES:
            raise AiError("model", "Model này chưa có trong bảng giá nên không tính được chi phí")
        # Ghi trước mức tốn nhất của câu này, để không câu nào vượt trần kể cả khi hỏng giữa chừng.
        ask.cost = prices.most(ask.model, ask.letters)
        if setup.spent() + ask.cost > setup.monthly_usd:
            raise AiError(
                "limit", f"Đã tới trần {setup.monthly_usd:.0f} USD của tháng này nên không gọi AI"
            )


def _listen(ask):
    turn = {"role": "user", "text": prompts.message(ask.masked_question, ask.masked_data)}
    pieces = client.ask(way=ask.way, model=ask.model, rules=ask.rules, turns=[turn])
    saved, began = time.monotonic(), time.monotonic()
    try:
        for piece in pieces:
            if done := piece.get("done"):
                ask.tokens_in, ask.tokens_out = done["in"], done["out"]
            ask.answer += piece.get("text", "")
            if time.monotonic() - saved < SAVE_EVERY:
                continue
            saved = time.monotonic()
            if saved - began > LONGEST.total_seconds():
                raise AiError("down", "AI trả lời quá lâu nên đã ngừng")
            # Chỉ ghi khi câu này vẫn đang chạy: anh bấm Dừng thì không ghi nữa.
            row = Ask.objects.filter(pk=ask.pk, state=State.RUNNING)
            if not row.update(answer=ask.answer):
                raise Stopped
    finally:
        pieces.close()


def _charge(ask, asked):
    """Tiền của câu này. Hỏng giữa chừng thì hãng không báo số token, giữ mức tốn nhất đã ghi."""
    if not asked:
        return Decimal(0)
    if ask.way == Way.OPENAI and (ask.tokens_in or ask.tokens_out):
        return prices.cost(ask.model, ask.tokens_in, ask.tokens_out)
    return ask.cost


def _warn(setup, now):
    """Báo một lần mỗi tháng khi dùng tới 80% trần."""
    month = f"{timezone.localtime(now):%Y-%m}"
    spent = setup.spent()
    if setup.warned_month == month or not setup.is_near_limit(spent):
        return
    AiSettings.objects.filter(pk=setup.pk).update(warned_month=month)
    outbox.queue(
        "Trợ lý AI gần hết hạn mức tiền",
        f"Đã dùng {spent:.2f} trên {setup.monthly_usd:.0f} USD của tháng này. "
        "Tới trần thì EveSystem ngừng gọi AI, các chức năng khác vẫn chạy.",
    )


def _answer(ask, now):
    setup = AiSettings.load()
    asked = False
    state, error = State.DONE, ""
    try:
        _check(setup, ask, now)
        ask.save(update_fields=["way", "model", "cost"])
        asked = True
        _listen(ask)
        ask.result = answers.read(ask)
    except Stopped:
        state, error = State.FAILED, "Đã dừng theo yêu cầu"
    except AiError as problem:
        state, error = State.FAILED, _said(problem)
        # Hãng từ chối ngay thì không tính tiền.
        asked = asked and (bool(ask.answer) or problem.kind in ("down", "stopped"))
    except answers.BadAnswer:
        state, error = State.FAILED, BAD
    except Exception:
        log.exception("Không đọc được câu trả lời %s", ask.pk)
        state, error = State.FAILED, BAD
    ask.cost = _charge(ask, asked)
    _finish(ask, state, error)
    log.info("Câu hỏi %s: %s", ask.pk, state)
    _warn(setup, now)


def _said(problem):
    if not problem.until:
        return problem.text
    back = datetime.fromtimestamp(problem.until, timezone.get_current_timezone())
    return f"{problem.text}. Dùng lại được từ {back:%H:%M %d/%m/%Y}"


def tick():
    now = timezone.now()
    while ask := _take(now):
        _answer(ask, now)
        now = timezone.now()
