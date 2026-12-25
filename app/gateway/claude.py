"""Hỏi Claude bằng API key của Anthropic, hoặc hỏi một cổng tương thích theo cùng khuôn.

Gói Claude Pro, Max không đi đường này: chỉ Claude Code được dùng gói đó, xem claude_box.py.
Cách ghép lượt hỏi, công cụ, ảnh lấy theo EveBrain (server/eve/providers/anthropic_api.py, MIT).
"""

import json
import os

from . import effort, errors
from .catalog import BY_ID
from .hearing import Meter, count
from .net import QUIET, AiError, call, events, read_json

URL = os.environ.get("CLAUDE_API_URL", "https://api.anthropic.com")
VERSION = "2026-10-21"


def _input(arguments):
    try:
        value = json.loads(arguments)
    except (ValueError, RecursionError):
        value = None
    return value if isinstance(value, dict) else {}


def _message(turn):
    if turn["role"] == "call":
        block = {"type": "tool_use", "id": turn["id"], "name": turn["name"]}
        return "assistant", [block | {"input": _input(turn["arguments"])}]
    if turn["role"] == "result":
        block = {"type": "tool_result", "tool_use_id": turn["id"], "content": turn["text"]}
        return "user", [block]
    content = [{"type": "text", "text": turn["text"]}]
    if "image" in turn:
        data = turn["image"].partition(",")[2]
        source = {"type": "base64", "media_type": "image/jpeg", "data": data}
        content.insert(0, {"type": "image", "source": source})
    return turn["role"], content


def body_of(question):
    level = question.get("effort")
    body = {
        "model": question["model"],
        # Gồm cả phần model tự suy nghĩ.
        "max_tokens": question.get("most") or effort.most_tokens(level),
        "system": question["rules"],
        "messages": [
            {"role": role, "content": content} for role, content in map(_message, question["turns"])
        ],
        "stream": True,
    }
    if wanted := effort.claude(question["model"], level):
        body["output_config"] = {"effort": wanted}
    if question["tools"]:
        body["tools"] = [
            {
                "name": tool["name"],
                "description": tool["description"],
                "input_schema": tool["parameters"],
            }
            for tool in question["tools"]
        ]
        body["tool_choice"] = {"type": "auto", "disable_parallel_tool_use": True}
    return body


def _tokens_in(usage):
    names = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
    return sum(count(usage.get(name)) for name in names)


def _dict(value, name):
    inner = value.get(name)
    return inner if isinstance(inner, dict) else {}


def _begin(way, key, path, address, body=None):
    """Cổng tương thích có nơi đòi key ở đầu này, có nơi ở đầu kia, nên gửi cả hai."""
    who = BY_ID[way].label
    if not key:
        raise AiError("auth", f"Chưa nhập API key của {who}")
    headers = {"x-api-key": key, "anthropic-version": VERSION}
    if address:
        headers["Authorization"] = f"Bearer {key}"
    if body is not None:
        headers["Accept"] = "text/event-stream"
    root = address.removesuffix("/v1") if address else URL
    answer = call(f"{root}/v1/{path}", headers, body, timeout=QUIET if body else 30)
    if answer.status == 401:
        raise AiError("auth", f"{who} không nhận API key này, nhập lại")
    if answer.status != 200:
        raise errors.of(answer, who)
    return answer


def models(way, key, address=None):
    rows = read_json(_begin(way, key, "models?limit=200", address)).get("data")
    rows = [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []
    return [(row["id"], None) for row in rows if isinstance(row.get("id"), str)]


def ask(way, key, question, address=None):
    who = BY_ID[way].label
    answer = _begin(way, key, "messages", address, body_of(question))
    meter, wanted, stop = Meter(), {}, None
    tokens_in = tokens_out = 0
    done = False
    with answer:
        for event in events(answer):
            kind, at = event.get("type"), event.get("index")
            if kind == "message_start":
                tokens_in = _tokens_in(_dict(_dict(event, "message"), "usage"))
            elif kind == "content_block_start":
                block = _dict(event, "content_block")
                if block.get("type") == "tool_use":
                    wanted[at] = {"id": block.get("id"), "name": block.get("name"), "raw": ""}
            elif kind == "content_block_delta":
                delta = _dict(event, "delta")
                if delta.get("type") == "text_delta":
                    yield from meter.text(str(delta.get("text") or ""))
                elif delta.get("type") == "input_json_delta" and at in wanted:
                    wanted[at]["raw"] += str(delta.get("partial_json") or "")
            elif kind == "message_delta":
                stop = _dict(event, "delta").get("stop_reason") or stop
                tokens_out = count(_dict(event, "usage").get("output_tokens")) or tokens_out
            elif kind == "error":
                raise errors.told(event, who)
            elif kind == "message_stop":
                done = True
                break
    if stop == "refusal":
        raise AiError("refused", f"{who} từ chối trả lời nội dung này")
    if stop == "max_tokens" and wanted:
        # Tham số bị cắt giữa chừng vẫn có thể đọc được thành một giá trị sai.
        raise AiError("refused", "Câu trả lời dài quá mức cho phép nên bị cắt giữa chừng")
    for item in wanted.values():
        yield meter.call(item["id"], item["name"], item["raw"] or "{}")
    yield meter.finish({"in": tokens_in, "out": tokens_out, "used": None} if done else None)
