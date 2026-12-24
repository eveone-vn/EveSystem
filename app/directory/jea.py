"""Phiên PowerShell giới hạn quyền (JEA) tới Domain Controller, qua WinRM có HTTPS.

Gọi lệnh theo tên, tham số riêng, không ghép thành chuỗi nên không chèn được lệnh khác.
"""

import re
from dataclasses import dataclass

from pypsrp.complex_objects import ComplexObject
from pypsrp.powershell import PowerShell, PSInvocationState

from configs.servers import REFUSED, Windows
from connect.ssh import SshProblem

# Nhóm có quyền quản trị hoặc leo lên quản trị được. Khớp với danh sách trong dc/EveJEA.ps1.
STRONG = {
    "512": "Domain Admins",
    "516": "Domain Controllers",
    "517": "Cert Publishers",
    "518": "Schema Admins",
    "519": "Enterprise Admins",
    "520": "Group Policy Creator Owners",
    "521": "Read-only Domain Controllers",
    "526": "Key Admins",
    "527": "Enterprise Key Admins",
}
STRONG_LOCAL = {
    "S-1-5-32-544": "Administrators",
    "S-1-5-32-548": "Account Operators",
    "S-1-5-32-549": "Server Operators",
    "S-1-5-32-550": "Print Operators",
    "S-1-5-32-551": "Backup Operators",
    "S-1-5-32-552": "Replicator",
}
SESSION = "Get-EveSession"
NO_COMMAND = "CommandNotFoundException"


def strong_group(sid):
    """Tên nhóm quản trị, rỗng nếu không phải."""
    if sid in STRONG_LOCAL:
        return STRONG_LOCAL[sid]
    return STRONG.get(sid.rsplit("-", 1)[-1], "") if sid.startswith("S-1-5-21-") else ""


@dataclass(frozen=True)
class Login:
    address: str
    port: int
    mark: str
    username: str
    password: str
    point: str


class AdProblem(SshProblem):
    """DC từ chối một lệnh. code là mã lỗi của PowerShell, không đổi theo ngôn ngữ của Windows."""

    def __init__(self, text, code=""):
        super().__init__(text)
        self.code = code


def _plain(value):
    if isinstance(value, ComplexObject):
        return str(value)
    if isinstance(value, list | tuple):
        return [_plain(item) for item in value]
    return value


def _row(item):
    """Đối tượng PowerShell thành dict, chữ thì giữ nguyên."""
    if not hasattr(item, "adapted_properties"):
        return _plain(item)
    return {
        name: _plain(value)
        for name, value in (item.adapted_properties | item.extended_properties).items()
    }


class Jea:
    def __init__(self, login):
        self.login = login
        try:
            self.windows = Windows(login, login.point)
        except SshProblem as problem:
            text = str(problem)
            if text.startswith("WinRM từ chối"):
                text = (
                    f"DC không cho {login.username} vào điểm kết nối {login.point}. Kiểm tra tên "
                    "điểm kết nối, nhóm EVE-AD của tài khoản"
                )
            elif text == REFUSED:
                text = f"DC không nhận tên đăng nhập hoặc mật khẩu của {login.username}"
            raise SshProblem(text) from None

    def call(self, name, **parameters):
        """Danh sách kết quả của một lệnh. DC báo lỗi thì raise AdProblem."""
        shell = PowerShell(self.windows.pool)
        shell.add_cmdlet(name)
        for key, value in parameters.items():
            if value is True:
                shell.add_parameter(key)
            else:
                shell.add_parameter(key, value)
        rows = self.windows.invoke(shell)
        if shell.state != PSInvocationState.COMPLETED or shell.had_errors:
            error = shell.streams.error[-1] if shell.streams.error else None
            text = re.sub(r"\s+", " ", str(error or "không rõ lý do"))[:200]
            code = str(getattr(error, "fq_error", "") or "")
            raise AdProblem(f"DC báo lỗi ở lệnh {name}: {text}", code)
        return [_row(row) for row in rows]

    def session(self):
        """Phiên đang chạy trên máy nào, bằng quyền gì. Có quyền quản trị thì không dùng tiếp."""
        try:
            rows = self.call(SESSION)
        except AdProblem as problem:
            if NO_COMMAND in problem.code:
                raise SshProblem(
                    f"Điểm kết nối {self.login.point} không có lệnh {SESSION}, tạo lại bằng script "
                    "tải ở trang này"
                ) from None
            raise
        facts = {"nhom-phien": [], "nhom-nguoi": []}
        for row in rows:
            key, _, value = str(row).partition(" = ")
            if key in ("nhom-phien", "nhom-nguoi"):
                facts[key].append(value.strip())
            else:
                facts[key] = value.strip()
        if not (facts["nhom-phien"] and facts["nhom-nguoi"] and facts.get("may")):
            raise SshProblem("Không đọc được nhóm quyền của phiên nên chưa dùng được tài khoản này")
        for key, whose in (
            ("nhom-nguoi", f"Tài khoản {self.login.username}"),
            ("nhom-phien", f"Phiên {self.login.point}"),
        ):
            if found := sorted({name for sid in facts[key] if (name := strong_group(sid))}):
                raise SshProblem(
                    f"{whose} có quyền quản trị ({', '.join(found)}). EveSystem không dùng tài "
                    "khoản này. Làm lại theo hướng dẫn"
                )
        return facts

    def close(self):
        self.windows.close()
