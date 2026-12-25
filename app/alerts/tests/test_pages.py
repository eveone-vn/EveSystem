from datetime import timedelta
from io import BytesIO

from axes.signals import user_locked_out
from django.utils import timezone
from python_calamine import load_workbook

from accounts.tests.helpers import AccountTestCase, HttpsClient
from alerts.models import AlertSettings, DeviceThreshold, Incident, Maintenance, Message
from audit.models import AuditEvent
from delivery.models import Delivery
from delivery.tests.helpers import declare
from inventory.models import Device, Site
from monitor.models import Monitor
from monitor.tests.helpers import FakePrometheus


class PageTests(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.prometheus = FakePrometheus(self)
        self.sign_in()
        self.site = Site.objects.create(name="Kho")
        self.device = Device.objects.create(
            name="SW-KHO", kind="switch", site=self.site, mgmt_ip="10.0.0.1"
        )
        Monitor.objects.create(device=self.device)
        self.incident = Incident.objects.create(
            kind="lost",
            level="critical",
            title="SW-KHO mất kết nối",
            device=self.device,
            site=self.site,
            started_at=timezone.now(),
            remind_at=timezone.now(),
        )
        self.url = f"/su-co/{self.incident.pk}"

    def test_ack_and_give_back(self):
        self.client.post(f"{self.url}/nhan", {"ghi-chu": "Đang xuống kho"})
        self.incident.refresh_from_db()
        self.assertEqual((self.incident.acked_by, self.incident.remind_at), (self.user, None))
        self.assertContains(self.client.get(self.url), "Ghi chú: Đang xuống kho")
        self.assertTrue(AuditEvent.objects.filter(summary__startswith="Nhận sự cố").exists())
        self.client.post(f"{self.url}/nhan")
        self.assertEqual(self.incident.events.count(), 1)
        self.client.post(f"{self.url}/nhan", {"bo": "1"})
        self.incident.refresh_from_db()
        self.assertIsNone(self.incident.acked_at)
        self.assertIsNotNone(self.incident.remind_at)

    def test_ended_incident_cannot_be_acked(self):
        self.incident.ended_at = timezone.now()
        self.incident.save()
        self.client.post(f"{self.url}/nhan")
        self.incident.refresh_from_db()
        self.assertIsNone(self.incident.acked_at)

    def test_incident_is_shown_everywhere(self):
        for path in ("/hom-nay", "/tong-quan/so-lieu", "/su-co", self.device.get_absolute_url()):
            with self.subTest(path):
                self.assertContains(self.client.get(path), "SW-KHO mất kết nối")

    def test_pages_work_without_prometheus(self):
        self.prometheus.is_down = True
        self.assertContains(self.client.get(self.url), "Không đọc được số liệu hiện tại")
        self.assertEqual(self.client.get("/su-co").status_code, 200)

    def test_every_address_needs_login(self):
        for path in ("/su-co", "/su-co/xuat.xlsx", self.url, "/cai-dat/nguong"):
            with self.subTest(path):
                self.assertEqual(HttpsClient().get(path).status_code, 302)
        self.assertEqual(HttpsClient().post(f"{self.url}/nhan").status_code, 302)

    def test_history_survives_a_deleted_device(self):
        self.device.delete()
        self.assertContains(self.client.get(self.url), "SW-KHO mất kết nối")
        self.assertContains(self.client.get("/su-co"), "SW-KHO mất kết nối")

    def test_excel(self):
        answer = self.client.get("/su-co/xuat.xlsx")
        rows = load_workbook(BytesIO(b"".join(answer.streaming_content))).get_sheet_by_index(0)
        self.assertEqual(rows.to_python()[1][:3], ["SW-KHO mất kết nối", "Kho", "Khẩn cấp"])

    def test_default_limits(self):
        data = {"main_seconds": 90, "minor_minutes": 5, "cpu": 95, "ram": 90}
        disk = {"disk_warning": 85, "disk_critical": 95, "flow_times": 4, "flow_floor": 50}
        disk |= {"ups_load": 80, "dhcp_warning": 85, "dhcp_critical": 95, "ad_locked": 5}
        disk |= {"port_full": 90, "port_errors": 60, "has_guess": "on"}
        self.client.post("/cai-dat/nguong", data | disk)
        self.assertEqual((AlertSettings.load().cpu, AlertSettings.load().flow_times), (95, 4))
        setup = AlertSettings.load()
        self.assertEqual((setup.has_flow, setup.has_login, setup.has_guess), (False, False, True))
        answer = self.client.post(
            "/cai-dat/nguong", data | disk | {"disk_warning": 95, "disk_critical": 90}
        )
        self.assertContains(answer, "Mức Khẩn cấp phải cao hơn")
        self.assertContains(
            self.client.post("/cai-dat/nguong", data | disk | {"main_seconds": 5}), "Nhập từ 60"
        )
        self.client.post("/cai-dat/nguong/goc")
        self.assertEqual(AlertSettings.load().cpu, 90)

    def test_own_limit(self):
        data = {"device": self.device.pk, "metric": "disk", "warning": 90, "reason": "Đầy chậm"}
        self.assertContains(self.client.post("/cai-dat/nguong/them", data), "Nhập ngưỡng")
        self.client.post("/cai-dat/nguong/them", data | {"critical": 95, "seconds": "la"})
        row = DeviceThreshold.objects.get()
        self.assertEqual(row.summary, "Cảnh báo từ 90%, Khẩn cấp từ 95%")
        again = self.client.post("/cai-dat/nguong/them", data | {"critical": 95})
        self.assertContains(again, "đã có ngưỡng riêng")
        url = f"/cai-dat/nguong/{row.pk}"
        self.client.post(url, data | {"is_muted": "on"})
        row.refresh_from_db()
        self.assertEqual((row.summary, row.warning), ("Không báo", None))
        self.client.post(f"{url}/xoa")
        self.assertFalse(DeviceThreshold.objects.exists())

    def test_maintenance_page(self):
        start = timezone.localtime().replace(second=0, microsecond=0)
        data = {
            "target": f"d-{self.device.pk}",
            "starts_at": f"{start:%Y-%m-%dT%H:%M}",
            "ends_at": f"{start - timedelta(hours=1):%Y-%m-%dT%H:%M}",
            "reason": "Đổi switch",
        }
        url = "/cai-dat/bao-tri"
        self.assertContains(self.client.post(url, data), "Kết thúc phải sau")
        data["ends_at"] = f"{start + timedelta(days=9):%Y-%m-%dT%H:%M}"
        self.assertContains(self.client.post(url, data), "Tối đa 7 ngày")
        data["ends_at"] = f"{start + timedelta(hours=1):%Y-%m-%dT%H:%M}"
        self.assertContains(self.client.post(url, data | {"target": "d-999"}), "field-error")
        self.client.post(url, data)
        row = Maintenance.objects.get()
        self.assertEqual((row.device, row.site, row.starts_at), (self.device, None, start))
        self.assertContains(self.client.get(url), "Đang bảo trì")
        self.client.post(f"{url}/{row.pk}/dung")
        self.assertContains(self.client.get(url), "Đã qua")
        later = f"{start + timedelta(minutes=9):%Y-%m-%dT%H:%M}"
        data |= {"target": f"s-{self.site.pk}", "starts_at": later}
        self.client.post(url, data)
        self.client.post(f"{url}/{Maintenance.objects.get(site=self.site).pk}/dung")
        self.assertEqual(Maintenance.objects.count(), 1)

    def lock(self, name):
        user_locked_out.send("thu", request=None, username=name, ip_address="10.9.9.9")

    def test_locked_account_sends_one_message_each_time(self):
        declare()
        self.lock("khong-co")
        self.assertEqual(Message.objects.count(), 0)
        for _ in range(8):
            self.lock(self.user.get_username())
        self.assertEqual((Message.objects.count(), Delivery.objects.count()), (5, 10))
        text = Message.objects.first().text
        self.assertNotIn(self.user.get_username(), text)
        self.assertNotIn("10.9.9.9", text)
