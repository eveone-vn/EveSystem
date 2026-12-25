"""Nhận, đọc, lưu, xoá tài liệu tải lên."""

import hashlib
import json
import logging
import subprocess
import sys
from pathlib import Path
from threading import BoundedSemaphore

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.utils import timezone

from core.forms import nfc
from masking.secrets import HIDDEN, redact

from .extract import READERS
from .models import Document

log = logging.getLogger("eve.brain")

MAX_MB = 20
MAX_BYTES = MAX_MB * 1024 * 1024
WAIT = 30
SCRIPT = Path(__file__).with_name("extract.py")
# Mỗi tiến trình web chỉ đọc một file một lúc, đủ cho một người dùng, không tốn hết bộ nhớ.
_turn = BoundedSemaphore(1)


class DocumentProblem(Exception):
    """Lý do không nhận tài liệu, viết cho người dùng đọc."""


def _kind(name, data):
    kind = Path(name).suffix.lower().lstrip(".")
    if kind not in READERS:
        raise DocumentProblem("Chỉ nhận PDF, Word (.docx), Excel (.xlsx), .md, .txt")
    # Đuôi file phải khớp nội dung.
    magic = {"pdf": b"%PDF-" in data[:1024], "docx": data[:2] == b"PK", "xlsx": data[:2] == b"PK"}
    if not magic.get(kind, True):
        raise DocumentProblem("Nội dung file không đúng loại như tên của nó")
    return kind


def extract(kind, data):
    if not _turn.acquire(timeout=WAIT):
        raise DocumentProblem("Đang đọc một tài liệu khác. Chờ một phút rồi thử lại")
    try:
        done = subprocess.run(  # noqa: S603 (lệnh cố định, kind nằm trong danh sách)
            [sys.executable, "-I", str(SCRIPT), kind],
            input=data,
            capture_output=True,
            timeout=WAIT,
            # Không cho tiến trình này thấy mật khẩu cơ sở dữ liệu, khoá bí mật.
            env={"LANG": "C.UTF-8"},
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise DocumentProblem(
            "File quá phức tạp, đọc mãi chưa xong. Chia nhỏ rồi thử lại"
        ) from None
    finally:
        _turn.release()
    if done.returncode:
        log.warning("Đọc tài liệu %s hỏng, mã %s", kind, done.returncode)
        raise DocumentProblem("Không đọc được file này, file quá lớn hoặc bị hỏng")
    result = json.loads(done.stdout)
    if "error" in result:
        raise DocumentProblem(result["error"])
    return result


def read(upload, also=()):
    """(dữ liệu file, loại, các phần đã ẩn mật khẩu, có bị cắt không). also: đuôi đọc như .txt."""
    if upload.size > MAX_BYTES:
        raise DocumentProblem(f"File lớn hơn {MAX_MB} MB")
    data = upload.read()
    name = upload.name
    if Path(name).suffix.lower() in also:
        name += ".txt"
    kind = _kind(name, data)
    result = extract(kind, data)
    parts = [
        {"label": nfc(part["label"]), "text": redact(nfc(part["text"]))} for part in result["parts"]
    ]
    return data, kind, parts, result["cut"]


def prepare(upload):
    """Kiểm tra, đọc chữ. Trả về (dữ liệu file, Document chưa lưu)."""
    data, kind, parts, is_cut = read(upload)
    document = Document(
        name=nfc(upload.name)[-200:],
        size=len(data),
        digest=hashlib.sha256(data).hexdigest(),
        parts=parts,
        hidden=sum(part["text"].count(HIDDEN) for part in parts),
        is_cut=is_cut,
    )
    document.file = f"tai-lieu/{timezone.localdate():%Y/%m}/{document.pk}.{kind}"
    return data, document


def store(data, document):
    """Lưu file trước. Lưu dòng dữ liệu hỏng thì dọn file."""
    document.file = default_storage.save(document.file, ContentFile(data))
    try:
        document.save()
    except Exception:
        default_storage.delete(document.file)
        raise


def remove(document):
    default_storage.delete(document.file)
    document.delete()
