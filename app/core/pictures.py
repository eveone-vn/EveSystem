"""Mở ảnh người dùng gửi lên một cách an toàn. Ảnh sổ việc, ảnh đại diện dùng chung."""

import logging
import warnings
from io import BytesIO

from PIL import Image, ImageOps

log = logging.getLogger("eve.photos")

MAX_BYTES = 4 * 1024 * 1024
MAX_PIXELS = 25_000_000


class PhotoProblem(Exception):
    """Lý do không nhận ảnh, viết cho người dùng đọc."""


def read_jpeg(upload, side):
    """Trả về ảnh RGB đã xoay đúng chiều. side: cạnh cần dùng, để khỏi giải mã ảnh to hơn mức đó."""
    if upload.size > MAX_BYTES:
        raise PhotoProblem("Ảnh lớn hơn 4 MB")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            # Chỉ mở bằng bộ đọc JPEG, không chạm tới các định dạng khác của Pillow.
            with Image.open(upload, formats=["JPEG"]) as source:
                if source.width * source.height > MAX_PIXELS:
                    raise PhotoProblem("Ảnh có kích thước quá lớn")
                source.draft("RGB", (side, side))
                return ImageOps.exif_transpose(source).convert("RGB")
    except PhotoProblem:
        raise
    except Exception as error:
        log.info("Không đọc được ảnh gửi lên: %s", type(error).__name__)
        raise PhotoProblem("Không đọc được ảnh này, chỉ nhận ảnh JPEG") from None


def to_jpeg(image):
    """Ghi lại từ đầu, vì vậy dữ liệu ẩn của file gốc không còn."""
    image.info.clear()
    out = BytesIO()
    image.save(out, "JPEG", quality=85, optimize=True)
    return out.getvalue()
