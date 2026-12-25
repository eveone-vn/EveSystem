import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from accounts.tests.helpers import AccountTestCase, HttpsClient
from inventory.models import Device, Site
from monitor import charts, dashboards, status
from monitor.models import Dashboard, Monitor
from monitor.prometheus import query

from .helpers import FakePrometheus

VMFS = "5c18205f-7fb22b14-d42f-3cfdfebcea3c"


def watch(name, site, **fields):
    device = Device.objects.create(name=name, kind="switch", site=site, mgmt_ip="10.0.0.1")
    Monitor.objects.create(device=device, **fields)
    return device


class ChartTests(TestCase):
    def setUp(self):
        self.prometheus = FakePrometheus(self)

    def test_missing_moments_stay_empty_and_bandwidth_is_scaled(self):
        self.prometheus.rows = {
            "eve:port:in_bps": [({}, [(3600, 2_500_000), (3720, "NaN")])],
            "eve:port:out_bps": [({}, [(3660, 500_000)])],
        }
        found = charts.read(1, charts.CHARTS["port"], charts.PERIODS["1h"], "wan1", now=7245)
        self.assertEqual((found["times"][0], found["times"][-1]), (3600, 7200))
        self.assertEqual(found["unit"], "Mbps")
        self.assertEqual(found["lines"][0]["values"][:3], [2.5, None, None])
        self.assertEqual(found["lines"][1]["values"][:3], [None, 0.5, None])

    def test_strange_numbers_are_ignored(self):
        self.prometheus.rows["cpu"] = [
            ({"device": 1}, "NaN"),
            ({"device": 2}, "+Inf"),
            ({"device": 3}, 5),
        ]
        self.assertEqual([row.device_id for row in query("cpu")], [3])

    def test_port_name_cannot_change_the_query(self):
        charts.read(1, charts.CHARTS["port"], charts.DAY, 'x"} or up{a="', now=0)
        self.assertIn('port="x\\"} or up{a=\\""}', self.prometheus.asked[0])

    def test_only_charts_with_data_are_offered(self):
        self.prometheus.names = [
            {"__name__": "eve:port:in_bps", "port": "ether10"},
            {"__name__": "eve:port:out_bps", "port": "ether2"},
            {"__name__": "eve:cpu:percent"},
            {"__name__": "eve:uptime:seconds"},
        ]
        found = charts.available(1, charts.DAY)
        self.assertEqual(found, {"cpu": [""], "port": ["ether2", "ether10"]})

    def test_datastore_code_is_shortened(self):
        self.assertEqual(charts.readable(VMFS), "datastore 5c18205f")
        self.assertEqual(charts.readable("Volume 1"), "Volume 1")


class StatusTests(TestCase):
    def setUp(self):
        self.prometheus = FakePrometheus(self)
        self.head, self.branch = (Site.objects.create(name=n) for n in ("Trụ sở", "Chi nhánh"))

    def test_sites_with_lost_devices_come_first(self):
        up, down, new = (watch(name, self.head) for name in ("SW-1", "SW-2", "SW-3"))
        far = watch("RT-1", self.branch)
        self.prometheus.rows = {
            "probe_success": [({"device": up.pk}, 1), ({"device": down.pk}, 0)]
            + [({"device": far.pk}, 1)]
        }
        first, second = status.by_site()
        self.assertEqual((first["site"], first["online"], first["total"]), (self.head, 1, 3))
        self.assertEqual((first["lost"], first["unknown"]), ([down], [new]))
        self.assertEqual((second["site"], second["online"]), (self.branch, 1))

    def test_devices_no_longer_watched_are_left_out(self):
        shown, off = watch("SRV-1", self.head), watch("SRV-2", self.head, is_on=False)
        self.prometheus.rows = {
            "eve:disk:percent": [
                ({"device": shown.pk, "disk": "C:"}, 89.6),
                ({"device": off.pk, "disk": "D:"}, 99),
                ({"device": 999, "disk": "D:"}, 99),
            ],
        }
        (disk,) = status.fullest_disks(5)
        self.assertEqual((disk.device, disk.shown, disk.level), (shown, 89, "warning"))

    def test_one_device_gathers_every_number(self):
        labels = {"device": 1}
        self.prometheus.rows = {
            '{__name__=~"eve:.+"': [
                (labels | {"__name__": "eve:cpu:percent"}, 12),
                (labels | {"__name__": "eve:disk:percent", "disk": "C:"}, 90),
                (labels | {"__name__": "eve:disk:used_bytes", "disk": "C:"}, 9),
                (labels | {"__name__": "eve:disk:size_bytes", "disk": "C:"}, 10),
                (labels | {"__name__": "eve:hardware:state", "part": "fan", "name": "1"}, 0),
                (labels | {"__name__": "eve:hardware:state", "part": "raid", "name": "md0"}, 2),
                (labels | {"__name__": "eve:port:up", "port": "ether2"}, 0),
                (labels | {"__name__": "eve:port:in_bps", "port": "ether1"}, 5),
            ],
            "ifAlias": [(labels | {"ifName": "ether1", "ifAlias": "Nối Internet"}, 1)],
            "probe_success": [(labels, 0)],
            "eve:disk:percent{": [(labels | {"disk": "C:"}, [(0, 80), (8 * 86400, 88)])],
        }
        now = status.of_device(1)
        self.assertEqual((now.cpu, now.ram, now.online), (12, None, False))
        self.assertEqual((now.disks[0].level, now.disks[0].used), ("danger", 9))
        self.assertEqual(now.disks[0].forecast.days, 12)
        self.assertEqual([item["name"] for item in now.hardware], ["md0", "1"])
        self.assertEqual([port.alias for port in now.ports], ["Nối Internet", ""])
        self.assertEqual((len(now.broken), len(now.fine), now.ports_down), (1, 1, 1))


class ArrangeTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user("trung")
        self.page = dashboards.of_user(user)[0]

    def rows(self, **changes):
        rows = [
            {name: item[name] for name in ("id", "x", "y", "w", "h")} for item in self.page.widgets
        ]
        rows[0] |= changes
        return rows

    def arrange(self, rows):
        return dashboards.arrange(self.page, json.dumps(rows))

    def test_move_hide_remove(self):
        rows = self.rows(x=1, w=6)
        rows[1]["hidden"] = True
        rows[2] |= {"hidden": True, "removed": True}
        self.assertTrue(self.arrange(rows))
        self.assertEqual([item["id"] for item in self.page.widgets], [1, 2, *range(4, 14)])
        self.assertEqual([item["id"] for item in dashboards.hidden(self.page)], [2])
        self.assertEqual((self.page.widgets[0]["x"], self.page.widgets[0]["w"]), (1, 6))

    def test_wrong_layout_changes_nothing(self):
        before = list(self.page.widgets)
        wrong = [
            self.rows(x=-1),
            self.rows(x=8),
            self.rows(w=1),
            self.rows(h=99),
            self.rows(y=10**9),
            self.rows(x="a"),
            self.rows(x=None),
            self.rows(id=77),
            self.rows()[1:],
            [*self.rows(), {"id": 14, "x": 0, "y": 0, "w": 4, "h": 4}],
            {"id": 1},
            [1],
            None,
        ]
        for rows in wrong:
            with self.subTest(rows=rows):
                self.assertFalse(self.arrange(rows))
                self.assertEqual(self.page.widgets, before)
        for text in ("", "[", '[{"id": 1e999}]', "[" * 100_000):
            with self.subTest(text):
                self.assertFalse(dashboards.arrange(self.page, text))


