import hashlib
import secrets
from datetime import timedelta

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models.functions import Lower
from django.urls import reverse
from django.utils import timezone

from audit.tracking import audited
from inventory.models import Device

from . import reading


def fingerprint(token):
    return hashlib.sha256(token.encode()).hexdigest()


@audited(ignore=("last_at", "refused_ip", "refused_at"), secret=("token_hash",))
class BackupSource(models.Model):
    """Một NAS được phép báo kết quả backup về EveSystem."""

    device = models.OneToOneField(
        Device,
        verbose_name="NAS",
        on_delete=models.PROTECT,
        related_name="backup_source",
        error_messages={"unique": "NAS này đã khai báo"},
    )
    address = models.GenericIPAddressField("IP gửi tin", null=True, blank=True, protocol="IPv4")
    # Mã trong địa chỉ nhận tin. Chỉ lưu dấu vết, xem cơ sở dữ liệu cũng không gửi tin giả được.
    token_hash = models.CharField("mã bí mật", max_length=64, unique=True)
    last_at = models.DateTimeField(null=True, blank=True)
    # Tin đúng mã nhưng đến từ IP khác, giữ lại để chỉ cho người dùng sửa.
    refused_ip = models.GenericIPAddressField(null=True, blank=True)
    refused_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "nguồn báo backup"
        verbose_name_plural = "nguồn báo backup"
        ordering = ["device__name"]

    def __str__(self):
        return self.device.name

    @property
    def allowed_ip(self):
        return self.address or self.device.mgmt_ip

    def new_token(self):
        token = secrets.token_urlsafe(32)
        self.token_hash = fingerprint(token)
        return token


class BackupJobQuerySet(models.QuerySet):
    def watched(self):
        return self.filter(is_watched=True, source__device__is_active=True)


@audited(
    ignore=("first_at", "last_at", "last_ok_at", "last_state"),
    # Job tự có khi NAS báo lần đầu, không phải do người dùng thêm.
    created=False,
)
class BackupJob(models.Model):
    class State(models.TextChoices):
        OK = reading.OK, "Đạt"
        PARTIAL = reading.PARTIAL, "Thiếu một phần"
        FAILED = reading.FAILED, "Lỗi"

    source = models.ForeignKey(BackupSource, on_delete=models.CASCADE, related_name="jobs")
    name = models.CharField("tên job", max_length=200)
    is_watched = models.BooleanField("theo dõi job này", default=True)
    max_hours = models.PositiveIntegerField(
        "cảnh báo khi quá (giờ) không có kết quả",
        default=26,
        validators=[
            MinValueValidator(2, "Nhập từ 2 tới 800"),
            MaxValueValidator(800, "Nhập từ 2 tới 800"),
        ],
    )
    first_at = models.DateTimeField()
    last_at = models.DateTimeField()
    last_ok_at = models.DateTimeField(null=True, blank=True)
    last_state = models.CharField(max_length=10, choices=State.choices)

    objects = BackupJobQuerySet.as_manager()

    class Meta:
        verbose_name = "job backup"
        verbose_name_plural = "job backup"
        ordering = ["name"]
        constraints = [models.UniqueConstraint("source", Lower("name"), name="backup_job_once")]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("backup-job", args=[self.pk])

    @property
    def is_ok(self):
        return self.last_state == self.State.OK

    @property
    def due_at(self):
        """Quá lúc này mà chưa có kết quả mới thì cảnh báo."""
        return self.last_at + timedelta(hours=self.max_hours)

    def is_late(self, now=None):
        return (now or timezone.now()) > self.due_at


class BackupResult(models.Model):
    """Một tin đã nhận. Tin không đọc được thì không gắn job."""

    class State(models.TextChoices):
        OK = reading.OK, "Đạt"
        PARTIAL = reading.PARTIAL, "Thiếu một phần"
        FAILED = reading.FAILED, "Lỗi"
        UNREAD = reading.UNREAD, "Chưa đọc được"

    source = models.ForeignKey(BackupSource, on_delete=models.CASCADE, related_name="results")
    job = models.ForeignKey(
        BackupJob, on_delete=models.CASCADE, related_name="results", null=True, blank=True
    )
    state = models.CharField(max_length=10, choices=State.choices)
    text = models.TextField(blank=True)
    at = models.DateTimeField(db_index=True)

    class Meta:
        ordering = ["-at", "-id"]

    def __str__(self):
        return f"{self.job or self.source}, {self.get_state_display()}"
