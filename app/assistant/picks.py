"""Tự chọn model việc nền: hỏi chính MAIN trong danh sách model của hãng đó.

Cách hỏi, cách đọc câu trả lời lấy theo EveBrain (server/eve/providers/service.py, MIT). Câu hỏi
đi qua hàng đợi như mọi câu khác nên vẫn chịu trần tiền, nút Tắt AI, có trong lịch sử.
"""

import hashlib
import json
import time

from django.utils import timezone

from gateway.net import AiError

from . import calling
from .models import AiCard, AiSettings, Ask, Job, State

RECHECK = 24 * 3600
RETRY = 3600
# Hãng có hàng trăm model thì không hỏi, dùng model của MAIN.
MOST_MODELS = 60

PROMPT = """These are the models the provider "{label}" lists for this account.
The main chat model is: {main}

1. Put the chat models in order from lightest to heaviest, ending with the main chat model. \
Leave out anything heavier than the main model, anything that is not for chat (images, audio, \
embeddings, moderation) and anything you cannot place.
2. "light": the lightest model that still follows instructions and returns short JSON reliably.
3. "mid": a model cheaper than the main chat model when the list has one, reliable enough to \
explain a server log or draft a short script.
Copy ids exactly as listed. Judge by what you know for certain; do not guess from how a name \
sounds. When unsure, answer null: no pick is better than a wrong one.

Models:
{models}

Answer with one JSON object only: {{"ladder": ["<lightest>", "...", "<main>"], \
"light": "<id or null>", "mid": "<id or null>"}}"""


def signature(names):
    return hashlib.sha256(json.dumps(sorted(names)).encode()).hexdigest()[:16]


def read(value, names):
    """{light, mid, ladder}. Tên hãng không có trong danh sách thì bỏ, không đoán lại."""

    def known(name):
        name = name.strip() if isinstance(name, str) else ""
        return name if name in names else ""

    light, mid = known(value.get("light")), known(value.get("mid"))
    raw = value.get("ladder")
    ladder = [known(name) for name in raw] if isinstance(raw, list) else []
    ladder = list(dict.fromkeys(name for name in ladder if name))
    if ladder:
        light = light if light in ladder else ladder[0]
        mid = mid if mid in ladder else ladder[len(ladder) // 2]
        if ladder.index(light) > ladder.index(mid):
            light = mid
    else:
        ladder = list(dict.fromkeys(name for name in (light, mid) if name))
    return {"light": light, "mid": mid, "ladder": ladder}


def save(way, **picks):
    setup = AiSettings.load()
    AiSettings.objects.filter(pk=setup.pk).update(picks=setup.picks | {way: picks})


def forget():
    """Nút Chọn lại: lượt kế tiếp của bộ trợ lý sẽ hỏi MAIN."""
    AiSettings.objects.filter(pk=1).update(picks={})


def _is_due(picks, now):
    if not picks.get("sig"):
        return now >= picks.get("retry", 0)
    return now - picks.get("checked", 0) >= RECHECK


def refresh(now=None):
    """Bộ trợ lý gọi đều. Mỗi ngày xem lại danh sách một lần, đổi thì hỏi MAIN chọn lại."""
    now, setup = now or time.time(), AiSettings.load()
    if not (setup.pk and setup.is_on and setup.bg_auto):
        return
    main = next(iter(AiCard.connected()), None)
    if not main or not _is_due(old := setup.picks.get(main.way) or {}, now):
        return
    key = next(key for key in main.keys.all() if key.is_on)
    try:
        calling.list_models(main, key)
    except AiError:
        return save(main.way, **old | {"sig": "", "retry": now + RETRY})
    names = main.model_names
    sig = signature(names)
    if old.get("sig") == sig:
        return save(main.way, **old | {"checked": now})
    # Ghi trước để không hỏi hai lần trong lúc chờ. Không hỏi được thì dùng model của MAIN.
    save(main.way, sig=sig, checked=now)
    if 1 < len(names) <= MOST_MODELS:
        ask(main, names)


def ask(card, names):
    text = PROMPT.format(
        label=card.label, main=card.used_model, models="\n".join(f"- {name}" for name in names)
    )
    Ask.objects.create(
        job=Job.PICK,
        title=f"Chọn model việc nền của {card.label}",
        question=text,
        masked_question=text,
        rules="Answer with one JSON object only.",
        origin_id=card.way,
        state=State.WAITING,
        sent_at=timezone.now(),
    )


def take(ask):
    """Ghi lại lựa chọn sau khi MAIN trả lời. Hỏng thì một giờ sau thử lại."""
    way = ask.origin_id
    if ask.state == State.DONE:
        old = AiSettings.load().picks.get(way) or {}
        save(way, **ask.result, sig=old.get("sig", ""), checked=time.time())
    else:
        save(way, sig="", retry=time.time() + RETRY)
