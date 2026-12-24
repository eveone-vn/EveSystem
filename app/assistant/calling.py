"""Một lượt gọi AI: chọn model, xét trần tiền, nghe câu trả lời.

Dùng chung cho hỏi một lần, trò chuyện.
"""

import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal

from django.utils import timezone

from delivery import outbox
from gateway.net import AiError

from . import client, prices
from .models import BUSY, AiSettings, AiUse, Way

SAVE_EVERY = 0.7
LONGEST = timedelta(minutes=8)
STOPPED = "Đã dừng theo yêu cầu"
OFF = "AI đang tắt nên không gửi gì đi"


class Stopped(Exception):
    """Anh đã bấm Dừng."""


@dataclass
class Heard:
    """Phần đã nghe được, còn nguyên cả khi hỏng giữa chừng."""

    text: str = ""
    calls: list = field(default_factory=list)
    tokens_in: int = 0
    tokens_out: int = 0


def halt(kind=None, **where):
    """Dừng câu đang xếp hàng, đang trả lời. Gọi được cả khi cổng AI không trả lời.

    kind bỏ trống là mọi nơi có gọi AI. Lớp kế thừa AiUse nào có câu chờ thì đều có state,
    error, done_at như nhau.
    """
    now, stopped = timezone.now(), 0
    for use in [kind] if kind else AiUse.__subclasses__():
        rows = use.objects.filter(state__in=BUSY, **where)
        stopped += rows.update(state="failed", error=STOPPED, done_at=now)
    if stopped:
        try:
            client.call("stop", timeout=5)
        except AiError:
            pass
    return stopped


def _choose(setup):
    """Model sẽ dùng. Chưa biết gói ChatGPT, máy chạy Ollama có model nào thì hỏi trước."""
    if not setup.model and setup.way == Way.OLLAMA:
        names = client.call("models", way=setup.way, address=setup.ollama_url)["models"]
        setup.ollama_listed = names
        AiSettings.objects.filter(pk=setup.pk).update(ollama_listed=names)
    elif not setup.model:
        setup.listed = client.call("models")["models"]
        AiSettings.objects.filter(pk=setup.pk).update(listed=setup.listed)
    if not setup.model:
        raise AiError("model", f"{setup.get_way_display()} không có model nào dùng được")
    return setup.model


def prepare(setup, use, letters):
    """Ghi cách gửi, model vào use. Trả về mức tốn nhất của lượt sắp gọi, vượt trần thì từ chối.

    Bên gọi cộng mức này vào use.cost rồi lưu trước khi hỏi, để không câu nào vượt trần
    kể cả khi hỏng giữa chừng.
    """
    if not setup.is_on:
        raise AiError("stopped", OFF)
    use.way, use.model = setup.way, _choose(setup)
    if not setup.is_paid:
        return Decimal(0)
    if use.model not in prices.PRICES:
        raise AiError("model", "Model này chưa có trong bảng giá nên không tính được chi phí")
    most = prices.most(use.model, letters)
    if setup.spent() + most > setup.monthly_usd:
        raise AiError(
            "limit", f"Đã tới trần {setup.monthly_usd:.0f} USD của tháng này nên không gọi AI"
        )
    return most


def listen(setup, use, heard, keep, **question):
    """Hỏi rồi ghi dần vào heard. keep() lưu phần đã có, trả về False khi anh đã bấm Dừng."""
    if use.way == Way.OLLAMA:
        question["address"] = setup.ollama_url
    pieces = client.ask(way=use.way, model=use.model, **question)
    saved = began = time.monotonic()
    try:
        for piece in pieces:
            if done := piece.get("done"):
                heard.tokens_in, heard.tokens_out = done["in"], done["out"]
            if call := piece.get("call"):
                heard.calls.append(call)
            heard.text += piece.get("text", "")
            if time.monotonic() - saved < SAVE_EVERY:
                continue
            saved = time.monotonic()
            if saved - began > LONGEST.total_seconds():
                raise AiError("down", "AI trả lời quá lâu nên đã ngừng")
            if not keep():
                raise Stopped
    finally:
        pieces.close()


def price(use, heard, most, problem=None):
    """Tiền của lượt vừa gọi. Hỏng giữa chừng thì hãng không báo số token, giữ mức tốn nhất."""
    if not use.is_paid:
        return Decimal(0)
    if heard.tokens_in or heard.tokens_out:
        return prices.cost(use.model, heard.tokens_in, heard.tokens_out)
    # Hãng từ chối ngay thì không tính tiền.
    if isinstance(problem, AiError) and not heard.text:
        return most if problem.kind in ("down", "stopped") else Decimal(0)
    return most


def warn(setup, now):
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


def said(problem):
    if not problem.until:
        return problem.text
    back = datetime.fromtimestamp(problem.until, timezone.get_current_timezone())
    return f"{problem.text}. Dùng lại được từ {back:%H:%M %d/%m/%Y}"
