import uuid
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from inventory.models import Device


class ConfigCopyQuerySet(models.QuerySet):
    def unexplained(self):
        """Cấu hình đã đổi mà không khớp phiếu nào, chưa có người xem."""
        return self.filter(change=None, reviewed_at=None, is_first=False)


class ConfigCopy(models.Model):
    """Một bản cấu hình. Chỉ có dòng mới khi khác bản trước, file mã hoá nằm ngoài cơ sở dữ liệu."""

    KEEP = timedelta(days=365)

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    device = models.ForeignKey(
        Device, verbose_name="thiết bị", on_delete=models.PROTECT, related_name="configs"
    )
    # Bản chữ thì so sánh được. File nhị phân, ví dụ backup của UniFi Controller, chỉ lưu giữ.
    is_text = models.BooleanField(default=True)
    platform = models.CharField(max_length=20, blank=True)
    file_name = models.CharField("tên file", max_length=150, blank=True)
    note = models.CharField("ghi chú", max_length=200, blank=True)
    taken_at = models.DateTimeField("lấy lúc", default=timezone.now)
    # Các đêm sau không đổi gì thì chỉ dời mốc này, không thêm dòng.
    last_seen = models.DateTimeField("còn đúng tới", default=timezone.now)
    digest = models.CharField(max_length=64)
    size = models.PositiveIntegerField("dung lượng")
    is_first = models.BooleanField(default=False)
    added = models.PositiveIntegerField("số dòng thêm", default=0)
    removed = models.PositiveIntegerField("số dòng bỏ", default=0)
    secrets = models.PositiveIntegerField("số bí mật đổi", default=0)
    change = models.ForeignKey(
        "changes.Change",
        verbose_name="phiếu thay đổi",
        on_delete=models.SET_NULL,
        related_name="configs",
        null=True,
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", null=True
    )
    reviewed_at = models.DateTimeField("đã xem lúc", null=True)
    # Bản ghim không bao giờ tự xoá.
    is_pinned = models.BooleanField("ghim", default=False)
    pin_note = models.CharField("ghi chú khi ghim", max_length=200, blank=True)

    objects = ConfigCopyQuerySet.as_manager()

    class Meta:
        verbose_name = "bản cấu hình"
        verbose_name_plural = "bản cấu hình"
        ordering = ["-taken_at"]
        indexes = [models.Index(fields=["device", "-taken_at"], name="config_newest")]

    def __str__(self):
        return f"cấu hình {self.device} lúc {timezone.localtime(self.taken_at):%H:%M %d/%m/%Y}"

    def get_absolute_url(self):
        return f"{reverse('cau-hinh', args=[self.device_id])}?moi={self.pk}"

    @property
    def what_changed(self):
        """Ví dụ: Thêm 2 dòng, bỏ 1 dòng."""
        if self.is_first:
            return "Bản đầu tiên"
        parts = [
            f"{word} {count} {unit}"
            for word, count, unit in (
                ("thêm", self.added, "dòng"),
                ("bỏ", self.removed, "dòng"),
                ("đổi", self.secrets, "bí mật"),
            )
            if count
        ]
        text = ", ".join(parts) or "file khác bản trước"
        return text[0].upper() + text[1:]

    @property
    def needs_look(self):
        return self.change_id is None and self.reviewed_at is None and not self.is_first


class RestoreFile(models.Model):
    """File khôi phục nguyên thiết bị đi kèm một bản cấu hình. Nội dung nằm ở file mã hoá .kp."""

    copy = models.OneToOneField(
        ConfigCopy, primary_key=True, on_delete=models.CASCADE, related_name="restore"
    )
    taken_at = models.DateTimeField("lấy lúc", default=timezone.now)
    model = models.CharField("model", max_length=80, blank=True)
    firmware = models.CharField("firmware", max_length=80, blank=True)
    serial = models.CharField("số serial", max_length=80, blank=True)
    size = models.PositiveIntegerField("dung lượng")

    class Meta:
        verbose_name = "file khôi phục"
        verbose_name_plural = "file khôi phục"

    def __str__(self):
        return f"file khôi phục của {self.copy}"


