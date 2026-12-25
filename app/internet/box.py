"""Hộp đo tốc độ Internet: container riêng, chạy đúng chương trình librespeed-cli bản gốc.

Chỉ canh-bao gọi vào được. Container không có mật khẩu nào, không nối cơ sở dữ liệu, chỉ gọi ra
được cổng 443 ngoài Internet. Danh sách máy chủ lấy từ LibreSpeed, chỉ giữ máy chủ dùng HTTPS,
rồi đưa đúng các máy chủ đã chọn cho librespeed-cli qua stdin. Không gửi kết quả đi đâu: không
dùng --share, không dùng --telemetry. IP công cộng có trong kết quả gốc thì bỏ đi, không trả về.

File này chạy một mình trong container, không dùng module nào khác của EveSystem.
"""

import json
import logging
import math
import os
import signal
import subprocess
import threading
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

log = logging.getLogger("eve.do-toc-do")
PORT = 8094
PROGRAM = os.environ.get("SPEED_BIN", "/usr/local/bin/librespeed-cli")
# Chỉ đổi khi chạy thử với máy chủ giả. Địa chỉ http thì mới cho máy chủ đo http.
LIST_URL = os.environ.get("SPEED_LIST_URL") or "https://librespeed.org/backend-servers/servers.php"
SECONDS = int(os.environ.get("SPEED_SECONDS") or 15)
LIST_WAIT = 20
# Dò máy chủ nhanh nhất, tải xuống, tải lên, cộng phần dư.
LONGEST = 120 + 2 * SECONDS
MOST_BYTES = 2_000_000
MOST_SERVERS = 300
FIELDS = ("name", "server", "dlURL", "ulURL", "pingURL", "getIpURL")


class Problem(Exception):
    """Chữ trong lỗi hiện thẳng cho người dùng."""


def _is_fine(server):
    """Máy chủ có đủ trường, là tên miền dùng HTTPS cổng 443."""
    if not isinstance(server, dict) or type(server.get("id")) is not int or server["id"] < 1:
        return False
    if not all(isinstance(server.get(name), str) and server[name] for name in FIELDS):
        return False
    if LIST_URL.startswith("http://"):
        return True
    address = server["server"]
    try:
        found = urlsplit(f"https:{address}" if address.startswith("//") else address)
        return found.port in (None, 443) and bool(found.hostname) and "@" not in found.netloc
    except ValueError:
        return False


def servers():
    request = Request(LIST_URL, headers={"User-Agent": "librespeed-cli"})  # noqa: S310
    try:
        with urlopen(request, timeout=LIST_WAIT) as answer:  # noqa: S310 (địa chỉ cố định ở trên)
            rows = json.loads(answer.read(MOST_BYTES))
    except (OSError, HTTPException, ValueError) as error:
        log.warning("Không tải được danh sách máy chủ: %s", type(error).__name__)
        raise Problem("Không tải được danh sách máy chủ đo") from None
    found = [row for row in rows if _is_fine(row)] if isinstance(rows, list) else []
    if not found:
        raise Problem("Danh sách máy chủ đo rỗng")
    return [{"id": row["id"]} | {name: row[name] for name in FIELDS} for row in found][
        :MOST_SERVERS
    ]


def _number(value):
    is_number = isinstance(value, int | float) and not isinstance(value, bool)
    if not is_number or not math.isfinite(value) or value < 0:
        raise ValueError
    return round(float(value), 2)


def read(text):
    """Kết quả của librespeed-cli --json, chỉ lấy phần cần."""
    try:
        rows = json.loads(text)
        row = rows[0] if isinstance(rows, list) else rows
        found = {
            "down": _number(row["download"]),
            "up": _number(row["upload"]),
            "ping": _number(row["ping"]),
            "jitter": _number(row["jitter"]),
            "server": str(row["server"]["name"])[:120],
        }
    except (ValueError, KeyError, IndexError, TypeError):
        raise Problem("Không đọc được kết quả đo") from None
    if not found["down"] and not found["up"]:
        raise Problem("Máy chủ đo không trả lời")
    return found


def measure(server=None):
    """Đo một lượt. server: mã máy chủ, None là lấy máy chủ trả lời nhanh nhất."""
    rows = servers()
    if server is not None:
        rows = [row for row in rows if row["id"] == server]
        if not rows:
            raise Problem("Máy chủ đã chọn không còn trong danh sách, chọn máy chủ khác")
    command = [PROGRAM, "--json", "--local-json", "-", "--no-icmp", "--duration", str(SECONDS)]
    if not LIST_URL.startswith("http://"):
        command.append("--secure")
    try:
        done = subprocess.run(  # noqa: S603 (chương trình, tham số cố định)
            command,
            input=json.dumps(rows),
            capture_output=True,
            text=True,
            timeout=LONGEST,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise Problem("Đo quá lâu nên đã dừng") from None
    if done.returncode:
        log.warning("librespeed-cli báo lỗi: %s", done.stderr.strip()[-500:])
        raise Problem("Không đo được, có thể đang mất Internet")
    return read(done.stdout)


class Desk:
    """Mỗi lúc một việc. Kết quả giữ tới việc sau, canh-bao tự tới lấy."""

    def __init__(self):
        self.lock = threading.Lock()
        self.job, self.is_busy, self.result = "", False, None

    def start(self, job, work, *arguments):
        with self.lock:
            if self.is_busy:
                return False
            self.job, self.is_busy, self.result = job, True, None
        threading.Thread(target=self._run, args=(work, arguments), daemon=True).start()
        return True

    def _run(self, work, arguments):
        try:
            result = {"value": work(*arguments)}
        except Problem as problem:
            result = {"error": str(problem)}
        except Exception:
            log.exception("Lượt đo bị lỗi")
            result = {"error": "Container đo bị lỗi, xem nhật ký của do-toc-do"}
        with self.lock:
            self.result, self.is_busy = result, False

    def state(self):
        with self.lock:
            return {"job": self.job, "busy": self.is_busy} | (self.result or {})


desk = Desk()


def _listed():
    return [[row["id"], row["name"][:120]] for row in servers()]


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def _reply(self, code, value):
        body = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/healthz":
            return self._reply(200, {})
        return self._reply(200, desk.state()) if self.path == "/xem" else self._reply(404, {})

    def do_POST(self):
        try:
            size = int(self.headers.get("Content-Length", ""))
            data = json.loads(self.rfile.read(size)) if 0 < size <= 1000 else None
            job, server = str(data["job"])[:40], data.get("server")
            if server is not None and (type(server) is not int or server < 1):
                raise ValueError
        except (ValueError, TypeError, KeyError, AttributeError):
            return self._reply(400, {})
        works = {"/do": (measure, server), "/may-chu": (_listed,)}
        if self.path not in works:
            return self._reply(404, {})
        return self._reply(202 if desk.start(job, *works[self.path]) else 409, {})

    def log_message(self, *arguments):
        pass


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)  # noqa: S104 (chỉ mạng nội bộ của Docker)
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: threading.Thread(target=server.shutdown).start())
    log.info("Hộp đo tốc độ bắt đầu")
    server.serve_forever()


if __name__ == "__main__":
    main()
