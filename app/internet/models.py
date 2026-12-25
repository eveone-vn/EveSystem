import ipaddress
from datetime import time, timedelta

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from audit.tracking import audited

NAMES = {
    "1.1.1.1": "Cloudflare",
    "8.8.8.8": "Google",
    "9.9.9.9": "Quad9",
}
# Biểu đồ vẽ rõ nhất với ba đường.
MOST_TARGETS = 3
# Mỗi lượt dùng hết đường truyền trong nửa phút, đo liên tiếp là tự làm nghẽn mạng công ty.
GAP = timedelta(minutes=10)
MOST_MBPS = 100_000


def usual_targets():
    return list(NAMES)


def is_outside(text):
    """Địa chỉ nằm ngoài Internet. Không cho nhập IP nội bộ, IP dành riêng."""
    try:
        address = ipaddress.IPv4Address(text)
    except ValueError:
        return False
    return address.is_global and not address.is_multicast


@audited(ignore=("servers", "listed_at"))
class NetSettings(models.Model):
    """Cách đo Internet, chỉ có một dòng."""

    targets = models.JSONField("nơi ping tới", default=usual_targets)
    is_on = models.BooleanField("đo tốc độ theo lịch", default=True)
    first_at = models.TimeField("lượt đầu", default=time(6, 30))
    second_at = models.TimeField("lượt sau", default=time(12, 30), null=True, blank=True)
    # Trống là tự chọn máy chủ trả lời nhanh nhất.
    server = models.PositiveIntegerField("máy chủ đo", null=True, blank=True)
    plan_down = models.PositiveIntegerField(
        "gói cước, tải xuống (Mbps)",
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(MOST_MBPS)],
    )
    plan_up = models.PositiveIntegerField(
        "gói cước, tải lên (Mbps)",
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(MOST_MBPS)],
    )
    # Danh sách máy chủ của LibreSpeed, container đo tải về: [[mã, tên]].
    servers = models.JSONField(default=list, editable=False)
    listed_at = models.DateTimeField(null=True, editable=False)

    class Meta:
        verbose_name = "cách đo Internet"
        verbose_name_plural = "cách đo Internet"

    def __str__(self):
        return "Internet"

    @classmethod
    def load(cls):
        return cls.objects.filter(pk=1).first() or cls(pk=1)

    @property
    def times(self):
        return sorted({at for at in (self.first_at, self.second_at) if at})

    def name_of(self, address):
        """Tên để hiện ra màn hình lớn, nơi không được hiện IP."""
        if address in NAMES:
            return NAMES[address]
        return f"Đích {self.targets.index(address) + 1}" if address in self.targets else "Đích cũ"


class SpeedTest(models.Model):
    class State(models.TextChoices):
        WAITING = "waiting", "Đang chờ"
        RUNNING = "running", "Đang đo"
        DONE = "done", "Đo xong"
        FAILED = "failed", "Không đo được"

    BUSY = (State.WAITING, State.RUNNING)

    state = models.CharField(max_length=10, choices=State.choices, default=State.WAITING)
    # Trống là chạy theo lịch.
    by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    started_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    # Mbps, ms.
    down = models.FloatField(null=True, blank=True)
    up = models.FloatField(null=True, blank=True)
    ping = models.FloatField(null=True, blank=True)
    jitter = models.FloatField(null=True, blank=True)
    server = models.CharField(max_length=120, blank=True)
    error = models.CharField(max_length=200, blank=True)

    class Meta:
        verbose_name = "lượt đo tốc độ"
        verbose_name_plural = "lượt đo tốc độ"
        ordering = ["-created_at", "-pk"]
        constraints = [
            # Hai lượt cùng lúc thì chia nhau đường truyền, cả hai kết quả đều sai.
            models.UniqueConstraint(
                models.Value(1),
                condition=models.Q(state__in=("waiting", "running")),
                name="speed_test_one_at_a_time",
            )
        ]

    def __str__(self):
        return f"Đo tốc độ {timezone.localtime(self.created_at):%H:%M %d/%m/%Y}"

    @property
    def is_busy(self):
        return self.state in self.BUSY


def latest():
    """Lượt đo xong gần nhất."""
    return SpeedTest.objects.filter(state=SpeedTest.State.DONE).first()


def wait_left(now):
    """Còn bao lâu nữa mới được đo tiếp, None là đo được ngay."""
    last = SpeedTest.objects.first()
    left = last.created_at + GAP - now if last else timedelta(0)
    return left if left > timedelta(0) else None
