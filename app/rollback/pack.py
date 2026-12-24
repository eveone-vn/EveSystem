"""Những thứ cong trao cho bộ chạy lệnh qua ngăn riêng của phiếu cấp quyền.

Bộ chạy lệnh không đọc được khoá mở file cấu hình. Nó chỉ cần biết thiết bị đã về đúng bản cũ
chưa, nên nhận mã băm có khoá dùng một lần. File .backup thì mã hoá lại bằng khoá dùng một lần.
"""

import hashlib
import hmac
import os
import time
from base64 import b64decode, b64encode
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings

from configs.devices import comparable

KEY, GOAL, NOW, COMMANDS = "dua-ve/khoa", "dua-ve/dich", "dua-ve/hien-tai", "dua-ve/lenh"
FILE_PASSWORD = "dua-ve/mat-khau-file"  # noqa: S105 (tên mục, không phải mật khẩu)
NONCE = 12
OLD = 3600


def new_key():
    return b64encode(os.urandom(32)).decode()


def mark(key, platform, text):
    data = comparable(platform, text).encode()
    return hmac.new(b64decode(key), data, hashlib.sha256).hexdigest()


def path_of(row):
    return Path(settings.RESTORE_ROOT) / f"{row.pk}.tam"


def put_file(row, key, data):
    """cong gọi. File của các lần trước đã mất khoá, dọn luôn."""
    root = Path(settings.RESTORE_ROOT)
    for old in root.glob("*.tam"):
        if time.time() - old.stat().st_mtime > OLD:
            old.unlink(missing_ok=True)
    nonce = os.urandom(NONCE)
    sealed = AESGCM(b64decode(key)).encrypt(nonce, data, str(row.pk).encode())
    path_of(row).write_bytes(nonce + sealed)


def get_file(row, key):
    """None khi file mất, bị sửa hoặc sai khoá."""
    try:
        raw = path_of(row).read_bytes()
        return AESGCM(b64decode(key)).decrypt(raw[:NONCE], raw[NONCE:], str(row.pk).encode())
    except (OSError, InvalidTag, ValueError):
        return None
