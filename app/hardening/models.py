from django.conf import settings
from django.db import models
from django.urls import reverse

from inventory.models import Device


class State(models.TextChoices):
    GOOD = "dat", "Đạt"
    BAD = "chua-dat", "Chưa đạt"
    UNKNOWN = "chua-ro", "Chưa rõ"
    NOT_USED = "khong-dung", "Không dùng"


class Check(models.Model):
    """Lần kiểm tra cấu hình gần nhất của một thiết bị. Lịch sử nằm ở từng phát hiện."""

    device = models.OneToOneField(
        Device,
        verbose_name="thiết bị",
        on_delete=models.CASCADE,
        primary_key=True,
        related_name="config_check",
    )
    platform = models.CharField("loại", max_length=20)
    checked_at = models.DateTimeField("kiểm tra lúc")
    # {mã quy tắc: {"state": ..., "notes": [...]}}. notes đã che bí mật.
    results = models.JSONField("kết quả", default=dict)
    # Có tên khi người dùng tự trả lời, ví dụ NAS. Trống khi EveSystem đọc từ cấu hình.
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="người trả lời",
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
    )

    class Meta:
        verbose_name = "kiểm tra cấu hình"
        verbose_name_plural = "kiểm tra cấu hình"

    def __str__(self):
        return f"Kiểm tra cấu hình {self.device}"

    def get_absolute_url(self):
        return reverse("kiem-cau-hinh", args=[self.device_id])

    def count(self, state):
        return sum(row["state"] == state for row in self.results.values())
