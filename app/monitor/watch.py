"""Một lượt của container canh-bao."""

import logging
from datetime import timedelta

from django.utils import timezone

from core.models import JobRun

from . import targets

log = logging.getLogger("eve.monitor")

TICK = timedelta(seconds=15)
WATCHER = "bo-canh-bao"


def tick(now=None):
    now = now or timezone.now()
    for name in targets.write():
        log.info("Đã đổi danh sách thiết bị %s", name)
    JobRun.objects.update_or_create(
        name=WATCHER, defaults={"last_run_at": now, "last_success_at": now}
    )
