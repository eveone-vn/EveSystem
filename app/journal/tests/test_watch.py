from datetime import timedelta
from unittest import mock

from django.utils import timezone

from alerts.models import Message
from audit.models import AuditEvent
from configs import runner
from configs.models import ConfigCopy, ConfigRun
from configs.tests.test_configs import EXPORT, ConfigTestCase, mikrotik
from connect.models import DeviceAccount, Session
from journal import watch
from journal.models import Ear, Entry, Mark, Seen
from logs import store

Why = ConfigRun.Why


class WatchTestCase(ConfigTestCase):
    def setUp(self):
        super().setUp()
        self.fw.vendor = "MikroTik"
        self.fw.save()
        self.lines, self.total = [], 0
        self.enterContext(mock.patch.object(store, "follow", self.follow))
        self.enterContext(mock.patch.object(store, "count", lambda look: self.total))
        self.enterContext(mock.patch.object(store, "failures", lambda look: []))
        self.enterContext(mock.patch.object(store, "loudest", lambda look, limit: []))
        self.watcher = watch.Watcher()

    def follow(self, look, pattern, limit):
        rows = [row for row in self.lines if look.start <= row.stamp < look.end]
        return rows[:limit]

    def hear(self, text, ago=0):
        at = timezone.now() - timedelta(seconds=ago)
        self.lines.append(store.Line(store.stamp(at), at, "127.0.0.1", f"system,info {text}"))
        self.lines.sort(key=lambda row: row.at)

    def later(self, seconds=61):
        """Lùi mọi mốc giờ, giống như thời gian đã trôi qua."""
        wait = timedelta(seconds=seconds)
        self.lines = [
            store.Line(store.stamp(row.at - wait), row.at - wait, row.address, row.text)
            for row in self.lines
        ]
        self.lines.clear()
        for model, names in (
            (Seen, ["at"]),
            (ConfigRun, ["asked_at", "done_at"]),
            (ConfigCopy, ["taken_at", "last_seen"]),
            (Entry, ["began_at", "ended_at"]),
            (Session, ["asked_at", "started_at", "entered_at", "ended_at"]),
        ):
            for row in model.objects.all():
                changes = {name: getattr(row, name) for name in names}
                changes = {name: value and value - wait for name, value in changes.items()}
                model.objects.filter(pk=row.pk).update(**changes)

    def tick(self):
        self.watcher.tick()
        runner.work(self.pool)

    def whys(self):
        return list(ConfigRun.objects.order_by("id").values_list("why", flat=True))


