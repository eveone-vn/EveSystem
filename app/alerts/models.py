from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone

from audit.tracking import audited
from inventory.models import Device, Site


def between(low, high):
    text = f"Nhập từ {low} tới {high}"
    return [MinValueValidator(low, text), MaxValueValidator(high, text)]


class Level(models.TextChoices):
    WARNING = "warning", "Cảnh báo"
    CRITICAL = "critical", "Khẩn cấp"


class Kind(models.TextChoices):
    ALL = "all", "Mất kết nối mọi địa điểm"
    SITE = "site", "Mất kết nối cả địa điểm"
    LOST = "lost", "Mất kết nối"
    CPU = "cpu", "CPU cao"
    RAM = "ram", "RAM cao"
    DISK = "disk", "Ổ đĩa gần đầy"
    STORAGE = "storage", "Ổ cứng, RAID"
    PART = "part", "Phần cứng"
    VPN = "vpn", "VPN bị ngắt"
    FLOW = "flow", "Lưu lượng lạ"
    REBOOT = "reboot", "Khởi động lại"
    UNREAD = "unread", "Không đọc được số liệu"
    NO_DATA = "no-data", "Không thu được số liệu"
    BACKUP = "backup", "Backup"
    UPS = "ups", "Bộ lưu điện"
    DHCP = "dhcp", "DHCP gần đầy"
    AD = "ad", "Active Directory"
    PORT = "port", "Cổng mạng"
    ACCESS = "access", "Truy cập thiết bị"
    LOGS = "logs", "Nguồn gửi nhật ký"


# Không xét từ số liệu của thiết bị.
OWN_RULES = (Kind.NO_DATA, Kind.BACKUP, Kind.ACCESS, Kind.LOGS)
# Chuyện đã xảy ra xong: báo một tin, không nhắc lại, không báo đã hết.
TOLD_ONCE = (Kind.REBOOT,)


class IncidentQuerySet(models.QuerySet):
    def open(self):
        return self.filter(ended_at=None)

    def urgent_first(self):
        """Khẩn cấp trước, chưa ai nhận trước, mới trước."""
        return self.order_by("level", models.F("acked_at").asc(nulls_first=True), "-started_at")


