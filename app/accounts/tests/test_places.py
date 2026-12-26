"""Chép cookie sang máy khác (SEC-22), dò mật khẩu từ nhiều địa chỉ (SEC-19)."""

from datetime import timedelta

from django.utils import timezone

from accounts.models import KnownPlace
from alerts.models import Message
from audit.models import AuditEvent

from .helpers import AccountTestCase, HttpsClient, code_for


def at(ip, browser="Firefox/140.0 Windows"):
    client = HttpsClient()
    client.defaults |= {"HTTP_X_FORWARDED_FOR": ip, "HTTP_USER_AGENT": browser}
    return client


class CopiedCookieTests(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.home = at("10.0.0.5")
        self.sign_in(self.home)

    def thief(self, ip="10.0.0.99", browser="Firefox/140.0 Windows"):
        client = at(ip, browser)
        client.cookies = self.home.cookies.copy()
        return client

    def test_copied_cookie_opens_nothing_without_mfa(self):
        for client in (self.thief(), self.thief("10.0.0.5", "curl/8.5.0")):
            page = client.get("/thiet-bi")
            self.assertRedirects(page, "/dang-nhap/xac-minh-lai?next=/thiet-bi")
            self.assertEqual(client.post("/ghi-nhanh", {"title": "x"}).status_code, 403)
            moved = client.get("/hom-nay", headers={"HX-Request": "true"})
            self.assertEqual(moved.headers["HX-Redirect"], "/dang-nhap/xac-minh-lai")
        self.assertEqual(self.home.get("/thiet-bi").status_code, 200)
        self.assertEqual(AuditEvent.objects.filter(action="blocked").count(), 2)

    def test_owner_moves_with_a_code(self):
        client = self.thief()
        url = "/dang-nhap/xac-minh-lai"
        self.assertContains(client.post(url, {"code": "000000"}), "chưa đúng")
        self.assertEqual(client.get("/thiet-bi").status_code, 302)
        self.device.refresh_from_db()
        self.device.throttle_reset()
        answer = client.post(url, {"code": code_for(self.device), "next": "/thiet-bi"})
        self.assertRedirects(answer, "/thiet-bi")
        self.assertTrue(KnownPlace.objects.filter(ip="10.0.0.99").exists())

    def test_browser_update_is_not_another_machine(self):
        self.assertEqual(
            self.thief("10.0.0.5", "Firefox/141.0.2 Windows").get("/thiet-bi").status_code, 200
        )

    def test_moved_page_does_not_send_away_from_eve(self):
        page = self.home.get("/dang-nhap/xac-minh-lai?next=https://example.com/")
        self.assertRedirects(page, "/", fetch_redirect_response=False)


class GuessingTests(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.home = at("10.0.0.5")
        self.sign_in(self.home)

    def guess(self, times=4, places=3, name="trung"):
        for place in range(places):
            for _ in range(times):
                self.password_step(at(f"10.9.0.{place + 1}"), "sai", name)

    def test_many_places_are_counted_together(self):
        self.guess()
        page = self.password_step(at("10.9.0.77"))
        self.assertContains(page, "Nhập sai quá nhiều lần")
        subject = "KHẨN CẤP: có người dò mật khẩu EveSystem từ nhiều địa chỉ"
        self.assertEqual(Message.objects.filter(subject=subject).count(), 1)

    def test_known_place_is_never_locked_by_others(self):
        self.guess()
        page = self.password_step(at("10.0.0.5"))
        self.assertRedirects(page, "/dang-nhap/ma", fetch_redirect_response=False)

    def test_old_place_is_forgotten(self):
        self.guess()
        KnownPlace.objects.update(seen_at=timezone.now() - timedelta(days=91))
        self.assertContains(self.password_step(at("10.0.0.5")), "Nhập sai quá nhiều lần")

    def test_few_mistakes_lock_nobody(self):
        self.guess(times=3)
        self.assertEqual(self.password_step(at("10.9.0.77")).status_code, 302)

    def test_unknown_name_looks_the_same_and_tells_nobody(self):
        self.guess(name="khong-co")
        page = self.password_step(at("10.9.0.77"), "x", "khong-co")
        self.assertContains(page, "Nhập sai quá nhiều lần")
        self.assertFalse(Message.objects.exists())
