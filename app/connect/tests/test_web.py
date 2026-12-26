"""Phiên trang quản trị: trình duyệt riêng chỉ tới được đúng thiết bị đang mở."""

import asyncio
import time
from unittest import mock

from asgiref.testing import ApplicationCommunicator
from django.test import SimpleTestCase

from access.tests.helpers import hire, role_of
from accounts.proof import PROVED_AT
from accounts.tests.helpers import code_for
from audit.models import AuditEvent
from connect import live, web
from connect.live_web import CLOSED_BROWSER, _size
from connect.models import HostKey, Session
from eve.asgi import application

from .test_sessions import SessionTestCase
from .web_device import GREETING, FakeContainer, FakePage

HELLO = GREETING + b"\x01\x01"
ASK_PICTURE = b"\x03\x01" + bytes(8)
PRESS = b"\x04\x01\x00\x00\x00\x00\x00\x61"


class WebTestCase(SessionTestCase):
    def setUp(self):
        super().setUp()
        self.container = FakeContainer(self)
        self.enterContext(mock.patch.object(web, "BROWSER", self.container.place))
        # Bài thử chạy ngay trên máy này nên địa chỉ thiết bị là 127.0.0.1.
        self.enterContext(mock.patch.object(web, "is_ours", return_value=False))
        self.new += "?bang=web"

    def ask_web(self, page, way="https", **data):
        self.clear_wait()
        fields = {"way": way, "web_port": page.port, "reason": "dinh-ky"}
        return self.client.post(self.new, fields | {"code": code_for(self.device)} | data)

    def new_web(self, page, **data):
        self.assertEqual(self.ask_web(page, **data).status_code, 302)
        return Session.objects.latest("asked_at")

    def knows_certificate(self, page, fingerprint=None):
        return HostKey.objects.create(
            device=self.fw,
            port=page.port,
            protocol="web",
            kind="SHA-256",
            fingerprint=fingerprint or page.fingerprint,
            confirmed_by=self.user,
        )

    async def screen(self, browser, session, key):
        scope = browser.scope | {"path": f"/cong/phien/{session.pk}/man-hinh"}
        screen = ApplicationCommunicator(application, scope)
        await screen.send_input({"type": "websocket.connect"})
        await screen.receive_output(5)
        await screen.send_input({"type": "websocket.receive", "text": key})
        return screen, await screen.receive_output(5)

    async def visit(self, *place):
        return await asyncio.to_thread(self.container.visit, *place)


