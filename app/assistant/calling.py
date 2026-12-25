"""Một lượt gọi AI: chọn thẻ, xét trần tiền, nghe câu trả lời, hết lượt thì sang thẻ sau.

Thứ tự thử lấy theo EveBrain (server/eve/providers/routing.py, failover.py, MIT). Dùng chung cho
hỏi một lần, trò chuyện, việc nền.
"""

import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal

from django.utils import timezone

from delivery import outbox
from gateway.catalog import PLAN
from gateway.net import AiError

from . import client, prices
from .models import BUSY, AiCard, AiKey, AiSettings, AiUse, Job

SAVE_EVERY = 0.7
LONGEST = timedelta(minutes=8)
STOPPED = "Đã dừng theo yêu cầu"
OFF = "AI đang tắt nên không gửi gì đi"
NOTHING = "Chưa có Model nào dùng được. Vào Trợ lý, Kết nối Model AI để kết nối"

# Trả lời người dùng: thẻ đầu cộng nhiều nhất ba lần đổi. Việc nền: nhiều nhất sáu bước.
MOST_CHAT, MOST_BACKGROUND = 4, 6
# Loại lỗi thì được sang thẻ sau. Lỗi khác báo ngay để người dùng biết.
CHAT_SWITCHES = ("limit", "auth")
BACKGROUND_SWITCHES = ("limit", "auth", "down", "model")
# Key bị lỗi nghỉ bao nhiêu giây. Hãng nói rõ giờ dùng lại được thì theo hãng.
RESTS = {"limit": 5 * 60, "down": 30 * 60, "auth": 6 * 3600, "model": 6 * 3600}
WHY = {
    "limit": "hết lượt",
    "auth": "bị từ chối đăng nhập",
    "down": "không trả lời",
    "model": "không có model đang chọn",
    "money": "đã tới trần tiền của tháng",
}


class Stopped(Exception):
    """Anh đã bấm Dừng."""


@dataclass
class Heard:
    """Phần đã nghe được, còn nguyên cả khi hỏng giữa chừng."""

    text: str = ""
    calls: list = field(default_factory=list)
    tokens_in: int = 0
    tokens_out: int = 0


@dataclass(frozen=True)
class Step:
    """Một lần thử: thẻ nào, key nào, model gì, nghĩ kỹ tới đâu."""

    card: AiCard
    key: AiKey
    model: str
    effort: str


@dataclass(frozen=True)
class Route:
    steps: list
    switches: tuple


def halt(kind=None, **where):
    """Dừng câu đang xếp hàng, đang trả lời. Gọi được cả khi cổng AI không trả lời.

    kind bỏ trống là mọi nơi có gọi AI. Lớp kế thừa AiUse nào có câu chờ thì đều có state,
    error, done_at như nhau.
    """
    now, stopped = timezone.now(), 0
    for use in [kind] if kind else AiUse.__subclasses__():
        rows = use._base_manager.filter(state__in=BUSY, **where)
        stopped += rows.update(state="failed", error=STOPPED, done_at=now)
    if stopped:
        try:
            client.call("stop", timeout=5)
        except AiError:
            pass
    return stopped


# Thứ tự thử


def _expand(choices, most):
    """Mỗi key một bước. Key đang nghỉ xếp cuối, key nào hết nghỉ sớm thì thử trước."""
    awake, resting = [], []
    for card, model, level in choices:
        model = model or card.used_model
        for key in card.keys.all():
            if not key.is_on:
                continue
            until, _ = key.rest_of(model)
            row = Step(card, key, model, level)
            if until:
                resting.append((until, len(resting), row))
            else:
                awake.append(row)
    return (awake + [row for *_, row in sorted(resting, key=lambda r: r[:2])])[:most]


