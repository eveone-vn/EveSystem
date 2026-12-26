from datetime import timedelta

from django.test import SimpleTestCase, TestCase

from alerts.models import DeviceThreshold, Incident, Level, Maintenance, Message
from alerts.snapshot import _booted
from delivery.tests.helpers import declare
from monitor.forecast import Forecast
from monitor.models import Monitor
from monitor.tests.helpers import FakePrometheus

from .world import World


class EngineTestCase(TestCase):
    def setUp(self):
        self.world = World(self)

    def subjects(self):
        return list(Message.objects.exclude(released_at=None).values_list("subject", flat=True))

    def titles(self):
        return list(Incident.objects.open().order_by("id").values_list("title", flat=True))


class ConnectionTests(EngineTestCase):
    def test_lost_device_is_told_within_two_minutes_then_told_again_when_back(self):
        switch, _ = self.world.device("SW-KHO"), self.world.device("SW-2")
        self.world.run(120)
        self.assertEqual(self.subjects(), [])
        self.world.down.add(switch.pk)
        self.world.run(120)
        self.assertEqual(self.subjects(), ["KHẨN CẤP: SW-KHO mất kết nối"])
        self.world.run(600)
        self.world.down.clear()
        self.world.run(90)
        self.assertEqual(self.subjects()[1:], ["ĐÃ HẾT: SW-KHO mất kết nối"])
        text = Message.objects.last().text
        self.assertIn("Địa điểm: Trụ sở", text)
        self.assertIn("Kéo dài: 13 phút", text)
        self.assertNotIn("10.0.0.1", text)

    def test_one_missed_probe_is_not_an_incident(self):
        switch = self.world.device("SW-1")
        self.world.run(120)
        for _ in range(4):
            self.world.down.add(switch.pk)
            self.world.run(60)
            self.world.down.clear()
            self.world.run(60)
        self.assertEqual(Incident.objects.count(), 0)

    def test_unstable_device_stays_one_incident(self):
        switch = self.world.device("SW-1")
        self.world.device("SW-2")
        self.world.down.add(switch.pk)
        self.world.run(180)
        for _ in range(3):
            self.world.down.clear()
            self.world.run(30)
            self.world.down.add(switch.pk)
            self.world.run(150)
        self.assertEqual((Incident.objects.count(), len(self.subjects())), (1, 1))

    def test_camera_waits_five_minutes_and_is_a_warning(self):
        camera = self.world.device("CAM-1", kind="camera")
        self.world.device("SW-1")
        self.world.run(60)
        self.world.down.add(camera.pk)
        self.world.run(270)
        self.assertEqual(self.subjects(), [])
        self.world.run(90)
        self.assertEqual(self.subjects(), ["CẢNH BÁO: CAM-1 mất kết nối"])

    def test_lost_gateway_sends_one_message_for_the_whole_site(self):
        self.world.device("SRV-1", kind="server")
        gateway = self.world.device("RT-KHO", "Kho", kind="router", is_gateway=True)
        behind = [self.world.device(f"SW-{n}", "Kho") for n in range(6)]
        self.world.run(120)
        self.world.down |= {gateway.pk, *(device.pk for device in behind)}
        self.world.run(900)
        self.assertEqual(self.subjects(), ["KHẨN CẤP: Kho mất kết nối cả địa điểm"])
        self.assertIn("6 thiết bị phía sau", Message.objects.get().text)
        # Cửa ngõ có lại trước, thiết bị phía sau được kiểm tra trễ hơn vài giây.
        self.world.down.remove(gateway.pk)
        self.world.run(15)
        self.world.down.clear()
        self.world.run(300)
        self.assertEqual(self.subjects()[1:], ["ĐÃ HẾT: Kho mất kết nối cả địa điểm"])

    def test_device_behind_answers_before_the_gateway(self):
        self.world.device("SRV-1", kind="server")
        gateway = self.world.device("RT-KHO", "Kho", kind="router", is_gateway=True)
        behind = [self.world.device(f"SW-{n}", "Kho") for n in range(3)]
        self.world.run(120)
        self.world.down |= {gateway.pk, *(device.pk for device in behind)}
        self.world.run(300)
        for device in behind:
            self.world.down.remove(device.pk)
            self.world.run(30)
        ended = "ĐÃ HẾT: Kho mất kết nối cả địa điểm"
        self.assertEqual(self.subjects()[1:], [ended])
        # Cửa ngõ vẫn im lặng thì báo riêng cửa ngõ, một lần.
        self.world.run(300)
        self.assertEqual(self.subjects()[1:], [ended, "KHẨN CẤP: RT-KHO mất kết nối"])

    def test_device_still_lost_after_gateway_is_back_gets_its_own_message(self):
        self.world.device("SRV-1", kind="server")
        gateway = self.world.device("RT-KHO", "Kho", kind="router", is_gateway=True)
        switch = self.world.device("SW-KHO", "Kho")
        self.world.run(120)
        self.world.down |= {gateway.pk, switch.pk}
        self.world.run(300)
        self.world.down.remove(gateway.pk)
        self.world.run(300)
        self.assertEqual(
            self.subjects()[1:],
            ["ĐÃ HẾT: Kho mất kết nối cả địa điểm", "KHẨN CẤP: SW-KHO mất kết nối"],
        )

    def test_gateway_alone_is_lost_while_the_rest_still_answers(self):
        gateway = self.world.device("FW-TRUSO", kind="firewall", is_gateway=True)
        switch = self.world.device("SW-1")
        self.world.run(60)
        self.world.down.add(gateway.pk)
        self.world.run(180)
        self.world.down.add(switch.pk)
        self.world.run(30)
        self.assertEqual(self.titles(), ["FW-TRUSO mất kết nối"])

    def test_every_site_silent_means_one_message(self):
        devices = [
            self.world.device("FW-TRUSO", kind="firewall", is_gateway=True),
            self.world.device("SW-1"),
            self.world.device("RT-KHO", "Kho", kind="router", is_gateway=True),
            self.world.device("RT-CN1", "Chi nhánh 1", kind="router", is_gateway=True),
        ]
        self.world.run(120)
        self.world.down |= {device.pk for device in devices}
        self.world.run(1200)
        self.assertEqual(self.titles(), ["Không địa điểm nào trả lời"])
        self.assertEqual(len(self.subjects()), 1)
        self.world.down.clear()
        self.world.run(300)
        self.assertEqual((self.titles(), len(self.subjects())), ([], 2))

    def test_muted_and_own_limits(self):
        muted, slow = self.world.device("SRV-1"), self.world.device("SRV-2")
        self.world.device("SRV-3")
        own = DeviceThreshold.objects.create
        own(device=muted, metric="lost", is_muted=True, reason="tắt mỗi tối")
        own(device=slow, metric="lost", seconds=300, reason="đường truyền kém")
        self.world.run(300)
        self.world.down |= {muted.pk, slow.pk}
        self.world.run(240)
        self.assertEqual(self.titles(), [])
        self.world.run(90)
        self.assertEqual(self.titles(), ["SRV-2 mất kết nối"])

    def test_muted_gateway_does_not_hide_the_site(self):
        gateway = self.world.device("RT-KHO", "Kho", kind="router", is_gateway=True)
        switch = self.world.device("SW-KHO", "Kho")
        self.world.device("SW-1")
        DeviceThreshold.objects.create(device=gateway, metric="lost", is_muted=True, reason="x")
        self.world.down |= {gateway.pk, switch.pk}
        self.world.run(180)
        self.assertEqual(self.titles(), ["SW-KHO mất kết nối"])

    def test_no_longer_watched_closes_without_a_message(self):
        switch = self.world.device("SW-1")
        self.world.device("SW-2")
        self.world.down.add(switch.pk)
        self.world.run(180)
        monitor = Monitor.objects.get(device=switch)
        monitor.is_on = False
        monitor.save()
        self.world.run(30)
        self.assertEqual((self.titles(), len(self.subjects())), ([], 1))


