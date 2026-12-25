import os
from dataclasses import fields

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django_otp.models import Device
from django_otp.plugins.otp_totp.models import TOTPDevice

from core import look

from .seal import SealBroken, seal, unseal


class User(AbstractUser):
    """Người dùng EveSystem.

    Tách riêng ngay từ đầu vì Django không cho đổi bảng người dùng dễ dàng về sau.
    """

    class Meta:
        verbose_name = "người dùng"
        verbose_name_plural = "người dùng"

    @property
    def shown_name(self):
        """Tên hiển thị do người dùng tự đặt, chưa đặt thì là tên đăng nhập."""
        return self.first_name or self.get_username()

    @property
    def letter(self):
        """Chữ cái hiện khi chưa có ảnh đại diện. Tên tiếng Việt là từ cuối."""
        return self.shown_name.split()[-1][:1].upper()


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


class Look(models.Model):
    """Giao diện của một tài khoản. Máy chọn riêng thì lưu trong cookie, xem core/look.py."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, primary_key=True, related_name="+"
    )
    palette = models.CharField(
        "bảng màu", max_length=20, choices=[(key, name) for key, name, _ in look.PALETTES]
    )
    background = models.CharField("nền", max_length=10, choices=look.BACKGROUNDS)
    size = models.CharField("cỡ chữ", max_length=10, choices=look.SIZES)
    rows = models.CharField("độ dày của bảng", max_length=10, choices=look.ROWS)
    light_from = models.TimeField("nền sáng từ")
    dark_from = models.TimeField("nền tối từ")

    class Meta:
        verbose_name = "giao diện"
        verbose_name_plural = "giao diện"

    def __str__(self):
        return f"Giao diện của {self.user}"

    @property
    def choice(self):
        return look.Choice(**{item.name: getattr(self, item.name) for item in fields(look.Choice)})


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

    # Phần thư viện đổi sau mỗi lần nhập mã.
    MOVING = (
        "last_t",
        "drift",
        "last_used_at",
        "throttling_failure_count",
        "throttling_failure_timestamp",
    )

    def save(self, *args, update_fields=None, **kwargs):
        """Nhập mã thì chỉ ghi phần đếm. Tài khoản cơ sở dữ liệu của cong không sửa được khoá."""
        if update_fields is None and not self._state.adding:
            update_fields = self.MOVING
        super().save(*args, update_fields=update_fields, **kwargs)

    @property
    def bin_key(self):
        return unseal(self.key, self.user_id)

    @property
    def is_broken(self):
        try:
            return not self.bin_key
        except SealBroken:
            return True


# Mã loại do hãng công bố, chỉ dùng để hiện cho dễ nhận ra máy.
MAKERS = {
    "08987058-cadc-4b81-b6e1-30de50dcbe96": "Windows Hello",
    "9ddd1817-af5a-4672-a2b9-3e3dd95000a9": "Windows Hello",
    "6028b017-b1d4-4c02-b4b3-afcdafc96bb2": "Windows Hello",
    "fbfc3007-154e-4ecc-8c0b-6e020557d7bd": "Face ID, Touch ID",
    "dd4ec289-e01d-41c9-bb89-70fa845d4bf2": "Face ID, Touch ID",
    "adce0002-35bc-c60a-648b-0b25f1f05503": "Touch ID, Chrome trên Mac",
    "ea9b8d66-4d01-1d21-3ce4-b6b48cb575d4": "Vân tay, khuôn mặt trên Android",
}


class Passkey(Device):
    """Máy đã đăng ký Face ID, vân tay. Chỉ có khoá công khai, lộ ra cũng không đăng nhập được.

    Là thiết bị MFA của django-otp, nên gỡ máy thì phiên đang mở bằng máy đó bị thoát ngay.
    """

    host = models.CharField("đăng ký ở địa chỉ", max_length=253)
    credential_id = models.BinaryField("mã khoá", max_length=1023, unique=True)
    public_key = models.BinaryField("khoá công khai")
    sign_count = models.PositiveBigIntegerField("số lần ký", default=0)
    maker = models.CharField("mã loại", max_length=36)
    is_synced = models.BooleanField("đồng bộ qua tài khoản hãng", default=False)
    added_at = models.DateTimeField("đăng ký lúc", auto_now_add=True)
    last_used_at = models.DateTimeField("dùng lần cuối", null=True, blank=True)

    class Meta:
        verbose_name = "máy xác minh"
        verbose_name_plural = "máy xác minh"
        ordering = ["name", "id"]

    @property
    def how(self):
        return MAKERS.get(self.maker, "Face ID, vân tay hoặc mã PIN của máy")

    @property
    def is_usable(self):
        return self.host == settings.EVE_HOST


class KnownPlace(models.Model):
    """Địa chỉ đã đăng nhập đúng. Bị dò mật khẩu từ nơi khác thì các địa chỉ này vẫn vào được."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="known_places"
    )
    ip = models.GenericIPAddressField("địa chỉ")
    seen_at = models.DateTimeField("dùng lần cuối")

    class Meta:
        verbose_name = "nơi đăng nhập"
        verbose_name_plural = "nơi đăng nhập"
        constraints = [models.UniqueConstraint(fields=["user", "ip"], name="known_place_one")]

    def __str__(self):
        return f"{self.user} từ {self.ip}"
