import uuid

from django.db import models
from django.urls import reverse
from django.utils import timezone

from audit.tracking import audited
from inventory.models import Device
from vault.client import SecretLost, vault


@audited(ignore=("is_lost",), secret=("changed_at",))
class DeviceAccount(models.Model):
    """Tài khoản EveSystem dùng trên thiết bị. Mật khẩu chỉ nằm trong kho OpenBao."""

    class Purpose(models.TextChoices):
        ADMIN = "admin", "Quản trị"
        READ = "read", "Đọc cấu hình"

    class Kind(models.TextChoices):
        PASSWORD = "password", "Mật khẩu"
        KEY = "key", "Khoá SSH"
        ASK = "ask", "Hỏi mỗi lần, không lưu"

    # Tên từng phần bí mật trong kho, tên hiện trên màn hình.
    LABELS = {"password": "Mật khẩu", "key": "Khoá SSH", "enable": "Enable password"}

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    device = models.ForeignKey(
        Device, verbose_name="thiết bị", on_delete=models.PROTECT, related_name="accounts"
    )
    purpose = models.CharField(
        "dùng để", max_length=10, choices=Purpose.choices, default=Purpose.READ
    )
    username = models.CharField("tên đăng nhập trên thiết bị", max_length=64)
    kind = models.CharField(
        "cách đăng nhập", max_length=10, choices=Kind.choices, default=Kind.PASSWORD
    )
    has_enable = models.BooleanField("có enable password", default=False)
    changed_at = models.DateTimeField("mật khẩu", default=timezone.now)
    # Kho được khôi phục mà thiếu mục này. Phải nhập lại mật khẩu.
    is_lost = models.BooleanField("mất mật khẩu", default=False)

    class Meta:
        verbose_name = "tài khoản thiết bị"
        verbose_name_plural = "tài khoản thiết bị"
        ordering = ["purpose"]
        constraints = [
            models.UniqueConstraint(fields=["device", "purpose"], name="device_account_unique")
        ]

    def __str__(self):
        return f"{self.username} trên {self.device}"

    def get_absolute_url(self):
        return reverse("tai-khoan-tb-sua", args=[self.device_id, self.pk])

    @property
    def names(self):
        """Các phần bí mật đang có trong kho."""
        main = [] if self.kind == self.Kind.ASK else [self.kind]
        return [*main, "enable"] if self.has_enable else main

    def path(self, name):
        """Có loại tài khoản trong đường dẫn để kho cấp được quyền chỉ đọc loại Đọc cấu hình."""
        return f"thiet-bi/{self.device_id}/{self.purpose}/{name}"

    def secret(self, name):
        """Chỉ container cong đọc được."""
        value = vault().get(self.path(name))
        if value is None:
            raise SecretLost
        return value