def for_chat(way="", model="", level=""):
    """Thẻ chọn riêng cho cuộc này trước, rồi tới thứ tự dùng.

    Cuộc đã chọn thẻ chạy trong mạng nội bộ thì không bao giờ tự chuyển ra ngoài.
    """
    order = AiCard.connected()
    first = next((card for card in order if card.way == way), None)
    if first:
        order = [first] if first.is_local else [first, *(c for c in order if c != first)]
    choices = [
        (
            card,
            model if card == first else "",
            (level if at == 0 else "") or card.effort,
        )
        for at, card in enumerate(order)
    ]
    return Route(_expand(choices, MOST_CHAT), CHAT_SWITCHES)


def for_background(setup, tier):
    """Model việc nền, các model nặng hơn cùng hãng, rồi tới MAIN, các thẻ dự phòng."""
    order, choices = AiCard.connected(), []
    fixed = next((card for card in order if card.way == setup.bg_way), None)
    if fixed and not setup.bg_auto:
        choices.append((fixed, setup.bg_model, setup.bg_effort))
    elif order:
        picks = setup.picks.get(order[0].way) or {}
        ladder, model = picks.get("ladder") or [], picks.get(tier) or ""
        above = ladder[ladder.index(model) + 1 :] if model in ladder else []
        choices += [(order[0], name, setup.bg_effort) for name in (model, *above)]
    choices += [(card, "", card.effort) for card in order]
    seen, unique = set(), []
    for card, model, level in choices:
        # Hạn mức của gói tính theo tài khoản, đổi model cũng không thêm lượt.
        name = "" if card.kind.kind == PLAN else model or card.used_model
        if (card.pk, name) not in seen:
            seen.add((card.pk, name))
            unique.append((card, model, level))
    return Route(_expand(unique, MOST_BACKGROUND), BACKGROUND_SWITCHES)


def only(way, level):
    """Chỉ thẻ này, không chuyển sang hãng khác."""
    choices = [(card, "", level) for card in AiCard.connected() if card.way == way]
    return Route(_expand(choices, MOST_CHAT), CHAT_SWITCHES)


# Việc ngắn, có khuôn thì dùng model nhẹ. Việc cần suy luận thì dùng model vừa.
LIGHT = (Job.TRANSLATE, Job.SUMMARIZE)


def for_ask(setup, ask):
    if ask.job in (Job.QUESTION, Job.TEST):
        return for_chat()
    if ask.job == Job.PICK:
        return only(ask.origin_id, "off")
    return for_background(setup, "light" if ask.job in LIGHT else "mid")


def places(route):
    """Nội dung có thể đi tới những đâu, để người gửi biết trước khi bấm Gửi."""
    seen = {}
    for step in route.steps:
        seen.setdefault(step.card.pk, step)
    return list(seen.values())


# Hỏi


def list_models(card, key):
    """Đọc danh sách model của hãng rồi nhớ vào thẻ."""
    where = {"address": card.address} if card.address else {}
    card.listed = client.call("models", way=card.way, slot=key.slot, **where)["models"]
    card.listed_at = timezone.now()
    AiCard.objects.filter(pk=card.pk).update(listed=card.listed, listed_at=card.listed_at)
    return card.listed


def _rest(key, model, problem):
    seconds = RESTS.get(problem.kind)
    if not seconds:
        return
    until = problem.until or int(time.time()) + seconds
    key.refresh_from_db(fields=["rests"])
    now = time.time()
    rests = {name: rest for name, rest in key.rests.items() if rest[0] > now}
    AiKey.objects.filter(pk=key.pk).update(rests=rests | {model: [until, problem.kind]})


def _wake(key, model):
    if model in key.rests:
        rests = {name: rest for name, rest in key.rests.items() if name != model}
        AiKey.objects.filter(pk=key.pk).update(rests=rests)


def _reserve(setup, use, step, model, letters, paid):
    """Ghi trước mức tốn nhất để không câu nào vượt trần, kể cả khi hỏng giữa chừng."""
    most = prices.most(step.card, model, letters, step.effort)
    if most and setup.spent() + most > setup.monthly_usd:
        raise AiError(
            "money", f"Đã tới trần {setup.monthly_usd:.0f} USD của tháng này nên không gọi AI"
        )
    use.way, use.model, use.effort, use.cost = step.card.way, model, step.effort, paid + most
    use.save(update_fields=["way", "model", "effort", "cost", "detour"])
    return most