class PageTests(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.prometheus = FakePrometheus(self)
        self.sign_in()
        self.site = Site.objects.create(name="Trụ sở")
        self.device = watch("FW-1", self.site, is_gateway=True)

    def test_first_visit_makes_two_pages_with_the_gateway(self):
        for path in ("/", "/tong-quan"):
            self.assertContains(self.client.get(path), "Băng thông Internet, Trụ sở")
        names = Dashboard.objects.order_by("position").values_list("name", flat=True)
        self.assertEqual(list(names), ["Bàn điều hành", "Theo sơ đồ"])

    def test_pages_belong_to_one_account(self):
        other = get_user_model().objects.create_user("khac")
        page = dashboards.of_user(other)[0]
        for path in ("", "/sua", "/them", "/o/2"):
            with self.subTest(path):
                url = f"/tong-quan/{page.pk}{path}"
                self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(f"/tong-quan/{page.pk}/xoa").status_code, 404)
        self.assertEqual(self.client.post(f"/tong-quan/{page.pk}/sua").status_code, 404)
        self.assertTrue(Dashboard.objects.filter(pk=page.pk).exists())

    def test_every_new_address_needs_login(self):
        self.client.get("/tong-quan")
        page, device = Dashboard.objects.first().pk, self.device.pk
        for path in (
            "/tong-quan",
            "/tong-quan/them",
            "/tong-quan/so-lieu",
            "/tong-quan/bieu-do",
            f"/tong-quan/{page}/sua",
            f"/tong-quan/{page}/o/2",
            f"/thiet-bi/{device}/tinh-trang",
            f"/thiet-bi/{device}/bieu-do/cpu",
        ):
            with self.subTest(path):
                self.assertEqual(HttpsClient().get(path).status_code, 302)

    def test_add_page_then_chart_then_delete(self):
        self.client.get("/tong-quan")
        self.client.post("/tong-quan/them", {"name": "Máy chủ"})
        page = Dashboard.objects.get(name="Máy chủ")
        answer = self.client.post("/tong-quan/them", {"name": "MÁY CHỦ"})
        self.assertContains(answer, "Đã có trang tên này")
        url = f"/tong-quan/{page.pk}"
        chart = {"kind": "chart", "device": self.device.pk, "chart": "port|wan1"}
        self.assertRedirects(self.client.post(f"{url}/them", chart), f"{url}/sua")
        self.assertContains(self.client.get(url), "Băng thông, FW-1, wan1")
        for wrong in ({"chart": "la|"}, {"device": ""}, {"device": 999}, {"kind": "la"}):
            with self.subTest(wrong):
                self.assertEqual(self.client.post(f"{url}/them", chart | wrong).status_code, 200)
        self.device.delete()
        self.assertContains(self.client.get(url), "Thiết bị này đã bị xoá")
        self.client.post(f"{url}/xoa")
        first, last = Dashboard.objects.order_by("position")
        self.client.post(f"/tong-quan/{first.pk}/xoa")
        # Còn một trang thì không xoá được nữa.
        self.client.post(f"/tong-quan/{last.pk}/xoa")
        self.assertEqual(Dashboard.objects.get(), last)

    def test_prometheus_down_is_told_apart_from_lost_device(self):
        self.prometheus.is_down = True
        self.client.get("/tong-quan")
        page = Dashboard.objects.first()
        numbers = {item["kind"]: item["id"] for item in page.widgets}
        for path in (
            "/tong-quan/so-lieu",
            *(f"/tong-quan/{page.pk}/o/{numbers[k]}" for k in ("day", "load", "disks")),
        ):
            with self.subTest(path):
                answer = self.client.get(path)
                self.assertContains(answer, "Không đọc được số liệu", status_code=503)
                self.assertNotContains(answer, "Mất kết nối", status_code=503)
        # Sự cố lấy từ cơ sở dữ liệu nên ô Cảnh báo, khối Cần xử lý vẫn dùng được.
        self.assertContains(self.client.get("/tong-quan/so-lieu"), "Cảnh báo", status_code=503)
        queue = f"/tong-quan/{page.pk}/o/{numbers['queue']}"
        self.assertContains(self.client.get(queue), "Không có sự cố nào đang mở")
        self.assertEqual(
            self.client.get(f"/thiet-bi/{self.device.pk}/bieu-do/cpu").status_code, 503
        )
        self.assertContains(
            self.client.get(self.device.get_absolute_url()), "Prometheus không trả lời"
        )

    def test_device_that_answers_ping_only_is_pointed_out(self):
        self.prometheus.rows = {"probe_success": [({"device": self.device.pk}, 1)]}
        note, url = "không đọc được số liệu", f"/thiet-bi/{self.device.pk}/tinh-trang"
        self.assertNotContains(self.client.get(url), note)
        self.prometheus.rows["max(max_over_time(up"] = [({}, 0)]
        self.assertContains(self.client.get(url), note)

    def test_unknown_chart_or_period(self):
        url = f"/thiet-bi/{self.device.pk}/bieu-do"
        self.assertEqual(self.client.get(f"{url}/la").status_code, 404)
        self.assertEqual(len(self.client.get(f"{url}/cpu?khoang=la").json()["times"]), 289)

    def test_refresh_does_not_keep_the_session_alive(self):
        def expiry():
            return self.client.session.model.objects.get(
                pk=self.client.session.session_key
            ).expire_date

        early = timezone.now() + timedelta(minutes=5)
        self.client.session.model.objects.update(expire_date=early)
        answer = self.client.get("/tong-quan/so-lieu")
        self.assertEqual(answer.status_code, 200)
        self.assertNotIn("Set-Cookie", answer.headers)
        self.assertEqual(expiry(), early)
        self.client.get("/tong-quan")
        self.assertGreater(expiry(), early)
