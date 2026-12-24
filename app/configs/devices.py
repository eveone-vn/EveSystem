"""Đọc cấu hình, bảng ARP của từng loại thiết bị. Chỉ gửi lệnh đọc, không đổi gì trên thiết bị.

MikroTik, Linux chạy được từng lệnh qua SSH nên lấy nguyên văn kết quả.
Các hãng còn lại phải gõ vào màn hình dòng lệnh, phần đó giao cho Netmiko.
"""

import ipaddress
import logging
import re
import shlex
import time
from dataclasses import dataclass, field

import paramiko
from netmiko.exceptions import NetmikoBaseException
from netmiko.ssh_dispatcher import CLASS_MAPPER_BASE

from connect import ssh
from connect.models import DeviceAccount

from . import servers

# Netmiko ghi mọi chữ gửi, nhận ở mức DEBUG, trong đó có cả cấu hình.
logging.getLogger("netmiko").setLevel(logging.CRITICAL + 1)

Platform = DeviceAccount.Platform
READ_SECONDS = 180
MAX_SIZE = 32 * 1024 * 1024
ASK_MORE = re.compile(r"-{2,}\s*More\s*-{2,}[^\r\n]{0,60}$", re.IGNORECASE)
# Bấm qua trang xong thì thiết bị xoá chữ More bằng dấu cách hoặc phím lùi.
MORE = re.compile(
    r"[ \t]*-{2,}\s*More\s*-{2,}(?:, next page[^\r\n]{0,60})?[\x08 ]*(?:\r[ \x08]*\r)?",
    re.IGNORECASE,
)
MAC = re.compile(
    r"(?<![0-9A-Za-z:.-])(?:(?:[0-9A-Fa-f]{1,2}[:-]){5}[0-9A-Fa-f]{1,2}"
    r"|(?:[0-9A-Fa-f]{4}[.-]){2}[0-9A-Fa-f]{4}|[0-9A-Fa-f]{6}-[0-9A-Fa-f]{6})(?![0-9A-Za-z:.-])"
)
IP = re.compile(r"(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?![\d.])")


@dataclass
class Target:
    """Mọi thứ cần để nối tới một thiết bị. Lấy sẵn ra khỏi cơ sở dữ liệu để đọc ở luồng khác."""

    name: str
    platform: str
    address: str
    port: int
    username: str
    known: tuple
    old_crypto: bool = False
    # SHA-256 của chứng chỉ, chỉ Windows, ESXi dùng.
    mark: str = ""
    files: list = field(default_factory=list)
    password: str | None = field(default=None, repr=False)
    key: str | None = field(default=None, repr=False)
    enable: str = field(default="", repr=False)


class _Ready(paramiko.SSHClient):
    """Đưa cho Netmiko kết nối đã kiểm tra khoá máy chủ, đã đăng nhập."""

    def __init__(self, transport):
        super().__init__()
        self._transport = transport

    def connect(self, **_):
        pass


class _Fortinet(CLASS_MAPPER_BASE["fortinet"]):
    """Bản gốc của Netmiko sửa config system console để tắt chia trang. Tài khoản chỉ đọc không
    làm được, vả lại đó là sửa thiết bị. Ở đây để nguyên, read_pages tự bấm qua trang."""

    def session_preparation(self):
        text = self._test_channel_read(pattern=f"to accept|{self.prompt_pattern}")
        if "to accept" in text:  # post-login banner
            self.write_channel("a\r")
            self._test_channel_read(pattern=self.prompt_pattern)
        self.set_base_prompt()


def _by_screen(kind):
    return _Fortinet if kind == Platform.FORTIGATE else CLASS_MAPPER_BASE[kind]


def open_link(target):
    transport = ssh.reach(target.address, target.port, target.known, target.old_crypto)
    try:
        ssh.login(transport, target.username, password=target.password, key=target.key)
    except ssh.SshProblem:
        transport.close()
        raise
    return transport


