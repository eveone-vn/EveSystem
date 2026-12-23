"""Nhận, kiểm tra, lưu, xoá ảnh đính kèm.

Trình duyệt đã thu nhỏ, bỏ vị trí GPS trước khi gửi. Máy chủ không tin điều đó:
ảnh luôn được mở ra rồi ghi lại từ đầu, nhờ vậy dữ liệu ẩn không còn trong file lưu.
"""

import logging
import warnings
from io import BytesIO

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import transaction
from django.utils import timezone
from PIL import Image, ImageOps

from .models import Photo

log = logging.getLogger("eve.photos")

MAX_BYTES = 4 * 1024 * 1024
MAX_SIDE = 1920
MAX_PIXELS = 25_000_000
MAX_PER_SEND = 5
MAX_PER_TASK = 20


class PhotoProblem(Exception):
    """Lý do không nhận ảnh, viết cho người dùng đọc."""


def clean(upload):
    """Trả về (nội dung JPEG mới, rộng, cao)."""
    if upload.size > MAX_BYTES:
        raise PhotoProblem("Ảnh lớn hơn 4 MB")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            # Chỉ mở bằng bộ đọc JPEG, không chạm tới các định dạng khác của Pillow.
            with Image.open(upload, formats=["JPEG"]) as source:
                if source.width * source.height > MAX_PIXELS:
                    raise PhotoProblem("Ảnh có kích thước quá lớn")
                source.draft("RGB", (MAX_SIDE, MAX_SIDE))
                image = ImageOps.exif_transpose(source).convert("RGB")
    except PhotoProblem:
        raise
    except Exception as error:
        log.info("Không đọc được ảnh gửi lên: %s", type(error).__name__)
        raise PhotoProblem("Không đọc được ảnh này, chỉ nhận ảnh JPEG") from None
    image.thumbnail((MAX_SIDE, MAX_SIDE))
    image.info.clear()
    out = BytesIO()
    image.save(out, "JPEG", quality=85, optimize=True)
    return out.getvalue(), image.width, image.height


def clean_all(uploads, already=0):
    """Kiểm tra cả lượt gửi. Một ảnh hỏng thì không nhận ảnh nào để người dùng gửi lại cho đủ."""
    if len(uploads) > MAX_PER_SEND:
        raise PhotoProblem(f"Mỗi lần gửi tối đa {MAX_PER_SEND} ảnh")
    if already + len(uploads) > MAX_PER_TASK:
        raise PhotoProblem(f"Mỗi việc có tối đa {MAX_PER_TASK} ảnh")
    return [clean(upload) for upload in uploads]


def store(task, cleaned):
    """Gọi bên trong transaction. Giao dịch hỏng thì dòng dữ liệu mất, file thừa được dọn ở đây."""
    names = []
    try:
        for content, width, height in cleaned:
            photo = Photo(task=task, width=width, height=height)
            path = f"anh/{timezone.localdate():%Y/%m}/{photo.pk}.jpg"
            photo.file = default_storage.save(path, ContentFile(content))
            names.append(photo.file)
            photo.save()
    except Exception:
        for name in names:
            default_storage.delete(name)
        raise


def remove(photo):
    # Xoá file trước. Nếu hỏng giữa chừng thì dòng dữ liệu còn đó để lần sau xoá lại.
    default_storage.delete(photo.file)
    photo.delete()


def remove_expired(today=None):
    today = today or timezone.localdate()
    failed = 0
    for photo in Photo.objects.filter(delete_on__lte=today).select_related("task"):
        try:
            with transaction.atomic():
                remove(photo)
        except OSError:
            log.exception("Không xoá được ảnh %s", photo.pk)
            failed += 1
    if failed:
        raise OSError(f"Còn {failed} ảnh quá hạn chưa xoá được")
