from datetime import timedelta
from unittest import mock

from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from audit.models import AuditEvent
from playbooks.rules import Level
from playbooks.tests.test_content import read_only
from runs import approve, grants, plan, runner
from runs.device import Reply
from runs.models import Brake, Event, Grant, Proof, Run, Schedule

from .base import ADD, LOOK, REMOVE, VALUES, RunTestCase, two_steps


class ChangeTests(RunTestCase):
    def test_commands_sent_are_exactly_the_ones_shown(self):
        run = self.ask(self.fw, self.fw2)
        shown = [(t.device.name, line["command"]) for t in run.targets.all() for line in t.lines]
        self.assertEqual(self.tick(run), ("done", "Đạt 2 trên 2 thiết bị"))
        self.assertEqual(self.box.commands, shown)
        sent = Event.objects.filter(kind="sent").values_list("target__device__name", "command")
        self.assertEqual(list(sent), shown)
        self.assertTrue(all(link.kept for link in self.box.links))
        for target in run.targets.all():
            self.assertNotEqual(target.before, target.after)
        # Lệnh thay đổi đăng nhập bằng tài khoản Quản trị.
        self.assertEqual(self.box.logins[0], (self.fw.name, "eve-qt", f"mk-eve-qt-{self.fw.name}"))
        self.assertTrue(AuditEvent.objects.filter(action="run", summary__contains="đạt").exists())

    def test_a_bad_step_brings_the_device_back_and_stops_there(self):
        self.box.on[LOOK] = lambda: Reply("không thấy", True)
        run = self.ask(self.fw, self.fw2)
        self.assertEqual(self.tick(run)[0], "failed")
        self.assertEqual(self.states(run), ["back", "skipped"])
        self.assertIn("trùng bản sao lưu", run.targets.first().note)
        self.assertNotIn(self.fw2.name, dict(self.box.commands))

    def test_link_lost_in_the_middle(self):
        def cut():
            self.box.links[-1].close()

        self.box.on[LOOK] = cut
        run = self.ask()
        self.tick(run)
        self.assertEqual(self.states(run), ["back"])

        # Hãng không tự quay về: còn thay đổi, có sẵn lệnh hoàn tác.
        self.box.undoes_itself = False
        run = self.ask()
        self.tick(run)
        target = run.targets.get()
        self.assertEqual(target.state, "left")
        self.assertEqual([line["command"] for line in plan.undo_lines(target)], [REMOVE])

    def test_devices_without_safe_mode_run_the_undo_commands(self):
        self.box.undoes_itself = False
        self.box.on[LOOK] = lambda: Reply("không thấy", True)
        run = self.ask()
        self.tick(run)
        self.assertEqual([command for _, command in self.box.commands], [ADD, LOOK, REMOVE])
        self.assertEqual(self.states(run), ["back"])
        self.assertEqual(plan.undo_lines(run.targets.get()), [])

    def test_a_refused_command_is_not_undone(self):
        """Mục đã có từ trước thì lệnh hoàn tác sẽ xoá mất mục đó."""
        self.box.undoes_itself = False
        self.box.on[ADD] = lambda: Reply("failure: already have such entry", False)
        run = self.ask()
        self.tick(run)
        self.assertEqual(self.box.commands, [(self.fw.name, ADD)])
        self.assertEqual(self.states(run), ["back"])

    def test_no_backup_no_run(self):
        self.copy_error = "Không kết nối được"
        run = self.ask()
        self.assertEqual(self.tick(run)[0], "failed")
        self.assertEqual(self.box.commands, [])
        self.assertIn("Không sao lưu được", run.targets.get().note)

    def test_a_bug_in_the_middle_still_brings_the_device_back(self):
        def crash():
            raise KeyError

        self.box.undoes_itself = False
        self.box.on[LOOK] = crash
        run = self.ask()
        self.assertEqual(self.tick(run)[0], "failed")
        self.assertEqual(self.states(run), ["back"])
        self.assertTrue(self.box.links[0].is_closed)

    def test_undo_later(self):
        run = self.ask()
        self.tick(run)
        self.assertEqual(self.box.config[self.fw.name], {"chan"})
        undo = approve.submit_undo(run.targets.get(), self.give())
        self.assertEqual(self.tick(undo)[0], "done")
        self.assertEqual(self.box.commands[-1], (self.fw.name, REMOVE))
        self.assertEqual(self.box.config[self.fw.name], set())
        self.assertIn("trùng bản trước khi chạy", undo.targets.get().note)

    def test_secrets_in_answers_are_hidden(self):
        self.box.on[LOOK] = lambda: Reply("203.0.113.9 password=Bi-Mat-99", True)
        run = self.ask()
        self.tick(run)
        text = Event.objects.filter(kind="ok").last().text
        self.assertIn("203.0.113.9", text)
        self.assertNotIn("Bi-Mat-99", text)


