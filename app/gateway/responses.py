"""Kiểu gọi Responses của OpenAI, dùng chung cho gói ChatGPT, API key của OpenAI."""

import re
import time

from .net import QUIET, AiError, call, events, read_json

# Dấu riêng của OpenAI quanh phần trích dẫn, không hiện ra.
MARKS = re.compile("\ue200[^\ue201]{0,200}\ue201|[\ue200-\ue2ff]")
NOT_THIS_MODEL = ("model_not_found", "model_not_in_accessible_catalog", "model is not supported")
LIMIT = ("usage_limit", "rate_limit", "insufficient_quota", "usage limit", "rate limit")
LONGEST_ANSWER = 60_000


def _error_words(value):
    error = value.get("error") or value.get("detail") or {}
    if isinstance(error, dict):
        return " ".join(str(error.get(name) or "") for name in ("type", "code", "message")), error
    return str(error), {}


def _until(error, headers, now):
    """Giờ dùng lại được nếu hãng có nói."""
    for value, start in (
        (error.get("resets_at"), 0),
        (error.get("resets_in_seconds"), now),
        (headers.get("Retry-After"), now),
    ):
        try:
            until = start + float(value)
        except (TypeError, ValueError):
            continue
        if now < until < now + 40 * 86400:
            return int(until)
    return None


def _failure(status, words, error, headers):
    until = _until(error, headers, time.time())
    if status == 429 or any(word in words.lower() for word in LIMIT):
        if "insufficient_quota" in words:
            return AiError("limit", "Tài khoản API đã hết tiền hoặc hết hạn mức")
        return AiError("limit", "Đã hết hạn mức sử dụng", until)
    if any(word in words for word in NOT_THIS_MODEL) or status == 404:
        return AiError("model", "Tài khoản này không dùng được model đang chọn")
    if status == 401:
        return AiError("auth", "OpenAI không nhận mã đăng nhập, kết nối lại")
    if status == 403:
        return AiError("refused", "OpenAI từ chối yêu cầu từ EveSystem")
    if status and status >= 500:
        return AiError("down", f"OpenAI đang lỗi, mã {status}")
    return AiError("refused", f"OpenAI không nhận yêu cầu{f', mã {status}' if status else ''}")


def failure(answer):
    words, error = _error_words(read_json(answer))
    return _failure(answer.status, words, error, answer.headers)


def body_of(question):
    items = [
        {
            "type": "message",
            "role": turn["role"],
            "content": [
                {
                    "type": "output_text" if turn["role"] == "assistant" else "input_text",
                    "text": turn["text"],
                }
            ],
        }
        for turn in question["turns"]
    ]
    return {
        "model": question["model"],
        "instructions": question["rules"],
        "input": items,
        "stream": True,
        # Không nhờ OpenAI giữ lại nội dung.
        "store": False,
    }


def _count(value):
    return value if isinstance(value, int) and 0 <= value < 10**9 else 0


def quota(headers):
    """Phần trăm hạn mức đã dùng, lấy cửa sổ sát trần nhất. Không thấy thì None."""
    used = []
    for window in ("primary", "secondary"):
        try:
            used.append(float(headers.get(f"x-codex-{window}-used-percent")))
        except (TypeError, ValueError):
            continue
    used = [value for value in used if 0 <= value <= 100]
    return round(max(used)) if used else None


def stream(url, headers, question, limits=None):
    """Trả lần lượt {"text"} rồi một {"done"}. Mã 401 thì báo lỗi trước khi có chữ nào.

    limits: các trường thêm vào nội dung gửi.
    """
    headers = headers | {"Accept": "text/event-stream"}
    answer = call(url, headers, body_of(question) | (limits or {}), timeout=QUIET)
    if answer.status != 200:
        raise failure(answer)
    size, usage = 0, None
    used = quota(answer.headers)
    with answer:
        for event in events(answer):
            kind = event.get("type")
            if kind == "response.output_text.delta":
                text = MARKS.sub("", str(event.get("delta") or ""))
                size += len(text)
                if size > LONGEST_ANSWER:
                    raise AiError("refused", "Câu trả lời dài bất thường, đã dừng")
                if text:
                    yield {"text": text}
            elif kind in ("response.completed", "response.incomplete"):
                raw = (event.get("response") or {}).get("usage") or {}
                usage = {
                    "in": _count(raw.get("input_tokens")),
                    "out": _count(raw.get("output_tokens")),
                    "used": used,
                }
                break
            elif kind in ("response.failed", "response.error", "error"):
                inner = event.get("response")
                inner = inner if isinstance(inner, dict) and inner.get("error") else event
                if not inner.get("error"):
                    inner = {"error": event}
                words, error = _error_words(inner)
                raise _failure(0, words, error, {})
    if usage is None:
        raise AiError("down", "AI dừng giữa chừng")
    if not size:
        raise AiError("refused", "AI không trả lời")
    yield {"done": usage}