def run_command(transport, command):
    """Chạy một lệnh, trả về chữ in ra, mã kết thúc."""
    channel = transport.open_session(timeout=ssh.CONNECT)
    channel.set_combine_stderr(True)
    channel.settimeout(READ_SECONDS)
    channel.exec_command(command)
    data = bytearray()
    while part := channel.recv(65536):
        data += part
        if len(data) > MAX_SIZE:
            raise ssh.SshProblem("Kết quả quá lớn, EveSystem dừng đọc")
    status = channel.recv_exit_status()
    channel.close()
    return data.decode("utf-8", "replace").replace("\r\n", "\n"), status


def screen(target, transport):
    """Màn hình dòng lệnh đã vào tới dấu nhắc, có enable thì đã bật."""
    base = _by_screen(target.platform)
    client = _Ready(transport)
    link = type("Reader", (base,), {"_build_ssh_client": lambda self: client})(
        device_type=target.platform,
        host=target.address,
        port=target.port,
        username=target.username,
        password=target.password or "",
        secret=target.enable,
        global_delay_factor=1,
    )
    if target.enable and not link.check_enable_mode():
        link.enable()
    return link


def read_pages(link, command):
    """Đọc thẳng từ kênh SSH, bấm phím cách khi thiết bị chia trang.

    Không dùng send_command vì Netmiko đổi ký tự xuống dòng theo từng gói nhận được, gói bị cắt giữa
    hai ký tự xuống dòng thì sinh thêm dòng trống, so sánh ra khác nhau dù cấu hình không đổi.
    """
    link.clear_buffer()
    channel, text, asked = link.remote_conn, "", 0
    channel.settimeout(1)
    channel.sendall(link.normalize_cmd(command).encode())
    prompt = re.compile(rf"(?:^|[\r\n]){re.escape(link.base_prompt)}[^\r\n]{{0,40}}[#>$] *$")
    data, until = bytearray(), time.monotonic() + READ_SECONDS
    while True:
        try:
            part = channel.recv(65536)
        except TimeoutError:
            if time.monotonic() > until:
                raise ssh.SshProblem("Thiết bị trả lời quá chậm, chưa đọc hết") from None
            continue
        if not part:
            raise EOFError
        data += part
        if len(data) > MAX_SIZE:
            raise ssh.SshProblem("Kết quả quá lớn, EveSystem dừng đọc")
        tail = _plain(link, data[-600:])
        if ASK_MORE.search(tail):
            # Chữ More có thể tới làm hai gói, mỗi lần hiện chỉ bấm một cái.
            if (count := len(MORE.findall(_plain(link, data)))) > asked:
                asked = count
                channel.sendall(b" ")
        elif prompt.search(tail) and command in _plain(link, data[: len(command) + 600]):
            break
    text = MORE.sub("", _plain(link, data)).replace("\r\n", "\n").replace("\r", "")
    text = text[text.find(command) + len(command) :].lstrip("\n")
    return text[: text.rfind("\n") + 1]


def _plain(link, data):
    text = bytes(data).decode("utf-8", "replace")
    return link.strip_ansi_escape_codes(text) if link.ansi_escape_codes else text


COMMANDS = {
    Platform.FORTIGATE: ("show", "get system arp"),
    Platform.CISCO_IOS: ("show running-config", "show ip arp"),
    Platform.CISCO_SB: ("show running-config", "show arp"),
    Platform.ARUBA_SWITCH: ("show running-config", "show arp"),
    Platform.ARUBA_CX: ("show running-config", "show arp"),
    Platform.RUIJIE: ("show running-config", "show arp"),
}
# Câu trả lời khi tài khoản không đủ quyền hoặc gõ sai lệnh.
REFUSED = re.compile(
    r"(?im)^\s*(?:%\s*)?(?:invalid input|unknown (?:action|command)|command (?:fail|parse error)"
    r"|incomplete command|authorization failed|permission denied|bad command name|expected end of"
    r"|syntax error|not enough permissions|no such command)"
)


def _mikrotik_config(transport):
    text, _ = run_command(transport, "/export show-sensitive")
    if REFUSED.search(text[:500]):  # RouterOS 6 không có show-sensitive, mặc định đã hiện
        text, _ = run_command(transport, "/export")
    return text


