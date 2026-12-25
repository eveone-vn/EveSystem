import time

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.utils import timezone
from django_otp.oath import totp
from django_otp.plugins.otp_static.models import StaticDevice

from access.catalog import EDIT, PARTS
from access.models import Member, Role
from accounts.models import AppDevice

CLOSED = ("kn", "td", "nt", "bt", "cl", "at", "sn", "ng", "tl")
PASSWORD = "mot-cau-dai-de-thu"


def code_for(device, shift=0):
    return f"{totp(device.bin_key, t0=-shift * 30):06d}"


class HttpsClient(Client):
    def __init__(self, **kwargs):
        super().__init__(
            HTTP_HOST=settings.EVE_HOST,
            HTTP_X_FORWARDED_PROTO="https",
            HTTP_X_FORWARDED_FOR="10.0.0.5",
            **kwargs,
        )


class AccountTestCase(TestCase):
    client_class = HttpsClient

    def setUp(self):
        # Tài khoản của EveSystem luôn là Super Admin (lệnh tao_tai_khoan).
        self.user = get_user_model().objects.create_user(
            "trung", password=PASSWORD, is_superuser=True
        )

    def set_admin(self, value, **levels):
        """Không phải Super Admin thì là nhân viên ở mọi chi nhánh, mức Xem, sửa ở các chức năng
        thường, không thấy các chức năng trong CLOSED, không làm được việc rủi ro nào.
        """
        self.user.is_superuser = value
        self.user.save()
        self.user.__dict__.pop("_rights", None)
        if not value and not Member.objects.filter(user=self.user).exists():
            now, usual = timezone.now(), {code: min(EDIT, part.top) for code, part in PARTS.items()}
            levels = usual | dict.fromkeys(CLOSED, 0) | levels
            role = Role.objects.create(code="rieng-1", name="Vai trò thử", levels=levels)
            Member.objects.create(
                user=self.user, role=role, is_everywhere=True, activated_at=now, told_at=now
            )

    def add_mfa(self):
        self.device = AppDevice.new(self.user, confirmed=True)
        return self.device

    def password_step(self, client=None, password=PASSWORD, username="trung", **extra):
        return (client or self.client).post(
            "/dang-nhap", {"username": username, "password": password, **extra}
        )

    def sign_in(self, client=None):
        client = client or self.client
        AppDevice.objects.filter(user=self.user, confirmed=True).exists() or self.add_mfa()
        self.password_step(client)
        # Mã đã dùng không dùng lại được, nên quên mốc cũ để đăng nhập nhiều lần trong một phút.
        AppDevice.objects.update(last_t=-1)
        response = client.post("/dang-nhap/ma", {"code": code_for(self.device)})
        self.assertRedirects(response, "/", fetch_redirect_response=False)
        AppDevice.objects.update(last_t=int(time.time()) // 30 - 2)

    def client_of(self, user):
        """Trình duyệt khác, đã đăng nhập bằng tài khoản này."""
        client, device = self.client_class(), AppDevice.new(user, confirmed=True)
        self.password_step(client, username=user.get_username())
        response = client.post("/dang-nhap/ma", {"code": code_for(device)})
        self.assertRedirects(response, "/", fetch_redirect_response=False)
        return client

    def clear_wait(self):
        """Bỏ thời gian chờ giữa hai lần nhập sai để kiểm thử chạy nhanh."""
        for model in (AppDevice, StaticDevice):
            model.objects.update(throttling_failure_timestamp=None, throttling_failure_count=0)
