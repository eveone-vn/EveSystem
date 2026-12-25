from datetime import timedelta

from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.db import models
from django.urls import reverse
from django.utils import timezone

from configs.models import ConfigCopy, ConfigRun
from connect.models import Session
from core.find import has, words
from inventory.models import Device


class EntryQuerySet(models.QuerySet):
    def search(self, text):
        found = self
        fields = ("device__name", "via", "what", "search", "reason", "user__username")
        for word in words(text):
            found = found.filter(has(fields, word) | models.Q(addresses__contains=[word]))
        return found

    def unexplained(self):
        return self.filter(reason="")


class Entry(models.Model):
    """Một lần cấu hình thiết bị đổi: ai, lúc nào, từ đâu, đổi gì, vì sao."""

    class How(models.TextChoices):
        SESSION = "phien", "Phiên mở từ EveSystem"
        RUN = "kich-ban", "Kịch bản EveSystem chạy"
        BACK = "dua-ve", "Hoàn tác, khôi phục bằng EveSystem"
        DIRECT = "truc-tiep", "Sửa thẳng trên thiết bị"
        UNKNOWN = "khong-ro", "Chưa rõ ai sửa"

    device = models.ForeignKey(
        Device, verbose_name="thiết bị", on_delete=models.PROTECT, related_name="edits"
    )
    began_at = models.DateTimeField("từ lúc")
    ended_at = models.DateTimeField("tới lúc", db_index=True)
    how = models.CharField("cách sửa", max_length=10, choices=How.choices)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", null=True
    )
    # Tài khoản trên thiết bị, địa chỉ máy đã đăng nhập, theo lời thiết bị.
    usernames = ArrayField(models.CharField(max_length=64), default=list)
    addresses = ArrayField(models.CharField(max_length=45), default=list)
    via = models.CharField("vào bằng", max_length=100, blank=True)
    session = models.ForeignKey(Session, on_delete=models.SET_NULL, related_name="edits", null=True)
    target = models.ForeignKey(
        "runs.Target", on_delete=models.SET_NULL, related_name="edits", null=True
    )
    rollback = models.ForeignKey(
        "rollback.Rollback", on_delete=models.SET_NULL, related_name="edits", null=True
    )
    change = models.ForeignKey(
        "changes.Change", on_delete=models.SET_NULL, related_name="edits", null=True
    )
    before = models.ForeignKey(ConfigCopy, on_delete=models.SET_NULL, related_name="+", null=True)
    after = models.ForeignKey(ConfigCopy, on_delete=models.SET_NULL, related_name="+", null=True)
    what = models.CharField("đã đổi", max_length=300)
    # Các dòng khác nhau, đã che bí mật: [[loại, số dòng, chữ]]. Xem được cả khi file cũ đã xoá.
    rows = models.JSONField(default=list)
    is_cut = models.BooleanField(default=False)
    search = models.TextField(blank=True)

    reason = models.TextField("lý do", max_length=1000, blank=True)
    reason_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", null=True
    )
    reason_at = models.DateTimeField("ghi lý do lúc", null=True)
    # Đã nhắn hỏi lý do. Một lần sửa chỉ hỏi một lần.
    told_at = models.DateTimeField(null=True)

    objects = EntryQuerySet.as_manager()

    class Meta:
        verbose_name = "lần thay đổi"
        verbose_name_plural = "nhật ký thay đổi"
        ordering = ["-ended_at", "-id"]
        indexes = [models.Index(fields=["device", "-ended_at"], name="edit_newest")]

    def __str__(self):
        at = timezone.localtime(self.ended_at)
        return f"thay đổi trên {self.device} lúc {at:%H:%M %d/%m/%Y}"

    def get_absolute_url(self):
        return reverse("nhat-ky-thay-doi-xem", args=[self.pk])

    @property
    def who(self):
        return ", ".join(self.usernames)

    @property
    def places(self):
        return ", ".join(self.addresses)


