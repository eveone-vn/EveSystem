"""Giả làm Zalo, Telegram, Healthchecks.io, các hãng AI (cổng 8080), Gmail (cổng 2525).

Mỗi tin nhận được ghi một dòng JSON ra màn hình. Có file /tmp/hong-chat thì chat báo lỗi.
Có file /tmp/da-nhap-ma thì OpenAI coi như anh đã nhập mã. Có file /tmp/tra-loi thì AI trả lời
đúng nội dung file đó, không có thì trả lời một câu có sẵn. File /tmp/cong-cu là danh sách JSON,
mỗi lần hỏi OpenAI lấy một phần tử đầu, dạng [[tên công cụ, tham số], ...], làm công cụ AI xin.
"""

import json
import socketserver
import threading
import time
from base64 import b64decode, urlsafe_b64encode
from email import message_from_bytes, policy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit


def show(**row):
    print(json.dumps(row, ensure_ascii=False), flush=True)


def jwt(**claims):
    return f"x.{urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip('=')}.x"


# Mỗi hãng trả lời một kiểu: cách gói một mẩu chữ, các dòng kết thúc, chữ đứng trước mỗi dòng.
AI = {
    "/responses": (
        lambda text: {"type": "response.output_text.delta", "delta": text},
        [
            {
                "type": "response.completed",
                "response": {"usage": {"input_tokens": 900, "output_tokens": 120}},
            }
        ],
        "data: ",
    ),
    "/v1/messages": (
        lambda text: {
            "type": "content_block_delta",
            "index": 0,
            "delta": {"type": "text_delta", "text": text},
        },
        [
            {"type": "message_start", "message": {"usage": {"input_tokens": 900}}},
            {
                "type": "message_delta",
                "delta": {"stop_reason": "end_turn"},
                "usage": {"output_tokens": 120},
            },
            {"type": "message_stop"},
        ],
        "data: ",
    ),
    "/chat/completions": (
        lambda text: {"choices": [{"delta": {"content": text}}]},
        [
            {
                "choices": [{"delta": {}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 900, "completion_tokens": 120},
            }
        ],
        "data: ",
    ),
    "/api/chat": (
        lambda text: {"message": {"content": text}},
        [{"done": True, "prompt_eval_count": 900, "eval_count": 120}],
        "",
    ),
}


class Web(BaseHTTPRequestHandler):
    def _ai(self, path, body):
        """Trả True khi địa chỉ này là của một hãng AI."""
        way = next((AI[end] for end in AI if path.endswith(end)), None)
        if path == "/api/accounts/deviceauth/usercode":
            answer = {"device_auth_id": "may-1", "user_code": "WXYZ-12345", "interval": 3}
            self._answer(200, answer)
        elif path == "/api/accounts/deviceauth/token":
            done = Path("/tmp/da-nhap-ma").exists()
            answer = {"authorization_code": "ma", "code_verifier": "kiem"} if done else {}
            self._answer(200 if done else 403, answer)
        elif path == "/oauth/token":
            about = {"https://api.openai.com/auth": {"chatgpt_plan_type": "plus"}}
            answer = {"access_token": jwt(exp=time.time() + 3600), "id_token": jwt(**about)}
            self._answer(200, answer | {"refresh_token": "MA-LAM-MOI-THU"})
        elif way:
            show(kenh="ai", duong_dan=path, noi_dung=json.loads(body))
            self._stream(*way, self._calls() if path.endswith("/responses") else [])
        else:
            return False
        return True

    @staticmethod
    def _calls():
        file = Path("/tmp/cong-cu")
        rounds = json.loads(file.read_text()) if file.exists() else []
        if not rounds:
            return []
        file.write_text(json.dumps(rounds[1:]))
        kept = {"type": "response.output_item.done"}
        return [
            kept
            | {
                "item": {
                    "type": "function_call",
                    "call_id": f"goi-{number}",
                    "name": name,
                    "arguments": json.dumps(arguments),
                }
            }
            for number, (name, arguments) in enumerate(rounds[0])
        ]

    def _stream(self, piece, end, start, calls=()):
        file = Path("/tmp/tra-loi")
        text = file.read_text() if file.exists() else "Đây là câu trả lời giả để chạy thử."
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("x-codex-primary-used-percent", "12")
        self.end_headers()
        rows = calls or [piece(text[at : at + 40]) for at in range(0, len(text), 40)]
        for row in [*rows, *end]:
            self.wfile.write(f"{start}{json.dumps(row)}\n".encode())
            self.wfile.flush()
            time.sleep(0.05)

    def _answer(self, status, body):
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if urlsplit(self.path).path == "/backend-api/codex/models":
            return self._answer(200, {"models": [{"slug": "gpt-gia-lap"}]})
        if self.path == "/api/tags":
            return self._answer(200, {"models": [{"name": "qwen3:8b"}]})
        show(kenh="ping", duong_dan=self.path)
        self._answer(200, {})

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        if self._ai(urlsplit(self.path).path, body):
            return
        body = json.loads(body or "{}")
        if self.path.endswith("/pause"):
            show(kenh="pause", key=self.headers["X-Api-Key"])
            return self._answer(200, {})
        if Path("/tmp/hong-chat").exists():
            return self._answer(500, {"ok": False, "description": "thu loi"})
        if "sai" in self.path:
            return self._answer(401, {"ok": False, "error_code": 401})
        if self.path.endswith("/getUpdates"):
            sender = {"id": "u1", "display_name": "Trung IT"}
            message = {"from": sender, "chat": {"id": "chat-1", "chat_type": "PRIVATE"}}
            return self._answer(200, {"ok": True, "result": {"message": message}})
        show(kenh="chat", chat_id=body["chat_id"], text=body["text"])
        self._answer(200, {"ok": True, "result": {"message_id": "1"}})

    def log_message(self, *args):
        pass


class Mail(socketserver.StreamRequestHandler):
    def handle(self):
        say = lambda text: self.wfile.write(text.encode() + b"\r\n")  # noqa: E731
        say("220 gia-lap")
        while line := self.rfile.readline():
            word = line.split()[0].upper() if line.split() else b""
            if word == b"EHLO":
                say("250-gia-lap")
                say("250 AUTH PLAIN")
            elif word == b"AUTH":
                _, user, password = b64decode(line.split()[2]).split(b"\0")
                good = password != b"sai"
                say("235 OK" if good else "535 Sai App Password")
            elif word == b"DATA":
                say("354 OK")
                raw = b""
                while (part := self.rfile.readline()) != b".\r\n":
                    raw += part
                mail = message_from_bytes(raw, policy=policy.default)
                text = mail.get_body(("plain",)).get_content()
                files = [part.get_filename() for part in mail.iter_attachments()]
                show(kenh="mail", to=mail["To"], subject=mail["Subject"], text=text, files=files)
                say("250 OK")
            elif word == b"QUIT":
                say("221 OK")
                return
            else:
                say("250 OK")


socketserver.ThreadingTCPServer.allow_reuse_address = True
threading.Thread(
    target=socketserver.ThreadingTCPServer(("", 2525), Mail).serve_forever, daemon=True
).start()
ThreadingHTTPServer(("", 8080), Web).serve_forever()
