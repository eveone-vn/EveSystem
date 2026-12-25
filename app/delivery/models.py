from datetime import time

from django.db import models
from django.utils import timezone

from accounts.seal import SealBroken, has_key, seal, unseal
from audit.tracking import audited

CHANNEL_KEY = "eve.channel-key"
# Số ngày làm việc tính từ thứ Hai.
WORK_DAYS = [(5, "Thứ Hai tới thứ Sáu"), (6, "Thứ Hai tới thứ Bảy"), (7, "Cả tuần")]


class Channel(models.TextChoices):
    CHAT = "chat", "Chat"
    MAIL = "mail", "Email"


@audited(
    secret=("sealed_zalo", "sealed_telegram", "sealed_mail", "sealed_ping", "sealed_pause"),
)
class DeliverySettings(models.Model):
    """Khai báo kênh gửi, chỉ có một dòng. Khoá chỉ lưu dạng đã mã hoá."""

    class Chat(models.TextChoices):
        ZALO = "zalo", "Zalo Bot"
        TELEGRAM = "telegram", "Telegram"
        NONE = "none", "Không gửi chat"

    chat_kind = models.CharField(
        "kênh chat", max_length=10, choices=Chat.choices, default=Chat.NONE
    )
    sealed_zalo = models.TextField("khoá Zalo Bot", blank=True)
    zalo_chat = models.CharField("mã cuộc trò chuyện Zalo", max_length=100, blank=True)
    sealed_telegram = models.TextField("khoá Telegram", blank=True)
    telegram_chat = models.CharField("mã cuộc trò chuyện Telegram", max_length=100, blank=True)
    mail_user = models.EmailField("hộp thư Gmail dùng để gửi", blank=True)
    sealed_mail = models.TextField("App Password", blank=True)
    mail_to = models.CharField("người nhận cảnh báo", max_length=500, blank=True)
    report_to = models.CharField("người nhận báo cáo tháng", max_length=500, blank=True)
    # Phần cuối của ping URL, ai có nó thì báo giả được là EveSystem còn chạy.
    sealed_ping = models.TextField("địa chỉ ping Healthchecks.io", blank=True)
    sealed_pause = models.TextField("API key Healthchecks.io", blank=True)
    is_ping_paused = models.BooleanField("tạm dừng báo khi EveSystem ngừng chạy", default=False)

    # Ngoài giờ này chỉ gửi mức Khẩn cấp.
    work_from = models.TimeField("giờ bắt đầu làm việc", default=time(8, 0))
    work_to = models.TimeField("giờ kết thúc làm việc", default=time(17, 30))
    work_days = models.PositiveSmallIntegerField(
        "ngày làm việc", choices=WORK_DAYS, default=WORK_DAYS[1][0]
    )
    is_morning_on = models.BooleanField("gửi tin sáng", default=True)

    SECRETS = ("zalo", "telegram", "mail", "ping", "pause")

    class Meta:
        verbose_name = "kênh gửi"
        verbose_name_plural = "kênh gửi"

    def __str__(self):
        return "cảnh báo"

    @classmethod
    def load(cls):
        return cls.objects.filter(pk=1).first() or cls(pk=1)

    def set_secret(self, name, value):
        text = seal(value.encode(), f"kenh-gui:{name}", CHANNEL_KEY) if value else ""
        setattr(self, f"sealed_{name}", text)

    def secret(self, name):
        """Rỗng khi chưa khai báo, hoặc khi DJANGO_SECRET_KEY đã đổi nên phải nhập lại."""
        text = getattr(self, f"sealed_{name}")
        try:
            return unseal(text, f"kenh-gui:{name}", CHANNEL_KEY).decode() if text else ""
        except SealBroken:
            return ""

    def has_secret(self, name):
        """Container không giữ khoá kênh gửi, ví dụ canh-bao, chỉ cần biết đã khai báo hay chưa."""
        if not has_key(CHANNEL_KEY):
            return bool(getattr(self, f"sealed_{name}"))
        return bool(self.secret(name))

    @property
    def chat_id(self):
        return {"zalo": self.zalo_chat, "telegram": self.telegram_chat}.get(self.chat_kind, "")

    @property
    def can_mail(self):
        return bool(self.mail_user and self.has_secret("mail"))

    def is_ready(self, channel):
        if channel == Channel.MAIL:
            return bool(self.mail_to and self.can_mail)
        if self.chat_kind == self.Chat.NONE:
            return False
        return bool(self.chat_id and self.has_secret(self.chat_kind))

    def ready_channels(self):
        return [channel for channel in Channel.values if self.is_ready(channel)]

    def channel_name(self, channel):
        if channel == ChannelState.PING:
            return "Healthchecks.io"
        return "Email" if channel == Channel.MAIL else self.get_chat_kind_display()

    @property
    def recipients(self):
        return [item.strip() for item in self.mail_to.split(",") if item.strip()]


class ChannelState(models.Model):
    """Lần gửi gần nhất của từng kênh. Container gui-tin ghi, trang web chỉ đọc."""

    PING = "ping"

    name = models.CharField(max_length=10, primary_key=True)
    last_ok_at = models.DateTimeField(null=True, blank=True)
    failing_since = models.DateTimeField(null=True, blank=True)
    failures = models.PositiveIntegerField(default=0)
    retry_at = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=300, blank=True)

    def __str__(self):
        return self.name


class Delivery(models.Model):
    """Một tin đi qua một kênh. Mỗi cảnh báo có một dòng cho chat, một dòng cho email."""

    channel = models.CharField(max_length=10, choices=Channel.choices)
    message = models.ForeignKey(
        "alerts.Message", on_delete=models.CASCADE, null=True, blank=True, related_name="deliveries"
    )
    is_test = models.BooleanField(default=False)
    subject = models.CharField(max_length=300)
    text = models.TextField()
    created_at = models.DateTimeField(default=timezone.now)
    tries = models.PositiveIntegerField(default=0)
    error = models.CharField(max_length=300, blank=True)
    # Kênh đã nhận tin, ví dụ "Zalo Bot".
    sent_by = models.CharField(max_length=20, blank=True)
    # Nhiều tin gửi trễ đi chung một tin thì chỉ tin đầu tính vào hạn mức.
    is_counted = models.BooleanField(default=True)
    done_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["id"]
        indexes = [
            models.Index(
                fields=["channel", "id"],
                condition=models.Q(done_at=None),
                name="delivery_waiting",
            )
        ]

    def __str__(self):
        return self.subject

    @property
    def is_sent(self):
        return bool(self.sent_by)


class ChannelRequest(models.Model):
    """Việc trang web nhờ gui-tin làm, vì trang web không ra được Internet."""

    class Kind(models.TextChoices):
        FIND = "find"
        PAUSE = "pause"

    kind = models.CharField(max_length=10, choices=Kind.choices)
    created_at = models.DateTimeField(default=timezone.now)
    done_at = models.DateTimeField(null=True, blank=True)
    error = models.CharField(max_length=300, blank=True)
    result = models.JSONField(default=list, blank=True)

    def __str__(self):
        return self.kind