class RefuseTests(RunTestCase):
    def refused(self, run, message):
        self.assertEqual(self.tick(run)[0], "failed")
        self.assertIn(message, run.note)
        self.assertEqual(self.box.commands, [])
        self.assertTrue(AuditEvent.objects.filter(action="blocked").exists())

    def test_a_run_written_straight_into_the_database(self):
        """R02: có đủ quyền ghi cơ sở dữ liệu mà không có khoá ký thì vẫn không chạy được."""
        grant, change = self.give(), self.add_change(self.fw)
        more = {"user": self.user, "grant": grant, "change": change}
        fake = plan.ask(self.version, VALUES, [(self.fw, "mikrotik")], **more)
        self.refused(fake, "không có chữ ký")
        forged = plan.ask(self.version, VALUES, [(self.fw, "mikrotik")], **more)
        Run.objects.filter(pk=forged.pk).update(signature="0" * 64)
        self.refused(forged, "không có chữ ký")

    def test_a_grant_written_straight_into_the_database(self):
        now = timezone.now()
        grant = Grant.objects.create(
            user=self.user,
            level="read",
            login=grants.mark_of(self.login),
            starts_at=now,
            expires_at=now + timedelta(hours=1),
            signature="0" * 64,
        )
        grant.devices.set([self.fw])
        version = self.save(read_only(), Level.READ)
        run = plan.ask(version, {}, [(self.fw, "mikrotik")], user=self.user, grant=grant)
        self.refused(run, "không có chữ ký")

    def test_a_playbook_changed_in_the_database(self):
        """R08"""
        run = self.ask()
        with connection.cursor() as cursor:
            cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
            cursor.execute("ALTER TABLE playbooks_playbookversion DISABLE TRIGGER USER")
            cursor.execute(
                "UPDATE playbooks_playbookversion"
                " SET content = jsonb_set(content, '{steps,0,command}', '\"/system reboot\"')"
            )
            cursor.execute("ALTER TABLE playbooks_playbookversion ENABLE TRIGGER USER")
        self.refused(run, "mã băm")

    def test_expired_signed_out_stopped(self):
        run = self.ask()
        later = timezone.now() + timedelta(minutes=31)
        self.assertIn("Quyền đã hết", grants.refusal(run.grant, [self.fw], "change", later))
        self.client.post("/dang-xuat")
        self.refused(run, "Quyền đã hết")
        self.assertEqual(Grant.objects.get().end_reason, "Đã đăng xuất")

    def test_login_gone_without_signing_out(self):
        run = self.ask()
        self.client.session.flush()
        with self.subTest("trước khi quét dọn"):
            with self.as_role("eve_run"):
                self.assertIn("đăng xuất", grants.refusal(run.grant, [self.fw], "change"))
        self.tick(run)
        self.assertEqual(self.box.commands, [])

    def test_device_outside_the_grant(self):
        grant = self.give(self.fw)
        self.refused(self.ask(self.fw, self.fw2, grant=grant), "ngoài quyền đã cấp")

    def test_read_grant_cannot_change(self):
        self.refused(self.ask(grant=self.give(level="read")), "chỉ dùng được cho lệnh đọc")

    def test_password_changed_after_the_grant(self):
        run = self.ask()
        account = self.accounts[self.fw.name, "admin"]
        type(account).objects.filter(pk=account.pk).update(changed_at=timezone.now())
        self.tick(run)
        self.assertEqual(self.box.commands, [])
        self.assertIn("cấp quyền lại", run.targets.get().note)

    def test_change_ticket_must_be_in_progress(self):
        change = self.add_change(self.fw)
        change.finished_at = timezone.now()
        change.save()
        self.refused(self.ask(change=change), "Phiếu thay đổi")

    def test_brand_needs_a_good_test(self):
        run = self.ask()
        proof = {
            "platform": "mikrotik",
            "model": "hEX",
            "firmware": "7.24.8",
            "tested_on": timezone.localdate(),
            "note": "x",
            "user": self.user,
        }
        Proof.objects.create(**proof, is_good=False, signature="0" * 64)
        self.refused(run, "không có chữ ký hợp lệ")
        self.assertEqual(plan.change_refusal("mikrotik")[:7], "Lần thử")
        self.assertIn("chưa có hồ sơ", plan.change_refusal("fortigate"))

    def test_waited_too_long(self):
        run = self.ask()
        self.assertIn("quá lâu", self.runner_refusal(run, minutes=6))

    def runner_refusal(self, run, minutes):
        from runs.runner import refusal

        return refusal(run, timezone.now() + timedelta(minutes=minutes))


