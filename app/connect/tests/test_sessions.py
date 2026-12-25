import asyncio
import io
import json
import tempfile
import time
from base64 import b64encode
from datetime import timedelta
from unittest import mock

import paramiko
from asgiref.sync import async_to_sync, sync_to_async
from asgiref.testing import ApplicationCommunicator
from django.conf import settings
from django.test import override_settings
from django.utils import timezone

from accounts.tests.helpers import code_for
from alerts.models import Message
from audit.models import AuditEvent
from connect import gateway, live, recording, ssh, tickets
from connect.models import ConnectSettings, DeviceAccount, HostKey, Session
from core.tests.containers import gate_thread
from eve.asgi import application
from vault import filekey
from work.models import Task

from .device import ENABLE, PASSWORD, USER, FakeDevice
from .test_accounts import READ, ConnectTestCase, ssh_key

ADMIN = {"purpose": "admin", "username": USER, "password": PASSWORD}


class SessionTestCase(ConnectTestCase):
    def setUp(self):
        super().setUp()
        self.switch = FakeDevice(self)
        self.fw.mgmt_ip = "127.0.0.1"
        # Thiết bị mạng thì phải có backup mới vào được, phần đó nằm ở test_gate.
        self.fw.kind = "server"
        self.fw.save()
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.enterContext(override_settings(RECORDING_ROOT=root.name))
        filekey.forget()
        # Bài thử chạy trong một giao dịch, đóng kết nối là mất hết dữ liệu.
        self.enterContext(mock.patch.object(live, "close_old_connections", gate_thread()))
        self.vault.data[filekey.KEY_PATH] = b64encode(b"k" * 32).decode()
        self.new = f"/thiet-bi/{self.fw.pk}/ssh"

    def add_admin(self, **data):
        self.client.post(f"{self.url}/them", READ | ADMIN | {"port": self.switch.port} | data)
        return DeviceAccount.objects.get(purpose="admin")

    def ask(self, **data):
        """Mở trang xin phiên, trả về phản hồi của lần gửi biểu mẫu."""
        account = DeviceAccount.objects.get(purpose="admin")
        self.clear_wait()
        fields = {"account": account.pk, "reason": "dinh-ky", "code": code_for(self.device)}
        return self.client.post(self.new, fields | data)

    def new_session(self, **data):
        self.assertEqual(self.ask(**data).status_code, 302)
        return Session.objects.latest("asked_at")

    def ticket(self, session):
        return self.client.post(f"/cong/phien/{session.pk}/ve").json()["ticket"]

    def knows_key(self, fingerprint=None):
        return HostKey.objects.create(
            device=self.fw,
            port=self.switch.port,
            kind=self.switch.host_key.get_name(),
            fingerprint=fingerprint or self.switch.host_key.fingerprint,
            confirmed_by=self.user,
        )

    def run_browser(self, session, script=None, **options):
        """script: hàm async nhận Browser. Trả về lý do phiên kết thúc."""
        ticket = options.pop("ticket", None) or self.ticket(session)

        async def play():
            browser = Browser(self, session, **options)
            self.assertEqual(await browser.open(ticket), "websocket.accept")
            if script:
                await script(browser)
            reason = (await browser.hear("end"))["text"]
            await browser.wait(5)
            return reason

        reason = self.loop_run(play)
        session.refresh_from_db()
        return reason

    def loop_run(self, play):
        return async_to_sync(play)()


class Browser(ApplicationCommunicator):
    """Phía trình duyệt của WebSocket."""

    def __init__(self, case, session, origin=None):
        cookie = case.client.cookies[settings.SESSION_COOKIE_NAME].value
        origin = settings.CSRF_TRUSTED_ORIGINS[0] if origin is None else origin
        headers = [
            (b"cookie", f"{settings.SESSION_COOKIE_NAME}={cookie}".encode()),
            (b"origin", origin.encode()),
        ]
        path = f"/cong/phien/{session.pk}/noi"
        super().__init__(application, {"type": "websocket", "path": path, "headers": headers})
        self.text = b""

    async def open(self, ticket=None):
        await self.send_input({"type": "websocket.connect"})
        answer = await self.receive_output(5)
        if ticket is not None:
            await self.say("ticket", ticket=ticket, columns=100, rows=30)
        return answer["type"]

    async def say(self, kind, **data):
        text = json.dumps({"t": kind, **data})
        await self.send_input({"type": "websocket.receive", "text": text})

    async def type(self, data):
        await self.send_input({"type": "websocket.receive", "bytes": data})

    async def hear(self, kind):
        """Đọc tới lệnh này. Gặp end sớm hơn thì trả về luôn để bài thử thấy lý do."""
        while True:
            event = await self.receive_output(10)
            if event.get("bytes"):
                self.text += event["bytes"]
            elif event.get("text"):
                message = json.loads(event["text"])
                if message["t"] in (kind, "end"):
                    return message

    async def see(self, wanted):
        while wanted not in self.text:
            event = await self.receive_output(10)
            self.text += event.get("bytes") or b""


