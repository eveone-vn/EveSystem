import getpass

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Tạo tài khoản quản trị đầu tiên. Bản v0.1.0 chỉ có một tài khoản."

    def add_arguments(self, parser):
        parser.add_argument("ten", help="Tên đăng nhập")

    def handle(self, *args, ten, **options):
        User = get_user_model()
        if User.objects.exists():
            raise CommandError("Đã có tài khoản. Đổi mật khẩu bằng lệnh changepassword.")
        user = User(username=ten, is_staff=True, is_superuser=True)
        try:
            user.clean_fields(exclude=["password"])
            password = getpass.getpass("Mật khẩu (từ 12 ký tự, không hiện khi gõ): ")
            validate_password(password, user)
        except ValidationError as error:
            raise CommandError(". ".join(error.messages)) from None
        if password != getpass.getpass("Nhập lại mật khẩu: "):
            raise CommandError("Hai lần nhập chưa giống nhau. Chạy lại lệnh.")
        user.set_password(password)
        user.save()
        self.stdout.write(f"Đã tạo tài khoản {ten}. Đăng nhập trên trình duyệt để cài MFA.")
