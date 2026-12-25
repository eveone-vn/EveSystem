"""Gợi ý bố trí sơ đồ: chỉ thứ có thật mới nhận được, nhận xong quay lại được."""

from assistant.models import Ask, State
from audit.models import AuditEvent
from brain.models import Kind, NotForAi
from diagram import checks, graphs
from diagram.models import InternetLine, Link, Spot
from monitor.tests.helpers import FakePrometheus

from .helpers import AssistantTestCase


class LayoutTests(AssistantTestCase):
    def setUp(self):
        super().setUp()
        self.connect()
        FakePrometheus(self)
        self.fw = self.add_device(mgmt_ip="10.77.0.1")
        self.core = self.add_device("SW-CORE", kind="switch")
        self.floor = self.add_device("SW-TANG1", kind="switch")
        self.nas = self.add_device("NAS-01", kind="storage")
        self.up = Link.objects.create(a=self.fw, b=self.core, a_port="lan1")
        self.down = Link.objects.create(a=self.core, b=self.floor)
        self.wire = Link.objects.create(a=self.floor, b=self.nas, a_port="ge8", note="dây xám")

    def key(self, device):
        return f"nut-{device.pk}"

    def new(self):
        page = self.client.post(f"/hoi-ai/tu/layout/diagram/{self.hq.pk}")
        self.assertEqual(page.status_code, 302)
        return Ask.objects.latest("pk")

    def ask(self, *items, note="Ổn"):
        self.will_say({"nhan_xet": note, "goi_y": list(items)})
        ask = self.finish(self.new())
        self.assertEqual(ask.state, State.DONE, ask.error)
        return ask

    def act(self, ask, number, act):
        page = self.client.post(f"/hoi-ai/{ask.pk}/goi-y/{number}", {"viec": act}, follow=True)
        ask.refresh_from_db()
        return page

    def add(self, a=None, b=None, why="Có đường dự phòng"):
        a, b = self.key(a or self.fw), self.key(b or self.floor)
        return {"loai": "noi_them", "tu": a, "toi": b, "ly_do": why}

    def move(self):
        return {
            "loai": "chuyen",
            "day": f"day-{self.wire.pk}",
            "tu": self.key(self.floor),
            "toi": self.key(self.core),
            "ly_do": "Đỡ đi vòng",
        }

    def test_names_and_addresses_are_masked(self):
        ask = self.ask(self.add(why="[THIETBI-1] hỏng thì [THIETBI-3] mất mạng"))
        body = str(self.sent()[2])
        self.assertIn(f"day-{self.wire.pk}: nut-{self.floor.pk} với nut-{self.nas.pk}", body)
        for secret in ("SW-TANG1", "SW-CORE", "NAS-01", self.fw.name, self.hq.name, "10.77.0.1"):
            self.assertNotIn(secret, body)
        self.assertNotIn("[THIETBI", ask.result["items"][0]["why"])

    def test_page_draws_dashed_and_changes_nothing(self):
        ask = self.ask(self.add(), self.move())
        self.assertEqual(Link.objects.count(), 3)
        page = self.client.get(f"/hoi-ai/{ask.pk}")
        dashed = [e for e in page.context["graph"].edges if e["id"].startswith("goi-y-")]
        self.assertEqual([e["label"] for e in dashed], ["Gợi ý 1", "Gợi ý 2"])
        self.assertTrue(all(e["dash"] for e in dashed))
        self.assertContains(page, f"Chuyển {self.nas} từ {self.floor} sang {self.core}")
        self.assertContains(page, "Do AI viết, có thể sai")
        self.assertContains(self.client.get(f"/so-do?dia-diem={self.hq.pk}"), "AI gợi ý bố trí")

    def test_made_up_things_are_dropped(self):
        other = self.add_device("SW-KHAC", kind="switch", site=self.branch)
        rows = {"loai": "xep_hang", "hang": [["nut-99999"], [self.key(self.fw)]], "ly_do": "x"}
        ask = self.ask(
            self.add(b=other),
            {"loai": "noi_them", "tu": "nut-99999", "toi": self.key(self.fw), "ly_do": "x"},
            self.add(b=self.core),
            self.add(b=self.fw),
            self.add(why=""),
            self.move() | {"day": "day-99999"},
            self.move() | {"tu": self.key(self.fw)},
            {"loai": "xoa", "day": f"day-{self.wire.pk}", "ly_do": "x"},
            "chữ",
            rows,
        )
        self.assertEqual((ask.result["items"], ask.result["dropped"]), ([], 10))
        self.assertContains(self.client.get(f"/hoi-ai/{ask.pk}"), "Đã bỏ 10 gợi ý")

    def test_wrong_shape(self):
        for bad in ({}, {"goi_y": "x", "nhan_xet": "a"}, {"goi_y": [], "nhan_xet": 3}):
            self.will_say(bad)
            ask = self.finish(self.new())
            self.assertEqual(ask.state, State.FAILED)

    def test_take_new_wire_then_undo(self):
        ask = self.ask(self.add())
        page = self.act(ask, 1, "nhan")
        self.assertContains(page, "Hoàn tác")
        link = Link.objects.get(source="ai")
        self.assertEqual({link.a, link.b, link.needs_check}, {self.fw, self.floor, True})
        self.assertTrue(AuditEvent.objects.filter(summary__startswith="Đã nhận gợi ý").exists())
        self.act(ask, 1, "nhan")
        self.assertEqual(Link.objects.count(), 4)
        self.act(ask, 1, "hoan-tac")
        self.assertEqual(Link.objects.count(), 3)
        self.assertEqual(ask.result["items"][0]["state"], "new")

    def test_planned_wire_does_not_hide_a_weak_point(self):
        InternetLine.objects.create(device=self.fw, name="FTTH")
        ap = self.add_device("AP-01", kind="wifi")
        Link.objects.create(a=self.floor, b=ap)

        def weak():
            found = checks.network(graphs.network(self.hq))
            return [item.title for item in found if "đi qua một mình" in item.title]

        before = weak()
        self.assertTrue(before)
        self.act(self.ask(self.add()), 1, "nhan")
        self.assertEqual(weak(), before)
        self.client.post(f"/so-do/duong-noi/{Link.objects.get(source='ai').pk}/dung")
        self.assertFalse(Link.objects.filter(source="ai").exists())
        self.assertNotEqual(weak(), before)

    def test_move_puts_everything_back(self):
        fields = ("a_id", "b_id", "a_port", "b_port", "note", "source", "needs_check")
        was = Link.objects.filter(pk=self.wire.pk).values(*fields).get()
        ask = self.ask(self.move())
        self.act(ask, 1, "nhan")
        self.wire.refresh_from_db()
        self.assertEqual({self.wire.a, self.wire.b}, {self.core, self.nas})
        self.assertEqual((self.wire.a_port, self.wire.needs_check), ("", True))
        self.act(ask, 1, "hoan-tac")
        self.assertEqual(Link.objects.filter(pk=self.wire.pk).values(*fields).get(), was)

    def test_confirmed_or_changed_wire_is_left_alone(self):
        ask = self.ask(self.add(), self.move())
        self.act(ask, 1, "nhan")
        self.client.post(f"/so-do/duong-noi/{Link.objects.get(source='ai').pk}/dung")
        self.assertContains(self.act(ask, 1, "hoan-tac"), "đổi lại ở trang Sơ đồ")
        self.assertEqual(Link.objects.count(), 4)
        self.wire.delete()
        self.assertContains(self.act(ask, 2, "nhan"), "đã được sửa sau lúc hỏi AI")
        self.assertEqual(ask.result["items"][1]["state"], "new")

    def test_rows_only_move_boxes(self):
        spot = Spot.objects.create(diagram=f"mang-{self.hq.pk}", node=f"d{self.fw.pk}", x=5, y=7)
        rows = [[self.key(self.fw)], [self.key(self.core), self.key(self.floor)]]
        ask = self.ask({"loai": "xep_hang", "hang": rows, "ly_do": "Dễ nhìn"})
        self.assertIn(self.nas.name, ask.result["items"][0]["names"][-1])
        self.act(ask, 1, "nhan")
        spots = {s.node: s for s in Spot.objects.filter(diagram=spot.diagram)}
        nodes = [f"d{d.pk}" for d in (self.fw, self.core, self.floor, self.nas)]
        self.assertLessEqual(set(nodes), set(spots))
        fw, core, floor, nas = (spots[n] for n in nodes)
        self.assertEqual(core.y, floor.y)
        self.assertTrue(fw.y < core.y < nas.y)
        self.act(ask, 1, "hoan-tac")
        self.assertEqual(list(Spot.objects.values_list("node", "x", "y")), [(spot.node, 5, 7)])

    def test_skip_and_bad_requests(self):
        ask = self.ask(self.add())
        self.act(ask, 1, "bo-qua")
        self.act(ask, 1, "nhan")
        self.assertEqual((ask.result["items"][0]["state"], Link.objects.count()), ("skipped", 3))
        self.act(ask, 1, "xem-lai")
        self.assertEqual(ask.result["items"][0]["state"], "new")
        self.act(ask, 1, "pha")
        self.assertEqual(Link.objects.count(), 3)
        for number in (0, 2):
            page = self.client.post(f"/hoi-ai/{ask.pk}/goi-y/{number}", {"viec": "nhan"})
            self.assertEqual(page.status_code, 404)
        self.assertEqual(self.client.get(f"/hoi-ai/{ask.pk}/goi-y/1").status_code, 405)

    def test_not_allowed(self):
        url = "/hoi-ai/tu/layout/diagram/"
        page = self.client.post(f"{url}{self.branch.pk}", follow=True)
        self.assertContains(page, "Cần ít nhất 3 thiết bị")
        NotForAi.objects.create(kind=Kind.SITE, object_id=str(self.hq.pk))
        page = self.client.post(f"{url}{self.hq.pk}", follow=True)
        self.assertContains(page, "Không gửi cho AI")
        self.assertEqual(self.client.post(f"{url}abc").status_code, 404)
        self.assertFalse(Ask.objects.exists())
