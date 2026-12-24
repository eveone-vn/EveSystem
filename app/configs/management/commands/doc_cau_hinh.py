from django.core.management.base import BaseCommand

from configs import runner
from core.loop import run_forever

HEARTBEAT = "/tmp/doc_cau_hinh"  # noqa: S108 (thư mục riêng của container)


class Command(BaseCommand):
    help = "Đọc cấu hình, bảng ARP của thiết bị mỗi đêm hoặc khi có yêu cầu từ trang web."

    def handle(self, *args, **options):
        run_forever("Bộ đọc cấu hình", runner.Reader().tick, runner.TICK, HEARTBEAT)
