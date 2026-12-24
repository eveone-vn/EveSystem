"""Cổng AI: container duy nhất nói chuyện với hãng AI.

Không có đường tới cơ sở dữ liệu, tới thiết bị, tới kho mật khẩu. Chỉ web, tro-ly gọi vào được,
qua một mạng Docker nội bộ. Nội dung nhận vào đã qua lớp che. Không ghi nội dung vào nhật ký.
"""

import json
import logging
import os
import re
import signal
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import claude, deepseek, ollama, openai_key
from .chatgpt import ChatGPT
from .net import MODEL, AiError
from .vault import Vault

log = logging.getLogger("eve.cong-ai")
PORT = 8090
KEY_HEADER = "X-Eve-Key"
# Đủ cho vài ảnh chụp màn hình đã thu nhỏ.
MOST_BYTES = 8_000_000
MOST_TEXT = 200_000
MOST_TOOLS = 30
MOST_IMAGES = 3
NAME = re.compile(r"[A-Za-z0-9_-]{1,100}")
JPEG = re.compile(r"data:image/jpeg;base64,[A-Za-z0-9+/]+={0,2}")
# Hãng tính tiền theo API key: cách hỏi, khuôn của key, chữ đầu của key.
PAID = {
    "openai": (openai_key, re.compile(r"sk-(?!ant-)[A-Za-z0-9_-]{20,300}"), "sk-"),
    "claude": (claude, re.compile(r"sk-ant-[A-Za-z0-9_-]{20,300}"), "sk-ant-"),
    "deepseek": (deepseek, re.compile(r"sk-(?!ant-)[A-Za-z0-9_-]{20,300}"), "sk-"),
}


class BadRequest(Exception):
    pass


def _text(value, pattern=None):
    if not isinstance(value, str) or not value or pattern and not pattern.fullmatch(value):
        raise BadRequest
    return value


def _user(turn):
    said = {"role": "user", "text": _text(turn.get("text"))}
    if turn.get("image") is not None:
        said["image"] = _text(turn["image"], JPEG)
    return said


# Mỗi loại lượt chỉ có đúng các trường này. call là AI xin dùng công cụ, result là kết quả trả lại.
TURNS = {
    "user": _user,
    "assistant": lambda turn: {"role": "assistant", "text": _text(turn.get("text"))},
    "call": lambda turn: {
        "role": "call",
        "id": _text(turn.get("id"), NAME),
        "name": _text(turn.get("name"), NAME),
        "arguments": _text(turn.get("arguments")),
    },
    "result": lambda turn: {
        "role": "result",
        "id": _text(turn.get("id"), NAME),
        "text": _text(turn.get("text")),
    },
}


def _list(value, least, most):
    if not isinstance(value, list) or not least <= len(value) <= most:
        raise BadRequest
    if not all(isinstance(item, dict) for item in value):
        raise BadRequest
    return value


def _turn(turn):
    if turn.get("role") not in TURNS:
        raise BadRequest
    return TURNS[turn["role"]](turn)


def _tool(tool):
    if not isinstance(tool.get("parameters"), dict):
        raise BadRequest
    return {
        "name": _text(tool.get("name"), NAME),
        "description": _text(tool.get("description")),
        "parameters": tool["parameters"],
    }


def _question(data):
    """Chỉ nhận đúng khuôn, bỏ mọi trường lạ."""
    turns = [_turn(turn) for turn in _list(data.get("turns"), 1, 400)]
    tools = [_tool(tool) for tool in _list(data.get("tools", []), 0, MOST_TOOLS)]
    model, rules = _text(data.get("model"), MODEL), _text(data.get("rules"))
    words = [turn.get("text") or turn["arguments"] for turn in turns]
    if len(rules) + sum(map(len, words)) + len(json.dumps(tools)) > MOST_TEXT:
        raise BadRequest
    if sum("image" in turn for turn in turns) > MOST_IMAGES:
        raise BadRequest
    return {"model": model, "rules": rules, "turns": turns, "tools": tools}


