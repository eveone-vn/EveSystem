"""Mã hoá khoá MFA, mật khẩu SNMP trước khi lưu. Có bản sao cơ sở dữ liệu cũng không đọc được.

Mỗi loại dữ liệu một khoá, sinh từ DJANGO_SECRET_KEY nằm trong .env, không nằm trong cơ sở dữ liệu,
backup. Container nền không có DJANGO_SECRET_KEY, chỉ nhận sẵn khoá của đúng loại dữ liệu nó phải
mở, nên chiếm được container gửi tin cũng không giả được phiên đăng nhập, không mở được khoá MFA.
"""

import os
from base64 import urlsafe_b64decode, urlsafe_b64encode

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings
from django.utils.crypto import salted_hmac

MARK = "v1:"
NONCE = 12


class SealBroken(Exception):
    """DJANGO_SECRET_KEY đã đổi hoặc dữ liệu bị sửa."""


MFA = "eve.mfa-key"


class NoKey(Exception):
    """Container này không được giao khoá của loại dữ liệu đó."""


def derived(use):
    return salted_hmac(use, MARK, algorithm="sha256").digest()


def has_key(use):
    return use in settings.SEAL_KEYS or settings.EVE_ROLE != settings.BACKGROUND


def _cipher(use):
    if not has_key(use):
        raise NoKey(use)
    given = settings.SEAL_KEYS.get(use)
    return AESGCM(bytes.fromhex(given) if given else derived(use))


def seal(secret, owner, use=MFA):
    """owner: mã của dòng dữ liệu, chép sang dòng khác thì không mở được. use: mỗi loại một khoá."""
    nonce = os.urandom(NONCE)
    sealed = _cipher(use).encrypt(nonce, secret, str(owner).encode())
    return MARK + urlsafe_b64encode(nonce + sealed).decode()


def unseal(text, owner, use=MFA):
    try:
        raw = urlsafe_b64decode(text.removeprefix(MARK))
        return _cipher(use).decrypt(raw[:NONCE], raw[NONCE:], str(owner).encode())
    except (InvalidTag, ValueError):
        raise SealBroken from None