class StopTests(RunTestCase):
    def pull(self):
        """Đúng những gì nút dừng khẩn cấp ghi, xem runs.brake."""
        from runs import brake

        with self.as_role(None):
            brake.pull(self.user)
        self.runner._hold()

    def test_stop_in_the_middle(self):
        self.box.on[LOOK] = self.pull
        run, waiting = self.ask(self.fw, self.fw2), self.ask(self.fw2)
        self.assertEqual(self.tick(run)[0], "stopped")
        self.assertEqual(self.states(run), ["back", "skipped"])
        self.assertEqual(self.tick(waiting)[0], "stopped")
        self.assertEqual(self.box.commands, [(self.fw.name, ADD), (self.fw.name, LOOK)])
        # Lệnh đang chờ trả lời vẫn có trong lịch sử, không có dòng kết quả.
        self.assertEqual(Event.objects.filter(step=1).get().kind, "sent")
        self.assertEqual(self.vault.tickets, {})
        self.assertEqual(set(Grant.objects.values_list("token", flat=True)), {""})
        self.assertFalse(Grant.objects.open().exists())

    def test_stop_while_still_making_the_backup(self):
        run = self.ask()

        def cut(*arguments, **more):
            for leash in self.runner.live.values():
                leash.cut()
            return self.read_config(*arguments, **more)

        with mock.patch.object(runner, "ask", cut):
            self.assertEqual(self.tick(run)[0], "stopped")
        target = run.targets.get()
        self.assertEqual(target.state, "failed")
        self.assertIn("Chưa gửi lệnh thay đổi nào", target.note)
        self.assertEqual(self.box.commands, [])

    def test_silence_stops_too(self):
        """Không xem được cơ sở dữ liệu thì không biết anh có bấm dừng không, phải tự dừng."""

        def quiet():
            for leash in self.runner.live.values():
                leash.seen -= 10

        self.box.on[ADD] = quiet
        run = self.ask()
        self.assertEqual(self.tick(run), ("stopped", "Mất liên lạc với cơ sở dữ liệu"))
        self.assertEqual(self.states(run), ["back"])

    def test_mikrotik_that_comes_back_later(self):
        """Lệnh cắt mất đường vào: lúc đầu không đọc lại được, sau đó máy tự về như cũ."""
        run = self.ask()

        def cut():
            self.copy_error = "Không kết nối được"
            raise OSError

        self.box.on[ADD] = cut
        self.assertEqual(self.tick(run)[0], "failed")
        target = run.targets.get()
        self.assertEqual(target.state, "left")
        self.assertIn("kiểm lại mỗi 3 phút", target.note)
        self.assertTrue(plan.undo_lines(target))
        self.runner.look_at = timezone.now()
        self.tick()
        self.assertFalse(target.events.filter(kind="back").exists())
        self.copy_error = ""
        self.tick()
        self.assertFalse(target.events.filter(kind="back").exists())
        self.runner.look_at = timezone.now()
        self.tick()
        self.assertEqual(target.events.filter(kind="back").count(), 1)
        self.assertEqual(plan.undo_lines(target), [])
        self.assertContains(self.client.get(run.get_absolute_url()), "đã tự về như cũ")

    def test_restart_in_the_middle(self):
        run = self.ask()
        Run.objects.filter(pk=run.pk).update(state="running")
        target = run.targets.get()
        before = self.read_config(self.fw, "truoc").copy
        self.box.config[self.fw.name] = {"chan"}
        type(target).objects.update(state="running", before=before)
        Event.objects.create(target=target, step=0, kind="sent", command=ADD)
        self.assertEqual(self.tick(run)[0], "stopped")
        self.assertEqual(self.states(run), ["left"])
        self.assertEqual(self.box.commands, [])

    def test_expired_grant_drops_the_ticket(self):
        self.give()
        self.assertEqual(len(self.vault.tickets), 1)
        with self.as_role("eve_run"):
            grants.sweep(timezone.now() + timedelta(minutes=31))
        self.assertEqual(self.vault.tickets, {})
        self.assertEqual(Grant.objects.get().end_reason, "Hết giờ")


