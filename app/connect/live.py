"""Phần chung của mọi phiên kết nối trong trình duyệt, chạy trong container cong.

Trình duyệt gửi khung chữ là lệnh JSON {"t": ...}. Chung cho mọi loại phiên:
    ticket {ticket, ...}             gói đầu tiên, bắt buộc
    trust {fingerprint}              đã so khoá máy chủ hoặc chứng chỉ, đồng ý
    password {password}              tài khoản loại "Hỏi mỗi lần, không lưu"
    stop
Máy chủ gửi khung chữ là một trong
    status {text}, key {kind, fingerprint}, ask {username, wrong}, ready, idle {seconds}, end {text}
    backup {ok, text}                có bản backup trước phiên này hay không
    blocked                          backup lỗi nên không mở, trang hiện nút Mở khẩn cấp
Phần riêng của từng loại nằm ở live_ssh.py, screen.py, live_rdp.py, live_web.py.
"""

import asyncio
import json
import logging
import time
from importlib import import_module

from asgiref.sync import sync_to_async
from django.conf import settings
from django.contrib.auth import HASH_SESSION_KEY, SESSION_KEY, get_user_model
from django.db import close_old_connections
from django.utils import timezone
from django.utils.crypto import constant_time_compare

from access.catalog import EDIT
from access.rights import is_ended, rights_of
from accounts.middleware import SIGNED_IN_AT
from audit.log import record
from audit.models import AuditEvent
from inventory.models import Device
from vault.client import SecretLost, VaultProblem
from vault.signals import host_key_changed

from . import gate
from .models import DeviceAccount, HostKey, Session

log = logging.getLogger("eve.cong")

IDLE = 15 * 60
IDLE_WARNING = 60
# Vài giây một lần: xem có người bấm ngắt, còn đăng nhập không, ghi nốt bản ghi.
TICK = 2
ANSWER = 90
MAX_TRIES = 3
BIGGEST = 64 * 1024

STOPPED = "Đã bấm ngắt từ trang Phiên kết nối"
SIGNED_OUT = "Đã đăng xuất EveSystem"
NO_RIGHT = "Tài khoản này không còn quyền kết nối tới thiết bị"
CLOSED = "Đã ngắt kết nối"
LEFT = "Trình duyệt đóng trang hoặc mất mạng"
TIMED_OUT = "Tự ngắt sau 15 phút không thao tác"
DEVICE_CLOSED = "Thiết bị đóng kết nối"
RESTARTED = "Cổng kết nối khởi động lại"


BACKUP_POLL = 0.5


class Ended(Exception):
    """Phiên kết thúc. Nội dung hiện cho người dùng, lưu vào lịch sử phiên."""


def in_database(work):
    """Mọi truy vấn của cổng chạy lần lượt trên một luồng, dùng chung một kết nối."""

    def run(*arguments, **named):
        close_old_connections()
        try:
            return work(*arguments, **named)
        finally:
            close_old_connections()

    return sync_to_async(run, thread_sensitive=True)


def may_connect(user, device):
    return rights_of(user).level("kn", device.site_id) >= EDIT


def login_of(session_key, user_id):
    """Người dùng nếu phiên đăng nhập này vẫn còn hiệu lực, cùng điều kiện với các trang khác."""
    store = import_module(settings.SESSION_ENGINE).SessionStore(session_key)
    data = store.load()
    if data.get(SESSION_KEY) != str(user_id):
        return None
    if time.time() - data.get(SIGNED_IN_AT, 0) > settings.SESSION_LIFETIME.total_seconds():
        return None
    user = get_user_model().objects.filter(pk=user_id, is_active=True).first()
    same = user and constant_time_compare(
        data.get(HASH_SESSION_KEY, ""), user.get_session_auth_hash()
    )
    return user if same and not is_ended(user, data.get(SIGNED_IN_AT, 0)) else None


@in_database
def trust(session, port, kind, fingerprint):
    HostKey.objects.create(
        device=session.device,
        port=port,
        protocol=session.kind,
        kind=kind,
        fingerprint=fingerprint,
        confirmed_by=session.user,
    )
    text = f"Xác nhận {session.proof_name} của {session.device}, cổng {port}: {fingerprint}"
    record(AuditEvent.Action.CONNECT, text, obj=session.device, actor=session.user, ip=session.ip)


