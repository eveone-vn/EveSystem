"""WebSocket của phiên SSH trong trình duyệt, chạy trong container cong.

Trình duyệt gửi: khung nhị phân là phím bấm, khung chữ là lệnh JSON {"t": ...}.
    ticket {ticket, columns, rows}   gói đầu tiên, bắt buộc
    trust {fingerprint}              đã so khoá máy chủ, đồng ý
    password {password}              tài khoản loại "Hỏi mỗi lần, không lưu"
    size {columns, rows}
    enable                           nhờ EveSystem gõ enable password
    stop
Máy chủ gửi: khung nhị phân là chữ thiết bị in ra, khung chữ là một trong
    status {text}, key {kind, fingerprint}, ask {username, wrong}, ready {enable}, idle {seconds},
    end {text}
"""

import asyncio
import json
import logging
import re
import threading
import time
from datetime import timedelta
from http.cookies import CookieError, SimpleCookie
from importlib import import_module

from asgiref.sync import sync_to_async
from django.conf import settings
from django.contrib.auth import HASH_SESSION_KEY, SESSION_KEY, get_user_model
from django.db import close_old_connections
from django.utils import timezone
from django.utils.crypto import constant_time_compare

from accounts.middleware import SIGNED_IN_AT
from audit.log import record
from audit.models import AuditEvent
from vault.client import SecretLost, VaultProblem
from vault.signals import host_key_changed

from . import recording, ssh, tickets
from .models import DeviceAccount, HostKey, Session

log = logging.getLogger("eve.cong")

IDLE = 15 * 60
IDLE_WARNING = 60
# Vài giây một lần: xem có người bấm ngắt, còn đăng nhập không, ghi nốt bản ghi.
TICK = 2
ANSWER = 90
MAX_LIVE = 20
MAX_TRIES = 3
BIGGEST = 64 * 1024
ENABLE_SECONDS = 5
CLEAN_EVERY = 6 * 3600
PASSWORD_PROMPT = re.compile(rb"assword:\s*$")
PATH = re.compile(r"^/cong/phien/([0-9a-f-]{36})/noi$")

STOPPED = "Đã bấm ngắt từ trang Phiên kết nối"
SIGNED_OUT = "Đã đăng xuất EveSystem"
CLOSED = "Đã ngắt kết nối"
LEFT = "Trình duyệt đóng trang hoặc mất mạng"
TIMED_OUT = "Tự ngắt sau 15 phút không thao tác"
DEVICE_CLOSED = "Thiết bị đóng kết nối"
RESTARTED = "Cổng kết nối khởi động lại"


class Ended(Exception):
    """Phiên kết thúc. Nội dung hiện cho người dùng, lưu vào lịch sử phiên."""


def in_database(work):
    """Mọi truy vấn của cổng chạy lần lượt trên một luồng, dùng chung một kết nối."""

    def run(*arguments):
        close_old_connections()
        try:
            return work(*arguments)
        finally:
            close_old_connections()

    return sync_to_async(run, thread_sensitive=True)


def login_of(session_key, user_id):
    """Người dùng nếu phiên đăng nhập này vẫn còn hiệu lực, cùng điều kiện với các trang khác."""
    store = import_module(settings.SESSION_ENGINE).SessionStore(session_key)
    data = store.load()
    if data.get(SESSION_KEY) != str(user_id):
        return None
    if time.time() - data.get(SIGNED_IN_AT, 0) > settings.SESSION_LIFETIME.total_seconds():
        return None
    user = get_user_model().objects.filter(pk=user_id, is_active=True, is_superuser=True).first()
    same = user and constant_time_compare(
        data.get(HASH_SESSION_KEY, ""), user.get_session_auth_hash()
    )
    return user if same else None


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
    if session.account is None or not session.device.is_active or not session.device.mgmt_ip:
        raise Ended("Thiết bị ngừng dùng, chưa có IP quản trị hoặc tài khoản vừa bị xoá")
    session.started_at = timezone.now()
    if not Session.objects.filter(pk=session.pk, started_at=None).update(
        started_at=session.started_at
    ):
        raise Ended("Phiên này đang mở ở trang khác")
    known = HostKey.objects.filter(device=session.device, port=session.account.port).first()
    return session, known