class DirectTests(WatchTestCase):
    def setUp(self):
        super().setUp()
        self.add_reader()
        self.read()
        self.later()

    def edit(self, name="anh-trung", source="0.0.0.0/0"):
        self.hear(f"filter rule changed by winbox-4/tcp-msg(winbox):{name}@10.0.0.5/terminal (x)")
        self.router.answers[EXPORT] = mikrotik(source=source)

    def test_direct_edit_is_backed_up_and_written_down(self):
        self.hear("user anh-trung logged in from 10.0.0.5 via winbox")
        self.tick()
        self.assertEqual(self.whys(), ["tay", Why.LOGIN])
        self.edit()
        self.tick()
        # Chưa yên đủ 60 giây thì chưa đọc.
        self.assertEqual(len(self.whys()), 2)
        self.later()
        self.tick()
        self.assertEqual(self.whys(), ["tay", Why.LOGIN, Why.EDIT])
        entry = Entry.objects.get()
        self.assertEqual((entry.how, entry.usernames), ("truc-tiep", ["anh-trung"]))
        self.assertEqual((entry.addresses, entry.via), (["10.0.0.5"], "Winbox"))
        self.assertEqual(entry.what, "Thêm 1 dòng, bỏ 1 dòng")
        self.assertIn("0.0.0.0/0", entry.search)
        self.assertNotIn("Khoa-VPN-88", str(entry.rows))
        self.assertTrue(entry.before.taken_at < entry.after.taken_at)
        message = Message.objects.get(kind="change")
        self.assertIn(entry.get_absolute_url(), message.text)
        for word in ("10.0.0.5", "anh-trung", "src-address"):
            self.assertNotIn(word, message.text)
        # Không có gì mới thì thôi.
        self.later()
        self.tick()
        self.assertEqual(len(self.whys()), 3)

    def test_one_edit_asks_once(self):
        for source in ("0.0.0.0/0", "10.1.0.0/16", "10.2.0.0/16"):
            self.edit(source=source)
            self.tick()
            self.later()
            self.tick()
        entry = Entry.objects.get()
        self.assertEqual(entry.what, "Thêm 1 dòng, bỏ 1 dòng")
        self.assertIn("10.2.0.0/16", entry.search)
        self.assertNotIn("10.1.0.0/16", str(entry.rows))
        self.assertEqual(Message.objects.filter(kind="change").count(), 1)
        # Người khác sửa là lần khác.
        self.edit("nguoi-la", "10.3.0.0/16")
        self.tick()
        self.later()
        self.tick()
        self.assertEqual(Entry.objects.count(), 2)
        self.assertEqual(Entry.objects.first().usernames, ["nguoi-la"])

    def test_after_the_reason_a_new_edit_asks_again(self):
        self.edit()
        self.tick()
        self.later()
        self.tick()
        entry = Entry.objects.get()
        page = entry.get_absolute_url()
        self.assertContains(self.client.get(page), "Chưa có lý do")
        self.assertContains(self.client.post(page, {"reason": "x"}), "ít nhất 5 ký tự")
        self.assertRedirects(self.client.post(page, {"reason": "Mở tạm cho đối tác"}), page)
        self.assertContains(self.client.get(page), "Mở tạm cho đối tác")
        self.assertFalse(ConfigCopy.objects.unexplained().exists())
        self.assertTrue(AuditEvent.objects.filter(summary__contains="Mở tạm").exists())
        self.edit(source="10.4.0.0/16")
        self.tick()
        self.later()
        self.tick()
        self.assertEqual(Entry.objects.count(), 2)

    def test_edit_that_leaves_no_trace_in_the_file(self):
        self.hear("user nv1 changed by ssh-cmd:anh-trung@10.0.0.5 (/user set nv1)")
        self.tick()
        self.later()
        self.tick()
        entry = Entry.objects.get()
        self.assertEqual(entry.before, entry.after)
        self.assertIn("không đổi", entry.what)
        self.assertFalse(Message.objects.filter(kind="change").exists())

    def test_own_logins_are_left_out(self):
        self.hear(f"user {DeviceAccount.objects.get().username} logged in from 1.1.1.1 via ssh")
        self.tick()
        self.assertEqual(self.whys(), ["tay"])
        self.assertTrue(Seen.objects.get().is_own)

    def test_many_logins_make_one_backup_a_minute(self):
        for number in range(5):
            self.hear(f"user a{number} logged in from 10.0.0.5 via ssh")
            self.tick()
        self.assertEqual(self.whys(), ["tay", Why.LOGIN])
        self.later()
        self.tick()
        self.assertEqual(self.whys(), ["tay", Why.LOGIN, Why.LOGIN])

    def test_unreadable_device_is_still_written_down(self):
        self.router.answers.pop(EXPORT)
        self.edit()
        self.router.answers.pop(EXPORT)
        self.tick()
        for _ in range(4):
            self.later(301)
            self.tick()
        entry = Entry.objects.get()
        self.assertIsNone(entry.after)
        self.assertIn("chưa lấy được", entry.what)
        # Đọc lại được thì điền tiếp vào đúng lần đó.
        self.router.answers[EXPORT] = mikrotik(source="0.0.0.0/0")
        self.read()
        entry = Entry.objects.get()
        self.assertEqual(entry.what, "Thêm 1 dòng, bỏ 1 dòng")
        self.assertEqual(entry.usernames, ["anh-trung"])
        self.assertEqual(Message.objects.filter(kind="change").count(), 1)

    def test_change_nobody_reported(self):
        self.router.answers[EXPORT] = mikrotik(source="0.0.0.0/0")
        self.read("dem")
        self.assertEqual(Entry.objects.get().how, "khong-ro")
        self.assertEqual(Message.objects.filter(kind="change").count(), 1)

    def test_logged_in_person_is_named_when_the_vendor_does_not_say(self):
        self.hear("user anh-trung logged in from 10.0.0.5 via winbox", ago=10)
        self.hear("user da-ra logged in from 10.0.0.6 via winbox", ago=15)
        self.hear("user da-ra logged out from 10.0.0.6 via winbox", ago=12)
        self.tick()
        self.later(300)
        self.router.answers[EXPORT] = mikrotik(source="0.0.0.0/0")
        self.read("dem")
        entry = Entry.objects.get()
        self.assertEqual((entry.how, entry.usernames), ("truc-tiep", ["anh-trung"]))

    def test_same_lines_twice(self):
        self.hear("user a logged in from 10.0.0.5 via ssh")
        self.watcher.tick()
        self.watcher.tick()
        self.assertEqual(Seen.objects.count(), 1)

    def test_store_down_does_not_stop_the_rest(self):
        with (
            mock.patch.object(store, "follow", side_effect=store.StoreDown),
            self.assertLogs("eve.journal", "WARNING") as logs,
        ):
            self.watcher.tick()
            self.watcher.tick()
        self.assertEqual(len(logs.output), 1)
        self.hear("user a logged in from 10.0.0.5 via ssh", ago=10)
        self.tick()
        self.assertEqual(self.whys(), ["tay", Why.LOGIN])


