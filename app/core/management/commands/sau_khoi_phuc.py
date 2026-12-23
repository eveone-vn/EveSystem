from django.contrib.sessions.models import Session
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand, CommandError

from accounts.models import User
from audit.models import AuditEvent
from inventory.models import Device
from work.models import Photo, Task


class Command(BaseCommand):
    help = "Kiểm tra dữ liệu ngay sau khi khôi phục. scripts/khoi-phuc.sh gọi lệnh này."

    def add_arguments(self, parser):
        parser.add_argument(
            "--xoa-phien", action="store_true", help="Đăng xuất mọi máy đang đăng nhập"
        )

    def handle(self, *args, xoa_phien, **options):
        if xoa_phien:
            Session.objects.all().delete()
        parts = [("tài khoản", User), ("thiết bị", Device), ("việc", Task), ("ảnh", Photo)]
        counts = [f"{model.objects.count()} {name}" for name, model in parts]
        counts.append(f"{AuditEvent.objects.count()} dòng nhật ký kiểm toán")
        self.stdout.write("    Có " + ", ".join(counts))
        if not User.objects.exists():
            raise CommandError("Bản backup không có tài khoản nào")
        names = Photo.objects.values_list("file", flat=True).iterator()
        missing = sum(not default_storage.exists(name) for name in names)
        if missing:
            raise CommandError(f"Thiếu {missing} file ảnh so với sổ việc")