class Incident(models.Model):
    """Một sự cố, từ lúc phát hiện tới lúc hết. Bộ xét cảnh báo ghi, người dùng chỉ bấm Đã nhận."""

    Kind = Kind
    Level = Level

    kind = models.CharField("loại", max_length=20, choices=Kind.choices)
    level = models.CharField("mức", max_length=10, choices=Level.choices)
    # Chép tên lúc xảy ra. Sau này đổi tên, xoá thiết bị thì lịch sử vẫn đọc được.
    title = models.CharField("sự cố", max_length=300)
    device = models.ForeignKey(
        Device,
        verbose_name="thiết bị",
        on_delete=models.SET_NULL,
        related_name="incidents",
        null=True,
        blank=True,
    )
    site = models.ForeignKey(
        Site,
        verbose_name="địa điểm",
        on_delete=models.SET_NULL,
        related_name="incidents",
        null=True,
        blank=True,
    )
    # Tên ổ đĩa, tên bộ phận. Mỗi ổ đĩa là một sự cố riêng.
    item = models.CharField("mục", max_length=255, blank=True)
    # Các bộ phận đang hỏng. Thêm bộ phận mới thì báo lại.
    parts = models.JSONField("bộ phận", default=list, blank=True)
    # Lưu lượng lạ: các cổng cùng tăng lúc phát hiện, xem alerts/flows.py.
    flows = models.JSONField(default=list, db_default=[], blank=True, editable=False)
    # Số thiết bị phía sau cửa ngõ không kiểm tra được.
    behind = models.PositiveIntegerField("thiết bị phía sau", default=0)

    started_at = models.DateTimeField("bắt đầu", db_index=True)
    ended_at = models.DateTimeField("hết lúc", null=True, blank=True)
    acked_at = models.DateTimeField("nhận lúc", null=True, blank=True)
    acked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="người nhận",
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
    )
    # Tin đầu tiên đã đi. Chưa gửi tin nào thì lúc hết cũng không gửi tin phục hồi.
    alerted_at = models.DateTimeField(null=True, blank=True)
    reminders = models.PositiveIntegerField(default=0)
    remind_at = models.DateTimeField(null=True, blank=True)
    # Đang giữ lại, chưa báo: trong giờ bảo trì hoặc ngoài giờ làm việc.
    is_held = models.BooleanField(default=False)
    maintenance = models.ForeignKey(
        "Maintenance",
        verbose_name="cửa sổ bảo trì",
        on_delete=models.SET_NULL,
        related_name="incidents",
        null=True,
        blank=True,
    )
    task = models.ForeignKey(
        "work.Task",
        verbose_name="việc",
        on_delete=models.SET_NULL,
        related_name="incidents",
        null=True,
        blank=True,
    )
    had_task = models.BooleanField(default=False)

    objects = IncidentQuerySet.as_manager()

    class Meta:
        verbose_name = "sự cố"
        verbose_name_plural = "sự cố"
        ordering = ["-started_at", "-id"]
        constraints = [
            # Chạy trùng cũng không mở hai sự cố cho cùng một lỗi.
            models.UniqueConstraint(
                fields=["kind", "device", "site", "item"],
                condition=models.Q(ended_at=None),
                nulls_distinct=False,
                name="incident_open_once",
            )
        ]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("su-co-xem", args=[self.pk])

    @property
    def key(self):
        return (self.kind, self.device_id, self.site_id, self.item)

    @property
    def is_open(self):
        return self.ended_at is None

    @property
    def needs_ack(self):
        return self.is_open and not self.acked_at and self.kind not in TOLD_ONCE

    @property
    def is_critical(self):
        return self.level == Level.CRITICAL

    @property
    def chip(self):
        return "chip-danger" if self.is_critical else "chip-warning"

    @property
    def lasted(self):
        """Đã kéo dài bao nhiêu giây."""
        return max(0, ((self.ended_at or timezone.now()) - self.started_at).total_seconds())

    def tell(self, kind, text, at=None, user=None):
        """Thêm một dòng vào phần Diễn biến."""
        return self.events.create(kind=kind, text=text, at=at or timezone.now(), user=user)


class IncidentEvent(models.Model):
    class Kind(models.TextChoices):
        OPENED = "opened"
        RAISED = "raised"
        LOWERED = "lowered"
        SENT = "sent"
        FAILED = "failed"
        HELD = "held"
        ACKED = "acked"
        UNACKED = "unacked"
        TASK = "task"
        ENDED = "ended"

    LOOKS = {
        "opened": ("warning", "sign-bad"),
        "raised": ("warning", "sign-bad"),
        "lowered": ("down", ""),
        "sent": ("send", "sign-info"),
        "failed": ("warning", "sign-warn"),
        "held": ("pause", ""),
        "acked": ("check", "sign-ok"),
        "unacked": ("bell", ""),
        "task": ("work", "sign-info"),
        "ended": ("check", "sign-ok"),
    }

    incident = models.ForeignKey(Incident, on_delete=models.CASCADE, related_name="events")
    at = models.DateTimeField()
    kind = models.CharField(max_length=10, choices=Kind.choices)
    text = models.CharField(max_length=500)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", null=True, blank=True
    )

    class Meta:
        ordering = ["at", "id"]

    def __str__(self):
        return self.text

    @property
    def icon(self):
        return self.LOOKS[self.kind][0]

    @property
    def look(self):
        return self.LOOKS[self.kind][1]


