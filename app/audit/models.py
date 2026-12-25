from django.conf import settings
from django.db import models
from django.utils import timezone


class AuditEvent(models.Model):
    """Một dòng nhật ký. Chỉ thêm được: cơ sở dữ liệu chặn cả sửa lẫn xoá."""

    class Action(models.TextChoices):
        LOGIN = "login", "Đăng nhập"
        LOGIN_FAILED = "login_failed", "Đăng nhập lỗi"
        LOCKED = "locked", "Tạm khoá"
        LOGOUT = "logout", "Đăng xuất"
        MFA = "mfa", "Đổi MFA"
        CREATE = "create", "Thêm"
        UPDATE = "update", "Sửa"
        DELETE = "delete", "Xoá"
        IMPORT = "import", "Nhập dữ liệu"
        EXPORT = "export", "Xuất dữ liệu"
        BACKUP = "backup", "Backup, khôi phục"
        REVEAL = "reveal", "Xem mật khẩu"
        BLOCKED = "blocked", "Từ chối"
        CONNECT = "connect", "Kết nối thiết bị"
        RUN = "run", "Chạy lệnh"
        VIEW = "view", "Xem trò chuyện"

    at = models.DateTimeField("thời gian", default=timezone.now, db_index=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="người làm",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    # Giữ lại tên tại thời điểm ghi, kể cả khi sau này tài khoản đổi tên.
    actor_name = models.CharField("tên người làm", max_length=150)
    action = models.CharField("hành động", max_length=20, choices=Action.choices, db_index=True)
    object_type = models.CharField("loại đối tượng", max_length=100, blank=True)
    object_id = models.CharField("mã đối tượng", max_length=64, blank=True)
    summary = models.CharField("nội dung", max_length=255)
    changes = models.JSONField("thay đổi", default=dict, blank=True)
    ip = models.GenericIPAddressField("từ địa chỉ", null=True, blank=True)

    class Meta:
        verbose_name = "nhật ký kiểm toán"
        verbose_name_plural = "nhật ký kiểm toán"
        ordering = ["-id"]

    def __str__(self):
        return f"{self.at:%d/%m/%Y %H:%M} {self.get_action_display()}: {self.summary}"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise TypeError("Nhật ký kiểm toán không sửa được")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise TypeError("Nhật ký kiểm toán không xoá được")
