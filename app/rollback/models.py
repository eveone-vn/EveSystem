import uuid
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

from configs.models import ConfigCopy
from inventory.models import Device
from playbooks.rules import Platform
from runs import seal
from runs.models import Grant


class RollbackQuerySet(models.QuerySet):
    def live(self):
        return self.filter(state__in=(Rollback.State.WAITING, Rollback.State.RUNNING))


class Rollback(models.Model):
    """Một lần đưa thiết bị về cấu hình cũ, đã duyệt bằng MFA. Không sửa, không xoá."""

    START_WITHIN = timedelta(minutes=5)

    class Kind(models.TextChoices):
        UNDO = "hoan-tac", "Hoàn tác lần sửa"
        RESTORE = "khoi-phuc", "Khôi phục nguyên thiết bị"

    class State(models.TextChoices):
        WAITING = "waiting", "Đang chờ"
        RUNNING = "running", "Đang làm"
        DONE = "done", "Đã về như cũ"
        KEPT = "kept", "Không làm được, thiết bị không đổi"
        LEFT = "left", "Cần xem lại thiết bị"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField("việc", max_length=10, choices=Kind.choices)
    device = models.ForeignKey(Device, on_delete=models.PROTECT, related_name="rollbacks")
    platform = models.CharField("loại thiết bị", max_length=20, choices=Platform.choices)
    # Lần sửa được hoàn tác, chỉ có khi kind là UNDO.
    entry = models.ForeignKey(
        "journal.Entry", on_delete=models.PROTECT, related_name="rollbacks", null=True
    )
    # Bản cấu hình cần đưa thiết bị về. File cũ có thể bị xoá theo hạn, dòng này vẫn giữ.
    copy = models.ForeignKey(ConfigCopy, on_delete=models.SET_NULL, related_name="+", null=True)
    copy_taken_at = models.DateTimeField("bản lúc")
    grant = models.ForeignKey(Grant, on_delete=models.PROTECT, related_name="+")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    signature = models.CharField(max_length=64)

    state = models.CharField(
        "kết quả", max_length=10, choices=State.choices, default=State.WAITING, db_index=True
    )
    note = models.CharField("ghi chú", max_length=300, blank=True)
    stop_asked = models.BooleanField(default=False)
    asked_at = models.DateTimeField("yêu cầu lúc", default=timezone.now)
    started_at = models.DateTimeField(null=True)
    ended_at = models.DateTimeField(null=True)
    # Hai bản EveSystem tự lấy ngay trước, ngay sau.
    before = models.ForeignKey(ConfigCopy, on_delete=models.SET_NULL, related_name="+", null=True)
    after = models.ForeignKey(ConfigCopy, on_delete=models.SET_NULL, related_name="+", null=True)

    objects = RollbackQuerySet.as_manager()

    class Meta:
        verbose_name = "lần hoàn tác, khôi phục"
        verbose_name_plural = "các lần hoàn tác, khôi phục"
        ordering = ["-asked_at"]

    def __str__(self):
        at = timezone.localtime(self.copy_taken_at)
        return f"{self.get_kind_display()}, {self.device} về bản {at:%H:%M %d/%m/%Y}"

    def get_absolute_url(self):
        return reverse("dua-ve", args=[self.pk])

    @property
    def is_live(self):
        return self.state in (self.State.WAITING, self.State.RUNNING)

    @property
    def is_slow(self):
        late = timezone.now() - self.asked_at > timedelta(seconds=15)
        return self.state == self.State.WAITING and late

    @property
    def facts(self):
        return {
            "id": str(self.pk),
            "kind": self.kind,
            "device": self.device_id,
            "platform": self.platform,
            "entry": self.entry_id,
            "copy": str(self.copy_id),
            "grant": str(self.grant_id),
            "user": self.user_id,
            "asked_at": self.asked_at.isoformat(),
        }

    @property
    def is_signed(self):
        return seal.is_signed("dua-ve", self.facts, self.signature)


class Line(models.Model):
    """Từng việc bộ chạy lệnh đã làm. Chỉ thêm, không sửa."""

    class Kind(models.TextChoices):
        NOTE = "note", "Ghi chú"
        SENT = "sent", "Đã gửi"
        OK = "ok", "Đạt"
        BAD = "bad", "Không đạt"

    rollback = models.ForeignKey(Rollback, on_delete=models.CASCADE, related_name="lines")
    at = models.DateTimeField(default=timezone.now)
    kind = models.CharField(max_length=5, choices=Kind.choices)
    text = models.TextField(blank=True)

    class Meta:
        verbose_name = "dòng việc hoàn tác, khôi phục"
        verbose_name_plural = "dòng việc hoàn tác, khôi phục"
        ordering = ["id"]

    def __str__(self):
        return f"{self.get_kind_display()}: {self.text[:60]}"

    @property
    def is_block(self):
        """Nhiều dòng lệnh thì hiện thành khối."""
        return self.kind == self.Kind.SENT and "\n" in self.text
