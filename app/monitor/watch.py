"""Một lượt của container canh-bao."""

import logging
from datetime import timedelta

from django.utils import timezone

from core.models import JobRun

from . import targets
from .snmp import AuthFile

log = logging.getLogger("eve.monitor")

TICK = timedelta(seconds=15)
WATCHER = "bo-canh-bao"
auth_file = AuthFile()


def tick(now=None):
    now = now or timezone.now()
    # Mật khẩu trước, danh sách sau, để thiết bị mới có mật khẩu ngay từ lần hỏi đầu.
    if auth_file.sync():
        log.info("snmp_exporter đã nạp mật khẩu SNMP mới")
    for name in targets.write():
        log.info("Đã đổi danh sách thiết bị %s", name)
    JobRun.objects.update_or_create(
        name=WATCHER, defaults={"last_run_at": now, "last_success_at": now}
    )
