from django.core.management.base import BaseCommand

from chat.models import Attachment, Chat, Folder, Hint, Step, Turn
from chat.seal import in_the_open, rewrite


class Command(BaseCommand):
    help = (
        "Ghi lại các cuộc trò chuyện dạng chữ thường, chỉ dùng ngay trước khi quay về bản v0.1.6 "
        "trở về trước vì bản đó không đọc được nội dung đã mã hoá. Thêm --khoa để mã hoá lại."
    )

    def add_arguments(self, parser):
        parser.add_argument("--khoa", action="store_true", help="Mã hoá lại như cũ")

    def handle(self, *args, khoa, **options):
        models = (Folder, Chat, Turn, Step, Attachment, Hint)
        if khoa:
            count = rewrite(models)
        else:
            with in_the_open():
                count = rewrite(models)
        self.stdout.write(f"Đã {'mã hoá' if khoa else 'mở mã'} {count} dòng")
