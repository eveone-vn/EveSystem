"""Khoá mã hoá các file nằm ngoài cơ sở dữ liệu: bản ghi phiên, cấu hình thiết bị."""

from base64 import b64decode
from functools import cache

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .client import SecretLost, vault

KEY_PATH = "he-thong/khoa-file"  # kho-cau-hinh tạo, xem app/vault/setup.py


@cache
def key():
    text = vault().get(KEY_PATH)
    if text is None:
        raise SecretLost
    return b64decode(text)


def forget():
    key.cache_clear()


def cipher():
    return AESGCM(key())