class GatewayTests(WebTestCase):
    def test_first_time_asks_to_trust_then_reaches_only_this_device(self):
        page = FakePage(self)
        other = FakePage(self)
        session = self.new_web(page)

        async def script(browser):
            key = await browser.hear("key")
            self.assertEqual(key["fingerprint"], page.fingerprint)
            self.assertEqual(self.container.opened, [])
            await browser.say("trust", fingerprint=key["fingerprint"])
            ready = await browser.hear("ready")
            screen, first = await self.screen(browser, session, ready["key"])
            self.assertEqual(first["bytes"], GREETING)
            await screen.send_input({"type": "websocket.receive", "bytes": HELLO + PRESS})
            opened = self.container.opened[0]
            self.assertEqual(opened.url, f"https://127.0.0.1:{page.port}/")
            self.assertEqual(len(opened.spki), 44)
            self.assertIsNotNone(await self.visit("127.0.0.1", page.port, b"khong phai TLS"))
            calls = page.calls, other.calls
            for place in (("127.0.0.1", other.port), ("127.0.0.2", page.port), ("evil.vn", 443)):
                self.assertIsNone(await self.visit(*place), place)
            self.assertEqual((page.calls, other.calls), calls)
            await browser.say("stop")
            self.assertEqual((await screen.receive_output(5))["type"], "websocket.close")

        self.assertEqual(self.run_browser(session, script), live.CLOSED)
        self.assertEqual(self.container.typed, HELLO + PRESS)
        self.assertEqual((session.username, session.has_recording), ("", False))
        known = HostKey.objects.get()
        self.assertEqual((known.protocol, known.port), ("web", page.port))
        texts = " ".join(AuditEvent.objects.values_list("summary", flat=True))
        self.assertIn("Xác nhận chứng chỉ trang quản trị", texts)
        self.assertIn("Mở Trang quản trị tới", texts)
        self.assertIn("Bỏ khoá cũ", self.client.get(self.url[:-10]).content.decode())
        # Đóng phiên thì trình duyệt tắt, xoá sạch, container tự chạy lại.
        self.container.do(asyncio.wait_for(self._idle(), 5))
        self.assertEqual(self.container.code.browsers, {})
        self.assertFalse(self.container.opened[0].home.exists())

    async def _idle(self):
        await self.container.code.idle.wait()

    def test_http_page_opens_without_asking(self):
        page = FakePage(self, is_plain=True)
        session = self.new_web(page, way="http")
        self.assertContains(self.client.get(session.get_absolute_url()), "không mã hoá")

        async def script(browser):
            ready = await browser.hear("ready")
            await self.screen(browser, session, ready["key"])
            self.assertEqual(await self.visit("127.0.0.1", page.port), b"thiet bi:GET /")
            await browser.say("stop")

        self.assertEqual(self.run_browser(session, script), live.CLOSED)
        self.assertFalse(HostKey.objects.exists())
        form = self.client.get(self.new).context["form"]
        self.assertEqual((form["way"].value(), form["web_port"].value()), ("http", page.port))

    def test_changed_certificate_stops_before_the_browser_opens(self):
        page = FakePage(self)
        key = self.knows_certificate(page, "AA" * 32)
        self.assertIn("chứng chỉ trang quản trị", self.run_browser(self.new_web(page)))
        self.assertEqual(self.container.opened, [])
        key.refresh_from_db()
        self.assertEqual(key.refused, page.fingerprint)

    def test_closing_the_browser_ends_the_session(self):
        page = FakePage(self)
        self.knows_certificate(page)
        session = self.new_web(page)

        async def script(browser):
            ready = await browser.hear("ready")
            await self.screen(browser, session, ready["key"])
            self.container.opened[0].programs[0].kill()

        self.assertEqual(self.run_browser(session, script), CLOSED_BROWSER)

    def test_only_one_browser_at_a_time(self):
        page = FakePage(self)
        self.knows_certificate(page)
        self.container.code.browsers["khac"] = None
        with mock.patch.object(web, "CLOSING", 0):
            self.assertEqual(self.run_browser(self.new_web(page)), web.BUSY)

    def test_says_so_when_the_container_is_down(self):
        page = FakePage(self)
        self.knows_certificate(page)
        nowhere = "127.0.0.1", 9
        with mock.patch.object(web, "BROWSER", nowhere), mock.patch.object(web, "READY", 1):
            self.assertEqual(self.run_browser(self.new_web(page)), web.NO_BROWSER)

    def test_own_address_and_wrong_port_are_refused(self):
        page = FakePage(self, is_plain=True)
        self.assertIn("không dùng HTTPS", self.run_browser(self.new_web(page)))
        with mock.patch.object(web, "is_ours", return_value=True):
            reason = self.run_browser(self.new_web(page, way="http", code=""))
        self.assertIn("chính EveSystem", reason)
        self.assertEqual(self.container.opened, [])

    def test_page_needs_no_account_but_needs_an_address(self):
        self.assertContains(self.client.get(self.url[:-10]), "Mở trang quản trị")
        self.fw.mgmt_url = "http://127.0.0.1:8080/"
        self.fw.save()
        page = self.client.get(self.new)
        self.assertContains(page, "Mở trang quản trị tới")
        form = page.context["form"]
        self.assertEqual((form["way"].value(), form["web_port"].value()), ("http", 8080))
        self.assertNotIn("account", page.context["form"].fields)
        self.fw.mgmt_ip = None
        self.fw.save()
        self.assertEqual(self.client.get(self.new).status_code, 302)
        self.set_admin(False)
        self.assertEqual(self.client.get(self.new).status_code, 403)


