"""Một lượt của container canh-bao."""

import logging
from datetime import timedelta

from django.utils import timezone

from alerts.engine import Engine
from assess import rescore
from core.models import JobRun
from diagram import lldp
from directory.findings import tell_new
from expiry import ssl_dates
from internet import runner as speed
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


def _apart(name, work, *arguments):
    """Việc phụ hỏng thì chỉ ghi nhật ký, không làm dừng việc xét cảnh báo."""
    try:
        work(*arguments)
    except Exception:
        log.exception("Bước %s bị lỗi", name)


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
    _apart("quét lỗ hổng", scans.tick, now)
    _apart("đo tốc độ Internet", speed.tick, now)
    _apart("ghi phát hiện AD", tell_new)
    _apart("chấm lại hệ thống", rescore.tick, now)
    lldp.refresh_next(now)
    JobRun.objects.update_or_create(
        name=WATCHER, defaults={"last_run_at": now, "last_success_at": now}
    )