class NumberTests(EngineTestCase):
    def setUp(self):
        super().setUp()
        self.server = self.world.device("SRV-1", kind="server")

    def test_disk_rises_to_critical_and_does_not_flap_around_the_limit(self):
        disks = self.world.disks[self.server.pk] = {"C:": 79.9, "D:": 40}
        for percent, level in (
            (79.9, None),
            (80, "warning"),
            (78.5, "warning"),
            (90, "critical"),
            (88.5, "critical"),
            (87, "warning"),
            (77, None),
        ):
            with self.subTest(percent):
                disks["C:"] = percent
                self.world.run(75)
                found = Incident.objects.open().values_list("level", flat=True).first()
                self.assertEqual(found, level)
        self.assertEqual(
            self.subjects(),
            [
                "CẢNH BÁO: SRV-1, C: đã dùng 80%",
                "KHẨN CẤP: SRV-1, C: đã dùng 90%",
                "ĐÃ HẾT: SRV-1, C: đã dùng 87%",
            ],
        )

    def test_disk_that_will_be_full_soon(self):
        self.world.disks[self.server.pk] = {"C:": 70}
        for days, is_open in ((15, False), (14, True), (21, True), (22, False), (None, False)):
            with self.subTest(days):
                self.world.forecasts = {self.server.pk: {"C:": Forecast(True, days)}}
                self.world.engine.forecast_at = None
                self.world.run(75)
                self.assertEqual(Incident.objects.open().exists(), is_open)
        self.assertRegex(self.subjects()[0], r"^CẢNH BÁO: SRV-1, C: dự báo đầy ngày \d\d/\d\d$")
        self.assertEqual(len(self.subjects()), 2)

    def test_forecast_becomes_full_without_a_second_warning(self):
        disks = self.world.disks[self.server.pk] = {"C:": 79}
        self.world.forecasts = {self.server.pk: {"C:": Forecast(True, 3)}}
        self.world.run(75)
        disks["C:"] = 81
        self.world.run(75)
        self.assertEqual((self.titles(), len(self.subjects())), (["SRV-1, C: đã dùng 81%"], 1))

    def test_muted_disk_has_no_forecast_either(self):
        DeviceThreshold.objects.create(device=self.server, metric="disk", is_muted=True)
        self.world.disks[self.server.pk] = {"C:": 99}
        self.world.forecasts = {self.server.pk: {"C:": Forecast(True, 1)}}
        self.world.run(75)
        self.assertEqual(self.titles(), [])

    def test_missing_numbers_do_not_close_an_incident(self):
        self.world.disks[self.server.pk] = {"C:": 95}
        self.world.run(30)
        self.world.disks.clear()
        self.world.run(60)
        self.assertEqual(len(self.titles()), 1)
        self.world.disks[self.server.pk] = {"D:": 10}
        self.world.run(30)
        self.assertEqual(self.titles(), [])

    def test_cpu_above_limit(self):
        self.world.load["cpu"][self.server.pk] = 90
        self.world.run(30)
        self.assertEqual(self.titles(), [])
        self.world.load["cpu"][self.server.pk] = 97
        self.world.run(30)
        self.assertEqual(self.titles(), ["SRV-1, CPU trên 90% liên tục"])

    def test_second_broken_disk_is_told_again(self):
        parts = self.world.parts[self.server.pk] = {("raid", "Volume 1"): 2, ("disk", "Disk 2"): 2}
        self.world.run(75)
        incident = Incident.objects.get()
        self.assertEqual((incident.level, len(incident.parts)), (Level.CRITICAL, 2))
        parts[("disk", "Disk 3")] = 2
        parts[("fan", "NAS")] = 1
        self.world.run(75)
        self.assertEqual(Incident.objects.count(), 2)
        self.assertEqual(len(self.subjects()), 2)
        self.assertIn("Thêm Ổ cứng Disk 3", incident.events.get(kind="raised").text)


