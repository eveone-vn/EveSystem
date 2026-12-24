"""Ghi một tin vừa nhận từ NAS."""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .models import BackupJob, BackupResult, BackupSource, fingerprint
from .reading import OK, UNREAD, read

# Vượt mức này trong 10 phút thì từ chối. NAS có vài chục job cũng không tới.
WINDOW = timedelta(minutes=10)
MAX_IN_WINDOW = 120
MAX_JOBS = 200
MAX_TEXT = 2000
UNREAD_KEPT = 5
KEPT = timedelta(days=400)


class Refused(Exception):
    pass


class TooMany(Exception):
    pass


def receive(token, address, body, now=None):
    now = now or timezone.now()
    source = (
        BackupSource.objects.select_related("device").filter(token_hash=fingerprint(token)).first()
    )
    if not source:
        raise Refused
    if address != source.allowed_ip:
        rows = BackupSource.objects.filter(pk=source.pk)
        rows.update(refused_ip=address, refused_at=now)
        raise Refused
    with transaction.atomic():
        # Khoá dòng này để hai tin tới cùng lúc không tạo trùng job.
        BackupSource.objects.select_for_update().get(pk=source.pk)
        if source.results.filter(at__gt=now - WINDOW).count() >= MAX_IN_WINDOW:
            raise TooMany
        return _save(source, read(body), now)


def _save(source, report, now):
    BackupSource.objects.filter(pk=source.pk).update(last_at=now, refused_ip=None, refused_at=None)
    job = _job(source, report, now) if report.state != UNREAD else None
    state = report.state if job else UNREAD
    result = source.results.create(job=job, state=state, text=report.text[:MAX_TEXT], at=now)
    if not job:
        unread = source.results.filter(state=UNREAD).values_list("pk", flat=True)
        source.results.filter(pk__in=list(unread[UNREAD_KEPT:])).delete()
    return result


def _job(source, report, now):
    job = source.jobs.filter(name__iexact=report.job).first()
    if not job:
        if source.jobs.count() >= MAX_JOBS:
            return None
        job = BackupJob(source=source, name=report.job, first_at=now)
    job.last_at, job.last_state = now, report.state
    if report.state == OK:
        job.last_ok_at = now
    # Không ghi đè hai ô người dùng có thể đang sửa.
    job.save(update_fields=["last_at", "last_state", "last_ok_at"] if job.pk else None)
    return job


def drop_old():
    BackupResult.objects.filter(at__lt=timezone.now() - KEPT).delete()
