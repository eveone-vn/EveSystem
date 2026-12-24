from django.core.management.base import BaseCommand

from core.loop import run_forever
from delivery import loop

HEARTBEAT = "/tmp/gui_tin"  # noqa: S108 (thư mục riêng của container)


class Command(BaseCommand):
    help = "Bộ gửi tin: lấy tin trong hàng đợi, gửi qua chat, email, báo EveSystem còn chạy."

    def handle(self, *args, **options):
        run_forever("Bộ gửi tin", loop.tick, loop.TICK, HEARTBEAT)
