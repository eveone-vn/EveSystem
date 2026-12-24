"""Ổ riêng của cổng AI: mã đăng nhập ChatGPT, API key, tất cả nằm trong một file đã mã hoá.

Khoá mở file không nằm trong container này. Bên gọi (web, tro-ly) sinh khoá từ DJANGO_SECRET_KEY
rồi gửi kèm mỗi yêu cầu. Lấy được ổ đĩa mà không có khoá thì không đọc được gì.
"""

import json
import os
import threading
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

NONCE = 12
OWNER = b"eve.cong-ai.v1"


class Vault:
    def __init__(self, folder):
        self.path = Path(folder) / "ket-noi"
        self.lock = threading.RLock()

    def load(self, key):
        """Rỗng khi chưa lưu gì, hoặc khi khoá đã đổi nên phải kết nối lại."""
        with self.lock:
            try:
                raw = self.path.read_bytes()
                return json.loads(AESGCM(key).decrypt(raw[:NONCE], raw[NONCE:], OWNER))
            except (FileNotFoundError, InvalidTag, ValueError):
                return {}

    def change(self, key, **values):
        """Ghi đè từng mục, giá trị None là xoá mục đó. Mất điện giữa chừng thì còn bản cũ."""
        with self.lock:
            data = {k: v for k, v in (self.load(key) | values).items() if v is not None}
            if not data:
                self.path.unlink(missing_ok=True)
                return
            nonce = os.urandom(NONCE)
            sealed = AESGCM(key).encrypt(nonce, json.dumps(data).encode(), OWNER)
            draft = self.path.with_suffix(".moi")
            with open(draft, "wb", opener=lambda p, f: os.open(p, f, 0o600)) as file:
                file.write(nonce + sealed)
                file.flush()
                os.fsync(file.fileno())
            draft.replace(self.path)