class Seen(models.Model):
    """Một dòng syslog báo có người đăng nhập, đăng xuất, sửa cấu hình."""

    KEEP = timedelta(days=30)

    class Kind(models.TextChoices):
        LOGIN = "vao", "Đăng nhập"
        LOGOUT = "ra", "Đăng xuất"
        EDIT = "doi", "Sửa cấu hình"

    device = models.ForeignKey(Device, on_delete=models.CASCADE, related_name="seen")
    at = models.DateTimeField()
    # Mốc giờ, nội dung gốc đã băm: đọc lại cùng một đoạn thì không thêm dòng.
    mark = models.CharField(max_length=64)
    kind = models.CharField(max_length=3, choices=Kind.choices)
    username = models.CharField(max_length=64, blank=True)
    address = models.CharField(max_length=45, blank=True)
    via = models.CharField(max_length=30, blank=True)
    text = models.CharField(max_length=300, blank=True)
    # Lần đăng nhập do chính EveSystem làm: tự đọc cấu hình, phiên kết nối, chạy kịch bản.
    is_own = models.BooleanField(default=False)
    run = models.ForeignKey(ConfigRun, on_delete=models.SET_NULL, related_name="+", null=True)
    entry = models.ForeignKey(Entry, on_delete=models.CASCADE, related_name="seen", null=True)

    class Meta:
        verbose_name = "dòng nhật ký đã nhận ra"
        verbose_name_plural = "dòng nhật ký đã nhận ra"
        ordering = ["at", "id"]
        constraints = [models.UniqueConstraint(fields=["device", "mark"], name="journal_seen_once")]
        indexes = [models.Index(fields=["device", "at"], name="journal_seen_newest")]

    def __str__(self):
        return f"{self.get_kind_display()} {self.device}"


class Ear(models.Model):
    """EveSystem có nghe được tin đăng nhập của thiết bị này không.

    Mỗi lần tự đọc cấu hình, EveSystem đăng nhập vào thiết bị, nên phải nhận được tin về lần đó.
    """

    class State(models.TextChoices):
        GOOD = "nghe", "Báo ngay khi có người vào"
        DEAF = "thieu", "Có gửi nhật ký, thiếu tin đăng nhập"
        SILENT = "im", "Chưa gửi nhật ký"

    device = models.OneToOneField(
        Device, primary_key=True, on_delete=models.CASCADE, related_name="ear"
    )
    state = models.CharField(max_length=5, choices=State.choices)
    run = models.BigIntegerField(default=0)
    checked_at = models.DateTimeField()
    told_at = models.DateTimeField(null=True)

    class Meta:
        verbose_name = "tình trạng nghe nhật ký"
        verbose_name_plural = "tình trạng nghe nhật ký"

    def __str__(self):
        return f"{self.device}: {self.get_state_display()}"

    @property
    def is_good(self):
        return self.state == self.State.GOOD


class Alarm(models.Model):
    """Một chuyện đáng ngờ đọc được từ nhật ký, còn hiệu lực tới until. Xem journal/alarm.py."""

    class Kind(models.TextChoices):
        LOGIN = "login", "Đăng nhập từ máy lạ"
        GUESS = "guess", "Thử sai mật khẩu liên tục"
        SOURCE = "source", "Nguồn lạ gửi nhật ký"
        BURST = "burst", "Nhật ký tăng vọt"

    kind = models.CharField(max_length=10, choices=Kind.choices)
    # Trống là địa chỉ không của thiết bị nào.
    device = models.ForeignKey(Device, on_delete=models.CASCADE, related_name="+", null=True)
    is_urgent = models.BooleanField(default=False)
    began_at = models.DateTimeField()
    until = models.DateTimeField()

    class Meta:
        verbose_name = "chuyện đáng ngờ"
        verbose_name_plural = "chuyện đáng ngờ"
        constraints = [
            models.UniqueConstraint(
                fields=["kind", "device"], nulls_distinct=False, name="journal_alarm_once"
            )
        ]

    def __str__(self):
        return f"{self.get_kind_display()}: {self.device or 'nguồn lạ'}"


class Mark(models.Model):
    """Đã đọc nhật ký tới lúc nào, chỉ có một dòng."""

    seen_to = models.DateTimeField()
    # Lần đăng nhập trước lúc này thì chưa có ai nghe, không dùng để xét thiết bị có báo tin không.
    began_at = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = "mốc đã đọc"
        verbose_name_plural = "mốc đã đọc"

    def __str__(self):
        return f"{self.seen_to:%H:%M:%S %d/%m/%Y}"