class AskTests(SessionTestCase):
    def test_reason_is_required_and_proof_lasts_fifteen_minutes(self):
        self.add_admin()
        self.assertContains(self.ask(reason=""), "field-error")
        self.assertContains(self.ask(reason="khac"), "Ghi rõ lý do")
        self.assertContains(self.ask(reason="viec"), "Chọn việc đang xử lý")
        self.assertContains(self.ask(code="000000"), "Mã chưa đúng")
        self.assertFalse(Session.objects.exists())
        session = self.new_session(reason="khac", reason_text="Xem VPN")
        self.assertEqual((session.why, session.username), ("Xem VPN", USER))
        self.assertContains(self.client.get(self.new), "không hỏi lại")
        self.new_session(code="")
        later = time.time() + 15 * 60
        with mock.patch("accounts.proof.time.time", return_value=later):
            self.assertContains(self.ask(code=""), "Nhập mã 6 số")

    def test_setting_can_ask_every_time(self):
        self.add_admin()
        self.new_session()
        self.client.post("/cai-dat/ket-noi", {"ask": "moi"})
        self.assertEqual(ConnectSettings.load().ask, "moi")
        self.assertContains(self.ask(code=""), "Nhập mã 6 số")

    def test_only_super_admin(self):
        self.add_admin()
        session = self.new_session()
        self.set_admin(False)
        for url in (self.new, "/phien-ket-noi", session.get_absolute_url(), "/cai-dat/ket-noi"):
            self.assertEqual(self.client.get(url).status_code, 403, url)
        self.assertEqual(self.client.post(f"/cong/phien/{session.pk}/ve").status_code, 403)

    def test_page_allows_only_its_own_style(self):
        self.add_admin()
        page = self.client.get(self.new_session().get_absolute_url())
        policy = page["Content-Security-Policy"]
        self.assertIn(f"style-src 'self' 'nonce-{page.context['nonce']}';", policy)
        self.assertNotIn("unsafe", policy)
        self.assertContains(page, 'data-live-send="03"')

    def test_note_goes_to_the_work_log(self):
        self.add_admin()
        session = self.new_session()
        self.client.post(f"/phien-ket-noi/{session.pk}/ghi", {"text": "VPN thông"})
        self.client.post(f"/phien-ket-noi/{session.pk}/ghi", {"text": "Trễ 12 ms"})
        task = Task.objects.get()
        self.assertEqual((task.result, task.device), ("VPN thông\nTrễ 12 ms", self.fw))
        task.close(self.user)
        self.client.post(f"/phien-ket-noi/{session.pk}/ghi", {"text": "Xem lại"})
        self.assertEqual(task.notes.get().text, "Xem lại")
        self.assertContains(
            self.client.post(f"/phien-ket-noi/{session.pk}/ghi", {"text": ""}), "Chưa ghi"
        )


