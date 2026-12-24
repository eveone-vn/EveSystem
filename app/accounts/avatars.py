"""Ảnh đại diện: cắt vuông ở giữa, thu nhỏ, ghi lại từ đầu."""

from PIL import Image, ImageOps

from core.pictures import read_jpeg, to_jpeg

SIDE = 256


def clean(upload):
    # Đọc dư gấp đôi để lúc thu nhỏ lần cuối ảnh vẫn nét.
    image = read_jpeg(upload, SIDE * 2)
    return to_jpeg(ImageOps.fit(image, (SIDE, SIDE), Image.Resampling.LANCZOS))
