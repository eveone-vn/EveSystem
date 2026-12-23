from django.conf import settings
from django.db import models
from django.utils import timezone

from audit.tracking import audited
from inventory.models import Site


@audited()
class ReportNote(models.Model):
    """Nhận xét của IT, nằm ở đầu bản PDF. Mỗi tháng, mỗi địa điểm một nhận xét."""

    month = models.DateField("tháng")
    site = models.ForeignKey(
        Site,
        verbose_name="địa điểm",
        on_delete=models.PROTECT,
        related_name="report_notes",
        null=True,
        blank=True,
    )
    text = models.TextField("nhận xét", max_length=4000, blank=True)

    class Meta:
        verbose_name = "nhận xét báo cáo"
        verbose_name_plural = "nhận xét báo cáo"
        constraints = [
            models.UniqueConstraint(
                fields=["month", "site"], name="report_note_unique", nulls_distinct=False
            ),
            models.CheckConstraint(
                condition=models.Q(month__day=1), name="report_note_first_day_of_month"
            ),
        ]

    def __str__(self):
        return f"tháng {self.month:%m/%Y}" + (f", {self.site}" if self.site else "")


class ReportMailQuerySet(models.QuerySet):
    def sent(self):
        return self.filter(done_at__isnull=False, error="")


class ReportMail(models.Model):
    """Một lần gửi báo cáo qua email. Trang web xếp vào, container gui-tin gửi rồi xoá hai file."""

    month = models.DateField()
    site = models.ForeignKey(Site, on_delete=models.SET_NULL, null=True, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    to = models.CharField(max_length=500)
    subject = models.CharField(max_length=200)
    text = models.TextField()
    name = models.CharField(max_length=100)
    pdf = models.BinaryField(blank=True)
    excel = models.BinaryField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    # Ghi trước khi gửi. Đang gửi mà mất điện thì không tự gửi lại lần nữa.
    is_taken = models.BooleanField(default=False)
    done_at = models.DateTimeField(null=True, blank=True)
    error = models.CharField(max_length=300, blank=True)

    objects = ReportMailQuerySet.as_manager()

    class Meta:
        ordering = ["-id"]
        constraints = [
            # Bấm hai lần liền cũng chỉ đi một email.
            models.UniqueConstraint(
                fields=["month", "site"],
                condition=models.Q(done_at=None),
                nulls_distinct=False,
                name="report_mail_one_waiting",
            )
        ]

    def __str__(self):
        place = f", {self.site}" if self.site else ""
        return f"Tháng {self.month:%m/%Y}{place}"

    @property
    def is_sent(self):
        return bool(self.done_at and not self.error)

    def finish(self, error=""):
        self.error, self.done_at = error[:300], timezone.now()
        self.pdf = self.excel = b""
        self.save(update_fields=["error", "done_at", "pdf", "excel"])
