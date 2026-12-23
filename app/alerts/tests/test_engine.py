from django.test import TestCase

from alerts.models import DeviceThreshold, Incident, Level, Message
from monitor.models import Monitor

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
