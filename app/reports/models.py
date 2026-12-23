from django.db import models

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
