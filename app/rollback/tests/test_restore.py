from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.utils import timezone

from configs.models import ConfigCopy
from connect.models import DeviceAccount
from connect.ssh import HostKeyChanged
from rollback import device, pack, runner
from rollback.models import Rollback

from .base import PASSWORD, Link, RollbackTestCase, config

State = Rollback.State


class RestoreTests(RollbackTestCase):
    def setUp(self):
        super().setUp()
        self.old = self.edit("A", "B").before
        self.add_file(self.old)

    def ask(self):
        return self.approve(f"/cong/khoi-phuc/{self.old.pk}")[1]

    def test_whole_device_goes_back(self):
        page = self.client.get(f"/backup-thiet-bi/{self.fw.pk}")
        self.assertContains(page, f"/cong/khoi-phuc/{self.old.pk}")
        page = self.client.get(f"/cong/khoi-phuc/{self.old.pk}")
        self.assertContains(page, "sẽ khởi động lại")
        self.assertContains(page, "RB760iGS, RouterOS 7.24.8")
        row = self.ask()
        self.assertEqual(self.work(row), State.DONE, row.note)
        self.assertEqual((self.router.text, self.router.files), (config("A"), {}))
        self.assertEqual(self.router.commands, [f"load {PASSWORD}"])
        page = self.client.get(row.get_absolute_url())
        self.assertContains(page, "Thiết bị đã khởi động lại")
        self.assertNotContains(page, PASSWORD)
        page = self.client.get(f"/backup-thiet-bi/{self.fw.pk}")
        self.assertContains(page, row.get_absolute_url())

    def test_file_on_disk_is_sealed(self):
        row = self.ask()
        sealed = pack.path_of(row).read_bytes()
        self.assertNotIn(b"file-backup", sealed)
        self.assertIsNone(pack.get_file(row, pack.new_key()))
        key = self.vault.tickets["phieu-1"][pack.KEY]
        self.assertEqual(pack.get_file(row, key), b"file-backup")
        pack.path_of(row).unlink()
        self.assertEqual(self.work(row), State.KEPT)
        self.assertIn("Không mở được file khôi phục", row.note)

    def test_old_sealed_files_are_removed(self):
        old = Path(settings.RESTORE_ROOT) / "cu.tam"
        old.write_bytes(b"x")
        with mock.patch.object(pack, "OLD", -1):
            row = self.ask()
        self.assertEqual((old.exists(), pack.path_of(row).exists()), (False, True))

    def test_other_model_or_firmware_is_refused(self):
        for name, value in (("model", "CCR2004"), ("firmware", "7.22")):
            with self.subTest(name):
                row = self.ask()
                setattr(self.router.facts, name, value)
                self.assertEqual(self.work(row), State.KEPT)
                self.assertIn("Khác model hoặc phiên bản", row.note)
                self.assertEqual((self.router.commands, self.router.files), ([], {}))
                self.clear_wait()

    def test_refused_file_changes_nothing(self):
        self.router.backups.clear()
        row = self.ask()
        self.assertEqual(self.work(row), State.KEPT)
        self.assertIn("không nhận file .backup", row.note)
        self.assertEqual(self.router.files, {})

    def test_host_key_goes_back_too(self):
        opened = self.router.open

        def open_link(target):
            if self.router.uptime == 0:
                raise HostKeyChanged("moi")
            return opened(target)

        row = self.ask()
        with mock.patch.object(device, "Mikrotik", open_link):
            self.assertEqual(self.work(row), State.DONE)
        self.assertIn("đổi khoá SSH theo bản cũ", row.note)

    def test_waits_until_it_has_really_rebooted(self):
        self.router.uptime = 90_000
        row = self.ask()
        real = self.router.backups[b"file-backup"]
        seen = []

        def uptime(link):
            seen.append(1)
            return 90_000 if len(seen) < 3 else 2

        with mock.patch.object(Link, "uptime", uptime):
            self.assertEqual(self.work(row), State.DONE)
        self.assertEqual((len(seen), self.router.text), (3, real))

    def test_device_does_not_come_back(self):
        row = self.ask()

        def load(link, name, password):
            self.router.is_up, self.read_error = False, "không nối được"
            return ""

        with mock.patch.object(runner, "BOOT_WAIT", 0.2), mock.patch.object(Link, "load", load):
            self.assertEqual(self.work(row), State.LEFT)
        self.assertIn("chưa vào lại được", row.note)

    def test_result_differs(self):
        self.router.backups[b"file-backup"] = config("Z")
        row = self.ask()
        self.assertEqual(self.work(row), State.LEFT)
        self.assertIn("còn khác bản cần về", row.note)

    def test_without_a_file_there_are_steps(self):
        self.old.restore.delete()
        page = self.client.get(f"/cong/khoi-phuc/{self.old.pk}")
        self.assertContains(page, "Bản này không có file .backup")
        self.assertContains(page, "Run After Reset")
        self.assertNotContains(page, "Duyệt, khôi phục")
        self.assertIsNone(self.ask())

    def test_other_vendor_gets_steps(self):
        ConfigCopy.objects.filter(pk=self.old.pk).update(platform="fortinet")
        page = self.client.get(f"/cong/khoi-phuc/{self.old.pk}")
        self.assertContains(page, "chưa thử trên thiết bị thật")
        self.assertNotContains(page, "Duyệt, khôi phục")
        self.assertIsNone(self.ask())

    def test_one_at_a_time(self):
        self.ask()
        self.clear_wait()
        page = self.client.get(f"/cong/khoi-phuc/{self.old.pk}")
        self.assertContains(page, "chưa xong")
        Rollback.objects.update(asked_at=timezone.now() - timedelta(minutes=6))
        row = Rollback.objects.get()
        self.assertEqual(self.work(row), State.KEPT)
        self.assertIn("duyệt lại", row.note)

    def test_password_changed_after_approval(self):
        row = self.ask()
        DeviceAccount.objects.update(changed_at=timezone.now())
        self.assertEqual(self.work(row), State.KEPT)
        self.assertIn("vừa đổi sau khi duyệt", row.note)
