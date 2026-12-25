"""Kiểu gọi Chat Completions, dùng chung cho mọi hãng theo khuôn này, cho cổng tương thích OpenAI.

Cách ghép lượt hỏi, công cụ lấy theo EveBrain (server/eve/providers/openai_compat.py, MIT).
"""

import os

from . import effort, errors
from .catalog import BY_ID
from .hearing import Meter, count
from .net import QUIET, AiError, call, events, read_json

# Biến môi trường chỉ dùng khi chạy thử với máy chủ giả.
URLS = {
    "deepseek": os.environ.get("DEEPSEEK_API_URL", "https://api.deepseek.com"),
    "openrouter": "https://openrouter.ai/api/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "groq": "https://api.groq.com/openai/v1",
    "ollama_cloud": "https://ollama.com/v1",
    "muse": "https://api.meta.ai/v1",
}
# Gemini 3 từ chối lượt gọi công cụ thiếu dấu này. EveSystem không giữ dấu thật nên gửi giá trị
# Google cho phép dùng thay.
NO_SIGNATURE = {"google": {"thought_signature": "skip_thought_signature_validator"}}


def _messages(question, way):
    messages = [{"role": "system", "content": question["rules"]}]
    for turn in question["turns"]:
        if turn["role"] == "call":
            function = {"name": turn["name"], "arguments": turn["arguments"]}
            wanted = {"id": turn["id"], "type": "function", "function": function}
            if way == "gemini":
                wanted["extra_content"] = NO_SIGNATURE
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
    """Danh sách công cụ theo khuôn Chat Completions, Ollama cũng dùng khuôn này."""
    return [{"type": "function", "function": tool} for tool in tools]


def body_of(way, question):
    level = question.get("effort")
    if way == "deepseek" and any(turn["role"] == "call" for turn in question["turns"]):
        # Đang suy nghĩ thì hãng đòi gửi lại phần suy nghĩ ở mỗi lượt công cụ, EveSystem không giữ.
        level = None
    body = {
        "model": question["model"],
        "messages": _messages(question, way),
        "stream": True,
        "stream_options": {"include_usage": True},
        "max_tokens": question.get("most") or effort.most_tokens(level),
    }
    if question["tools"]:
        body["tools"] = functions(question["tools"])
    return body | effort.fields(way, question["model"], level)


def _rows(value):
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def _begin(way, key, path, address, body=None):
    who = BY_ID[way].label
    if not key and not BY_ID[way].key_optional:
        raise AiError("auth", f"Chưa nhập API key của {who}")
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    if body is not None:
        headers["Accept"] = "text/event-stream"
    url = (URLS.get(way) or address) + path
    answer = call(url, headers, body, timeout=QUIET if body else 30)
    if answer.status in (401, 403) and way != "deepseek" or answer.status == 401:
        raise AiError("auth", f"{who} không nhận API key này, nhập lại")
    if answer.status != 200:
        raise errors.of(answer, who)
    return answer


def _price(row):
    """OpenRouter ghi sẵn giá từng model, tính USD cho một token."""
    prices = row.get("pricing")
    try:
        pair = [float(prices["prompt"]) * 1e6, float(prices["completion"]) * 1e6]
    except (KeyError, TypeError, ValueError):
        return None
    return pair if all(0 <= value < 10_000 for value in pair) else None


def models(way, key, address=None):
    """[(tên, giá hoặc None)]. Bỏ các model không trả lời bằng chữ."""
    rows = _rows(read_json(_begin(way, key, "/models", address)).get("data"))
    found = {}
    for row in rows:
        name = row.get("id")
        if isinstance(name, str):
            found.setdefault(name.removeprefix("models/"), _price(row))
    return sorted(found.items())


def ask(way, key, question, address=None):
    who = BY_ID[way].label
    answer = _begin(way, key, "/chat/completions", address, body_of(way, question))
    meter, wanted, usage, stop = Meter(), {}, None, None
    with answer:
        for event in events(answer):
            if event.get("error"):
                raise errors.told(event, who)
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
