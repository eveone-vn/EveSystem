"""Tự đổi ngày hết hạn của mục SSL theo chứng chỉ đang chạy trên máy chủ."""

import logging
from datetime import timedelta

from django.db import models
from django.utils import timezone

from monitor import tls

from .models import Expiry

log = logging.getLogger("eve.expiry")

EVERY = timedelta(hours=6)
RETRY = timedelta(hours=1)


def refresh(row, now=None):
    """Đọc lại một mục. Ngày đổi thì nhật ký kiểm toán có một dòng."""
    row.checked_at = now or timezone.now()
    try:
        row.expires_on = tls.expiry_of(row.ssl_address)
        row.check_problem = ""
    except tls.Unreadable as error:
        # Giữ ngày cũ, vẫn nhắc theo ngày đó.
        row.check_problem = str(error)
    row.save(update_fields=["expires_on", "checked_at", "check_problem"])


def refresh_next(now=None):
    """Mỗi lượt chỉ đọc một mục, máy chủ không trả lời cũng không làm chậm việc xét cảnh báo."""
    now = now or timezone.now()
    rows = Expiry.objects.filter(is_active=True, kind=Expiry.Kind.SSL).exclude(ssl_address="")
    due = models.Q(checked_at=None) | models.Q(checked_at__lte=now - EVERY)
    due |= models.Q(checked_at__lte=now - RETRY) & ~models.Q(check_problem="")
    row = rows.filter(due).order_by(models.F("checked_at").asc(nulls_first=True)).first()
    if row:
        refresh(row, now)
        log.info("Đã đọc hạn chứng chỉ của %s: %s", row, row.check_problem or row.expires_on)
    return row
