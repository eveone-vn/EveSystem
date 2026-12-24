import contextlib
import re
import zlib

from django.test import override_settings

from inventory import labels
from inventory.models import Device

from .test_devices import InventoryTestCase


def pages(content):
    """Đếm số trang, danh sách trang nằm trong các đoạn đã nén của file PDF."""
    found = 0
    for part in re.findall(rb"stream\r?\n(.*?)\r?\nendstream", content, re.DOTALL):
        with contextlib.suppress(zlib.error):
            # Dữ liệu nén có lúc kết thúc bằng \r nên bị cắt mất byte cuối, vẫn phải đọc được.
            found += len(re.findall(rb"/Type\s*/Page\b", zlib.decompressobj().decompress(part)))
    return found


class LabelTests(InventoryTestCase):
    def setUp(self):
        super().setUp()
        self.device = self.add_device("NAS-TRUSO", mgmt_ip="10.10.0.4")

    def post(self, *devices, **data):
        data = {"size": "50x30", "copies": 1, "thiet-bi": [d.pk for d in devices]} | data
        return self.client.post("/thiet-bi/tem.pdf", data)

    def test_scanning_opens_the_device_after_login(self):
        url = labels.link(self.device)
        self.assertEqual(url, f"https://eve.internal/t/{self.device.pk}")
        path = url.removeprefix("https://eve.internal")
        self.assertRedirects(self.client.get(path), self.device.get_absolute_url())
        self.client.post("/dang-xuat")
        self.assertRedirects(self.client.get(path), f"/dang-nhap?next={path}")

    @override_settings(EVE_HOST="10.10.0.9")
    def test_no_ip_even_when_opened_by_ip(self):
        self.assertIn("eve.internal", labels.link(self.device))

    def test_page_follows_the_list_filter(self):
        self.add_device("SW-KHO", site=self.branch)
        page = self.client.get(f"/thiet-bi/tem?dia-diem={self.branch.pk}")
        self.assertEqual([i["device"].name for i in page.context["items"]], ["SW-KHO"])
        self.assertNotContains(self.client.get("/thiet-bi/tem"), "10.10.0.4")
        page = self.client.get(f"/thiet-bi/tem?thiet-bi={self.device.pk}")
        self.assertEqual(len(page.context["items"]), 1)

    def test_one_page_for_each_label(self):
        other = self.add_device("Máy chủ có tên dài hơn bình thường để thử xuống dòng")
        for size in ("50x30", "40x30", "62x29"):
            page = self.post(self.device, other, copies=2, size=size)
            self.assertEqual(pages(b"".join(page.streaming_content)), 4, size)
            self.assertEqual(page.cookies[labels.COOKIE].value, size)

    def test_custom_size_is_checked_and_remembered(self):
        for width in ("", "5", "500", "abc"):
            page = self.post(self.device, size="khac", width=width, height=40)
            self.assertIn("width", page.context["form"].errors)
        self.post(self.device, size="khac", width=30, height=40)
        page = self.client.get("/thiet-bi/tem")
        self.assertEqual(page.context["form"].initial["width"], 30)

    def test_limits(self):
        self.assertContains(self.post(), "Chọn ít nhất một thiết bị")
        Device.objects.bulk_create(
            Device(name=f"M{i}", kind="other", site=self.hq, asset_code=f"M{i}") for i in range(30)
        )
        self.assertContains(self.post(*Device.objects.all(), copies=20), "tối đa 500 tem")

    def test_names_are_not_cut_inside_a_word(self):
        self.assertEqual(labels.name_size("ESXI-01", 22, 22), 12)
        small = labels.name_size("NAS-BACKUP", 14, 22)
        self.assertGreater(small, labels.SMALLEST)
        self.assertLess(small, 12)
        self.assertEqual(labels.name_size("X" * 100, 14, 22), labels.SMALLEST)
