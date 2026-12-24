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

from . import openai_key
from .chatgpt import MODEL, ChatGPT
from .net import AiError
from .vault import Vault

log = logging.getLogger("eve.cong-ai")
PORT = 8090
KEY_HEADER = "X-Eve-Key"
MOST_BYTES = 2_000_000
MOST_TEXT = 200_000
OPENAI_KEY = re.compile(r"sk-[A-Za-z0-9_-]{20,300}")


class BadRequest(Exception):
    pass


def _question(data):
    """Chỉ nhận đúng khuôn, bỏ mọi trường lạ."""
    turns = data.get("turns")
    if not isinstance(turns, list) or not 1 <= len(turns) <= 100:
        raise BadRequest
    clean = []
    for turn in turns:
        if not isinstance(turn, dict) or turn.get("role") not in ("user", "assistant"):
            raise BadRequest
        if not isinstance(turn.get("text"), str) or not turn["text"]:
            raise BadRequest
        clean.append({"role": turn["role"], "text": turn["text"]})
    model, rules = data.get("model"), data.get("rules")
    if not isinstance(model, str) or not MODEL.fullmatch(model):
        raise BadRequest
    if not isinstance(rules, str) or not rules:
        raise BadRequest
    if len(rules) + sum(len(turn["text"]) for turn in clean) > MOST_TEXT:
        raise BadRequest
    return {"model": model, "rules": rules, "turns": clean}


class Gateway:
    def __init__(self, folder):
        self.vault = Vault(folder)
        self.chatgpt = ChatGPT(self.vault)
        # Tăng lên mỗi lần bấm dừng, câu nào bắt đầu trước đó thì ngừng.
        self.turn = 0

    def state(self, key, data):
        return {
            "chatgpt": self.chatgpt.state(key),
            "openai": {"state": "on" if self.vault.load(key).get("openai") else "off"},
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
        return {"models": self.chatgpt.models(key)}

    def save_key(self, key, data):
        """Chuỗi rỗng là xoá."""
        value = data.get("value")
        if value != "" and not (isinstance(value, str) and OPENAI_KEY.fullmatch(value)):
            raise AiError("refused", "API key của OpenAI bắt đầu bằng sk-, kiểm tra lại")
        self.vault.change(key, openai=value or None)
        return self.state(key, data)

    def stop(self, key, data):
        self.turn += 1
        return {}

    def ask(self, key, data):
        question, turn = _question(data), self.turn
        if data.get("way") == "chatgpt":
            answer = self.chatgpt.ask(key, question)
        elif data.get("way") == "openai":
            answer = openai_key.ask(self.vault.load(key).get("openai"), question)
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
