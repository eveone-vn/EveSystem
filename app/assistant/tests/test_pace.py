"""AI đề xuất chu kỳ đọc: chỉ mức có sẵn mới nhận được, nhận xong quay lại được."""

from alerts.models import DeviceThreshold
from assistant.models import Ask, State
from audit.models import AuditEvent
from brain.models import Kind, NotForAi
from monitor.models import Monitor
from monitor.tests.helpers import FakePrometheus

from .helpers import AssistantTestCase


class PaceTests(AssistantTestCase):
    def setUp(self):
        super().setUp()
        self.connect()
        self.prometheus = FakePrometheus(self)
        self.old = self.add_device("SW-CU", kind="switch", mgmt_ip="10.77.0.8")
        self.good = self.add_device("SW-MOI", kind="switch", mgmt_ip="10.77.0.9")
        for device in (self.old, self.good):
            Monitor.objects.create(device=device, method="snmp2")
        self.prometheus.rows = {
            "avg_over_time(probe_success": [
                ({"device": self.old.pk}, 0.97),
                ({"device": self.good.pk}, 1),
            ],
            "avg_over_time(up": [({"device": self.old.pk}, 0.6), ({"device": self.good.pk}, 1)],
        }

    def one(self, device=None, **values):
        key = f"tb-{(device or self.old).pk}"
        return {"thiet_bi": key, "ly_do": "Máy cũ trả lời chậm"} | values

    def ask(self, *items, url="/hoi-ai/chu-ky-doc"):
        self.will_say({"nhan_xet": "Có thiết bị chập chờn", "goi_y": list(items)})
        self.assertEqual(self.client.post(url).status_code, 302)
        ask = self.finish(Ask.objects.latest("pk"))
        self.assertEqual(ask.state, State.DONE, ask.error)
        return ask

    def act(self, ask, act, number=1):
        url = f"/hoi-ai/{ask.pk}/goi-y/{number}"
        page = self.client.post(url, {"viec": act}, follow=True)
        ask.refresh_from_db()
        return page

    def test_only_shaky_devices_are_asked_about(self):
        ask = self.ask()
        self.assertIn(f"tb-{self.old.pk}:", ask.data)
        self.assertNotIn(f"tb-{self.good.pk}:", ask.data)
        self.assertIn("60.0% số lần", ask.data)
        body = str(self.sent()[2])
        self.assertNotIn("SW-CU", body)
        self.assertNotIn("10.77.0.8", body)

    def test_take_then_undo(self):
        ask = self.ask(self.one(ping=10, nhip="kien-nhan", bao_mat=240))
        page = self.act(ask, "nhan")
        self.assertContains(page, "Đã nhận")
        monitor = Monitor.objects.get(device=self.old)
        self.assertEqual((monitor.ping_every, monitor.pace), (10, "patient"))
        self.assertEqual(DeviceThreshold.objects.get().seconds, 240)
        self.act(ask, "hoan-tac")
        monitor.refresh_from_db()
        self.assertEqual((monitor.ping_every, monitor.pace), (0, "normal"))
        self.assertFalse(DeviceThreshold.objects.exists())
        self.assertTrue(AuditEvent.objects.filter(summary__contains="Đã hoàn tác").exists())

    def test_undo_brings_back_own_threshold(self):
        DeviceThreshold.objects.create(device=self.old, metric="lost", seconds=120, reason="máy xa")
        ask = self.ask(self.one(bao_mat=300))
        self.act(ask, "nhan")
        self.act(ask, "hoan-tac")
        row = DeviceThreshold.objects.get()
        self.assertEqual((row.seconds, row.reason), (120, "máy xa"))

    def test_values_outside_the_limits_are_dropped(self):
        ask = self.ask(
            self.one(ping=1, nhip="sieu-nhanh", bao_mat=5),
            self.one(self.good, nhip="kien-nhan"),
            {"thiet_bi": "tb-999999", "nhip": "nhanh", "ly_do": "x"},
            {"thiet_bi": ["tb-1"], "ping": True},
            "sai",
        )
        self.assertEqual((ask.result["items"], ask.result["dropped"]), ([], 5))
        ask = self.ask(self.one(bao_mat=601, nhip="kien-nhan", ping=30))
        self.assertEqual(ask.result["items"][0]["wanted"], {"pace": "patient"})

    def test_changed_by_hand_is_not_overwritten(self):
        ask = self.ask(self.one(nhip="kien-nhan"))
        Monitor.objects.filter(device=self.old).update(pace="fast")
        self.assertContains(self.act(ask, "nhan"), "đã được sửa sau lúc hỏi AI")
        self.assertEqual(Monitor.objects.get(device=self.old).pace, "fast")

    def test_muted_alert_stays_muted(self):
        DeviceThreshold.objects.create(
            device=self.old, metric="lost", is_muted=True, reason="máy thử"
        )
        ask = self.ask(self.one(bao_mat=300, nhip="kien-nhan"))
        self.assertEqual(ask.result["items"][0]["wanted"], {"pace": "patient"})

    def test_one_device_from_its_own_page(self):
        ask = self.ask(
            self.one(self.good, nhip="nhanh"), url=f"/hoi-ai/tu/pace/device/{self.good.pk}"
        )
        self.assertEqual(ask.result["items"][0]["device"], self.good.pk)
        self.assertContains(self.client.get(f"/thiet-bi/{self.good.pk}/giam-sat"), "Nhờ AI đề xuất")

    def test_page_kept_from_ai_is_left_out(self):
        NotForAi.objects.create(kind=Kind.DEVICE, object_id=str(self.old.pk))
        page = self.client.post("/hoi-ai/chu-ky-doc", follow=True)
        self.assertContains(page, "không có thiết bị nào đọc chập chờn")
        self.assertFalse(Ask.objects.exists())

    def test_no_numbers_means_no_question(self):
        self.prometheus.is_down = True
        page = self.client.post("/hoi-ai/chu-ky-doc", follow=True)
        self.assertContains(page, "Chưa hỏi được số liệu")
