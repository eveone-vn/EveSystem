from django.core.management.base import BaseCommand

from core.loop import run_forever
from rollback.runner import Backs
from runs import runner

HEARTBEAT = "/tmp/bo_chay_lenh"  # noqa: S108 (thư mục riêng của container)


class Command(BaseCommand):
    help = "Chạy kịch bản, hoàn tác, khôi phục đã duyệt trên thiết bị, thu hồi quyền hết hạn."

    def handle(self, *args, **options):
        plays = runner.Runner()
        backs = Backs(plays.pool)

        def tick():
            plays.tick()
            backs.tick()

        run_forever("Bộ chạy lệnh", tick, runner.TICK, HEARTBEAT)
