"""Phiên trang quản trị: trình duyệt riêng trong container trinh-duyet, hình đưa về bằng noVNC.

Phần chung của gói tin ghi ở live.py, phần màn hình ở screen.py. Gói ticket có thêm {width, height}.
Người dùng tự đăng nhập trên trang, EveSystem không điền hộ, không biết mật khẩu.
"""

import asyncio

from . import web
from .live import LEFT, Ended
from .screen import ScreenLive

CLOSED_BROWSER = "Trình duyệt trong EveSystem đã đóng"


def _size(hello):
    try:
        width, height = int(hello.get("width")), int(hello.get("height"))
    except (TypeError, ValueError):
        return 1280, 800
    return min(max(width, 800), 2560), min(max(height, 500), 1600)


class WebLive(ScreenLive):
    PROBLEMS = (*ScreenLive.PROBLEMS, web.WebProblem)
    NO_SCREEN = "Trình duyệt không mở được màn hình trang quản trị"

    def __init__(self, session, known, session_key, hello, receive, send):
        super().__init__(session, known, session_key, hello, receive, send)
        self.size = _size(hello)
        self.browser = self.picture = None

    async def connect(self):
        place = self.session.device.mgmt_ip, self.session.port
        if await asyncio.to_thread(web.is_ours, place[0]):
            raise Ended("Đây là địa chỉ của chính EveSystem, không phải của thiết bị")
        await self.tell("status", text=f"Đang nối tới {self.session.device}")
        spki = ""
        if self.session.is_plain:
            _, writer = await web.dial(*place)
            writer.close()
        else:
            spki = (await self.check(*place)).spki
        await self.backup()
        await self.tell("status", text="Đang mở trình duyệt")
        self.browser = web.Browser(*place)
        await self.browser.open(self.session.web_address, spki, self.size, self.session.can_copy)
        self.picture = await self.browser.screen()

    async def check(self, *place):
        found = await web.certificate(*place)
        if self.known is None:
            await self.confirm("SHA-256", found.fingerprint)
        elif self.known.fingerprint != found.fingerprint:
            await self.changed(found.fingerprint)
        return found

    def parts(self):
        return *super().parts(), self.serve()

    async def serve(self):
        await self.browser.serve()
        raise Ended(CLOSED_BROWSER)

    async def show(self, send):
        while data := await self.picture[0].read(web.CHUNK):
            await send({"type": "websocket.send", "bytes": data})
        raise Ended(CLOSED_BROWSER)

    async def type(self, receive):
        outgoing = web.Outgoing()
        while True:
            event = await receive()
            if event["type"] == "websocket.disconnect":
                raise Ended(LEFT)
            data = event.get("bytes") or b""
            try:
                if outgoing.feed(data):
                    self.touch()
            except ValueError:
                raise Ended("Trình duyệt gửi dữ liệu màn hình không đúng") from None
            self.picture[1].write(data)
            await self.picture[1].drain()

    def why(self, problem):
        while isinstance(problem, ExceptionGroup):
            problem = problem.exceptions[0]
        return CLOSED_BROWSER if isinstance(problem, OSError) else super().why(problem)

    async def close(self):
        await super().close()
        if self.picture:
            self.picture[1].close()
        if self.browser:
            self.browser.close()
