"""Tìm không dấu: gõ "tuong lua" vẫn ra "tường lửa", gõ có dấu cũng ra chữ viết không dấu."""

import unicodedata

from django.db import models

from .forms import nfc

MAX_WORDS = 8
# Cột IP không phải chữ, PostgreSQL không bỏ dấu được.
PLAIN = ("mgmt_ip",)


def bare(text):
    """Bỏ dấu giống PostgreSQL, dùng cho chữ nằm trong code như tên loại thiết bị."""
    split = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return "".join(char for char in split if not unicodedata.combining(char))


def words(text):
    return nfc(text).split()[:MAX_WORDS]


def has(fields, word):
    """Điều kiện: từ này nằm trong ít nhất một cột."""
    match = models.Q()
    for field in fields:
        lookup = "icontains" if field.endswith(PLAIN) else "unaccent__icontains"
        match |= models.Q(**{f"{field}__{lookup}": word})
    return match


def has_label(field, choices, word):
    """Điều kiện: từ này nằm trong tên hiện ra của lựa chọn, ví dụ Tường lửa, Máy chủ."""
    found = [value for value, label in choices if bare(word) in bare(label)]
    return models.Q(**{f"{field}__in": found}) if found else models.Q(pk__in=[])
