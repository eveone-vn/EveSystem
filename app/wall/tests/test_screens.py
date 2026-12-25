"""Bố cục, số liệu gửi xuống màn hình, phần phải giấu."""

import json
from datetime import datetime, time, timedelta
from unittest import mock

from django.test import SimpleTestCase
from django.utils import timezone

from monitor.prometheus import PrometheusDown
from shifts.models import Handover
from wall import feed
from wall.hide import hide_addresses, without_address
from wall.layout import KINDS, PRESETS, BadLayout, clean
from wall.models import Block, Screen

from .helpers import WallTestCase

ALERTS = {"id": "canh-bao", "x": 0, "y": 0, "w": 1, "h": 1}


def put(key, x, y, w, h):
    return {"id": key, "x": x, "y": y, "w": w, "h": h}


class LayoutTests(SimpleTestCase):
    def test_presets_are_valid(self):
        for key, _, rows in PRESETS:
            with self.subTest(key=key):
                self.assertEqual(clean(rows), rows)

    def test_presets_leave_no_hole(self):
        for key, _, rows in PRESETS[:3]:
            self.assertEqual(sum(row["w"] * row["h"] for row in rows), 48, key)

    def test_bad_layouts(self):
        path = put("duong", 0, 1, 4, 3)
        for rows in (
            [],
            "canh-bao",
            [path],
            [ALERTS | {"x": 1}],
            [ALERTS, ALERTS | {"x": 2}],
            [ALERTS, put("la", 1, 0, 1, 1)],
            [ALERTS, path | {"w": 1}],
            [ALERTS, path | {"x": 5}],
            [ALERTS, path | {"y": -1}],
            [ALERTS, path | {"x": "0"}],
            [ALERTS, path | {"x": True}],
            [ALERTS, path | {"y": 0}],
            [ALERTS, put("tai", 0, 1, 4, 2), put("duong", 3, 2, 4, 3)],
            [ALERTS] * 40,
        ):
            with self.subTest(rows=rows), self.assertRaises(BadLayout):
                clean(rows)

    def test_unknown_fields_are_dropped(self):
        self.assertEqual(clean([ALERTS | {"html": "<script>"}]), [ALERTS])


class HideTests(SimpleTestCase):
    def test_addresses_are_hidden(self):
        for text in ("10.0.0.1", "10.0.0.0/24", "fe80::1", "2001:db8::1/64", "00:1A:2b:3c:4d:5e"):
            with self.subTest(text=text):
                self.assertNotIn(text, hide_addresses(f"Máy ({text}) lỗi, {text}."))

    def test_an_address_after_a_name_leaves_no_trace(self):
        self.assertEqual(hide_addresses("FW-1 (10.0.0.1) lỗi"), "FW-1 lỗi")
        self.assertEqual(without_address("Kho 10.1.0.0/24", "một dải"), "Kho")
        self.assertEqual(without_address("10.1.0.0", "một dải"), "một dải")

    def test_other_numbers_stay(self):
        for text in ("12:05:33", "RouterOS 7.24.8", "99,98%", "25/12/2026", "1.2.3", "v0.1.7"):
            self.assertEqual(hide_addresses(text), text)


class HoursTests(SimpleTestCase):
    def test_a_range_can_pass_midnight(self):
        def at(hour):
            return timezone.make_aware(datetime(2026, 12, 25, hour, 30))

        inside = [feed.is_between(time(22), time(6), at(hour)) for hour in (23, 3, 12)]
        self.assertEqual(inside, [True, True, False])
        self.assertTrue(feed.is_between(time(0), time(0), at(9)))
        self.assertFalse(feed.is_between(time(8), time(17), at(20)))


