from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from audit.tracking import audited
from brain.models import Document
from inventory.models import Device, Site
from work.models import Task


class Level(models.TextChoices):
    CRITICAL = "critical", "Nghiêm trọng"
    HIGH = "high", "Cao"
    MEDIUM = "medium", "Trung bình"
    LOW = "low", "Thấp"


# Số ngày để xử lý, tính từ hôm phát hiện. Đổi được trên từng phát hiện.
DAYS_TO_FIX = {Level.CRITICAL: 0, Level.HIGH: 7, Level.MEDIUM: 30, Level.LOW: 90}


class Source(models.TextChoices):
    PATCH = "patch", "Bản vá"
    SCAN = "scan", "Quét"
    CONFIG = "config", "Cấu hình"
    AD = "ad", "Active Directory"


class State(models.TextChoices):
    OPEN = "open", "Cần xử lý"
    WAITING = "waiting", "Chờ xác nhận"
    ACCEPTED = "accepted", "Chấp nhận rủi ro"
    FIXED = "fixed", "Đã sửa"
    HARMLESS = "harmless", "Không ảnh hưởng"


CLOSED = (State.FIXED, State.HARMLESS)


class FindingQuerySet(models.QuerySet):
    def by_level(self):
        order = [models.When(level=level, then=index) for index, level in enumerate(Level.values)]
        return self.annotate(weight=models.Case(*order, output_field=models.IntegerField()))


class Finding(models.Model):
    """Một điểm yếu tìm thấy. Lần sau gặp lại thì cập nhật dòng này, không thêm dòng mới."""

    # Nguồn, thiết bị, loại lỗi. Cùng khoá là cùng một phát hiện.
    key = models.CharField(max_length=200, unique=True)
    source = models.CharField("nguồn", max_length=10, choices=Source.choices)
    level = models.CharField("mức", max_length=10, choices=Level.choices)
    title = models.CharField("phát hiện", max_length=200)
    device = models.ForeignKey(
        Device,
        verbose_name="thiết bị",
        on_delete=models.PROTECT,
        related_name="findings",
        null=True,
    )
    # Dùng khi không gắn với thiết bị nào trong danh mục, ví dụ một IP lạ.
    place = models.CharField("ở đâu", max_length=100, blank=True)
    why = models.TextField("vì sao nguy hiểm", blank=True)
    evidence = models.TextField("bằng chứng", blank=True)
    fix = models.TextField("cách sửa", blank=True)
    link = models.URLField("nguồn tài liệu", max_length=300, blank=True)
    # Đổi khi có dữ kiện mới, ví dụ đổi firmware. Mục đã đóng chỉ mở lại khi dấu này đổi.
    mark = models.CharField(max_length=200, blank=True)

    state = models.CharField(
        "trạng thái", max_length=10, choices=State.choices, default=State.OPEN, db_index=True
    )
    due_on = models.DateField("hạn")
    first_seen = models.DateTimeField("phát hiện lúc")
    last_seen = models.DateTimeField("thấy lần cuối")
    reason = models.CharField("lý do", max_length=300, blank=True)
    review_on = models.DateField("ngày xem lại", null=True)
    task = models.ForeignKey(
        Task, verbose_name="việc", on_delete=models.SET_NULL, related_name="findings", null=True
    )

    objects = FindingQuerySet.as_manager()

    class Meta:
        verbose_name = "phát hiện bảo mật"
        verbose_name_plural = "phát hiện bảo mật"
        ordering = ["due_on", "pk"]

    def __str__(self):
        return f"{self.title}, {self.where}"

    def get_absolute_url(self):
        return reverse("phat-hien", args=[self.pk])

    @property
    def where(self):
        return self.device.name if self.device else self.place

    @property
    def is_closed(self):
        return self.state in CLOSED

    @property
    def is_late(self):
        return self.state == State.OPEN and self.due_on < timezone.localdate()

    def tell(self, text, at, user=None):
        self.events.create(text=text[:400], at=at, user=user)


