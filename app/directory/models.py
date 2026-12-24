import uuid
from datetime import timedelta

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone

from inventory.models import Device
from runs import seal


class Controller(models.Model):
    """Cách vào một Domain Controller qua JEA. Không có chỗ nào chứa mật khẩu.

    Chỉ tiến trình kiểm tra trong container chay-lenh ghi được, sau khi đã thử kết nối đạt.
    """

    device = models.OneToOneField(
        Device,
        verbose_name="thiết bị",
        on_delete=models.CASCADE,
        primary_key=True,
        related_name="controller",
    )
    port = models.PositiveIntegerField(
        "cổng", default=5986, validators=[MinValueValidator(1), MaxValueValidator(65535)]
    )
    mark = models.CharField("vân tay chứng chỉ", max_length=64)
    read_point = models.CharField("điểm kết nối để kiểm tra", max_length=60, default="EveADRead")
    read_user = models.CharField("tài khoản kiểm tra", max_length=100)
    unlock_point = models.CharField(
        "điểm kết nối để mở khoá", max_length=60, default="EveADUnlock", blank=True
    )
    # Trống là chỉ kiểm tra, không mở khoá được tài khoản nào.
    unlock_user = models.CharField("tài khoản mở khoá", max_length=100, blank=True)
    computer = models.CharField("tên DC", max_length=60)
    proven_at = models.DateTimeField("thử đạt lúc")

    class Meta:
        verbose_name = "Domain Controller"
        verbose_name_plural = "Domain Controller"

    def __str__(self):
        return f"Domain Controller {self.device}"

    def get_absolute_url(self):
        return reverse("ad", args=[self.device_id])


class Check(models.Model):
    """Một lần thử kết nối hoặc kiểm tra AD. Chạy xong thì ngăn chứa mật khẩu không còn."""

    class Kind(models.TextChoices):
        PROVE = "thu", "Thử kết nối"
        READ = "kiem", "Kiểm tra Active Directory"

    class State(models.TextChoices):
        WAITING = "waiting", "Đang chờ"
        RUNNING = "running", "Đang chạy"
        DONE = "done", "Đạt"
        FAILED = "failed", "Không đạt"

    LIVE = (State.WAITING, State.RUNNING)
    # Mật khẩu trong ngăn tạm cũng chỉ sống bằng đó.
    START_WITHIN = timedelta(minutes=5)

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    device = models.ForeignKey(Device, on_delete=models.CASCADE, related_name="ad_checks")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    kind = models.CharField(max_length=5, choices=Kind.choices)
    # Địa chỉ, tài khoản, điểm kết nối lúc gửi. Ký để mật khẩu không bị đưa đi nơi khác.
    settings = models.JSONField(default=dict)
    token = models.TextField(blank=True)
    signature = models.CharField(max_length=64)
    asked_at = models.DateTimeField("yêu cầu lúc", default=timezone.now)
    state = models.CharField(max_length=10, choices=State.choices, default=State.WAITING)
    ended_at = models.DateTimeField("xong lúc", null=True)
    note = models.CharField(max_length=400, blank=True)
    # Kết quả chi tiết có tên người, chỉ giữ của lần mới nhất. Số đếm giữ lại để xem thay đổi.
    result = models.JSONField("kết quả", default=dict)
    counts = models.JSONField("số đếm", default=dict)
    # Container nền đã đưa vào danh sách phát hiện. Bộ chạy lệnh không ghi được danh sách đó.
    is_told = models.BooleanField(default=False)

    class Meta:
        verbose_name = "lần kiểm tra AD"
        verbose_name_plural = "lần kiểm tra AD"
        ordering = ["-asked_at"]
        indexes = [models.Index(fields=["device", "-asked_at"], name="ad_check_newest")]

    def __str__(self):
        return f"{self.get_kind_display()} {self.device}"

    @property
    def is_live(self):
        return self.state in self.LIVE

    @property
    def is_late(self):
        return timezone.now() - self.asked_at > self.START_WITHIN

    @property
    def facts(self):
        return {
            "id": str(self.pk),
            "device": self.device_id,
            "user": self.user_id,
            "kind": self.kind,
            "settings": self.settings,
            "token": self.token,
            "at": self.asked_at.isoformat(),
        }

    @property
    def is_signed(self):
        return seal.is_signed("ad", self.facts, self.signature)
