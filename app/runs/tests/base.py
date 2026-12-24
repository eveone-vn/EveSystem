import hashlib
from base64 import b64encode
from datetime import timedelta
from unittest import mock

from django.db import connection
from django.utils import timezone

from changes.models import Change
from configs.models import ConfigCopy, ConfigRun
from connect.models import DeviceAccount, HostKey
from connect.tests.test_accounts import ConnectTestCase
from playbooks.models import Playbook
from playbooks.rules import Level
from playbooks.tests.test_content import block_ip, step
from runs import approve, device, grants, plan, roles, runner, seal
from runs.models import Run, Target

VALUES = {"ip": "203.0.113.9", "ly_do": "do quet"}
ADD = '/ip firewall address-list add list=EVE-Chan address=203.0.113.9 comment="do quet"'
REMOVE = "/ip firewall address-list remove [find list=EVE-Chan address=203.0.113.9]"
LOOK = "/ip firewall address-list print where list=EVE-Chan"


def two_steps(**extra):
    """Chặn IP rồi xem lại danh sách."""
    look = step(title="Kiểm tra lại", command=LOOK, expect="has", value="{ip}", undo="")
    return block_ip(steps=[step(), look]) | extra


class SyncPool:
    """Chạy ngay trong luồng gọi, để bài thử dùng chung giao dịch."""

    def submit(self, work, *arguments):
        work(*arguments)
        return mock.Mock(done=lambda: True)


class FakeLink:
    """Thiết bị giả. on[lệnh]: hàm chạy khi nhận lệnh, trả về Reply hoặc raise."""

    def __init__(self, box, target, is_change):
        self.box, self.target, self.is_change = box, target, is_change
        self.undoes_itself = box.undoes_itself and is_change
        self.is_closed, self.kept = False, False
        self.pending = []
        box.links.append(self)

    def send(self, command, is_change):
        if self.is_closed:
            raise OSError
        self.box.commands.append((self.target.name, command))
        if work := self.box.on.get(command):
            reply = work()
            if self.is_closed:
                raise EOFError
            if reply is not None:
                return reply
        if is_change:
            self.pending.append(command)
            if not self.undoes_itself:
                self.box.apply(self.target.name, command)
        text = "203.0.113.9" if command == LOOK else ""
        return device.Reply(text, True)

    def keep(self):
        self.kept = True
        if self.undoes_itself:
            for command in self.pending:
                self.box.apply(self.target.name, command)

    def close(self):
        self.is_closed = True


class Box:
    """Mọi thiết bị giả trong một bài thử, cùng cấu hình đang có của từng máy."""

    def __init__(self):
        self.commands, self.links, self.on, self.config = [], [], {}, {}
        self.undoes_itself, self.logins = True, []

    def open(self, platform, target, is_change):
        self.logins.append((target.name, target.username, target.password))
        return FakeLink(self, target, is_change)

    def apply(self, name, command):
        now = self.config.setdefault(name, set())
        if command == ADD:
            now.add("chan")
        elif command == REMOVE:
            now.discard("chan")