class FeedTests(WallTestCase):
    def setUp(self):
        super().setUp()
        self.log_in()
        self.key = self.open()
        patch = mock.patch("monitor.desk.age", return_value=10)
        patch.start()
        self.addCleanup(patch.stop)

    def read(self):
        answer = self.ask(self.key)
        self.assertEqual(answer.status_code, 200)
        return answer.json()

    def later(self, seconds):
        Block.objects.update(made_at=timezone.now() - timedelta(seconds=seconds))

    def show_everything(self):
        """Đủ mọi khối, không cần đúng chỗ vì chỉ xem nội dung."""
        rows = [
            {"id": key, "x": 0, "y": 0, "w": k.size[0], "h": k.size[1]} for key, k in KINDS.items()
        ]
        feed.screen_of(1)
        Screen.objects.filter(number=1).update(layout=rows)

    def test_every_block_is_drawn_without_addresses(self):
        self.lost.title = "SW-KHO (10.0.0.1) mất kết nối"
        self.lost.save()
        self.show_everything()
        found = self.read()
        self.assertEqual(set(found["blocks"]), set(KINDS))
        for key, html in found["blocks"].items():
            with self.subTest(key=key):
                self.assertIn(KINDS[key].title.split()[0], html)
        text = json.dumps(found, ensure_ascii=False)
        self.assertIn("SW-KHO", text)
        self.assertNotIn("10.0.0.", text)
        self.assertNotIn("style=", text)
        self.assertNotIn("<script", text)

    def test_power_leases_and_directory(self):
        def row(metric, value, **labels):
            return {"__name__": f"eve:{metric}", "device": self.switch.pk} | labels, value

        now = timezone.now().timestamp()
        self.prometheus.rows["eve:(ups|dhcp|ad)"] = [
            row("ups:on_battery", 1),
            row("ups:minutes_left", 25),
            row("dhcp:used", 90, scope="10.1.0.0"),
            row("dhcp:size", 100, scope="10.1.0.0"),
            row("dhcp:percent", 90, scope="10.1.0.0"),
            row("dhcp:info", 1, scope="10.1.0.0", name="Kho 10.1.0.0/24"),
            row("ad:locked", 6, domain="cty.lan"),
            row("ad:checked", now),
            row("ad:replication_failures", 4, partner="DC02"),
            row("ad:replication_last", now - 7200, partner="DC02"),
        ]
        self.show_everything()
        blocks = self.read()["blocks"]
        self.assertIn("Đang chạy bằng pin", blocks["ups"])
        self.assertIn("25 phút", blocks["ups"])
        self.assertIn("90%", blocks["dhcp"])
        self.assertNotIn("10.1.0.", blocks["dhcp"])
        self.assertIn("<strong>6</strong>", blocks["ad"])
        self.assertIn("SW-KHO không đồng bộ được", blocks["ad"])

    def test_names_cannot_inject_code(self):
        self.lost.title = "<img src=x onerror=alert(1)>"
        self.lost.save()
        found = self.read()
        self.assertNotIn("<img src=x", found["alerts"]["html"] + "".join(found["blocks"].values()))

    def test_unclaimed_alert_pops_up_until_someone_takes_it(self):
        found = self.read()["alerts"]
        self.assertEqual((found["new"], found["loud"]), ([self.lost.pk], [self.lost.pk]))
        self.assertIn(f"/su-co/{self.lost.pk}/cho-loi", found["html"])
        self.client.post(f"/su-co/{self.lost.pk}/nhan")
        self.later(seconds=6)
        found = self.read()["alerts"]
        self.assertEqual((found["new"], found["loud"], found["open"]), ([], [], 1))

    def test_two_screens_ask_prometheus_once(self):
        self.read()
        asked = len(self.prometheus.asked)
        self.assertGreater(asked, 0)
        self.read()
        self.assertEqual(len(self.prometheus.asked), asked)

    def test_only_one_request_recomputes(self):
        self.read()
        self.later(seconds=6)
        Block.objects.create(key="luot:0", made_at=timezone.now())
        asked = len(self.prometheus.asked)
        self.read()
        self.assertEqual(len(self.prometheus.asked), asked)
        # Yêu cầu kia chết giữa chừng thì 30 giây sau có người tính tiếp.
        Block.objects.filter(key="luot:0").update(made_at=timezone.now() - timedelta(seconds=31))
        self.read()
        self.assertGreater(len(self.prometheus.asked), asked)
        self.assertFalse(Block.objects.filter(key="luot:0").exists())

    def test_old_numbers_stay_and_are_marked(self):
        before = self.read()
        self.assertFalse(before["stale"])
        self.prometheus.is_down = True
        self.later(seconds=25)
        with mock.patch("monitor.desk.age", side_effect=PrometheusDown):
            found = self.read()
        self.assertTrue(found["stale"])
        self.assertEqual(found["blocks"]["duong"], before["blocks"]["duong"])
        self.assertTrue(found["read"])

    def test_dims_at_night_and_names_who_is_on_duty(self):
        self.assertEqual(self.read()["duty"], "")
        now = timezone.localtime()
        hours = {
            "dim_from": (now - timedelta(hours=1)).time(),
            "dim_to": (now + timedelta(hours=1)).time(),
        }
        Screen.objects.filter(number=1).update(**hours)
        self.user.first_name = "Trung"
        self.user.save()
        Handover.objects.create(receiver=self.user, began_at=now, received_at=now)
        found = self.read()
        self.assertEqual((found["dim"], found["duty"]), (True, "Trung"))
        Screen.objects.filter(number=1).update(is_dim=False)
        self.assertFalse(self.read()["dim"])

    def test_one_broken_block_does_not_empty_the_screen(self):
        with (
            mock.patch.dict("wall.blocks.BUILDERS", {"duong": mock.Mock(side_effect=KeyError)}),
            self.assertLogs("eve.wall", "ERROR"),
        ):
            found = self.read()
        self.assertEqual(found["blocks"]["duong"], "")
        self.assertIn("SW-KHO", found["blocks"]["su-co"])


class EditTests(WallTestCase):
    def save(self, layout, **changed):
        data = {"title": "Phòng IT", "layout": json.dumps(layout), "sound_from": "07:00"}
        data |= {"sound_to": "19:00", "dim_from": "22:00", "dim_to": "06:00"} | changed
        return self.client.post("/cai-dat/man-hinh/1", data)

    def test_each_screen_keeps_its_own_layout(self):
        self.assertRedirects(self.save([ALERTS, put("duong", 0, 1, 4, 3)]), "/cai-dat/man-hinh/1")
        one, two = (feed.screen_of(number) for number in (1, 2))
        self.assertEqual([row["id"] for row in one.layout], ["canh-bao", "duong"])
        self.assertEqual(two.layout, PRESETS[1][2])

    def test_a_bad_layout_is_refused(self):
        self.assertContains(self.save([ALERTS | {"x": 1}]), "góc trên bên trái")

    def test_preview_of_a_block(self):
        page = "/cai-dat/man-hinh/khoi"
        self.assertContains(self.client.get(f"{page}/su-co?w=4&h=3"), "SW-KHO")
        self.assertEqual(self.client.get(f"{page}/su-co?w=9&h=3").status_code, 404)
        self.assertEqual(self.client.get(f"{page}/la").status_code, 404)
        self.prometheus.is_down = True
        self.assertContains(self.client.get(f"{page}/tai"), "Chưa đọc được")
