"""Danh sách Thiết bị: tình trạng, CPU, RAM, lọc theo tình trạng, nút Kết nối."""

import time

from django.test import SimpleTestCase
from django.utils import timezone

from alerts.models import Incident
from monitor.models import Monitor
from monitor.templatetags.so_lieu import duong_nho
from monitor.tests.helpers import FakePrometheus

from .test_devices import InventoryTestCase


class LineTests(SimpleTestCase):
    def test_gap_breaks_the_line(self):
        self.assertEqual(len(duong_nho([10, 20, None, 30, 40])), 2)
        self.assertEqual(duong_nho([None, 5, None]), [])

    def test_line_stays_inside_the_frame(self):
        (line,) = duong_nho([-5, 0, 100, 400])
        points = [tuple(map(float, spot.split(","))) for spot in line.split()]
        self.assertEqual((points[0][0], points[-1][0]), (0, 96))
        self.assertTrue(all(0 <= y <= 28 for _, y in points))


class StatusTests(InventoryTestCase):
    def setUp(self):
        super().setUp()
        self.prometheus = FakePrometheus(self)
        self.good, self.bad, self.lost = (
            self.add_device(name, mgmt_ip="10.0.0.1") for name in ("TOT", "XEM", "MAT")
        )
        self.new = self.add_device("MOI")
        for device in (self.good, self.bad, self.lost):
            Monitor.objects.create(device=device)
        Incident.objects.create(
            kind="disk",
            level="warning",
            title="Ổ đĩa",
            device=self.bad,
            site=self.hq,
            started_at=timezone.now(),
        )
        hour = int(time.time()) // 3600 * 3600
        self.prometheus.rows = {
            "probe_success": [
                ({"device": self.good.pk}, 1),
                ({"device": self.bad.pk}, 1),
                ({"device": self.lost.pk}, 0),
            ],
            "avg_over_time(eve:cpu": [
                ({"device": str(self.good.pk)}, [(hour - 3600, 20), (hour, 30)])
            ],
            "eve:cpu:percent": [({"device": self.good.pk}, 42), ({"device": self.bad.pk}, 95)],
            "eve:ram:percent": [({"device": self.good.pk}, 61)],
        }

    def names(self, query):
        page = self.client.get(f"/thiet-bi{query}")
        return [row.name for row in page.context["page"].object_list]

    def test_groups_count_and_filter(self):
        page = self.client.get("/thiet-bi")
        self.assertEqual(
            {key: count for key, _, count in page.context["groups"]},
            {"tot": 1, "can-xem": 1, "mat": 1, "chua": 1},
        )
        for key, name in {"tot": "TOT", "can-xem": "XEM", "mat": "MAT", "chua": "MOI"}.items():
            self.assertEqual(self.names(f"?tinh-trang={key}"), [name])
        self.assertEqual(len(self.names("?tinh-trang=la")), 4)
        self.assertEqual(self.names("?tinh-trang=tot&tim=xem"), [])

    def test_numbers_and_trend(self):
        page = self.client.get("/thiet-bi")
        rows = {row.name: row for row in page.context["page"].object_list}
        self.assertEqual(rows["TOT"].load["cpu"], {"value": 42, "level": ""})
        self.assertEqual(rows["XEM"].load["cpu"]["level"], "danger")
        self.assertEqual(rows["TOT"].trend[-2:], [20, 30])
        self.assertEqual(len(rows["TOT"].trend), 24)
        self.assertContains(page, 'class="spark"', count=1)

    def test_warranty_filter_shows_dates_instead_of_the_trend(self):
        self.good.warranty_until = timezone.localdate()
        self.good.save()
        page = self.client.get("/thiet-bi?bao-hanh=sap")
        self.assertContains(page, "Bảo hành tới")
        self.assertNotContains(page, "CPU 24 giờ")

    def test_prometheus_down_is_said_once_and_list_still_works(self):
        self.prometheus.is_down = True
        page = self.client.get("/thiet-bi")
        self.assertContains(page, "Chưa đọc được số liệu giám sát", count=1)
        self.assertEqual(len(page.context["page"].object_list), 4)

    def test_retired_list_has_no_groups(self):
        self.new.is_active = False
        self.new.save()
        page = self.client.get("/thiet-bi?ngung=1")
        self.assertNotContains(page, 'class="pills"')

    def test_only_super_admin_sees_connect(self):
        path = f"/thiet-bi/{self.good.pk}/ssh"
        self.assertContains(self.client.get("/thiet-bi"), path)
        self.assertNotContains(self.client.get("/thiet-bi"), f"/thiet-bi/{self.new.pk}/ssh")
        self.user.is_superuser = False
        self.user.save()
        self.assertNotContains(self.client.get("/thiet-bi"), path)