class RunTestCase(ConnectTestCase):
    def setUp(self):
        super().setUp()
        seal.forget()
        self.vault.data[seal.KEY_PATH] = b64encode(b"q" * 32).decode()
        self.box, self.copy_error = Box(), ""
        self.enterContext(mock.patch.object(device, "open_link", self.box.open))
        self.enterContext(mock.patch.object(runner, "ask", self.read_config))
        self.runner = runner.Runner(SyncPool())
        self.fw2 = self.add_device("RT-CN1", mgmt_ip="10.0.0.2")
        self.accounts = {}
        for row in (self.fw, self.fw2):
            self.add_accounts(row)
        self.login = self.client.session.session_key
        self.version = self.save(two_steps())

    def add_accounts(self, row, platform="mikrotik_routeros"):
        for purpose, name in (("read", "eve-doc"), ("admin", "eve-qt")):
            fields = {"platform": platform} if purpose == "read" else {}
            account = DeviceAccount.objects.create(
                device=row, purpose=purpose, username=name, **fields
            )
            self.vault.data[account.path("password")] = f"mk-{name}-{row.name}"
            self.accounts[row.name, purpose] = account
        HostKey.objects.create(
            device=row, port=22, kind="ssh-ed25519", fingerprint="x", confirmed_by=self.user
        )

    def read_config(self, row, why, *, user=None, change=None):
        """Thay cho container doc-cau-hinh: trả lời ngay."""
        with self.as_role(None):
            text = repr(sorted(self.box.config.get(row.name, ())))
            digest = hashlib.sha256(text.encode()).hexdigest()
            run = ConfigRun(device=row, why=why, asked_by=user, change=change)
            run.done_at = timezone.now()
            if self.copy_error:
                run.result, run.error = "loi", self.copy_error
            else:
                last = row.configs.first()
                if last is None or last.digest != digest:
                    last = ConfigCopy.objects.create(device=row, digest=digest, size=1)
                run.copy, run.result = last, "moi"
            run.save()
            return run

    def as_role(self, name):
        """Chạy đoạn bên trong bằng tài khoản cơ sở dữ liệu khác."""
        return _Role(name)

    def add_roles(self):
        with connection.cursor() as cursor:
            for name in (roles.RUNNER, "eve_app"):
                cursor.execute("SELECT FROM pg_roles WHERE rolname = %s", [name])
                if cursor.fetchone() is None:
                    cursor.execute(f"CREATE ROLE {name}")
            cursor.execute("GRANT USAGE ON SCHEMA public TO eve_app")
            cursor.execute("GRANT ALL ON ALL TABLES IN SCHEMA public TO eve_app")
            cursor.execute("GRANT ALL ON ALL SEQUENCES IN SCHEMA public TO eve_app")
            for statement in roles.grants():
                cursor.execute(statement)

    def save(self, content, level=Level.CHANGE):
        playbook = Playbook()
        version = playbook.save_version(content, level, self.user)
        version.approved_by, version.approved_at = self.user, timezone.now()
        version.save()
        return version

    def add_change(self, *devices):
        now = timezone.now()
        change = Change.objects.create(
            title="Chặn IP lạ",
            reason="Dò cổng",
            impact="Không ảnh hưởng",
            plan_start=now,
            plan_end=now + timedelta(hours=1),
            requester=self.user,
            approver=self.user,
            performer=self.user,
            approved_at=now,
            started_at=now,
        )
        change.devices.set(devices)
        return change

    def give(self, *devices, level=Level.CHANGE, minutes=30):
        return grants.give(self.user, self.login, devices or [self.fw], level, minutes)

    def ask(self, *devices, grant=None, version=None, values=VALUES, change=None):
        devices, version = devices or (self.fw,), version or self.version
        grant = grant or self.give(*devices, level=version.level)
        if change is None and version.level == Level.CHANGE:
            change = self.add_change(*devices)
        found = plan.choices(["mikrotik", "linux"], version.level, only=[d.pk for d in devices])
        order = {row.pk: at for at, row in enumerate(devices)}
        found.sort(key=lambda choice: order[choice.device.pk])
        return approve.submit(version, values, found, grant, change=change)

    def tick(self, run=None):
        """Một nhịp của bộ chạy lệnh, đúng quyền cơ sở dữ liệu của nó."""
        self.add_roles()
        with self.as_role(roles.RUNNER):
            self.runner.tick()
        if run:
            run.refresh_from_db()
            return run.state, run.note
        return None

    def states(self, run):
        return [target.state for target in run.targets.all()]


class _Role:
    current = None

    def __init__(self, name):
        self.name = name

    def _set(self, name):
        _Role.current = name
        with connection.cursor() as cursor:
            cursor.execute(f"SET ROLE {name}" if name else "RESET ROLE")

    def __enter__(self):
        self.before = _Role.current
        self._set(self.name)

    def __exit__(self, *_):
        self._set(self.before)


__all__ = ["ADD", "LOOK", "REMOVE", "VALUES", "Run", "RunTestCase", "Target", "two_steps"]