@in_database
def trust(session, port, kind, fingerprint):
    HostKey.objects.create(
        device=session.device,
        port=port,
        kind=kind,
        fingerprint=fingerprint,
        confirmed_by=session.user,
    )
    text = f"Xác nhận khoá máy chủ SSH của {session.device}, cổng {port}: {fingerprint}"
    record(AuditEvent.Action.CONNECT, text, obj=session.device, actor=session.user, ip=session.ip)


@in_database
def refuse(session, port, fingerprint):
    HostKey.objects.filter(device=session.device, port=port).update(
        refused=fingerprint, refused_at=timezone.now()
    )
    text = f"Từ chối nối tới {session.device}: khoá máy chủ SSH đã đổi, khoá lạ {fingerprint}"
    record(AuditEvent.Action.CONNECT, text, obj=session.device, actor=session.user, ip=session.ip)
    host_key_changed.send(sender=Session, device=session.device)


@in_database
def opened(session):
    Session.objects.filter(pk=session.pk).update(has_recording=True)
    text = f"Mở {session} bằng {session.username}, lý do: {session.why}"
    record(AuditEvent.Action.CONNECT, text, obj=session, actor=session.user, ip=session.ip)


@in_database
def finish(session, reason):
    ended = timezone.now()
    Session.objects.filter(pk=session.pk, ended_at=None).update(ended_at=ended, end_reason=reason)
    text = f"Đóng {session}: {reason}"
    record(AuditEvent.Action.CONNECT, text, obj=session, actor=session.user, ip=session.ip)


@in_database
def must_stop(session_id, user_id, session_key):
    if Session.objects.filter(pk=session_id, stop_asked=True).exists():
        return STOPPED
    return "" if login_of(session_key, user_id) else SIGNED_OUT


@in_database
def close_leftovers():
    """Cổng vừa khởi động thì chưa giữ phiên nào. Phiên còn ghi là đang mở đều đã đứt."""
    Session.objects.live().update(ended_at=timezone.now(), end_reason=RESTARTED)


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


@in_database
def lost(account_id):
    DeviceAccount.objects.filter(pk=account_id).update(is_lost=True)


def _size(message):
    def pick(name, low, high, default):
        value = message.get(name)
        return min(max(value, low), high) if type(value) is int else default

    return pick("columns", 20, 500, 80), pick("rows", 5, 200, 24)


