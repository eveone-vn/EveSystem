from unittest import mock

from django.conf import settings
from django.db import DatabaseError
from django.test import TestCase

from accounts.tests.helpers import AccountTestCase, HttpsClient
from core import jobs

HTTPS = {"HTTP_X_FORWARDED_PROTO": "https", "HTTP_HOST": settings.EVE_HOST}


class HomeTests(AccountTestCase):
    def test_home_shows_status(self):
        self.sign_in()
        self.assertContains(self.client.get("/"), "Bộ chạy nền chưa sẵn sàng")
        jobs.beat()
        self.assertNotContains(self.client.get("/"), "Bộ chạy nền")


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
        form = {"nen": "toi", "chu": "", "csrfmiddlewaretoken": page.json()["csrf"]}
        headers = {"Referer": f"https://{settings.EVE_HOST}/cai-dat"}
        page = strict.post("/cai-dat/giao-dien", form, headers=headers)
        self.assertEqual(page.status_code, 302)

    def test_old_form_gets_a_vietnamese_page(self):
        strict = HttpsClient(enforce_csrf_checks=True)
        page = strict.post("/dang-nhap", {"username": "a", "password": "b"})
        self.assertContains(page, "Chưa lưu được", status_code=403)