class GatewayTests(SessionTestCase):
    def test_first_time_asks_to_trust_then_records_everything(self):
        self.add_admin()
        session = self.new_session()

        async def script(browser):
            key = await browser.hear("key")
            self.assertEqual(key["fingerprint"], self.switch.host_key.fingerprint)
            self.assertEqual(self.switch.tried, [])
            await browser.say("trust", fingerprint=key["fingerprint"])
            self.assertEqual((await browser.hear("ready"))["t"], "ready")
            await browser.see(b"sw1>")
            await browser.type("hỏi".encode())
            await browser.see("hỏi".encode())
            await browser.say("size", columns=120, rows=40)
            await browser.type(b"\rexit\r")

        self.assertEqual(self.run_browser(session, script), live.DEVICE_CLOSED)
        self.assertEqual(self.switch.sizes, [(100, 30), (120, 40)])
        self.assertEqual(HostKey.objects.get().confirmed_by, self.user)
        self.assertTrue(session.ended_at and session.has_recording)
        self.assertTrue(session.started_at < session.entered_at < session.ended_at)
        stored = recording.path_of(session).read_bytes()
        self.assertNotIn(b"sw1", stored)
        frames = list(recording.read(session))
        text = b"".join(data for kind, _, data in frames if kind == recording.OUTPUT).decode()
        self.assertIn("Chào anh\r\nsw1>hỏi", text)
        self.assertEqual(frames[-1][0], recording.END)
        logs = list(
            AuditEvent.objects.filter(action="connect").order_by("id").values_list("summary")
        )
        self.assertEqual(len(logs), 3)
        self.assertNotIn(PASSWORD, str(logs))
        data = self.client.get(f"/cong/phien/{session.pk}/ban-ghi/du-lieu").content
        self.assertIn("Chào anh".encode(), data)
        self.assertContains(self.client.get("/phien-ket-noi"), "Thiết bị đóng kết nối")
        self.assertContains(self.client.get(f"/cong/phien/{session.pk}/ban-ghi"), "Bản ghi SSH tới")

    def test_changed_host_key_stops_before_the_password_is_sent(self):
        self.add_admin()
        self.knows_key("SHA256:khac")
        session = self.new_session()

        async def script(browser):
            pass

        self.assertIn("khoá máy chủ SSH", self.run_browser(session, script))
        self.assertEqual((self.switch.tried, session.has_recording), ([], False))
        key = HostKey.objects.get()
        self.assertEqual(key.refused, self.switch.host_key.fingerprint)
        self.assertIn("đã đổi", Message.objects.latest("pk").subject)
        self.assertContains(self.client.get(self.url[:-10]), "SSH lạ")
        self.client.post(f"/thiet-bi/{self.fw.pk}/khoa-ssh/{key.pk}/bo")
        self.assertFalse(HostKey.objects.exists())

    def test_ticket_works_once_for_its_owner_and_session_only(self):
        self.add_admin()
        self.knows_key()
        session, other = self.new_session(), self.new_session()

        async def leave(browser):
            await browser.hear("ready")
            await browser.say("stop")

        async def nothing(browser):
            pass

        ticket = self.ticket(session)
        self.assertIn("Vé", self.run_browser(other, nothing, ticket=ticket))
        self.assertIn("Vé", self.run_browser(session, nothing, ticket=ticket))
        with mock.patch.object(tickets, "SECONDS", 0):
            old = self.ticket(session)
        self.assertIn("Vé", self.run_browser(session, nothing, ticket=old))
        spare = self.ticket(session)
        self.assertEqual(self.run_browser(session, leave), live.CLOSED)
        self.assertIn("đã mở rồi", self.run_browser(session, nothing, ticket=spare))
        self.assertEqual(self.client.post(f"/cong/phien/{session.pk}/ve").status_code, 409)

    def test_other_sites_cannot_connect(self):
        self.add_admin()
        session = self.new_session()

        async def play():
            for origin in ("https://xau.example", ""):
                browser = Browser(self, session, origin=origin)
                self.assertEqual(await browser.open(), "websocket.close")
                await browser.wait(5)

        self.loop_run(play)

    def test_wrong_password_and_ask_each_time(self):
        self.add_admin(password="sai")
        self.knows_key()

        async def nothing(browser):
            pass

        self.assertIn("không nhận tên", self.run_browser(self.new_session(), nothing))
        account = DeviceAccount.objects.get(purpose="admin")
        fields = READ | ADMIN | {"port": self.switch.port, "kind": "ask", "password": ""}
        self.client.post(account.get_absolute_url(), fields)

        async def script(browser):
            self.assertFalse((await browser.hear("ask"))["wrong"])
            await browser.say("password", password="sai")
            self.assertTrue((await browser.hear("ask"))["wrong"])
            await browser.say("password", password=PASSWORD)
            await browser.hear("ready")
            await browser.say("stop")

        self.assertEqual(self.run_browser(self.new_session(), script), live.CLOSED)

    def test_enable_is_typed_by_the_gateway_only_when_asked(self):
        self.add_admin(has_enable="on", enable=ENABLE)
        self.knows_key()

        async def script(browser):
            await browser.hear("ready")
            await browser.see(b"sw1>")
            await browser.say("enable")
            await browser.see(b"sw1#")
            self.assertNotIn(ENABLE.encode(), browser.text)
            # Gõ enable bằng tay thì không điền hộ.
            await browser.type(b"enable\r")
            await asyncio.sleep(0.3)
            await browser.say("stop")

        self.run_browser(self.new_session(), script)
        self.assertEqual(self.switch.typed, b"enable\r" + ENABLE.encode() + b"\renable\r")

    def test_stop_logout_and_idle_end_the_session(self):
        self.add_admin()
        self.knows_key()
        self.enterContext(mock.patch.object(live, "TICK", 0.05))

        async def wait(browser):
            await browser.hear("ready")

        def after(work):
            async def script(browser):
                await browser.hear("ready")
                await sync_to_async(work)()

            return script

        stop = after(lambda: self.client.post("/phien-ket-noi/ngat-het"))
        self.assertEqual(self.run_browser(self.new_session(), stop), live.STOPPED)
        with mock.patch.object(live, "IDLE", 0.1):
            self.assertEqual(self.run_browser(self.new_session(), wait), live.TIMED_OUT)
        out = after(lambda: self.client.post("/dang-xuat"))
        self.assertEqual(self.run_browser(self.new_session(), out), live.SIGNED_OUT)

    def test_no_recording_no_session(self):
        self.add_admin()
        self.knows_key()
        del self.vault.data[filekey.KEY_PATH]

        async def nothing(browser):
            pass

        self.assertIn("khoá mã hoá bản ghi", self.run_browser(self.new_session(), nothing))
        self.assertEqual(self.switch.sizes, [])

    def test_leftovers_and_old_recordings(self):
        self.add_admin()
        session = self.new_session()
        old = timezone.now() - timedelta(days=91)
        Session.objects.filter(pk=session.pk).update(
            started_at=old, asked_at=old, has_recording=True
        )
        session.refresh_from_db()
        recording.Writer(session, 80, 24).close()
        self.loop_run(gateway.close_leftovers)
        self.loop_run(gateway.forget_old_recordings)
        self.assertFalse(recording.path_of(session).exists())
        session.refresh_from_db()
        self.assertEqual((session.end_reason, session.has_recording), (live.RESTARTED, False))


