import uuid
from datetime import date, datetime, timedelta

from django.conf import settings
from django.db import models
from django.db.models.functions import Coalesce
from django.urls import reverse
from django.utils import timezone

from audit.tracking import audited
from core.find import has, has_label, words
from inventory.models import Device, Site

from .kinds import Kind


class TaskQuerySet(models.QuerySet):
    def with_day(self):
        """Ngày để xếp, lọc: ngày làm nếu đã có, chưa có thì lấy hạn."""
        return self.annotate(day=Coalesce("worked_on", "due_on"))

    def kept(self):
        """Bỏ việc đã huỷ. Sổ việc, tra cứu, báo cáo cùng dùng để số liệu khớp nhau."""
        return self.filter(cancel_reason="")

    def search(self, text):
        """Mỗi từ phải có ở nội dung, kết quả, ghi bổ sung, thiết bị hoặc địa điểm."""
        found = self
        fields = [
            "title",
            "result",
            "site__name",
            *(f"device__{f}" for f in ("name", "vendor", "model", "serial", "mgmt_ip")),
        ]
        for word in words(text):
            notes = TaskNote.objects.filter(has(["text"], word)).values("task")
            match = has(fields, word) | has_label("device__kind", Device.Kind.choices, word)
            found = found.filter(match | models.Q(pk__in=notes))
        return found

    def state(self, state, today=None):
        today = today or timezone.localdate()
        if state == "da-huy":
            return self.exclude(cancel_reason="")
        if state == "da-chot":
            return self.kept().filter(closed_at__isnull=False)
        if state == "qua-han":
            return self.filter(closed_at__isnull=True, due_on__lt=today)
        if state in ("chua-lam", "dang-lam"):
            return self.filter(
                closed_at__isnull=True, due_on__gte=today, is_started=state == "dang-lam"
            )
        return self


# Hình của từng loại việc trong core/icons.py.
ICONS = {
    Kind.CHECK: "check",
    Kind.MAINTENANCE: "maintenance",
    Kind.REPAIR: "repair",
    Kind.SUPPORT: "support",
}


class StepsLeft(Exception):
    """Còn bước bắt buộc chưa xong nên chưa chốt được."""

    def __init__(self, left):
        super().__init__(f"Chưa chốt được: còn {left} bước bắt buộc chưa xong.")


@audited()
class Task(models.Model):
    Kind = Kind

    kind = models.CharField("loại việc", max_length=20, choices=Kind.choices)
    title = models.CharField("nội dung", max_length=200)
    device = models.ForeignKey(
        Device,
        verbose_name="thiết bị",
        on_delete=models.PROTECT,
        related_name="tasks",
        null=True,
        blank=True,
    )
    # Giữ nơi làm việc tại lúc ghi. Sau này chuyển thiết bị đi thì lịch sử không đổi theo.
    site = models.ForeignKey(
        Site,
        verbose_name="địa điểm",
        on_delete=models.PROTECT,
        related_name="tasks",
        null=True,
        blank=True,
    )
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="người làm",
        on_delete=models.PROTECT,
        related_name="tasks",
    )
    # Trống là việc do EveSystem tự tạo, hoặc việc ghi trước v0.1.8.
    giver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="người giao",
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
        editable=False,
    )
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="người chốt",
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
        editable=False,
    )
    due_on = models.DateField("hạn", default=timezone.localdate)
    is_started = models.BooleanField("đã bắt đầu", default=False)
    worked_on = models.DateField("ngày làm", null=True, blank=True)
    start_time = models.TimeField("bắt đầu", null=True, blank=True)
    end_time = models.TimeField("kết thúc", null=True, blank=True)
    result = models.TextField("kết quả", max_length=4000, blank=True)
    closed_at = models.DateTimeField("chốt lúc", null=True, blank=True, editable=False)
    # Có lý do nghĩa là việc đã huỷ. Huỷ cũng là chốt nên không sửa, không mở lại được.
    cancel_reason = models.CharField("lý do huỷ", max_length=300, blank=True, editable=False)

    plan = models.ForeignKey(
        "plans.Plan",
        verbose_name="kế hoạch",
        on_delete=models.PROTECT,
        related_name="tasks",
        null=True,
        blank=True,
        editable=False,
    )
    plan_day = models.DateField("ngày theo kế hoạch", null=True, blank=True, editable=False)
    version = models.ForeignKey(
        "plans.ProcedureVersion",
        verbose_name="quy trình",
        on_delete=models.PROTECT,
        related_name="tasks",
        null=True,
        blank=True,
        editable=False,
    )

    objects = TaskQuerySet.as_manager()

    class Meta:
        verbose_name = "việc"
        verbose_name_plural = "việc"
        ordering = ["-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(closed_at__isnull=True)
                | models.Q(worked_on__isnull=False)
                | ~models.Q(cancel_reason=""),
                name="task_closed_has_day",
            ),
            models.CheckConstraint(
                condition=models.Q(cancel_reason="") | models.Q(closed_at__isnull=False),
                name="task_cancelled_is_closed",
            ),
            # Chặn tạo trùng khi bộ chạy nền chạy lại hoặc chạy hai lần cùng lúc.
            models.UniqueConstraint(fields=["plan", "plan_day"], name="task_once_per_plan_day"),
        ]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("viec", args=[self.pk])

    @property
    def is_closed(self):
        return self.closed_at is not None

    @property
    def icon(self):
        return ICONS.get(self.kind, "work")

    @property
    def state(self):
        if self.cancel_reason:
            return "da-huy"
        if self.is_closed:
            return "da-chot"
        if self.due_on < timezone.localdate():
            return "qua-han"
        return "dang-lam" if self.is_started else "chua-lam"

    @property
    def show_day(self):
        return self.worked_on or self.due_on

    @property
    def minutes(self):
        """Số phút làm việc. Kết thúc nhỏ hơn bắt đầu nghĩa là làm qua nửa đêm."""
        if self.start_time is None or self.end_time is None:
            return None
        start, end = (datetime.combine(date.min, t) for t in (self.start_time, self.end_time))
        return (end - start) % timedelta(days=1) // timedelta(minutes=1)

    def copy_steps(self, version):
        """Chép các bước tại lúc tạo việc, về sau sửa quy trình không làm đổi việc này."""
        self.version = version
        self.save()
        for order, step in enumerate(version.steps, start=1):
            self.steps.create(order=order, text=step["text"], required=step["required"])

    def close(self, by):
        left = self.steps.filter(required=True, done_at__isnull=True).count() if self.pk else 0
        if left:
            raise StepsLeft(left)
        self.closed_at, self.closed_by = timezone.now(), by
        self.is_started = True
        self.worked_on = self.worked_on or timezone.localdate()
        self.save()

    def cancel(self, reason, by):
        """Việc tạo nhầm hoặc không cần làm nữa. Không đòi xong các bước bắt buộc."""
        self.cancel_reason = reason
        self.closed_at, self.closed_by = timezone.now(), by
        self.save()


