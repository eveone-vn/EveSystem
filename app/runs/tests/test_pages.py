import re
from datetime import timedelta
from unittest import mock

from django.utils import timezone

from accounts.models import AppDevice
from accounts.tests.helpers import code_for
from audit.models import AuditEvent
from changes.models import Change
from playbooks.rules import Level
from playbooks.tests.test_content import read_only
from runs import plan
from runs.device import Reply
from runs.models import Brake, Event, Grant, Proof, Run, Schedule

from .base import ADD, LOOK, REMOVE, VALUES, RunTestCase

VALUE_FIELDS = {f"o-{key}": value for key, value in VALUES.items()}
TICKET = {
    "reason": "IP dò cổng",
    "impact": "Không ảnh hưởng",
    "notified": "Không ai bị ảnh hưởng",
    "way_in": "Dây console",
}


class PageTestCase(RunTestCase):
    def setUp(self):
        super().setUp()
        # Trang web chạy bằng eve_app, không phải tài khoản sở hữu bảng.
        self.add_roles()
        send = self.client.post
        self.client.post = lambda *args, **kwargs: self.as_app(send, *args, **kwargs)
        self.url = f"/cong/chay/{self.version.playbook_id}"

    def as_app(self, send, *args, **kwargs):
        with self.as_role("eve_app"):
            return send(*args, **kwargs)

    def code(self):
        AppDevice.objects.update(last_t=-1)
        return code_for(self.device)

    def look(self, *devices, url=None, **extra):
        """Bấm Xem lệnh, trả về dữ liệu để bấm Duyệt."""
        data = {"devices": [d.pk for d in devices or [self.fw]]} | VALUE_FIELDS | extra
        page = self.client.post(url or self.url, data | {"xem": "1"}).content.decode()
        digest = re.search(r'name="ma-bam" value="(\w+)"', page)
        return page, data | {"ma-bam": digest and digest[1], "chay": "1"}

    def approve(self, *devices, **extra):
        _, data = self.look(*devices)
        data |= TICKET | {"minutes": 30, "code": self.code()} | extra
        return self.client.post(self.url, data)


class ApproveTests(PageTestCase):
    def test_look_then_approve(self):
        page, _ = self.look(self.fw, self.fw2)
        self.assertEqual(page.count("list=EVE-Chan address=203.0.113.9 comment=&quot;do quet"), 2)
        self.assertNotIn("Nhập mã 6 số", page)
        response = self.approve(self.fw, self.fw2)
        run = Run.objects.get()
        self.assertRedirects(response, f"/chay-lenh/lan/{run.pk}")
        self.assertTrue(run.is_signed)
        change = Change.objects.get()
        self.assertEqual(run.change, change)
        self.assertIsNotNone(change.started_at)
        self.assertIn(REMOVE, change.rollback)
        self.assertEqual(self.tick(run)[0], "done")
        page = self.client.get(run.get_absolute_url())
        self.assertContains(page, "Đạt 2 trên 2 thiết bị")
        self.assertContains(page, f"Hoàn tác {self.fw.name}")
        self.assertTrue(AuditEvent.objects.filter(summary__startswith="Duyệt chạy").exists())
        # Quyền còn mở thì lần sau không hỏi mã nữa, phiếu đang làm chọn lại được.
        page, data = self.look()
        self.assertIn("không phải nhập mã lại", page)
        self.client.post(self.url, data | {"change": change.pk})
        self.assertEqual(Run.objects.filter(change=change).count(), 2)
        self.assertEqual(Grant.objects.count(), 1)

    def test_refusals_create_nothing(self):
        cases = [
            ({"code": "000000"}, "Mã chưa đúng"),
            ({"ma-bam": "x"}, "Lệnh khác với bản anh vừa xem"),
            ({"o-ip": "203.0.113.10"}, "Lệnh khác với bản anh vừa xem"),
            ({"reason": ""}, "Ghi mục này"),
            ({"minutes": 480}, "chọn thời hạn ngắn hơn"),
            ({"o-ip": "203.0.113.9; reboot"}, "Không dùng dấu nháy"),
        ]
        for extra, message in cases:
            self.clear_wait()
            with self.subTest(extra):
                self.assertContains(self.approve(**extra), message)
        self.assertFalse(Run.objects.exists() or Grant.objects.exists() or Change.objects.exists())
        self.assertEqual(self.vault.tickets, {})

    def test_vault_down(self):
        self.vault.is_down = True
        self.assertContains(self.approve(), "Kho mật khẩu không trả lời")
        self.assertFalse(Run.objects.exists() or Change.objects.exists())

    def test_only_ready_devices_can_be_picked(self):
        third = self.add_device("FG-KHO", mgmt_ip="10.0.0.3")
        self.add_accounts(third)
        self.accounts["FG-KHO", "admin"].delete()
        page = self.client.get(self.url)
        self.assertContains(page, "Chưa khai báo tài khoản Quản trị")
        page, _ = self.look(third)
        self.assertIn("Có thiết bị chưa chạy được", page)
        self.assertNotIn('name="ma-bam"', page)

    def test_playbook_not_approved(self):
        self.version.playbook.save_version(self.version.content, Level.CHANGE, self.user)
        page = self.client.get(self.url, follow=True)
        self.assertContains(page, "Chưa chạy được: bản này chưa được duyệt")

    def test_undo(self):
        self.approve()
        run = Run.objects.get()
        self.tick(run)
        target = run.targets.get()
        url = f"/cong/hoan-tac/{target.pk}"
        self.assertContains(self.client.get(url), "remove [find list=EVE-Chan")
        self.assertContains(self.client.post(url, {"code": "000000"}), "Mã chưa đúng")
        self.clear_wait()
        self.client.post(url, {"code": self.code()})
        undo = Run.objects.first()
        self.assertEqual((undo.kind, undo.undo_of), ("hoan-tac", target))
        self.assertEqual(self.tick(undo)[0], "done")
        self.assertContains(self.client.get(undo.get_absolute_url()), "Hoàn tác Chặn một IP")
        page = self.client.get(url, follow=True)
        self.assertContains(page, "Đã hoàn tác rồi")

    def test_ai_only_fills_the_boxes(self):
        filled = {"values": VALUES, "url": "/hoi-ai/1"}
        with mock.patch("runs.pages.filled_by_ai", return_value=filled):
            page = self.client.get(f"{self.url}?tu-ai=1")
            self.assertContains(page, "AI đề xuất kịch bản này")
            self.assertContains(page, 'value="203.0.113.9"')
            self.approve()
        self.assertTrue(Run.objects.get().from_ai)

    def test_not_a_super_admin(self):
        self.set_admin(False)
        for url in (self.url, "/cong/cap-quyen", "/cong/ho-so-hang"):
            self.assertEqual(self.client.get(url).status_code, 403)


