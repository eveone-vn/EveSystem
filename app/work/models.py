import uuid
from datetime import date, datetime, timedelta

from django.conf import settings
from django.db import models
from django.db.models.functions import Coalesce
from django.urls import reverse
from django.utils import timezone

from audit.tracking import audited
from inventory.models import Device, Site


class TaskQuerySet(models.QuerySet):
    def with_day(self):
        """Ngày để xếp, lọc: ngày làm nếu đã có, chưa có thì lấy hạn."""
        return self.annotate(day=Coalesce("worked_on", "due_on"))

    def search(self, text):
        """Mỗi từ phải có ở nội dung, kết quả, ghi bổ sung, thiết bị hoặc địa điểm."""
        found = self
        fields = [
            "title",
            "result",
            "site__name",
            *(f"device__{f}" for f in ("name", "vendor", "model", "serial", "mgmt_ip")),
        ]
        for word in text.split()[:8]:
            match = models.Q(pk__in=TaskNote.objects.filter(text__icontains=word).values("task"))
            for field in fields:
                match |= models.Q(**{f"{field}__icontains": word})
            found = found.filter(match)
        return found

    def state(self, state, today=None):
        today = today or timezone.localdate()
        if state == "da-chot":
            return self.filter(closed_at__isnull=False)
        if state == "qua-han":
            return self.filter(closed_at__isnull=True, due_on__lt=today)
        if state in ("chua-lam", "dang-lam"):
            return self.filter(
                closed_at__isnull=True, due_on__gte=today, is_started=state == "dang-lam"
            )
        return self


@audited()
class Task(models.Model):
    class Kind(models.TextChoices):
        CHECK = "check", "Kiểm tra"
        MAINTENANCE = "maintenance", "Bảo trì"
        REPAIR = "repair", "Sửa chữa"
        SUPPORT = "support", "Yêu cầu hỗ trợ"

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
    due_on = models.DateField("hạn", default=timezone.localdate)
    is_started = models.BooleanField("đã bắt đầu", default=False)
    worked_on = models.DateField("ngày làm", null=True, blank=True)
    start_time = models.TimeField("bắt đầu", null=True, blank=True)
    end_time = models.TimeField("kết thúc", null=True, blank=True)
    result = models.TextField("kết quả", max_length=4000, blank=True)
    closed_at = models.DateTimeField("chốt lúc", null=True, blank=True, editable=False)

    objects = TaskQuerySet.as_manager()

    class Meta:
        verbose_name = "việc"
        verbose_name_plural = "việc"
        ordering = ["-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(closed_at__isnull=True) | models.Q(worked_on__isnull=False),
                name="task_closed_has_day",
            )
        ]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("viec", args=[self.pk])

    @property
    def is_closed(self):
        return self.closed_at is not None

    @property
    def state(self):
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

    def close(self):
        self.closed_at = timezone.now()
        self.is_started = True
        self.worked_on = self.worked_on or timezone.localdate()
        self.save()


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
    except ValueError:  # 29/02
        return date(day.year + 1, 3, 1)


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
