from django.core.management.base import BaseCommand

from core.loop import run_forever
from monitor import watch

HEARTBEAT = "/tmp/canh_bao"  # noqa: S108 (thư mục riêng của container)


class Command(BaseCommand):
    help = "Bộ xét cảnh báo: cứ 15 giây đưa danh sách thiết bị cho Prometheus, so với ngưỡng."

    def add_arguments(self, parser):
        parser.add_argument("--mot-lan", action="store_true", help="Chạy một lượt rồi thoát")

    def handle(self, *args, **options):
        if options["mot_lan"]:
            watch.tick()
        else:
            run_forever("Bộ xét cảnh báo", watch.tick, watch.TICK, HEARTBEAT)
