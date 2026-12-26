"""Chuyện đáng ngờ từ nhật ký thiết bị, cổng gần đầy hay nhiều lỗi, thiết bị đặt là Quan trọng."""

from datetime import timedelta

from accounts.models import User
from alerts.models import AlertSettings, Incident, Kind
from inventory.models import Device
from journal.alarm import raise_alarm
from journal.models import Alarm, Seen

from .test_engine import EngineTestCase
from .test_panel import AlertTestCase

What = Alarm.Kind
HOUR = timedelta(hours=1)


class AccessTests(EngineTestCase):
    def setUp(self):
        super().setUp()
        self.fw = self.world.device("FW-1", kind="firewall")
        self.world.run(120)

    def raise_alarm(self, kind, device=None, lasts=HOUR, **more):
        raise_alarm(kind, device, self.world.now, lasts, **more)
        self.world.run(30)

    def test_login_is_a_warning_an_edit_makes_it_urgent(self):
        self.raise_alarm(What.LOGIN, self.fw)
        self.assertEqual(self.titles(), ["FW-1 có người đăng nhập từ máy lạ"])
        self.assertFalse(Incident.objects.get().is_critical)
        self.raise_alarm(What.LOGIN, self.fw, is_urgent=True)
        self.assertEqual(self.titles(), ["FW-1 bị sửa cấu hình từ máy lạ"])
        self.assertTrue(Incident.objects.get().is_critical)

    def test_login_at_night_is_urgent(self):
        self.world.go_to(24, 23)
        self.raise_alarm(What.LOGIN, self.fw)
        self.assertTrue(Incident.objects.get(kind=Kind.ACCESS).is_critical)

    def test_stays_open_until_somebody_takes_it(self):
        self.raise_alarm(What.GUESS, self.fw, timedelta(minutes=1))
        self.world.run(300)
        self.assertEqual(self.titles(), ["FW-1 bị thử sai mật khẩu liên tục"])
        Incident.objects.update(acked_at=self.world.now, acked_by=User.objects.create_user("trung"))
        self.world.run(30)
        self.assertEqual(self.titles(), [])

    def test_logs_close_by_themselves(self):
        self.raise_alarm(What.SOURCE, None, timedelta(minutes=2))
        self.raise_alarm(What.BURST, self.fw, timedelta(minutes=2))
        expected = ["FW-1 gửi nhật ký tăng vọt", "Có nguồn lạ gửi nhật ký vào EveSystem"]
        self.assertCountEqual(self.titles(), expected)
        self.world.run(180)
        self.assertEqual(self.titles(), [])

    def test_every_kind_can_be_turned_off(self):
        for kind in What.values:
            self.raise_alarm(kind, self.fw)
        self.assertEqual(len(self.titles()), 4)
        off = dict.fromkeys(("has_login", "has_guess", "has_source", "has_burst"), False)
        AlertSettings.objects.update_or_create(pk=1, defaults=off)
        self.world.run(30)
        self.assertEqual(self.titles(), [])


class PortTests(EngineTestCase):
    def setUp(self):
        super().setUp()
        self.sw = self.world.device("SW-1")
        self.world.run(120)

    def test_full_port_has_a_margin_a_second_port_joins(self):
        self.world.ports["full"] = {self.sw.pk: {"Gi1/0/10": 95, "Gi1/0/2": 50}}
        self.world.run(30)
        self.assertEqual(self.titles(), ["SW-1, cổng Gi1/0/10 gần đầy băng thông"])
        self.world.ports["full"][self.sw.pk] = {"Gi1/0/10": 80, "Gi1/0/2": 92}
        self.world.run(30)
        self.assertEqual(self.titles(), ["SW-1, cổng Gi1/0/2, 1 cổng khác gần đầy băng thông"])
        self.world.ports["full"][self.sw.pk] = {"Gi1/0/10": 60, "Gi1/0/2": 60}
        self.world.run(30)
        self.assertEqual(self.titles(), [])

    def test_errors_per_minute(self):
        self.world.ports["errors"] = {self.sw.pk: {"Gi1/0/1": 0.9}}
        self.world.run(30)
        self.assertEqual(self.titles(), [])
        self.world.ports["errors"] = {self.sw.pk: {"Gi1/0/1": 1}}
        self.world.run(30)
        self.assertEqual(self.titles(), ["SW-1, cổng Gi1/0/1 có nhiều gói lỗi"])

    def test_servers_and_turned_off_say_nothing(self):
        server = self.world.device("SV-1", kind="server")
        self.world.ports["full"] = {server.pk: {"eth0": 99}}
        self.world.run(60)
        self.assertEqual(self.titles(), [])
        self.world.ports["full"] = {self.sw.pk: {"Gi1/0/1": 99}}
        AlertSettings.objects.update_or_create(pk=1, defaults={"has_port_full": False})
        self.world.run(60)
        self.assertEqual(self.titles(), [])


class ImportanceTests(EngineTestCase):
    """QA-60: máy ảo quan trọng mất kết nối cũng phải là Khẩn cấp."""

    def lose(self, kind, importance):
        device = self.world.device("X-1", kind=kind)
        Device.objects.filter(pk=device.pk).update(importance=importance)
        self.world.device("X-2")
        self.world.run(120)
        self.world.down.add(device.pk)
        self.world.run(120)
        return Incident.objects.filter(device=device).first()

    def test_important_virtual_machine_is_urgent_within_two_minutes(self):
        self.assertTrue(self.lose("vm", "cao").is_critical)

    def test_virtual_machine_by_kind_still_waits(self):
        self.assertIsNone(self.lose("vm", ""))

    def test_ordinary_switch_waits_five_minutes_and_is_a_warning(self):
        self.assertIsNone(self.lose("switch", "thuong"))
        self.world.run(240)
        self.assertFalse(Incident.objects.get().is_critical)


class PageTests(AlertTestCase):
    def test_incident_shows_who_came_in(self):
        row = self.incident(self.switch, "x", kind=Kind.ACCESS, item="login")
        Seen.objects.create(
            device=self.switch,
            at=row.started_at,
            mark="a",
            kind=Seen.Kind.LOGIN,
            username="admin",
            address="10.0.0.66",
        )
        page = self.client.get(row.get_absolute_url())
        self.assertContains(page, "tài khoản admin, từ 10.0.0.66")
