"""Phiên SSH trong trình duyệt. Phần chung của gói tin ghi ở live.py.

Trình duyệt gửi thêm: khung nhị phân là phím bấm, lệnh
    size {columns, rows}
    enable                           nhờ EveSystem gõ enable password
Máy chủ gửi thêm: khung nhị phân là chữ thiết bị in ra. Lệnh ready có {enable}.
"""

import asyncio
import re
import threading
import time

from . import recording, ssh
from .live import CLOSED, DEVICE_CLOSED, Ended, Live, log
from .models import DeviceAccount

ENABLE_SECONDS = 5
PASSWORD_PROMPT = re.compile(rb"assword:\s*$")


def _size(message):
    def pick(name, low, high, default):
        value = message.get(name)
        return min(max(value, low), high) if type(value) is int else default

    return pick("columns", 20, 500, 80), pick("rows", 5, 200, 24)


class SshLive(Live):
    PROBLEMS = (*Live.PROBLEMS, ssh.SshProblem)
    REFUSED = (ssh.LoginRefused,)

    def __init__(self, session, known, session_key, hello, receive, send):
        super().__init__(session, known, session_key, hello, receive, send)
        self.size = _size(hello)
        self.transport = self.shell = self.recorder = None
        self.enable_until, self.tail = 0, b""
        self.is_over = threading.Event()

    def heard(self, message):
        if message.get("t") == "size":
            self.size = _size(message)

    async def connect(self):
        known = (self.known.kind, self.known.fingerprint) if self.known else None
        if not known:
            # Chưa biết khoá máy chủ thì phần backup cũng chưa đăng nhập được.
            await self.reach(None)
            known = ssh.fingerprint(self.transport)
            await self.confirm(*known)
        if await self.backup() and self.transport:
            # Thiết bị tự ngắt kết nối để không, nên nối lại sau khi chờ.
            self.transport.close()
            self.transport = None
        if not self.transport:
            await self.reach(known)
        await self.log_in()

    async def reach(self, known):
        address, port = self.session.device.mgmt_ip, self.account.port
        await self.tell("status", text=f"Đang nối tới {self.session.device}")
        try:
            self.transport = await asyncio.to_thread(
                ssh.reach, address, port, known, self.account.old_crypto
            )
        except ssh.HostKeyChanged as problem:
            await self.changed(problem.fingerprint)

    async def log_in(self):
        kind, username = self.account.kind, self.account.username
        if kind != DeviceAccount.Kind.ASK:
            secret = {kind: await self.secret(kind)}
            return await asyncio.to_thread(ssh.login, self.transport, username, **secret)

        async def attempt(password):
            try:
                await asyncio.to_thread(ssh.login, self.transport, username, password=password)
            except ssh.LoginRefused as problem:
                if not self.transport.is_active():
                    raise Ended(str(problem)) from None
                raise

        await self.ask_password(attempt)

    def read_shell(self, loop, queue):
        """Luồng riêng vì paramiko chỉ đọc kiểu chờ. Hàng đợi đầy thì dừng đọc."""
        data = b"?"
        while data and not self.is_over.is_set():
            try:
                data = self.shell.recv(32 * 1024)
            except OSError:
                data = b""
            sent = asyncio.run_coroutine_threadsafe(queue.put(data), loop)
            while not self.is_over.is_set():
                try:
                    sent.result(timeout=1)
                    break
                except TimeoutError:
                    continue
            else:
                sent.cancel()

    async def show(self, queue):
        """Ghi lại trước, gửi ra màn hình sau: không ghi được thì phiên dừng."""
        while data := await queue.get():
            self.recorder.write(data)
            await self.send_raw({"type": "websocket.send", "bytes": data})
            await self.maybe_enable(data)
            if self.recorder.is_full:
                raise Ended("Bản ghi phiên đã đủ 64 MB. Mở phiên mới để làm tiếp")
        raise Ended(DEVICE_CLOSED)

    async def maybe_enable(self, data):
        """Thiết bị hỏi mật khẩu ngay sau khi bấm nút Gõ enable thì mới điền."""
        if time.monotonic() > self.enable_until:
            return
        self.tail = (self.tail + data)[-64:]
        if PASSWORD_PROMPT.search(self.tail):
            self.enable_until, self.tail = 0, b""
            await self.type((await self.secret("enable")).encode() + b"\r")

    async def type(self, data):
        try:
            await asyncio.to_thread(self.shell.sendall, data)
        except OSError:
            raise Ended(DEVICE_CLOSED) from None

    async def listen(self):
        while True:
            message = await self.next()
            if isinstance(message, bytes) or message.get("t") == "enable":
                self.touch()
            if isinstance(message, bytes):
                # Người dùng gõ tiếp thì thôi không điền hộ nữa, tránh gõ mật khẩu nhầm chỗ.
                self.enable_until = 0
                await self.type(message)
            elif message.get("t") == "size":
                self.size = _size(message)
                await asyncio.to_thread(self.shell.resize_pty, *self.size)
                self.recorder.resize(*self.size)
            elif message.get("t") == "enable" and self.account.has_enable:
                self.enable_until, self.tail = time.monotonic() + ENABLE_SECONDS, b""
                await self.type(b"enable\r")
            elif message.get("t") == "stop":
                raise Ended(CLOSED)

    def each_tick(self):
        self.recorder.flush()

    async def work(self):
        await self.connect()
        self.recorder = await asyncio.to_thread(recording.Writer, self.session, *self.size)
        await self.enter(has_recording=True)
        self.shell = await asyncio.to_thread(ssh.open_shell, self.transport, *self.size)
        await self.tell("ready", enable=self.account.has_enable)
        self.touch()
        queue = asyncio.Queue(maxsize=16)
        reader = (asyncio.get_running_loop(), queue)
        threading.Thread(target=self.read_shell, args=reader, daemon=True).start()
        async with asyncio.TaskGroup() as group:
            for part in (self.show(queue), self.listen(), self.guard()):
                group.create_task(part)

    async def close(self):
        self.is_over.set()
        await asyncio.to_thread(self._close)

    def _close(self):
        # Đóng kết nối trước để luồng đọc dừng, bản ghi đóng sau cùng.
        if self.transport:
            self.transport.close()
        if self.recorder:
            try:
                self.recorder.close()
            except OSError:
                log.exception("Chưa đóng được bản ghi phiên %s", self.session.pk)
