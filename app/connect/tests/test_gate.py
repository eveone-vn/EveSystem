"""Backup trước, sau phiên kết nối."""

import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest import mock

from django.test import override_settings
from django.utils import timezone

from accounts.models import AppDevice
from audit.models import AuditEvent
from configs import runner
from configs.models import ConfigCopy, ConfigRun
from connect import gate, gateway, live
from connect.models import DeviceAccount, Session

from .device import PASSWORD, USER
from .test_accounts import READ
from .test_sessions import SessionTestCase

EXPORT = "/export show-sensitive"
CONFIG = "/ip firewall filter\nadd chain=input action=accept src-address={}\n"


class GateTestCase(SessionTestCase):
    def setUp(self):
        super().setUp()
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.enterContext(override_settings(CONFIG_ROOT=root.name))
        self.pool = ThreadPoolExecutor(2)
        self.addCleanup(self.pool.shutdown)
        self.switch.answers[EXPORT] = CONFIG.format("10.10.0.0/24")
        self.add_admin()
        self.fw.kind = "firewall"
        self.fw.save()

    def add_backup(self, **data):
        fields = {"purpose": "backup", "username": USER, "password": PASSWORD}
        fields |= {"port": self.switch.port, "platform": "mikrotik_routeros"}
        self.client.post(f"{self.url}/them", READ | fields | data)
        return DeviceAccount.objects.get(purpose="backup")

    def emergency(self, **data):
        self.new = f"/thiet-bi/{self.fw.pk}/ssh?khan-cap=1"
        # Mã đã dùng không dùng lại được, bài thử thì chạy xong trong một nhịp 30 giây.
        AppDevice.objects.update(last_t=-1)
        return self.ask(**data)

    async def reader(self):
        """Container doc-cau-hinh làm phần việc của nó."""
        await live.in_database(runner.work)(self.pool)


