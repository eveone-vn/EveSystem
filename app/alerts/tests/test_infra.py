"""Sự cố của bộ lưu điện, DHCP, Active Directory."""

from datetime import timedelta

from alerts.advice import steps
from alerts.models import AlertSettings, DeviceThreshold, Incident
from monitor.infra import Directory, Partner, Scope, Ups

from .test_engine import EngineTestCase
from .test_panel import AlertTestCase


class UpsTests(EngineTestCase):
    def setUp(self):
        super().setUp()
        self.device = self.world.device("UPS-1", kind="ups")
        self.ups = Ups(self.device.pk, minutes=36, battery=90, load=40)
        self.world.infra.ups[self.device.pk] = self.ups
        self.world.run(120)

    def test_power_cut_is_urgent_and_keeps_the_first_minutes(self):
        self.assertEqual(self.titles(), [])
        self.ups.on_battery = True
        self.world.run(60)
        row = Incident.objects.get()
        self.assertEqual((row.kind, row.item, row.is_critical), ("ups", "power", True))
        title = "Mất điện lưới, UPS-1 đang chạy bằng pin, còn khoảng 36 phút"
        self.assertEqual(self.titles(), [title])
        self.ups.minutes = 20
        self.world.run(60)
        self.assertEqual(self.titles(), [title])
        self.assertEqual(self.subjects(), [f"KHẨN CẤP: {title}"])
        self.ups.on_battery = False
        self.world.run(60)
        self.assertEqual(self.titles(), [])

    def test_storage_names_its_own_ups(self):
        nas = self.world.device("NAS-1", kind="storage")
        self.world.infra.ups[nas.pk] = Ups(nas.pk, on_battery=True)
        self.world.run(120)
        self.assertEqual(self.titles(), ["Mất điện lưới, UPS của NAS-1 đang chạy bằng pin"])

    def test_load_has_a_margin(self):
        self.ups.load = 85
        self.world.run(30)
        self.assertEqual(self.titles(), ["UPS-1 tải trên 80%"])
        self.ups.load = 77
        self.world.run(30)
        self.assertEqual(len(self.titles()), 1)
        self.ups.load = 74
        self.world.run(30)
        self.assertEqual(self.titles(), [])

    def test_unread_ups_stays_open_removed_ups_closes(self):
        self.ups.on_battery = True
        self.world.run(60)
        self.world.infra.ups.clear()
        self.world.unread.add(self.device.pk)
        self.world.run(60)
        self.assertEqual(Incident.objects.open().filter(kind="ups").count(), 1)
        self.world.unread.clear()
        self.world.run(60)
        self.assertFalse(Incident.objects.open().filter(kind="ups").exists())


class DhcpTests(EngineTestCase):
    def setUp(self):
        super().setUp()
        self.device = self.world.device("DHCP-1", kind="server")
        self.scope = Scope(self.device.pk, "10.20.0.0", "Văn phòng 10.20.0.0/24", 86.9)
        self.world.infra.scopes[self.device.pk] = [self.scope]
        self.world.run(120)

    def test_levels_and_no_address_in_the_message(self):
        row = Incident.objects.get()
        self.assertEqual((row.kind, row.item, row.is_critical), ("dhcp", "10.20.0.0", False))
        self.assertEqual(row.title, "DHCP-1, Văn phòng (ẩn IP) đã cấp 86% địa chỉ")
        self.scope.percent = 96
        self.world.run(30)
        row.refresh_from_db()
        self.assertTrue(row.is_critical)
        self.scope.percent = 84
        self.world.run(30)
        self.assertEqual(len(self.titles()), 1)
        self.scope.percent = 82
        self.world.run(30)
        self.assertEqual(self.titles(), [])

    def test_own_limit_and_mute(self):
        own = DeviceThreshold.objects.create(
            device=self.device, metric="dhcp", warning=90, critical=99, reason="Wi-Fi khách"
        )
        self.assertEqual(own.summary, "Cảnh báo từ 90%, Khẩn cấp từ 99%")
        self.world.run(30)
        self.assertEqual(self.titles(), [])
        DeviceThreshold.objects.update(is_muted=True)
        self.scope.percent = 100
        self.world.run(30)
        self.assertEqual(self.titles(), [])


