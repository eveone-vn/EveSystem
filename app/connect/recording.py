"""Bản ghi phiên: mỗi phiên một file mã hoá, khoá mã hoá nằm trong kho OpenBao.

Chỉ ghi những gì thiết bị in ra màn hình, không ghi phím bấm. Nhờ vậy mật khẩu gõ vào lúc
thiết bị không hiện chữ thì không nằm trong bản ghi.

File gồm nhiều khung nối nhau: 4 byte độ dài, 12 byte nonce, phần đã mã hoá. Số thứ tự khung được
buộc vào phần mã hoá, vì vậy cắt bớt, đổi chỗ khung giữa file đều bị phát hiện.
"""

import os
import struct
import time
from base64 import b64decode
from functools import cache
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings

from vault.client import SecretLost, vault

KEY_PATH = "he-thong/khoa-file"  # kho-cau-hinh tạo, xem app/vault/setup.py
KEEP_DAYS = 90
# Lệnh in chữ liên tục, ví dụ theo dõi gói tin, không được làm đầy ổ đĩa của VM.
MAX_FILE = 64 * 1024 * 1024
NONCE = 12
MAX_FRAME = 1024 * 1024
# Loại khung, viết ở byte đầu tiên trước khi mã hoá.
OUTPUT, SIZE, END = b"o", b"s", b"e"


class RecordingBroken(Exception):
    """File bị sửa, bị cắt hoặc không đúng khoá."""


@cache
def _cipher():
    text = vault().get(KEY_PATH)
    if text is None:
        raise SecretLost
    return AESGCM(b64decode(text))


def folder():
    return Path(settings.RECORDING_ROOT)


def path_of(session):
    return folder() / f"{session.asked_at:%Y-%m}" / f"{session.pk}.ghi"


def _label(session_id, number):
    return f"{session_id}:{number}".encode()


class Writer:
    """Gom chữ rồi ghi từng khung. Người gọi phải gọi flush() đều đặn, close() khi xong."""

    FULL = 32 * 1024

    def __init__(self, session, columns, rows):
        self.id, self.cipher = session.pk, _cipher()
        path = path_of(session)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.file = path.open("xb")
        self.number, self.waiting, self.started = 0, bytearray(), time.monotonic()
        self.resize(columns, rows)

    def _frame(self, kind, data=b""):
        stamp = struct.pack(">I", int(time.monotonic() - self.started))
        nonce = os.urandom(NONCE)
        sealed = self.cipher.encrypt(nonce, kind + stamp + data, _label(self.id, self.number))
        self.file.write(struct.pack(">I", len(sealed)) + nonce + sealed)
        self.file.flush()
        self.number += 1

    @property
    def is_full(self):
        return self.file.tell() >= MAX_FILE

    def write(self, data):
        self.waiting += data
        if len(self.waiting) >= self.FULL:
            self.flush()

    def flush(self):
        if self.waiting:
            data, self.waiting = bytes(self.waiting), bytearray()
            self._frame(OUTPUT, data)

    def resize(self, columns, rows):
        self.flush()
        self._frame(SIZE, struct.pack(">HH", columns, rows))

    def close(self):
        if not self.file.closed:
            try:
                self.flush()
                self._frame(END)
            finally:
                self.file.close()


def read(session):
    """Trả về từng khung (loại, giây, dữ liệu). Không có khung END nghĩa là bản ghi bị cụt."""
    cipher, number = _cipher(), 0
    with path_of(session).open("rb") as file:
        while head := file.read(4):
            size = struct.unpack(">I", head)[0] if len(head) == 4 else 0
            if not 0 < size <= MAX_FRAME:
                raise RecordingBroken
            nonce, sealed = file.read(NONCE), file.read(size)
            try:
                data = cipher.decrypt(nonce, sealed, _label(session.pk, number))
            except (InvalidTag, ValueError):
                # Mất điện giữa lúc ghi thì khung cuối bị cụt, phần trước vẫn đọc được.
                if len(sealed) < size:
                    return
                raise RecordingBroken from None
            kind, second = data[:1], struct.unpack(">I", data[1:5])[0]
            number += 1
            yield kind, second, data[5:]


def remove(session):
    path_of(session).unlink(missing_ok=True)
