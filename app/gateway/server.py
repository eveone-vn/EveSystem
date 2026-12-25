"""Cổng AI: container duy nhất nói chuyện với hãng AI.

Không có đường tới cơ sở dữ liệu, tới thiết bị, tới kho mật khẩu. Chỉ web, tro-ly gọi vào được,
qua một mạng Docker nội bộ. Nội dung nhận vào đã qua lớp che. Không ghi nội dung vào nhật ký.
"""

import contextlib
import json
import logging
import os
import re
import signal
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import addresses, claude, claude_code, compat, effort, ollama, openai_key
from .catalog import API, BRIDGE, BY_ID, KEY, default_of, nearest
from .chatgpt import SESSION, ChatGPT
from .hearing import EMPTY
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
# Chỗ của một key, một tài khoản trong thẻ. main là chỗ đầu tiên, giữ tên như bản v0.1.6.
SLOT = re.compile(r"[a-z0-9]{8}")
MAIN = "main"
# Chữ đầu của mã do claude setup-token cấp, không phải một mã thật.
CLAUDE_START = "sk-ant-oat"
MOST_MODELS = 600
MOST_ANSWER = 64_000
# Số model cùng họ thử tiếp khi model mặc định không còn.
MOST_TRIES = 3
# claude setup-token cấp mã dùng một năm.
TOKEN_LIFE = 365 * 86400
# Câu hỏi thử khi lưu key: tốn vài chục token.
TINY = {
    "rules": "Reply with exactly: OK",
    "turns": [{"role": "user", "text": "OK?"}],
    "tools": [],
    "most": 64,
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
    level, most = data.get("effort") or None, data.get("most")
    if level is not None and level not in effort.LEVELS:
        raise BadRequest
    if most is not None and not (type(most) is int and 0 < most <= MOST_ANSWER):
        raise BadRequest
    question = {"model": model, "rules": rules, "turns": turns, "tools": tools}
    return question | {"effort": level, "most": most}


def _card(data):
    way = data.get("way")
    if not isinstance(way, str) or way not in BY_ID:
        raise BadRequest
    return BY_ID[way]


def _place(data):
    """Tên chỗ lưu trong ổ của cổng AI."""
    card, slot = _card(data), data.get("slot") or MAIN
    if slot == MAIN:
        return card.id
    if not card.is_multi or not (isinstance(slot, str) and SLOT.fullmatch(slot)):
        raise BadRequest
    return f"{card.id}.{slot}"


def _address(card, data):
    if card.kind == BRIDGE:
        return addresses.check_open(data.get("address"))
    # Ollama tự kiểm tra trong ollama.py. Hãng có sẵn thì địa chỉ cố định trong code.
    return data.get("address") if card.has_address else None


def _last4(value):
    return value[-4:] if len(value) >= 12 else ""


class Gateway:
    def __init__(self, folder):
        self.vault = Vault(folder)
        self.chatgpt = ChatGPT(self.vault)
        # Lần đăng nhập Claude Code đang chờ dán mã.
        self.claude_run = None
        self.box = (False, 0)
        # Tăng lên mỗi lần bấm dừng, câu nào bắt đầu trước đó thì ngừng.
        self.turn = 0

    # Trạng thái

    def _has_box(self):
        """Container Claude Code có chạy không, nhớ 15 giây để trang không phải chờ."""
        there, until = self.box
        if time.monotonic() >= until:
            there = claude_code.is_there()
            self.box = (there, time.monotonic() + 15)
        return there

    def _signing(self):
        if self.claude_run:
            run = self.claude_run
            left = max(int(SESSION - (time.monotonic() - run["began"])), 0)
            shown = {"way": "claude_code", "slot": run["slot"], "how": "browser", "left": left}
            if left:
                return shown | {"state": "waiting", "link": run["link"]}
            return shown | {"state": "ended", "reason": "Đã quá 15 phút, bấm Kết nối lại"}
        run = self.chatgpt.sign_in
        if not run:
            return None
        slot = run.place.partition(".")[2] or MAIN
        return {"way": "chatgpt", "slot": slot} | run.told()

    def state(self, key, data):
        """Không có key, mã đăng nhập nào trong câu trả lời, chỉ có bốn chữ cuối."""
        slots = {}
        for place, value in self.vault.load(key).items():
            way, _, slot = place.partition(".")
            if way not in BY_ID:
                continue
            if way == "chatgpt":
                about = self.chatgpt.about(place, value)
            elif way == "claude_code":
                about = {"last4": _last4(value["token"]), "until": value["until"]}
            else:
                about = {"last4": _last4(value)}
            slots.setdefault(way, {})[slot or MAIN] = about
        return {"slots": slots, "signing": self._signing(), "claude_box": self._has_box()}

    # Kết nối

    def connect(self, key, data):
        card, place = _card(data), _place(data)
        if card.id == "claude_code":
            began = claude_code.command("start")
            link = began.get("link")
            if not (isinstance(link, str) and link.startswith("https://")):
                raise AiError("refused", "Claude Code không đưa link đăng nhập. Thử lại")
            self.chatgpt.cancel()
            slot = data.get("slot") or MAIN
            now = time.monotonic()
            self.claude_run = {"id": began.get("id"), "link": link, "slot": slot, "began": now}
        elif card.id == "chatgpt":
            is_browser = data.get("how") == "browser"
            (self.chatgpt.start_browser if is_browser else self.chatgpt.start)(key, place)
            self.claude_run = None
        else:
            raise BadRequest
        return self.state(key, data)

    def finish(self, key, data):
        """Địa chỉ hoặc mã anh dán sau khi đăng nhập trên trình duyệt."""
        text, run = _text(data.get("text")), self.claude_run
        if not run:
            self.chatgpt.finish(text)
            return self.state(key, data)
        token = claude_code.command("finish", id=run["id"], code=text.strip()).get("token")
        if self.claude_run is run:
            self._save(key, {"way": "claude_code", "slot": run["slot"]}, token)
            self.claude_run = None
        return self.state(key, data)

    def cancel(self, key, data):
        self.chatgpt.cancel()
        if self.claude_run:
            self.claude_run = None
            with contextlib.suppress(AiError):
                claude_code.command("cancel")
        return self.state(key, data)

    def disconnect(self, key, data):
        place = _place(data)
        self.stop(key, data)
        if _card(data).id == "chatgpt":
            self.chatgpt.disconnect(key, place)
        else:
            self.vault.change(key, **{place: None})
        return self.state(key, data)

    @staticmethod
    def _check_shape(card, value):
        """Dán nhầm key của hãng khác thì báo ngay, không gửi đi thử."""
        if not (isinstance(value, str) and KEY.fullmatch(value)):
            raise AiError("refused", "Key có ký tự lạ hoặc quá ngắn, chép lại")
        start = CLAUDE_START if card.id == "claude_code" else card.start
        # Key của Anthropic cũng bắt đầu bằng sk- nên phải tách riêng.
        if not value.startswith(start) or start == "sk-" and value.startswith("sk-ant-"):
            raise AiError("refused", f"Key của {card.label} bắt đầu bằng {start}, kiểm tra lại")

    def _save(self, key, data, value):
        card = _card(data)
        self._check_shape(card, value)
        if card.id == "claude_code":
            value = {"token": value, "until": int(time.time()) + TOKEN_LIFE}
        self.vault.change(key, **{_place(data): value})

    # Hỏi

    def _models(self, card, key, data, value):
        if card.id == "chatgpt":
            return [(name, None) for name in self.chatgpt.models(key, _place(data))]
        if card.id == "claude_code":
            return [(name, None) for name in card.models]
        if card.id == "ollama":
            return [(name, None) for name in ollama.models(data.get("address"))]
        if card.id == "openai":
            return openai_key.models(value)
        maker = claude if card.id in ("claude", "anthropic_compat") else compat
        return maker.models(card.id, value, _address(card, data))

    def _value(self, key, data):
        value = self.vault.load(key).get(_place(data))
        return value["token"] if isinstance(value, dict) and "token" in value else value

    def _listed(self, card, key, data, value):
        found = self._models(card, key, data, value)
        return [[name, price] for name, price in found if MODEL.fullmatch(name)][:MOST_MODELS]

    def models(self, key, data):
        """[[tên, giá mỗi triệu token hoặc null], ...]"""
        return {"models": self._listed(_card(data), key, data, self._value(key, data))}

    def check(self, key, data):
        """Hỏi thử một câu rất ngắn. value là key mới: thử được mới lưu."""
        card, value, name = _card(data), data.get("value"), data.get("model") or ""
        is_new = value is not None and value != ""
        if is_new and card.kind not in (API, BRIDGE) and card.id != "claude_code":
            raise BadRequest
        if name:
            _text(name, MODEL)
        if is_new:
            self._check_shape(card, value)
        used = _text(value) if is_new else self._value(key, data)
        try:
            listed = self._listed(card, key, data, used)
        except AiError as problem:
            # Cổng tương thích hay thiếu trang danh sách. Có tên model thì vẫn thử hỏi được.
            if card.kind != BRIDGE or not name or problem.kind == "auth":
                raise
            listed = []
        names = [row[0] for row in listed]
        # Hãng hay còn ghi tên model cũ trong danh sách mà không cho dùng nữa.
        first = name or default_of(card, names)
        others = [] if name else nearest(first, names)[:MOST_TRIES]
        if not first:
            raise AiError("model", f"{card.label} không đưa ra model nào")
        name = self._first_working(card, key, data, used, [first, *others])
        if is_new:
            self._save(key, data, value)
        return self.state(key, data) | {"models": listed, "model": name}

    def _first_working(self, card, key, data, value, names):
        for at, name in enumerate(names):
            try:
                # Ollama nạp model mất vài phút, đọc được danh sách là đủ.
                if card.id != "ollama":
                    self._try(card, key, data, value, name)
            except AiError as problem:
                if problem.kind != "model" or at == len(names) - 1:
                    raise
            else:
                return name

    def _try(self, card, key, data, value, name):
        pieces = self._answer(card, key, data, value, TINY | {"model": name, "effort": None})
        try:
            next(pieces, None)
        except AiError as problem:
            # Model nghĩ hết phần chữ cho phép nên chưa kịp nói: key vẫn dùng được.
            if problem.text != EMPTY:
                raise
        finally:
            pieces.close()

    def _answer(self, card, key, data, value, question):
        if card.id == "chatgpt":
            return self.chatgpt.ask(key, _place(data), question)
        if card.id == "claude_code":
            return claude_code.ask(value, question)
        if card.id == "ollama":
            return ollama.ask(data.get("address"), question)
        if card.id == "openai":
            return openai_key.ask(value, question)
        maker = claude if card.id in ("claude", "anthropic_compat") else compat
        return maker.ask(card.id, value, question, _address(card, data))

    def stop(self, key, data):
        self.turn += 1
        return {}

    def ask(self, key, data):
        question, turn, card = _question(data), self.turn, _card(data)
        for piece in self._answer(card, key, data, self._value(key, data), question):
            if self.turn != turn:
                raise AiError("stopped", "Đã dừng theo yêu cầu")
            yield piece


ACTIONS = ("state", "connect", "finish", "cancel", "disconnect", "models", "check", "stop")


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
