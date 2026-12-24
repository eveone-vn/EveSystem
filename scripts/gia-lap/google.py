"""Giả làm Google: đăng nhập bằng mã ngắn, Google Drive API đủ cho rclone. Cổng 443, chứng chỉ tự ký.

Có file /tmp/da-cho-phep thì coi như anh đã nhập mã. File lưu trong bộ nhớ, GET /kiem liệt kê đường dẫn.
Chứng chỉ gốc để container khác tin nằm ở /chung/ca.crt.
"""

import hashlib
import json
import re
import ssl
import subprocess
from email import message_from_bytes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from itertools import count
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

FOLDER = "application/vnd.google-apps.folder"
numbers, files, uploads = count(1), {}, {}
QUOTE = re.compile(r"'((?:[^'\\]|\\.)*)'")


def path_of(row):
    parts = [row["name"]]
    while (row := files.get(row["parents"][0])) is not None:
        parts.append(row["name"])
    return "/".join(reversed(parts))


def matches(row, query):
    """Đọc câu hỏi của rclone: thùng rác, thư mục cha, tên."""
    if row["trashed"] and "trashed=false" in query:
        return False
    parents = re.findall(r"'([^']+)' in parents", query)
    if parents and row["parents"][0] not in parents:
        return False
    names = re.findall(r"name='((?:[^'\\]|\\.)*)'", query)
    return not names or row["name"] in [name.replace("\\'", "'") for name in names]


class Google(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _answer(self, status, body=None, headers=()):
        raw = b"" if body is None else body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        for name, value in headers:
            self.send_header(name, value)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _body(self):
        if self.headers.get("Transfer-Encoding") == "chunked":
            parts = []
            while size := int(self.rfile.readline().split(b";")[0], 16):
                parts.append(self.rfile.read(size))
                self.rfile.readline()
            self.rfile.readline()
            return b"".join(parts)
        return self.rfile.read(int(self.headers.get("Content-Length") or 0))

    def _login(self, path, body):
        form = {name: values[0] for name, values in parse_qs(body.decode()).items()}
        if path == "/device/code":
            answer = {"device_code": "ma-may", "user_code": "ABCD-EFGH", "interval": 1}
            url = "https://www.google.com/device"
            return self._answer(200, answer | {"verification_url": url, "expires_in": 1800})
        if path == "/revoke":
            Path("/tmp/da-huy").write_text(form["token"])
            return self._answer(200, {})
        if form.get("client_secret") != "bi-mat-thu":
            return self._answer(401, {"error": "invalid_client"})
        if form["grant_type"] == "refresh_token":
            return self._answer(200, {"access_token": "vao", "expires_in": 3600, "token_type": "Bearer"})
        if not Path("/tmp/da-cho-phep").exists():
            return self._answer(428, {"error": "authorization_pending"})
        answer = {"access_token": "vao", "refresh_token": "MA-GOOGLE-THU", "expires_in": 3600}
        return self._answer(200, answer)

    def _save(self, about, data, row=None):
        row = row or {"id": f"f{next(numbers)}", "trashed": False, "parents": ["root"]}
        row |= {key: value for key, value in about.items() if key != "id"}
        row["parents"] = ["root" if item == "goc" else item for item in row["parents"]]
        row.setdefault("mimeType", "application/octet-stream")
        row.setdefault("modifiedTime", "2026-01-01T00:00:00.000Z")
        if data is not None:
            row |= {"size": str(len(data)), "md5Checksum": hashlib.md5(data).hexdigest()}
            row["data"] = data
        files[row["id"]] = row
        return row

    @staticmethod
    def _show(row):
        return {key: value for key, value in row.items() if key != "data"}

    def _handle(self):
        url, body = urlsplit(self.path), self._body()
        query = {name: values[0] for name, values in parse_qs(url.query).items()}
        if url.path in ("/device/code", "/token", "/revoke"):
            return self._login(url.path, body)
        if url.path == "/kiem":
            return self._answer(200, sorted(path_of(r) for r in files.values() if not r["trashed"]))
        if self.headers.get("Authorization") != "Bearer vao":
            return self._answer(401, {"error": {"code": 401, "message": "chua dang nhap"}})
        if url.path.startswith("/upload/") or url.path.startswith("/resumable/"):
            return self._upload(url.path, query, body)
        name = url.path.removeprefix("/drive/v3/files").strip("/")
        if self.command == "GET" and not name:
            rows = [self._show(row) for row in files.values() if matches(row, query.get("q", ""))]
            return self._answer(200, {"files": rows})
        if self.command == "POST" and not name:
            return self._answer(200, self._show(self._save(json.loads(body), None)))
        if name in ("root", "goc"):
            return self._answer(200, {"id": "root", "name": "My Drive", "mimeType": FOLDER})
        if (row := files.get(name)) is None:
            return self._answer(404, {"error": {"code": 404, "message": "khong thay"}})
        if self.command == "DELETE":
            del files[name]
            return self._answer(204)
        if self.command == "PATCH":
            about = json.loads(body or b"{}")
            if "addParents" in query:
                about["parents"] = [query["addParents"]]
            return self._answer(200, self._show(self._save(about, None, row)))
        if query.get("alt") == "media":
            return self._answer(200, row["data"])
        return self._answer(200, self._show(row))

    def _upload(self, path, query, body):
        if path.startswith("/resumable/"):
            about, row, data = uploads[path]
            data += body
            total = self.headers["Content-Range"].rpartition("/")[2]
            uploads[path] = about, row, data
            if total == "*" or len(data) < int(total):
                return self._answer(308, None, [("Range", f"bytes=0-{len(data) - 1}")])
            return self._answer(200, self._show(self._save(about, data, row)))
        row = files.get(path.rpartition("/")[2])
        if query["uploadType"] == "resumable":
            place = f"/resumable/{next(numbers)}"
            uploads[place] = json.loads(body or b"{}"), row, b""
            return self._answer(200, None, [("Location", f"https://www.googleapis.com{place}")])
        head = f"Content-Type: {self.headers['Content-Type']}\r\n\r\n".encode()
        about, data = message_from_bytes(head + body).get_payload()
        text = json.loads(about.get_payload(decode=True))
        # Cắt thẳng từ thân gốc, thư viện email có thể đổi ký tự xuống dòng.
        mark = b"--" + message_from_bytes(head).get_boundary().encode()
        raw = body.split(mark)[2].partition(b"\r\n\r\n")[2].removesuffix(b"\r\n")
        return self._answer(200, self._show(self._save(text, raw, row)))

    do_GET = do_POST = do_PATCH = do_DELETE = do_PUT = _handle

    def log_message(self, *args):
        pass


def certificate():
    names = "subjectAltName=DNS:oauth2.googleapis.com,DNS:www.googleapis.com"
    command = "openssl req -x509 -newkey rsa:2048 -nodes -days 30 -subj /CN=google-gia"
    command += f" -keyout /tmp/khoa -out /tmp/chung-chi -addext {names}"
    subprocess.run(command.split(), check=True, capture_output=True)
    Path("/chung/ca.crt").write_bytes(Path("/tmp/chung-chi").read_bytes())
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain("/tmp/chung-chi", "/tmp/khoa")
    return context


server = ThreadingHTTPServer(("", 443), Google)
server.socket = certificate().wrap_socket(server.socket, server_side=True)
server.serve_forever()