@in_database
def refuse(session, port, fingerprint):
    HostKey.objects.filter(device=session.device, port=port).update(
        refused=fingerprint, refused_at=timezone.now()
    )
    text = f"Từ chối nối tới {session.device}: {session.proof_name} đã đổi, thấy {fingerprint}"
    record(AuditEvent.Action.CONNECT, text, obj=session.device, actor=session.user, ip=session.ip)
    host_key_changed.send(sender=Session, device=session.device, name=session.proof_name)


@in_database
def opened(session, has_recording):
    Session.objects.filter(pk=session.pk).update(
        has_recording=has_recording, entered_at=timezone.now()
    )
    name = f" bằng {session.username}" if session.username else ""
    text = f"Mở {session}{name}, lý do: {session.why}"
    if session.emergency:
        text = f"MỞ KHẨN CẤP, không có backup trước ({session.emergency}). {text}"
    record(AuditEvent.Action.CONNECT, text, obj=session, actor=session.user, ip=session.ip)


@in_database
def finish(session, reason, was_in=False):
    """was_in: đã vào được thiết bị, phải đọc lại cấu hình xem có đổi gì."""
    ended = timezone.now()
    Session.objects.filter(pk=session.pk, ended_at=None).update(ended_at=ended, end_reason=reason)
    text = f"Đóng {session}: {reason}"
    record(AuditEvent.Action.CONNECT, text, obj=session, actor=session.user, ip=session.ip)
    if was_in:
        gate.after(session)


ask_backup = in_database(gate.before)


@in_database
def backup_state(run):
    run.refresh_from_db(fields=["done_at", "result", "error"])
    return run.done_at is not None


@in_database
def must_stop(session_id, user_id, session_key):
    if Session.objects.filter(pk=session_id, stop_asked=True).exists():
        return STOPPED
    if (user := login_of(session_key, user_id)) is None:
        return SIGNED_OUT
    device = Device.objects.get(sessions=session_id)
    return "" if may_connect(user, device) else NO_RIGHT


@in_database
def lost(account_id):
    DeviceAccount.objects.filter(pk=account_id).update(is_lost=True)


