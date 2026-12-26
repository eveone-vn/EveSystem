import asyncio
from unittest import mock

from asgiref.sync import sync_to_async
from asgiref.testing import ApplicationCommunicator
from django.test import SimpleTestCase

from alerts.models import Message
from audit.models import AuditEvent
from connect import live, rdp
from connect.models import DeviceAccount, HostKey, Session
from eve.asgi import application

from .rdp_device import PASSWORD, USER, FakeWindows
from .test_accounts import READ
from .test_sessions import SessionTestCase

ADMIN = {"purpose": "admin", "protocol": "rdp", "username": f"CONGTY\\{USER}"}
PRESS = b"\x04\x04\x00\x1e"


def first_packet(protocol=rdp.TLS):
    """Gói MCS đầu tiên của trình duyệt, chỉ có phần cổng quan tâm."""
    core = b"\x01\xc0\xd8\x00" + bytes(208) + protocol.to_bytes(4, "little")
    return b"\x03\x00" + (len(core) + 11).to_bytes(2) + b"\x02\xf0\x80\x7f\x65\x01\xc0" + core


def cleanpath(key):
    token = rdp.marked(3, rdp.der(0x0C, key.encode()))
    ask = rdp.marked(6, rdp.octets(rdp.request(rdp.TLS)))
    return rdp.sequence(rdp.marked(0, rdp.number(rdp.CLEANPATH)), token, ask)


class RdpTestCase(SessionTestCase):
    options = {}

    def setUp(self):
        super().setUp()
        self.windows = FakeWindows(self, **self.options)

    def add_admin(self, **data):
        fields = READ | ADMIN | {"password": PASSWORD, "port": self.windows.port} | data
        self.client.post(f"{self.url}/them", fields)
        return DeviceAccount.objects.get(purpose="admin")

    def knows_certificate(self, fingerprint=None):
        return HostKey.objects.create(
            device=self.fw,
            port=self.windows.port,
            protocol="rdp",
            kind="Chứng chỉ RDP",
            fingerprint=fingerprint or self.windows.fingerprint,
            confirmed_by=self.user,
        )

    async def screen(self, browser, session, key):
        """WebSocket thứ hai, chỉ mang màn hình."""
        scope = browser.scope | {"path": f"/cong/phien/{session.pk}/man-hinh"}
        screen = ApplicationCommunicator(application, scope)
        await screen.send_input({"type": "websocket.connect"})
        await screen.receive_output(5)
        await screen.send_input({"type": "websocket.receive", "bytes": cleanpath(key)})
        return screen, await screen.receive_output(5)


class AccountTests(RdpTestCase):
    def test_remote_desktop_is_only_for_admin_with_a_password(self):
        self.client.post(
            f"{self.url}/them", READ | ADMIN | {"port": "", "has_enable": "on", "old_crypto": "on"}
        )
        account = DeviceAccount.objects.get()
        self.assertEqual((account.protocol, account.port), ("rdp", 3389))
        self.assertFalse(account.has_enable or account.old_crypto)
        page = self.client.get(self.url[:-10])
        self.assertContains(page, "Mở Remote Desktop")
        self.assertNotContains(page, "Mở SSH")
        self.client.post(f"{self.url}/them", READ | {"protocol": "rdp", "port": ""})
        account = DeviceAccount.objects.get(purpose="read")
        self.assertEqual((account.protocol, account.port), ("ssh", 22))
        self.assertContains(self.client.get(self.url[:-10]), "Mở SSH")
        page = self.client.get(f"{self.new}?bang=rdp")
        self.assertContains(page, "Mở Remote Desktop tới")
        self.assertNotContains(page, "Đọc cấu hình: ")

    def test_key_login_is_refused(self):
        page = self.client.post(f"{self.url}/them", READ | ADMIN | {"kind": "key", "key": "x"})
        self.assertContains(page, "Remote Desktop chỉ đăng nhập bằng mật khẩu")

    def test_windows_server_gets_remote_desktop_first(self):
        self.fw.firmware = "Windows Server 2022"
        self.fw.save()
        form = self.client.get(f"{self.url}/them").context["form"]
        self.assertEqual((form["purpose"].value(), form["protocol"].value()), ("admin", "rdp"))


