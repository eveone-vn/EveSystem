import io
import re
import shutil
import subprocess
import tempfile
import zipfile
from datetime import timedelta
from lzma import LZMAError
from pathlib import Path
from unittest import skipUnless

import py7zr
from django.test import override_settings
from django.utils import timezone

from accounts.models import AppDevice
from accounts.tests.helpers import PASSWORD as LOGIN
from accounts.tests.helpers import code_for
from audit.models import AuditEvent
from configs import bundle, runner
from configs.models import ConfigCopy, ConfigRun
from configs.tests.test_configs import EXPORT, mikrotik
from configs.tests.test_restore import RestoreTestCase
from rescue import build
from rescue.models import Archive, Place, Rescue

SECRET = "ABCDE-FGHJK-LMNPQ-RSTUV-WXYZ2"
PAGE = "/backup-thiet-bi/chep-ra-ngoai"


class RescueTestCase(RestoreTestCase):
    def setUp(self):
        super().setUp()
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)
        self.enterContext(override_settings(RESCUE_ROOT=root.name))

    def fill(self):
        """Một thiết bị có bản backup kèm file khôi phục."""
        self.use()
        self.add_reader(purpose="backup")
        self.read()
        return ConfigCopy.objects.get()

    def lock(self, when=None):
        self.vault.data[Rescue.PASSWORD] = SECRET
        Rescue.objects.update_or_create(pk=1, defaults={"password_at": when or timezone.now()})

    def proof(self):
        """Mật khẩu đăng nhập kèm mã MFA còn dùng được."""
        self.clear_wait()
        AppDevice.objects.update(last_t=-1)
        return {"password": LOGIN, "code": code_for(self.device)}

    def set_password(self, **data):
        """Đi đúng các bước trên trang: đọc mật khẩu vừa hiện, gõ lại."""
        page = self.client.get("/backup-thiet-bi/cuu-ho/mat-khau").content.decode()
        new = re.search(r'id="mat-khau-cuu-ho">([^<]+)<', page)[1]
        token = re.search(r'name="ma" value="([^"]+)"', page)[1]
        fields = {"ma": token, "again": new} | self.proof()
        return new, self.client.post("/backup-thiet-bi/cuu-ho/mat-khau", fields | data)


class ArchiveTests(RescueTestCase):
    def test_holds_newest_and_pinned_copies_with_guide(self):
        old = self.fill()
        old.is_pinned, old.pin_note = True, "trước khi đổi ISP"
        old.save()
        self.router.answers[EXPORT] = mikrotik(source="10.9.9.1/32")
        self.read()
        self.lock()
        archive = build.build()
        path = self.root / archive.name
        self.assertNotIn(b"10.9.9.1", path.read_bytes())
        with py7zr.SevenZipFile(path, password=SECRET) as box:
            names = box.getnames()
            box.extractall(self.root / "ra")
        self.assertEqual(archive.devices, 1)
        folder = bundle.safe_name(self.fw.name)
        self.assertEqual(sum(name.startswith(f"{folder}/da-ghim/") for name in names), 2)
        self.assertEqual(sum(name.endswith(".backup") for name in names), 2)
        guide = (self.root / "ra" / bundle.READ_FIRST).read_text("utf-8-sig")
        for text in ("RB760iGS", "7.24.8", "Winbox", "Mật khẩu mở", "trước khi đổi ISP"):
            self.assertIn(text, guide)

    @skipUnless(shutil.which("7z"), "máy này không có 7-Zip")
    def test_opens_in_the_real_7zip(self):
        self.fill()
        self.lock()
        path = self.root / build.build().name
        good = subprocess.run(["7z", "t", f"-p{SECRET}", path], capture_output=True)  # noqa: S603, S607
        self.assertEqual(good.returncode, 0)

    def test_names_are_hidden_without_password(self):
        self.fill()
        self.lock()
        path = self.root / build.build().name
        with self.assertRaises((py7zr.exceptions.ArchiveError, ValueError, TypeError, LZMAError)):
            py7zr.SevenZipFile(path, password="sai")
        self.assertNotIn(self.fw.name.encode("utf-16-le"), path.read_bytes())

    def test_guide_without_restore_file_uses_the_text(self):
        self.add_reader()
        _, lines = bundle.items(self.read().copy)
        guide = "\n".join(lines)
        self.assertIn("Reset Configuration", guide)
        self.assertNotIn("bấm Restore", guide)
        self.assertIn("chưa thử trên thiết bị thật", guide)

    def test_broken_copy_does_not_stop_the_rest(self):
        copy = self.fill()
        build.files.path_of(copy).write_bytes(b"hong")
        self.lock()
        with self.assertLogs("eve.rescue"):
            archive = build.build()
        with py7zr.SevenZipFile(self.root / archive.name, password=SECRET) as box:
            box.extractall(self.root / "ra")
        guide = (self.root / "ra" / bundle.READ_FIRST).read_text("utf-8-sig")
        self.assertIn("bị hỏng trong kho", guide)

    def test_waits_for_password_then_follows_urgent_copies(self):
        self.fill()
        now = timezone.now()
        build.tick(now)
        self.assertFalse(Archive.objects.exists())
        self.lock(now - timedelta(minutes=1))
        build.tick(now)
        first = Archive.objects.get().built_at
        self.assertGreater(Archive.objects.get().done_at, first)
        # Chưa có gì mới thì không đóng lại.
        self.assertFalse(build.is_due(now + timedelta(minutes=6)))
        ConfigCopy.objects.update(taken_at=now + timedelta(seconds=30))
        self.assertFalse(build.is_due(now + timedelta(minutes=1)))
        self.assertTrue(build.is_due(now + timedelta(minutes=6)))
        self.assertEqual(Archive.objects.get().built_at, first)

    def test_nightly_waits_until_every_read_is_done(self):
        self.fill()
        night = timezone.localtime().replace(hour=2, minute=10, second=0, microsecond=0)
        self.lock(night - timedelta(days=2))
        Archive.objects.create(name="cu.7z", built_at=night - timedelta(hours=5), size=1, devices=1)
        ConfigCopy.objects.update(taken_at=night - timedelta(hours=6))
        ConfigCopy.objects.get().restore.__class__.objects.update(
            taken_at=night - timedelta(hours=6)
        )
        self.assertFalse(build.is_due(night - timedelta(minutes=5)))
        run = ConfigRun.objects.create(device=self.fw, why="dem", asked_at=night)
        self.assertFalse(build.is_due(night + timedelta(minutes=10)))
        self.assertTrue(build.is_due(night + timedelta(minutes=61)))
        run.done_at = night
        run.save()
        self.assertTrue(build.is_due(night + timedelta(minutes=10)))

    def test_keeps_only_the_last_files(self):
        self.fill()
        self.lock()
        now = timezone.now()
        for day in range(Archive.KEEP + 2):
            build.build(now + timedelta(days=day))
        self.assertEqual(len(list(self.root.glob("*.7z"))), Archive.KEEP)
        self.assertEqual(Archive.objects.count(), Archive.KEEP)

    def test_lost_password_is_reported_on_page(self):
        self.fill()
        Rescue.objects.create(pk=1, password_at=timezone.now())
        build.tick()
        self.assertContains(self.client.get(PAGE), "không còn trong kho")


