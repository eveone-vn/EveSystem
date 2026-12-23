"""Vòng lặp chung của các container chạy nền: worker, canh-bao."""

import logging
import signal
import threading
from datetime import timedelta
from pathlib import Path

from django.db import close_old_connections

log = logging.getLogger("eve.loop")
RETRY = timedelta(seconds=30)


def run_forever(name, tick, every, heartbeat):
    """Gọi tick đều đặn tới khi Docker báo dừng.

    Một lượt lỗi thì ghi nhật ký rồi thử lại, không thoát. Chỉ lượt thành công mới
    chạm vào file heartbeat, Docker xem file này để biết container còn làm việc.
    """
    stop = threading.Event()
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: stop.set())
    log.info("%s bắt đầu", name)
    while not stop.is_set():
        close_old_connections()
        try:
            tick()
            Path(heartbeat).touch()
            wait = every
        except Exception:
            wait = min(every, RETRY)
            log.exception("%s bị lỗi, thử lại sau %d giây", name, wait.total_seconds())
        stop.wait(wait.total_seconds())
    log.info("%s dừng", name)