# Đọc thêm để kiểm tra bảo mật. Chỉ xem, tài khoản thường cũng chạy được.
SSH_FILES = "/etc/ssh/sshd_config /etc/ssh/sshd_config.d/*.conf"
LINUX_FACTS = r"""
say() { echo "$1 = $2"; }
starts() {
  for name; do [ "$(systemctl is-enabled "$name" 2>/dev/null)" = enabled ] && return; done
  return 1
}
yes_no() { if [ "$1" = 0 ]; then echo co; else echo khong; fi; }
for file in /etc/ssh/sshd_config.d/*.conf; do
  [ -e "$file" ] && [ ! -r "$file" ] && say khong-doc-duoc "$file"
done
grep -qis "^ENABLED=yes" /etc/ufw/ufw.conf; say tuong-lua-ufw "$(yes_no $?)"
starts nftables firewalld; say tuong-lua-khac "$(yes_no $?)"
if [ -x /usr/bin/unattended-upgrade ]; then
  line=$(grep -hs "^ *APT::Periodic::Unattended-Upgrade " /etc/apt/apt.conf.d/* | tail -n 1)
  echo "$line" | grep -q "\"[1-9]"
else
  starts dnf-automatic.timer dnf-automatic-install.timer
fi
say tu-cap-nhat "$(yes_no $?)"
[ "$(timedatectl show -p NTP --value 2>/dev/null)" = yes ] || starts chrony chronyd ntp ntpsec
say dong-bo-gio "$(yes_no $?)"
awk -F: "\$3 == 0 { print \"tai-khoan-uid-0 = \" \$1 }" /etc/passwd
"""


def _linux_config(transport, files):
    parts, done = [], set()

    def add(name, must):
        quoted = "'" + name.replace("'", "'\\''") + "'"
        text, status = run_command(transport, f"cat -- {quoted}")
        if status and must:
            raise ssh.SshProblem(f"Tài khoản không đọc được file {name}")
        if not status:
            parts.append(f"### {name}\n{text.rstrip()}\n")
            done.add(name)

    for path in files:
        # Đường dẫn đã được kiểm tra khi khai báo, chỉ có chữ, số, dấu ngoại lệ là *.
        names, status = run_command(transport, f"ls -1d -- {path}")
        if status:
            raise ssh.SshProblem(f"Không thấy file {path} trên thiết bị")
        for name in names.splitlines():
            add(name, must=True)
    names, _ = run_command(transport, f"ls -1d -- {SSH_FILES} 2>/dev/null")
    for name in names.splitlines():
        if name.startswith("/etc/ssh/") and name not in done:
            add(name, must=False)
    facts, status = run_command(transport, f"sh -c {shlex.quote(LINUX_FACTS)}")
    if not status:
        parts.append(f"### EveSystem\n# Tình trạng lúc đọc, để kiểm tra bảo mật\n{facts.strip()}\n")
    return "\n".join(parts)


def _guard(work):
    """Đổi mọi lỗi của thư viện thành một câu nói được cho người dùng, không kèm nội dung đã đọc."""

    def inner(target, *arguments):
        transport = open_link(target)
        try:
            return work(target, transport, *arguments)
        except ssh.SshProblem:
            raise
        except (
            NetmikoBaseException,
            paramiko.SSHException,
            OSError,
            EOFError,
            ValueError,
        ) as error:
            kind = type(error).__name__
            raise ssh.SshProblem(
                f"Đăng nhập được nhưng không đọc được dòng lệnh ({kind}). "
                "Xem lại loại thiết bị, enable password"
            ) from None
        finally:
            transport.close()

    return inner


def read_config(target):
    if target.platform == Platform.WINDOWS:
        return servers.read_windows(target)
    if target.platform == Platform.ESXI:
        return servers.read_esxi(target)
    return _config_by_ssh(target)


