from django.core.management.base import BaseCommand

from assistant import runner
from core.loop import run_forever

HEARTBEAT = "/tmp/tro_ly"  # noqa: S108 (thư mục riêng của container)


class Command(BaseCommand):
    help = "Bộ trợ lý: lấy câu hỏi đã bấm Gửi, chuyển cho cổng AI, ghi câu trả lời."

    def handle(self, *args, **options):
        runner.recover()
        run_forever("Bộ trợ lý", runner.tick, runner.TICK, HEARTBEAT)
