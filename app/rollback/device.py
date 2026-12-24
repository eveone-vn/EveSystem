"""Việc hoàn tác, khôi phục trên từng loại thiết bị. Đã thử trên MikroTik CHR 7.24.8."""

import re
import secrets
from dataclasses import dataclass
from datetime import datetime

import paramiko

from configs import devices, restore
from connect import ssh
from runs.device import PROBLEMS, ScreenLink

UNDO, REDO = "/undo", "/redo"
HISTORY = (
    ":foreach i in=[/system history find] do={:local h [/system history get $i]; "
    ':put ("EVE|" . ($h->"time") . "|" . ($h->"by") . "|" . ($h->"undoable") . "|" . '
    '($h->"action"))}; :put ("EVE-GIO|" . [/system clock get date] . " " . '
    "[/system clock get time])"
)
TIMES = ("%Y-%m-%d %H:%M:%S", "%b/%d/%Y %H:%M:%S")
__all__ = ["PROBLEMS", "Mikrotik", "ScreenLink", "Step"]


@dataclass
class Step:
    """Một việc trong lịch sử của RouterOS, việc mới nhất đứng đầu."""

    # Cách lúc hỏi bao nhiêu giây, None là không đọc được giờ.
    age: float | None
    by: str
    action: str
    can_undo: bool


def _moment(text):
    for style in TIMES:
        try:
            return datetime.strptime(text.strip(), style)
        except ValueError:
            continue
    return None


def parse_history(text):
    """[Step]. Bỏ các việc đã hoàn tác rồi, RouterOS vẫn giữ để làm lại."""
    rows = [line.split("|", 4) for line in text.splitlines() if line.startswith("EVE|")]
    clock = re.search(r"(?m)^EVE-GIO\|(.+)$", text)
    now = clock and _moment(clock[1])
    if now is None:
        raise ssh.SshProblem("Không đọc được lịch sử của thiết bị")
    steps, is_top = [], True
    for _, at, by, undoable, action in (row for row in rows if len(row) == 5):
        if is_top and undoable != "true":
            continue
        is_top = False
        moment = _moment(at)
        age = (now - moment).total_seconds() if moment else None
        steps.append(Step(age, by, action.strip(), undoable == "true"))
    return steps


class Mikrotik:
    def __init__(self, target):
        self.target, self.transport = target, devices.open_link(target)

    def run(self, command):
        text, _ = devices.run_command(self.transport, command)
        return text.strip()

    def text(self):
        return devices.mikrotik_config(self.transport)

    def history(self):
        return parse_history(self.run(HISTORY))

    def facts(self):
        return restore.mikrotik_facts(self.transport)

    def uptime(self):
        """Giây từ lúc khởi động, để biết thiết bị đã khởi động lại hay chưa."""
        found = self.run(":put [:tonum [/system resource get uptime]]")
        return int(found) if found.isdigit() else None

    def upload(self, data):
        """Đặt file tên ngẫu nhiên lên thiết bị. Trả về tên, chưa có đuôi."""
        name = f"eve-{secrets.token_hex(4)}"
        try:
            sftp = paramiko.SFTPClient.from_transport(self.transport)
            sftp.get_channel().settimeout(devices.READ_SECONDS)
            with sftp.open(f"{name}.backup", "wb") as file:
                file.set_pipelined(True)
                file.write(data)
            size = sftp.stat(f"{name}.backup").st_size
            sftp.close()
        except (paramiko.SSHException, OSError, EOFError):
            raise ssh.SshProblem("Không chép được file .backup lên thiết bị") from None
        if size != len(data):
            raise ssh.SshProblem("File .backup chép lên thiết bị bị thiếu")
        return name

    def load(self, name, password):
        """Nạp file, thiết bị khởi động lại ngay nên có thể mất kết nối. Trả về câu trả lời."""
        try:
            return self.run(f'/system backup load name={name}.backup password="{password}"')
        except PROBLEMS:
            return ""

    def remove(self, name):
        self.run(f'/file remove [find name="{name}.backup"]')

    def close(self):
        self.transport.close()
