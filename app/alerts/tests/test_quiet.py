from datetime import date, datetime, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from alerts.models import Incident, Maintenance, Message
from alerts.quiet import WorkHours
from delivery.models import Delivery, DeliverySettings
from delivery.tests.helpers import declare
from expiry.models import Expiry
from work.models import Task

from .world import World


def moment(day, hour, minute=0):
    return timezone.make_aware(datetime(2026, 12, day, hour, minute))


class HoursTests(TestCase):
    def test_opening(self):
        hours = WorkHours(DeliverySettings())
        # 26/12/2026 là thứ Bảy.
        self.assertEqual(hours.opened_at(moment(26, 17, 29)), moment(26, 8))
        for closed in (moment(26, 17, 30), moment(27, 10), moment(24, 7, 59)):
            self.assertIsNone(hours.opened_at(closed))
        self.assertEqual(hours.next_opening(moment(26, 18)), moment(28, 8))
        self.assertEqual(hours.next_opening(moment(24, 1)), moment(24, 8))


class QuietTestCase(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser("trung", password="x")
        self.world = World(self)
        declare()

    def told(self):
        return list(Message.objects.exclude(released_at=None).values_list("subject", flat=True))


class NightTests(QuietTestCase):
    def setUp(self):
        super().setUp()
        self.server = self.world.device("SRV-1", kind="server")
        self.world.device("SRV-2", kind="server")
        self.world.go_to(24, 1)

    def test_warning_waits_for_the_morning_message(self):
        disks = self.world.disks[self.server.pk] = {"C:": 85, "D:": 85}
        self.world.run(60)
        disks["D:"] = 20
        self.world.run(60)
        self.assertEqual(self.told(), [])
        Task.objects.create(
            kind="check", title="Kiểm tra UPS", assignee=self.user, due_on=date(2026, 12, 24)
        )
        Expiry.objects.create(name="mail.congty.example", kind="ssl", expires_on=date(2026, 12, 31))
        self.world.go_to(24, 7, 59)
        self.world.run(120)
        self.assertEqual(self.told(), ["Tin sáng thứ Năm, 24/12/2026"])
        text = Message.objects.get().text
        for part in (
            "Cảnh báo ngoài giờ: 2",
            "- SRV-1, C: đã dùng 85%, từ 01:00, đang mở",
            "- SRV-1, D: đã dùng 85%, từ 01:00, đã hết lúc 01:01",
            "Việc hôm nay: 1\n- Kiểm tra UPS",
            "- mail.congty.example, còn 7 ngày",
        ):
            self.assertIn(part, text)
        self.assertEqual(Delivery.objects.count(), 2)
        # Đã báo trong tin sáng thì khi hết phải có tin.
        disks["C:"] = 20
        self.world.run(120)
        self.assertEqual(self.told()[1:], ["ĐÃ HẾT: SRV-1, C: đã dùng 85%"])

    def test_first_morning_of_the_month_asks_for_the_report(self):
        for day, is_asked in ((1, True), (2, False)):
            self.world.go_to(day, 8)
            self.world.run(30)
            text = Message.objects.order_by("pk").last().text
            self.assertEqual("Báo cáo tháng 11/2026 chưa gửi" in text, is_asked)

    def test_critical_goes_at_night(self):
        self.world.disks[self.server.pk] = {"C:": 85}
        self.world.run(60)
        self.world.disks[self.server.pk] = {"C:": 95}
        self.world.run(60)
        self.assertEqual(self.told(), ["KHẨN CẤP: SRV-1, C: đã dùng 95%"])

    def test_no_morning_message_on_sunday(self):
        self.world.go_to(27, 7, 59)
        self.world.run(120)
        self.assertEqual(self.told(), [])

    def test_late_start_sends_the_alert_instead(self):
        self.world.disks[self.server.pk] = {"C:": 85}
        self.world.run(60)
        self.world.go_to(24, 12)
        self.world.run(60)
        self.assertEqual(self.told(), ["CẢNH BÁO: SRV-1, C: đã dùng 85%"])

    def test_morning_message_turned_off(self):
        declare(is_morning_on=False)
        self.world.disks[self.server.pk] = {"C:": 85}
        self.world.run(60)
        self.world.go_to(24, 8)
        self.world.run(60)
        self.assertEqual(self.told(), ["CẢNH BÁO: SRV-1, C: đã dùng 85%"])

    def test_reminder_of_a_warning_waits_for_work_hours(self):
        self.world.go_to(23, 17, 20)
        self.world.disks[self.server.pk] = {"C:": 85}
        self.world.run(3600)
        self.assertEqual(self.told(), ["CẢNH BÁO: SRV-1, C: đã dùng 85%"])
        self.assertEqual(Incident.objects.get().remind_at, moment(24, 8))


class MaintenanceTests(QuietTestCase):
    def setUp(self):
        super().setUp()
        declare(is_morning_on=False)
        self.switch = self.world.device("SW-1")
        self.other = self.world.device("SW-2", "Kho")
        self.world.device("SW-3")
        self.world.run(120)

    def plan(self, minutes, **target):
        now = self.world.now
        return Maintenance.objects.create(
            starts_at=now, ends_at=now + timedelta(minutes=minutes), reason="đổi switch", **target
        )

    def test_nothing_is_sent_when_it_is_over_in_time(self):
        plan = self.plan(30, site=self.switch.site)
        self.world.down |= {self.switch.pk, self.other.pk}
        self.world.run(1200)
        self.world.down.clear()
        self.world.run(1200)
        self.assertEqual(self.told(), ["KHẨN CẤP: SW-2 mất kết nối", "ĐÃ HẾT: SW-2 mất kết nối"])
        self.assertEqual(plan.incidents.count(), 1)
        self.assertEqual([task.device for task in Task.objects.all()], [self.other])

    def test_told_at_once_when_still_lost_at_the_end(self):
        self.plan(30, device=self.switch)
        self.world.down.add(self.switch.pk)
        self.world.run(1700)
        self.assertEqual(self.told(), [])
        self.world.run(120)
        self.assertEqual(self.told(), ["KHẨN CẤP: SW-1 mất kết nối"])

    def test_recovery_during_maintenance_is_told_at_the_end(self):
        self.world.down.add(self.switch.pk)
        self.world.run(120)
        self.plan(30, device=self.switch)
        self.world.down.clear()
        self.world.run(600)
        self.assertEqual(len(self.told()), 1)
        self.world.run(1300)
        self.assertEqual(self.told()[1:], ["ĐÃ HẾT: SW-1 mất kết nối"])


class TaskTests(QuietTestCase):
    def test_one_task_for_one_incident(self):
        switch = self.world.device("SW-1")
        self.world.device("SW-2")
        self.world.down.add(switch.pk)
        self.world.run(14 * 60)
        self.assertEqual(Task.objects.count(), 0)
        self.world.run(3 * 60)
        task = Task.objects.get()
        self.assertEqual(
            (task.title, task.device, task.assignee),
            ("Xử lý sự cố: SW-1 mất kết nối", switch, self.user),
        )
        task.cancel("Nhầm", self.user)
        self.world.run(600)
        self.assertEqual(Task.objects.count(), 1)

    def test_warning_makes_no_task(self):
        server = self.world.device("SRV-1", kind="server")
        self.world.disks[server.pk] = {"C:": 85}
        self.world.run(1200)
        self.assertEqual(Task.objects.count(), 0)
