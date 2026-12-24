"""Phần của bộ chạy lệnh: mỗi yêu cầu kiểm tra AD một tiến trình riêng, xong thì kết thúc.

Mật khẩu chỉ có trong bộ nhớ của tiến trình đó nên không còn lại trong bộ chạy lệnh.
"""

import logging
import subprocess
import sys

from django.conf import settings
from django.utils import timezone

from .models import Check

log = logging.getLogger("eve.directory")
SECONDS = 10 * 60
CUT = "Bộ kiểm tra bị ngắt giữa chừng"


def _spawn(check):
    command = [sys.executable, "manage.py", "kiem_tra_ad", str(check.pk)]
    subprocess.run(command, cwd=settings.BASE_DIR, timeout=SECONDS, check=False)  # noqa: S603


def _fail(checks, note):
    checks.filter(state__in=Check.LIVE).update(
        state=Check.State.FAILED, note=note, token="", ended_at=timezone.now()
    )


def run_next():
    """Làm hết các yêu cầu đang chờ, từng cái một. Một luồng duy nhất gọi hàm này."""
    # Chỉ một luồng làm việc này nên dòng đang chạy là dòng bị bỏ dở từ lần khởi động trước.
    _fail(Check.objects.filter(state=Check.State.RUNNING), CUT)
    while check := Check.objects.filter(state=Check.State.WAITING).order_by("asked_at").first():
        row = Check.objects.filter(pk=check.pk)
        row.update(state=Check.State.RUNNING)
        try:
            _spawn(check)
        except (OSError, subprocess.TimeoutExpired) as error:
            log.error("Không chạy được kiểm tra AD (%s)", type(error).__name__)
        _fail(row, CUT)
