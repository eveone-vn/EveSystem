from datetime import timedelta
from unittest import mock

from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from audit.models import AuditEvent
from configs.models import ConfigCopy
from journal.models import Entry
from rollback import device, pack
from rollback.device import parse_history
from rollback.models import Line, Rollback
from runs import brake
from runs.device import Reply
from runs.models import Grant, Proof

from .base import RollbackTestCase, config

State = Rollback.State


class UndoTests(RollbackTestCase):
    def ask(self, entry):
        return self.approve(f"/cong/hoan-tac-sua/{entry.pk}")

    def test_back_to_the_copy_before_the_edit(self):
        self.router.edit(config("A"), "việc cũ", ago=9000)
        entry = self.edit("A", "B")
        self.router.edit(self.router.text, "user changed", ago=1)
        self.router.past.reverse()
        self.router.past.sort(key=lambda step: step[3])
        page = self.client.get(entry.get_absolute_url())
        self.assertContains(page, "Hoàn tác lần này")
        page = self.client.get(f"/cong/hoan-tac-sua/{entry.pk}")
        self.assertContains(page, "/ip firewall filter remove [find action=accept")
        answer, row = self.ask(entry)
        self.assertRedirects(answer, f"/backup-thiet-bi/dua-ve/{row.pk}")
        self.assertEqual(self.work(row), State.DONE, row.note)
        self.assertEqual(self.router.text, config("A"))
        self.assertEqual(self.router.commands, [device.UNDO])
        self.assertIn("trùng bản cần về", row.note)
        # Dùng tài khoản quản trị, xong là thu hồi quyền.
        self.assertEqual(self.router.logins, [("eve-qt", "mk-eve-qt-FW-TRUSO")])
        self.assertIsNotNone(Grant.objects.get().ended_at)
        self.assertContains(self.client.get(row.get_absolute_url()), "Đã về như cũ")
        # Việc hoàn tác cũng vào nhật ký thay đổi, có sẵn lý do.
        last = self.fw.edits.first()
        self.assertEqual((last.how, last.rollback, last.user), ("dua-ve", row, self.user))
        self.assertIn("Hoàn tác lần sửa", last.reason)
        self.assertTrue(AuditEvent.objects.filter(summary__contains="đã về như cũ").exists())

    def test_someone_edited_after(self):
        entry = self.edit("A", "B")
        self.edit("A", "B", "C")
        page = self.client.get(f"/cong/hoan-tac-sua/{entry.pk}")
        self.assertContains(page, "hoàn tác sẽ mất phần sửa sau")
        self.assertNotContains(page, "Duyệt, hoàn tác")
        self.assertContains(page, "Khôi phục bản")
        self.assertIsNone(self.ask(entry)[1])

    def test_someone_edits_between_approval_and_work(self):
        entry = self.edit("A", "B")
        _, row = self.ask(entry)
        self.router.edit(config("A", "B", "C"))
        self.assertEqual(self.work(row), State.KEPT)
        self.assertIn("vừa được sửa tiếp", row.note)
        self.assertEqual((self.router.commands, self.router.text), ([], config("A", "B", "C")))

    def test_hidden_edit_after_is_not_lost(self):
        """Đổi mật khẩu người dùng không hiện trong file cấu hình, vẫn không được mất."""
        entry = self.edit("A", "B", ago=600)
        Entry.objects.update(ended_at=timezone.now() - timedelta(minutes=10))
        self.router.edit(self.router.text, "user changed", ago=60, by="anh-nam")
        _, row = self.ask(entry)
        self.assertEqual(self.work(row), State.KEPT)
        self.assertIn("user changed (của anh-nam)", row.note)
        self.assertEqual(self.router.commands, [])

    def test_no_history_after_a_reboot(self):
        entry = self.edit("A", "B")
        self.router.past.clear()
        _, row = self.ask(entry)
        self.assertEqual(self.work(row), State.KEPT)
        self.assertIn("đã khởi động lại", row.note)

    def test_never_matches_then_all_is_redone(self):
        entry = self.edit("A", "B")
        self.router.past = [
            (config("X"), config("A", "B"), "hai", 2, "x"),
            (config("Y"), config("X"), "một", 3, "x"),
        ]
        _, row = self.ask(entry)
        self.assertEqual(self.work(row), State.KEPT)
        self.assertEqual(self.router.commands, [device.UNDO] * 2 + [device.REDO] * 2)
        self.assertEqual(self.router.text, config("A", "B"))
        self.assertIn("Thiết bị đang đúng như trước khi làm", row.note)

    def test_lost_connection_is_opened_again(self):
        entry = self.edit("A", "B")
        self.router.on[device.UNDO] = lambda link: link.close()
        self.router.past.append((config("A"), config("A"), "x", 3, "x"))
        _, row = self.ask(entry)

        def cut_then_apply(link):
            self.router.text = config("A")
            link.close()

        self.router.on[device.UNDO] = cut_then_apply
        self.assertEqual(self.work(row), State.DONE, row.note)
        self.assertEqual(len(self.router.logins), 2)

    def test_device_stays_down(self):
        entry = self.edit("A", "B")
        _, row = self.ask(entry)

        def go_down(link):
            self.router.is_up, self.read_error = False, "không nối được"
            link.close()

        self.router.on[device.UNDO] = go_down
        self.assertEqual(self.work(row), State.LEFT)
        self.assertIn("Chưa đọc lại được cấu hình", row.note)
        self.assertTrue(self.fw.rollbacks.exists())

    def test_no_backup_no_work(self):
        entry = self.edit("A", "B")
        _, row = self.ask(entry)
        self.read_error = "sai mật khẩu"
        self.assertEqual(self.work(row), State.KEPT)
        self.assertIn("Không backup được", row.note)
        self.assertEqual(self.router.logins, [])

    def test_emergency_stop(self):
        entry = self.edit("A", "B")
        _, row = self.ask(entry)
        brake.pull(self.user)
        self.assertEqual(self.work(row), State.KEPT)
        self.assertIn("Đã bấm dừng", row.note)

        self.clear_wait()
        _, row = self.ask(entry)
        self.router.on[device.UNDO] = lambda link: self.backs.live[row.pk].cut()
        self.assertEqual(self.work(row), State.KEPT)
        self.assertIn("Đã bấm dừng", row.note)

    def test_forged_row_does_not_run(self):
        entry = self.edit("A", "B")
        _, row = self.ask(entry)
        Rollback.objects.filter(pk=row.pk).update(user=self.user, copy=entry.after)
        self.assertEqual(self.work(row), State.KEPT)
        self.assertIn("không có chữ ký", row.note)
        self.assertEqual(self.router.logins, [])

    def test_late_and_interrupted(self):
        entry = self.edit("A", "B")
        _, row = self.ask(entry)
        Rollback.objects.update(state=State.RUNNING)
        Line.objects.create(rollback=row, kind="sent", text="x")
        self.assertEqual(self.work(row), State.LEFT)
        self.assertIn("ngắt giữa chừng", row.note)

    def test_wrong_code(self):
        entry = self.edit("A", "B")
        page = self.client.post(f"/cong/hoan-tac-sua/{entry.pk}", {"code": "000000"})
        self.assertContains(page, "Mã chưa đúng")
        self.assertFalse(Rollback.objects.exists())

    def test_only_super_admin(self):
        entry = self.edit("A", "B")
        _, row = self.ask(entry)
        self.set_admin(False)
        for url in (
            f"/cong/hoan-tac-sua/{entry.pk}",
            f"/cong/khoi-phuc/{entry.before_id}",
            row.get_absolute_url(),
            f"{row.get_absolute_url()}/song",
        ):
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_web_cannot_write_the_result(self):
        entry = self.edit("A", "B")
        self.ask(entry)
        for statement in (
            "UPDATE rollback_rollback SET state = 'done'",
            "DELETE FROM rollback_rollback",
            "INSERT INTO rollback_line (kind) VALUES ('ok')",
        ):
            with self.as_role("eve_app"), self.assertRaises(DatabaseError), transaction.atomic():
                connection.cursor().execute(statement)

    def test_secrets_are_not_in_the_database(self):
        entry = self.edit("A", "B")
        _, row = self.ask(entry)
        ticket = self.vault.tickets["phieu-1"]
        self.assertEqual(ticket[pack.GOAL], pack.mark(ticket[pack.KEY], self.platform, config("A")))
        self.assertNotIn(ticket[pack.GOAL], str(Rollback.objects.filter(pk=row.pk).values()))


