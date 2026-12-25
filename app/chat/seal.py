"""Nội dung trò chuyện được mã hoá trước khi ghi vào cơ sở dữ liệu (AES-256-GCM).

Khoá sinh từ khoá mở kho, chỉ web, tro-ly, khoi-tao có. Ai lấy được file cơ sở dữ liệu hay bản
backup cũng không đọc được. Model dùng các trường này như trường thường, không lọc theo nội dung
được vì mỗi lần ghi ra một bản mã khác nhau.
"""

import hashlib
import json
import logging
import os
from base64 import b64decode, b64encode
from contextlib import contextmanager
from contextvars import ContextVar

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings
from django.core.exceptions import FieldError, ImproperlyConfigured
from django.db import models

log = logging.getLogger("eve.tro-chuyen")

MARK = "k1:"
NONCE = 12
LOST = "(không giải mã được, khoá trò chuyện đã đổi)"
_open_text = ContextVar("tro_chuyen_mo", default=False)


@contextmanager
def in_the_open():
    """Ghi lại dạng chữ thường. Chỉ dùng khi quay về bản EveSystem chưa có mã hoá."""
    token = _open_text.set(True)
    try:
        yield
    finally:
        _open_text.reset(token)


def _cipher():
    if not settings.CHAT_SECRET:
        raise ImproperlyConfigured(
            "Thiếu khoá trò chuyện. Chạy scripts/khoa-kho.sh tao rồi docker compose up -d"
        )
    return AESGCM(hashlib.sha256(settings.CHAT_SECRET.encode()).digest())


def seal(data, place):
    """place: bảng, cột. Bản mã chép sang cột khác thì không mở được."""
    nonce = os.urandom(NONCE)
    return nonce + _cipher().encrypt(nonce, data, place.encode())


def unseal(raw, place):
    """None khi sai khoá hoặc dữ liệu đã bị sửa."""
    try:
        return _cipher().decrypt(raw[:NONCE], raw[NONCE:], place.encode())
    except (InvalidTag, ValueError):
        log.error("Không giải mã được một ô của %s", place)
        return None


class _Sealed:
    @property
    def place(self):
        return f"{self.model._meta.db_table}.{self.column}"

    def _hide(self, text):
        if not text or _open_text.get():
            return text
        return MARK + b64encode(seal(text.encode(), self.place)).decode()

    def _show(self, value):
        """Chữ ghi từ trước khi có mã hoá thì để nguyên."""
        if not isinstance(value, str) or not value.startswith(MARK):
            return value
        data = unseal(b64decode(value[len(MARK) :]), self.place)
        return LOST if data is None else data.decode()

    def get_lookup(self, name):
        if name == "isnull":
            return super().get_lookup(name)
        raise FieldError(f"{self.place} đã mã hoá, không lọc được theo nội dung")

    def get_transform(self, name):
        raise FieldError(f"{self.place} đã mã hoá, không lọc được theo nội dung")


class SealedText(_Sealed, models.TextField):
    def from_db_value(self, value, expression, connection):
        return self._show(value)

    def get_db_prep_save(self, value, connection):
        return self._hide(super().get_db_prep_save(value, connection))


class SealedJson(_Sealed, models.JSONField):
    """Trong cơ sở dữ liệu là một chuỗi JSON chứa bản mã, cột vẫn là jsonb."""

    def from_db_value(self, value, expression, connection):
        found = super().from_db_value(value, expression, connection)
        shown = self._show(found)
        if shown is found:
            return found
        return self.get_default() if shown == LOST else json.loads(shown)

    def get_db_prep_save(self, value, connection):
        if value:
            hidden = self._hide(json.dumps(value, ensure_ascii=False))
            value = value if _open_text.get() else hidden
        return super().get_db_prep_save(value, connection)


class SealedBytes(_Sealed, models.BinaryField):
    HEAD = MARK.encode()

    def from_db_value(self, value, expression, connection):
        raw = None if value is None else bytes(value)
        return unseal(raw[len(self.HEAD) :], self.place) if self._is_sealed(raw) else raw

    def _is_sealed(self, raw):
        return raw is not None and raw.startswith(self.HEAD)

    def get_db_prep_save(self, value, connection):
        if value and not _open_text.get():
            value = self.HEAD + seal(bytes(value), self.place)
        return super().get_db_prep_save(value, connection)


def rewrite(models_, batch=50):
    """Đọc rồi ghi lại mọi ô có mã hoá. Trong in_the_open() thì ghi thành chữ thường.

    Mỗi lần một ít dòng vì mỗi câu có thể kèm một ảnh.
    """
    count = 0
    for model in models_:
        fields = [f.name for f in model._meta.concrete_fields if isinstance(f, _Sealed)]
        rows, last = model._base_manager.order_by("pk").only("pk", *fields), 0
        while found := list(rows.filter(pk__gt=last)[:batch]):
            for row in found:
                row.save(update_fields=fields)
            count, last = count + len(found), found[-1].pk
    return count