class GrantTests(PageTestCase):
    def give_by_page(self, **extra):
        data = {"devices": [self.fw.pk], "level": "read", "minutes": 60, "code": self.code()}
        return self.client.post("/cong/cap-quyen", data | extra, follow=True)

    def test_give_and_take_back(self):
        self.assertContains(self.give_by_page(level="change"), "Quyền đang mở")
        grant = Grant.objects.get()
        self.assertTrue(grant.is_signed)
        self.assertEqual(len(self.vault.tickets), 1)
        self.client.post(f"/chay-lenh/quyen/{grant.pk}/ket-thuc")
        self.tick()
        self.assertEqual(self.vault.tickets, {})
        self.assertFalse(Grant.objects.open().exists())

    def test_change_needs_an_admin_account(self):
        self.accounts[self.fw.name, "admin"].delete()
        self.assertContains(self.give_by_page(level="change"), "Chưa khai báo tài khoản Quản trị")
        self.assertFalse(Grant.objects.exists())

    def test_password_never_reaches_the_database(self):
        self.give_by_page(level="change")
        self.assertNotIn("mk-eve", str(list(Grant.objects.values())))
        self.assertNotIn("phieu-", str(list(Grant.objects.values())))


class StopButtonTests(PageTestCase):
    def test_shown_everywhere_only_when_there_is_something_to_stop(self):
        self.assertNotContains(self.client.get("/thiet-bi"), "Dừng khẩn cấp")
        run = self.ask()
        self.assertContains(self.client.get("/thiet-bi"), "Dừng khẩn cấp")
        response = self.client.post("/chay-lenh/dung-khan-cap")
        self.assertRedirects(response, run.get_absolute_url())
        self.assertEqual(self.tick(run)[0], "stopped")
        self.assertEqual(self.box.commands, [])
        page = self.client.get("/chay-lenh")
        self.assertContains(page, "Đã dừng khẩn cấp lúc")
        self.client.post("/chay-lenh/mo-lai")
        self.assertIsNone(Brake.objects.get().pulled_at)
        self.assertFalse(Grant.objects.open().exists())

    def test_get_does_not_stop(self):
        self.assertEqual(self.client.get("/chay-lenh/dung-khan-cap").status_code, 405)


