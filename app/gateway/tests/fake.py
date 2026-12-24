"""Máy chủ giả của các hãng AI, dùng cho bài thử. Mỗi địa chỉ trả lần lượt các câu đã xếp sẵn."""

import base64
import io
import json
from collections import defaultdict
from urllib.parse import parse_qs


def jwt(**claims):
    part = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    return f"x.{part}.x"


class Answer(io.BytesIO):
    def __init__(self, status, body, headers=None):
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
        super().__init__(raw)
        self.status, self.headers = status, headers or {}


def said(*texts, tokens=(100, 20), end="response.completed", calls=()):
    """calls: các công cụ AI xin dùng, dạng [(tên, tham số), ...]."""
    rows = [{"type": "response.output_text.delta", "delta": text} for text in texts]
    for number, (name, arguments) in enumerate(calls, 1):
        if not isinstance(arguments, str):
            arguments = json.dumps(arguments, ensure_ascii=False)
        item = {"type": "function_call", "call_id": f"goi-{number}", "name": name}
        rows.append({"type": "response.output_item.done", "item": item | {"arguments": arguments}})
    usage = {"input_tokens": tokens[0], "output_tokens": tokens[1]}
    rows.append({"type": end, "response": {"usage": usage}})
    return b"".join(b"data: " + json.dumps(row).encode() + b"\n\n" for row in rows)


def _events(rows):
    return b"".join(b"data: " + json.dumps(row).encode() + b"\n\n" for row in rows)


def claude_said(*texts, tokens=(100, 20), stop="end_turn", calls=()):
    rows = [{"type": "message_start", "message": {"usage": {"input_tokens": tokens[0]}}}]
    for text in texts:
        delta = {"type": "text_delta", "text": text}
        rows.append({"type": "content_block_delta", "index": 0, "delta": delta})
    for at, (name, arguments) in enumerate(calls, 1):
        block = {"type": "tool_use", "id": f"toolu_{at}", "name": name, "input": {}}
        rows.append({"type": "content_block_start", "index": at, "content_block": block})
        raw = json.dumps(arguments, ensure_ascii=False)
        for part in (raw[:4], raw[4:]):
            delta = {"type": "input_json_delta", "partial_json": part}
            rows.append({"type": "content_block_delta", "index": at, "delta": delta})
    usage = {"output_tokens": tokens[1]}
    rows.append({"type": "message_delta", "delta": {"stop_reason": stop}, "usage": usage})
    return _events([*rows, {"type": "message_stop"}])


def deepseek_said(*texts, tokens=(100, 20), stop="stop", calls=()):
    deltas = [{"content": text} for text in texts]
    for at, (name, arguments) in enumerate(calls):
        raw = json.dumps(arguments, ensure_ascii=False)
        function = {"name": name, "arguments": raw[:4]}
        deltas.append({"tool_calls": [{"index": at, "id": f"call_{at}", "function": function}]})
        deltas.append({"tool_calls": [{"index": at, "function": {"arguments": raw[4:]}}]})
    rows = [{"choices": [{"delta": delta, "finish_reason": None}]} for delta in deltas]
    rows.append({"choices": [{"delta": {}, "finish_reason": stop}]})
    usage = {"prompt_tokens": tokens[0], "completion_tokens": tokens[1]}
    return _events([*rows, {"choices": [], "usage": usage}]) + b"data: [DONE]\n\n"


def ollama_said(*texts, tokens=(100, 20), calls=()):
    rows = [{"message": {"role": "assistant", "content": text}} for text in texts]
    for name, arguments in calls:
        function = {"name": name, "arguments": arguments}
        rows.append({"message": {"content": "", "tool_calls": [{"function": function}]}})
    rows.append({"done": True, "prompt_eval_count": tokens[0], "eval_count": tokens[1]})
    return b"".join(json.dumps(row).encode() + b"\n" for row in rows)


class FakeOpenAI:
    def __init__(self):
        self.answers = defaultdict(list)
        self.calls = []

    def will(self, part, status, body, headers=None):
        self.answers[part].append((status, body, headers))

    def open(self, request, timeout):
        url = request.full_url
        raw = request.data or b""
        is_form = request.get_header("Content-type") == "application/x-www-form-urlencoded"
        sent = parse_qs(raw.decode()) if is_form else json.loads(raw or b"{}")
        self.calls.append((url, dict(request.header_items()), sent))
        for part, queue in self.answers.items():
            if url.endswith(part) and queue:
                status, body, headers = queue.pop(0) if len(queue) > 1 else queue[0]
                if isinstance(body, Exception):
                    raise body
                return Answer(status, body, headers)
        raise ConnectionRefusedError(url)
