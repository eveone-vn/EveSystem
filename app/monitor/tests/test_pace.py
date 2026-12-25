"""Chu kỳ đọc của từng thiết bị: danh sách gửi Prometheus, biểu mẫu, cách đếm lần mất kết nối."""

from django.test import TestCase

from accounts.tests.helpers import AccountTestCase
from alerts.models import DeviceThreshold
from diagram.models import Link
from inventory.models import Device, Site
from monitor import pace, targets
from monitor.models import Monitor, SnmpAccount

from .helpers import FakePrometheus


class TargetTests(TestCase):
    def setUp(self):
        self.site = Site.objects.create(name="Trụ sở")
        self.account = SnmpAccount.objects.create(name="A", username="eve")

    def device(self, name, kind, **fields):
        device = Device.objects.create(name=name, kind=kind, site=self.site, mgmt_ip="10.0.0.1")
        Monitor.objects.create(device=device, **fields)
        return device

    def every(self, name="ket-noi.json"):
        return {
            int(entry["labels"]["device"]): entry["labels"]["__scrape_interval__"]
            for entry in targets.build()[name]
        }

    def test_important_devices_are_pinged_every_ten_seconds(self):
        fw = self.device("FW", "firewall")
        core, floor = self.device("CORE", "switch"), self.device("TANG1", "switch")
        server, wifi = self.device("SRV", "server"), self.device("AP", "wifi")
        Link.objects.create(a=core, b=fw)
        Link.objects.create(a=core, b=floor)
        found = self.every()
        self.assertEqual({found[d.pk] for d in (fw, core, server)}, {"10s"})
        self.assertEqual({found[d.pk] for d in (floor, wifi)}, {"30s"})

    def test_own_choice_wins(self):
        fw = self.device("FW", "firewall", ping_every=30)
        wifi = self.device("AP", "wifi", ping_every=10)
        self.assertEqual(self.every(), {fw.pk: "30s", wifi.pk: "10s"})

    def test_patient_device_gets_more_time(self):
        old = self.device("SW", "switch", method="snmp3", account=self.account, pace="patient")
        labels = targets.build()["snmp.json"][0]["labels"]
        self.assertEqual(self.every("snmp.json"), {old.pk: "90s"})
        self.assertEqual(labels["__scrape_timeout__"], "85s")
        self.assertEqual(labels["__param_module"], "kien_nhan_system,kien_nhan_ports")

    def test_wait_is_never_longer_than_the_gap(self):
        for every, wait in pace.RHYTHM.values():
            self.assertLess(wait, every)
            # Cửa sổ 3 phút của rules.yml phải có ít nhất hai lần đọc.
            self.assertLessEqual(every * 2, 180)


class FormTests(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.sign_in()
        FakePrometheus(self)
        site = Site.objects.create(name="Trụ sở")
        self.device = Device.objects.create(
            name="SW-CU", kind="switch", site=site, mgmt_ip="10.0.0.9"
        )
        self.url = f"/thiet-bi/{self.device.pk}/giam-sat"

    def save(self, **data):
        values = {"profile": "other", "method": "ping", "ping_every": 30, "pace": "patient"}
        return self.client.post(self.url, values | data)

    def test_rhythm_and_lost_time_are_saved(self):
        self.assertEqual(self.save(lost_after=240).status_code, 302)
        monitor = Monitor.objects.get()
        self.assertEqual((monitor.ping_every, monitor.pace), (30, "patient"))
        row = DeviceThreshold.objects.get()
        self.assertEqual((row.metric, row.seconds), ("lost", 240))
        self.assertContains(self.client.get(self.url), 'value="240"')
        self.save(lost_after="")
        self.assertFalse(DeviceThreshold.objects.exists())

    def test_lost_time_has_limits(self):
        self.assertContains(self.save(lost_after=20), "Ít nhất 60 giây")
        self.assertFalse(Monitor.objects.exists())

    def test_muted_alert_is_not_turned_back_on(self):
        DeviceThreshold.objects.create(
            device=self.device, metric="lost", is_muted=True, reason="máy thử"
        )
        self.assertContains(self.client.get(self.url), "Đang tắt báo mất kết nối")
        self.save(lost_after=300)
        self.assertTrue(DeviceThreshold.objects.get().is_muted)


class SnapshotTests(TestCase):
    def test_fast_ping_needs_more_misses(self):
        from alerts.snapshot import Snapshot

        fake = FakePrometheus(self)
        fake.rows = {
            "max_over_time(probe_success": [({"device": 5}, 0)],
            "count_over_time(probe_success": [({"device": 5}, 5)],
        }
        found = Snapshot({90})
        self.assertTrue(found.is_lost(5, 90))
        self.assertFalse(found.is_lost(5, 90, 10))
