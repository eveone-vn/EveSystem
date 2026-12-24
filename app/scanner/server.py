"""Bộ quét: container duy nhất gửi gói tin dò cổng.

Không có đường tới cơ sở dữ liệu, tới kho mật khẩu, tới Internet. Chỉ canh-bao gọi vào được, qua
một mạng Docker nội bộ. Mỗi lúc một lượt, không ai hỏi thăm thì tự dừng.
"""

import json
import logging
import os
import re
import signal
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import nmap, tls

log = logging.getLogger("eve.bo-quet")
PORT = 8091
MOST_BYTES = 20_000
MOST_RESULT = 20_000_000
# canh-bao hỏi mỗi 15 giây. Quá lâu không hỏi nghĩa là EveSystem đã tắt hoặc hỏng.
ALONE = 180
JOB = re.compile(r"[a-z0-9-]{1,40}")


class BadRequest(Exception):
    pass


class Run(threading.Thread):
    """Một lượt nmap. Dừng là dừng cả nhóm tiến trình, không gửi thêm gói nào."""

    def __init__(self, job, kind, addresses):
        super().__init__(daemon=True)
        self.job, self.kind, self.addresses = job, kind, addresses
        self.asked_at = time.monotonic()
        self.ending = threading.Event()
        self.hosts, self.error = None, ""
        self.process = None
        self.lock = threading.Lock()

    def stop(self, why):
        with self.lock:
            if self.ending.is_set() or not self.is_alive():
                return
            self.error = why
            self.ending.set()
            if self.process and self.process.poll() is None:
                os.killpg(self.process.pid, signal.SIGKILL)

    def _nmap(self):
        with self.lock:
            if self.ending.is_set():
                return b""
            self.process = subprocess.Popen(  # noqa: S603 (câu lệnh viết sẵn trong nmap.py)
                nmap.command(self.kind),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env={"PATH": "/usr/bin:/bin", "HOME": "/tmp"},  # noqa: S108
                start_new_session=True,
            )
        text, _ = self.process.communicate("\n".join(self.addresses).encode())
        if not self.ending.is_set() and (self.process.returncode or len(text) > MOST_RESULT):
            raise RuntimeError(f"nmap dừng với mã {self.process.returncode}")
        return text

    def _old_tls(self, host):
        for port in host["ports"]:
            if port["is_tls"] and not self.ending.is_set():
                port["old_tls"] = tls.old_versions(host["ip"], port["port"])

    def run(self):
        limit = threading.Timer(nmap.KINDS[self.kind][2], self.stop, ["Quá thời gian cho phép"])
        limit.daemon = True
        limit.start()
        try:
            text = self._nmap()
            if not self.ending.is_set():
                hosts = nmap.parse(text)
                for host in hosts:
                    self._old_tls(host)
                if not self.ending.is_set():
                    self.hosts = hosts
        except Exception as problem:
            log.exception("Lượt quét hỏng")
            self.error = f"Bộ quét gặp lỗi: {type(problem).__name__}"
        finally:
            limit.cancel()


class Scanner:
    def __init__(self):
        self.now = None
        self.lock = threading.Lock()

    def start(self, data):
        job, kind = data.get("job"), data.get("kind")
        if not isinstance(job, str) or not JOB.fullmatch(job):
            raise BadRequest
        if not isinstance(kind, str) or kind not in nmap.KINDS:
            raise BadRequest
        try:
            addresses = nmap.targets(kind, data.get("targets"))
        except ValueError:
            log.warning("Từ chối một lượt có địa chỉ không được phép")
            raise BadRequest from None
        with self.lock:
            if self.now and self.now.is_alive():
                # Lượt cũ mồ côi hoặc đang dừng. Bên gọi thử lại ở nhịp sau.
                if self.now.job != job:
                    self.now.stop("Có lượt mới")
                return {"is_started": self.now.job == job}
            self.now = Run(job, kind, addresses)
            self.now.start()
        log.info("Bắt đầu %s, %d địa chỉ", kind, len(addresses))
        return {"is_started": True}

    def state(self, data):
        run = self.now
        if run is None or run.job != data.get("job"):
            return {"is_known": False}
        run.asked_at = time.monotonic()
        if run.is_alive():
            return {"is_known": True, "is_running": True}
        return {"is_known": True, "is_running": False, "hosts": run.hosts, "error": run.error}

    def stop(self, data):
        if self.now:
            self.now.stop("Đã dừng theo yêu cầu")
        return {}

    def watch(self, every=5):
        while True:
            time.sleep(every)
            run = self.now
            if run and run.is_alive() and time.monotonic() - run.asked_at > ALONE:
                log.warning("Không ai hỏi thăm, tự dừng lượt đang chạy")
                run.stop("EveSystem ngừng hỏi thăm nên bộ quét tự dừng")


class Handler(BaseHTTPRequestHandler):
    scanner = None
    server_version, sys_version = "bo-quet", ""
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
        name = self.path.removeprefix("/")
        try:
            size = int(self.headers.get("Content-Length", ""))
            if not 0 < size <= MOST_BYTES or name not in ("start", "state", "stop"):
                raise BadRequest
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise BadRequest
            answer = getattr(self.scanner, name)(data)
        except (BadRequest, ValueError, RecursionError):
            return self._reply(400, {})
        self._reply(200, answer)


def make_server(address=("", PORT)):
    handler = type("Bound", (Handler,), {"scanner": Scanner()})
    server = ThreadingHTTPServer(address, handler)
    server.daemon_threads = True
    return server


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    server = make_server()
    scanner = server.RequestHandlerClass.scanner
    threading.Thread(target=scanner.watch, daemon=True).start()

    def leave(*_):
        scanner.stop({})
        threading.Thread(target=server.shutdown).start()

    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, leave)
    log.info("Bộ quét bắt đầu")
    server.serve_forever()


if __name__ == "__main__":
    main()