class DirectoryTests(EngineTestCase):
    def setUp(self):
        super().setUp()
        self.one = self.world.device("DC01", kind="server")
        self.two = self.world.device("DC02", kind="server")
        self.ad = {}
        for device in (self.one, self.two):
            self.ad[device.pk] = Directory(device.pk, "cty.lan", 0, self.world.now)
        self.world.infra.ad = self.ad
        self.world.run(60)

    def fresh(self):
        for row in self.ad.values():
            row.checked = self.world.now

    def test_many_locked_accounts_are_told_once_per_domain(self):
        self.ad[self.one.pk].locked, self.ad[self.two.pk].locked = 5, 6
        self.world.run(30)
        title = "DC02, 6 tài khoản Active Directory đang bị khoá"
        self.assertEqual(self.titles(), [title])
        # DC01 nhiều hơn thì vẫn theo sự cố đang mở ở DC02.
        self.ad[self.one.pk].locked = 9
        self.world.run(30)
        self.assertEqual(self.titles(), [title])
        self.ad[self.one.pk].locked = self.ad[self.two.pk].locked = 4
        self.world.run(30)
        self.assertEqual(self.titles(), [])

    def test_replication(self):
        partner = Partner("DC02", 3, self.world.now - timedelta(minutes=30))
        self.ad[self.one.pk].partners = [partner]
        self.world.run(30)
        self.assertEqual(self.titles(), [])
        partner.last = self.world.now - timedelta(hours=3)
        self.world.run(30)
        row = Incident.objects.get()
        self.assertEqual(row.title, "DC01 không đồng bộ được Active Directory từ DC02")
        self.assertFalse(row.is_critical)
        self.assertIn("repadmin", steps(row)[0])
        partner.last = self.world.now - timedelta(hours=25)
        self.world.run(30)
        row.refresh_from_db()
        self.assertTrue(row.is_critical)
        partner.failures = 0
        self.world.run(30)
        self.assertEqual(self.titles(), [])

    def test_stopped_task_is_told_and_old_numbers_close_nothing(self):
        self.ad[self.one.pk].locked = 7
        self.world.run(30)
        self.ad[self.one.pk].checked = self.world.now - timedelta(minutes=31)
        self.ad[self.one.pk].locked = 0
        self.ad[self.two.pk].checked = self.world.now
        self.world.run(30)
        self.assertEqual(
            self.titles(),
            [
                "DC01, 7 tài khoản Active Directory đang bị khoá",
                "DC01 ngừng kiểm tra Active Directory",
            ],
        )
        self.fresh()
        self.world.run(30)
        self.assertEqual(self.titles(), [])

    def test_limit_can_be_changed(self):
        AlertSettings.objects.update_or_create(pk=1, defaults={"ad_locked": 2})
        self.ad[self.one.pk].locked = 2
        self.world.run(30)
        self.assertEqual(len(self.titles()), 1)


class WhatIsSeenTests(AlertTestCase):
    def test_panel_shows_the_numbers_of_now(self):
        def row(metric, value, **labels):
            return {"__name__": f"eve:{metric}", "device": self.switch.pk} | labels, value

        self.prometheus.rows = {
            "eve:(ups|dhcp|ad)": [
                row("ups:on_battery", 1),
                row("ups:minutes_left", 25),
                row("ups:battery_percent", 61),
                row("dhcp:used", 90, scope="10.1.0.0"),
                row("dhcp:size", 100, scope="10.1.0.0"),
                row("dhcp:percent", 90, scope="10.1.0.0"),
                row("dhcp:info", 1, scope="10.1.0.0", name="Kho"),
                row("ad:locked", 6, domain="cty.lan"),
            ]
        }
        wanted = {
            ("ups", "power"): "Đang chạy bằng pin, pin 61%, còn khoảng 25 phút",
            ("dhcp", "10.1.0.0"): "Kho đã cấp 90%, 90 trên 100 địa chỉ",
            ("ad", "locked:cty.lan"): "6 tài khoản đang bị khoá",
        }
        for (kind, item), text in wanted.items():
            found = self.incident(self.switch, "x", kind=kind, item=item)
            page = self.client.get(f"/su-co/bang?chon={found.pk}")
            self.assertContains(page, text)
