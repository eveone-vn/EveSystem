"""File cấu hình: nén rồi mã hoá, mỗi bản một file, nằm ngoài cơ sở dữ liệu."""

import hmac
import os
import zlib
from pathlib import Path

from cryptography.exceptions import InvalidTag
from django.conf import settings

from vault import filekey

NONCE = 12
# Cấu hình dạng chữ, file khôi phục nguyên thiết bị.
TEXT, RESTORE = "ch", "kp"


class FileBroken(Exception):
    """File bị sửa, bị mất hoặc không đúng khoá."""


def path_of(copy, kind=TEXT):
    return Path(settings.CONFIG_ROOT) / str(copy.device_id) / f"{copy.pk}.{kind}"


def _label(copy, kind):
    """Gắn mã của bản vào phần mã hoá để không tráo được file này sang bản khác, loại khác."""
    return (str(copy.pk) if kind == TEXT else f"{copy.pk}.{kind}").encode()


def write(copy, data, kind=TEXT):
    path, nonce = path_of(copy, kind), os.urandom(NONCE)
    sealed = filekey.cipher().encrypt(nonce, zlib.compress(data, 6), _label(copy, kind))
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_suffix(".tam")
    with draft.open("wb") as file:
        file.write(nonce + sealed)
        file.flush()
        os.fsync(file.fileno())
    draft.replace(path)


def read(copy, kind=TEXT):
    try:
        data = path_of(copy, kind).read_bytes()
        plain = filekey.cipher().decrypt(data[:NONCE], data[NONCE:], _label(copy, kind))
        return zlib.decompress(plain)
    except (OSError, InvalidTag, ValueError, zlib.error):
        raise FileBroken from None


def digest(data):
    """Băm kèm khoá: người chỉ có cơ sở dữ liệu không dò được mật khẩu từ mã băm."""
    return hmac.digest(filekey.key(), data, "sha256").hex()


def write_restore(copy, data, password):
    """File khôi phục. Mật khẩu mở file nằm chung trong phần mã hoá, cơ sở dữ liệu không có."""
    write(copy, password.encode() + b"\n" + data, RESTORE)


def read_restore(copy):
    """(nội dung, mật khẩu mở file)."""
    password, _, data = read(copy, RESTORE).partition(b"\n")
    return data, password.decode()


def remove(copy):
    for kind in (TEXT, RESTORE):
        path_of(copy, kind).unlink(missing_ok=True)
