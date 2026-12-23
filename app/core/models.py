from django.db import models


class JobRun(models.Model):
    """Lần chạy gần nhất của từng việc nền, dùng để biết việc nào tới hạn."""

    name = models.CharField("tên", max_length=64, primary_key=True)
    last_run_at = models.DateTimeField("chạy lần cuối", null=True, blank=True)
    last_success_at = models.DateTimeField("thành công lần cuối", null=True, blank=True)
    last_error = models.TextField("lỗi gần nhất", blank=True)

    class Meta:
        verbose_name = "việc nền"
        verbose_name_plural = "việc nền"

    def __str__(self):
        return self.name
