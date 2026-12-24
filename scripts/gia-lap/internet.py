"""Giả làm Zalo, Telegram, Healthchecks.io (cổng 8080), Gmail (cổng 2525) khi chạy thử.

Mỗi tin nhận được ghi một dòng JSON ra màn hình. Có file /tmp/hong-chat thì chat báo lỗi.
"""

import json
import socketserver
import threading
from base64 import b64decode
from email import message_from_bytes, policy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def show(**row):
    print(json.dumps(row, ensure_ascii=False), flush=True)


class Web(BaseHTTPRequestHandler):
    def _answer(self, status, body):
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        show(kenh="ping", duong_dan=self.path)
        self._answer(200, {})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])) or "{}")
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
