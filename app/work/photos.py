"""Nhận, kiểm tra, lưu, xoá ảnh đính kèm.

Trình duyệt đã thu nhỏ, bỏ vị trí GPS trước khi gửi. Máy chủ không tin điều đó:
ảnh luôn được mở ra rồi ghi lại từ đầu, nhờ vậy dữ liệu ẩn không còn trong file lưu.
"""

import logging

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import transaction
from django.utils import timezone

from core.pictures import PhotoProblem, read_jpeg, to_jpeg

from .models import Photo

log = logging.getLogger("eve.photos")

MAX_SIDE = 1920
MAX_PER_SEND = 5
MAX_PER_RECORD = 20


def clean(upload):
    """Trả về (nội dung JPEG mới, rộng, cao)."""
    image = read_jpeg(upload, MAX_SIDE)
    image.thumbnail((MAX_SIDE, MAX_SIDE))
    return to_jpeg(image), image.width, image.height


def clean_all(uploads, already=0, what="việc"):
    """Kiểm tra cả lượt gửi. Một ảnh hỏng thì không nhận ảnh nào để người dùng gửi lại cho đủ."""
    if len(uploads) > MAX_PER_SEND:
        raise PhotoProblem(f"Mỗi lần gửi tối đa {MAX_PER_SEND} ảnh")
    if already + len(uploads) > MAX_PER_RECORD:
        raise PhotoProblem(f"Mỗi {what} có tối đa {MAX_PER_RECORD} ảnh")
    return [clean(upload) for upload in uploads]


def store(photos, cleaned, **extra):
    """photos là nơi nhận ảnh, ví dụ task.photos. Gọi bên trong transaction.

    Giao dịch hỏng thì dòng dữ liệu mất, file thừa được dọn ở đây.
    """
    names = []
    try:
        for content, width, height in cleaned:
            photo = photos.model(width=width, height=height, **extra)
            setattr(photo, photos.field.name, photos.instance)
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