class ConfigText(models.Model):
    """Bản cấu hình mới nhất đã ẩn mọi bí mật, để tìm trong Second Brain.

    Bản gốc vẫn chỉ nằm trong file mã hoá. Chỗ nào chỉ nghi ngờ thì cả dòng đã bị che.
    """

    MOST = 300_000

    device = models.OneToOneField(
        Device, primary_key=True, on_delete=models.CASCADE, related_name="config_text"
    )
    copy = models.ForeignKey(ConfigCopy, on_delete=models.CASCADE, related_name="+")
    text = models.TextField()
    is_cut = models.BooleanField(default=False)

    class Meta:
        verbose_name = "cấu hình đã ẩn bí mật"
        verbose_name_plural = "cấu hình đã ẩn bí mật"

    def __str__(self):
        return f"cấu hình {self.device}"


class ConfigRunQuerySet(models.QuerySet):
    def waiting(self):
        return self.filter(done_at=None)


class ConfigRun(models.Model):
    """Một lần đọc thiết bị. Trang web ghi yêu cầu, container doc-cau-hinh làm rồi ghi kết quả.

    v0.1.3 chạy lệnh trên thiết bị cũng tạo dòng này trước, sau khi chạy, rồi xem is_good.
    """

    class What(models.TextChoices):
        CONFIG = "cau-hinh", "Cấu hình"
        ARP = "arp", "Bảng ARP"

    class Why(models.TextChoices):
        NIGHT = "dem", "Mỗi đêm"
        HAND = "tay", "Bấm tay"
        BEFORE = "truoc", "Trước thay đổi"
        AFTER = "sau", "Sau thay đổi"
        LOGIN = "dang-nhap", "Có người đăng nhập"
        EDIT = "thay-doi", "Thấy thay đổi"
        ALL = "ca-loat", "Backup tất cả"

    # Có người đang chờ lần đọc này để làm tiếp.
    URGENT = (Why.BEFORE, Why.HAND, Why.LOGIN)

    class Result(models.TextChoices):
        NEW = "moi", "Có bản mới"
        SAME = "giong", "Không đổi"
        ERROR = "loi", "Lỗi"

    # Quá thời gian này chưa có kết quả là container doc-cau-hinh đã dừng.
    LATE = timedelta(minutes=10)

    device = models.ForeignKey(
        Device, verbose_name="thiết bị", on_delete=models.CASCADE, related_name="config_runs"
    )
    what = models.CharField(max_length=10, choices=What.choices, default=What.CONFIG)
    why = models.CharField(max_length=10, choices=Why.choices)
    change = models.ForeignKey(
        "changes.Change", on_delete=models.CASCADE, related_name="runs", null=True
    )
    # Phiên kết nối cần backup trước, sau.
    session = models.ForeignKey(
        "connect.Session", on_delete=models.CASCADE, related_name="config_runs", null=True
    )
    asked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", null=True
    )
    asked_at = models.DateTimeField(default=timezone.now)
    done_at = models.DateTimeField(null=True)
    result = models.CharField(max_length=10, choices=Result.choices, blank=True)
    error = models.CharField(max_length=300, blank=True)
    # Đọc cấu hình đạt nhưng chưa lấy được file khôi phục, lý do.
    restore_error = models.CharField(max_length=300, blank=True)
    # Bản khớp với cấu hình lúc đọc: bản mới, hoặc bản cũ nếu không đổi gì.
    copy = models.ForeignKey(ConfigCopy, on_delete=models.SET_NULL, related_name="runs", null=True)

    objects = ConfigRunQuerySet.as_manager()

    class Meta:
        verbose_name = "lần đọc cấu hình"
        verbose_name_plural = "lần đọc cấu hình"
        ordering = ["-id"]
        indexes = [
            models.Index(fields=["device", "-asked_at"], name="config_run_newest"),
            models.Index(
                fields=["asked_at"], name="config_run_waiting", condition=models.Q(done_at=None)
            ),
        ]

    def __str__(self):
        return f"{self.get_what_display()} {self.device}"

    @property
    def is_good(self):
        return self.result in (self.Result.NEW, self.Result.SAME)

    @property
    def is_late(self):
        return self.done_at is None and timezone.now() - self.asked_at > self.LATE
