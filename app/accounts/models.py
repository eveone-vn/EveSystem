import os

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django_otp.plugins.otp_totp.models import TOTPDevice

from .seal import SealBroken, seal, unseal


class User(AbstractUser):
    """Người dùng EveSystem.

    Tách riêng ngay từ đầu vì Django không cho đổi bảng người dùng dễ dàng về sau.
    """

    class Meta:
        verbose_name = "người dùng"
        verbose_name_plural = "người dùng"


class Avatar(models.Model):
    """Ảnh đại diện. Ảnh chỉ vài chục KB nên nằm trong cơ sở dữ liệu, đi cùng mọi bản backup.

    Bảng riêng để mỗi lần đọc tài khoản không phải đọc kèm nội dung ảnh.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, primary_key=True, related_name="avatar"
    )
    content = models.BinaryField("nội dung")
    updated_at = models.DateTimeField("đổi lúc", auto_now=True)

    class Meta:
        verbose_name = "ảnh đại diện"
        verbose_name_plural = "ảnh đại diện"

    def __str__(self):
        return f"Ảnh đại diện của {self.user}"


class AppDevice(TOTPDevice):
    """Ứng dụng xác thực. Dùng bảng của thư viện, khác ở chỗ khoá được mã hoá trước khi lưu."""

    class Meta:
        proxy = True
        verbose_name = "ứng dụng xác thực"
        verbose_name_plural = "ứng dụng xác thực"

    @classmethod
    def new(cls, user, confirmed=False):
        key = seal(os.urandom(20), user.pk)
        return cls.objects.create(user=user, confirmed=confirmed, name="Ứng dụng xác thực", key=key)

    @property
    def bin_key(self):
        return unseal(self.key, self.user_id)

    @property
    def is_broken(self):
        try:
            return not self.bin_key
        except SealBroken:
            return True
