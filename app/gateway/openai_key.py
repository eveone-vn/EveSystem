"""Hỏi OpenAI bằng API key, cách kết nối chính thức, tính tiền theo lượng dùng."""

import os

from . import responses
from .net import MOST_TOKENS, AiError

URL = os.environ.get("OPENAI_API_URL", "https://api.openai.com") + "/v1/responses"


def ask(key, question):
    if not key:
        raise AiError("auth", "Chưa nhập API key của OpenAI")
    try:
        yield from responses.stream(
            URL, {"Authorization": f"Bearer {key}"}, question, {"max_output_tokens": MOST_TOKENS}
        )
    except AiError as problem:
        if problem.kind == "auth":
            raise AiError("auth", "OpenAI không nhận API key này, nhập lại") from None
        raise
