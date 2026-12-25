"""File gửi kèm câu hỏi: chỉ đọc phần chữ, không giữ file gốc.

Người gửi xem bản đã che rồi mới bấm Đính kèm, giống trang gửi lần đầu.
"""

from pathlib import Path

from assistant import gather
from brain import documents
from core.forms import nfc
from masking.mask import Masker

from .models import Attachment

MOST = 5
MOST_LETTERS = 20_000
# Đọc như file chữ. Cấu hình thiết bị, nhật ký hay ở các đuôi này.
PLAIN = (".csv", ".log", ".conf", ".cfg", ".rsc")
ACCEPT = ",".join([".pdf", ".docx", ".xlsx", ".md", ".txt", *PLAIN])
Problem = documents.DocumentProblem


def take(user, upload):
    """Đọc chữ rồi lưu tạm, quá một ngày không gửi thì bỏ."""
    _, _, parts, is_cut = documents.read(upload, also=PLAIN)
    # File chỉ một phần thì không cần dòng tên phần.
    names = [part["label"] if len(parts) > 1 else "" for part in parts]
    text = "\n\n".join(
        f"{name}\n{part['text']}".strip() for name, part in zip(names, parts, strict=True)
    )
    if not text.strip():
        raise Problem("File này không có chữ để đọc")
    return Attachment.objects.create(
        user=user,
        name=nfc(Path(upload.name).name)[-200:],
        text=text[:MOST_LETTERS],
        letters=min(len(text), MOST_LETTERS),
        is_cut=is_cut or len(text) > MOST_LETTERS,
    )


def cover(file, chat=None):
    """Bản đã che để người gửi xem trước."""
    masker = Masker(known=gather.known_names(), labels=chat.labels if chat else {})
    return masker.mask(gather.unfence(f"{file.name}\n{file.text}"))


def loose(user):
    """File đã chọn mà chưa gửi."""
    return Attachment.objects.filter(user=user, turn=None)


def picked(user, keys):
    """File đã xem, đã bấm Đính kèm, theo mã trong biểu mẫu."""
    wanted = [int(key) for key in keys if key.isascii() and key.isdecimal() and len(key) < 19]
    return list(loose(user).filter(pk__in=wanted[:MOST], is_seen=True))
