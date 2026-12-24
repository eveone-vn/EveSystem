"""Kiểu gọi Responses của OpenAI, dùng chung cho gói ChatGPT, API key của OpenAI."""

import re

from . import errors
from .hearing import Meter, count
from .net import QUIET, call, events

# Dấu riêng của OpenAI quanh phần trích dẫn, không hiện ra.
MARKS = re.compile("\ue200[^\ue201]{0,200}\ue201|[\ue200-\ue2ff]")
WHO = "OpenAI"


def _item(turn):
    """Một lượt theo khuôn của OpenAI."""
    if turn["role"] == "call":
        return {
            "type": "function_call",
            "call_id": turn["id"],
            "name": turn["name"],
            "arguments": turn["arguments"],
        }
    if turn["role"] == "result":
        return {"type": "function_call_output", "call_id": turn["id"], "output": turn["text"]}
    kind = "output_text" if turn["role"] == "assistant" else "input_text"
    content = [{"type": kind, "text": turn["text"]}]
    if "image" in turn:
        content.append({"type": "input_image", "image_url": turn["image"]})
    return {"type": "message", "role": turn["role"], "content": content}


def body_of(question):
    body = {
        "model": question["model"],
        "instructions": question["rules"],
        "input": [_item(turn) for turn in question["turns"]],
        "stream": True,
        # Không nhờ OpenAI giữ lại nội dung.
        "store": False,
    }
    if question["tools"]:
        body["tools"] = [
            {"type": "function", "strict": False, **tool} for tool in question["tools"]
        ]
        body["tool_choice"] = "auto"
        body["parallel_tool_calls"] = False
    return body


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
    """Trả lần lượt {"text"}, {"call"} rồi một {"done"}. Mã 401 thì báo lỗi trước khi có chữ nào.

    limits: các trường thêm vào nội dung gửi.
    """
    headers = headers | {"Accept": "text/event-stream"}
    answer = call(url, headers, body_of(question) | (limits or {}), timeout=QUIET)
    if answer.status != 200:
        raise errors.of(answer, WHO)
    meter, usage = Meter(), None
    used = quota(answer.headers)
    with answer:
        for event in events(answer):
            kind = event.get("type")
            if kind == "response.output_text.delta":
                yield from meter.text(MARKS.sub("", str(event.get("delta") or "")))
            elif kind == "response.output_item.done":
                item = event.get("item")
                if isinstance(item, dict) and item.get("type") == "function_call":
                    yield meter.call(item.get("call_id"), item.get("name"), item.get("arguments"))
            elif kind in ("response.completed", "response.incomplete"):
                raw = (event.get("response") or {}).get("usage") or {}
                usage = {
                    "in": count(raw.get("input_tokens")),
                    "out": count(raw.get("output_tokens")),
                    "used": used,
                }
                break
            elif kind in ("response.failed", "response.error", "error"):
                inner = event.get("response")
                inner = inner if isinstance(inner, dict) and inner.get("error") else event
                if not inner.get("error"):
                    inner = {"error": event}
                raise errors.told(inner, WHO)
    yield meter.finish(usage)
