from datetime import date, timedelta
from unittest import mock

from django.core.exceptions import ValidationError
from django.utils import timezone

from accounts.tests.helpers import AccountTestCase
from audit.models import AuditEvent
from expiry import ssl_dates
from expiry.models import Expiry
from monitor import tls

GOOD = "probe_success 1\nprobe_ssl_earliest_cert_expiry 1.8e+09\n"
FORM = {"name": "SSL mail", "kind": "ssl", "device": "khong", "ssl_address": "mail.congty.example"}


def answer(body):
    return mock.patch("monitor.tls._fetch", return_value=(200, body))


class AddressTests(AccountTestCase):
    def test_clean(self):
        for text, wanted in (
            ("mail.congty.example", "mail.congty.example:443"),
            (" https://Mail.congty.example/owa?a=1", "mail.congty.example:443"),
            ("10.0.0.5:8443", "10.0.0.5:8443"),
            ("nas", "nas:443"),
        ):
            self.assertEqual(tls.clean_address(text), wanted)
        for bad in ("", "a b", "a:0", "a:99999", "a:b", "user@mail.example", "-a"):
            with self.assertRaises(ValidationError):
                tls.clean_address(bad)


class SslPageTests(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.sign_in()
        form = self.client.get("/het-han/them").context["form"]
        self.data = FORM | {"device": form.fields["device"].choices[1][0]}

    def test_day_comes_from_the_certificate(self):
        with answer(GOOD):
            self.client.post("/het-han/them", self.data)
        row = Expiry.objects.get()
        self.assertEqual(
            (row.expires_on, row.ssl_address), (date(2027, 1, 15), "mail.congty.example:443")
        )
        self.assertContains(self.client.get("/het-han"), "Tự đọc từ chứng chỉ, lúc")

    def test_unreadable_needs_a_day(self):
        failed = 'msg="Probe failed" timeout_seconds=8 err="lookup x: no such host"\n'
        body = f"{failed}probe_success 0\n"
        with answer(body):
            page = self.client.post("/het-han/them", self.data)
            self.assertContains(page, "Không tìm thấy tên này trong DNS")
            self.client.post("/het-han/them", self.data | {"expires_on": "2027-02-01"})
        self.assertEqual(Expiry.objects.get().expires_on, date(2027, 2, 1))
        self.assertContains(self.client.get("/het-han"), "Chưa đọc được chứng chỉ")

    def test_other_kinds_need_a_day_and_ignore_the_address(self):
        data = self.data | {"kind": "domain"}
        self.assertContains(self.client.post("/het-han/them", data), "Chọn ngày")
        self.client.post("/het-han/them", data | {"expires_on": "2027-02-01"})
        self.assertEqual(Expiry.objects.get().ssl_address, "")

    def test_new_certificate_changes_the_day(self):
        now = timezone.now()
        row = Expiry.objects.create(
            name="SSL", kind="ssl", ssl_address="a:443", expires_on=date(2026, 12, 30)
        )
        with answer(GOOD):
            self.assertEqual(ssl_dates.refresh_next(now), row)
            self.assertIsNone(ssl_dates.refresh_next(now + timedelta(hours=5)))
        row.refresh_from_db()
        self.assertEqual(row.expires_on, date(2027, 1, 15))
        event = AuditEvent.objects.get(summary__contains="trường ngày hết hạn")
        self.assertIsNone(event.actor)
        with answer("probe_success 0\n"):
            ssl_dates.refresh_next(now + timedelta(hours=7))
            self.assertTrue(ssl_dates.refresh_next(now + timedelta(hours=8, minutes=1)))
        row.refresh_from_db()
        self.assertEqual((row.expires_on, bool(row.check_problem)), (date(2027, 1, 15), True))
