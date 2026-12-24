"""Một lượt của container canh-bao."""

import logging
from datetime import timedelta

from django.utils import timezone

from alerts.engine import Engine
from core.models import JobRun
from diagram import lldp
from expiry import ssl_dates
from scans import runner as scans

from . import moving, targets
from .agent import CertificateFiles
from .snmp import AuthFile

log = logging.getLogger("eve.monitor")

TICK = timedelta(seconds=15)
WATCHER = "bo-canh-bao"
auth_file = AuthFile()
certificate_files = CertificateFiles()
engine = Engine()


def _scan(now):
    """Bộ quét hỏng thì chỉ ghi nhật ký, không làm dừng việc xét cảnh báo."""
    try:
        scans.tick(now)
    except Exception:
        log.exception("Bước quét lỗ hổng bị lỗi")


def tick(now=None):
    now = now or timezone.now()
    moving.run(now)
    # Mật khẩu trước, danh sách sau, để thiết bị mới có mật khẩu ngay từ lần hỏi đầu.
    if auth_file.sync():
        log.info("snmp_exporter đã nạp mật khẩu SNMP mới")
    if certificate_files.sync():
        log.info("Đã ghi chứng chỉ để hỏi agent")
    for name in targets.write():
        log.info("Đã đổi danh sách thiết bị %s", name)
    engine.run(now)
    ssl_dates.refresh_next(now)
    _scan(now)
    lldp.refresh_next(now)
    JobRun.objects.update_or_create(
        name=WATCHER, defaults={"last_run_at": now, "last_success_at": now}
    )
