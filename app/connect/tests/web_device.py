"""Trang quản trị giả, trinh-duyet giả: chạy đúng browser.py, chỉ thay Chromium."""

import asyncio
import hashlib
import importlib.util
import ssl
import tempfile
import threading
from pathlib import Path

from .rdp_device import _certificate

BROWSER = Path("/docker/trinh-duyet/browser.py")
GREETING = b"RFB 003.008\n"


class Loop:
    """Chạy máy chủ asyncio trên một luồng riêng."""

    def __init__(self, case):
        self.loop = asyncio.new_event_loop()
        thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        thread.start()
        case.addCleanup(self.loop.close)
        case.addCleanup(thread.join, 5)
        case.addCleanup(self.loop.call_soon_threadsafe, self.loop.stop)

    def do(self, work):
        return asyncio.run_coroutine_threadsafe(work, self.loop).result(10)


class FakePage(Loop):
    """Thiết bị: nhận gì cũng trả lại y như thế, có chào trước."""

    def __init__(self, case, is_plain=False):
        super().__init__(case)
        self.calls, context = 0, None
        if not is_plain:
            made, pem = _certificate()
            self.fingerprint = hashlib.sha256(made.public_bytes(_der())).hexdigest().upper()
            with tempfile.NamedTemporaryFile() as file:
                file.write(pem)
                file.flush()
                context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                context.load_cert_chain(file.name)
        self.server = self.do(asyncio.start_server(self.answer, "127.0.0.1", 0, ssl=context))
        self.port = self.server.sockets[0].getsockname()[1]

    async def answer(self, reader, writer):
        self.calls += 1
        while data := await reader.read(1000):
            writer.write(b"thiet bi:" + data)
        writer.close()


def _der():
    from cryptography.hazmat.primitives.serialization import Encoding

    return Encoding.DER


class FakeContainer(Loop):
    def __init__(self, case):
        super().__init__(case)
        spec = importlib.util.spec_from_file_location("browser", BROWSER)
        self.code = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.code)
        self.opened, self.typed = [], b""
        container = self

        async def start(browser):
            """Như bản thật, bỏ Xvnc, openbox, Chromium."""
            browser.socks = await asyncio.start_server(browser.browse, "127.0.0.1", 0)
            await asyncio.start_unix_server(container.screen, str(browser.screen))
            container.opened.append(browser)
            return await browser.run("sleep", "60")

        self.code.Browser.start = start
        self.code.idle = asyncio.Event()
        self.server = self.do(asyncio.start_server(self.code.called, "127.0.0.1", 0))
        self.place = self.server.sockets[0].getsockname()

    async def screen(self, reader, writer):
        writer.write(GREETING)
        while data := await reader.read(1000):
            self.typed += data
        writer.close()

    def visit(self, host, port, text=b"GET /"):
        """Chromium mở một kết nối qua SOCKS5. Trả về câu trả lời, None nếu bị chặn."""
        return self.do(self._visit(host, port, text))

    async def _visit(self, host, port, text):
        where = self.opened[-1].socks.sockets[0].getsockname()
        reader, writer = await asyncio.open_connection(*where)
        writer.write(b"\x05\x01\x00")
        await reader.readexactly(2)
        kind = bytes([1, *map(int, host.split("."))]) if host[0].isdigit() else None
        kind = kind or bytes([3, len(host)]) + host.encode()
        writer.write(b"\x05\x01\x00" + kind + port.to_bytes(2))
        answer = await reader.readexactly(10)
        if answer[1]:
            writer.close()
            return None
        writer.write(text)
        writer.write_eof()
        found = await reader.read()
        writer.close()
        return found
