"""Gửi từng lệnh tới thiết bị. Kiểu kết nối tuỳ hãng, tuỳ lệnh đọc hay thay đổi.

MikroTik chạy lệnh thay đổi trong Safe Mode: đóng kết nối mà chưa gọi keep() thì tự về như cũ.
Các hãng còn lại không có cơ chế này trong EveSystem, muốn quay về thì chạy lệnh hoàn tác.
"""

import re
import time
from dataclasses import dataclass, replace

import paramiko
from netmiko.exceptions import NetmikoBaseException

from configs import devices, servers
from connect import ssh
from directory import jea
from playbooks.content import HAS, HAS_NOT
from playbooks.rules import Platform

COMMAND_SECONDS = 150
# Nhiều hơn mức này thì cắt bớt khi lưu, thiết bị vẫn chạy đủ lệnh.
MAX_TEXT = 60_000


@dataclass(frozen=True)
class Reply:
    text: str
    # Thiết bị không báo lỗi.
    is_ok: bool

    def fits(self, line):
        """Trả lời này có đúng điều kiện đạt của bước không."""
        value, text = re.escape(line["value"]), self.text
        if line["expect"] == HAS:
            # Đúng cả từ: active không khớp inactive, VLAN 1 không khớp VLAN 10.
            return bool(re.search(rf"(?<!\w){value}(?!\w)", text, re.IGNORECASE))
        found = line["expect"] == HAS_NOT and re.search(value, text, re.IGNORECASE)
        return self.is_ok and not found


class ExecLink:
    """Linux, lệnh đọc của MikroTik: mỗi lệnh một kênh riêng, có mã kết thúc."""

    undoes_itself = False

    def __init__(self, target):
        self.target, self.transport = target, devices.open_link(target)

    def send(self, command, is_change):
        text, status = devices.run_command(self.transport, command)
        bad = bool(devices.REFUSED.search(text[:500]) or ROS_BAD.search(text))
        return Reply(text, status == 0 and not (self.is_routeros and bad))

    @property
    def is_routeros(self):
        return self.target.platform == devices.Platform.MIKROTIK

    def keep(self):
        pass

    def close(self):
        self.transport.close()


ROS_BAD = re.compile(
    r"(?im)^\s*(?:failure:|error|no such item|input does not match|ambiguous|invalid value"
    r"|missing value|value of|interrupted|not enough permissions)"
)
ESCAPE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b[=>]|\r")
ROS_PROMPT = re.compile(r"\[[^\[\]\n]{1,130}\] (<SAFE> ?)?(?:> ?)?$")
LICENSE = re.compile(r"software license\? \[Y/n\]: ?$")
CTRL_X = "\x18"


class SafeLink:
    """Lệnh thay đổi của MikroTik, chạy trong Safe Mode."""

    undoes_itself = True

    def __init__(self, target):
        self.target, self.transport = target, None
        # c: không tô màu, t: không dò loại màn hình, 500w: dòng dài không bị ngắt.
        named = replace(target, username=f"{target.username}+ct500w")
        self.transport = devices.open_link(named)
        try:
            self._start()
        except BaseException:
            self.close()
            raise

    def _start(self):
        version, _ = devices.run_command(self.transport, "/system resource print")
        if not re.search(r"(?m)^\s*version: 7\.", version):
            raise ssh.SshProblem("Lệnh thay đổi mới thử với RouterOS 7, thiết bị này bản khác")
        try:
            self.shell = self.transport.open_session(timeout=ssh.CONNECT)
            self.shell.get_pty("dumb", 500, 200)
            self.shell.invoke_shell()
        except (paramiko.SSHException, EOFError, OSError):
            raise ssh.SshProblem("Thiết bị nhận đăng nhập nhưng không mở dòng lệnh") from None
        self._read(is_safe=False)
        self.shell.sendall(CTRL_X)
        self._read(is_safe=True)

    def _read(self, is_safe):
        """Đọc tới dấu nhắc. Dấu nhắc không đúng chế độ đang cần thì dừng, không gửi gì thêm."""
        self.shell.settimeout(1)
        text, answered, until = "", False, time.monotonic() + COMMAND_SECONDS
        while time.monotonic() < until:
            try:
                part = self.shell.recv(65536)
            except TimeoutError:
                continue
            if not part:
                raise EOFError
            text = ESCAPE.sub("", text + part.decode("utf-8", "replace"))
            if len(text) > devices.MAX_SIZE:
                break
            if not answered and LICENSE.search(text):
                # RouterOS hỏi ở lần đăng nhập đầu tiên của mỗi tài khoản.
                answered = True
                self.shell.sendall("n")
            elif (prompt := ROS_PROMPT.search(text)) and bool(prompt[1]) == is_safe:
                return text[: prompt.start()]
            elif re.search(r"(?i)Safe Mode is taken|hijack|\[u/r", text):
                raise ssh.SshProblem("Người khác đang dùng Safe Mode trên thiết bị này")
            elif re.search(r"new password> ?$", text):
                raise ssh.SshProblem("Thiết bị đòi đổi mật khẩu tài khoản này, đổi trước đã")
        raise ssh.SshProblem("Thiết bị không trả lời đúng dấu nhắc trong Safe Mode")

    def send(self, command, is_change):
        self.shell.sendall(command + "\r")
        text = self._read(is_safe=True)
        # Màn hình in lại đúng lệnh vừa gõ rồi mới tới kết quả.
        text = text.split(command, 1)[-1].strip("\n ")
        # Lệnh thay đổi chạy đúng thì RouterOS không in gì.
        bad = bool(text) if is_change else devices.REFUSED.search(text) or ROS_BAD.search(text)
        return Reply(text, not bad)

    def keep(self):
        """Giữ thay đổi. Phải mở được kết nối mới, nếu không thì coi như vừa tự khoá đường vào."""
        devices.open_link(self.target).close()
        self.shell.sendall(CTRL_X)
        self._read(is_safe=False)

    def close(self):
        if self.transport:
            self.transport.close()


