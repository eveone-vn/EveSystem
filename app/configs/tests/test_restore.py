from configs import files, runner
from configs.models import ConfigCopy, RestoreFile

from .test_configs import EXPORT, ConfigTestCase, Platform, mikrotik

FORTI = (
    b"#config-version=FGT60F-7.2.5-FW-build1517-230606:opmode=0:vdom=0:user=admin\n"
    b"config system global\n    set hostname FW\nend\n"
)


class RestoreTestCase(ConfigTestCase):
    def use(self, **facts):
        answers = {
            "/system resource print": " version: 7.24.8 (stable)\n board-name: hEX S\n",
            "/system routerboard print": " model: RB760iGS\n serial-number: AB12CD34\n",
        }
        self.router.answers |= answers | facts
        self.router.makes_backups = True

    def saves(self):
        return sum(command.startswith("/system backup save") for command in self.router.commands)


class MikrotikTests(RestoreTestCase):
    def test_file_comes_with_the_copy(self):
        self.use()
        self.add_reader(purpose="backup")
        self.assertEqual(self.read().restore_error, "")
        row = RestoreFile.objects.get()
        self.assertEqual((row.model, row.firmware, row.serial), ("RB760iGS", "7.24.8", "AB12CD34"))
        data, password = files.read_restore(row.copy)
        self.assertIn(password.encode(), data)
        self.assertGreater(len(password), 20)
        # Không để lại file trên thiết bị, mật khẩu không nằm trong kho dạng đọc được.
        self.assertEqual(self.router.files, {})
        sealed = files.path_of(row.copy, files.RESTORE).read_bytes()
        self.assertNotIn(password.encode(), sealed)

    def test_same_config_does_not_wear_the_flash(self):
        self.use()
        self.add_reader(purpose="backup")
        self.read()
        self.read()
        self.assertEqual(self.saves(), 1)
        self.router.answers[EXPORT] = mikrotik(source="0.0.0.0/0")
        self.read()
        self.assertEqual((self.saves(), RestoreFile.objects.count()), (2, 2))

    def test_read_only_account_does_not_try(self):
        self.use()
        self.add_reader()
        self.assertTrue(self.read().is_good)
        self.assertEqual(self.saves(), 0)

    def test_failure_keeps_the_text_and_says_why(self):
        self.add_reader(purpose="backup")
        run = self.read()
        self.assertTrue(run.is_good)
        self.assertIn(".backup", run.restore_error)
        self.assertEqual(ConfigCopy.objects.count(), 1)
        # Lần sau thử lại dù cấu hình không đổi.
        self.use()
        self.read()
        self.assertEqual(RestoreFile.objects.count(), 1)
        page = self.client.get(f"/backup-thiet-bi/{self.fw.pk}")
        self.assertContains(page, "RB760iGS")

    def test_broken_file_is_refused(self):
        self.use()
        self.add_reader(purpose="backup")
        whole = self.router.reply
        self.router.reply = lambda command: (
            whole(command),
            self.router.files.update({n: d[:-9] for n, d in self.router.files.items()}),
        )[0]
        self.assertIn("không đầy đủ", self.read().restore_error)
        self.assertEqual(self.router.files, {})

    def test_removed_with_the_copy(self):
        self.use()
        self.add_reader(purpose="backup")
        copy = self.read().copy
        self.assertTrue(files.path_of(copy, files.RESTORE).exists())
        files.remove(copy)
        self.assertFalse(files.path_of(copy, files.RESTORE).exists())


class FortigateTests(RestoreTestCase):
    def fetch(self, data):
        self.router.files = {} if data is None else {"sys_config": data}
        self.router.answers["get system status"] = "Version: v7.2.5\nSerial-Number: FGT60FTK1\n"
        account = self.add_reader(platform=Platform.FORTIGATE, purpose="backup")
        return runner.restore.fetch(runner.target_of(account))

    def test_whole_file(self):
        file = self.fetch(FORTI)
        self.assertEqual(file.data, FORTI)
        facts = file.facts
        self.assertEqual(
            (facts.model, facts.firmware, facts.serial), ("FGT60F", "7.2.5", "FGT60FTK1")
        )

    def test_bad_files(self):
        for data, words in ((None, "từ chối SCP"), (FORTI[:-6], "không đầy đủ")):
            with self.subTest(words), self.assertRaisesRegex(runner.SshProblem, words):
                self.fetch(data)
            self.fw.accounts.all().delete()