class Live:
    """Một phiên đang mở, từ lúc nhận vé tới lúc đóng."""

    def __init__(self, session, known, session_key, size, receive, send):
        self.session, self.known, self.session_key = session, known, session_key
        self.account, self.size = session.account, size
        self.receive, self.send_raw = receive, send
        self.transport = self.shell = self.recorder = None
        self.typed_at, self.warned = time.monotonic(), False
        self.enable_until, self.tail = 0, b""
        self.is_over = threading.Event()

    async def tell(self, what, **data):
        text = json.dumps({"t": what, **data}, ensure_ascii=False)
        await self.send_raw({"type": "websocket.send", "text": text})

    async def next(self):
        """Gói tiếp theo của trình duyệt: bytes là phím bấm, dict là lệnh."""
        event = await self.receive()
        if event["type"] == "websocket.disconnect":
            raise Ended(LEFT)
        return parse(event)

    async def answer(self, kind):
        """Chờ người dùng trả lời một câu hỏi trước khi vào được thiết bị."""
        try:
            async with asyncio.timeout(ANSWER):
                while True:
                    message = await self.next()
                    if not isinstance(message, dict):
                        continue
                    if message.get("t") == "size":
                        self.size = _size(message)
                    elif message.get("t") == "stop":
                        raise Ended(CLOSED)
                    elif message.get("t") == kind:
                        return message
        except TimeoutError:
            raise Ended(f"Chờ {ANSWER} giây không thấy trả lời") from None

    async def secret(self, name):
        try:
            return await asyncio.to_thread(self.account.secret, name)
        except SecretLost:
            await lost(self.account.pk)
            raise Ended("Kho không còn mật khẩu này, nhập lại ở trang thiết bị") from None

    async def connect(self):
        address, port = self.session.device.mgmt_ip, self.account.port
        await self.tell("status", text=f"Đang nối tới {self.session.device}")
        known = (self.known.kind, self.known.fingerprint) if self.known else None
        try:
            self.transport = await asyncio.to_thread(
                ssh.reach, address, port, known, self.account.old_crypto
            )
        except ssh.HostKeyChanged as problem:
            await refuse(self.session, port, problem.fingerprint)
            raise Ended(
                "Đã dừng: khoá máy chủ SSH của thiết bị khác với lần xác nhận trước. "
                "Xem ở trang thiết bị"
            ) from None
        if not known:
            kind, fingerprint = ssh.fingerprint(self.transport)
            await self.tell("key", kind=kind, fingerprint=fingerprint)
            message = await self.answer("trust")
            # Phải đúng khoá vừa hiện, không nhận câu trả lời chung chung.
            if message.get("fingerprint") != fingerprint:
                raise Ended("Khoá xác nhận không khớp")
            await trust(self.session, port, kind, fingerprint)
        await self.log_in()

    async def log_in(self):
        kind, username = self.account.kind, self.account.username
        if kind != DeviceAccount.Kind.ASK:
            secret = {kind: await self.secret(kind)}
            return await asyncio.to_thread(ssh.login, self.transport, username, **secret)
        for tries in range(1, MAX_TRIES + 1):
            await self.tell("ask", username=username, wrong=tries > 1)
            password = (await self.answer("password")).get("password")
            try:
                if not isinstance(password, str) or not password:
                    raise ssh.LoginRefused("Chưa nhập mật khẩu")
                return await asyncio.to_thread(
                    ssh.login, self.transport, username, password=password
                )
            except ssh.LoginRefused:
                if tries == MAX_TRIES or not self.transport.is_active():
                    raise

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
                self.typed_at, self.warned = time.monotonic(), False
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

    async def guard(self):
        while True:
            await asyncio.sleep(TICK)
            self.recorder.flush()
            left = IDLE - (time.monotonic() - self.typed_at)
            if left <= 0:
                raise Ended(TIMED_OUT)
            if left <= IDLE_WARNING and not self.warned:
                self.warned = True
                await self.tell("idle", seconds=IDLE_WARNING)
            if reason := await must_stop(self.session.pk, self.session.user_id, self.session_key):
                raise Ended(reason)

    async def work(self):
        await self.connect()
        self.recorder = await asyncio.to_thread(recording.Writer, self.session, *self.size)
        await opened(self.session)
        self.shell = await asyncio.to_thread(ssh.open_shell, self.transport, *self.size)
        await self.tell("ready", enable=self.account.has_enable)
        self.typed_at = time.monotonic()
        queue = asyncio.Queue(maxsize=16)
        reader = (asyncio.get_running_loop(), queue)
        threading.Thread(target=self.read_shell, args=reader, daemon=True).start()
        async with asyncio.TaskGroup() as group:
            for part in (self.show(queue), self.listen(), self.guard()):
                group.create_task(part)

    async def run(self):
        """Trả về lý do kết thúc."""
        try:
            await self.work()
        except Exception as problem:
            return self.why(problem)
        finally:
            self.is_over.set()
            await asyncio.to_thread(self.close)

    def why(self, problem):
        while isinstance(problem, ExceptionGroup):
            problem = problem.exceptions[0]
        if isinstance(problem, Ended | ssh.SshProblem | VaultProblem):
            return str(problem)
        if isinstance(problem, SecretLost):
            return "Kho mật khẩu thiếu khoá mã hoá bản ghi, chạy lại kho-cau-hinh"
        if isinstance(problem, OSError):
            log.error("Phiên %s dừng: %s", self.session.pk, problem)
            return "Không ghi được bản ghi phiên, kiểm tra dung lượng ổ đĩa của VM"
        raise problem

    def close(self):
        # Đóng kết nối trước để luồng đọc dừng, bản ghi đóng sau cùng.
        if self.transport:
            self.transport.close()
        if self.recorder:
            try:
                self.recorder.close()
            except OSError:
                log.exception("Chưa đóng được bản ghi phiên %s", self.session.pk)


def parse(event):
    data, text = event.get("bytes"), event.get("text")
    if len(data or text or "") > BIGGEST:
        raise Ended("Dữ liệu gửi một lần quá lớn")
    if data is not None:
        return data
    try:
        message = json.loads(text or "")
    except ValueError:
        message = None
    if not isinstance(message, dict):
        raise Ended("Dữ liệu gửi lên không đúng")
    return message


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
    session = None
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
            reason = await Live(session, known, session_key, _size(hello), receive, send).run()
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
            await finish(session, reason)
    try:
        text = json.dumps({"t": "end", "text": reason}, ensure_ascii=False)
        await send({"type": "websocket.send", "text": text})
        await send({"type": "websocket.close", "code": 1000})
    except Exception:
        # Trình duyệt đã đóng trước thì không còn ai để báo.
        return None