class GatewayTests(RdpTestCase):
    def test_first_time_asks_to_trust_then_carries_the_screen(self):
        self.add_admin()
        session = self.new_session()
        page = self.client.get(session.get_absolute_url())
        policy = page.headers["Content-Security-Policy"]
        self.assertIn("script-src 'self' 'wasm-unsafe-eval';", policy)
        self.assertNotIn("unsafe-inline", policy)
        self.assertNotIn("'unsafe-eval'", policy)
        self.assertNotContains(page, PASSWORD)

        async def script(browser):
            key = await browser.hear("key")
            self.assertEqual(key["fingerprint"], self.windows.fingerprint)
            self.assertEqual(len(key["thumbprint"]), 40)
            self.assertEqual(self.windows.logins, [])
            await browser.say("trust", fingerprint=key["fingerprint"])
            ready = await browser.hear("ready")
            self.assertEqual(set(ready), {"t", "key"})
            screen, answer = await self.screen(browser, session, ready["key"])
            found = rdp.fields(answer["bytes"])
            self.assertIn(rdp.confirm(rdp.TLS, 0x1F), found[6])
            packet = first_packet()
            # Gói bị cắt đôi trên đường đi vẫn phải ghép đúng.
            for part in (packet[:50], packet[50:] + PRESS):
                await screen.send_input({"type": "websocket.receive", "bytes": part})
            back = b""
            while len(back) < len(packet) + len(PRESS):
                back += (await screen.receive_output(5))["bytes"]
            self.assertEqual(back, first_packet(rdp.HYBRID_EX) + PRESS)
            await browser.say("stop")
            self.assertEqual((await screen.receive_output(5))["type"], "websocket.close")

        self.assertEqual(self.run_browser(session, script), live.CLOSED)
        self.assertEqual(self.windows.logins, [("CONGTY", USER, PASSWORD)])
        self.assertEqual((session.has_recording, HostKey.objects.get().protocol), (False, "rdp"))
        texts = " ".join(AuditEvent.objects.values_list("summary", flat=True))
        self.assertIn("Xác nhận chứng chỉ RDP", texts)
        self.assertNotIn(PASSWORD, texts)

    def test_changed_certificate_stops_before_the_password_is_sent(self):
        self.add_admin()
        key = self.knows_certificate("AA" * 32)
        self.assertIn("chứng chỉ RDP", self.run_browser(self.new_session()))
        self.assertEqual((self.windows.logins, self.windows.refused), ([], 0))
        key.refresh_from_db()
        self.assertEqual(key.refused, self.windows.fingerprint)
        self.assertIn("chứng chỉ RDP", Message.objects.latest("pk").subject)

    def test_wrong_password_and_ask_each_time(self):
        self.add_admin(password="sai")
        self.knows_certificate()
        self.assertEqual(self.run_browser(self.new_session()), rdp.REFUSED)
        DeviceAccount.objects.update(kind="ask")

        async def script(browser):
            self.assertFalse((await browser.hear("ask"))["wrong"])
            await browser.say("password", password="sai")
            self.assertTrue((await browser.hear("ask"))["wrong"])
            await browser.say("password", password=PASSWORD)
            self.assertEqual((await browser.hear("ready"))["t"], "ready")
            await browser.say("broken")

        self.assertIn("không mở được màn hình", self.run_browser(self.new_session(), script))
        self.assertEqual((self.windows.refused, len(self.windows.logins)), (2, 1))

    def test_locked_account_is_not_tried_again(self):
        self.windows.status = 0xC0000234
        self.add_admin(kind="ask", password="")
        self.knows_certificate()

        async def script(browser):
            await browser.hear("ask")
            await browser.say("password", password="sai")

        self.assertIn("đang bị khoá", self.run_browser(self.new_session(), script))
        self.assertEqual(self.windows.refused, 1)

    def test_screen_key_works_once_for_its_session(self):
        self.add_admin()
        self.knows_certificate()
        session, other = self.new_session(), self.new_session()

        async def script(browser):
            key = (await browser.hear("ready"))["key"]
            for target, token in ((session, "sai"), (other, key), (session, key)):
                _, answer = await self.screen(browser, target, token)
                self.assertEqual((answer["type"], answer["code"]), ("websocket.close", 1008))

        with mock.patch("connect.screen.SCREEN", 0.5):
            self.assertIn("không mở được màn hình", self.run_browser(session, script))
        self.assertEqual(self.windows.received, b"")

    def test_only_typing_counts_as_use(self):
        self.add_admin()
        self.knows_certificate()
        session = self.new_session()

        async def script(browser):
            screen, _ = await self.screen(browser, session, (await browser.hear("ready"))["key"])
            await screen.send_input({"type": "websocket.receive", "bytes": first_packet()})
            for _ in range(6):
                # Trình duyệt tự báo đã vẽ xong khung hình, không phải người dùng.
                quiet = b"\x03\x00\x00\x08\x02\xf0\x80\x00"
                await screen.send_input({"type": "websocket.receive", "bytes": quiet})
                await asyncio.sleep(0.1)

        with mock.patch.multiple(live, TICK=0.05, IDLE=0.5):
            self.assertEqual(self.run_browser(session, script), live.TIMED_OUT)

    def test_bad_data_from_the_browser_ends_the_session(self):
        self.add_admin()
        self.knows_certificate()
        session = self.new_session()

        async def script(browser):
            screen, _ = await self.screen(browser, session, (await browser.hear("ready"))["key"])
            await screen.send_input({"type": "websocket.receive", "bytes": b"\x03\x00\x00\x08mmmm"})

        self.assertIn("không đúng", self.run_browser(session, script))
        self.assertEqual(self.windows.received, b"")

    def test_logout_closes_the_screen(self):
        self.add_admin()
        self.knows_certificate()
        session = self.new_session()

        async def script(browser):
            screen, _ = await self.screen(browser, session, (await browser.hear("ready"))["key"])
            await sync_to_async(self.client.session.flush)()
            self.assertEqual((await screen.receive_output(5))["type"], "websocket.close")

        with mock.patch.object(live, "TICK", 0.05):
            self.assertEqual(self.run_browser(session, script), live.SIGNED_OUT)
        self.assertFalse(Session.objects.live().exists())


