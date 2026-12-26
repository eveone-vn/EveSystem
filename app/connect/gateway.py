"""Cửa vào của mọi phiên kết nối: kiểm tra nơi gọi, vé, đăng nhập rồi mới mở phiên."""

import asyncio
import json
import re
from datetime import timedelta
from http.cookies import CookieError, SimpleCookie

from django.conf import settings
from django.utils import timezone

from . import gate, recording, tickets
from .live import (
    NO_RIGHT,
    RESTARTED,
    SIGNED_OUT,
    Ended,
    finish,
    in_database,
    log,
    login_of,
    may_connect,
    parse,
)
from .live_rdp import RdpLive
from .live_ssh import SshLive
from .live_web import WebLive
from .models import HostKey, Session
from .screen import attach

MAX_LIVE = 20
CLEAN_EVERY = 6 * 3600
# noi: lệnh của phiên. man-hinh: dữ liệu màn hình RDP, trang quản trị.
PATH = re.compile(r"^/cong/phien/([0-9a-f-]{36})/(noi|man-hinh)$")
KINDS = {Session.Kind.SSH: SshLive, Session.Kind.RDP: RdpLive, Session.Kind.WEB: WebLive}


@in_database
def start(session_id, user_id, session_key):
    """Mỗi phiên chỉ mở được đúng một lần, kể cả khi hai trang cùng mở một lúc."""
    user = login_of(session_key, user_id)
    if user is None:
        raise Ended(SIGNED_OUT)
    if Session.objects.live().count() >= MAX_LIVE:
        raise Ended(f"Đang có {MAX_LIVE} phiên mở, ngắt bớt phiên cũ trước")
    rows = Session.objects.select_related("device", "account", "user", "task")
    session = rows.filter(pk=session_id, user=user).first()
    if session is None or not session.can_open:
        raise Ended("Phiên này đã mở rồi hoặc để quá lâu. Mở phiên mới")
    if not may_connect(user, session.device):
        raise Ended(NO_RIGHT)
    if session.port is None or not session.device.is_active or not session.device.mgmt_ip:
        raise Ended("Thiết bị ngừng dùng, chưa có IP quản trị hoặc tài khoản vừa bị xoá")
    session.started_at = timezone.now()
    if not Session.objects.filter(pk=session.pk, started_at=None).update(
        started_at=session.started_at
    ):
        raise Ended("Phiên này đang mở ở trang khác")
    known = HostKey.objects.filter(device=session.device, port=session.port).first()
    return session, known


@in_database
def close_leftovers():
    """Cổng vừa khởi động thì chưa giữ phiên nào. Phiên còn ghi là đang mở đều đã đứt."""
    for session in Session.objects.live().select_related("device", "user"):
        Session.objects.filter(pk=session.pk).update(ended_at=timezone.now(), end_reason=RESTARTED)
        gate.after(session)


@in_database
def forget_old_recordings():
    limit = timezone.now() - timedelta(days=recording.KEEP_DAYS)
    for session in Session.objects.filter(has_recording=True, asked_at__lt=limit):
        recording.remove(session)
        Session.objects.filter(pk=session.pk).update(has_recording=False)


async def housekeeping():
    """Chạy suốt đời container cong."""
    while True:
        try:
            await forget_old_recordings()
        except Exception:
            log.exception("Chưa xoá được bản ghi quá hạn")
        await asyncio.sleep(CLEAN_EVERY)


def cookie(headers):
    try:
        jar = SimpleCookie(headers.get(b"cookie", b"").decode("latin-1"))
    except CookieError:
        return ""
    found = jar.get(settings.SESSION_COOKIE_NAME)
    return found.value if found else ""


async def websocket(scope, receive, send):
    headers = dict(scope["headers"])
    match = PATH.match(scope["path"])
    # Trang ở máy chủ khác cũng mở được WebSocket kèm cookie, nên phải tự xem nơi gọi.
    origin = headers.get(b"origin", b"").decode("latin-1")
    session_key = cookie(headers)
    await receive()
    if not match or origin not in settings.CSRF_TRUSTED_ORIGINS or not session_key:
        return await send({"type": "websocket.close", "code": 1008})
    await send({"type": "websocket.accept"})
    if match[2] == "man-hinh":
        return await attach(match[1], session_key, receive, send)
    session = live = None
    try:
        try:
            async with asyncio.timeout(10):
                event = await receive()
            if event["type"] == "websocket.disconnect":
                return None
            hello = parse(event)
            ticket = hello.get("ticket") if isinstance(hello, dict) else None
            user_id = (
                tickets.redeem(ticket, match[1], session_key) if isinstance(ticket, str) else None
            )
            if user_id is None:
                raise Ended("Vé mở phiên không đúng hoặc đã hết hạn. Mở phiên mới")
            session, known = await start(match[1], user_id, session_key)
            live = KINDS[session.kind](session, known, session_key, hello, receive, send)
            reason = await live.run()
        except Ended as problem:
            reason = str(problem)
        except TimeoutError:
            reason = "Trình duyệt không gửi vé mở phiên"
        except Exception:
            log.exception("Lỗi trong phiên kết nối")
            reason = "Cổng kết nối gặp lỗi, xem nhật ký container cong"
    except asyncio.CancelledError:
        reason = RESTARTED
        raise
    finally:
        if session:
            await finish(session, reason, bool(live and live.was_in))
    try:
        text = json.dumps({"t": "end", "text": reason}, ensure_ascii=False)
        await send({"type": "websocket.send", "text": text})
        await send({"type": "websocket.close", "code": 1000})
    except Exception:
        # Trình duyệt đã đóng trước thì không còn ai để báo.
        return None
