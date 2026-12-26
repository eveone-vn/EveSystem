from django.conf import settings
from django.db import models
from django.db.models.functions import Lower
from django.urls import reverse
from django.utils import timezone

from audit.tracking import audited
from inventory.models import Device, Site
from work.kinds import Kind

from . import cycles


@audited()
class Procedure(models.Model):
    name = models.CharField("tên quy trình", max_length=150)
    kind = models.CharField("loại việc", max_length=20, choices=Kind.choices, default=Kind.CHECK)
    is_active = models.BooleanField("đang dùng", default=True)

    class Meta:
        verbose_name = "quy trình"
        verbose_name_plural = "quy trình"
        ordering = ["name"]
        constraints = [models.UniqueConstraint(Lower("name"), name="procedure_name_unique")]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("quy-trinh-xem", args=[self.pk])

    @property
    def current(self):
        return self.versions.first()


@audited(ignore=("steps",))
class ProcedureVersion(models.Model):
    """Một bản của quy trình. Sửa quy trình là thêm bản mới, bản cũ giữ nguyên để đối chiếu."""

    procedure = models.ForeignKey(
        Procedure, verbose_name="quy trình", on_delete=models.PROTECT, related_name="versions"
    )
    number = models.PositiveIntegerField("số bản")
    # Danh sách {"text": nội dung, "required": có bắt buộc không}, đúng thứ tự làm.
    steps = models.JSONField("các bước")
    created_at = models.DateTimeField("tạo lúc", default=timezone.now, editable=False)
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="người soạn",
        on_delete=models.PROTECT,
        null=True,
        related_name="+",
    )

    class Meta:
        verbose_name = "bản quy trình"
        verbose_name_plural = "bản quy trình"
        ordering = ["-number"]
        constraints = [
            models.UniqueConstraint(fields=["procedure", "number"], name="version_unique")
        ]

    def __str__(self):
        return f"{self.procedure}, bản {self.number}, {len(self.steps)} bước"

    @property
    def required_count(self):
        return sum(step["required"] for step in self.steps)


@audited(ignore=("next_on",))
class Plan(models.Model):
    class Cycle(models.TextChoices):
        WEEK = "week", "Mỗi tuần"
        MONTH = "month", "Mỗi tháng"
        QUARTER = "quarter", "Mỗi quý"
        YEAR = "year", "Mỗi năm"

    name = models.CharField("tên kế hoạch", max_length=200)
    kind = models.CharField("loại việc", max_length=20, choices=Kind.choices)
    device = models.ForeignKey(
        Device,
        verbose_name="thiết bị",
        on_delete=models.PROTECT,
        related_name="plans",
        null=True,
        blank=True,
    )
    site = models.ForeignKey(
        Site,
        verbose_name="địa điểm",
        on_delete=models.PROTECT,
        related_name="plans",
        null=True,
        blank=True,
    )
    procedure = models.ForeignKey(
        Procedure,
        verbose_name="quy trình",
        on_delete=models.PROTECT,
        related_name="plans",
        null=True,
        blank=True,
    )
    cycle = models.CharField("chu kỳ", max_length=10, choices=Cycle.choices)
    anchor = models.DateField("ngày gốc")
    next_on = models.DateField("lần tới", db_index=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="người lập",
        on_delete=models.PROTECT,
        related_name="+",
    )
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="giao cho",
        on_delete=models.PROTECT,
        related_name="+",
    )
    is_active = models.BooleanField("đang chạy", default=True)

    class Meta:
        verbose_name = "kế hoạch"
        verbose_name_plural = "kế hoạch"
        ordering = ["-is_active", "next_on", "name"]

    def __str__(self):
        return self.name

    @property
    def repeats(self):
        return cycles.describe(self.anchor, self.cycle)

    @property
    def is_waiting(self):
        """Thiết bị đã ngừng dùng thì kế hoạch không tạo việc."""
        return self.device is not None and not self.device.is_active

    def move_after(self, day):
        self.next_on = cycles.next_after(self.anchor, self.cycle, day)