class CollectorTests(EngineTestCase):
    def test_prometheus_down_is_its_own_incident(self):
        switch = self.world.device("SW-1")
        self.world.device("SW-2")
        self.world.down.add(switch.pk)
        self.world.run(180)
        self.world.is_prometheus_down = True
        self.world.run(90)
        self.assertEqual(len(self.titles()), 1)
        self.world.run(60)
        self.assertEqual(self.titles()[1:], ["Không thu được số liệu, prometheus không trả lời"])
        self.world.is_prometheus_down = False
        self.world.run(30)
        self.assertEqual(self.titles(), ["SW-1 mất kết nối"])

    def test_restart_in_the_middle_does_not_send_again(self):
        switch = self.world.device("SW-1")
        self.world.device("SW-2")
        self.world.down.add(switch.pk)
        self.world.run(180)
        self.world.probes = {key: [] for key in self.world.probes}
        self.world.engine = type(self.world.engine)()
        self.world.run(300)
        self.assertEqual((Incident.objects.count(), len(self.subjects())), (1, 1))

    def test_one_collector_down(self):
        self.world.device("SW-1")
        self.world.broken = ["snmp_exporter"]
        self.world.run(30)
        self.assertEqual(self.titles(), ["Không thu được số liệu, snmp_exporter không trả lời"])
        # Prometheus hỏng theo thì chưa biết snmp_exporter đã chạy lại, không báo là đã hết.
        self.world.is_prometheus_down = True
        self.world.run(240)
        self.assertEqual(Incident.objects.open().count(), 2)


