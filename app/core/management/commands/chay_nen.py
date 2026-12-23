import logging
import signal
import threading
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import DatabaseError, close_old_connections

from core import jobs

log = logging.getLogger("eve.jobs")
HEARTBEAT = Path("/tmp/chay_nen")  # noqa: S108 (thư mục riêng của container)


class Command(BaseCommand):
    help = "Bộ chạy nền: cứ 10 phút tìm việc tới hạn rồi chạy."

    def add_arguments(self, parser):
        parser.add_argument("--mot-lan", action="store_true", help="Chạy một lượt rồi thoát")

    def handle(self, *args, **options):
        if options["mot_lan"]:
            self.tick()
            return
        stop = threading.Event()
        for name in (signal.SIGTERM, signal.SIGINT):
            signal.signal(name, lambda *_: stop.set())
        log.info("Bộ chạy nền bắt đầu")
        while not stop.is_set():
            close_old_connections()
            try:
                self.tick()
                HEARTBEAT.touch()
                wait = jobs.TICK.total_seconds()
            except DatabaseError:
                log.exception("Chưa kết nối được cơ sở dữ liệu, thử lại sau 30 giây")
                wait = 30
            stop.wait(wait)
        log.info("Bộ chạy nền dừng")

    def tick(self):
        jobs.run_due()
        jobs.beat()
