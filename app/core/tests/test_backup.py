import json
import os
import tempfile
import time
from io import StringIO
from pathlib import Path

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.management import CommandError, call_command
from django.test import override_settings

from audit.models import AuditEvent
from core import backup
from work.models import Photo
from work.tests.helpers import WorkTestCase

HOUR = 3600


class BackupTestCase(WorkTestCase):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        settings = override_settings(BACKUP_STATE_DIR=self.dir, BACKUP_REQUEST_DIR=self.dir)
        settings.enable()
        self.addCleanup(settings.disable)

    def state(self, last=HOUR, run=HOUR, running=False, error="", size=2048):
        now = int(time.time())
        data = {
            "last_success": now - last if last else 0,
            "last_run": now - run,
            "running": running,
            "error": error,
            "size": size,
        }
        (self.dir / "backup.json").write_text(json.dumps(data))
        return backup.status()


class StatusTests(BackupTestCase):
    def test_states(self):
        self.assertEqual(backup.status().label, "Chưa rõ")
        self.assertEqual(self.state().label, "Thành công")
        self.assertEqual(self.state(last=0).label, "Chưa có")
        self.assertEqual(self.state(last=49 * HOUR, run=49 * HOUR).label, "Đã cũ")
        self.assertEqual(self.state(running=True).label, "Đang chạy")
        # Máy tắt giữa lúc backup thì không báo đang chạy mãi.
        self.assertEqual(self.state(run=7 * HOUR, running=True).label, "Thành công")
        broken = self.state(error="khong-mo-duoc-kho")
        self.assertEqual(broken.label, "Lỗi")
        self.assertIn("Không mở được kho backup", broken.problem)
        self.assertIn("bị lỗi", self.state(error="<la>").problem)

    def test_strange_files_do_not_break_pages(self):
        for text in ("", "[]", '{"last_success": "x"}', '{"last_success": 1', "null"):
            (self.dir / "backup.json").write_text(text)
            self.assertEqual(backup.status().label, "Chưa rõ", text)
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_request(self):
        self.state()
        page = self.client.post("/cai-dat/backup", follow=True)
        self.assertContains(page, "Đã gửi yêu cầu backup")
        self.assertContains(page, "Đang chờ")
        self.assertTrue(AuditEvent.objects.filter(summary="Yêu cầu backup ngay").exists())
        old = time.time() - 2 * HOUR
        os.utime(self.dir / "backup", (old, old))
        self.assertEqual(backup.status().label, "Thành công")
        self.assertEqual(self.client.get("/cai-dat/backup").status_code, 405)

    def test_request_folder_missing(self):
        with override_settings(BACKUP_REQUEST_DIR=self.dir / "khong-co"):
            with self.assertLogs("eve", "ERROR"):
                page = self.client.post("/cai-dat/backup", follow=True)
        self.assertContains(page, "Chưa gửi được yêu cầu")

    def test_pages(self):
        self.state()
        self.assertContains(self.client.get("/"), "Backup EveSystem")
        self.assertContains(self.client.get("/cai-dat"), "Chưa thử khôi phục lần nào")
        call_command("ghi_khoi_phuc", "ab12cd34", "23/12/2026 02:00", "--thu")
        self.assertContains(self.client.get("/cai-dat"), "Lần thử khôi phục gần nhất")

    def test_real_restore_is_not_a_trial(self):
        call_command("ghi_khoi_phuc", "ab12cd34", "23/12/2026 02:00")
        self.assertIsNone(backup.last_trial())


class CheckTests(BackupTestCase):
    def test_missing_photo_is_reported(self):
        name = default_storage.save("anh/2026/12/a.jpg", ContentFile(b"x"))
        Photo.objects.create(task=self.add_task(), file=name, width=1, height=1)
        out = StringIO()
        call_command("sau_khoi_phuc", stdout=out)
        self.assertIn("1 tài khoản, 1 thiết bị, 1 việc, 1 ảnh", out.getvalue())
        default_storage.delete(name)
        with self.assertRaisesMessage(CommandError, "Thiếu 1 file ảnh"):
            call_command("sau_khoi_phuc", stdout=out)

    def test_everyone_is_signed_out(self):
        call_command("sau_khoi_phuc", "--xoa-phien", stdout=StringIO())
        self.assertEqual(self.client.get("/").status_code, 302)


class LookTests(WorkTestCase):
    def test_choice_is_kept_in_this_browser(self):
        self.assertNotContains(self.client.get("/"), "data-nen")
        page = self.client.post("/cai-dat/giao-dien", {"nen": "toi", "chu": "lon"}, follow=True)
        self.assertContains(page, '<html lang="vi" data-nen="toi" data-chu="lon">')
        self.client.post("/cai-dat/giao-dien", {"nen": '"><script>', "chu": ""})
        self.assertContains(self.client.get("/"), '<html lang="vi" data-nen="toi">')
        self.client.cookies["eve_nen"] = '"><script>'
        self.assertContains(self.client.get("/"), '<html lang="vi">')
