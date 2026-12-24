"""Đổi lỗi của hãng AI thành câu ngắn cho anh đọc.

Không trả nguyên văn vì có thể chứa lại câu hỏi.
"""

import time

from .net import AiError, read_json

NOT_THIS_MODEL = (
    "model_not_found",
    "model_not_in_accessible_catalog",
    "model is not supported",
)
LIMIT = ("usage_limit", "rate_limit", "insufficient_quota", "usage limit", "rate limit")
# Hết tiền trong tài khoản, mỗi hãng nói một kiểu.
NO_MONEY = ("insufficient_quota", "credit balance", "billing_error", "insufficient balance")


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


def _failure(who, status, words, error, headers):
    until = _until(error, headers, time.time())
    if status == 402 or any(word in words.lower() for word in NO_MONEY):
        return AiError("limit", f"Tài khoản API của {who} đã hết tiền hoặc hết hạn mức")
    if status == 429 or any(word in words.lower() for word in LIMIT):
        return AiError("limit", "Đã hết hạn mức sử dụng", until)
    if any(word in words for word in NOT_THIS_MODEL) or status == 404:
        return AiError("model", "Tài khoản này không dùng được model đang chọn")
    if status == 401:
        return AiError("auth", f"{who} không nhận mã đăng nhập, kết nối lại")
    if status == 403:
        return AiError("refused", f"{who} từ chối yêu cầu từ EveSystem")
    if status and status >= 500:
        return AiError("down", f"{who} đang lỗi, mã {status}")
    return AiError("refused", f"{who} không nhận yêu cầu{f', mã {status}' if status else ''}")


def told(value, who):
    """Lỗi hãng báo giữa lúc đang trả lời."""
    words, error = _error_words(value)
    return _failure(who, 0, words, error, {})


def of(answer, who):
    """Lỗi hãng báo ngay, qua mã HTTP."""
    words, error = _error_words(read_json(answer))
    return _failure(who, answer.status, words, error, answer.headers)
