"""Gợi ý câu tiếp theo: model nhẹ đoán một câu, hiện mờ trong ô nhập, bấm Tab để dùng.

Không bao giờ tự gửi. Chỉ chạy khi người hỏi bật ở nút dấu cộng.
"""

import logging

from django.utils import timezone

from assistant import calling
from assistant.models import AiSettings
from gateway.net import AiError

from .models import Hint, Turn
from .prompts import letters

log = logging.getLogger("eve.tro-ly")
State = Turn.State
LONGEST = 160
MOST_READ = 3000
RULES = (
    "Bạn đoán câu mà người dùng, một quản trị viên IT, có thể hỏi hoặc nhờ tiếp theo sau câu trả "
    "lời dưới đây. Viết đúng một câu tiếng Việt, dưới 20 từ, theo lời của người dùng. Chỉ viết câu "
    "đó, không giải thích, không đặt trong dấu ngoặc. Không có gì đáng hỏi thì viết KHONG."
)


def plan(turn):
    Hint.objects.get_or_create(turn=turn)


def recover():
    Hint.objects.filter(state=State.RUNNING).update(state=State.FAILED, done_at=timezone.now())


def _route(setup, chat):
    if chat.way:
        # Cuộc chọn model trong mạng nội bộ thì gợi ý cũng không được đi ra ngoài.
        return calling.for_chat(chat.way, chat.model, "off")
    return calling.for_background(setup, "light")


def _clean(text):
    line = " ".join(text.split()).strip("\"'“”`* ")
    return "" if line.rstrip(".") == "KHONG" or len(line) > LONGEST else line


def _guess(hint):
    setup, turn = AiSettings.load(), hint.turn
    asked = f"Người dùng hỏi:\n{turn.masked[:MOST_READ]}\n\nTrả lời:\n{turn.answer[:MOST_READ]}"
    question = {"rules": RULES, "tools": [], "turns": [{"role": "user", "text": asked}]}
    heard = calling.Heard()

    def keep():
        return Hint.objects.filter(pk=hint.pk, state=State.RUNNING).exists()

    try:
        route = _route(setup, turn.chat)
        calling.talk(setup, hint, heard, keep, route, letters(question), **question)
    finally:
        hint.tokens_in, hint.tokens_out = heard.tokens_in, heard.tokens_out
    return _clean(heard.text)


def tick():
    """Mỗi nhịp một gợi ý, để câu hỏi mới không phải chờ."""
    hint = Hint.objects.filter(state=State.WAITING).select_related("turn__chat").first()
    if hint is None:
        return
    hint.state, hint.started_at = State.RUNNING, timezone.now()
    hint.save()
    try:
        # Đã hỏi câu khác rồi thì gợi ý này không còn dùng nữa.
        newer = hint.turn.chat.turns.filter(pk__gt=hint.turn_id).exists()
        hint.text = "" if newer else _guess(hint)
        hint.state = State.DONE
    except (AiError, calling.Stopped) as problem:
        hint.state, hint.error = State.FAILED, str(problem)[:300]
    except Exception:
        log.exception("Không đoán được câu tiếp theo của %s", hint.turn_id)
        hint.state = State.FAILED
    hint.done_at = timezone.now()
    hint.save()
