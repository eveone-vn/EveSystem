import tempfile
from base64 import b64encode
from datetime import timedelta
from unittest import mock

from django.test import override_settings
from django.utils import timezone

from accounts.models import AppDevice
from accounts.tests.helpers import code_for
from configs import files
from configs import runner as reading
from configs.models import ConfigCopy, ConfigRun, RestoreFile
from configs.restore import Facts
from connect.models import DeviceAccount
from journal import write as journal
from rollback import device, runner
from rollback.models import Rollback
from runs.tests.base import RunTestCase, SyncPool
from vault import filekey

HEAD = "/ip firewall filter\n"
RULE = "add action=accept chain=input comment={}\n"
PASSWORD = "mat-khau-file"  # noqa: S105


def config(*names):
    return "# 2026-12-24 by RouterOS 7.24.8\n" + HEAD + "".join(RULE.format(n) for n in names)


class Router:
    """MikroTik giả: có cấu hình đang chạy, lịch sử từng việc, file .backup đã nạp lên."""

    def __init__(self):
        self.text, self.past, self.undone = config("A"), [], []
        self.facts = Facts("RB760iGS", "7.24.8", "AB12")
        self.files, self.commands, self.on = {}, [], {}
        self.uptime, self.logins, self.is_up = 90_000, [], True
        self.backups = {}

    def edit(self, text, action="filter rule added", ago=0, by="anh-trung"):
        self.past.insert(0, (self.text, text, action, ago, by))
        self.text = text

    def open(self, target):
        if not self.is_up:
            raise OSError
        self.logins.append((target.username, target.password))
        return Link(self)


class Link:
    def __init__(self, router):
        self.router, self.is_closed = router, False

    def _check(self):
        if self.is_closed:
            raise EOFError

    def run(self, command):
        self._check()
        router = self.router
        router.commands.append(command)
        if work := router.on.get(command):
            if (answer := work(self)) is not None:
                return answer
            self._check()
        if command == device.UNDO:
            step = router.past.pop(0)
            router.undone.insert(0, step)
            router.text = step[0]
        elif command == device.REDO:
            step = router.undone.pop(0)
            router.past.insert(0, step)
            router.text = step[1]
        return ""

    def text(self):
        self._check()
        return self.router.text

    def history(self):
        return [device.Step(ago, by, action, True) for _, _, action, ago, by in self.router.past]

    def facts(self):
        return self.router.facts

    def uptime(self):
        return self.router.uptime

    def upload(self, data):
        self.router.files["eve-1"] = data
        return "eve-1"

    def load(self, name, password):
        router = self.router
        router.commands.append(f"load {password}")
        if router.files[name] not in router.backups:
            return "Failed to restore system configuration"
        router.text, router.uptime = router.backups[router.files[name]], 0
        self.close()
        return "System configuration restored, rebooting now"

    def remove(self, name):
        self._check()
        self.router.files.pop(name)

    def close(self):
        self.is_closed = True


class RollbackTestCase(RunTestCase):
    def setUp(self):
        super().setUp()
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.enterContext(override_settings(CONFIG_ROOT=root.name, RESTORE_ROOT=root.name))
        filekey.forget()
        self.addCleanup(filekey.forget)
        self.vault.data[filekey.KEY_PATH] = b64encode(b"k" * 32).decode()
        self.router, self.read_error = Router(), ""
        self.enterContext(mock.patch.object(device, "Mikrotik", self.router.open))
        self.enterContext(mock.patch.object(runner, "request_copy", self.answer))
        self.enterContext(mock.patch.object(runner, "KNOCK_EVERY", 0))
        self.enterContext(mock.patch.object(runner, "RECONNECT", 0.2))
        self.backs = runner.Backs(SyncPool())
        self.platform = DeviceAccount.Platform.MIKROTIK

    def answer(self, row, why):
        """Thay cho container doc-cau-hinh."""
        with self.as_role(None):
            run = ConfigRun.objects.create(device=row.device, why=why, asked_by=row.user)
            if self.read_error:
                run.done_at, run.result, run.error = timezone.now(), "loi", self.read_error
                run.save()
                return run
            return self.read(run)

    def read(self, run=None):
        run = run or ConfigRun.objects.create(device=self.fw, why="tay")
        data = self.router.text.encode()
        run.copy, is_new = reading.keep(self.fw, data, platform=self.platform)
        run.done_at, run.result = timezone.now(), "moi" if is_new else "giong"
        run.save()
        journal.after_read(run, run.copy, is_new)
        return run

    def edit(self, *names, **extra):
        """Sửa thẳng trên thiết bị rồi EveSystem lấy bản sau. Trả về dòng nhật ký thay đổi."""
        if not self.fw.configs.exists():
            self.read()
        ConfigCopy.objects.update(
            taken_at=timezone.now() - timedelta(hours=1),
            last_seen=timezone.now() - timedelta(minutes=30),
        )
        self.router.edit(config(*names), **extra)
        self.read()
        return self.fw.edits.first()

    def add_file(self, copy, data=b"file-backup", **facts):
        files.write_restore(copy, data, PASSWORD)
        self.router.backups[data] = files.read(copy).decode()
        values = {"model": "RB760iGS", "firmware": "7.24.8", "serial": "AB12"} | facts
        return RestoreFile.objects.create(copy=copy, size=len(data), **values)

    def code(self):
        AppDevice.objects.update(last_t=-1)
        return code_for(self.device)

    def approve(self, url):
        """Bấm Duyệt bằng tài khoản cơ sở dữ liệu của web. Trả về (trang trả lời, lần vừa tạo)."""
        self.add_roles()
        with self.as_role("eve_app"):
            answer = self.client.post(url, {"code": self.code()})
        return answer, Rollback.objects.first()

    def work(self, row):
        """Một nhịp của bộ chạy lệnh, đúng quyền cơ sở dữ liệu của nó."""
        self.add_roles()
        with self.as_role("eve_run"):
            self.backs.tick()
        row.refresh_from_db()
        return row.state
