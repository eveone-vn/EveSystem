import re
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from audit.tracking import audited
from core.find import has, words
from inventory.models import Device

CODE = re.compile(r"(?:TD-?)?0*(\d{1,9})", re.IGNORECASE)


class ChangeQuerySet(models.QuerySet):
    def open(self):
        return self.filter(closed_at=None, cancel_reason="")

    def doing(self):
        return self.open().filter(started_at__isnull=False)

    def state(self, name):
        """Lọc theo tên bước. Tên lạ thì không lọc."""
        rules = {
            "dang-mo": Q(closed_at=None, cancel_reason=""),
            "da-dong": Q(closed_at__isnull=False),
            "da-huy": ~Q(cancel_reason=""),
        }
        return self.filter(rules[name]) if name in rules else self

    def search(self, text):
        found = self
        for word in words(text):
            match = has(("title", "reason", "impact", "result"), word)
            match |= Q(pk__in=Device.objects.filter(has(("name",), word)).values("changes"))
            if number := CODE.fullmatch(word):
                match |= Q(pk=int(number[1]))
            found = found.filter(match)
        return found


@audited()
class Change(models.Model):
    """Phiếu thay đổi: Soạn phiếu, Duyệt, Thực hiện, Kiểm tra lại, Đóng."""

    class Kind(models.TextChoices):
        NORMAL = "thuong", "Thay đổi thường"
        URGENT = "khan-cap", "Khẩn cấp"

    class Outcome(models.TextChoices):
        DONE = "dat", "Đạt, giữ thay đổi"
        PART = "mot-phan", "Đạt một phần"
        BACK = "quay-ve", "Không đạt, đã quay về như cũ"

    STEPS = ("Soạn phiếu", "Duyệt", "Thực hiện", "Kiểm tra lại", "Đóng")
    # Bản sao lưu cũ hơn mức này thì phải lấy lại trước khi bắt đầu.
    BACKUP_FRESH = timedelta(hours=24)

    title = models.CharField("nội dung thay đổi", max_length=200)
    kind = models.CharField(
        "loại thay đổi", max_length=10, choices=Kind.choices, default=Kind.NORMAL
    )
    devices = models.ManyToManyField(Device, verbose_name="thiết bị", related_name="changes")
    task = models.ForeignKey(
        "work.Task",
        verbose_name="việc trong Sổ việc",
        on_delete=models.PROTECT,
        related_name="changes",
        null=True,
        blank=True,
    )
    reason = models.TextField("lý do", max_length=2000)
    impact = models.TextField("ảnh hưởng", max_length=2000)
    plan_start = models.DateTimeField("làm từ")
    plan_end = models.DateTimeField("tới")
    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="người yêu cầu",
        on_delete=models.PROTECT,
        related_name="+",
    )
    approver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="người duyệt",
        on_delete=models.PROTECT,
        related_name="+",
    )
    performer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="người thực hiện",
        on_delete=models.PROTECT,
        related_name="+",
    )
    consulted = models.CharField("đã xin ý kiến", max_length=300, blank=True)
    # Bốn mục phải đủ trước khi duyệt. backup_note chỉ cần khi EveSystem không tự sao lưu được.
    backup_note = models.CharField("bản sao lưu khác", max_length=300, blank=True)
    rollback = models.TextField("cách quay về như cũ", max_length=4000, blank=True)
    notified = models.CharField("đã báo người bị ảnh hưởng", max_length=300, blank=True)
    way_in = models.CharField("đường vào dự phòng", max_length=300, blank=True)

    created_at = models.DateTimeField("lập lúc", default=timezone.now, editable=False)
    approved_at = models.DateTimeField("duyệt lúc", null=True, editable=False)
    started_at = models.DateTimeField("bắt đầu lúc", null=True, editable=False)
    # Phiếu khẩn cấp được bắt đầu khi còn thiếu, ghi lại thiếu gì.
    missing = models.CharField("thiếu lúc bắt đầu", max_length=300, blank=True, editable=False)
    finished_at = models.DateTimeField("làm xong lúc", null=True, editable=False)
    closed_at = models.DateTimeField("đóng lúc", null=True, editable=False)
    outcome = models.CharField("kết quả", max_length=10, choices=Outcome.choices, blank=True)
    result = models.TextField("kiểm tra lại ra sao", max_length=4000, blank=True)
    cancel_reason = models.CharField("lý do huỷ", max_length=300, blank=True, editable=False)

    objects = ChangeQuerySet.as_manager()

    class Meta:
        verbose_name = "phiếu thay đổi"
        verbose_name_plural = "phiếu thay đổi"
        ordering = ["-id"]
        constraints = [
            models.CheckConstraint(
                name="change_hours", condition=Q(plan_end__gt=models.F("plan_start"))
            ),
            models.CheckConstraint(
                name="change_steps_in_order",
                condition=(Q(started_at=None) | Q(approved_at__isnull=False))
                & (Q(finished_at=None) | Q(started_at__isnull=False))
                & (Q(closed_at=None) | Q(finished_at__isnull=False)),
            ),
        ]

    def __str__(self):
        return f"{self.code} {self.title}" if self.pk else self.title

    def get_absolute_url(self):
        return reverse("thay-doi-xem", args=[self.pk])

    @property
    def code(self):
        return f"TD-{self.pk:04d}" if self.pk else "Phiếu mới"

    @property
    def is_urgent(self):
        return self.kind == self.Kind.URGENT

    @property
    def is_over(self):
        return bool(self.closed_at or self.cancel_reason)

    @property
    def step(self):
        """Số thứ tự của bước đang làm trong STEPS. Phiếu đã đóng thì bằng số bước."""
        marks = (self.approved_at, self.started_at, self.finished_at, self.closed_at)
        done = sum(mark is not None for mark in marks)
        # Duyệt xong thì chờ bắt đầu, vì vậy bước đang làm là Thực hiện.
        return (0, 2, 2, 3, 5)[done]

    @property
    def state(self):
        """Màu, chữ của trạng thái."""
        if self.cancel_reason:
            return "", "Đã huỷ"
        if self.closed_at:
            return ("warning" if self.outcome == self.Outcome.BACK else "ok"), "Đã đóng"
        if self.finished_at:
            return "warning", "Chờ kiểm tra lại"
        if self.started_at:
            return "primary", "Đang làm"
        return ("primary", "Đã duyệt") if self.approved_at else ("", "Đang soạn")
