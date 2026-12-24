from datetime import date, datetime, time, timedelta

from django.test import SimpleTestCase
from django.utils import timezone

from accounts.tests.helpers import code_for
from audit.models import AuditEvent
from brain.models import Document
from inventory.tests.test_devices import InventoryTestCase
from security.models import ScanExclusion, ScanRange, ScanSettings
from security.scope import BadNetwork, Scope, parse

BASE = "/bao-mat/pham-vi"
# Thứ Bảy 26/12/2026.
SATURDAY = date(2026, 12, 26)


def at(day, hour, minute=0):
    return timezone.make_aware(datetime.combine(day, time(hour, minute)))


class ParseTests(SimpleTestCase):
    def test_only_private_and_small(self):
        for good in ("10.10.0.0/24", "172.31.255.0/24", "192.168.0.0/20", "10.1.2.3"):
            parse(good)
        for bad in (
            "8.8.8.0/24", "100.64.0.0/24", "169.254.0.0/24", "127.0.0.0/24", "172.32.0.0/24",
            "192.0.0.0/8", "0.0.0.0/0", "10.0.0.0/8", "10.0.0.0/19", "10.0.0.1/24", "fd00::/64",
            "", "abc", "10.0.0.0/24; x", "224.0.0.0/24",
        ):  # fmt: skip
            with self.subTest(bad=bad), self.assertRaises(BadNetwork):
                parse(bad)


