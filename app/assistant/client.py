"""Gọi cổng AI. Chỉ web, tro-ly dùng file này.

Cổng AI cất mã đăng nhập, API key ở dạng đã mã hoá nhưng không giữ khoá mở. Khoá sinh từ
DJANGO_SECRET_KEY, tro-ly nhận sẵn khoá đã sinh. Khoá gửi kèm từng yêu cầu, nên lấy được ổ đĩa của
cổng cũng không đọc được gì.
"""

import json
from http.client import HTTPConnection, HTTPException
from urllib.parse import urlsplit

from django.conf import settings
from django.utils.crypto import salted_hmac

from accounts.seal import NoKey
from gateway.net import AiError
from gateway.ollama import QUIET
from gateway.server import KEY_HEADER

MOST_LINE = 1_000_000
NO_GATEWAY = "Cổng AI không trả lời. Xem: docker compose ps cong-ai"


def derived():
    return salted_hmac("eve.ai-vault", "v1", algorithm="sha256").hexdigest()


def _key():
    if settings.AI_KEY:
        return settings.AI_KEY
    if settings.EVE_ROLE == settings.BACKGROUND:
        raise NoKey("cong-ai")
    return derived()


def _open(name, data, timeout):
    address = urlsplit(settings.AI_GATEWAY_URL)
    line = HTTPConnection(address.hostname, address.port, timeout=timeout)
    try:
        body = json.dumps(data).encode()
        headers = {KEY_HEADER: _key(), "Content-Type": "application/json"}
        line.request("POST", f"/{name}", body, headers)
        answer = line.getresponse()
        if answer.status != 200:
            raise AiError("refused", "Cổng AI không nhận yêu cầu này")
        return line, answer
    except (OSError, HTTPException):
        line.close()
        raise AiError("down", NO_GATEWAY) from None
    except AiError:
        line.close()
        raise


def _value(raw):
    try:
        value = json.loads(raw)
    except ValueError:
        value = None
    if not isinstance(value, dict):
        raise AiError("down", NO_GATEWAY)
    if error := value.get("error"):
        raise AiError(error["kind"], error["text"], error.get("until"))
    return value


def call(name, timeout=40, **data):
    line, answer = _open(name, data, timeout)
    try:
        return _value(answer.read())
    except (OSError, HTTPException):
        raise AiError("down", NO_GATEWAY) from None
    finally:
        line.close()


def ask(**question):
    """Từng mẩu trả lời. Đóng bộ sinh này thì cổng AI ngừng luôn câu đang hỏi."""
    line, answer = _open("ask", question, QUIET + 20)
    try:
        while raw := answer.readline(MOST_LINE):
            yield _value(raw)
    except (OSError, HTTPException):
        raise AiError("down", "Mất kết nối tới cổng AI khi đang trả lời") from None
    finally:
        line.close()