class ScreenLink:
    """FortiGate, switch: gõ từng dòng vào màn hình dòng lệnh."""

    undoes_itself = False

    def __init__(self, target):
        self.transport = devices.open_link(target)
        try:
            self.screen = devices.screen(target, self.transport)
        except BaseException:
            self.close()
            raise

    def send(self, command, is_change):
        parts = []
        for line in command.split("\n"):
            text = devices.read_pages(self.screen, line)
            parts.append(text)
            if devices.REFUSED.search(text) or SCREEN_BAD.search(text):
                # Các dòng sau có thể rơi vào nhầm chế độ, dừng ngay.
                return Reply("".join(parts), False)
        return Reply("".join(parts), True)

    def keep(self):
        pass

    def close(self):
        self.transport.close()


SCREEN_BAD = re.compile(r"(?im)^\s*(?:% ?\S|command fail|return code -|ambiguous|error)")


class WindowsLink:
    undoes_itself = False
    transport = None

    def __init__(self, target):
        self.session = servers.Windows(target)

    def send(self, command, is_change):
        rows, is_ok = self.session.run(f"{command} | Out-String -Width 200")
        return Reply("\n".join(rows), is_ok)

    def keep(self):
        pass

    def close(self):
        self.session.close()


class AdLink:
    """Domain Controller, qua điểm kết nối giới hạn quyền."""

    undoes_itself = False
    UNLOCK = "Unlock-EveADUser"

    def __init__(self, login):
        self.jea = jea.Jea(login)
        try:
            self.computer = self.jea.session()["may"]
        except BaseException:
            self.close()
            raise

    def _find(self, name, properties):
        (user,) = self.jea.call(
            "Get-ADUser", Identity=name, Properties=properties, Server=self.computer
        )
        return user

    def send(self, command, is_change):
        """Lệnh đã khớp mẫu trong playbooks.rules: tên lệnh, rồi từng cặp tham số, giá trị."""
        words = command.split()
        given = dict(zip(words[1::2], words[2::2], strict=True))
        name = given["-Identity"]
        try:
            if words[0] == self.UNLOCK:
                user = self._find(name, ["adminCount"])
                # DC cũng tự từ chối, đây là lớp thứ hai.
                if user.get("adminCount") == 1 or str(user.get("SID", ""))[-4:] in ("-500", "-502"):
                    return Reply("Đây là tài khoản quản trị nên EveSystem không gửi lệnh", False)
                self.jea.call(self.UNLOCK, Identity=name)
                return Reply("", True)
            wanted = given["-Properties"].split(",")
            user = self._find(name, wanted)
        except jea.AdProblem as problem:
            return Reply(str(problem), False)
        shown = ["Name", "SamAccountName", *wanted]
        # PowerShell để trống ô chưa có giá trị.
        rows = (f"{key} : {'' if user.get(key) is None else user[key]}" for key in shown)
        return Reply("\n".join(rows), True)

    def keep(self):
        pass

    def close(self):
        self.jea.close()


PROBLEMS = (NetmikoBaseException, paramiko.SSHException, OSError, EOFError, ValueError)


def open_link(platform, target, is_change):
    if platform == Platform.WINDOWS:
        return WindowsLink(target)
    if platform == Platform.AD:
        return AdLink(target)
    if platform == Platform.LINUX:
        return ExecLink(target)
    if platform == Platform.MIKROTIK:
        return SafeLink(target) if is_change else ExecLink(target)
    return ScreenLink(target)
