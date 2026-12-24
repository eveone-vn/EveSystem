"""Nối SSH tới thiết bị: kiểm tra khoá máy chủ trước, đăng nhập sau.

Mọi chỗ cần SSH đều đi qua đây: phiên trong trình duyệt, đọc cấu hình, bảng ARP.
Hàm trong file này chạy đồng bộ, phiên trong trình duyệt gọi từ một luồng riêng.
"""

import io
import logging
import socket
from hashlib import sha1

import paramiko
from cryptography.hazmat.primitives import hashes
from paramiko.kex_group14 import KexGroup14SHA256

# paramiko ghi cả lỗi của từng lần dò, có tên đăng nhập, IP. Đã có nhật ký riêng nên tắt.
logging.getLogger("paramiko").setLevel(logging.CRITICAL + 1)

CONNECT = 10
HANDSHAKE = 20
LOGIN = 30
KEEP_ALIVE = 30


class SshProblem(Exception):
    """Nội dung hiện thẳng cho người dùng, không có mật khẩu."""


class LoginRefused(SshProblem):
    pass


class HostKeyChanged(SshProblem):
    def __init__(self, fingerprint):
        super().__init__("Khoá máy chủ SSH đã đổi so với lần xác nhận trước")
        self.fingerprint = fingerprint


class _OldKex(KexGroup14SHA256):
    name = "diffie-hellman-group14-sha1"
    hash_algo = sha1


class _OldRsa(paramiko.RSAKey):
    HASHES = {**paramiko.RSAKey.HASHES, "ssh-rsa": hashes.SHA1}


class OldTransport(paramiko.Transport):
    """Cho switch, router đời cũ chỉ có SHA-1. Chỉ dùng khi tài khoản thiết bị bật rõ ràng."""

    _kex_info = {**paramiko.Transport._kex_info, _OldKex.name: _OldKex}
    _key_info = {**paramiko.Transport._key_info, "ssh-rsa": _OldRsa}
    _preferred_kex = (*paramiko.Transport._preferred_kex, _OldKex.name)
    _preferred_keys = (*paramiko.Transport._preferred_keys, "ssh-rsa")


def _put_first(names, kind):
    """Thiết bị có nhiều khoá thì xin đúng loại đã xác nhận, nếu không sẽ báo nhầm là khoá đổi."""
    mine = [n for n in names if n.startswith("rsa-") or n == "ssh-rsa"] if "rsa" in kind else [kind]
    return [n for n in names if n in mine] + [n for n in names if n not in mine]


def reach(address, port, known=None, old_crypto=False):
    """Nối tới thiết bị, chưa gửi tên, mật khẩu. known: (loại khoá, dấu vân tay) đã xác nhận.

    Trả về transport. Chưa có known thì người gọi phải cho người dùng xem fingerprint(transport)
    rồi mới được gọi login().
    """
    try:
        link = socket.create_connection((address, port), timeout=CONNECT)
    except TimeoutError:
        raise SshProblem(f"Thiết bị không trả lời ở cổng {port} sau {CONNECT} giây") from None
    except ConnectionRefusedError:
        raise SshProblem(f"Thiết bị từ chối cổng {port}. Kiểm tra SSH đã bật chưa") from None
    except OSError:
        raise SshProblem("Không có đường mạng tới thiết bị") from None
    transport = (OldTransport if old_crypto else paramiko.Transport)(link)
    try:
        if known:
            options = transport.get_security_options()
            options.key_types = _put_first(options.key_types, known[0])
        transport.start_client(timeout=HANDSHAKE)
    except paramiko.ssh_exception.IncompatiblePeer:
        transport.close()
        raise SshProblem(
            "Thiết bị chỉ có thuật toán mã hoá cũ. Nâng firmware, "
            "hoặc bật Cho phép thuật toán cũ ở tài khoản thiết bị"
            if not old_crypto
            else "Không có thuật toán mã hoá chung với thiết bị"
        ) from None
    except (paramiko.SSHException, EOFError, OSError):
        transport.close()
        raise SshProblem(f"Cổng {port} trả lời nhưng không bắt tay SSH được") from None
    transport.set_keepalive(KEEP_ALIVE)
    if known and fingerprint(transport) != tuple(known):
        found = fingerprint(transport)
        transport.close()
        raise HostKeyChanged(found[1])
    return transport


def fingerprint(transport):
    """(loại khoá, dấu vân tay) viết đúng kiểu ssh-keygen -l để so được với thiết bị."""
    key = transport.get_remote_server_key()
    return key.get_name(), key.fingerprint


def read_key(text):
    for kind in (paramiko.Ed25519Key, paramiko.ECDSAKey, paramiko.RSAKey):
        try:
            return kind.from_private_key(io.StringIO(text))
        except (paramiko.SSHException, ValueError):
            continue
    raise SshProblem("Không đọc được khoá SSH trong kho, dán lại khoá")


def login(transport, username, *, password=None, key=None):
    transport.auth_timeout = LOGIN
    try:
        if key is not None:
            left = transport.auth_publickey(username, read_key(key))
        else:
            left = transport.auth_password(username, password)
    except paramiko.BadAuthenticationType:
        raise LoginRefused("Thiết bị không cho đăng nhập bằng cách này") from None
    except paramiko.AuthenticationException:
        raise LoginRefused("Thiết bị không nhận tên đăng nhập hoặc mật khẩu") from None
    except (paramiko.SSHException, EOFError, OSError):
        raise SshProblem("Thiết bị ngắt kết nối lúc đăng nhập") from None
    if left:
        raise LoginRefused("Thiết bị đòi thêm một bước xác minh, EveSystem chưa hỗ trợ")


def open_shell(transport, columns, rows):
    try:
        shell = transport.open_session(timeout=CONNECT)
        shell.get_pty("xterm-256color", columns, rows)
        shell.invoke_shell()
    except (paramiko.SSHException, EOFError, OSError):
        raise SshProblem("Thiết bị nhận đăng nhập nhưng không mở dòng lệnh") from None
    return shell
