"""Hỏi một cổng TLS có còn nhận TLS 1.0, 1.1 không.

Script ssl-enum-ciphers của nmap nằm trong nhóm intrusive vì mở hàng chục kết nối. Ở đây chỉ mở
hai kết nối, gửi lời chào rồi ngắt. OpenSSL mới không chịu chào bằng bản cũ nên phải tự viết.
"""

import os
import socket
import struct

OLD = {"TLS 1.0": 0x0301, "TLS 1.1": 0x0302}
# Các bộ mã mà máy chủ cũ hay có: ECDHE, DHE, RSA với AES, 3DES.
CIPHERS = (0xC014, 0xC013, 0xC00A, 0xC009, 0x0039, 0x0033, 0x0035, 0x002F, 0xC012, 0x000A)
WAIT = 5


def _part(value, size=2):
    return len(value).to_bytes(size) + value


def hello(version):
    ciphers = b"".join(struct.pack("!H", code) for code in (*CIPHERS, 0x00FF))
    curves = struct.pack("!3H", 0x001D, 0x0017, 0x0018)
    extensions = struct.pack("!H", 10) + _part(_part(curves))
    extensions += struct.pack("!H", 11) + _part(_part(b"\0", 1))
    body = struct.pack("!H", version) + os.urandom(32) + b"\0"
    body += _part(ciphers) + b"\1\0" + _part(extensions)
    return b"\x16\x03\x01" + _part(b"\1" + _part(body, 3))


def _read(line, size):
    got = b""
    while len(got) < size:
        piece = line.recv(size - len(got))
        if not piece:
            break
        got += piece
    return got


def _takes(address, port, version):
    try:
        with socket.create_connection((address, port), WAIT) as line:
            line.settimeout(WAIT)
            line.sendall(hello(version))
            # Đầu gói 5 byte, loại tin 1 byte, độ dài 3 byte, phiên bản máy chủ chọn 2 byte.
            answer = _read(line, 11)
    except OSError:
        return False
    return (
        len(answer) == 11
        and answer[0] == 0x16
        and answer[5] == 2
        and answer[9:] == struct.pack("!H", version)
    )


def old_versions(address, port):
    return [name for name, version in OLD.items() if _takes(address, port, version)]