class RecordingTests(SessionTestCase):
    def test_changed_file_is_noticed(self):
        self.add_admin()
        session = self.new_session()
        writer = recording.Writer(session, 80, 24)
        for text in (b"mot", b"hai"):
            writer.write(text)
            writer.flush()
        writer.close()
        path = recording.path_of(session)
        good = path.read_bytes()
        self.assertEqual([d for k, _, d in recording.read(session) if k == b"o"], [b"mot", b"hai"])
        path.write_bytes(good[:60] + bytes([good[60] ^ 1]) + good[61:])
        with self.assertRaises(recording.RecordingBroken):
            list(recording.read(session))
        # Mất điện: file cụt, phần trước vẫn đọc được nhưng không có khung kết thúc.
        path.write_bytes(good[:-10])
        self.assertNotIn(recording.END, [kind for kind, _, _ in recording.read(session)])


class SshTests(SessionTestCase):
    def test_old_devices_need_a_switch_that_is_off_by_default(self):
        old = FakeDevice(self, old=True)
        with self.assertRaisesMessage(ssh.SshProblem, "thuật toán mã hoá cũ"):
            ssh.reach("127.0.0.1", old.port)
        transport = ssh.reach("127.0.0.1", old.port, old_crypto=True)
        self.addCleanup(transport.close)
        self.assertEqual(ssh.fingerprint(transport), ("ssh-rsa", old.host_key.fingerprint))
        ssh.login(transport, USER, password=PASSWORD)

    def test_key_login_and_clear_problems(self):
        text = ssh_key()
        self.switch.client_key = paramiko.Ed25519Key.from_private_key(io.StringIO(text))
        transport = ssh.reach("127.0.0.1", self.switch.port)
        self.addCleanup(transport.close)
        ssh.login(transport, USER, key=text)
        self.switch.close()
        with self.assertRaisesMessage(ssh.SshProblem, "từ chối cổng"):
            ssh.reach("127.0.0.1", self.switch.port)