class GroupingTests(EngineTestCase):
    def test_first_goes_now_the_rest_within_a_minute_go_together(self):
        switches = [self.world.device(f"SW-{n}") for n in range(4)]
        self.world.device("SW-X")
        self.world.run(120)
        self.world.down.add(switches[0].pk)
        self.world.run(20)
        self.world.down |= {device.pk for device in switches}
        self.world.run(240)
        self.assertEqual(len(self.subjects()), 2)
        self.assertEqual(sum(m.incidents.count() for m in Message.objects.all()), 4)

    def test_short_incident_that_was_never_sent_has_no_recovery(self):
        disks = self.world.disks
        first, second = (self.world.device(f"SRV-{n}") for n in (1, 2))
        disks[first.pk] = {"C:": 95}
        disks[second.pk] = {"C:": 10}
        self.world.run(15)
        disks[second.pk]["C:"] = 95
        self.world.run(15)
        disks[second.pk]["C:"] = 10
        self.world.run(120)
        self.assertEqual(self.subjects(), ["KHẨN CẤP: SRV-1, C: đã dùng 95%"])
        self.assertEqual(Incident.objects.count(), 2)

    def test_reminders_thin_out_and_stop_when_acked(self):
        switch = self.world.device("SW-1")
        self.world.device("SW-2")
        self.world.down.add(switch.pk)
        self.world.run(120)
        start = Message.objects.get().released_at
        self.world.run(11 * 3600)
        rows = Message.objects.filter(kind="reminder").values_list("released_at", flat=True)
        minutes = [round((at - start).total_seconds() / 60) for at in rows]
        self.assertEqual(minutes, [30, 150, 390, 630])
        incident = Incident.objects.get()
        incident.acked_at, incident.remind_at = self.world.now, None
        incident.save()
        self.world.run(5 * 3600)
        self.assertEqual(Message.objects.filter(kind="reminder").count(), 4)


class UnreadTests(EngineTestCase):
    def test_told_as_a_warning_until_numbers_are_back(self):
        server = self.world.device("SRV-1", kind="server")
        self.world.device("SW-1")
        self.world.run(60)
        self.world.unread = {server.pk}
        self.world.run(120)
        title = "SRV-1 còn kết nối nhưng không đọc được số liệu"
        self.assertEqual(self.subjects(), [f"CẢNH BÁO: {title}"])
        self.world.unread = set()
        self.world.run(120)
        self.assertEqual(self.subjects()[1:], [f"ĐÃ HẾT: {title}"])

    def test_muted_device(self):
        server = self.world.device("PC-1", kind="server")
        DeviceThreshold.objects.create(device=server, metric="lost", is_muted=True)
        self.world.unread = {server.pk}
        self.world.run(120)
        self.assertEqual(self.subjects(), [])


