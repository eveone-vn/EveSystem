"""Trợ lý chạy kịch bản chỉ đọc: chỉ khi quyền đang mở, lệnh thay đổi không bao giờ tự chạy."""

from datetime import timedelta

from django.utils import timezone

from audit.models import AuditEvent
from brain.models import Kind, NotForAi
from chat import actions, commands, runner
from chat.models import Step, Turn
from playbooks.rules import Level
from playbooks.tests.test_content import block_ip, step
from runs import brake, plan
from runs.device import Reply
from runs.models import Run
from runs.tests.base import LOOK, RunTestCase

from .helpers import STATE, TURN, ChatTestCase

SECRET = "Hoa-Sen-88"  # noqa: S105


def look_only(**extra):
    look = step(title="Xem danh sách chặn", command=LOOK, expect="ok", value="", undo="")
    return block_ip(name="Xem danh sách chặn", inputs=[], steps=[look]) | extra


class CommandTests(ChatTestCase, RunTestCase):
    def setUp(self):
        super().setUp()
        self.reading = self.save(look_only(), Level.READ)
        self.box.on[LOOK] = lambda: Reply(f"RT-CN1 list=EVE-Chan 10.9.8.7 password={SECRET}", True)

    def want(self, version=None, device="FW-TRUSO", **values):
        version = version or self.reading
        call = {"kich_ban": f"playbook:{version.playbook_id}", "thiet_bi": device}
        return ("chay_kich_ban_xem", call | ({"gia_tri": values} if values else {}))

    def start(self, *calls):
        return self.ask(
            "Xem danh sách chặn trên FW-TRUSO", list(calls or [self.want()]), "Có một IP."
        )

    def finish(self, turn):
        """Bộ chạy lệnh làm xong, bộ trợ lý nhận kết quả."""
        self.tick()
        return self.go_on(turn)

    def test_runs_with_open_grant_then_waits_for_a_look(self):
        self.give(level=Level.READ)
        # AI chỉ thấy nhãn nên cũng chỉ gọi bằng nhãn.
        turn = self.start(self.want(device="[THIETBI-1]"))
        run = Run.objects.get()
        self.assertEqual((turn.state, self.step(turn).state), (TURN.HELD, STATE.RUN))
        self.assertEqual((run.user, run.from_ai, run.level), (self.user, True, "read"))
        url = turn.chat.get_absolute_url()
        self.assertContains(self.client.get(url), "Bộ chạy lệnh đang hỏi thiết bị")
        live = f"/tro-chuyen/buoc/{self.step(turn).pk}/song"
        self.assertNotIn("HX-Refresh", self.client.get(live))
        calls = len(self.openai.calls)
        turn = self.finish(turn)
        self.assertEqual(self.box.commands, [("FW-TRUSO", LOOK)])
        self.assertEqual((turn.state, self.step(turn).state), (TURN.HELD, STATE.LOOK))
        self.assertEqual(len(self.openai.calls), calls)
        self.assertIn("HX-Refresh", self.client.get(live))
        self.assertContains(self.client.get(url), "Đã chạy xong")

        page = self.client.get(f"/tro-chuyen/buoc/{self.step(turn).pk}/xem")
        text = page.context["masked"].text
        for secret in (SECRET, "10.9.8.7", "RT-CN1", "FW-TRUSO"):
            self.assertNotIn(secret, text)
        self.client.post(page.request["PATH_INFO"], {"gui": 1, "ban": page.context["digest"]})
        turn = self.go_on(turn)
        self.assertEqual((turn.state, turn.answer), (TURN.DONE, "Có một IP."))
        self.assertIn("EVE-Chan", self.sent_text())
        for secret in (SECRET, "10.9.8.7", "RT-CN1", "FW-TRUSO"):
            self.assertNotIn(secret, self.sent_text())
        turn.chat.refresh_from_db()
        self.assertTrue(turn.chat.read_outside)
        self.assertContains(self.client.get(url), "Đã gửi kết quả đã che cho AI")
        # Câu sau chỉ biết là đã chạy, không gửi lại chữ của thiết bị.
        self.ask("Cảm ơn", "Vâng.", chat=turn.chat)
        self.assertNotIn("list=EVE-Chan", self.sent_text())

    def test_without_a_grant_only_fills_in(self):
        for grant in (None, self.give(self.fw2, level=Level.READ)):
            turn = self.start()
            found = self.step(turn)
            self.assertEqual((turn.state, found.state), (TURN.DONE, STATE.DONE), grant)
            self.assertIn("Chưa chạy", found.output)
        self.assertFalse(Run.objects.exists())
        page = self.client.get(turn.chat.get_absolute_url())
        self.assertContains(page, "Chưa có phiên cấp quyền đang mở")

    def test_change_is_refused_even_with_the_widest_grant(self):
        self.give(level=Level.CHANGE)
        turn = self.start(self.want(self.version, ip="203.0.113.9", ly_do="do quet"))
        self.assertEqual(self.step(turn).state, STATE.REFUSED)
        self.assertFalse(Run.objects.exists())
        self.assertTrue(AuditEvent.objects.filter(action="blocked").exists())

    def test_forged_change_never_reaches_the_device(self):
        """Trang web bị chiếm quyền cũng chỉ ghi được yêu cầu, bộ chạy lệnh từ chối."""
        grant = self.give(level=Level.CHANGE)
        values = {"ip": "203.0.113.9", "ly_do": "do quet"}
        run = plan.ask(self.version, values, [(self.fw, "mikrotik")], user=self.user, grant=grant)
        self.assertEqual(self.tick(run)[0], "failed")
        self.assertEqual(self.box.commands, [])

    def test_wrong_requests(self):
        self.give(self.fw, self.fw2, level=Level.READ)
        NotForAi.objects.create(kind=Kind.DEVICE, object_id=str(self.fw2.pk))
        content = look_only(name="Xem một IP", inputs=block_ip()["inputs"])
        needs = self.save(content, Level.READ)
        for call in (
            self.want(device="KHONG-CO"),
            self.want(device="RT-CN1"),
            self.want(device=","),
            self.want(needs),
            self.want(la="x"),
            ("chay_kich_ban_xem", {"kich_ban": "playbook:999", "thiet_bi": "FW-TRUSO"}),
        ):
            self.assertEqual(self.step(self.start(call)).state, STATE.WRONG, call)
        self.assertFalse(Run.objects.exists())
        turn = self.start(*[self.want()] * 4)
        states = [found.state for found in turn.steps.all()]
        self.assertEqual(states, [STATE.RUN] * 3 + [STATE.WRONG])

    def test_grant_taken_back_before_it_runs(self):
        self.give(level=Level.READ)
        turn = self.start()
        brake.pull(self.user)
        turn = self.finish(turn)
        self.assertEqual(self.box.commands, [])
        self.assertEqual((turn.state, self.step(turn).state), (TURN.DONE, STATE.WRONG))

    def test_not_sending_the_reply(self):
        self.give(level=Level.READ)
        turn = self.finish(self.start())
        self.client.post(f"/tro-chuyen/buoc/{self.step(turn).pk}/xem", {"khong": 1})
        turn = self.go_on(turn)
        self.assertEqual(turn.state, TURN.DONE)
        self.assertNotIn("EVE-Chan", self.sent_text())
        self.assertContains(self.client.get(turn.chat.get_absolute_url()), "Anh chọn không gửi")

    def test_hide_more_and_stale_tab(self):
        self.give(level=Level.READ)
        turn = self.finish(self.start())
        pk = self.step(turn).pk
        url = f"/tro-chuyen/buoc/{pk}/xem"
        old = self.client.get(url).context["digest"]
        self.client.post(url, {"che": 1, "text": "list=EVE-Chan"})
        page = self.client.get(url)
        self.assertNotIn("list=EVE-Chan", page.context["masked"].text)
        self.assertFalse(commands.allow(self.user, pk, old))
        self.assertTrue(commands.allow(self.user, pk, page.context["digest"]))
        self.go_on(turn)
        self.assertNotIn("list=EVE-Chan", self.sent_text())

    def test_stop_also_stops_the_device(self):
        self.give(level=Level.READ)
        turn = self.start()
        actions.stop(turn.chat)
        self.assertTrue(Run.objects.get().stop_asked)
        self.assertEqual(Step.objects.latest("pk").state, STATE.DECLINED)
        self.tick()
        self.assertEqual(self.box.commands, [])
        self.assertEqual(Turn.objects.get(pk=turn.pk).state, TURN.FAILED)

    def test_dead_runner_does_not_hold_the_chat(self):
        self.give(level=Level.READ)
        turn = self.start()
        commands.collect(timezone.now() + timedelta(hours=1))
        runner.tick()
        turn.refresh_from_db()
        self.assertEqual((turn.state, self.step(turn).state), (TURN.DONE, STATE.WRONG))