class GateTests(GateTestCase):
    def test_backup_comes_before_the_admin_login_and_again_after(self):
        self.add_backup()
        session = self.new_session()

        async def script(browser):
            key = await browser.hear("key")
            await browser.say("trust", fingerprint=key["fingerprint"])
            await browser.hear("status")
            # Đang chờ backup thì chưa gửi mật khẩu quản trị.
            self.assertEqual(self.switch.tried, [])
            await self.reader()
            done = await browser.hear("backup")
            self.assertTrue(done["ok"], done)
            await browser.hear("ready")
            self.switch.answers[EXPORT] = CONFIG.format("0.0.0.0/0")
            await browser.say("stop")

        self.assertEqual(self.run_browser(session, script), live.CLOSED)
        runner.work(self.pool)
        after, before = ConfigRun.objects.all()
        self.assertEqual((before.why, after.why), ("truoc", "sau"))
        self.assertEqual((before.session, after.session), (session, session))
        self.assertNotEqual(before.copy, after.copy)
        self.assertEqual(ConfigCopy.objects.count(), 2)

    def test_failed_backup_blocks_until_an_emergency_is_explained(self):
        self.add_backup()
        self.knows_key()
        self.switch.answers = {}
        session = self.new_session()

        async def script(browser):
            await browser.hear("status")
            await self.reader()
            self.assertEqual((await browser.hear("blocked"))["t"], "blocked")

        reason = self.run_browser(session, script)
        self.assertIn("Chưa backup được", reason)
        self.assertEqual((session.has_recording, session.entered_at), (False, None))
        # Không vào được thiết bị thì không có gì để đọc lại.
        self.assertEqual(ConfigRun.objects.count(), 1)

        page = self.client.get(f"{self.new}?khan-cap=1")
        self.assertContains(page, "Vì sao phải vào ngay")
        self.assertContains(page, 'name="code"')
        self.assertContains(self.emergency(emergency="gấp"), "từ 10 ký tự")
        self.assertEqual(self.emergency(emergency="Mất mạng cả chi nhánh").status_code, 302)
        session = Session.objects.latest("asked_at")

        async def enter(browser):
            self.assertFalse((await browser.hear("backup"))["ok"])
            await browser.hear("ready")
            await browser.say("stop")

        self.assertEqual(self.run_browser(session, enter), live.CLOSED)
        logs = AuditEvent.objects.filter(summary__contains="MỞ KHẨN CẤP")
        self.assertIn("Mất mạng cả chi nhánh", logs.get().summary)
        self.assertEqual(ConfigRun.objects.first().why, "sau")
        self.assertContains(self.client.get("/phien-ket-noi"), "Mở khẩn cấp")

    def test_emergency_is_offered_only_after_a_failure(self):
        self.add_backup()
        self.assertNotContains(self.client.get(f"{self.new}?khan-cap=1"), "Vì sao phải vào ngay")
        self.assertEqual(self.emergency(emergency="Muốn vào cho nhanh").status_code, 302)
        session = Session.objects.latest("asked_at")
        self.assertEqual(session.emergency, "")
        run = gate.before(session)
        self.assertIsNone(gate.failed(self.fw))
        later = timezone.now() + gate.WAIT + timedelta(seconds=1)
        self.assertEqual(gate.failed(self.fw, later).error, gate.NO_ANSWER)
        run.done_at, run.result = timezone.now(), "loi"
        run.save()
        self.assertEqual(gate.failed(self.fw), run)
        self.assertIsNone(gate.failed(self.fw, timezone.now() + gate.FAILED))

    def test_stop_works_while_waiting(self):
        self.add_backup()
        self.knows_key()
        session = self.new_session()

        async def script(browser):
            await browser.hear("status")
            await browser.say("stop")

        self.assertEqual(self.run_browser(session, script), live.CLOSED)
        self.assertEqual(self.switch.tried, [])

    def test_silent_reader_does_not_hang_the_page(self):
        self.add_backup()
        self.knows_key()
        with mock.patch.object(gate, "WAIT", timedelta(seconds=0.2)):
            self.assertIn(gate.NO_ANSWER, self.run_browser(self.new_session()))

    def test_fresh_backup_is_shared_only_when_nobody_was_in(self):
        self.add_backup()
        self.knows_key()
        first, second, third = (self.new_session() for _ in range(3))
        run = gate.before(first)
        self.assertIsNone(run.done_at)
        runner.work(self.pool)
        again = gate.before(second)
        self.assertTrue(again.is_good and again.copy)
        now = timezone.now()
        Session.objects.filter(pk=first.pk).update(started_at=now)
        self.assertIsNone(gate.before(third).done_at)
        Session.objects.filter(pk=first.pk).update(ended_at=now)
        ConfigRun.objects.waiting().delete()
        self.assertIsNone(gate.before(third).done_at)

    def test_network_device_needs_a_way_to_back_up(self):
        self.assertContains(self.ask(), "Ghi lý do mở khẩn cấp")
        self.assertEqual(self.emergency(emergency="Lần đầu cài đặt").status_code, 302)
        self.assertEqual(Session.objects.get().emergency, "Lần đầu cài đặt")
        # File nạp tay dùng được 24 giờ.
        runner.keep(self.fw, b"\0\1", is_text=False)
        self.assertFalse(gate.lacks(self.fw))
        self.assertTrue(gate.lacks(self.fw, timezone.now() + timedelta(hours=25)))

    def test_other_devices_open_with_a_warning(self):
        self.fw.kind = "server"
        self.fw.save()
        self.knows_key()
        self.assertContains(self.client.get(self.new), "chưa có tài khoản Backup")

        async def script(browser):
            self.assertFalse((await browser.hear("backup"))["ok"])
            await browser.hear("ready")
            await browser.say("stop")

        self.assertEqual(self.run_browser(self.new_session(), script), live.CLOSED)
        self.assertFalse(ConfigRun.objects.exists())

    def test_restart_reads_the_devices_that_were_open(self):
        self.add_backup()
        session = self.new_session()
        Session.objects.filter(pk=session.pk).update(started_at=timezone.now())

        async def restart():
            await gateway.close_leftovers()

        self.loop_run(restart)
        self.assertEqual(ConfigRun.objects.get().session, session)


class AccountTests(GateTestCase):
    def test_backup_account_is_preferred_and_needs_a_platform(self):
        page = self.client.post(
            f"{self.url}/them", READ | {"purpose": "backup", "port": 22, "platform": ""}
        )
        self.assertContains(page, "Chọn loại thiết bị")
        self.client.post(f"{self.url}/them", READ | {"platform": "mikrotik_routeros"})
        self.assertEqual(runner.accounts().get().purpose, "read")
        account = self.add_backup()
        self.assertEqual(runner.accounts().get(), account)
        self.assertIn(f"thiet-bi/{self.fw.pk}/backup/password", self.vault.data)
        account.platform = ""
        account.save()
        self.assertEqual(runner.accounts().get().purpose, "read")
