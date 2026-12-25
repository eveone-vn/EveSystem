"""Phiên màn hình: đăng nhập một lần rồi chạy 24/24, chỉ mở được trang màn hình.

Tách hẳn khỏi phiên quản trị: cookie riêng, bảng riêng, request.user không bao giờ là người này.
Ba lớp giữ phiên: cookie, đúng IP lúc đăng nhập, khoá nằm trong bộ nhớ của trang đang mở.
"""

import secrets
from datetime import timedelta

from axes.utils import reset as unlock
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare

from access.catalog import VIEW
from access.rights import rights_of
from accounts import mfa
from accounts.lock import LOCKED, fail, is_locked
from audit.log import record
from audit.models import AuditEvent
from core.net import client_ip

from .models import LOST, Viewer, WallPage, WallSession, digest
from .signals import wall_moved

COOKIE = "__Host-eve_man_hinh"
KEEP_ENDED_DAYS = 90
MAX_PAGES = 20

WRONG = (
    "Tên đăng nhập, mật khẩu hoặc mã chưa đúng,"
    " hoặc máy này không nằm trong danh sách IP được phép."
)


class Refused(Exception):
    """Không cho xem tiếp. Nội dung là lý do hiện ở trang đăng nhập."""


# Đăng nhập


def sign_in(request, username, password, code):
    """Trả về tài khoản nếu đúng, báo Refused nếu sai. Mọi lần sai đều ghi vào nhật ký."""
    if is_locked(request, username):
        raise Refused(LOCKED)
    viewer = Viewer.objects.select_related("user").filter(user__username=username).first()
    if reason := _wrong(viewer, client_ip(request), password, code):
        fail(request, get_user_model()(username=username), reason)
        raise Refused(LOCKED if is_locked(request, username) else WRONG)
    unlock(username=username, ip=client_ip(request))
    return viewer.user


def _wrong(viewer, ip, password, code):
    """Sai ở đâu, chỉ ghi vào nhật ký. Người đang nhập luôn thấy một câu chung."""
    if viewer is None:
        # Mất đúng bằng thời gian kiểm tra một mật khẩu thật, để không dò được tên nào có thật.
        make_password(password)
        return "Màn hình giám sát, không phải tài khoản màn hình"
    if not viewer.allows(ip):
        # Không xem mật khẩu đúng hay sai, chỉ băm một lần để mất đúng thời gian như trên.
        make_password(password)
        return "Màn hình giám sát, máy không nằm trong IP được phép"
    user = viewer.user
    if not user.check_password(password) or not viewer.is_on:
        return "Màn hình giám sát, sai mật khẩu hoặc tài khoản đã ngừng dùng"
    if viewer.needs_code:
        device = mfa.totp_device(user)
        if device is None:
            return "Màn hình giám sát, tài khoản chưa cài MFA"
        if mfa.refusal(user, device) or not mfa.check(user, device, code):
            return "Màn hình giám sát, sai mã MFA"
    return ""


def start(request, user, by_admin=False):
    """Mở phiên mới. Trả về mã để đặt vào cookie, cơ sở dữ liệu chỉ giữ mã băm."""
    now = timezone.now()
    old = now - timedelta(days=KEEP_ENDED_DAYS)
    WallSession.objects.filter(seen_at__lt=old).delete()
    token = secrets.token_urlsafe(32)
    session = WallSession.objects.create(
        user=user,
        by_admin=by_admin,
        token_hash=digest(token),
        auth_hash=user.get_session_auth_hash(),
        ip=client_ip(request),
        browser=request.headers.get("User-Agent", "")[:300],
    )
    what = "Mở màn hình giám sát" + (" từ trang quản trị" if by_admin else "")
    record(AuditEvent.Action.LOGIN, what, actor=user, request=request, obj=session)
    return token


# Giữ phiên


