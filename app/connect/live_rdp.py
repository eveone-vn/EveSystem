"""Phiên RDP trong trình duyệt. Phần chung của gói tin ghi ở live.py.

Lệnh ready có {key}: mã một lần để trình duyệt mở thêm một WebSocket riêng cho màn hình, đường
/cong/phien/<mã>/man-hinh. IronRDP gửi mã này trong gói đầu tiên (kiểu RDCleanPath).
Trình duyệt gửi thêm lệnh broken khi không vẽ được màn hình.
"""

import asyncio
import secrets

from . import rdp
from .live import CLOSED, LEFT, Ended, Live, log
from .models import DeviceAccount

SCREEN = 20
NO_SCREEN = "Trình duyệt không mở được màn hình Remote Desktop"
SERVER_CLOSED = "Máy chủ đóng phiên, có thể do Sign out hoặc có người khác đăng nhập"
# Phiên đã đăng nhập xong, đang chờ trình duyệt mở màn hình: {mã một lần: RdpLive}.
_waiting = {}


async def attach(session_id, session_key, receive, send):
    """WebSocket màn hình. Sai mã, sai phiên thì đóng, mã đã thử là mất."""
    live = None
    try:
        async with asyncio.timeout(10):
            event = await receive()
        live = _waiting.pop(rdp.cleanpath_token(event.get("bytes") or b""), None)
    except (TimeoutError, ValueError, KeyError):
        pass
    if live is None or (str(live.session.pk), live.session_key) != (session_id, session_key):
        return await send({"type": "websocket.close", "code": 1008})
    live.screen.set_result((receive, send))
    await live.is_over.wait()
    try:
        await send({"type": "websocket.close", "code": 1000})
    except Exception:
        # Trình duyệt đã đóng trước.
        return None


class RdpLive(Live):
    PROBLEMS = (*Live.PROBLEMS, rdp.RdpProblem)
    REFUSED = (rdp.LoginRefused,)

    def __init__(self, session, known, session_key, hello, receive, send):
        super().__init__(session, known, session_key, hello, receive, send)
        self.link, self.key = None, secrets.token_urlsafe(32)
        self.screen = asyncio.get_running_loop().create_future()
        self.is_over = asyncio.Event()

    async def reach(self, known):
        await self.tell("status", text=f"Đang nối tới {self.session.device}")
        try:
            self.link = await rdp.reach(self.session.device.mgmt_ip, self.account.port, known)
        except rdp.CertificateChanged as problem:
            await self.changed(problem.fingerprint)

    async def connect(self):
        known = self.known and self.known.fingerprint
        if not known:
            await self.reach(None)
            link, known = self.link, self.link.fingerprint
            await self.confirm("Chứng chỉ RDP", known, thumbprint=link.thumbprint)
        if await self.backup() and self.link:
            self.link.close()
            self.link = None
        if not self.link:
            await self.reach(known)
        if self.account.kind != DeviceAccount.Kind.ASK:
            return await rdp.login(self.link, self.account.username, await self.secret("password"))
        await self.ask_password(self.attempt)

    async def attempt(self, password):
        try:
            await rdp.login(self.link, self.account.username, password)
        except rdp.LoginRefused:
            # Máy chủ bỏ đường nối sau mỗi lần sai. Nối lại đúng máy vừa xác nhận.
            self.link.close()
            await self.reach(self.link.fingerprint)
            raise

    async def work(self):
        await self.connect()
        await self.enter(has_recording=False)
        _waiting[self.key] = self
        await self.tell("ready", key=self.key)
        self.touch()
        async with asyncio.TaskGroup() as group:
            for part in (self.carry(), self.listen(), self.guard()):
                group.create_task(part)

    async def carry(self):
        try:
            async with asyncio.timeout(SCREEN):
                receive, send = await self.screen
        except TimeoutError:
            raise Ended(NO_SCREEN) from None
        await send({"type": "websocket.send", "bytes": rdp.cleanpath_answer(self.link)})
        async with asyncio.TaskGroup() as group:
            group.create_task(self.show(send))
            group.create_task(self.type(receive))

    async def show(self, send):
        while data := await self.link.reader.read(64 * 1024):
            await send({"type": "websocket.send", "bytes": data})
        raise Ended(SERVER_CLOSED)

    async def type(self, receive):
        outgoing = rdp.Outgoing(self.link.protocol)
        while True:
            event = await receive()
            if event["type"] == "websocket.disconnect":
                raise Ended(LEFT)
            try:
                data, is_typing = outgoing.feed(event.get("bytes") or b"")
            except ValueError:
                raise Ended("Trình duyệt gửi dữ liệu Remote Desktop không đúng") from None
            if is_typing:
                self.touch()
            self.link.writer.write(data)
            await self.link.writer.drain()

    async def listen(self):
        while True:
            message = await self.next()
            what = message.get("t") if isinstance(message, dict) else None
            if what in ("stop", "broken"):
                raise Ended(CLOSED if what == "stop" else NO_SCREEN)

    def why(self, problem):
        while isinstance(problem, ExceptionGroup):
            problem = problem.exceptions[0]
        if isinstance(problem, OSError):
            log.info("Phiên %s đứt: %s", self.session.pk, problem)
            return SERVER_CLOSED
        return super().why(problem)

    async def close(self):
        _waiting.pop(self.key, None)
        self.is_over.set()
        if self.link:
            self.link.close()
