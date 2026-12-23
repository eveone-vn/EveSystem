from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase

from inventory.models import Device, Site
from work.models import Task


class FindTests(TestCase):
    def setUp(self):
        site = Site.objects.create(name="Đà Nẵng")
        self.device = Device.objects.create(
            name="FW-01", kind="firewall", site=site, place="Phòng máy chủ", mgmt_ip="10.0.0.1"
        )
        user = get_user_model().objects.create_user("trung", password="x")
        self.task = Task.objects.create(
            title="Khởi động lại tường lửa", kind="repair", assignee=user, due_on=date(2026, 12, 23)
        )

    def test_devices(self):
        for text in ("tuong lua", "TƯỜNG LỬA", "da nang", "phong may", "10.0.0", "đà fw"):
            self.assertEqual(list(Device.objects.search(text)), [self.device], text)
        for text in ("may in", "ha noi", "%"):
            self.assertEqual(list(Device.objects.search(text)), [], text)

    def test_tasks(self):
        for text in ("tuong lua", "khoi dong", "lửa"):
            self.assertEqual(list(Task.objects.search(text)), [self.task], text)
        self.task.device = self.device
        self.task.save()
        self.assertEqual(list(Task.objects.search("da nang fw")), [])
        self.assertEqual(list(Task.objects.search("fw tuong")), [self.task])
