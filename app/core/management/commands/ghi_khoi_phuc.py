from django.core.management.base import BaseCommand

from audit.log import record
from audit.models import AuditEvent
from core.backup import TRIAL


class Command(BaseCommand):
    help = "Ghi lần khôi phục vào nhật ký kiểm toán. scripts/khoi-phuc.sh gọi lệnh này."

    def add_arguments(self, parser):
        parser.add_argument("ma", help="Mã bản backup")
        parser.add_argument("luc", help="Thời gian của bản backup")
        parser.add_argument("--thu", action="store_true", help="Chỉ là lần thử")

    def handle(self, *args, ma, luc, thu, **options):
        what = TRIAL if thu else "Khôi phục dữ liệu"
        record(AuditEvent.Action.BACKUP, f"{what} từ bản {ma} lúc {luc}")