class HistoryTests(PageTestCase):
    def test_live_page_then_filters(self):
        self.box.on[LOOK] = lambda: Reply("<b>lạ</b>", True)
        run = self.ask()
        url = run.get_absolute_url()
        live = self.client.get(f"{url}/song")
        self.assertContains(live, "Dừng khẩn cấp")
        self.assertNotIn("HX-Refresh", live)
        self.tick(run)
        self.assertEqual(self.client.get(f"{url}/song")["HX-Refresh"], "true")
        page = self.client.get(url)
        self.assertContains(page, "&lt;b&gt;lạ")
        self.assertContains(page, "Đã về như cũ")
        for query, count in ((f"thiet-bi={self.fw.pk}", 1), ("ket-qua=done", 0), ("", 1)):
            found = self.client.get(f"/chay-lenh/lich-su?{query}").context["page"]
            self.assertEqual(len(found.object_list), count, query)

    def test_left_changes_show_the_commands_to_type_by_hand(self):
        self.box.undoes_itself = False
        self.box.on[LOOK] = lambda: self.box.links[-1].close()
        run = self.ask()
        self.tick(run)
        page = self.client.get(run.get_absolute_url())
        self.assertContains(page, "chép tay được")
        self.assertContains(page, "Đã gửi, chưa rõ kết quả")
        self.assertContains(page, "remove [find list=EVE-Chan")
        self.assertEqual(Event.objects.filter(command=ADD).count(), 1)


class ScheduleTests(PageTestCase):
    def test_add_edit_turn_off_remove(self):
        version = self.save(read_only(), Level.READ)
        add = f"/chay-lenh/lich/them/{version.playbook_id}"
        data = {"devices": [self.fw.pk], "cycle": "week", "weekday": 6, "at": "07:30"}
        self.assertContains(self.client.post(add, data, follow=True), "07:30 mỗi Chủ nhật")
        row = Schedule.objects.get()
        self.assertEqual(timezone.localtime(row.next_at).weekday(), 6)
        url = f"/chay-lenh/lich/{row.pk}"
        self.assertContains(self.client.get(url), 'value="07:30"')
        self.client.post(url, data | {"cycle": "hour"})
        self.client.post(f"{url}/bat", {"bat": "0"})
        row.refresh_from_db()
        self.assertEqual((row.when, row.is_on), ("mỗi giờ, phút 30", False))
        plan.ask(version, {}, [(self.fw, "mikrotik")], schedule=row)
        self.client.post(f"{url}/xoa")
        self.assertIsNone(Run.objects.get().schedule)

    def test_list_shows_the_newest_run_of_a_schedule(self):
        version = self.save(read_only(), Level.READ)
        add = f"/chay-lenh/lich/them/{version.playbook_id}"
        self.client.post(
            add, {"devices": [self.fw.pk], "cycle": "week", "weekday": 6, "at": "07:30"}
        )
        row = Schedule.objects.get()
        self.assertIsNone(self.client.get("/chay-lenh/lich").context["rows"][0].last)
        plan.ask(version, {}, [(self.fw, "mikrotik")], schedule=row)
        new = plan.ask(version, {}, [(self.fw, "mikrotik")], schedule=row)
        self.assertEqual(self.client.get("/chay-lenh/lich").context["rows"][0].last, new)

    def test_change_playbook_cannot_be_scheduled(self):
        url = f"/chay-lenh/lich/them/{self.version.playbook_id}"
        page = self.client.get(url, follow=True)
        self.assertContains(page, "chỉ đặt lịch được cho kịch bản chỉ đọc")

    def test_next_time(self):
        now = timezone.make_aware(timezone.datetime(2026, 12, 24, 7, 0))
        for cycle, days, hours in (("day", 1, 0), ("hour", 0, 1), ("week", 7, 0)):
            row = Schedule(cycle=cycle, weekday=3, at=now.time())
            self.assertEqual(row.after(now), now + timedelta(days=days, hours=hours))


class ProofTests(PageTestCase):
    def add(self, **extra):
        data = {
            "platform": "fortigate",
            "model": "FortiGate 60F",
            "firmware": "v7.4.8",
            "tested_on": timezone.localdate(),
            "is_good": "dat",
            "note": "Chạy 3 kịch bản, hoàn tác đạt",
            "code": self.code(),
        }
        return self.client.post("/cong/ho-so-hang", data | extra, follow=True)

    def test_latest_proof_decides(self):
        self.assertContains(
            self.client.get("/chay-lenh/hang"), "FortiGate FortiOS chưa có hồ sơ thử"
        )
        self.assertContains(self.add(), "FortiGate 60F")
        self.assertEqual(plan.change_refusal("fortigate", verify=True), "")
        self.clear_wait()
        self.add(is_good="khong")
        self.assertIn("không đạt", plan.change_refusal("fortigate", verify=True))
        self.assertEqual(Proof.objects.count(), 2)
        self.add(tested_on=timezone.localdate() + timedelta(days=1))
        self.add(code="000000")
        self.assertEqual(Proof.objects.count(), 2)