@_guard
def _config_by_ssh(target, transport):
    if target.platform == Platform.MIKROTIK:
        text = _mikrotik_config(transport)
    elif target.platform == Platform.LINUX:
        text = _linux_config(transport, target.files)
    else:
        text = read_pages(screen(target, transport), COMMANDS[target.platform][0])
    if REFUSED.search(text[:500]):
        raise ssh.SshProblem("Tài khoản không đủ quyền xem cấu hình")
    # Cấu hình thật luôn dài hơn thế này. Lưu bản cụt còn tệ hơn báo lỗi.
    if len(text.strip()) < 40:
        raise ssh.SshProblem("Thiết bị trả về cấu hình rỗng")
    return text


@_guard
def read_arp(target, transport):
    if target.platform == Platform.MIKROTIK:
        text, _ = run_command(transport, "/ip/arp/print terse without-paging")
        if REFUSED.search(text[:500]):  # RouterOS 6
            text, _ = run_command(transport, "/ip arp print terse without-paging")
    elif target.platform == Platform.LINUX:
        text, _ = run_command(transport, "ip -4 neigh show")
    else:
        text = read_pages(screen(target, transport), COMMANDS[target.platform][1])
    if REFUSED.search(text[:500]):
        raise ssh.SshProblem("Tài khoản không đủ quyền xem bảng ARP")
    return parse_arp(text)


def parse_arp(text):
    """Mỗi dòng có một IP, một MAC là một máy. Dòng chưa có MAC là máy không trả lời, bỏ qua."""
    found = {}
    for line in text.splitlines():
        address, mac = IP.search(line), MAC.search(line)
        if not (address and mac):
            continue
        try:
            number = ipaddress.IPv4Address(address[0])
        except ValueError:
            continue
        plain = mac_text(mac[0])
        if plain == "00:00:00:00:00:00" or int(plain[:2], 16) & 1:
            continue  # chưa hỏi được, hoặc địa chỉ broadcast, multicast
        found[str(number)] = plain
    return found


def mac_text(text):
    """Đưa mọi kiểu viết về AA:BB:CC:DD:EE:FF."""
    if ":" in text or text.count("-") == 5:
        parts = [part.zfill(2) for part in re.split("[:-]", text)]
    else:
        plain = re.sub("[.-]", "", text)
        parts = [plain[i : i + 2] for i in range(0, 12, 2)]
    return ":".join(parts).upper()


# Dòng đổi mỗi lần đọc dù không ai sửa gì.
NOISE = {
    # Kho khoá mặc định do RouterOS tự thêm một lúc sau khi khởi động, không phải ai sửa.
    Platform.MIKROTIK: re.compile(
        r"(?m)\A#[^\n]* by RouterOS [^\n]*\n"
        r"|^/system keymat-provider\n(?:add [^\n]*\bname=default\b[^\n]*\n)(?=/|#|\Z)"
    ),
    Platform.FORTIGATE: re.compile(r"(?m)^#(?:conf_file_ver|buildno|config-version)=[^\n]*\n"),
    Platform.CISCO_IOS: re.compile(
        r"(?m)^(?:Building configuration|Current configuration *:|! Last configuration change"
        r"|! NVRAM config last updated|ntp clock-period|! No configuration change)[^\n]*\n"
    ),
    Platform.CISCO_SB: re.compile(r"(?m)^(?:file SSD indicator|@)[^\n]*\n"),
    Platform.RUIJIE: re.compile(
        r"(?m)^(?:Building configuration|Current configuration *:|! Last configuration)[^\n]*\n"
    ),
}
# FortiGate mã hoá lại mỗi lần hiện nên cùng một mật khẩu ra hai chuỗi khác nhau.
FORTI_ENC = re.compile(r"\bENC [A-Za-z0-9+/=]+")


def comparable(platform, text):
    """Bản dùng để so sánh: bỏ dòng thay đổi theo giờ, nối dòng bị ngắt giữa chừng."""
    if platform == Platform.MIKROTIK:
        text = text.replace("\\\n    ", "")
    if platform == Platform.FORTIGATE:
        text = FORTI_ENC.sub("ENC ******", text)
    if noise := NOISE.get(platform):
        text = noise.sub("", text)
    return "\n".join(line.rstrip() for line in text.splitlines()).strip() + "\n"
