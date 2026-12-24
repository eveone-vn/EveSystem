from django.core.management.base import BaseCommand, CommandError

from connect.models import DeviceAccount
from monitor.models import SnmpAccount
from vault.client import SecretLost, VaultProblem


class Command(BaseCommand):
    help = "Đối chiếu kho mật khẩu với cơ sở dữ liệu, không in mật khẩu. Chạy trong container cong."

    def add_arguments(self, parser):
        parser.add_argument(
            "--danh-dau", action="store_true", help="Đánh dấu mục thiếu để nhập lại, không báo lỗi"
        )

    def handle(self, *args, danh_dau, **options):
        total, lost = 0, []
        for account in [
            *SnmpAccount.objects.all(),
            *DeviceAccount.objects.select_related("device"),
        ]:
            names = [n for n in account.names if getattr(account, f"{n}_at", True)]
            total += len(names)
            try:
                for name in names:
                    account.secret(name)
            except SecretLost:
                lost.append(account)
            except VaultProblem as problem:
                raise CommandError(str(problem)) from None
        self.stdout.write(f"    Kho mật khẩu: {total} mục, thiếu {len(lost)} tài khoản")
        if lost and not danh_dau:
            raise CommandError("Kho mật khẩu thiếu dữ liệu so với cơ sở dữ liệu")
        for account in lost:
            type(account).objects.filter(pk=account.pk).update(is_lost=True)
            self.stdout.write(f"    LƯU Ý: nhập lại mật khẩu của {account}")