class Message(models.Model):
    """Một tin gửi đi, có thể gồm nhiều sự cố của cùng địa điểm."""

    class Kind(models.TextChoices):
        ALERT = "alert", "Cảnh báo"
        REMINDER = "reminder", "Nhắc lại"
        RECOVERY = "recovery", "Đã hết"
        MORNING = "morning", "Tin sáng"
        SECURITY = "security", "Bảo mật"
        CHANGE = "change", "Thay đổi cấu hình"

    kind = models.CharField(max_length=10, choices=Kind.choices)
    site = models.ForeignKey(Site, on_delete=models.SET_NULL, null=True, blank=True)
    incidents = models.ManyToManyField(Incident, related_name="messages", blank=True)
    # Chờ tới lúc này để gộp thêm sự cố cùng địa điểm.
    due_at = models.DateTimeField()
    # Đã chốt nội dung, giao cho container gui-tin.
    released_at = models.DateTimeField(null=True, blank=True, db_index=True)
    subject = models.CharField(max_length=300, blank=True)
    text = models.TextField(blank=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.subject or self.get_kind_display()


class PopUp(models.Model):
    """Mỗi người muốn hộp cảnh báo tự hiện cho mức nào. Chưa đặt thì hiện cả hai mức."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="alert_pop_up"
    )
    only_critical = models.BooleanField("chỉ hiện mức Khẩn cấp", default=False)

    class Meta:
        verbose_name = "cách hiện cảnh báo"
        verbose_name_plural = "cách hiện cảnh báo"

    def __str__(self):
        return f"cách hiện cảnh báo của {self.user}"


@audited()
class Maintenance(models.Model):
    """Giờ bảo trì của một thiết bị hoặc cả địa điểm. Sự cố vẫn được ghi, chỉ không gửi tin."""

    device = models.ForeignKey(
        Device, verbose_name="thiết bị", on_delete=models.CASCADE, null=True, blank=True
    )
    site = models.ForeignKey(
        Site, verbose_name="địa điểm", on_delete=models.CASCADE, null=True, blank=True
    )
    starts_at = models.DateTimeField("bắt đầu")
    ends_at = models.DateTimeField("kết thúc", db_index=True)
    reason = models.CharField("lý do", max_length=200)
    # Trống là đặt trước v0.1.8.
    by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="người đặt",
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        editable=False,
    )

    class Meta:
        verbose_name = "giờ bảo trì"
        verbose_name_plural = "giờ bảo trì"
        ordering = ["starts_at"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(device=None, site__isnull=False)
                | models.Q(device__isnull=False, site=None),
                name="maintenance_one_target",
            ),
            models.CheckConstraint(
                condition=models.Q(ends_at__gt=models.F("starts_at")), name="maintenance_in_order"
            ),
        ]

    def __str__(self):
        return self.target

    @property
    def target(self):
        return self.device.name if self.device else f"Cả địa điểm {self.site}"

    @property
    def is_now(self):
        return self.starts_at <= timezone.now() < self.ends_at


@audited()
class AlertSettings(models.Model):
    """Ngưỡng mặc định, chỉ có một dòng."""

    main_seconds = models.PositiveIntegerField(
        "mất kết nối tường lửa, router, switch, máy chủ, lưu trữ",
        default=90,
        validators=between(60, 3600),
    )
    minor_minutes = models.PositiveIntegerField(
        "mất kết nối Wi-Fi, camera, máy in, thiết bị khác",
        default=5,
        validators=between(1, 60),
    )
    cpu = models.PositiveIntegerField("CPU, mức Cảnh báo", default=90, validators=between(1, 99))
    ram = models.PositiveIntegerField("RAM, mức Cảnh báo", default=90, validators=between(1, 99))
    disk_warning = models.PositiveIntegerField(
        "ổ đĩa, mức Cảnh báo", default=80, validators=between(1, 99)
    )
    disk_critical = models.PositiveIntegerField(
        "ổ đĩa, mức Khẩn cấp", default=90, validators=between(2, 100)
    )
    has_flow = models.BooleanField("báo lưu lượng lạ", default=True, db_default=True)
    flow_times = models.PositiveIntegerField(
        "lưu lượng lạ, gấp mấy lần mức thường",
        default=3,
        db_default=3,
        validators=between(2, 50),
    )
    # Cổng ít dùng thì vài Mbps đã gấp nhiều lần mức thường, dưới mức này không báo.
    flow_floor = models.PositiveIntegerField(
        "lưu lượng lạ, mức sàn (Mbps)", default=20, db_default=20, validators=between(1, 10_000)
    )
    ups_load = models.PositiveIntegerField(
        "tải của UPS, mức Cảnh báo", default=80, db_default=80, validators=between(1, 150)
    )
    dhcp_warning = models.PositiveIntegerField(
        "DHCP, mức Cảnh báo", default=85, db_default=85, validators=between(1, 99)
    )
    dhcp_critical = models.PositiveIntegerField(
        "DHCP, mức Khẩn cấp", default=95, db_default=95, validators=between(2, 100)
    )
    ad_locked = models.PositiveIntegerField(
        "số tài khoản AD bị khoá", default=5, db_default=5, validators=between(1, 1000)
    )
    has_port_full = models.BooleanField("báo cổng gần đầy", default=True, db_default=True)
    port_full = models.PositiveIntegerField(
        "cổng gần đầy (%)", default=90, db_default=90, validators=between(10, 100)
    )
    has_port_errors = models.BooleanField("báo cổng nhiều lỗi", default=True, db_default=True)
    port_errors = models.PositiveIntegerField(
        "gói lỗi mỗi phút", default=60, db_default=60, validators=between(1, 100_000)
    )
    has_login = models.BooleanField("báo đăng nhập từ máy lạ", default=True, db_default=True)
    has_guess = models.BooleanField("báo thử sai mật khẩu", default=True, db_default=True)
    has_edit = models.BooleanField("báo đổi cấu hình", default=True, db_default=True)
    has_source = models.BooleanField("báo nguồn lạ gửi nhật ký", default=True, db_default=True)
    has_burst = models.BooleanField("báo nhật ký tăng vọt", default=True, db_default=True)

    class Meta:
        verbose_name = "ngưỡng cảnh báo"
        verbose_name_plural = "ngưỡng cảnh báo"

    def __str__(self):
        return "mặc định"

    @classmethod
    def load(cls):
        return cls.objects.filter(pk=1).first() or cls(pk=1)


@audited()
class NormalFlow(models.Model):
    """Super Admin đã bấm Bình thường: lưu lượng tới mức này thì không phải là lạ."""

    device = models.ForeignKey(
        Device, verbose_name="thiết bị", on_delete=models.CASCADE, related_name="+"
    )
    port = models.CharField("cổng", max_length=255)
    way = models.CharField("chiều", max_length=3)
    bps = models.FloatField("mức bình thường (bps)")
    at = models.DateTimeField(default=timezone.now)
    by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        verbose_name = "mức lưu lượng bình thường"
        verbose_name_plural = "mức lưu lượng bình thường"

    def __str__(self):
        return f"{self.device}, cổng {self.port}"


@audited()
class DeviceThreshold(models.Model):
    """Ngưỡng riêng của một thiết bị, dùng thay ngưỡng mặc định."""

    class Metric(models.TextChoices):
        LOST = "lost", "Mất kết nối"
        CPU = "cpu", "CPU"
        RAM = "ram", "RAM"
        DISK = "disk", "Ổ đĩa, datastore, volume"
        DHCP = "dhcp", "DHCP"

    device = models.ForeignKey(
        Device, verbose_name="thiết bị", on_delete=models.CASCADE, related_name="thresholds"
    )
    metric = models.CharField("số liệu", max_length=10, choices=Metric.choices)
    is_muted = models.BooleanField("không báo số liệu này", default=False)
    seconds = models.PositiveIntegerField(
        "không trả lời trong (giây)", null=True, blank=True, validators=between(60, 3600)
    )
    warning = models.PositiveIntegerField(
        "Cảnh báo từ (%)", null=True, blank=True, validators=between(1, 99)
    )
    critical = models.PositiveIntegerField(
        "Khẩn cấp từ (%)", null=True, blank=True, validators=between(2, 100)
    )
    reason = models.CharField("lý do", max_length=200)

    class Meta:
        verbose_name = "ngưỡng riêng"
        verbose_name_plural = "ngưỡng riêng"
        ordering = ["device__name", "metric"]
        constraints = [
            models.UniqueConstraint(
                fields=["device", "metric"],
                name="threshold_once_per_metric",
                violation_error_message="Thiết bị này đã có ngưỡng riêng cho số liệu này",
            )
        ]

    def __str__(self):
        return f"{self.device}, {self.get_metric_display()}"

    @property
    def summary(self):
        if self.is_muted:
            return "Không báo"
        if self.metric == self.Metric.LOST:
            return f"Không trả lời {self.seconds} giây"
        if self.metric in (self.Metric.DISK, self.Metric.DHCP):
            return f"Cảnh báo từ {self.warning}%, Khẩn cấp từ {self.critical}%"
        return f"Cảnh báo khi trên {self.warning}%"
