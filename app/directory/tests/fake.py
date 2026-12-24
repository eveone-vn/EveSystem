"""Domain Controller giả: đủ tài khoản, nhóm, điểm kết nối để thử phần của EveSystem."""

from datetime import datetime
from types import SimpleNamespace
from unittest import mock

from pypsrp.powershell import DEFAULT_CONFIGURATION_NAME, PSInvocationState

from connect.ssh import SshProblem
from directory import jea

DOMAIN = "S-1-5-21-11-22-33"
READ, UNLOCK = "CONGTY\\svc-eve-adread", "CONGTY\\svc-eve-adunlock"
PASSWORDS = {READ: "Mật-khẩu-Đọc-7", UNLOCK: "Mật-khẩu-Mở-8"}
SETTINGS = {
    "port": 5986,
    "mark": "ab" * 32,
    "read_point": "EveADRead",
    "read_user": READ,
    "unlock_point": "EveADUnlock",
    "unlock_user": UNLOCK,
}


def person(login, **more):
    row = {
        "Name": f"Tên {login}",
        "SamAccountName": login,
        "SID": f"{DOMAIN}-{1100 + len(login)}",
        "LastLogonDate": datetime.fromisoformat("2026-12-20T08:00:00+07:00"),
        "whenCreated": datetime.fromisoformat("2025-01-01T08:00:00+07:00"),
        "adminCount": None,
        "PasswordNeverExpires": False,
        "Enabled": True,
        "LockedOut": False,
    }
    return row | more


class FakeDc:
    def __init__(self, case):
        self.users = {
            row["SamAccountName"]: row
            for row in (
                person("svc-eve-adread"),
                person("nguyen.van.a", LockedOut=True),
                person("sep", adminCount=1, LockedOut=True),
                person("Administrator", SID=f"{DOMAIN}-500", LockedOut=True),
            )
        }
        self.groups = {f"{DOMAIN}-512": ["Administrator", "sep"]}
        self.of_person = [f"{DOMAIN}-513"]
        self.of_session = ["S-1-5-32-580"]
        self.open_points = {"EveADRead": READ, "EveADUnlock": UNLOCK}
        self.sync, self.sync_error = [], ""
        self.calls, self.logins, self.is_loose = [], [], False
        case.enterContext(mock.patch.object(jea, "Windows", self.windows))
        case.enterContext(mock.patch.object(jea, "PowerShell", FakeShell))

    def windows(self, login, point=DEFAULT_CONFIGURATION_NAME):
        self.logins.append((login.address, login.mark, login.username, point))
        if login.password != PASSWORDS.get(login.username):
            raise SshProblem(jea.REFUSED)
        if self.open_points.get(point) != login.username:
            raise SshProblem("WinRM từ chối (access denied)")
        return SimpleNamespace(pool=(self, point), invoke=FakeShell.invoke, close=lambda: None)

    def answer(self, point, name, given):
        self.calls.append((point, name, given))
        work = {
            "Get-EveSession": self._session,
            "Get-ADUser": self._user,
            "Get-ADGroupMember": self._members,
            "Get-ADDomainController": lambda **_: [
                {"Name": "DC01", "Site": "HN", "OperatingSystem": "Windows Server 2022"}
            ],
            "Get-ADReplicationPartnerMetadata": self._replication,
        }
        if point == "EveADUnlock":
            work = {k: work[k] for k in ("Get-EveSession", "Get-ADUser")}
            work["Unlock-EveADUser"] = self._unlock
        if self.is_loose:
            work["Get-Process"] = lambda **_: []
        if name not in work:
            raise LookupError(f"{name} is not recognized", "CommandNotFoundException")
        return work[name](**given)

    def _session(self):
        rows = ["may = DC01.congty.local", "nguoi = x", f"mien = {DOMAIN}"]
        rows += [f"nhom-phien = {sid}" for sid in self.of_session]
        return rows + [f"nhom-nguoi = {sid}" for sid in self.of_person]

    def _user(self, Server, Identity=None, Filter=None, Properties=()):  # noqa: N803
        if Filter:
            return [row for row in self.users.values() if row["Enabled"]]
        if Identity not in self.users:
            raise LookupError("Cannot find an object", "ADIdentityNotFoundException")
        return [self.users[Identity]]

    def _members(self, Identity, Recursive, Server):  # noqa: N803
        if Identity not in self.groups and Identity.startswith("S-1-5-21-"):
            raise LookupError("Cannot find an object", "ADIdentityNotFoundException")
        return [
            {"name": f"Tên {n}", "SamAccountName": n, "objectClass": "user"}
            for n in self.groups.get(Identity, [])
        ]

    def _replication(self, Target, Partition=""):  # noqa: N803
        if self.sync_error:
            raise LookupError(self.sync_error, "Denied")
        return self.sync

    def _unlock(self, Identity):  # noqa: N803
        row = self.users.get(Identity)
        if row is None or row["adminCount"] == 1:
            raise LookupError("Từ chối tài khoản quản trị", "Denied")
        row["LockedOut"] = False
        return []


class FakeShell:
    """Phần của pypsrp mà jea.Jea dùng tới."""

    def __init__(self, pool):
        self.pool, self.name, self.given = pool, "", {}
        self.state, self.had_errors = PSInvocationState.COMPLETED, False
        self.streams = SimpleNamespace(error=[])

    def add_cmdlet(self, name):
        self.name = name

    def add_parameter(self, key, value=True):
        self.given[key] = value

    def invoke(self):
        dc, point = self.pool
        try:
            rows = dc.answer(point, self.name, self.given)
        except LookupError as error:
            text, code = error.args
            self.had_errors = True
            self.streams.error.append(FakeError(text, code))
            return []
        return [
            SimpleNamespace(adapted_properties=row, extended_properties={})
            if isinstance(row, dict)
            else row
            for row in rows
        ]


class FakeError:
    def __init__(self, text, code):
        self.text, self.fq_error = text, code

    def __str__(self):
        return self.text