class Gateway:
    def __init__(self, folder):
        self.vault = Vault(folder)
        self.chatgpt = ChatGPT(self.vault)
        # Tăng lên mỗi lần bấm dừng, câu nào bắt đầu trước đó thì ngừng.
        self.turn = 0

    def state(self, key, data):
        saved = self.vault.load(key)
        return {
            "chatgpt": self.chatgpt.state(key),
            "keys": [name for name in PAID if saved.get(name)],
        }

    def connect(self, key, data):
        self.chatgpt.start(key)
        return self.state(key, data)

    def cancel(self, key, data):
        self.chatgpt.cancel()
        return self.state(key, data)

    def disconnect(self, key, data):
        self.stop(key, data)
        self.chatgpt.disconnect(key)
        return self.state(key, data)

    def models(self, key, data):
        if data.get("way") == "ollama":
            return {"models": ollama.models(data.get("address"))}
        return {"models": self.chatgpt.models(key)}

    def save_key(self, key, data):
        """Chuỗi rỗng là xoá."""
        name, value = data.get("way"), data.get("value")
        if not isinstance(name, str) or name not in PAID:
            raise BadRequest
        _, pattern, start = PAID[name]
        if value != "" and not (isinstance(value, str) and pattern.fullmatch(value)):
            raise AiError("refused", f"API key của hãng này bắt đầu bằng {start}, kiểm tra lại")
        self.vault.change(key, **{name: value or None})
        return self.state(key, data)

    def stop(self, key, data):
        self.turn += 1
        return {}

    def ask(self, key, data):
        question, turn, way = _question(data), self.turn, data.get("way")
        if way == "chatgpt":
            answer = self.chatgpt.ask(key, question)
        elif way == "ollama":
            answer = ollama.ask(data.get("address"), question)
        elif isinstance(way, str) and way in PAID:
            answer = PAID[way][0].ask(self.vault.load(key).get(way), question)
        else:
            raise BadRequest
        for piece in answer:
            if self.turn != turn:
                raise AiError("stopped", "Đã dừng theo yêu cầu")
            yield piece


ACTIONS = ("state", "connect", "cancel", "disconnect", "models", "save_key", "stop")


def _said(problem):
    return {"error": {"kind": problem.kind, "text": problem.text, "until": problem.until}}


class Handler(BaseHTTPRequestHandler):
    gateway = None
    server_version, sys_version = "cong-ai", ""
    timeout = 30

    def log_message(self, *args):
        pass

    def _reply(self, status, value):
        raw = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        self._reply(200 if self.path == "/healthz" else 404, {})

    def do_POST(self):
        try:
            key = bytes.fromhex(self.headers.get(KEY_HEADER, ""))
            size = int(self.headers.get("Content-Length", ""))
            if len(key) != 32 or not 0 < size <= MOST_BYTES:
                raise BadRequest
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise BadRequest
            name = self.path.removeprefix("/")
            if name == "ask":
                return self._stream(self.gateway.ask(key, data))
            if name not in ACTIONS:
                return self._reply(404, {})
            answer = getattr(self.gateway, name)(key, data)
        except AiError as problem:
            answer = _said(problem)
        except (BadRequest, ValueError, RecursionError):
            return self._reply(400, {})
        self._reply(200, answer)

    def _stream(self, pieces):
        """Mỗi dòng một mẩu JSON. Bên gọi bỏ đi thì ngừng luôn cả câu đang hỏi."""
        began = False

        def write(piece):
            nonlocal began
            if not began:
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.end_headers()
                began = True
            self.wfile.write(json.dumps(piece).encode() + b"\n")

        try:
            try:
                for piece in pieces:
                    write(piece)
            except AiError as problem:
                log.info("Câu hỏi không xong: %s", problem.kind)
                write(_said(problem))
        except OSError:
            log.info("Bên gọi đã ngắt")
        finally:
            pieces.close()
        self.close_connection = True


def make_server(folder, address=("", PORT)):
    handler = type("Bound", (Handler,), {"gateway": Gateway(folder)})
    server = ThreadingHTTPServer(address, handler)
    server.daemon_threads = True
    return server


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    server = make_server(os.environ.get("EVE_AI_FOLDER", "/ket-noi"))
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: threading.Thread(target=server.shutdown).start())
    log.info("Cổng AI bắt đầu")
    server.serve_forever()


if __name__ == "__main__":
    main()
