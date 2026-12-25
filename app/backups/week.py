"""Kết quả 7 ngày gần nhất của từng job, dùng ở trang Backup máy chủ, trang Tổng quan."""

from datetime import timedelta

from django.utils import timezone

from .models import BackupResult

NIGHTS = 7


def days(today):
    return [today - timedelta(days=back) for back in range(NIGHTS - 1, -1, -1)]


def nights(jobs, today):
    """Gắn .nights cho từng job, cũ đứng trước. Một ngày chạy nhiều lần thì lấy lần cuối."""
    shown = days(today)
    last = {}
    rows = BackupResult.objects.filter(job__in=jobs, at__date__gte=shown[0]).order_by("at", "pk")
    for row in rows:
        last[row.job_id, timezone.localdate(row.at)] = row
    for job in jobs:
        first = timezone.localdate(job.first_at)
        job.nights = [
            {
                "day": day,
                "row": last.get((job.pk, day)),
                # Hôm nay có thể chưa tới giờ chạy, trước ngày đầu tiên thì chưa biết.
                "is_blank": day < first or day == today,
            }
            for day in shown
        ]
