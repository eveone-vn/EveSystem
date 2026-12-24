from django.core.management.base import BaseCommand

from configs import runner
from core.loop import run_forever
from rescue.build import Keeper

HEARTBEAT = "/tmp/doc_cau_hinh"  # noqa: S108 (thư mục riêng của container)


class Command(BaseCommand):
    help = "Đọc cấu hình, bảng ARP của thiết bị mỗi đêm hoặc khi có yêu cầu từ trang web."

    def handle(self, *args, **options):
        reader, keeper = runner.Reader(), Keeper()

        def tick():
            reader.tick()
            keeper.tick()

        run_forever("Bộ đọc cấu hình", tick, runner.TICK, HEARTBEAT)
