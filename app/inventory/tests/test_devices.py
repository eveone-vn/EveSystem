import unicodedata
from datetime import timedelta

from django.utils import timezone

from accounts.tests.helpers import AccountTestCase
from audit.models import AuditEvent
from inventory.models import Device, Site


class InventoryTestCase(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.sign_in()
        self.hq = Site.objects.create(name="Trụ sở")
        self.branch = Site.objects.create(name="Chi nhánh 1")

    def add_device(self, name="FW-TRUSO", **extra):
        values = {"kind": "firewall", "site": self.hq} | extra
        return Device.objects.create(name=name, **values)

    def form(self, **extra):
        return {"name": "SW-KHO", "kind": "switch", "site": self.hq.pk} | extra


class SiteTests(InventoryTestCase):
    def test_add_edit_and_refuse_duplicate(self):
        self.client.post("/dia-diem/them", {"name": "  Kho   chính "})
        site = Site.objects.get(name="Kho chính")
        page = self.client.post("/dia-diem/them", {"name": "KHO CHÍNH"})
        self.assertContains(page, "Đã có địa điểm này")
        self.client.post(f"/dia-diem/{site.pk}/sua", {"name": "Kho Bình Tân"})
        site.refresh_from_db()
        self.assertEqual(site.name, "Kho Bình Tân")

    def test_site_with_devices_cannot_be_deleted(self):
        self.add_device(is_active=False)
        page = self.client.post(f"/dia-diem/{self.hq.pk}/xoa", follow=True)
        self.assertContains(page, "đang được dùng")
        self.client.post(f"/dia-diem/{self.branch.pk}/xoa")
        self.assertEqual(list(Site.objects.all()), [self.hq])
        self.assertEqual(AuditEvent.objects.filter(action="delete").count(), 1)


class DeviceTests(InventoryTestCase):
    def test_pages_need_login(self):
        device = self.add_device()
        self.client.post("/dang-xuat")
        for path in ("/thiet-bi", device.get_absolute_url(), "/thiet-bi/nhap", "/dia-diem"):
            self.assertEqual(self.client.get(path).status_code, 302, path)

    def test_add_device_with_all_fields_and_log(self):
        page = self.client.post(
            "/thiet-bi/them",
            self.form(
                vendor="Ruijie",
                model="RG-NBS3100",
                serial="0012",
                firmware="1.2",
                mgmt_ip="10.30.0.11",
                warranty_until="2027-05-19",
                place="Tủ rack",
            ),
        )
        device = Device.objects.get(name="SW-KHO")
        self.assertRedirects(page, device.get_absolute_url())
        page = self.client.get(device.get_absolute_url())
        for text in ("Ruijie RG-NBS3100", "0012", "10.30.0.11", "19/05/2027", "Tủ rack"):
            self.assertContains(page, text)
        event = AuditEvent.objects.get(
            action="create", object_id=str(device.pk), object_type="thiết bị"
        )
        self.assertEqual(event.actor, self.user)

    def test_edit_logs_old_and_new_value(self):
        device = self.add_device(firmware="7.4.1")
        self.client.post(
            f"/thiet-bi/{device.pk}/sua",
            self.form(name="FW-TRUSO", kind="firewall", firmware="7.4.2", site=self.branch.pk),
        )
        changes = AuditEvent.objects.filter(action="update").first().changes
        self.assertEqual(changes["firmware"], ["7.4.1", "7.4.2"])
        self.assertEqual(changes["địa điểm"], ["Trụ sở", "Chi nhánh 1"])

    def test_wrong_values_keep_what_was_typed(self):
        self.add_device("sw-kho")
        page = self.client.post(
            "/thiet-bi/them", self.form(mgmt_ip="10.10.0.300", vendor="Cisco", kind="")
        )
        for text in (
            "Tên này đã có",
            "Không phải địa chỉ IP",
            "Chọn loại thiết bị",
            'value="Cisco"',
        ):
            self.assertContains(page, text)

    def test_only_web_links_are_accepted(self):
        for url in ("javascript:alert(1)", "ftp://10.0.0.1", "10.0.0.1"):
            page = self.client.post("/thiet-bi/them", self.form(mgmt_url=url))
            self.assertContains(page, "bắt đầu bằng http")
        for url in (
            "https://10.0.0.1:8443/login",
            "http://nas.local:5000",
            "https://nas:5001",
            "https://Synology-01/webman",
            "https://[fe80::1]:8443",
        ):
            Device.objects.all().delete()
            self.client.post("/thiet-bi/them", self.form(mgmt_url=url))
            self.assertEqual(Device.objects.get().web_url, url)

    def test_wrong_web_links_say_what_is_wrong(self):
        for url, text in (
            ("https://", "Địa chỉ chưa đúng"),
            ("https://nas nas", "Địa chỉ chưa đúng"),
            ("https://-nas-", "Địa chỉ chưa đúng"),
            ("https://admin:mat-khau@10.0.0.1", "Không ghi tài khoản, mật khẩu"),
        ):
            page = self.client.post("/thiet-bi/them", self.form(mgmt_url=url))
            self.assertContains(page, text)
        self.assertFalse(Device.objects.exists())

    def test_web_link_defaults_to_management_ip(self):
        self.assertEqual(self.add_device("a", mgmt_ip="10.0.0.1").web_url, "https://10.0.0.1")
        self.assertEqual(self.add_device("b", mgmt_ip="fe80::1").web_url, "https://[fe80::1]")
        self.assertEqual(self.add_device("c").web_url, "")

    def test_filters(self):
        today = timezone.localdate()
        self.add_device("A1", mgmt_ip="10.10.0.1", vendor="Fortinet", warranty_until=today)
        self.add_device("A2", kind="switch", warranty_until=today - timedelta(days=1))
        self.add_device("A3", site=self.branch, warranty_until=today + timedelta(days=61))
        self.add_device("A4", is_active=False)
        cases = {
            "": {"A1", "A2", "A3"},
            f"dia-diem={self.branch.pk}": {"A3"},
            "loai=switch": {"A2"},
            "bao-hanh=sap": {"A1"},
            "bao-hanh=het": {"A2"},
            "ngung=1": {"A4"},
            "tim=forti+trụ": {"A1"},
            "tim=10.10.0": {"A1"},
            "dia-diem=x&loai=y&trang=z": {"A1", "A2", "A3"},
            "dia-diem=99999999999999999999": {"A1", "A2", "A3"},
        }
        for query, names in cases.items():
            with self.subTest(query):
                page = self.client.get(f"/thiet-bi?{query}")
                self.assertEqual({d.name for d in page.context["page"]}, names)

    def test_retired_device_is_hidden_but_kept(self):
        device = self.add_device()
        self.client.post(f"/thiet-bi/{device.pk}/trang-thai", {"dang-dung": "0"})
        self.assertFalse(self.client.get("/thiet-bi").context["page"].object_list)
        self.assertContains(self.client.get(device.get_absolute_url()), "đã ngừng dùng")
        self.client.post(f"/thiet-bi/{device.pk}/trang-thai", {"dang-dung": "1"})
        self.assertContains(self.client.get("/thiet-bi"), "FW-TRUSO")

    def test_only_super_admin_retires_a_device(self):
        device = self.add_device()
        path = f"/thiet-bi/{device.pk}/trang-thai"
        self.set_admin(False)
        self.assertNotContains(self.client.get(device.get_absolute_url()), "Ngừng dùng thiết bị")
        self.assertEqual(self.client.post(path, {"dang-dung": "0"}).status_code, 403)
        device.refresh_from_db()
        self.assertTrue(device.is_active)

    def test_first_device_asks_for_site(self):
        Site.objects.all().delete()
        self.assertRedirects(self.client.get("/thiet-bi/them"), "/dia-diem/them")

    def test_content_is_escaped(self):
        device = self.add_device("<b>x</b>", note="<script>1</script>")
        for path in ("/thiet-bi", device.get_absolute_url()):
            page = self.client.get(path)
            self.assertNotContains(page, "<b>x</b>")
            self.assertNotContains(page, "<script>1")


class UnicodeTests(InventoryTestCase):
    """Cùng một chữ có dấu, gõ kiểu dựng sẵn hay tổ hợp đều phải coi là một."""

    def test_combining_marks_are_the_same_letters(self):
        loose = unicodedata.normalize("NFD", "Chi nhánh Thủ Đức")
        self.client.post("/dia-diem/them", {"name": loose})
        self.assertTrue(Site.objects.filter(name="Chi nhánh Thủ Đức").exists())
        page = self.client.post("/dia-diem/them", {"name": "Chi nhánh Thủ Đức"})
        self.assertContains(page, "Đã có địa điểm này")
        self.add_device("Tường lửa tầng 3")
        for form in ("NFC", "NFD"):
            text = unicodedata.normalize(form, "lửa tầng")
            self.assertContains(self.client.get("/thiet-bi", {"tim": text}), "Tường lửa tầng 3")
