"""Chữ ký cho quyền đã cấp, lần chạy đã duyệt. Khoá nằm trong kho mật khẩu.

Container cong ký sau khi kiểm tra mã MFA, bộ chạy lệnh đối chiếu trước khi gửi lệnh. Trang web
không đọc được khoá, nên dòng ghi thẳng vào cơ sở dữ liệu không có chữ ký đúng thì không chạy.
"""

import hashlib
import hmac
import json
import os
from base64 import b64decode, urlsafe_b64decode, urlsafe_b64encode
from functools import cache

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from vault.client import SecretLost, vault

KEY_PATH = "he-thong/khoa-quyen"  # kho-cau-hinh tạo, xem app/vault/setup.py
NONCE = 12


@cache
def _key():
    text = vault().get(KEY_PATH)
    if text is None:
        raise SecretLost
    return b64decode(text)


def forget():
    _key.cache_clear()


def _use(name):
    return hmac.new(_key(), name.encode(), hashlib.sha256).digest()


def sign(kind, facts):
    """facts: dict chỉ gồm chữ, số, danh sách. kind để chữ ký loại này không dùng cho loại khác."""
    text = json.dumps(facts, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hmac.new(_use(f"ky:{kind}"), text.encode(), hashlib.sha256).hexdigest()


def is_signed(kind, facts, signature):
    # So theo byte: chữ ký trong cơ sở dữ liệu bị sửa thành chữ có dấu thì trả về sai,
    # không văng lỗi làm bộ chạy lệnh thử lại mãi.
    return hmac.compare_digest(sign(kind, facts).encode(), str(signature).encode())


def lock(text, owner):
    nonce = os.urandom(NONCE)
    sealed = AESGCM(_use("ma-kho")).encrypt(nonce, text.encode(), str(owner).encode())
    return urlsafe_b64encode(nonce + sealed).decode()


def unlock(text, owner):
    """None khi không mở được: dữ liệu bị sửa hoặc khoá đã đổi."""
    try:
        raw = urlsafe_b64decode(text)
        plain = AESGCM(_use("ma-kho")).decrypt(raw[:NONCE], raw[NONCE:], str(owner).encode())
    except (InvalidTag, ValueError):
        return None
    return plain.decode()