class HistoryTests(RollbackTestCase):
    def test_undone_steps_on_top_are_skipped(self):
        text = (
            "EVE|2026-12-24 16:44:05|x||filter rule added\n"
            "EVE|2026-12-24 16:44:00|y|true|filter rule added\n"
            "EVE|dec/24/2026 16:43:00|y||script run\n"
            "EVE-GIO|2026-12-24 16:44:10\n"
        )
        steps = parse_history(text)
        self.assertEqual(
            [(s.age, s.by, s.can_undo) for s in steps], [(10, "y", True), (70, "y", False)]
        )


class SwitchUndoTests(RollbackTestCase):
    """Hãng khác: chỉ mở khi có hồ sơ thử đạt, chạy các lệnh ngược đã soạn."""

    def setUp(self):
        super().setUp()
        self.platform = "cisco_ios"
        self.router.text = "hostname SW1\ninterface Gi1\n switchport access vlan 10\n" + "!\n" * 9
        self.read()
        ConfigCopy.objects.update(last_seen=timezone.now() - timedelta(minutes=5))
        self.router.text = self.router.text.replace("vlan 10", "vlan 30")
        self.read()
        self.entry = self.fw.edits.get()
        self.sent = []

    def link(self, target):
        link = mock.Mock()
        link.send = self.send
        return link

    def send(self, command, is_change):
        self.sent.append(command)
        self.router.text = self.router.text.replace("vlan 30", "vlan 10")
        return Reply("", True)

    def test_locked_until_tried(self):
        page = self.client.get(f"/cong/hoan-tac-sua/{self.entry.pk}")
        self.assertContains(page, "chưa có hồ sơ thử")
        self.assertContains(page, "no switchport access vlan 30")

    def test_commands_are_sent(self):
        found = mock.patch.object(Proof, "is_signed", True)
        Proof.objects.create(platform="cisco", user=self.user, is_good=True, tested_on="2026-12-24")
        with found, mock.patch.object(device, "ScreenLink", self.link):
            _, row = self.approve(f"/cong/hoan-tac-sua/{self.entry.pk}")
            self.assertEqual(self.work(row), State.DONE, row.note)
        self.assertEqual(self.sent[1], "write memory")
        self.assertIn(" switchport access vlan 10", self.sent[0])
