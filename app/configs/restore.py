"""Lấy file khôi phục nguyên thiết bị: .backup của MikroTik, file cấu hình đầy đủ của FortiGate.

Cisco, Aruba, Ruijie dùng chính bản running-config đã đọc nên không cần file riêng.
"""

import re
import secrets
import time
from dataclasses import dataclass

import paramiko

from connect import ssh

from .devices import MAX_SIZE, READ_SECONDS, REFUSED, Platform, open_link, run_command

# Loại thiết bị có file khôi phục riêng, đuôi file.
KINDS = {Platform.MIKROTIK: "backup", Platform.FORTIGATE: "conf"}
WAIT = 60
# File .backup có mật khẩu kiểu AES mở đầu bằng dấu này, 4 byte sau là độ dài của cả file.
ROS_MARK = b"\xef\xa8\x91\x73"
FORTI_HEAD = re.compile(
    rb"#config-version=(?P<model>[A-Z0-9_]+)-(?P<firmware>\d+\.\d+\.\d+)[^:\r\n]*:"
)


@dataclass
class Facts:
    """Thiết bị nào, bản phần mềm nào. Sai một trong hai thì không nạp lại được file."""

    model: str = ""
    firmware: str = ""
    serial: str = ""


@dataclass
class File:
    data: bytes
    facts: Facts
    password: str = ""


def _value(text, name):
    match = re.search(rf"(?m)^\s*{name}: *(.+?)\s*$", text)
    return match[1][:80] if match else ""


def mikrotik_facts(transport):
    resource, _ = run_command(transport, "/system resource print")
    board, _ = run_command(transport, "/system routerboard print")
    serial = _value(board, "serial-number")
    if not serial:  # máy ảo CHR
        license_text, _ = run_command(transport, "/system license print")
        serial = _value(license_text, "system-id") or _value(license_text, "software-id")
    firmware = _value(resource, "version").split(" ")[0]
    return Facts(_value(board, "model") or _value(resource, "board-name"), firmware, serial)


def _mikrotik(transport):
    """Tạo file có mật khẩu ngẫu nhiên trên thiết bị, tải về rồi xoá khỏi thiết bị."""
    facts = mikrotik_facts(transport)
    name, password = f"eve-{secrets.token_hex(4)}", secrets.token_urlsafe(18)
    command = f'/system backup save name={name} password="{password}" encryption=aes-sha256'
    text, _ = run_command(transport, command)
    if REFUSED.search(text) or "saved" not in text.lower():
        raise ssh.SshProblem("Tài khoản không đủ quyền tạo file .backup")
    sftp = None
    try:
        sftp = paramiko.SFTPClient.from_transport(transport)
        sftp.get_channel().settimeout(READ_SECONDS)
        with sftp.open(f"{name}.backup", "rb") as file:
            data = file.read(MAX_SIZE + 1)
    except (paramiko.SSHException, OSError, EOFError):
        raise ssh.SshProblem("Tạo được file .backup nhưng không tải về được") from None
    finally:
        # Lỗi giữa chừng cũng không để lại file trên thiết bị.
        try:
            run_command(transport, f'/file remove [find name="{name}.backup"]')
        finally:
            if sftp:
                sftp.close()
    if not data.startswith(ROS_MARK) or int.from_bytes(data[4:8], "little") != len(data):
        raise ssh.SshProblem("File .backup tải về không đầy đủ")
    return File(data, facts, password)


def _receive(channel, count):
    data = bytearray()
    while len(data) < count:
        if not (part := channel.recv(min(65536, count - len(data)))):
            raise EOFError
        data += part
    return bytes(data)


def scp_read(transport, name):
    """Tải một file bằng giao thức SCP cũ, FortiGate chỉ có cách này."""
    channel = transport.open_session(timeout=ssh.CONNECT)
    channel.settimeout(READ_SECONDS)
    try:
        channel.exec_command(f"scp -f {name}")
        channel.sendall(b"\0")
        line, until = b"", time.monotonic() + WAIT
        while not line.endswith(b"\n"):
            if len(line) > 1000 or time.monotonic() > until:
                raise ssh.SshProblem("Thiết bị không trả lời đúng khi tải file")
            line += _receive(channel, 1)
        match = re.fullmatch(rb"C\d{4} (\d{1,10}) [^\n]{1,200}\n", line)
        if match is None:
            raise ssh.SshProblem("Thiết bị từ chối SCP. Bật admin-scp, dùng tài khoản super_admin")
        size = int(match[1])
        if size > MAX_SIZE:
            raise ssh.SshProblem("File quá lớn, EveSystem dừng tải")
        channel.sendall(b"\0")
        data = _receive(channel, size)
        if _receive(channel, 1) != b"\0":
            raise ssh.SshProblem("Thiết bị báo lỗi khi gửi file")
        channel.sendall(b"\0")
        return data
    finally:
        channel.close()


def _fortigate(transport):
    try:
        data = scp_read(transport, "sys_config")
    except (paramiko.SSHException, OSError, EOFError):
        raise ssh.SshProblem(
            "Thiết bị từ chối SCP. Bật admin-scp, dùng tài khoản super_admin"
        ) from None
    head = FORTI_HEAD.match(data)
    # File đầy đủ kết thúc bằng end của mục cuối, thiếu là tải chưa hết.
    if head is None or not data.rstrip().endswith(b"end"):
        raise ssh.SshProblem("File cấu hình FortiGate tải về không đầy đủ")
    status, _ = run_command(transport, "get system status")
    serial = re.search(r"(?m)^Serial-Number: *(\S+)", status)
    facts = Facts(head["model"].decode(), head["firmware"].decode(), serial[1] if serial else "")
    return File(data, facts)


def fetch(target):
    """Mở kết nối riêng để phần này có lỗi thì bản cấu hình đã đọc vẫn còn nguyên."""
    transport = open_link(target)
    try:
        return {Platform.MIKROTIK: _mikrotik, Platform.FORTIGATE: _fortigate}[target.platform](
            transport
        )
    except ssh.SshProblem:
        raise
    except (paramiko.SSHException, OSError, EOFError, ValueError) as error:
        raise ssh.SshProblem(f"Chưa lấy được file khôi phục ({type(error).__name__})") from None
    finally:
        transport.close()
