"""Job backup nào đang lỗi, job nào quá lâu không có kết quả. Không cần Prometheus."""

from backups.models import BackupJob

from .models import Kind, Level
from .rules import Finding


def findings(now):
    """[(job, sự cố)]"""
    found = []
    for job in BackupJob.objects.watched().select_related("source__device__site"):
        device = job.source.device
        if job.is_late(now):
            title = f"Backup {job.name} quá {job.max_hours} giờ không có kết quả"
            since = now - job.due_at
        elif not job.is_ok:
            word = "lỗi" if job.last_state == job.State.FAILED else "chỉ xong một phần"
            title = f"Backup {job.name} {word}"
            since = now - job.last_at
        else:
            continue
        finding = Finding(
            kind=Kind.BACKUP,
            level=Level.WARNING,
            title=title,
            device=device,
            site=device.site,
            item=f"job-{job.pk}",
            since=since,
        )
        found.append((job, finding))
    return found
