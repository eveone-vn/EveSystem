"""Giữ các trình duyệt đang mở. Chỉ container cong gọi vào, chương trình này không gọi đi đâu.

Mỗi đường nối bắt đầu bằng một dòng JSON {"do": ...}:
    open {url, spki, width, height, copy}   mở một trình duyệt. Đường này đóng thì trình duyệt tắt theo
    screen {id}                       từ đây là dữ liệu màn hình (RFB)
    tunnel {id, number}               từ đây là dữ liệu của một kết nối tới thiết bị
Trả lời trên đường open, mỗi dòng một JSON:
    {"id": ...}                       đã mở, id là mã bí mật của trình duyệt này
    {"error": "busy" | "broken"}      đủ số trình duyệt rồi, hoặc không chạy được
    {"want": number, "host", "port"}  trình duyệt muốn tới đây. cong đồng ý thì gọi vào bằng tunnel
    {"over": true}                    trình duyệt đã đóng
Đường open nhận thêm dòng {"refuse": number}: không cho tới nơi đó.

Không còn trình duyệt nào thì chương trình tự thoát, Docker chạy lại container sạch từ đầu. Trang
của thiết bị này có cài lại được gì thì cũng mất trước khi mở thiết bị khác.
"""

import asyncio
import contextlib
import json
import os
import secrets
import shutil
import signal
import sys
import tempfile
from ipaddress import ip_address
from pathlib import Path

PORT = 8092
MAX = min(max(int(os.environ.get("BROWSERS") or 1), 1), 2)
FIRST_LINE = 10
START = 20
TUNNEL = 20
CHUNK = 64 * 1024
MAX_TUNNELS = 200
SMALLEST, WIDEST, TALLEST = 320, 2560, 1600
# SOCKS5, xem RFC 1928.
GRANTED, NOT_ALLOWED = 0, 2

browsers = {}
idle = asyncio.Event()


async def copy(reader, writer):
    while data := await reader.read(CHUNK):
        writer.write(data)
        await writer.drain()


async def join(one, other):
    """Chuyển dữ liệu hai chiều tới khi một bên đóng hẳn."""

    async def way(reader, writer):
        with contextlib.suppress(OSError):
            await copy(reader, writer)
            if writer.can_write_eof():
                writer.write_eof()

    try:
        await asyncio.gather(way(one[0], other[1]), way(other[0], one[1]))
    finally:
        for _, writer in (one, other):
            writer.close()


def tell(writer, **message):
    writer.write(json.dumps(message).encode() + b"\n")


