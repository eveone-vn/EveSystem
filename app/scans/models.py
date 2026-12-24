import ipaddress
from datetime import datetime, timedelta

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from accounts.seal import SealBroken, seal, unseal
from audit.tracking import audited
from inventory.models import Device
from security.models import Depth, ScanRange

KEEP = timedelta(days=365)
# Mỗi khối 256 địa chỉ, bằng số IP nhiều nhất bộ quét nhận cho một lượt dò máy.
BLOCK = 256
GREENBONE_KEY = "eve.greenbone-key"


@audited(
    ignore=("asked_at", "checked_at", "error", "feed"),
    secret=("sealed_password",),
)
class Greenbone(models.Model):
    """VM Greenbone dùng để quét sâu, nhiều nhất một dòng."""

    host = models.GenericIPAddressField("IP của VM Greenbone", protocol="IPv4")
    port = models.PositiveIntegerField("cổng", default=9390)
    # SHA-256 của chứng chỉ, khớp thì EveSystem mới gửi mật khẩu.
    mark = models.CharField("vân tay chứng chỉ", max_length=64)
    username = models.CharField("tài khoản", max_length=60)
    sealed_password = models.TextField("mật khẩu")

    # Lần thử kết nối gần nhất. Web đặt asked_at, canh-bao trả lời rồi xoá đi.
    asked_at = models.DateTimeField(null=True, editable=False)
    checked_at = models.DateTimeField(null=True, editable=False)
    error = models.CharField(max_length=300, blank=True, editable=False)
    feed = models.CharField(max_length=20, blank=True, editable=False)

    class Meta:
        verbose_name = "kết nối Greenbone"
        verbose_name_plural = "kết nối Greenbone"

    def __str__(self):
        return self.host

    @classmethod
    def load(cls):
        return cls.objects.first()

    def set_password(self, password):
        self.sealed_password = seal(password.encode(), "greenbone", GREENBONE_KEY)

    @property
    def link(self):
        """Thông tin giao cho bộ quét. None khi DJANGO_SECRET_KEY đã đổi nên phải nhập lại."""
        try:
            password = unseal(self.sealed_password, "greenbone", GREENBONE_KEY).decode()
        except SealBroken:
            return None
        return {
            "host": self.host,
            "port": self.port,
            "mark": self.mark,
            "user": self.username,
            "password": password,
        }

    @property
    def feed_day(self):
        """Ngày của dữ liệu lỗ hổng, ví dụ 202610050609."""
        try:
            return datetime.strptime(self.feed[:8], "%Y%m%d").date()
        except ValueError:
            return None


class Scan(models.Model):
    """Một lần quét một dải: dò máy đang bật theo từng khối, rồi xem cổng từng nhóm máy."""

    class State(models.TextChoices):
        WAITING = "waiting", "Đang chờ"
        RUNNING = "running", "Đang quét"
        STOPPING = "stopping", "Đang dừng"
        DONE = "done", "Đã xong"
        STOPPED = "stopped", "Đã dừng"
        FAILED = "failed", "Bị lỗi"

    ACTIVE = (State.WAITING, State.RUNNING, State.STOPPING)

    range = models.ForeignKey(ScanRange, on_delete=models.SET_NULL, related_name="scans", null=True)
    # Chép lại, dải bị bỏ thì vẫn biết đã quét gì.
    network = models.CharField("dải mạng", max_length=18)
    depth = models.CharField("kiểu quét", max_length=5, choices=Depth.choices, default=Depth.QUICK)
    state = models.CharField(max_length=10, choices=State.choices, default=State.WAITING)
    # Trống nghĩa là chạy theo lịch.
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", null=True
    )
    created_at = models.DateTimeField()
    started_at = models.DateTimeField(null=True)
    ended_at = models.DateTimeField(null=True)
    blocks_done = models.PositiveIntegerField(default=0)
    # Lượt đang giao cho bộ quét. Khởi động lại canh-bao thì đọc lại từ đây.
    job = models.CharField(max_length=40, blank=True)
    job_kind = models.CharField(max_length=10, blank=True)
    job_hosts = models.JSONField(default=list)
    job_percent = models.PositiveSmallIntegerField(default=0)
    tries = models.PositiveSmallIntegerField(default=0)
    note = models.CharField(max_length=300, blank=True)
    # Vì sao có máy không quét sâu được, giữ tới lúc kết thúc.
    deep_error = models.CharField(max_length=300, blank=True)

    class Meta:
        verbose_name = "lần quét"
        verbose_name_plural = "lần quét"
        ordering = ["-created_at", "-pk"]
        constraints = [
            # Bấm Quét ngay hai lần liền không thành hai lượt.
            models.UniqueConstraint(
                fields=["range"],
                condition=Q(state__in=("waiting", "running", "stopping")),
                name="one_active_scan_per_range",
            )
        ]

    def __str__(self):
        return self.network

    def get_absolute_url(self):
        return reverse("lan-quet", args=[self.pk])

    @property
    def is_active(self):
        return self.state in self.ACTIVE

    @property
    def size(self):
        return ipaddress.ip_network(self.network).num_addresses

    @property
    def tried(self):
        """Đã đi qua bao nhiêu địa chỉ, gồm cả địa chỉ bị loại trừ."""
        return min(self.blocks_done * BLOCK, self.size)


class ScanHost(models.Model):
    """Một máy trả lời trong lần quét."""

    class State(models.TextChoices):
        FOUND = "found", "Chờ xem cổng"
        DONE = "done", "Đã xem"
        PARTIAL = "partial", "Xem chưa hết"
        SILENT = "silent", "Không thấy cổng mở"
        REFUSED = "refused", "Không được quét"
        FAILED = "failed", "Bị lỗi"

    class Deep(models.TextChoices):
        NOT_YET = "", "Chưa quét sâu"
        DONE = "done", "Đã quét sâu"
        REFUSED = "refused", "Không được quét sâu"
        FAILED = "failed", "Quét sâu bị lỗi"

    scan = models.ForeignKey(Scan, on_delete=models.CASCADE, related_name="hosts")
    ip = models.GenericIPAddressField(protocol="IPv4")
    device = models.ForeignKey(Device, on_delete=models.SET_NULL, related_name="+", null=True)
    state = models.CharField(max_length=10, choices=State.choices, default=State.FOUND)
    deep = models.CharField(max_length=10, choices=Deep.choices, default=Deep.NOT_YET, blank=True)
    ports = models.JSONField(default=list)
    found = models.PositiveSmallIntegerField("số điểm yếu", default=0)

    class Meta:
        verbose_name = "máy trong lần quét"
        verbose_name_plural = "máy trong lần quét"
        ordering = ["ip"]
        constraints = [models.UniqueConstraint(fields=["scan", "ip"], name="scan_host_once")]

    def __str__(self):
        return self.device.name if self.device else self.ip


def drop_old(now=None):
    old = (now or timezone.now()) - KEEP
    Scan.objects.exclude(state__in=Scan.ACTIVE).filter(created_at__lt=old).delete()