class Live:
    """Một phiên đang mở, từ lúc nhận vé tới lúc đóng."""

    # Lỗi có nội dung hiện thẳng cho người dùng.
    PROBLEMS = (Ended, VaultProblem)
    REFUSED = ()

    def __init__(self, session, known, session_key, hello, receive, send):
        self.session, self.known, self.session_key = session, known, session_key
        self.account = session.account
        self.receive, self.send_raw = receive, send
        self.typed_at, self.warned = time.monotonic(), False
        self.was_in = False

    async def tell(self, what, **data):
        text = json.dumps({"t": what, **data}, ensure_ascii=False)
        await self.send_raw({"type": "websocket.send", "text": text})

    async def next(self):
        """Gói tiếp theo của trình duyệt: bytes hoặc dict."""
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
                    self.heard(message)
                    if message.get("t") == "stop":
                        raise Ended(CLOSED)
                    if message.get("t") == kind:
                        return message
        except TimeoutError:
            raise Ended(f"Chờ {ANSWER} giây không thấy trả lời") from None

    def heard(self, message):
        """Lệnh tới trong lúc đang chờ trả lời câu khác."""

    async def secret(self, name):
        try:
            return await asyncio.to_thread(self.account.secret, name)
        except SecretLost:
            await lost(self.account.pk)
            raise Ended("Kho không còn mật khẩu này, nhập lại ở trang thiết bị") from None

    async def confirm(self, kind, fingerprint, **more):
        """Lần đầu tới thiết bị: phải có người so dấu vân tay rồi mới gửi mật khẩu."""
        await self.tell("key", kind=kind, fingerprint=fingerprint, **more)
        message = await self.answer("trust")
        # Phải đúng khoá vừa hiện, không nhận câu trả lời chung chung.
        if message.get("fingerprint") != fingerprint:
            raise Ended("Dấu vân tay xác nhận không khớp")
        await trust(self.session, self.session.port, kind, fingerprint)

    async def changed(self, fingerprint):
        await refuse(self.session, self.session.port, fingerprint)
        raise Ended(
            f"Đã dừng: {self.session.proof_name} của thiết bị khác với lần xác nhận trước. "
            "Xem ở trang thiết bị"
        )

    async def backup(self):
        """Chưa có bản backup vừa lấy thì chưa vào thiết bị. Trả về có phải chờ hay không."""
        if self.session.emergency:
            await self.tell("backup", ok=False, text="Mở khẩn cấp, không có backup trước phiên này")
            return False
        if (run := await ask_backup(self.session)) is None:
            text = "Chưa khai tài khoản Backup nên không có backup trước phiên này"
            await self.tell("backup", ok=False, text=text)
            return False
        if waited := run.done_at is None:
            await self.tell("status", text="Đang backup trước khi vào thiết bị")
            await self.wait_for(run)
        if not run.is_good:
            await self.tell("blocked")
            raise Ended(f"Chưa backup được nên chưa mở phiên. {run.error or gate.NO_ANSWER}")
        at = timezone.localtime(run.done_at)
        await self.tell("backup", ok=True, text=f"Đã có bản backup lúc {at:%H:%M:%S}")
        return waited

    async def wait_for(self, run):
        """Vừa chờ backup vừa nghe trình duyệt, để nút Ngắt kết nối bấm được ngay."""

        async def poll():
            until = time.monotonic() + gate.WAIT.total_seconds()
            while not await backup_state(run) and time.monotonic() < until:
                await asyncio.sleep(BACKUP_POLL)

        async def listen():
            while True:
                message = await self.next()
                if isinstance(message, dict):
                    self.heard(message)
                    if message.get("t") == "stop":
                        raise Ended(CLOSED)

        polling, hearing = asyncio.create_task(poll()), asyncio.create_task(listen())
        try:
            done, _ = await asyncio.wait((polling, hearing), return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        finally:
            polling.cancel()
            hearing.cancel()
            await asyncio.gather(polling, hearing, return_exceptions=True)

    async def enter(self, has_recording):
        self.was_in = True
        await opened(self.session, has_recording)

    async def ask_password(self, attempt):
        """attempt: hàm async nhận mật khẩu, báo lỗi REFUSED thì được nhập lại."""
        for tries in range(1, MAX_TRIES + 1):
            await self.tell("ask", username=self.account.username, wrong=tries > 1)
            password = (await self.answer("password")).get("password")
            try:
                if isinstance(password, str) and password:
                    return await attempt(password)
            except self.REFUSED:
                if tries == MAX_TRIES:
                    raise
        raise Ended("Chưa nhập mật khẩu")

    def touch(self):
        self.typed_at, self.warned = time.monotonic(), False

    def each_tick(self):
        """Việc làm vài giây một lần khi phiên đang mở."""

    async def guard(self):
        while True:
            await asyncio.sleep(TICK)
            self.each_tick()
            left = IDLE - (time.monotonic() - self.typed_at)
            if left <= 0:
                raise Ended(TIMED_OUT)
            if left <= IDLE_WARNING and not self.warned:
                self.warned = True
                await self.tell("idle", seconds=IDLE_WARNING)
            if reason := await must_stop(self.session.pk, self.session.user_id, self.session_key):
                raise Ended(reason)

    async def work(self):
        raise NotImplementedError

    async def run(self):
        """Trả về lý do kết thúc."""
        try:
            await self.work()
        except Exception as problem:
            return self.why(problem)
        finally:
            await self.close()

    def why(self, problem):
        while isinstance(problem, ExceptionGroup):
            problem = problem.exceptions[0]
        if isinstance(problem, self.PROBLEMS):
            return str(problem)
        if isinstance(problem, SecretLost):
            return "Kho mật khẩu thiếu khoá mã hoá bản ghi, chạy lại kho-cau-hinh"
        if isinstance(problem, OSError):
            log.error("Phiên %s dừng: %s", self.session.pk, problem)
            return "Không ghi được bản ghi phiên, kiểm tra dung lượng ổ đĩa của VM"
        raise problem

    async def close(self):
        """Dọn mọi thứ đã mở, chạy cả khi phiên hỏng giữa chừng."""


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
