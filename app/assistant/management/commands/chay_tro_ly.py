from django.core.management.base import BaseCommand

from assistant import runner as asks
from chat import runner as chats
from core.loop import run_forever

HEARTBEAT = "/tmp/tro_ly"  # noqa: S108 (thư mục riêng của container)


class Command(BaseCommand):
    help = "Bộ trợ lý: lấy câu hỏi đã bấm Gửi, chuyển cho cổng AI, ghi câu trả lời."

    def handle(self, *args, **options):
        asks.recover()
        chats.recover()
        run_forever("Bộ trợ lý", self._tick, asks.TICK, HEARTBEAT)

    @staticmethod
    def _tick():
        chats.tick()
        asks.tick()