class VpnTests(EngineTestCase):
    def setUp(self):
        super().setUp()
        self.fw = self.world.device("FW-1", kind="firewall")
        self.world.vpns[self.fw.pk] = {"HN": 1, "CT": 1}
        self.world.run(120)

    def cut(self, name):
        self.world.vpns[self.fw.pk][name] = 0
        self.world.cut.add((self.fw.pk, name))

    def test_each_tunnel_is_its_own_incident(self):
        self.cut("HN")
        self.world.run(30)
        row = Incident.objects.get()
        self.assertEqual((row.kind, row.item, row.is_critical), ("vpn", "HN", False))
        self.assertEqual(row.title, "FW-1, đường VPN HN bị ngắt")
        self.world.vpns[self.fw.pk]["HN"] = 1
        self.world.cut.clear()
        self.world.run(30)
        self.assertFalse(Incident.objects.open().exists())

    def test_pair_of_firewalls_with_one_tunnel_is_one_incident(self):
        """QA-54: hai FortiGate chạy HA."""
        pair = self.world.device("FW-2", kind="firewall")
        far = self.world.device("FW-3", place="Chi nhánh", kind="firewall")
        for device in (pair, far):
            self.world.vpns[device.pk] = {"HN": 0}
            self.world.cut.add((device.pk, "HN"))
        self.cut("HN")
        self.world.run(120)
        titles = ["FW-1, FW-2, đường VPN HN bị ngắt", "FW-3, đường VPN HN bị ngắt"]
        self.assertCountEqual(self.titles(), titles)

    def test_silent_firewall_says_nothing_about_its_tunnels(self):
        self.cut("HN")
        self.world.run(30)
        self.world.vpns.clear()
        self.world.unread.add(self.fw.pk)
        self.world.run(30)
        self.assertTrue(Incident.objects.open().filter(kind="vpn").exists())
        # Đọc lại được mà đường hầm không còn trên tường lửa thì đóng.
        self.world.unread.clear()
        self.world.vpns[self.fw.pk] = {"CT": 1}
        self.world.run(30)
        self.assertFalse(Incident.objects.open().filter(kind="vpn").exists())


class RebootTests(EngineTestCase):
    def setUp(self):
        super().setUp()
        self.server = self.world.device("SRV-1", kind="server")
        self.world.run(300)

    def boot(self):
        self.world.booted[self.server.pk] = self.world.second

    def test_told_once_then_closes_by_itself(self):
        self.boot()
        self.world.run(3 * 3600)
        self.assertEqual(self.subjects(), ["CẢNH BÁO: SRV-1 khởi động lại ngoài giờ bảo trì"])
        text = Message.objects.get().text
        self.assertIn("Khởi động lúc: 09:05, 23/12/2026", text)
        self.assertNotIn("Nhận xử lý", text)
        incident = Incident.objects.get()
        self.assertEqual(incident.lasted, 3600)
        self.assertEqual(incident.reminders, 0)

    def test_stays_open_when_it_stops_answering_again(self):
        self.boot()
        self.world.run(120)
        self.world.booted.clear()
        self.world.run(120)
        self.assertEqual(Incident.objects.open().count(), 1)

    def test_maintenance_counts_from_the_moment_it_booted(self):
        now = self.world.now
        Maintenance.objects.create(
            device=self.server, starts_at=now, ends_at=now + timedelta(minutes=10), reason="vá lỗi"
        )
        self.boot()
        self.world.run(1200)
        self.assertEqual(Incident.objects.count(), 0)
        self.boot()
        self.world.run(60)
        self.assertEqual(Incident.objects.count(), 1)

    def test_night_reboot_is_in_the_morning_message(self):
        declare()
        self.world.go_to(24, 2)
        self.boot()
        self.world.run(3700)
        self.world.go_to(24, 8)
        self.world.run(60)
        self.assertEqual(self.subjects(), ["Tin sáng thứ Năm, 24/12/2026"])
        self.assertIn("SRV-1 khởi động lại", Message.objects.get().text)


class BootedTests(SimpleTestCase):
    def test_which_devices_have_just_booted(self):
        fake = FakePrometheus(self)
        day = 86400
        # 1: vừa khởi động lại. 2: mới thêm. 3: bộ đếm 32 bit quay về 0 sau 497 ngày.
        fake.rows = {
            "< 3600": [({"device": key}, 300) for key in (1, 2, 3)],
            "max_over_time": [
                ({"device": 1}, 9 * day),
                ({"device": 2}, 300),
                ({"device": 3}, 496 * day),
            ],
        }
        self.assertEqual(_booted(), {1: 300})
        self.assertIn('device=~"1|2|3"', fake.asked[1])
        fake.rows = {}
        self.assertEqual(_booted(), {})
