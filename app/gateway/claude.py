"""Hỏi Claude bằng API key của Anthropic, tính tiền theo lượng dùng.

Không có cách dùng gói Claude Pro, Max: Anthropic không cho phần mềm khác đăng nhập bằng gói đó.
Cách ghép lượt hỏi, công cụ, ảnh lấy theo EveBrain (server/eve/providers/anthropic_api.py, MIT).
"""

import json
import os

from . import errors
from .hearing import Meter, count
from .net import MOST_TOKENS, QUIET, AiError, call, events

URL = os.environ.get("CLAUDE_API_URL", "https://api.anthropic.com") + "/v1/messages"
VERSION = "2026-10-21"
WHO = "Claude"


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
    body = {
        "model": question["model"],
        # Gồm cả phần model tự suy nghĩ.
        "max_tokens": MOST_TOKENS,
        "system": question["rules"],
        "messages": [
            {"role": role, "content": content} for role, content in map(_message, question["turns"])
        ],
        "stream": True,
    }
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


def ask(key, question):
    if not key:
        raise AiError("auth", "Chưa nhập API key của Claude")
    headers = {
        "x-api-key": key,
        "anthropic-version": VERSION,
        "Accept": "text/event-stream",
    }
    answer = call(URL, headers, body_of(question), timeout=QUIET)
    if answer.status == 401:
        raise AiError("auth", "Claude không nhận API key này, nhập lại")
    if answer.status != 200:
        raise errors.of(answer, WHO)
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
                raise errors.told(event, WHO)
            elif kind == "message_stop":
                done = True
                break
    if stop == "refusal":
        raise AiError("refused", "Claude từ chối trả lời nội dung này")
    if stop == "max_tokens" and wanted:
        # Tham số bị cắt giữa chừng vẫn có thể đọc được thành một giá trị sai.
        raise AiError("refused", "Câu trả lời dài quá mức cho phép nên bị cắt giữa chừng")
    for item in wanted.values():
        yield meter.call(item["id"], item["name"], item["raw"] or "{}")
    yield meter.finish({"in": tokens_in, "out": tokens_out, "used": None} if done else None)
