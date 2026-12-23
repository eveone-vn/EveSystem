"""Mã hoá khoá MFA trước khi lưu, để có bản sao cơ sở dữ liệu cũng không tạo được mã đăng nhập.

Khoá mã hoá sinh từ DJANGO_SECRET_KEY nằm trong .env, không nằm trong cơ sở dữ liệu, backup.
"""

import os
from base64 import urlsafe_b64decode, urlsafe_b64encode

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.utils.crypto import salted_hmac

MARK = "v1:"
NONCE = 12


class SealBroken(Exception):
    """DJANGO_SECRET_KEY đã đổi hoặc dữ liệu bị sửa."""


def _cipher():
    return AESGCM(salted_hmac("eve.mfa-key", MARK, algorithm="sha256").digest())


def seal(secret, owner):
    """owner: mã người dùng. Chép sang dòng của người khác thì không mở được."""
    nonce = os.urandom(NONCE)
    sealed = _cipher().encrypt(nonce, secret, str(owner).encode())
    return MARK + urlsafe_b64encode(nonce + sealed).decode()


def unseal(text, owner):
    try:
        raw = urlsafe_b64decode(text.removeprefix(MARK))
        return _cipher().decrypt(raw[:NONCE], raw[NONCE:], str(owner).encode())
    except (InvalidTag, ValueError):
        raise SealBroken from None
