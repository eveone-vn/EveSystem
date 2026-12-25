"""Tự chấm lại: mỗi tháng một lần, hoặc khi sơ đồ, nhu cầu, bộ tiêu chí đổi khác lần chấm trước."""

import logging
from datetime import timedelta

from django.db.models import Q

from core.models import JobRun
from inventory.models import Site

from .study import Study, carry_logs, keep, mark

log = logging.getLogger("eve.assess")
JOB = "cham-he-thong"
LOOK_EVERY = timedelta(minutes=10)
MONTH = timedelta(days=30)
# Đang vẽ sơ đồ thì dấu đổi liên tục, một giờ chấm lại một lần là đủ.
REST = timedelta(hours=1)


def _is_due(last, study, now):
    if last is None or now - last.at >= MONTH:
        return True
    return now - last.at >= REST and last.mark != mark(study.facts)


def run(now):
    """Chỉ chấm địa điểm đã điền phiếu nhu cầu hoặc đã chấm ít nhất một lần."""
    sites = Site.objects.filter(Q(need__isnull=False) | Q(scores__isnull=False)).distinct()
    for site in sites:
        try:
            study = Study(site, now=now)
            if study.facts.devices and _is_due(site.scores.order_by("-day").first(), study, now):
                carry_logs(study)
                # Mất số liệu giám sát thì điểm sẽ thấp giả, chờ lần sau.
                if study.is_complete:
                    keep(study, now)
        except Exception:
            log.exception("Chưa chấm lại được %s", site.pk)


def tick(now):
    row, _ = JobRun.objects.get_or_create(name=JOB)
    if row.last_run_at and now - row.last_run_at < LOOK_EVERY:
        return
    JobRun.objects.filter(name=JOB).update(last_run_at=now)
    run(now)
    JobRun.objects.filter(name=JOB).update(last_success_at=now)
