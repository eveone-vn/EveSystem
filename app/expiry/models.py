from django.db import models

from audit.tracking import audited
from inventory.models import Device, Site


@audited(ignore=("checked_at", "check_problem"))
class Expiry(models.Model):
    """Mục có ngày hết hạn. Bảo hành không nằm ở đây vì đã ghi ở từng thiết bị."""

    class Kind(models.TextChoices):
        LICENSE = "license", "Bản quyền"
        SSL = "ssl", "Chứng chỉ SSL"
        DOMAIN = "domain", "Tên miền"
        CONTRACT = "contract", "Hợp đồng"

    name = models.CharField("tên mục", max_length=150)
    kind = models.CharField("loại", max_length=20, choices=Kind.choices)
    device = models.ForeignKey(
        Device,
        verbose_name="thiết bị",
        on_delete=models.PROTECT,
        related_name="expiries",
        null=True,
        blank=True,
    )
    # Chỉ ghi khi không gắn thiết bị. Có thiết bị thì địa điểm đi theo thiết bị.
    site = models.ForeignKey(
        Site,
        verbose_name="địa điểm",
        on_delete=models.PROTECT,
        related_name="expiries",
        null=True,
        blank=True,
    )
    expires_on = models.DateField("ngày hết hạn", db_index=True)
    # Có địa chỉ thì EveSystem tự đọc ngày hết hạn từ chứng chỉ đang chạy.
    ssl_address = models.CharField("địa chỉ dùng chứng chỉ", max_length=260, blank=True)
    checked_at = models.DateTimeField(null=True, blank=True)
    check_problem = models.CharField(max_length=200, blank=True)
    note = models.TextField("ghi chú", max_length=2000, blank=True)
    is_active = models.BooleanField("đang theo dõi", default=True)

    class Meta:
        verbose_name = "mục hết hạn"
        verbose_name_plural = "mục hết hạn"
        ordering = ["expires_on", "name"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(device__isnull=True) | models.Q(site__isnull=True),
                name="expiry_device_or_site",
            )
        ]

    def __str__(self):
        return self.name