def _listen(step, model, heard, keep, question):
    """Hỏi rồi ghi dần vào heard. keep() lưu phần đã có, trả về False khi anh đã bấm Dừng."""
    if step.card.address:
        question = question | {"address": step.card.address}
    if step.effort:
        question = question | {"effort": step.effort}
    pieces = client.ask(way=step.card.way, slot=step.key.slot, model=model, **question)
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


def _price(step, model, heard, most, problem):
    """Tiền của lượt vừa gọi. Hỏng giữa chừng thì hãng không báo số token, giữ mức tốn nhất."""
    if not most:
        return Decimal(0)
    if heard.tokens_in or heard.tokens_out:
        return prices.cost(step.card, model, heard.tokens_in, heard.tokens_out)
    # Hãng từ chối ngay thì không tính tiền.
    if isinstance(problem, AiError) and not heard.text:
        return most if problem.kind in ("down", "stopped") else Decimal(0)
    return most


def _try(setup, use, step, heard, keep, letters, question):
    """Một bước. Tiền cộng vào use.cost dù xong hay hỏng."""
    model = step.model
    if not model:
        list_models(step.card, step.key)
        model = step.card.used_model
    if not model:
        raise AiError("model", f"{step.card.label} không có model nào dùng được")
    paid, problem = use.cost, None
    most = _reserve(setup, use, step, model, letters, paid)
    try:
        _listen(step, model, heard, keep, question)
    except Exception as error:
        problem = error
        raise
    finally:
        use.cost = paid + _price(step, model, heard, most, problem)
    _wake(step.key, model)


def talk(setup, use, heard, keep, route, letters, **question):
    """Hỏi theo thứ tự trong route. Chỉ sang thẻ sau khi câu trả lời chưa có chữ nào."""
    if not setup.is_on:
        raise AiError("stopped", OFF)
    if not route.steps:
        raise AiError("auth", NOTHING)
    use.detour, first = "", None
    for step in route.steps:
        if first:
            failed, problem = first
            # Hết lượt ở key này thì thử key khác của cùng thẻ, không cần nói với người dùng.
            if step.card != failed.card:
                why = WHY.get(problem.kind, "bị lỗi")
                use.detour = f"Đang dùng {step.card.label} vì {failed.card.label} {why}"
        try:
            return _try(setup, use, step, heard, keep, letters, question)
        except AiError as problem:
            _rest(step.key, step.model or step.card.used_model, problem)
            may_switch = problem.kind in (*route.switches, "money")
            if heard.text or heard.calls or not may_switch:
                raise
            first = first or (step, problem)
    # Mọi thẻ đều hỏng: nói về thẻ được ưu tiên, đó là chỗ cần sửa.
    raise first[1]


def warn(setup, now):
    """Báo một lần mỗi tháng khi dùng tới 80% trần."""
    month = f"{timezone.localtime(now):%Y-%m}"
    spent = setup.spent()
    if setup.warned_month == month or not setup.is_near_limit(spent):
        return
    AiSettings.objects.update_or_create(pk=1, defaults={"warned_month": month})
    outbox.queue(
        "Trợ lý AI gần hết hạn mức tiền",
        f"Đã dùng {spent:.2f} trên {setup.monthly_usd:.0f} USD của tháng này. "
        "Tới trần thì EveSystem ngừng gọi các thẻ tính tiền, các chức năng khác vẫn chạy.",
    )


def said(problem):
    if not problem.until:
        return problem.text
    back = datetime.fromtimestamp(problem.until, timezone.get_current_timezone())
    return f"{problem.text}. Dùng lại được từ {back:%H:%M %d/%m/%Y}"
