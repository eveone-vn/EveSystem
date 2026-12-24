import ipaddress
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from inventory.models import Device
from security.models import ScanRange

KEEP = timedelta(days=365)
# Mỗi khối 256 địa chỉ, bằng số IP nhiều nhất bộ quét nhận cho một lượt dò máy.
BLOCK = 256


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
    tries = models.PositiveSmallIntegerField(default=0)
    note = models.CharField(max_length=300, blank=True)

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

    scan = models.ForeignKey(Scan, on_delete=models.CASCADE, related_name="hosts")
    ip = models.GenericIPAddressField(protocol="IPv4")
    device = models.ForeignKey(Device, on_delete=models.SET_NULL, related_name="+", null=True)
    state = models.CharField(max_length=10, choices=State.choices, default=State.FOUND)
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
