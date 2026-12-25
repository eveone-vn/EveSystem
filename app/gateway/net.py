"""Gọi ra ngoài. Địa chỉ cố định trong code, không theo chuyển hướng. Chỉ khi chạy thử mới đổi được
sang máy chủ giả, bằng biến môi trường của container. Riêng Ollama do anh nhập, xem ollama.py.

Nội dung lỗi của hãng có thể chứa lại câu hỏi, nên không đưa vào nhật ký, không trả về nguyên văn.
"""

import json
import re
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

AGENT = "EveSystem"
MOST_BYTES = 2_000_000
# Khoảng im lặng dài nhất giữa hai dòng trả lời.
QUIET = 120
# Trần chữ ra của một lượt tính tiền, gồm cả phần model tự suy nghĩ.
MOST_TOKENS = 8000
MODEL = re.compile(r"[A-Za-z0-9~][A-Za-z0-9._:/@+-]{0,99}")


class AiError(Exception):
    """kind: auth, limit, model, down, refused, stopped. until: giờ dùng lại được, dạng số giây."""

    def __init__(self, kind, text, until=None):
        super().__init__(text)
        self.kind, self.text, self.until = kind, text, until


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


_open = build_opener(NoRedirect).open


def call(url, headers=None, body=None, timeout=30):
    """body: dict gửi dạng JSON, bytes gửi dạng form. Trả về câu trả lời, kể cả khi mã lỗi 4xx."""
    headers = {"User-Agent": AGENT, "Accept": "application/json"} | (headers or {})
    if isinstance(body, dict):
        headers["Content-Type"] = "application/json"
        body = json.dumps(body).encode()
    elif body is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    request = Request(url, data=body, headers=headers)  # noqa: S310 (địa chỉ cố định)
    try:
        return _open(request, timeout=timeout)
    except HTTPError as error:
        return error
    except (OSError, HTTPException):
        raise AiError("down", "Không kết nối được. Kiểm tra đường Internet của VM") from None


def read_json(answer):
    try:
        with answer:
            value = json.loads(answer.read(MOST_BYTES))
    except (OSError, HTTPException, ValueError, RecursionError):
        return {}
    return value if isinstance(value, dict) else {}


def _objects(rows):
    for row in rows:
        try:
            value = json.loads(row)
        except (ValueError, RecursionError):
            continue
        if isinstance(value, dict):
            yield value


def lines(answer):
    """Mỗi dòng một đối tượng JSON, kiểu trả lời của Ollama."""
    try:
        yield from _objects(answer)
    except (OSError, HTTPException):
        raise AiError("down", "Mất kết nối giữa lúc AI đang trả lời") from None


def events(answer):
    """Các sự kiện JSON trong dòng trả lời kiểu server-sent events."""
    try:
        yield from _objects(row[5:] for row in answer if row.startswith(b"data:"))
    except (OSError, HTTPException):
        raise AiError("down", "Mất kết nối giữa lúc AI đang trả lời") from None
