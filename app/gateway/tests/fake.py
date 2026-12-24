"""Máy chủ OpenAI giả, dùng cho bài thử. Mỗi địa chỉ trả lần lượt các câu đã xếp sẵn."""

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


def said(*texts, tokens=(100, 20), end="response.completed"):
    rows = [{"type": "response.output_text.delta", "delta": text} for text in texts]
    usage = {"input_tokens": tokens[0], "output_tokens": tokens[1]}
    rows.append({"type": end, "response": {"usage": usage}})
    return b"".join(b"data: " + json.dumps(row).encode() + b"\n\n" for row in rows)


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
