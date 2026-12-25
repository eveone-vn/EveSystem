"""Mức suy nghĩ: sáu mức chung, đổi sang trường riêng của từng hãng.

Bảng đổi lấy theo EveBrain (server/eve/providers/effort.py, MIT). Model không nhận mức nào thì
không gửi trường đó, để model tự dùng mức mặc định.
"""

import re

from .net import MOST_TOKENS

LEVELS = ("off", "low", "medium", "high", "xhigh", "ultra")
NAMES = {
    "off": "Tắt",
    "low": "Nhẹ",
    "medium": "Vừa",
    "high": "Cao",
    "xhigh": "Rất cao",
    "ultra": "Tối đa",
}
CLAUDE_MODEL = re.compile(r"claude-(?:fable|mythos|opus|sonnet|haiku)-5(?:\b|[-.])")
OPENAI_MODEL = re.compile(r"(?:^|/)(?:o[134]|gpt-[5-9])(?:\b|[-.])")
_CLAUDE = dict(zip(LEVELS, ("low", "low", "medium", "high", "xhigh", "max"), strict=True))
_API = dict(zip(LEVELS[1:], ("low", "medium", "high", "high", "high"), strict=True))
_DEEPSEEK = dict(zip(LEVELS[1:], ("low", "high", "high", "max", "max"), strict=True))
_THINKERS = ("qwen3", "deepseek-r1", "deepseek-v3.1", "gpt-oss", "magistral", "thinking")


def most_tokens(level):
    """Trần chữ ra gồm cả phần suy nghĩ, nên nghĩ kỹ hơn thì trần phải cao hơn."""
    return MOST_TOKENS * {"high": 2, "xhigh": 3, "ultra": 4}.get(level, 1)


def claude(model, level):
    """Claude mới không tắt hẳn được suy nghĩ, Tắt là mức nhẹ nhất."""
    return _CLAUDE.get(level) if CLAUDE_MODEL.search(model) else None


def openai(model, level):
    return _API.get(level) if OPENAI_MODEL.search(model) else None


def chatgpt(model, level):
    return _API.get(level)


def _openrouter(model, level):
    return {"reasoning": {"effort": _API[level]}} if level in _API else {}


def _groq(model, level):
    if "qwen3" in model and level:
        return {"reasoning_effort": "default" if level in _API else "none"}
    if "gpt-oss" in model and level in _API:
        return {"reasoning_effort": _API[level]}
    return {}


def _gemini(model, level):
    return {"reasoning_effort": _API[level]} if level in _API else {}


def _deepseek(model, level):
    if level not in _DEEPSEEK:
        return {"thinking": {"type": "disabled"}}
    return {"thinking": {"type": "enabled"}, "reasoning_effort": _DEEPSEEK[level]}


_FIELDS = {
    "openrouter": _openrouter,
    "groq": _groq,
    "gemini": _gemini,
    "deepseek": _deepseek,
}


def fields(way, model, level):
    """Trường thêm vào yêu cầu kiểu Chat Completions."""
    return _FIELDS[way](model.lower(), level) if way in _FIELDS else {}


def ollama(model, level):
    """Mặc định không suy nghĩ: máy trong nhà thường không có card đồ hoạ mạnh."""
    if not level or not any(name in model.lower() for name in _THINKERS):
        return False
    if "gpt-oss" in model.lower():
        return _API.get(level, "low")
    return level in _API
