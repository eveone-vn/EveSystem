import os

from django.contrib.auth.models import AbstractUser
from django_otp.plugins.otp_totp.models import TOTPDevice

from .seal import SealBroken, seal, unseal


class User(AbstractUser):
    """Người dùng EveSystem.

    Tách riêng ngay từ đầu vì Django không cho đổi bảng người dùng dễ dàng về sau.
    """

    class Meta:
        verbose_name = "người dùng"
        verbose_name_plural = "người dùng"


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
