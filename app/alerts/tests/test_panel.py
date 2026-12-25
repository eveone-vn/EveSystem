"""Bảng cảnh báo, hộp cảnh báo mới hiện ở mọi trang."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase
from django.utils import timezone

from accounts.tests.helpers import AccountTestCase, HttpsClient
from alerts import advice
from alerts.models import Incident, Kind, Maintenance, PopUp
from diagram.models import Link, ServerRole
from inventory.models import Device, Site
from journal.models import Entry
from monitor.models import Monitor
from monitor.tests.helpers import FakePrometheus


class AdviceTests(SimpleTestCase):
    def test_every_kind_has_three_steps(self):
        for kind in Kind.values:
            for device in (None, *Device.Kind.values):
                with self.subTest(kind=kind, device=device):
                    row = Incident(kind=kind, device=device and Device(kind=device))
                    self.assertEqual(len(advice.steps(row)), 3)


class AlertTestCase(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.prometheus = FakePrometheus(self)
        self.sign_in()
        self.site = Site.objects.create(name="Kho")
        self.switch = self.add("SW-KHO")
        self.lost = self.incident(self.switch, "SW-KHO mất kết nối")

    def add(self, name, kind="switch"):
        device = Device.objects.create(name=name, kind=kind, site=self.site, mgmt_ip="10.0.0.1")
        Monitor.objects.create(device=device)
        return device

    def incident(self, device, title, level="critical", kind="lost", **fields):
        now = timezone.now()
        return Incident.objects.create(
            kind=kind,
            level=level,
            title=title,
            device=device,
            site=device.site,
            started_at=now,
            remind_at=now if level == "critical" else None,
            **fields,
        )

    def feed(self):
        return self.client.get("/su-co/tin").json()


class PanelTests(AlertTestCase):
    def test_panel_opens_the_worst_one_or_the_chosen_one(self):
        hot = self.incident(self.switch, "SW-KHO nóng", "warning", "cpu")
        self.assertContains(self.client.get("/su-co/bang"), "SW-KHO mất kết nối</a></h3>")
        self.assertContains(self.client.get(f"/su-co/bang?chon={hot.pk}"), "SW-KHO nóng</a></h3>")
        for wrong in ("999", "a"):
            answer = self.client.get(f"/su-co/bang?chon={wrong}")
            self.assertContains(answer, "SW-KHO mất kết nối</a></h3>")

    def test_panel_says_what_is_hurt_and_where(self):
        host, guest = self.add("ESXI", "server"), self.add("DC01", "vm")
        ServerRole.objects.create(device=guest, host=host)
        Link.objects.create(a=self.switch, b=host, a_port="1", b_port="vmnic0")
        self.prometheus.rows = {
            "probe_success": [
                ({"device": self.switch.pk}, 0),
                ({"device": host.pk}, 1),
                ({"device": guest.pk}, 0),
            ]
        }
        page = self.client.get("/su-co/bang")
        self.assertContains(page, "Đang nối với ESXI")
        self.assertContains(page, "1 trên 2 thiết bị khác cùng địa điểm vẫn kết nối")
        down = self.incident(guest, "DC01 mất kết nối")
        self.assertContains(self.client.get(f"/su-co/bang?chon={down.pk}"), "ESXI vẫn chạy")

    def test_panel_works_without_prometheus(self):
        self.prometheus.is_down = True
        self.assertContains(self.client.get("/su-co/bang"), "Đề xuất hướng xử lý")

    def test_recent_change_is_for_super_admin_only(self):
        early = timezone.now() - timedelta(hours=1)
        Entry.objects.create(
            device=self.switch, began_at=early, ended_at=early, how="truc-tiep", what="Đổi VLAN"
        )
        old = early - timedelta(hours=5)
        Entry.objects.create(
            device=self.switch, began_at=old, ended_at=old, how="truc-tiep", what="Đổi giờ"
        )
        page = self.client.get("/su-co/bang")
        self.assertContains(page, "Đổi VLAN")
        self.assertNotContains(page, "Đổi giờ")
        get_user_model().objects.update(is_superuser=False)
        page = self.client.get("/su-co/bang")
        self.assertNotContains(page, "Đổi VLAN")
        self.assertNotContains(page, "/ssh/")

    def test_feed_leaves_out_what_needs_nobody(self):
        self.incident(self.switch, "SW-KHO nóng", "warning", "cpu")
        self.assertEqual((self.feed()["open"], self.feed()["critical"]), (2, 1))
        first, second = self.feed()["waiting"]
        self.assertEqual((first["title"], first["critical"]), ("SW-KHO mất kết nối", True))
        self.assertFalse(second["critical"])
        # Có người nhận thì hộp ở máy khác tự đóng.
        answer = self.client.post(f"/su-co/{self.lost.pk}/nhan", {"nhanh": "1"})
        self.assertEqual(answer.status_code, 204)
        self.assertEqual([row["title"] for row in self.feed()["waiting"]], ["SW-KHO nóng"])
        now = timezone.now()
        Maintenance.objects.create(
            device=self.switch,
            reason="Thay nguồn",
            starts_at=now - timedelta(hours=1),
            ends_at=now + timedelta(hours=1),
        )
        self.assertEqual(self.feed()["waiting"], [])
        self.assertEqual(self.feed()["open"], 2)

    def test_only_critical_is_kept_per_account(self):
        self.incident(self.switch, "SW-KHO nóng", "warning", "cpu")
        self.client.post("/su-co/tuy-chon", {"chi-khan-cap": "1"})
        self.assertEqual(len(self.feed()["waiting"]), 1)
        self.assertContains(self.client.get("/su-co/bang"), "data-only-critical checked")
        self.client.post("/su-co/tuy-chon", {"chi-khan-cap": "0"})
        self.assertEqual(len(self.feed()["waiting"]), 2)
        self.assertEqual(PopUp.objects.count(), 1)

    def test_feed_does_not_keep_the_session_alive(self):
        self.assertNotIn("Set-Cookie", self.client.get("/su-co/tin").headers)

    def test_names_are_escaped(self):
        Incident.objects.update(title="<img src=x onerror=alert(1)>")
        self.assertNotContains(self.client.get("/su-co/bang"), "<img src=x")

    def test_every_address_needs_login(self):
        for path in ("/su-co/bang", "/su-co/tin"):
            self.assertEqual(HttpsClient().get(path).status_code, 302)
        self.assertEqual(HttpsClient().post("/su-co/tuy-chon").status_code, 302)
        self.assertEqual(self.client.get("/su-co/tuy-chon").status_code, 405)

    def test_box_is_on_every_page(self):
        for path in ("/", "/hom-nay", "/thiet-bi", "/cai-dat"):
            with self.subTest(path):
                self.assertContains(self.client.get(path), 'id="canh-bao-moi"', count=1)