class PasswordTests(RescueTestCase):
    def test_must_type_back_the_new_password(self):
        new, answer = self.set_password(again="AAAAA-AAAAA-AAAAA-AAAAA-AAAAA")
        self.assertContains(answer, "Chưa khớp")
        self.assertNotContains(answer, new)
        self.assertNotIn(Rescue.PASSWORD, self.vault.data)
        new, answer = self.set_password()
        self.assertRedirects(answer, PAGE)
        self.assertEqual(self.vault.data[Rescue.PASSWORD], new)
        self.assertRegex(new, r"^([A-HJ-NP-Z2-9]{5}-){4}[A-HJ-NP-Z2-9]{5}$")
        text = " ".join(AuditEvent.objects.values_list("summary", flat=True))
        self.assertIn("Đặt mật khẩu bản cứu hộ", text)
        self.assertNotIn(new, text + Rescue.load().password_hash)

    def test_needs_login_password_and_code(self):
        _, answer = self.set_password(password="sai")
        self.assertContains(answer, "Mật khẩu chưa đúng")
        self.assertNotIn(Rescue.PASSWORD, self.vault.data)

    def test_token_cannot_be_forged_or_borrowed(self):
        _, answer = self.set_password(ma="gia")
        self.assertRedirects(answer, "/backup-thiet-bi/cuu-ho/mat-khau")
        self.assertNotIn(Rescue.PASSWORD, self.vault.data)

    def test_vault_down_changes_nothing(self):
        self.vault.is_down = True
        _, answer = self.set_password()
        self.assertContains(answer, "chưa sẵn sàng")
        self.assertIsNone(Rescue.load().password_at)

    def test_only_super_admin(self):
        self.set_admin(False)
        for path in (PAGE, f"{PAGE}/nas", "/backup-thiet-bi/cuu-ho/mat-khau", "/cong/cuu-ho/1"):
            self.assertEqual(self.client.get(path).status_code, 403, path)


class DownloadTests(RescueTestCase):
    def test_archive_download_is_recorded(self):
        self.fill()
        self.lock()
        archive = build.build()
        path, exports = f"/cong/cuu-ho/{archive.pk}", AuditEvent.objects.filter(action="export")
        self.assertContains(self.client.get(path), "Mật khẩu đăng nhập")
        for wrong in ({"password": "sai"}, {"code": "000000"}):
            answer = self.client.post(path, self.proof() | wrong)
            self.assertContains(answer, "chưa đúng")
        self.assertFalse(exports.exists())
        answer = self.client.post(path, self.proof())
        self.assertEqual(b"".join(answer.streaming_content)[:6], b"7z\xbc\xaf\x27\x1c")
        self.assertIn(archive.name, exports.get().summary)
        (self.root / archive.name).unlink()
        self.assertRedirects(self.client.post(path, self.proof()), PAGE)

    def test_whole_set_comes_as_zip_with_guide(self):
        copy = self.fill()
        self.clear_wait()
        AppDevice.objects.update(last_t=-1)
        fields = {"what": "bo", "reason": "Khôi phục thiết bị", "password": LOGIN}
        answer = self.client.post(
            f"/cong/cau-hinh/ban/{copy.pk}/tai", fields | {"code": code_for(self.device)}
        )
        box = zipfile.ZipFile(io.BytesIO(answer.content))
        self.assertEqual(len(box.namelist()), 3)
        self.assertIn(bundle.READ_FIRST, box.namelist())
        self.assertIn("backup", [name.rpartition(".")[2] for name in box.namelist()])

    def test_warning_on_backup_page(self):
        self.assertContains(self.client.get("/backup-thiet-bi"), "Chưa có bản cứu hộ")
        self.lock()
        self.assertContains(self.client.get("/backup-thiet-bi"), "chỉ nằm trên máy này")
        Place.objects.create(kind="nas", is_on=True, state="tot")
        page = self.client.get("/backup-thiet-bi")
        self.assertNotContains(page, "Mở trang Chép ra ngoài")
        self.assertEqual(runner.accounts().count(), 0)
