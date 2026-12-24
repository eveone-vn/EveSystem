from datetime import timedelta
from unittest import mock

from django.utils import timezone

from accounts.tests.helpers import AccountTestCase, HttpsClient
from audit.models import AuditEvent
from core.models import JobRun
from delivery import loop
from delivery.models import ChannelRequest, ChannelState, Delivery, DeliverySettings
from delivery.senders import SendError
from inventory.models import Device, Site
from monitor.models import Monitor

from .helpers import FakeInternet, declare

URL = "/cai-dat/kenh-gui"
UUID = "5bf66975-d4c7-4bf5-bcc8-b8d8a82ea278"


class ChannelPageTests(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.sign_in()
        # Vòng gửi tin còn tải danh sách bản vá, ở đây không ra Internet.
        no_feeds = mock.patch("delivery.loop.feeds.fetch_next")
        no_feeds.start()
        self.addCleanup(no_feeds.stop)

    def test_keys_are_sealed_never_shown_and_not_in_the_log(self):
        self.client.post(URL, {"phan": "chat", "chat_kind": "zalo", "zalo_key": "123:khoa-bi-mat"})
        saved = DeliverySettings.load()
        self.assertEqual(saved.secret("zalo"), "123:khoa-bi-mat")
        self.assertNotIn("khoa-bi-mat", saved.sealed_zalo)
        self.assertNotContains(self.client.get(URL), "khoa-bi-mat")
        self.assertFalse(AuditEvent.objects.filter(changes__icontains="khoa-bi-mat").exists())
        self.client.post(URL, {"phan": "chat", "chat_kind": "zalo", "zalo_chat": "c9"})
        saved = DeliverySettings.load()
        self.assertEqual((saved.secret("zalo"), saved.zalo_chat), ("123:khoa-bi-mat", "c9"))

    def test_mail(self):
        data = {"phan": "mail", "mail_user": "eve@example.com", "mail_to": "a@example.com, sai"}
        self.assertContains(self.client.post(URL, data), "sai không phải địa chỉ email")
        data |= {"mail_to": "a@example.com,b@example.com,a@example.com"}
        self.assertContains(self.client.post(URL, data), "Nhập ô này")
        self.client.post(URL, data | {"mail_key": "abcd efgh ijkl mnop"})
        saved = DeliverySettings.load()
        self.assertEqual(saved.secret("mail"), "abcdefghijklmnop")
        self.assertEqual(saved.recipients, ["a@example.com", "b@example.com"])
        self.assertTrue(saved.is_ready("mail"))

    def test_ping_address_must_be_healthchecks(self):
        for bad in ("http://hc-ping.com/" + UUID, "https://evil.example/" + UUID, "abc"):
            answer = self.client.post(URL, {"phan": "ping", "ping_key": bad})
            self.assertContains(answer, "Địa chỉ phải bắt đầu")
        self.client.post(URL, {"phan": "ping", "ping_key": f"https://hc-ping.com/{UUID}"})
        self.assertEqual(DeliverySettings.load().secret("ping"), UUID)
        self.client.post(f"{URL}/tam-dung", {"dung": "1"})
        self.assertFalse(DeliverySettings.load().is_ping_paused)
        self.client.post(URL, {"phan": "ping", "pause_key": "api-key"})
        self.client.post(f"{URL}/tam-dung", {"dung": "1"})
        self.assertTrue(DeliverySettings.load().is_ping_paused)
        self.assertEqual(ChannelRequest.objects.get().kind, "pause")

    def test_work_hours(self):
        data = {"phan": "hours", "work_from": "07:30", "work_to": "07:00", "work_days": "5"}
        self.assertContains(self.client.post(URL, data), "phải sau giờ bắt đầu")
        self.client.post(URL, data | {"work_to": "16:30"})
        saved = DeliverySettings.load()
        self.assertEqual((saved.work_from.hour, saved.work_days), (7, 5))
        self.assertFalse(saved.is_morning_on)

    def test_send_a_test(self):
        self.assertContains(self.client.post(f"{URL}/thu", {"kenh": "chat"}), "Lưu đủ khai báo")
        internet = FakeInternet(self)
        declare()
        answer = self.client.post(f"{URL}/thu", {"kenh": "chat"})
        row = Delivery.objects.get()
        url = f"{URL}/thu/{row.pk}"
        self.assertContains(answer, url)
        loop.tick()
        self.assertEqual(len(internet.chats), 1)
        self.assertContains(self.client.get(url), "Zalo Bot đã nhận lúc")

    def test_test_says_when_the_sender_is_not_running(self):
        declare()
        self.client.post(f"{URL}/thu", {"kenh": "mail"})
        Delivery.objects.update(created_at=timezone.now() - timedelta(minutes=2))
        answer = self.client.get(f"{URL}/thu/{Delivery.objects.get().pk}")
        self.assertContains(answer, "gui-tin không trả lời")

    def test_find_then_pick(self):
        declare(zalo_chat="")
        self.client.post(f"{URL}/tim")
        FakeInternet(self)
        with mock.patch("delivery.senders.find_chats", return_value=[{"id": "z7", "name": "<b>"}]):
            loop.tick()
        row = ChannelRequest.objects.get()
        self.assertContains(self.client.get(f"{URL}/tim/{row.pk}"), "&lt;b&gt;")
        self.client.post(f"{URL}/tim/{row.pk}/0")
        self.assertEqual(DeliverySettings.load().zalo_chat, "z7")
        self.client.post(f"{URL}/tim/{row.pk}/5")
        self.assertEqual(DeliverySettings.load().zalo_chat, "z7")

    def test_find_problem(self):
        declare()
        self.client.post(f"{URL}/tim")
        FakeInternet(self)
        with mock.patch("delivery.senders.find_chats", side_effect=SendError("Sai khoá")):
            loop.tick()
        answer = self.client.get(f"{URL}/tim/{ChannelRequest.objects.get().pk}")
        self.assertContains(answer, "Sai khoá")

    def test_notice_on_the_first_page(self):
        self.assertNotContains(self.client.get("/"), "kênh gửi")
        device = Device.objects.create(
            name="SW", kind="switch", site=Site.objects.create(name="Kho"), mgmt_ip="10.0.0.1"
        )
        Monitor.objects.create(device=device)
        self.assertContains(self.client.get("/"), "Chưa khai báo kênh gửi")
        declare()
        self.assertContains(self.client.get("/"), "Bộ gửi tin không chạy")
        JobRun.objects.create(name=loop.SENDER, last_success_at=timezone.now())
        ChannelState.objects.create(name="mail", failing_since=timezone.now(), last_error="Hỏng")
        self.assertContains(self.client.get("/"), "Email lỗi từ")

    def test_login_needed(self):
        self.assertEqual(HttpsClient().get(URL).status_code, 302)
        for path in ("thu", "tim", "tam-dung"):
            self.assertEqual(HttpsClient().post(f"{URL}/{path}").status_code, 302)
