import time
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import override_settings

from accounts.models import AppDevice, Passkey
from alerts.models import Message
from audit.models import AuditEvent

from .authenticator import Authenticator
from .helpers import PASSWORD, AccountTestCase, HttpsClient, code_for

LIST = "/cai-dat/xac-minh"
NEW, SCAN = f"{LIST}/them", f"{LIST}/them/quet"


class PasskeyCase(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.sign_in()
        self.phone = Authenticator()

    def confirm(self, **data):
        # Mã đã dùng không dùng lại được, quên mốc cũ để xác nhận nhiều lần trong một phút.
        AppDevice.objects.update(last_t=-1)
        return self.client.post(
            NEW, {"name": "Điện thoại", "password": PASSWORD, "code": code_for(self.device)} | data
        )

    def register(self, phone=None):
        self.assertRedirects(self.confirm(), SCAN)
        options = self.client.post(f"{NEW}/hoi").json()
        return self.client.post(SCAN, {"passkey": (phone or self.phone).create(options)})

    def other(self):
        """Trình duyệt khác, đã đúng mật khẩu."""
        client = HttpsClient()
        self.password_step(client)
        return client

    def answer(self, client, phone=None):
        return (phone or self.phone).sign(client.post("/xac-minh").json())


class RegisterTests(PasskeyCase):
    def test_register_records_and_tells(self):
        response = self.register()
        self.assertRedirects(response, LIST)
        passkey = Passkey.objects.get()
        self.assertEqual((passkey.name, passkey.host), ("Điện thoại", "eve.internal"))
        self.assertTrue(
            AuditEvent.objects.filter(summary__startswith="Đăng ký máy xác minh Điện thoại")
        )
        text = Message.objects.get().text
        self.assertIn("Máy: Điện thoại", text)
        self.assertNotIn("10.0.0.5", text)
        self.assertContains(self.client.get(LIST), "Máy đã đăng ký: 1")

    def test_open_session_alone_cannot_add_a_machine(self):
        self.assertEqual(self.client.post(f"{NEW}/hoi").status_code, 403)
        self.assertRedirects(self.client.get(SCAN), NEW)
        self.assertContains(self.confirm(password="sai"), "Mật khẩu chưa đúng")
        self.assertContains(self.confirm(code="000000"), "Mã chưa đúng")
        self.assertRedirects(self.client.post(SCAN, {"passkey": "{}"}), NEW)
        self.assertFalse(Passkey.objects.exists())

    def test_confirmation_lasts_five_minutes_and_works_once(self):
        self.register()
        self.assertEqual(self.client.post(f"{NEW}/hoi").status_code, 403)
        self.confirm()
        with patch("accounts.views.time.time", return_value=time.time() + 301):
            self.assertEqual(self.client.post(f"{NEW}/hoi").status_code, 403)

    def test_bad_answers_are_refused(self):
        self.confirm()
        wrong_site = Authenticator("eve.example")
        no_finger = Authenticator()
        no_finger.verified = 0
        for name, phone in (("trang khác", wrong_site), ("không quét", no_finger)):
            with self.subTest(name):
                options = self.client.post(f"{NEW}/hoi").json()
                page = self.client.post(SCAN, {"passkey": phone.create(options)})
                self.assertContains(page, "Chưa đăng ký được máy này")
        for text in ("", "{", "[]", "null", '{"id": 1}'):
            with self.subTest(text):
                self.client.post(f"{NEW}/hoi")
                self.assertContains(self.client.post(SCAN, {"passkey": text}), "Chưa đăng ký được")
        # Dùng lại câu trả lời cũ thì thử thách đã hết hiệu lực.
        self.assertContains(self.client.post(SCAN, {"passkey": "{}"}), "quá 5 phút")
        self.assertFalse(Passkey.objects.exists())

    def test_same_machine_is_listed_so_browser_refuses_it(self):
        self.register()
        self.confirm()
        options = self.client.post(f"{NEW}/hoi").json()
        self.assertEqual(len(options["excludeCredentials"]), 1)
        page = self.client.post(SCAN, {"passkey": self.phone.create(options)})
        self.assertContains(page, "đã đăng ký rồi")

    @override_settings(EVE_HOST="10.0.0.9", ALLOWED_HOSTS=["*"])
    def test_ip_address_explains_and_offers_nothing(self):
        page = self.client.get(LIST)
        self.assertContains(page, "đang mở bằng địa chỉ IP")
        self.assertNotContains(page, "Đăng ký máy này")
        self.assertRedirects(self.client.get(NEW), LIST)


class SignInTests(PasskeyCase):
    def test_sign_in_with_face(self):
        self.register()
        client = self.other()
        self.assertContains(client.get("/dang-nhap/ma"), "Dùng Face ID, vân tay")
        response = client.post("/dang-nhap/ma", {"passkey": self.answer(client)})
        self.assertRedirects(response, "/", fetch_redirect_response=False)
        self.assertEqual(client.get(LIST).status_code, 200)
        self.assertTrue(
            AuditEvent.objects.filter(summary="Thành công, xác minh bằng máy Điện thoại")
        )
        passkey = Passkey.objects.get()
        self.assertEqual(passkey.sign_count, self.phone.count)
        self.assertIsNotNone(passkey.last_used_at)
        # Trình duyệt này đã dùng được thì lần sau đưa nút lên trước.
        client.post("/dang-xuat")
        self.password_step(client)
        self.assertContains(client.get("/dang-nhap/ma"), "Xác minh là anh")

    def test_password_is_still_needed(self):
        self.register()
        client = HttpsClient()
        self.assertEqual(client.post("/xac-minh").status_code, 403)
        self.assertRedirects(client.post("/dang-nhap/ma", {"passkey": "{}"}), "/dang-nhap")

    def test_code_still_works_and_is_still_required(self):
        self.register()
        client = self.other()
        self.assertContains(client.post("/dang-nhap/ma", {}), "Nhập mã 6 số")
        AppDevice.objects.update(last_t=-1)
        response = client.post("/dang-nhap/ma", {"code": code_for(self.device)})
        self.assertRedirects(response, "/", fetch_redirect_response=False)

    def refused(self, client, answer, text="Chưa xác minh được máy này"):
        self.assertContains(client.post("/dang-nhap/ma", {"passkey": answer}), text)
        self.assertEqual(client.get(LIST).status_code, 302)

    def test_attacks_are_refused_and_counted(self):
        self.register()
        client = self.other()
        stranger = Authenticator()
        stranger.id = self.phone.id
        self.refused(client, self.answer(client, stranger))
        self.phone.verified = 0
        self.refused(client, self.answer(client))
        self.phone.verified = 4
        self.phone.origin = "https://eve.example"
        self.refused(client, self.answer(client))
        self.phone.origin = "https://eve.internal"
        # Máy bị sao chép: số lần ký thấp hơn số đã biết.
        Passkey.objects.update(sign_count=1000)
        self.refused(client, self.answer(client))
        client.post("/xac-minh")
        self.refused(client, "rác", "Nhập sai quá nhiều lần")
        self.assertEqual(AuditEvent.objects.filter(action="login_failed").count(), 5)
        # Đang khoá thì chữ ký đúng cũng không vào được.
        Passkey.objects.update(sign_count=0)
        self.refused(client, self.answer(client), "Nhập sai quá nhiều lần")

    def test_answer_cannot_be_replayed(self):
        self.register()
        client, thief = self.other(), self.other()
        answer = self.answer(client)
        thief.post("/xac-minh")
        self.refused(thief, answer)
        client.post("/dang-nhap/ma", {"passkey": answer})
        late = self.other()
        self.refused(late, answer, "quá 5 phút")
        # Hết giờ không phải là dò mật khẩu nên không tính là nhập sai.
        self.assertEqual(AuditEvent.objects.filter(action="login_failed").count(), 1)

    def test_other_account_cannot_use_my_machine(self):
        self.register()
        other = type(self.user).objects.create_user("lan", password=PASSWORD)
        AppDevice.new(other, confirmed=True)
        client = HttpsClient()
        self.password_step(client, username="lan")
        self.assertEqual(client.post("/xac-minh").status_code, 403)
        self.assertNotContains(client.get("/dang-nhap/ma"), "Dùng Face ID, vân tay")


class UseTests(PasskeyCase):
    def test_face_replaces_code_when_asked_again(self):
        self.register()
        page = self.client.post("/cai-dat/ma-du-phong", {"passkey": self.answer(self.client)})
        self.assertEqual(len(page.context["codes"]), 8)
        self.assertTrue(AuditEvent.objects.filter(summary__startswith="Tạo lại 8 mã"))

    def test_removing_a_machine_ends_its_sessions(self):
        self.register()
        client = self.other()
        client.post("/dang-nhap/ma", {"passkey": self.answer(client)})
        url = f"{LIST}/{Passkey.objects.get().pk}/go"
        self.assertContains(client.get(url), "Phiên này đang mở bằng chính máy đó")
        self.assertRedirects(self.client.post(url), LIST)
        self.assertRedirects(client.get(LIST), f"/dang-nhap?next={LIST}")
        self.assertTrue(AuditEvent.objects.filter(summary__startswith="Gỡ máy xác minh Điện thoại"))

    def test_other_account_cannot_remove_my_machine(self):
        self.register()
        other = type(self.user).objects.create_user("lan", password=PASSWORD)
        Passkey.objects.update(user=other)
        url = f"{LIST}/{Passkey.objects.get().pk}/go"
        self.assertEqual(self.client.post(url).status_code, 404)

    def test_reset_command_removes_machines(self):
        self.register()
        call_command("dat_lai_mfa", "trung", stdout=StringIO())
        self.assertFalse(Passkey.objects.exists())

    def test_moved_to_other_name(self):
        self.register()
        Passkey.objects.update(host="cu.internal")
        self.assertContains(self.client.get(LIST), "Đăng ký ở cu.internal")
        self.assertEqual(self.client.post("/xac-minh").status_code, 403)
