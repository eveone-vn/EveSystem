import time

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django_otp.oath import totp
from django_otp.plugins.otp_static.models import StaticDevice

from accounts.models import AppDevice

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

    def set_admin(self, value):
        self.user.is_superuser = value
        self.user.save()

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

    def clear_wait(self):
        """Bỏ thời gian chờ giữa hai lần nhập sai để kiểm thử chạy nhanh."""
        for model in (AppDevice, StaticDevice):
            model.objects.update(throttling_failure_timestamp=None, throttling_failure_count=0)
