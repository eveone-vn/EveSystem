"""Thẻ Claude Code: gửi câu hỏi sang container claude-code, xem claude_box.py.

Container đó tắt sẵn. Không bật thì thẻ báo chưa bật, các thẻ khác không ảnh hưởng.
"""

import os

from . import effort
from .hearing import Meter, count
from .net import AiError, call, lines, read_json

URL = os.environ.get("CLAUDE_CODE_URL", "http://claude-code:8093")
# Claude Code tự thử lại khi mạng chập chờn nên có lúc im lặng lâu hơn gọi thẳng.
QUIET = 240
OFF = (
    "Container Claude Code chưa chạy. Trên VM, thêm dòng COMPOSE_PROFILES=claude-code vào file "
    ".env rồi chạy docker compose up -d"
)


def _call(path, body, timeout):
    try:
        answer = call(f"{URL}/{path}", body=body, timeout=timeout)
    except AiError:
        raise AiError("down", OFF) from None
    if answer.status != 200:
        answer.close()
        raise AiError("refused", "Container Claude Code không nhận yêu cầu")
    return answer


def _check(value):
    error = value.get("error")
    if isinstance(error, dict):
        until = error.get("until")
        until = int(until) if isinstance(until, int | float) else None
        raise AiError(str(error.get("kind")), str(error.get("text"))[:300], until)
    return value


def command(name, **body):
    return _check(read_json(_call(name, body or {"x": 1}, 90)))


def is_there():
    try:
        call(f"{URL}/healthz", timeout=2).close()
    except AiError:
        return False
    return True


def ask(token, question):
    if not token:
        raise AiError("auth", "Chưa đăng nhập Claude Code")
    wanted = effort.claude(question["model"], question.get("effort"))
    body = {"token": token, "question": question | {"effort": wanted}}
    meter, usage = Meter(), None
    with _call("ask", body, QUIET) as answer:
        for piece in lines(answer):
            _check(piece)
            if "text" in piece:
                yield from meter.text(str(piece["text"]))
            elif isinstance(piece.get("call"), dict):
                wish = piece["call"]
                yield meter.call(wish.get("id"), wish.get("name"), wish.get("arguments"))
            elif isinstance(piece.get("done"), dict):
                done = piece["done"]
                usage = {"in": count(done.get("in")), "out": count(done.get("out")), "used": None}
    yield meter.finish(usage)