class ServerTests(RdpTestCase):
    """Các kiểu máy chủ không được nối, hoặc nối nhưng không được giao mật khẩu."""

    def reason(self, **changes):
        for name, value in changes.items():
            setattr(self.windows, name, value)
        return self.run_browser(self.new_session())

    def setUp(self):
        super().setUp()
        self.add_admin()
        self.knows_certificate()

    def test_refused_servers(self):
        self.assertIn("Network Level Authentication", self.reason(protocol=rdp.TLS))
        self.assertIn("bản vá CredSSP", self.reason(protocol=rdp.HYBRID, version=4))
        self.assertIn("giả mạo", self.reason(version=6, is_fake=True))
        self.assertEqual(self.windows.logins, [])
        self.assertIn("chưa được phép", self.reason(protocol=rdp.HYBRID_EX, is_fake=False, early=5))
        self.windows.close()
        self.assertIn("từ chối cổng", self.reason())


class ClipboardTests(SimpleTestCase):
    def test_clipboard_channel_is_renamed_only_when_not_allowed(self):
        first = first_packet() + b"cliprdr\0rdpsnd\0\0"
        first = first[:2] + len(first).to_bytes(2) + first[4:]
        for can_copy in (True, False):
            sent, _ = rdp.Outgoing(rdp.TLS, can_copy).feed(first)
            self.assertEqual(b"cliprdr" in sent, can_copy)
            self.assertEqual((len(sent), b"rdpsnd" in sent), (len(first), True))
