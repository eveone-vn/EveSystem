from axes.utils import reset as unlock
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.core.management.base import BaseCommand, CommandError

from accounts import mfa
from audit.log import record
from audit.models import AuditEvent


class Command(BaseCommand):
    help = "Dùng khi mất điện thoại, hết mã dự phòng hoặc cần mở khoá đăng nhập ngay."

    def add_arguments(self, parser):
        parser.add_argument("ten", help="Tên đăng nhập")
        parser.add_argument(
            "--chi-mo-khoa", action="store_true", help="Chỉ mở khoá, giữ nguyên MFA đang dùng"
        )

    def handle(self, *args, ten, chi_mo_khoa, **options):
        user = get_user_model().objects.filter(username=ten).first()
        if user is None:
            raise CommandError(f"Không có tài khoản {ten}")
        unlock(username=ten)
        if chi_mo_khoa:
            mfa.clear_wait(user)
            record(
                AuditEvent.Action.MFA, f"Mở khoá đăng nhập cho {ten} bằng lệnh trên VM", obj=user
            )
            self.stdout.write(f"Đã mở khoá đăng nhập cho {ten}.")
            return
        mfa.reset(user)
        for session in Session.objects.iterator():
            if session.get_decoded().get("_auth_user_id") == str(user.pk):
                session.delete()
        record(AuditEvent.Action.MFA, f"Đặt lại MFA của {ten} bằng lệnh trên VM", obj=user)
        self.stdout.write(f"Đã đặt lại MFA của {ten}. Lần đăng nhập tới sẽ cài MFA mới.")