class FindingEvent(models.Model):
    """Lịch sử một phát hiện, chỉ thêm."""

    finding = models.ForeignKey(Finding, on_delete=models.CASCADE, related_name="events")
    text = models.CharField(max_length=400)
    at = models.DateTimeField()
    # Trống nghĩa là EveSystem tự ghi.
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", null=True
    )

    class Meta:
        verbose_name = "diễn biến phát hiện"
        verbose_name_plural = "diễn biến phát hiện"
        ordering = ["-at", "-pk"]

    def __str__(self):
        return self.text


class Feed(models.Model):
    """Danh sách công khai tải từ Internet, giữ bản mới nhất. Không gửi gì của công ty đi."""

    name = models.CharField(max_length=40, primary_key=True)
    data = models.JSONField(default=list)
    fetched_at = models.DateTimeField(null=True)
    tried_at = models.DateTimeField(null=True)
    error = models.CharField(max_length=200, blank=True)

    class Meta:
        verbose_name = "danh sách bản vá"
        verbose_name_plural = "danh sách bản vá"

    def __str__(self):
        return self.name


class ScanSettings(models.Model):
    """Khung giờ được quét, chỉ có một dòng. Không ghi gì thì chưa được quét giờ nào."""

    days = models.JSONField("ngày trong tuần", default=list)
    start = models.TimeField("từ", null=True)
    end = models.TimeField("tới", null=True)
    # Công tắc chung: tắt thì lượt đang chạy dừng, không lượt nào được bắt đầu.
    is_on = models.BooleanField("cho phép bộ quét chạy", default=True)

    class Meta:
        verbose_name = "khung giờ quét"
        verbose_name_plural = "khung giờ quét"

    def __str__(self):
        return "Khung giờ quét"

    @classmethod
    def load(cls):
        return cls.objects.filter(pk=1).first() or cls(pk=1)


class Repeat(models.TextChoices):
    NEVER = "", "Không tự quét"
    WEEK = "week", "Hằng tuần"
    MONTH = "month", "Hằng tháng"


class Depth(models.TextChoices):
    QUICK = "quick", "Quét thường"
    DEEP = "deep", "Quét sâu"


@audited()
class ScanRange(models.Model):
    """Dải mạng nội bộ được quét, kèm văn bản đồng ý."""

    network = models.CharField("dải mạng", max_length=18, unique=True)
    site = models.ForeignKey(
        Site,
        verbose_name="địa điểm",
        on_delete=models.PROTECT,
        related_name="scan_ranges",
        null=True,
        blank=True,
    )
    # Tài liệu bị xoá thì mất căn cứ, dải này thôi được quét.
    consent = models.ForeignKey(
        Document,
        verbose_name="văn bản đồng ý",
        on_delete=models.SET_NULL,
        related_name="+",
        null=True,
        blank=True,
    )
    signed_by = models.CharField("người ký", max_length=100, blank=True)
    valid_until = models.DateField("đồng ý tới ngày", null=True, blank=True)
    is_active = models.BooleanField("cho phép quét", default=True)
    # Chạy ở lần mở khung giờ đầu tiên của tuần hoặc của tháng.
    repeat = models.CharField(
        "tự quét", max_length=5, choices=Repeat.choices, default=Repeat.NEVER, blank=True
    )
    depth = models.CharField("kiểu quét", max_length=5, choices=Depth.choices, default=Depth.QUICK)

    class Meta:
        verbose_name = "dải được quét"
        verbose_name_plural = "dải được quét"
        ordering = ["pk"]

    def __str__(self):
        return self.network


@audited()
class ScanExclusion(models.Model):
    """IP hoặc dải không bao giờ quét, ví dụ máy chấm công, máy in dễ treo."""

    network = models.CharField("IP hoặc dải", max_length=18, unique=True)
    reason = models.CharField("lý do", max_length=150)

    class Meta:
        verbose_name = "IP loại trừ"
        verbose_name_plural = "IP loại trừ"
        ordering = ["pk"]

    def __str__(self):
        return self.network
