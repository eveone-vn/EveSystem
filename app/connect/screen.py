"""Phiên có màn hình: trình duyệt mở thêm một WebSocket riêng cho hình.

Đường của nó là /cong/phien/<mã>/man-hinh. Lệnh ready trong WebSocket của phiên có {key}: mã một lần
để ghép hai đường. IronRDP gửi mã này trong gói đầu tiên (kiểu RDCleanPath), noVNC thì trang gửi mã
bằng khung chữ rồi mới giao đường nối cho nó.
Trình duyệt gửi thêm lệnh broken khi không vẽ được màn hình.
"""

import asyncio
import secrets

from . import rdp
from .live import CLOSED, Ended, Live

SCREEN = 20
# Phiên đã vào được thiết bị, đang chờ trình duyệt mở màn hình: {mã một lần: ScreenLive}.
waiting = {}


async def attach(session_id, session_key, receive, send):
    """WebSocket màn hình. Sai mã, sai phiên thì đóng, mã đã thử là mất."""
    live = None
    try:
        async with asyncio.timeout(10):
            event = await receive()
        key = event.get("text") or rdp.cleanpath_token(event.get("bytes") or b"")
        live = waiting.pop(key, None)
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


class ScreenLive(Live):
    NO_SCREEN = "Trình duyệt không mở được màn hình"

    def __init__(self, session, known, session_key, hello, receive, send):
        super().__init__(session, known, session_key, hello, receive, send)
        self.key = secrets.token_urlsafe(32)
        self.screen = asyncio.get_running_loop().create_future()
        self.is_over = asyncio.Event()

    async def connect(self):
        raise NotImplementedError

    def parts(self):
        """Các việc chạy song song tới hết phiên."""
        return self.carry(), self.listen(), self.guard()

    async def work(self):
        await self.connect()
        await self.enter(has_recording=False)
        waiting[self.key] = self
        await self.tell("ready", key=self.key)
        self.touch()
        async with asyncio.TaskGroup() as group:
            for part in self.parts():
                group.create_task(part)

    async def carry(self):
        try:
            async with asyncio.timeout(SCREEN):
                receive, send = await self.screen
        except TimeoutError:
            raise Ended(self.NO_SCREEN) from None
        await self.begin(send)
        async with asyncio.TaskGroup() as group:
            group.create_task(self.show(send))
            group.create_task(self.type(receive))

    async def begin(self, send):
        """Gói đầu tiên gửi xuống màn hình, nếu giao thức cần."""

    async def show(self, send):
        raise NotImplementedError

    async def type(self, receive):
        raise NotImplementedError

    async def listen(self):
        while True:
            message = await self.next()
            what = message.get("t") if isinstance(message, dict) else None
            if what in ("stop", "broken"):
                raise Ended(CLOSED if what == "stop" else self.NO_SCREEN)

    async def close(self):
        waiting.pop(self.key, None)
        self.is_over.set()
