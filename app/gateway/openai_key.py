"""Hỏi OpenAI bằng API key, cách kết nối chính thức, tính tiền theo lượng dùng."""

import os
import re

from . import effort, errors, responses
from .net import AiError, call, read_json

URL = os.environ.get("OPENAI_API_URL", "https://api.openai.com") + "/v1"
WRONG = "OpenAI không nhận API key này, nhập lại"
# Danh sách của OpenAI có cả model vẽ, model giọng nói, model nhúng.
CHAT = re.compile(
    r"(?:gpt-[4-9]|o[134])(?!.*(?:audio|image|realtime|transcribe|tts|search|instruct))"
)


def _headers(key):
    if not key:
        raise AiError("auth", "Chưa nhập API key của OpenAI")
    return {"Authorization": f"Bearer {key}"}


def models(key):
    answer = call(f"{URL}/models", _headers(key))
    if answer.status == 401:
        raise AiError("auth", WRONG)
    if answer.status != 200:
        raise errors.of(answer, responses.WHO)
    rows = read_json(answer).get("data")
    rows = [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []
    names = {row["id"] for row in rows if isinstance(row.get("id"), str)}
    return [(name, None) for name in sorted(names) if CHAT.match(name)]


def ask(key, question):
    level = question.get("effort")
    more = {"max_output_tokens": question.get("most") or effort.most_tokens(level)}
    if wanted := effort.openai(question["model"], level):
        more["reasoning"] = {"effort": wanted}
    try:
        yield from responses.stream(f"{URL}/responses", _headers(key), question, more)
    except AiError as problem:
        if problem.kind == "auth":
            raise AiError("auth", WRONG) from None
        raise
