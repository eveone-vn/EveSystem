from django.core.management.base import BaseCommand

from core.loop import run_forever
from journal import watch

HEARTBEAT = "/tmp/theo_doi"  # noqa: S108 (thư mục riêng của container)


class Command(BaseCommand):
    help = "Nghe nhật ký thiết bị để backup khi có người đăng nhập, sửa cấu hình."

    def handle(self, *args, **options):
        run_forever("Bộ theo dõi thiết bị", watch.Watcher().tick, watch.TICK, HEARTBEAT)
