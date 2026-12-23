from unittest import mock

from django.conf import settings
from django.db import DatabaseError
from django.test import TestCase

from accounts.tests.helpers import AccountTestCase
from core import jobs

HTTPS = {"HTTP_X_FORWARDED_PROTO": "https", "HTTP_HOST": settings.EVE_HOST}


class HomeTests(AccountTestCase):
    def test_home_shows_status(self):
        self.sign_in()
        self.assertContains(self.client.get("/"), "Chưa sẵn sàng")
        jobs.beat()
        self.assertContains(self.client.get("/"), "Các thành phần đang chạy tốt")


class WebTests(TestCase):
    def test_security_headers(self):
        headers = self.client.get("/dang-nhap", **HTTPS).headers
        self.assertIn("default-src 'none'", headers["Content-Security-Policy"])
        self.assertNotIn("unsafe", headers["Content-Security-Policy"])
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
