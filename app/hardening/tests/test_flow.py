"""Từ lần đọc cấu hình tới trang kết quả, danh sách phát hiện."""

from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from django.utils import timezone

from audit.models import AuditEvent
from configs.tests.test_configs import ConfigTestCase, mikrotik
from hardening.check import check, key_of
from hardening.models import Check
from hardening.models import State as Mark
from inventory.models import Device
from security.models import Finding, State

from .samples import SAMPLES, P

TELNET = "dich-vu-khong-ma-hoa"
PAGE = "/bao-mat/cau-hinh"


class FlowTests(ConfigTestCase):
    def finding(self, code=TELNET):
        return Finding.objects.filter(key=key_of(self.fw.pk, code)).first()

    def test_every_read_is_checked(self):
        self.add_reader()
        self.assertEqual(self.read().result, "moi")
        result = Check.objects.get(device=self.fw)
        self.assertEqual((result.platform, result.user), (P.MIKROTIK, None))
        self.assertEqual(self.finding().state, State.OPEN)
        self.assertNotIn("Khoa-VPN-88", str(result.results))

        # Không đổi gì thì vẫn kiểm tra lại, mốc thời gian mới hơn.
        Check.objects.update(checked_at=timezone.now() - timedelta(days=9))
        self.assertContains(self.client.get(PAGE), "Đã cũ, nên kiểm tra lại")
        self.assertEqual(self.read().result, "giong")
        self.assertNotContains(self.client.get(PAGE), "Đã cũ, nên kiểm tra lại")

    def test_fixed_rule_waits_for_a_person(self):
        good = SAMPLES[P.MIKROTIK][0]
        check(self.fw, P.MIKROTIK, mikrotik())
        self.assertEqual(self.finding().state, State.OPEN)
        check(self.fw, P.MIKROTIK, good)
        self.assertEqual(self.finding().state, State.WAITING)

    def test_unknown_keeps_the_old_finding(self):
        good, bad = SAMPLES[P.WINDOWS]
        check(self.fw, P.WINDOWS, good.replace(*bad["wdigest"]))
        hidden = good.replace("wdigest = khong-dat", "wdigest = khong-doc-duoc")
        check(self.fw, P.WINDOWS, hidden)
        self.assertEqual(self.finding("wdigest").state, State.OPEN)

    def test_other_platform_drops_old_rules(self):
        check(self.fw, P.MIKROTIK, mikrotik())
        check(self.fw, P.WINDOWS, SAMPLES[P.WINDOWS][0])
        self.assertEqual(self.finding().state, State.WAITING)

    def test_uploaded_file_is_checked(self):
        Device.objects.filter(pk=self.fw.pk).update(vendor="MikroTik")
        file = SimpleUploadedFile("router.rsc", mikrotik().encode())
        self.client.post(f"/cong/cau-hinh/{self.fw.pk}/nap", {"file": file})
        self.assertEqual(self.finding().state, State.OPEN)

    def test_pages(self):
        page = self.client.get(PAGE)
        self.assertContains(page, "Chưa có tài khoản Đọc cấu hình")
        self.assertContains(self.client.get(f"{PAGE}/{self.fw.pk}"), "Chưa có kết quả")
        check(self.fw, P.MIKROTIK, mikrotik())
        self.assertContains(self.client.get(PAGE), "Đã kiểm tra: 1 thiết bị")
        page = self.client.get(f"{PAGE}/{self.fw.pk}")
        self.assertContains(page, self.finding().get_absolute_url())
        self.assertContains(page, "Tài liệu của hãng")
        self.assertNotContains(page, "Đọc lại rồi kiểm tra")
        self.add_reader()
        self.assertContains(self.client.get(f"{PAGE}/{self.fw.pk}"), "Đọc lại rồi kiểm tra")
        self.set_admin(False)
        page = self.client.get(f"{PAGE}/{self.fw.pk}")
        self.assertNotContains(page, "Đọc lại rồi kiểm tra")
        self.client.logout()
        self.assertEqual(self.client.get(PAGE).status_code, 302)


class NasTests(ConfigTestCase):
    def setUp(self):
        super().setUp()
        Device.objects.filter(pk=self.fw.pk).update(vendor="Synology", kind="storage")
        self.page = f"{PAGE}/{self.fw.pk}"

    def test_answers_become_findings(self):
        self.assertContains(self.client.get(PAGE), "NAS cần người trả lời")
        self.assertContains(self.client.get(self.page), "Bảng tự kiểm tra")
        data = {"admin-mac-dinh": "chua-dat", "hai-lop": "dat", "https": "bay-ba"}
        self.assertRedirects(self.client.post(f"{self.page}/tra-loi", data), self.page)
        result = Check.objects.get()
        self.assertEqual((result.platform, result.user), ("synology", self.user))
        self.assertEqual((result.count(Mark.BAD), result.count(Mark.GOOD)), (1, 1))
        self.assertEqual(result.results["https"]["state"], Mark.UNKNOWN)
        finding = Finding.objects.get(device=self.fw)
        self.assertEqual(finding.key, key_of(self.fw.pk, "admin-mac-dinh"))
        self.assertTrue(AuditEvent.objects.filter(summary__contains="1 mục chưa đạt").exists())
        self.client.post(f"{self.page}/tra-loi", {"admin-mac-dinh": "dat"})
        finding.refresh_from_db()
        self.assertEqual(finding.state, State.WAITING)

    def test_only_nas_can_be_answered(self):
        Device.objects.filter(pk=self.fw.pk).update(vendor="Fortinet")
        self.assertEqual(self.client.post(f"{self.page}/tra-loi", {}).status_code, 404)
        self.assertEqual(self.client.get(f"{self.page}/tra-loi").status_code, 405)


class LevelTests(SimpleTestCase):
    def test_marks_fit_the_column(self):
        self.assertLessEqual(max(len(platform) for platform in SAMPLES), 20)
