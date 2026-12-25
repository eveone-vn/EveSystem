from datetime import UTC, datetime
from unittest import mock

from django.conf import settings
from django.db import DatabaseError
from django.template import Context, Template
from django.test import TestCase

from accounts.tests.helpers import AccountTestCase, HttpsClient
from core import jobs

HTTPS = {"HTTP_X_FORWARDED_PROTO": "https", "HTTP_HOST": settings.EVE_HOST}


class HomeTests(AccountTestCase):
    def test_home_shows_status(self):
        self.sign_in()
        self.assertContains(self.client.get("/hom-nay"), "Bộ chạy nền chưa sẵn sàng")
        jobs.beat()
        self.assertNotContains(self.client.get("/hom-nay"), "Bộ chạy nền")

    def test_clock_uses_vietnam_time(self):
        # 17:30:05 ngày 23 giờ UTC là 00:30:05 ngày 24 giờ Việt Nam.
        now = datetime(2026, 12, 23, 17, 30, 5, tzinfo=UTC)
        with mock.patch("core.templatetags.eve.timezone.now", return_value=now):
            text = Template("{% load eve %}{% clock %}").render(Context())
        self.assertIn('<span data-part="gio">00:30</span>', text)
        self.assertIn("Thứ 5, 24/12/2026", text)

    def test_page_carries_the_server_time(self):
        now = datetime(2026, 12, 23, 17, 30, 5, tzinfo=UTC)
        with mock.patch("core.look.timezone.now", return_value=now):
            page = self.client.get("/dang-nhap")
        self.assertContains(page, 'data-nen="toi" data-luc="1798047005000"')

    def test_clock_shows_only_when_signed_in(self):
        self.assertNotContains(self.client.get("/dang-nhap"), "data-clock")
        self.sign_in()
        self.assertContains(self.client.get("/"), "data-clock", count=1)


class WebTests(TestCase):
    def test_security_headers(self):
        headers = self.client.get("/dang-nhap", **HTTPS).headers
        self.assertIn("default-src 'none'", headers["Content-Security-Policy"])
        self.assertNotIn("unsafe", headers["Content-Security-Policy"])
        self.assertIn("geolocation=()", headers["Permissions-Policy"])
        self.assertEqual(headers["X-Frame-Options"], "DENY")
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertIn("max-age", headers["Strict-Transport-Security"])

    def test_plain_http_is_redirected(self):
        page = self.client.get("/", HTTP_HOST=settings.EVE_HOST)
        self.assertEqual(page.status_code, 301)
        self.assertTrue(page.headers["Location"].startswith("https://"))

    def test_other_host_is_rejected(self):
        page = self.client.get("/", **{**HTTPS, "HTTP_HOST": "evil.example"})
        self.assertEqual(page.status_code, 400)

    def test_missing_page_is_vietnamese(self):
        self.assertContains(
            self.client.get("/khong-co", **HTTPS), "Không tìm thấy trang", status_code=404
        )

    def test_health_reports_database_failure(self):
        self.assertEqual(self.client.get("/healthz", **HTTPS).status_code, 200)
        with (
            mock.patch("core.views.connection.cursor", side_effect=DatabaseError),
            self.assertLogs("eve", "ERROR"),
        ):
            self.assertEqual(self.client.get("/healthz", **HTTPS).status_code, 503)


class SessionCheckTests(AccountTestCase):
    def test_answers_only_when_signed_in(self):
        page = self.client.get("/phien")
        self.assertEqual(page.status_code, 302)
        self.sign_in()
        page = self.client.get("/phien")
        self.assertIn("no-store", page.headers["Cache-Control"])
        strict = HttpsClient(enforce_csrf_checks=True)
        strict.cookies = self.client.cookies
        form = {"background": "toi", "csrfmiddlewaretoken": page.json()["csrf"]}
        headers = {"Referer": f"https://{settings.EVE_HOST}/cai-dat"}
        page = strict.post("/cai-dat/giao-dien", form, headers=headers)
        self.assertEqual(page.status_code, 302)

    def test_old_form_gets_a_vietnamese_page(self):
        strict = HttpsClient(enforce_csrf_checks=True)
        page = strict.post("/dang-nhap", {"username": "a", "password": "b"})
        self.assertContains(page, "Chưa lưu được", status_code=403)