class CopyTests(WebTestCase):
    """Chép, dán qua phiên là việc rủi ro, theo quyền của người mở (F816)."""

    def opened_by(self, risk, **data):
        page = FakePage(self, is_plain=True)
        boss, self.client = self.client, self.client_of(hire("ha", role_of(4, risk_cf=risk)))
        self.addCleanup(setattr, self, "client", boss)
        session = self.client.session
        session[PROVED_AT] = time.time()
        session.save()
        return self.ask_web(page, way="http", **data)

    def test_free_can_copy(self):
        self.opened_by(2)
        self.assertTrue(Session.objects.get().can_copy)

    def test_without_approval_the_session_opens_but_nothing_is_copied(self):
        self.opened_by(1)
        self.assertFalse(Session.objects.get().can_copy)

    def test_asking_to_copy_goes_to_the_approver_first(self):
        answer = self.opened_by(1, copy="on")
        self.assertIn("/xin-duyet", answer.url)
        self.assertFalse(Session.objects.exists())

    def test_denied_does_not_even_see_the_box(self):
        self.opened_by(0, copy="on")
        self.assertFalse(Session.objects.get().can_copy)

    def test_browser_is_told(self):
        for can_copy in (True, False):
            browser = self.container.code.Browser(None, "https://10.0.0.1", "", 800, 600, can_copy)
            self.assertEqual(browser.copy, int(can_copy))


class SmallTests(SimpleTestCase):
    def test_only_keys_and_mouse_count_as_someone_being_there(self):
        outgoing = web.Outgoing()
        self.assertFalse(outgoing.feed(HELLO))
        encodings = b"\x02\x00\x00\x02" + bytes(8)
        self.assertFalse(outgoing.feed(encodings + ASK_PICTURE * 50))
        # Gói bị cắt đôi trên đường đi.
        self.assertFalse(outgoing.feed(PRESS[:3]))
        self.assertTrue(outgoing.feed(PRESS[3:]))
        self.assertTrue(outgoing.feed(b"\x05\x80\x00\x01\x00\x01\x02"))
        # Bộ nhớ tạm kiểu mở rộng ghi độ dài âm.
        text = b"\x06\x00\x00\x00" + (-6).to_bytes(4, signed=True) + bytes(6)
        self.assertTrue(outgoing.feed(text + ASK_PICTURE))
        self.assertFalse(outgoing.feed(b"\xf8\x00\x00\x00" + bytes(4) + b"\x02ab" + ASK_PICTURE))
        self.assertEqual(outgoing.buffer, b"")
        for wrong in (b"\x63", b"\x06\x00\x00\x00\x7f\xff\xff\xff"):
            with self.assertRaises(ValueError):
                web.Outgoing().feed(HELLO + wrong)

    def test_screen_size_stays_reasonable(self):
        self.assertEqual(_size({"width": 99999, "height": "1"}), (2560, 500))
        self.assertEqual(_size({"width": None}), (1280, 800))

    def test_ipv6_is_the_same_place_however_it_is_written(self):
        self.assertEqual(web._plain("[2001:DB8:0::1]"), web._plain("2001:db8::1"))
        self.assertEqual(web._plain("evil.vn"), "evil.vn")

    def test_own_addresses(self):
        for address in ("127.0.0.1", "0.0.0.0", "169.254.169.254"):  # noqa: S104
            self.assertTrue(web.is_ours(address))
        routes = "Iface\neth0 000012AC 00000000 0001 0 0 0 0000FFFF 0 0 0\n"
        with (
            mock.patch.object(web.Path, "read_text", return_value=routes),
            mock.patch.object(web.socket, "gethostbyname", return_value="172.18.0.5"),
        ):
            self.assertTrue(web.is_ours("172.18.0.9"))
            self.assertFalse(web.is_ours("10.10.0.1"))
