"""Quản trị viên tạo, sửa tài khoản chỉ xem."""

from accounts.models import AppDevice
from accounts.tests.helpers import code_for
from audit.models import AuditEvent
from wall.models import Viewer

from .helpers import SECRET, WallTestCase

HOME = "/cai-dat/man-hinh/tai-khoan"


class ViewerTests(WallTestCase):
    def admin_code(self):
        AppDevice.objects.update(last_t=-1)
        return code_for(self.device)

    def test_new_account_then_mfa(self):
        data = {
            "username": "phong-truc",
            "password": "mot-mat-khau-rieng",
            "networks": "10.1.2.3/24",
        }
        answer = self.client.post(f"{HOME}/them", data)
        viewer = Viewer.objects.get(user__username="phong-truc")
        self.assertRedirects(answer, f"{HOME}/{viewer.pk}/mfa")
        self.assertEqual(viewer.networks, ["10.1.2.0/24"])
        self.assertFalse(viewer.user.is_active or viewer.user.is_superuser or viewer.user.is_staff)
        device = AppDevice.objects.get(user=viewer.user)
        self.client.post(f"{HOME}/{viewer.pk}/mfa", {"code": code_for(device)})
        self.assertTrue(AppDevice.objects.get(user=viewer.user).confirmed)
        self.assertNotIn("mot-mat-khau-rieng", str(AuditEvent.objects.values()))

    def test_bad_input_is_refused(self):
        good = {"username": "phong-truc", "password": "mot-mat-khau-rieng"}
        for change in ({"username": "TIVI"}, {"password": "ngan"}, {"networks": "10.1.2"}):
            with self.subTest(change=change):
                self.assertEqual(self.client.post(f"{HOME}/them", good | change).status_code, 200)
        self.assertEqual(Viewer.objects.count(), 1)

    def test_mfa_can_be_turned_off_only_with_narrow_addresses_and_my_code(self):
        address = f"{HOME}/{self.viewer.pk}/mfa/tat"
        for networks in ([], ["10.0.0.0/16"], ["10.0.0.5", "0.0.0.0/0"]):
            self.viewer.networks = networks
            self.viewer.save()
            self.client.post(address, {"code": self.admin_code()})
            self.viewer.refresh_from_db()
            self.assertTrue(self.viewer.needs_code, networks)
        self.viewer.networks = ["10.0.0.5"]
        self.viewer.save()
        self.client.post(address, {"code": "000000"})
        self.viewer.refresh_from_db()
        self.assertTrue(self.viewer.needs_code)
        self.clear_wait()
        self.client.post(address, {"code": self.admin_code()})
        self.viewer.refresh_from_db()
        self.assertFalse(self.viewer.needs_code)
        self.assertTrue(
            AuditEvent.objects.filter(summary__startswith="Tắt MFA", object_id=self.viewer.pk)
        )
        # Đang tắt MFA thì không nới được dải IP.
        self.client.post(f"{HOME}/{self.viewer.pk}", {"networks": "10.0.0.0/8"})
        self.viewer.refresh_from_db()
        self.assertEqual(self.viewer.networks, ["10.0.0.5"])

    def test_new_password_and_switch_off(self):
        self.client.post(f"{HOME}/{self.viewer.pk}/mat-khau", {"password": "mat-khau-moi-cua-tivi"})
        self.assertEqual(self.log_in(password=SECRET).status_code, 200)
        self.clear_wait()
        self.assertEqual(self.log_in(password="mat-khau-moi-cua-tivi").status_code, 302)
        self.client.post(f"{HOME}/{self.viewer.pk}/trang-thai")
        self.viewer.refresh_from_db()
        self.assertFalse(self.viewer.is_on)
