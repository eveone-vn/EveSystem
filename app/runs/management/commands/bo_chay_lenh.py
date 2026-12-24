from django.core.management.base import BaseCommand

from core.loop import run_forever
from runs import runner

HEARTBEAT = "/tmp/bo_chay_lenh"  # noqa: S108 (thư mục riêng của container)


class Command(BaseCommand):
    help = "Chạy các kịch bản đã duyệt trên thiết bị, thu hồi quyền hết hạn."

    def handle(self, *args, **options):
        run_forever("Bộ chạy lệnh", runner.Runner().tick, runner.TICK, HEARTBEAT)