class Browser:
    def __init__(self, control, url, spki, width, height, can_copy):
        self.id = secrets.token_urlsafe(24)
        self.control = control
        self.url, self.spki, self.copy = url, spki, int(can_copy)
        self.size = f"{width}x{height}"
        self.home = Path(tempfile.mkdtemp(prefix="eve-"))
        self.screen = self.home / "screen"
        self.programs, self.wanted, self.number = [], {}, 0
        self.socks = None

    async def run(self, *command, **environ):
        environ = {"PATH": os.environ["PATH"], "HOME": str(self.home), "LANG": "C.UTF-8", **environ}
        program = await asyncio.create_subprocess_exec(
            *command,
            env=environ,
            cwd=self.home,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=None if "BROWSER_LOG" in os.environ else asyncio.subprocess.DEVNULL,
            start_new_session=True,
        )
        self.programs.append(program)
        return program

    async def start(self):
        self.socks = await asyncio.start_server(self.browse, "127.0.0.1", 0)
        port = self.socks.sockets[0].getsockname()[1]
        display = f":{port}"
        await self.run(
            *("Xvnc", display, "-geometry", self.size, "-depth", "24", "-nolisten", "tcp"),
            *("-SecurityTypes", "None", "-rfbport", "-1", "-rfbunixpath", str(self.screen)),
            *("-rfbunixmode", "0600", "-AlwaysShared=0", "-AcceptSetDesktopSize=1"),
            *(f"-AcceptCutText={self.copy}", f"-SendCutText={self.copy}"),
        )
        async with asyncio.timeout(START):
            while not self.screen.exists():
                await asyncio.sleep(0.05)
        await self.run("openbox", "--config-file", "/etc/trinh-duyet/openbox.xml", DISPLAY=display)
        chromium = ["chromium", "--no-sandbox", f"--user-data-dir={self.home / 'profile'}"]
        chromium += [f"--proxy-server=socks5://127.0.0.1:{port}", "--proxy-bypass-list=<-loopback>"]
        chromium += ["--no-first-run", "--no-default-browser-check", "--disable-gpu", "--test-type"]
        chromium += ["--disable-dev-shm-usage", "--password-store=basic", "--start-maximized"]
        chromium += ["--disable-background-networking", "--disable-breakpad"]
        if self.spki:
            chromium.append(f"--ignore-certificate-errors-spki-list={self.spki}")
        return await self.run(*chromium, self.url, DISPLAY=display)

    async def browse(self, reader, writer):
        """Chromium nối SOCKS5 tới đây mỗi khi cần một kết nối."""
        try:
            async with asyncio.timeout(FIRST_LINE):
                version, count = await reader.readexactly(2)
                await reader.readexactly(count)
                writer.write(b"\x05\x00")
                version, command, _, kind = await reader.readexactly(4)
                if version != 5 or command != 1 or kind not in (1, 3, 4):
                    raise ValueError
                size = {1: 4, 4: 16}.get(kind) or (await reader.readexactly(1))[0]
                host = await reader.readexactly(size)
                port = int.from_bytes(await reader.readexactly(2))
            tunnel = await self.want(host.decode() if kind == 3 else str(ip_address(host)), port)
            answer = GRANTED if tunnel else NOT_ALLOWED
            writer.write(bytes([5, answer, 0, 1]) + bytes(6))
            if tunnel:
                await join((reader, writer), tunnel)
        except (TimeoutError, OSError, EOFError, ValueError):
            pass
        finally:
            writer.close()

    async def want(self, host, port):
        """Nhờ cong mở đường tới nơi này. None là không được."""
        if len(self.wanted) >= MAX_TUNNELS:
            return None
        self.number += 1
        number, future = self.number, asyncio.get_running_loop().create_future()
        self.wanted[number] = future
        tell(self.control, want=number, host=host, port=port)
        try:
            async with asyncio.timeout(TUNNEL):
                return await future
        finally:
            del self.wanted[number]

    def answer(self, number, tunnel):
        future = self.wanted.get(number)
        if future is None or future.done():
            return False
        future.set_result(tunnel)
        return True

    def stop(self):
        if self.socks:
            self.socks.close()
        for program in self.programs:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(program.pid, signal.SIGKILL)
        shutil.rmtree(self.home, ignore_errors=True)


def number_of(value, most):
    return min(max(int(value), SMALLEST), most) & ~1


async def opened(line, reader, writer):
    if len(browsers) >= MAX:
        return tell(writer, error="busy")
    url, spki = str(line["url"]), str(line.get("spki") or "")
    if not url.startswith(("http://", "https://")):
        raise ValueError
    size = number_of(line["width"], WIDEST), number_of(line["height"], TALLEST)
    browser = Browser(writer, url, spki, *size, line.get("copy") is True)
    browsers[browser.id] = browser

    async def listen():
        while line := await reader.readline():
            browser.answer(json.loads(line).get("refuse"), None)

    try:
        try:
            chromium = await browser.start()
        except (OSError, TimeoutError) as problem:
            print(f"Không mở được trình duyệt: {problem!r}", file=sys.stderr)
            return tell(writer, error="broken")
        tell(writer, id=browser.id)
        waits = [asyncio.create_task(listen()), asyncio.create_task(chromium.wait())]
        try:
            done, _ = await asyncio.wait(waits, return_when=asyncio.FIRST_COMPLETED)
            if waits[1] in done:
                tell(writer, over=True)
        finally:
            for wait in waits:
                wait.cancel()
    finally:
        browser.stop()
        del browsers[browser.id]
        if not browsers:
            with contextlib.suppress(OSError):
                await writer.drain()
            idle.set()


async def called(reader, writer):
    is_handed_over = False
    try:
        async with asyncio.timeout(FIRST_LINE):
            line = json.loads(await reader.readline())
        what, browser = line["do"], browsers.get(line.get("id"))
        if what == "open":
            await opened(line, reader, writer)
        elif browser and what == "tunnel":
            is_handed_over = browser.answer(line["number"], (reader, writer))
        elif browser and what == "screen":
            await join((reader, writer), await asyncio.open_unix_connection(str(browser.screen)))
    except (TimeoutError, OSError, ValueError, KeyError, TypeError, AttributeError):
        # Gồm cả lần Docker hỏi còn sống không: nối vào rồi đóng luôn.
        pass
    finally:
        if not is_handed_over:
            writer.close()


async def main():
    server = await asyncio.start_server(called, "0.0.0.0", PORT)  # noqa: S104
    await idle.wait()
    server.close()


if __name__ == "__main__":
    asyncio.run(main())