class ScheduleTests(RunTestCase):
    def add(self, **extra):
        version = self.save(read_only(), Level.READ)
        values = {"playbook": version.playbook, "next_at": timezone.now()} | extra
        schedule = Schedule.objects.create(**values)
        schedule.devices.set([self.fw, self.fw2])
        return schedule

    def test_runs_with_the_reading_account(self):
        third = self.add_device("SW-KHO", mgmt_ip="10.0.0.3")
        schedule = self.add()
        schedule.devices.add(third)
        self.tick()
        run = Run.objects.get()
        self.assertEqual((run.state, run.note), ("failed", "Đạt 2 trên 3 thiết bị"))
        self.assertEqual([login[1] for login in self.box.logins], ["eve-doc", "eve-doc"])
        self.assertIn("không có bước", run.targets.last().note)
        schedule.refresh_from_db()
        self.assertGreater(schedule.next_at, timezone.now())
        self.tick()
        self.assertEqual(Run.objects.count(), 1)

    def test_cannot_change_anything(self):
        schedule = self.add()
        run = plan.ask(self.version, VALUES, [(self.fw, "mikrotik")], schedule=schedule)
        self.tick(run)
        self.assertEqual(run.state, "failed")
        self.assertNotIn(ADD, [command for _, command in self.box.commands])

    def test_waits_after_an_emergency_stop(self):
        self.add()
        Brake.objects.create(pk=1, pulled_at=timezone.now())
        self.tick()
        self.assertFalse(Run.objects.exists())

    def test_missed_long_ago_is_dropped(self):
        self.add(next_at=timezone.now() - timedelta(hours=3))
        self.tick()
        self.assertFalse(Run.objects.exists())


class DatabaseTests(RunTestCase):
    def blocked(self, statement, role=None):
        with self.subTest(statement), self.assertRaises(DatabaseError), transaction.atomic():
            with connection.cursor() as cursor:
                if role:
                    cursor.execute(f"SET LOCAL ROLE {role}")
                cursor.execute(statement)

    def test_history_cannot_be_rewritten(self):
        run = self.ask()
        self.tick(run)
        for statement in (
            "UPDATE runs_event SET command = 'x'",
            "DELETE FROM runs_event",
            "UPDATE runs_target SET lines = '[]'",
            "UPDATE runs_target SET state = 'done', note = 'x'",
            "DELETE FROM runs_target",
            "UPDATE runs_run SET from_ai = true",
            "UPDATE runs_run SET state = 'done', note = 'x'",
            "UPDATE runs_run SET signature = 'x'",
            "DELETE FROM runs_run",
            "UPDATE runs_grant SET expires_at = now() + interval '1 day'",
            "UPDATE runs_grant SET signature = 'x'",
            "DELETE FROM runs_grant_devices",
        ):
            self.blocked(statement)
        # Dọn bản cấu hình quá một năm thì vẫn được.
        run.targets.first().before.delete()

    def test_each_role_only_does_its_part(self):
        self.tick(self.ask())
        for statement in (
            "UPDATE playbooks_playbook SET name = 'x'",
            "UPDATE runs_grant SET level = 'change'",
            "INSERT INTO runs_grant_devices (grant_id, device_id) SELECT grant_id, 1 FROM runs_run",
            "SELECT * FROM otp_totp_totpdevice",
            "SELECT * FROM accounts_appdevice",
            "SELECT * FROM monitor_snmpaccount",
            "UPDATE accounts_user SET is_superuser = true",
        ):
            self.blocked(statement, "eve_run")
        for statement in (
            "INSERT INTO runs_event (target_id, kind, is_undo, command, text, at)"
            " SELECT id, 'ok', false, '', '', now() FROM runs_target",
            "UPDATE runs_target SET note = 'x'",
            "UPDATE runs_run SET state = 'done'",
        ):
            self.blocked(statement, "eve_app")

    def test_content_of_a_two_step_playbook(self):
        self.assertEqual(len(two_steps()["steps"]), 2)
