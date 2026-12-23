from django.core.management.base import BaseCommand

from core import jobs
from core.loop import run_forever

HEARTBEAT = "/tmp/chay_nen"  # noqa: S108 (thư mục riêng của container)


class Command(BaseCommand):
    help = "Bộ chạy nền: cứ 10 phút tìm việc tới hạn rồi chạy."

    def add_arguments(self, parser):
        parser.add_argument("--mot-lan", action="store_true", help="Chạy một lượt rồi thoát")

    def handle(self, *args, **options):
        if options["mot_lan"]:
            self.tick()
        else:
            run_forever("Bộ chạy nền", self.tick, jobs.TICK, HEARTBEAT)

    def tick(self):
        jobs.run_due()
        jobs.beat()
