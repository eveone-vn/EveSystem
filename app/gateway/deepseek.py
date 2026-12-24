"""Hỏi DeepSeek bằng API key, tính tiền theo lượng dùng. Máy chủ của hãng đặt tại Trung Quốc.

Cách ghép lượt hỏi, công cụ lấy theo EveBrain (server/eve/providers/openai_compat.py, MIT).
"""

import os

from . import errors
from .hearing import Meter, count
from .net import MOST_TOKENS, QUIET, AiError, call, events

URL = os.environ.get("DEEPSEEK_API_URL", "https://api.deepseek.com") + "/chat/completions"
WHO = "DeepSeek"


def _messages(question):
    messages = [{"role": "system", "content": question["rules"]}]
    for turn in question["turns"]:
        if turn["role"] == "call":
            function = {"name": turn["name"], "arguments": turn["arguments"]}
            wanted = {"id": turn["id"], "type": "function", "function": function}
            # Lời AI nói trước khi xin công cụ phải nằm chung một lượt với công cụ đó.
            last = messages[-1]
            if last["role"] == "assistant" and "tool_calls" not in last:
                last["tool_calls"] = [wanted]
            else:
                messages.append({"role": "assistant", "content": "", "tool_calls": [wanted]})
        elif turn["role"] == "result":
            messages.append({"role": "tool", "tool_call_id": turn["id"], "content": turn["text"]})
        elif "image" in turn:
            image = {"type": "image_url", "image_url": {"url": turn["image"]}}
            content = [{"type": "text", "text": turn["text"]}, image]
            messages.append({"role": "user", "content": content})
        else:
            messages.append({"role": turn["role"], "content": turn["text"]})
    return messages


def functions(tools):
    """Danh sách công cụ theo khuôn chung của DeepSeek, Ollama."""
    return [{"type": "function", "function": tool} for tool in tools]


def body_of(question):
    body = {
        "model": question["model"],
        "messages": _messages(question),
        "stream": True,
        "stream_options": {"include_usage": True},
        "max_tokens": MOST_TOKENS,
        # Bật suy nghĩ thì hãng đòi gửi lại phần suy nghĩ ở mỗi lượt công cụ, EveSystem không giữ.
        "thinking": {"type": "disabled"},
    }
    if question["tools"]:
        body["tools"] = functions(question["tools"])
    return body


def _rows(value):
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def ask(key, question):
    if not key:
        raise AiError("auth", "Chưa nhập API key của DeepSeek")
    headers = {"Authorization": f"Bearer {key}", "Accept": "text/event-stream"}
    answer = call(URL, headers, body_of(question), timeout=QUIET)
    if answer.status == 401:
        raise AiError("auth", "DeepSeek không nhận API key này, nhập lại")
    if answer.status != 200:
        raise errors.of(answer, WHO)
    meter, wanted, usage, stop = Meter(), {}, None, None
    with answer:
        for event in events(answer):
            if event.get("error"):
                raise errors.told(event, WHO)
            if isinstance(event.get("usage"), dict):
                raw = event["usage"]
                usage = {
                    "in": count(raw.get("prompt_tokens")),
                    "out": count(raw.get("completion_tokens")),
                    "used": None,
                }
            for choice in _rows(event.get("choices")):
                delta = choice.get("delta") if isinstance(choice.get("delta"), dict) else {}
                yield from meter.text(str(delta.get("content") or ""))
                for part in _rows(delta.get("tool_calls")):
                    item = wanted.setdefault(
                        part.get("index", 0), {"id": "", "name": "", "raw": ""}
                    )
                    function = part.get("function")
                    function = function if isinstance(function, dict) else {}
                    item["id"] = part.get("id") or item["id"]
                    item["name"] = function.get("name") or item["name"]
                    item["raw"] += str(function.get("arguments") or "")
                stop = choice.get("finish_reason") or stop
    if stop == "length" and wanted:
        raise AiError("refused", "Câu trả lời dài quá mức cho phép nên bị cắt giữa chừng")
    for item in wanted.values():
        yield meter.call(item["id"], item["name"], item["raw"] or "{}")
    yield meter.finish(usage if stop else None)
