"""Chỉ container cong dùng: trang /cong/ qua HTTP, phiên kết nối qua WebSocket."""

import asyncio
import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "eve.settings")
django = get_asgi_application()

from connect import gateway  # noqa: E402 (Django phải nạp xong trước)


async def lifespan(receive, send):
    await receive()
    await gateway.close_leftovers()
    cleaner = asyncio.create_task(gateway.housekeeping())
    await send({"type": "lifespan.startup.complete"})
    await receive()
    cleaner.cancel()
    await send({"type": "lifespan.shutdown.complete"})


async def application(scope, receive, send):
    if scope["type"] == "websocket":
        await gateway.websocket(scope, receive, send)
    elif scope["type"] == "lifespan":
        await lifespan(receive, send)
    else:
        await django(scope, receive, send)
