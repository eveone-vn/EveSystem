"""Phiên RDP trong trình duyệt. Phần chung của gói tin ghi ở live.py, phần màn hình ở screen.py."""

from . import rdp
from .live import LEFT, Ended, log
from .models import DeviceAccount
from .screen import ScreenLive

SERVER_CLOSED = "Máy chủ đóng phiên, có thể do Sign out hoặc có người khác đăng nhập"


class RdpLive(ScreenLive):
    PROBLEMS = (*ScreenLive.PROBLEMS, rdp.RdpProblem)
    REFUSED = (rdp.LoginRefused,)
    NO_SCREEN = "Trình duyệt không mở được màn hình Remote Desktop"

    link = None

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

    async def begin(self, send):
        await send({"type": "websocket.send", "bytes": rdp.cleanpath_answer(self.link)})

    async def show(self, send):
        while data := await self.link.reader.read(64 * 1024):
            await send({"type": "websocket.send", "bytes": data})
        raise Ended(SERVER_CLOSED)

    async def type(self, receive):
        outgoing = rdp.Outgoing(self.link.protocol, self.session.can_copy)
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

    def why(self, problem):
        while isinstance(problem, ExceptionGroup):
            problem = problem.exceptions[0]
        if isinstance(problem, OSError):
            log.info("Phiên %s đứt: %s", self.session.pk, problem)
            return SERVER_CLOSED
        return super().why(problem)

    async def close(self):
        await super().close()
        if self.link:
            self.link.close()