class SessionTests(WatchTestCase):
    def setUp(self):
        super().setUp()
        self.add_reader()
        self.read()
        self.later()

    def open(self, **data):
        now = timezone.now()
        fields = {"username": "quan-tri", "user": self.user, "reason": "khac"}
        fields |= {"asked_at": now, "started_at": now, "entered_at": now}
        return Session.objects.create(device=self.fw, **fields | data)

    def test_change_in_a_session_uses_its_reason(self):
        session = self.open(reason_text="Đổi luật cho web")
        self.hear("user quan-tri logged in from 10.0.0.9 via ssh")
        self.hear("filter rule changed by ssh:quan-tri@10.0.0.9 (x)")
        self.tick()
        self.later()
        self.tick()
        # Phiên còn mở thì không tự đọc, đóng phiên mới lấy bản sau.
        self.assertEqual(self.whys(), ["tay"])
        self.router.answers[EXPORT] = mikrotik(source="0.0.0.0/0")
        Session.objects.update(ended_at=timezone.now())
        ConfigRun.objects.create(device=self.fw, why=Why.AFTER, session=session)
        self.tick()
        entry = Entry.objects.get()
        self.assertEqual((entry.how, entry.user), ("phien", self.user))
        self.assertEqual((entry.session, entry.reason), (session, "Đổi luật cho web"))
        self.assertFalse(Message.objects.filter(kind="change").exists())
        self.assertEqual(entry.seen.count(), 1)

    def test_routine_check_is_not_a_reason(self):
        session = self.open(reason="dinh-ky")
        self.router.answers[EXPORT] = mikrotik(source="0.0.0.0/0")
        ConfigRun.objects.create(device=self.fw, why=Why.AFTER, session=session)
        self.tick()
        self.assertEqual(Entry.objects.get().reason, "")
        self.assertEqual(Message.objects.filter(kind="change").count(), 1)

    def test_change_found_before_a_session_is_not_its_fault(self):
        # Phiên đã bắt đầu, còn chờ backup nên chưa vào thiết bị.
        session = self.open(entered_at=None, reason_text="Xem thử")
        self.router.answers[EXPORT] = mikrotik(source="0.0.0.0/0")
        ConfigRun.objects.create(device=self.fw, why=Why.BEFORE, session=session)
        self.tick()
        entry = Entry.objects.get()
        self.assertEqual((entry.how, entry.session, entry.user), ("khong-ro", None, None))
        self.assertEqual((entry.usernames, entry.reason), ([], ""))
        self.assertEqual(Message.objects.filter(kind="change").count(), 1)

    def test_change_found_while_opening_a_second_session_belongs_to_the_first(self):
        first = self.open(reason_text="Đổi luật cho web")
        second = self.open(entered_at=None, reason_text="Xem thử")
        self.router.answers[EXPORT] = mikrotik(source="0.0.0.0/0")
        ConfigRun.objects.create(device=self.fw, why=Why.BEFORE, session=second)
        self.tick()
        self.assertEqual(Entry.objects.get().session, first)

    def test_session_that_never_got_in_is_not_blamed_later(self):
        self.open(entered_at=None, ended_at=timezone.now(), reason_text="Xem thử")
        self.router.answers[EXPORT] = mikrotik(source="0.0.0.0/0")
        ConfigRun.objects.create(device=self.fw, why=Why.NIGHT)
        self.tick()
        self.assertEqual(Entry.objects.get().how, "khong-ro")

    def test_edit_reported_just_after_the_session_closed(self):
        now = timezone.now()
        session = self.open(reason_text="Đổi tên", ended_at=now - timedelta(seconds=5))
        self.hear("filter rule changed by ssh:quan-tri@10.0.0.9 (x)", ago=2)
        self.router.answers[EXPORT] = mikrotik(source="0.0.0.0/0")
        self.watcher.tick()
        ConfigRun.objects.create(device=self.fw, why=Why.EDIT)
        self.tick()
        entry = Entry.objects.get()
        self.assertEqual((entry.how, entry.session, entry.reason), ("phien", session, "Đổi tên"))

    def test_stranger_during_a_session(self):
        session = self.open(reason_text="Xem thử")
        self.hear("filter rule changed by winbox-4:nguoi-la@10.0.0.66 (x)")
        self.router.answers[EXPORT] = mikrotik(source="0.0.0.0/0")
        self.watcher.tick()
        ConfigRun.objects.create(device=self.fw, why=Why.AFTER, session=session)
        self.tick()
        entry = Entry.objects.get()
        self.assertEqual((entry.how, entry.reason), ("truc-tiep", ""))
        self.assertEqual(entry.usernames, ["nguoi-la"])


