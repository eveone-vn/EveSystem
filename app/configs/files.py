"""File cấu hình: nén rồi mã hoá, mỗi bản một file, nằm ngoài cơ sở dữ liệu."""

import hmac
import os
import zlib
from pathlib import Path

from cryptography.exceptions import InvalidTag
from django.conf import settings

from vault import filekey

NONCE = 12


class FileBroken(Exception):
    """File bị sửa, bị mất hoặc không đúng khoá."""


def path_of(copy):
    return Path(settings.CONFIG_ROOT) / str(copy.device_id) / f"{copy.pk}.ch"


def write(copy, data):
    path, nonce = path_of(copy), os.urandom(NONCE)
    sealed = filekey.cipher().encrypt(nonce, zlib.compress(data, 6), str(copy.pk).encode())
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_suffix(".tam")
    with draft.open("wb") as file:
        file.write(nonce + sealed)
        file.flush()
        os.fsync(file.fileno())
    draft.replace(path)


def read(copy):
    try:
        data = path_of(copy).read_bytes()
        plain = filekey.cipher().decrypt(data[:NONCE], data[NONCE:], str(copy.pk).encode())
        return zlib.decompress(plain)
    except (OSError, InvalidTag, ValueError, zlib.error):
        raise FileBroken from None


def digest(data):
    """Băm kèm khoá: người chỉ có cơ sở dữ liệu không dò được mật khẩu từ mã băm."""
    return hmac.digest(filekey.key(), data, "sha256").hex()


def remove(copy):
    path_of(copy).unlink(missing_ok=True)
