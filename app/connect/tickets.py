"""Vé một lần 30 giây để mở WebSocket. Chỉ nằm trong bộ nhớ của container cong.

Vé gắn với phiên kết nối, người dùng, phiên đăng nhập. Lấy cắp vé mà không có cookie thì vô dụng.
"""

import secrets
import time
from threading import Lock

SECONDS = 30
_tickets, _lock = {}, Lock()


def issue(session, request):
    ticket, now = secrets.token_urlsafe(32), time.monotonic()
    owner = (str(session.pk), request.user.pk, request.session.session_key)
    with _lock:
        for old in [t for t, (_, until) in _tickets.items() if until < now]:
            del _tickets[old]
        _tickets[ticket] = (owner, now + SECONDS)
    return ticket


def redeem(ticket, session_id, session_key):
    """Trả về mã người dùng, None nếu vé sai, hết hạn hoặc đã dùng. Thử sai cũng làm mất vé."""
    with _lock:
        owner, until = _tickets.pop(ticket, (None, 0))
    if owner is None or until < time.monotonic():
        return None
    return owner[1] if owner[0] == session_id and owner[2] == session_key else None