class EarTests(WatchTestCase):
    def setUp(self):
        super().setUp()
        now = timezone.now()
        Mark.objects.create(seen_to=now, began_at=now - timedelta(days=1))

    def test_reads_before_we_listened_do_not_count(self):
        Mark.objects.update(began_at=timezone.now() + timedelta(seconds=1))
        self.add_reader()
        self.read("dem")
        self.later()
        self.tick()
        self.assertFalse(Ear.objects.exists())

    def test_device_that_does_not_report_logins(self):
        self.add_reader()
        self.read("dem")
        self.later()
        self.tick()
        self.assertEqual(Ear.objects.get().state, "im")
        text = Message.objects.get(kind="change").text
        self.assertIn("chưa báo tin đăng nhập", text)
        self.assertContains(self.client.get("/backup-thiet-bi"), "Chưa gửi nhật ký")
        # Đã báo rồi thì đêm sau không báo lại.
        self.total = 5
        self.read("dem")
        self.later()
        self.tick()
        self.assertEqual(Ear.objects.get().state, "thieu")
        self.assertEqual(Message.objects.filter(kind="change").count(), 1)

    def test_device_that_does(self):
        name = self.add_reader().username
        self.hear(f"user {name} logged in from 1.1.1.1 via ssh")
        self.watcher.tick()
        self.read("dem")
        self.later()
        self.tick()
        self.assertTrue(Ear.objects.get().is_good)
        self.assertFalse(Message.objects.filter(kind="change").exists())


class NoAccountTests(WatchTestCase):
    def test_edit_on_a_device_we_cannot_read(self):
        self.hear("filter rule changed by winbox-4:anh-trung@10.0.0.5 (/ip x)")
        self.tick()
        self.later()
        self.tick()
        entry = Entry.objects.get()
        self.assertEqual((entry.before, entry.after), (None, None))
        self.assertIn("/ip x", entry.search)
        self.assertEqual(self.client.get(entry.get_absolute_url()).status_code, 200)


class PageTests(WatchTestCase):
    def test_filters(self):
        self.add_reader()
        self.read()
        for name, source in (("anh-trung", "10.1.0.0/16"), ("nguoi-la", "10.2.0.0/16")):
            self.hear(f"rule changed by winbox:{name}@10.0.0.5 (x)")
            self.router.answers[EXPORT] = mikrotik(source=source)
            self.tick()
            self.later()
            self.tick()
        today = timezone.localdate()
        for query, total in (
            ("", 2),
            ("tim=10.2.0.0/16", 1),
            ("tim=10.0.0.5", 2),
            ("nguoi=nguoi-la", 1),
            (f"thiet-bi={self.fw.pk}", 2),
            ("thiet-bi=99999", 0),
            (f"tu={today}&den={today}", 2),
            (f"tu={today + timedelta(days=1)}", 0),
            ("chua-ro=1", 2),
            ("tim=%00&nguoi=%22&tu=x", 0),
        ):
            with self.subTest(query=query):
                page = self.client.get(f"/nhat-ky-thay-doi?{query}")
                self.assertEqual(page.context["page"].paginator.count, total)