@audited(created=False)
class TaskStep(models.Model):
    task = models.ForeignKey(
        Task, verbose_name="việc", on_delete=models.PROTECT, related_name="steps"
    )
    order = models.PositiveIntegerField("thứ tự")
    text = models.CharField("nội dung", max_length=200)
    required = models.BooleanField("bắt buộc", default=True)
    done_at = models.DateTimeField("xong lúc", null=True, blank=True)

    class Meta:
        verbose_name = "bước"
        verbose_name_plural = "bước"
        ordering = ["order"]
        constraints = [models.UniqueConstraint(fields=["task", "order"], name="step_order_unique")]

    def __str__(self):
        return f"{self.order} của việc {self.task}: {self.text}"


@audited()
class TaskNote(models.Model):
    """Ghi bổ sung cho việc đã chốt. Chỉ thêm được, cơ sở dữ liệu chặn cả sửa lẫn xoá."""

    task = models.ForeignKey(
        Task, verbose_name="việc", on_delete=models.PROTECT, related_name="notes"
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="người ghi",
        on_delete=models.PROTECT,
        related_name="+",
    )
    at = models.DateTimeField("lúc", default=timezone.now, editable=False)
    text = models.TextField("nội dung", max_length=4000)

    class Meta:
        verbose_name = "ghi bổ sung"
        verbose_name_plural = "ghi bổ sung"
        ordering = ["id"]

    def __str__(self):
        return f"cho việc {self.task}"


def one_year_later(day=None):
    day = day or timezone.localdate()
    try:
        return day.replace(year=day.year + 1)
    except ValueError:  # 29/02, hoặc năm 9999 là năm cuối cùng máy tính được
        return date(day.year + 1, 3, 1) if day.year < date.max.year else day


@audited(ignore=("file", "width", "height"))
class Photo(models.Model):
    """Ảnh đính kèm, giữ 12 tháng. Nhật ký dạng chữ của việc vẫn giữ sau khi ảnh bị xoá."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    task = models.ForeignKey(
        Task, verbose_name="việc", on_delete=models.PROTECT, related_name="photos"
    )
    file = models.CharField(max_length=100, editable=False)
    width = models.PositiveIntegerField()
    height = models.PositiveIntegerField()
    added_at = models.DateTimeField("thêm lúc", default=timezone.now, editable=False)
    delete_on = models.DateField("tự xoá ngày", default=one_year_later, db_index=True)

    class Meta:
        verbose_name = "ảnh"
        verbose_name_plural = "ảnh"
        ordering = ["added_at"]

    def __str__(self):
        return f"của việc {self.task}"