class ScopeTests(InventoryTestCase):
    def setUp(self):
        super().setUp()
        self.letter = Document.objects.create(
            name="dong-y.pdf", file="x", size=1, digest="a" * 64, author=self.user
        )
        self.range = ScanRange.objects.create(
            network="10.10.0.0/24",
            consent=self.letter,
            signed_by="Giám đốc",
            valid_until=SATURDAY + timedelta(days=30),
        )
        ScanSettings.objects.create(pk=1, days=[5], start=time(22), end=time(5))
        ScanExclusion.objects.create(network="10.10.0.9/32", reason="Máy chấm công")
        self.now = at(SATURDAY, 23)

    def refusal(self, address="10.10.0.5", now=None):
        return Scope.load().refusal(address, now or self.now)

    def test_everything_in_place(self):
        self.assertEqual(self.refusal(), "")

    def test_address(self):
        for address, reason in (
            ("8.8.8.8", "Không phải IP nội bộ"),
            ("100.64.1.1", "Không phải IP nội bộ"),
            ("::ffff:10.10.0.5", "Không phải IP nội bộ"),
            ("10.10.1.5", "Nằm ngoài các dải đã khai báo"),
            ("10.10.0.9", "Nằm trong danh sách loại trừ"),
            ("10.10.0.255", "Địa chỉ mạng hoặc broadcast"),
            ("10.10.0.5 -iL x", "Không phải địa chỉ IP"),
        ):
            with self.subTest(address=address):
                self.assertEqual(self.refusal(address), reason)

    def test_consent(self):
        self.range.valid_until = SATURDAY - timedelta(days=1)
        self.range.save()
        self.assertEqual(self.refusal(), "Văn bản đồng ý đã hết hạn")
        self.range.valid_until = SATURDAY
        self.range.save()
        self.assertEqual(self.refusal(), "")
        self.letter.deleted_at = self.now
        self.letter.save()
        self.assertEqual(self.refusal(), "Chưa có văn bản đồng ý")
        self.letter.delete()
        self.assertEqual(self.refusal(), "Chưa có văn bản đồng ý")
        ScanRange.objects.update(is_active=False)
        self.assertEqual(self.refusal(), "Đang tạm dừng")

    def test_window_over_midnight(self):
        sunday = SATURDAY + timedelta(days=1)
        for now, is_open in (
            (at(SATURDAY, 21, 59), False),
            (at(SATURDAY, 22), True),
            (at(sunday, 4, 59), True),
            (at(sunday, 5), False),
            (at(sunday, 23), False),
            (at(SATURDAY, 1), False),
        ):
            with self.subTest(now=now):
                self.assertEqual(self.refusal(now=now) == "", is_open)
        scope = Scope.load()
        self.assertEqual(scope.next_open(at(sunday, 6)), at(SATURDAY + timedelta(days=7), 22))
        ScanSettings.objects.all().delete()
        self.assertEqual(self.refusal(), "Ngoài khung giờ được quét")
        self.assertIsNone(Scope.load().next_open(self.now))

    def test_targets_leave_out_exclusions(self):
        ScanExclusion.objects.create(network="10.10.0.128/25", reason="Camera")
        scope = Scope.load()
        targets = scope.targets(scope.ranges[0])
        hosts = {str(host) for network in targets for host in network}
        self.assertEqual(len(hosts), 126)
        self.assertNotIn("10.10.0.0", hosts)
        self.assertNotIn("10.10.0.9", hosts)
        self.assertNotIn("10.10.0.200", hosts)
        self.assertTrue(all(scope.refusal(host, self.now) == "" for host in hosts))
        ScanExclusion.objects.create(network="10.10.0.0/16", reason="Tất cả")
        scope = Scope.load()
        self.assertEqual(scope.targets(scope.ranges[0]), [])

    # Trang khai báo

    def range_data(self, **extra):
        return {
            "network": "10.20.0.0/24",
            "consent": str(self.letter.pk),
            "signed_by": "Giám đốc",
            "valid_until": (timezone.localdate() + timedelta(days=90)).isoformat(),
            "is_active": "on",
            "depth": "quick",
            "code": code_for(self.device),
        } | extra

    def test_add_range_needs_code(self):
        url = f"{BASE}/dai/them"
        page = self.client.post(url, self.range_data(code="000000"))
        self.assertContains(page, "Mã chưa đúng")
        self.assertFalse(ScanRange.objects.filter(network="10.20.0.0/24").exists())
        self.clear_wait()
        self.assertRedirects(self.client.post(url, self.range_data()), BASE)
        self.assertTrue(ScanRange.objects.filter(network="10.20.0.0/24").exists())

    def test_range_form_errors(self):
        for extra, message in (
            ({"network": "8.8.8.0/24"}, "Chỉ nhận dải mạng nội bộ"),
            ({"network": "10.10.0.0/25"}, "Trùng với dải 10.10.0.0/24"),
            ({"signed_by": ""}, "Ghi tên người ký"),
            ({"valid_until": ""}, "Ghi ngày văn bản hết hiệu lực"),
            ({"valid_until": "2020-01-01"}, "Chọn một ngày sau hôm nay"),
        ):
            with self.subTest(message=message):
                page = self.client.post(f"{BASE}/dai/them", self.range_data(**extra))
                self.assertContains(page, message)
        self.assertEqual(ScanRange.objects.count(), 1)

    def test_scope_page(self):
        self.assertContains(self.client.get(BASE), "Được quét 253 IP")
        self.client.post(f"{BASE}/loai-tru", {"network": "10.10.0.8", "reason": "Máy in"})
        self.assertTrue(ScanExclusion.objects.filter(network="10.10.0.8/32").exists())
        self.assertContains(
            self.client.post(f"{BASE}/loai-tru", {"network": "8.8.8.8", "reason": "x"}),
            "Chỉ nhận dải mạng nội bộ",
        )
        data = {"days": ["6", "0"], "start": "21:00", "end": "23:00"}
        self.client.post(f"{BASE}/khung-gio", data)
        self.assertEqual(ScanSettings.load().days, [0, 6])
        text = "Khung giờ quét: Thứ Hai, Chủ nhật, từ 21:00 tới 23:00"
        self.assertTrue(AuditEvent.objects.filter(summary=text).exists())
        self.assertContains(
            self.client.post(f"{BASE}/khung-gio", data | {"end": "21:00"}), "phải khác"
        )

    def test_remove_exclusion_needs_code(self):
        row = ScanExclusion.objects.get()
        url = f"{BASE}/loai-tru/{row.pk}/xoa"
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.post(url, {"code": "000000"})
        self.assertTrue(ScanExclusion.objects.exists())
        self.clear_wait()
        self.client.post(url, {"code": code_for(self.device)})
        self.assertFalse(ScanExclusion.objects.exists())

    def test_remove_range(self):
        self.client.post(f"{BASE}/dai/{self.range.pk}/xoa")
        self.assertEqual(self.refusal(), "Nằm ngoài các dải đã khai báo")