def _why_over(session, now):
    """Lý do phiên phải đóng hẳn, rỗng là còn dùng được."""
    user = session.user
    if session.ended_at:
        return session.end_reason
    if not constant_time_compare(session.auth_hash, user.get_session_auth_hash()):
        return "Mật khẩu của tài khoản đã đổi"
    if session.by_admin:
        if rights_of(user).sites("mh", VIEW) is not None:
            return "Tài khoản quản trị không còn quyền"
    else:
        viewer = Viewer.objects.filter(user=user).first()
        if viewer is None or not viewer.is_on:
            return "Tài khoản màn hình đã ngừng dùng"
        if not viewer.allows(session.ip):
            return "Danh sách IP được phép đã đổi"
    if now - session.seen_at > LOST:
        return "Mất liên lạc quá 2 giờ"
    return ""


def current(request):
    """Phiên của trình duyệt này, còn hiệu lực. Không có thì báo Refused."""
    token = request.COOKIES.get(COOKIE, "")
    session = (
        WallSession.objects.select_related("user").filter(token_hash=digest(token)).first()
        if token
        else None
    )
    if session is None:
        raise Refused("")
    if reason := _why_over(session, timezone.now()):
        end(session, reason)
        raise Refused(reason)
    browser = request.headers.get("User-Agent", "")[:300]
    if session.ip != client_ip(request) or session.browser != browser:
        # Cookie bị chép sang máy khác. Không đóng phiên, nếu không kẻ chép làm tắt được màn hình.
        summary = f"Phiên màn hình của {session.user} bị mở từ máy khác"
        record(AuditEvent.Action.BLOCKED, summary, request=request, obj=session)
        wall_moved.send(sender=WallSession, session=session)
        raise Refused("Địa chỉ IP hoặc trình duyệt của máy đã đổi")
    return session


def new_page(session, number):
    """Mở trang mới: chỉ khi máy chủ vừa nghe từ màn hình này. Trả về khoá cho trang giữ."""
    now = timezone.now()
    if not session.is_recent:
        end(session, "Mở lại trình duyệt sau quá 15 giây")
        raise Refused("Trang đã đóng quá 15 giây")
    key = secrets.token_urlsafe(32)
    with transaction.atomic():
        # Cửa sổ cũ không còn hỏi số liệu thì khoá của nó cũng hết giá trị.
        extra = session.pages.order_by("-seen_at").values_list("pk", flat=True)[MAX_PAGES - 1 :]
        session.pages.filter(pk__in=list(extra)).delete()
        WallPage.objects.create(session=session, number=number, key_hash=digest(key))
        WallSession.objects.filter(pk=session.pk).update(seen_at=now)
    return key


def touch(request):
    """Mỗi lần trang hỏi số liệu. Trả về cửa sổ, kèm phiên, báo Refused nếu phải đăng nhập lại."""
    session = current(request)
    key = request.headers.get("X-Eve-Khoa", "")
    page = session.pages.filter(key_hash=digest(key)).first() if key else None
    now = timezone.now()
    if page is None or now - page.seen_at > LOST:
        raise Refused("Cửa sổ này đã hết hiệu lực")
    WallPage.objects.filter(pk=page.pk).update(seen_at=now)
    WallSession.objects.filter(pk=session.pk).update(seen_at=now)
    page.session = session
    return page


def end(session, reason, request=None, actor=None):
    """Đóng phiên. Hai yêu cầu cùng đóng một lúc thì chỉ ghi một dòng nhật ký."""
    changed = WallSession.objects.filter(pk=session.pk, ended_at=None).update(
        ended_at=timezone.now(), end_reason=reason
    )
    if changed:
        session.pages.all().delete()
        summary = f"Đóng màn hình giám sát của {session.user}: {reason}"
        record(AuditEvent.Action.LOGOUT, summary, actor=actor, request=request, obj=session)


def running():
    """Các phiên còn hiệu lực, kèm cửa sổ đang mở."""
    rows = WallSession.objects.filter(ended_at=None, seen_at__gte=timezone.now() - LOST)
    return rows.select_related("user").prefetch_related("pages")
