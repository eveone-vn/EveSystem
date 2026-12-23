import time
from base64 import b32encode
from datetime import timedelta
from importlib import import_module
from io import StringIO
from unittest import mock

from axes.models import AccessAttempt
from django.apps import apps
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.core.management import call_command
from django.db import connection
from django.utils import timezone
from django_otp.plugins.otp_static.models import StaticToken
from django_otp.plugins.otp_totp.models import TOTPDevice

from accounts import mfa
from accounts.middleware import SIGNED_IN_AT
from accounts.models import AppDevice
from accounts.seal import MARK, SealBroken, seal, unseal
from audit.models import AuditEvent

from .helpers import PASSWORD, AccountTestCase, HttpsClient, code_for

SIGNED_IN = "/cai-dat"


class LoginTests(AccountTestCase):
    def assertSignedOut(self, client=None):
        response = (client or self.client).get(SIGNED_IN)
        self.assertRedirects(
            response, f"/dang-nhap?next={SIGNED_IN}", fetch_redirect_response=False
        )

    def test_every_page_needs_login(self):
        for path in ("/", "/cai-dat", "/cai-dat/mat-khau", "/cai-dat/ma-du-phong"):
            with self.subTest(path):
                self.assertRedirects(
                    self.client.get(path),
                    f"/dang-nhap?next={path}",
                    fetch_redirect_response=False,
                )
        self.assertEqual(self.client.post("/cai-dat/nhat-ky.xlsx").status_code, 302)

    def test_password_alone_does_not_sign_in(self):
        self.add_mfa()
        self.assertRedirects(self.password_step(), "/dang-nhap/ma")
        self.assertSignedOut()

    def test_password_then_code_signs_in(self):
        self.sign_in()
        self.assertContains(self.client.get(SIGNED_IN), "MFA đang bật")

    def test_code_cannot_be_used_twice(self):
        self.add_mfa()
        code = code_for(self.device)
        self.password_step()
        self.client.post("/dang-nhap/ma", {"code": code})
        other = HttpsClient()
        self.password_step(other)
        self.assertContains(other.post("/dang-nhap/ma", {"code": code}), "Mã chưa đúng")
        self.assertSignedOut(other)

    def test_wrong_and_malformed_codes_are_refused(self):
        self.add_mfa()
        self.password_step()
        for code in ("12345", "abcdef", "-12345", "１２３４５６", "1" * 12):
            self.clear_wait()
            AccessAttempt.objects.all().delete()
            with self.subTest(code):
                page = self.client.post("/dang-nhap/ma", {"code": code})
                self.assertContains(page, "Mã chưa đúng")
        self.assertSignedOut()

    def test_wrong_password_and_unknown_user_look_the_same(self):
        a = self.password_step(password="sai-mat-khau")
        b = self.password_step(username="khong-co")
        for page in (a, b):
            self.assertContains(page, "Tên đăng nhập hoặc mật khẩu chưa đúng")

    def test_typed_username_is_kept_but_password_is_not(self):
        page = self.password_step(password="sai-mat-khau")
        self.assertContains(page, 'value="trung"')
        self.assertNotContains(page, "sai-mat-khau")

    def test_code_page_needs_password_first(self):
        self.assertRedirects(self.client.get("/dang-nhap/ma"), "/dang-nhap")
        self.assertRedirects(self.client.get("/dang-nhap/cai-mfa"), "/dang-nhap")

    def test_password_step_expires(self):
        self.add_mfa()
        self.password_step()
        with mock.patch("accounts.views.time.time", return_value=9e9):
            page = self.client.post("/dang-nhap/ma", {"code": code_for(self.device)})
        self.assertRedirects(page, "/dang-nhap")

    def test_disabled_account_cannot_sign_in(self):
        self.add_mfa()
        self.password_step()
        get_user_model().objects.update(is_active=False)
        self.client.post("/dang-nhap/ma", {"code": code_for(self.device)})
        self.assertSignedOut()

    def test_session_id_changes_at_login(self):
        self.add_mfa()
        self.password_step()
        before = self.client.session.session_key
        self.client.post("/dang-nhap/ma", {"code": code_for(self.device)})
        self.assertNotEqual(before, self.client.session.session_key)

    def test_session_without_mfa_is_dropped(self):
        self.client.force_login(self.user, backend="django.contrib.auth.backends.ModelBackend")
        self.assertSignedOut()

    def test_next_only_follows_own_pages(self):
        self.add_mfa()
        for target, expected in ((SIGNED_IN, SIGNED_IN), ("https://evil.example/", "/")):
            AppDevice.objects.update(last_t=-1)
            client = HttpsClient()
            self.password_step(client, next=target)
            page = client.post("/dang-nhap/ma", {"code": code_for(self.device)})
            self.assertRedirects(page, expected, fetch_redirect_response=False)

    def test_logout_needs_post(self):
        self.sign_in()
        self.assertEqual(self.client.get("/dang-xuat").status_code, 405)
        self.client.post("/dang-xuat")
        self.assertSignedOut()

    def test_session_cookie_is_protected_and_lasts_30_minutes(self):
        self.sign_in()
        cookie = self.client.cookies["__Host-eve_session"]
        self.assertTrue(cookie["secure"] and cookie["httponly"])
        self.assertEqual(cookie["max-age"], 1800)

    def test_forms_need_csrf_token(self):
        client = HttpsClient()
        client.handler.enforce_csrf_checks = True
        self.assertEqual(self.password_step(client).status_code, 403)


class LockoutTests(AccountTestCase):
    def test_five_wrong_passwords_lock_for_15_minutes(self):
        for _ in range(4):
            self.assertNotContains(self.password_step(password="sai"), "Chờ 15 phút")
        self.assertContains(self.password_step(password="sai"), "Chờ 15 phút")
        self.assertContains(self.password_step(), "Chờ 15 phút")
        AccessAttempt.objects.update(
            attempt_time=AccessAttempt.objects.get().attempt_time - timedelta(minutes=16)
        )
        self.assertRedirects(self.password_step(), "/dang-nhap/cai-mfa")

    def test_wrong_codes_count_and_correct_password_does_not_reset(self):
        self.add_mfa()
        for _ in range(5):
            self.password_step()
            self.clear_wait()
            page = self.client.post("/dang-nhap/ma", {"code": "000000"})
        self.assertContains(page, "Chờ 15 phút")
        self.clear_wait()
        page = self.client.post("/dang-nhap/ma", {"code": code_for(self.device)})
        self.assertContains(page, "Chờ 15 phút")
        self.assertContains(self.password_step(), "Chờ 15 phút")
        self.assertEqual(AuditEvent.objects.filter(action="locked").count(), 1)

    def test_other_machine_is_not_locked(self):
        for _ in range(5):
            self.password_step(password="sai")
        other = HttpsClient()
        other.defaults["HTTP_X_FORWARDED_FOR"] = "10.0.0.6"
        self.assertRedirects(self.password_step(other), "/dang-nhap/cai-mfa")

    def test_quick_retry_after_wrong_code_must_wait(self):
        self.add_mfa()
        self.password_step()
        self.client.post("/dang-nhap/ma", {"code": "000000"})
        page = self.client.post("/dang-nhap/ma", {"code": code_for(self.device)})
        self.assertContains(page, "Chờ 1 giây")

    def test_waiting_time_is_exact_and_unlock_clears_it(self):
        self.add_mfa()
        AppDevice.objects.update(
            throttling_failure_timestamp=timezone.now(), throttling_failure_count=9
        )
        self.password_step()
        page = self.client.post("/dang-nhap/ma", {"code": code_for(self.device)})
        self.assertContains(page, "Chờ 5 phút")
        call_command("dat_lai_mfa", "trung", "--chi-mo-khoa", stdout=mock.Mock())
        page = self.client.post("/dang-nhap/ma", {"code": code_for(self.device)})
        self.assertRedirects(page, "/")


class SetupTests(AccountTestCase):
    def test_first_login_sets_up_mfa_and_shows_codes_once(self):
        self.assertRedirects(self.password_step(), "/dang-nhap/cai-mfa")
        first = self.client.get("/dang-nhap/cai-mfa")
        device = AppDevice.objects.get()
        self.assertFalse(device.confirmed)
        self.assertEqual(first.context["qr"], self.client.get("/dang-nhap/cai-mfa").context["qr"])
        self.assertContains(
            self.client.post("/dang-nhap/cai-mfa", {"code": "000000"}), "Mã chưa đúng"
        )
        self.clear_wait()
        page = self.client.post("/dang-nhap/cai-mfa", {"code": code_for(device)})
        codes = page.context["codes"]
        self.assertEqual(len(set(codes)), 8)
        stored = set(StaticToken.objects.values_list("token", flat=True))
        self.assertFalse(stored & {c.replace("-", "") for c in codes})
        self.assertRedirects(self.client.get("/dang-nhap/cai-mfa"), "/")
        self.assertEqual(self.client.get(SIGNED_IN).status_code, 200)

    def test_setup_is_refused_when_mfa_exists(self):
        self.add_mfa()
        self.password_step()
        self.assertRedirects(self.client.get("/dang-nhap/cai-mfa"), "/dang-nhap/ma")

    def test_key_on_page_matches_device(self):
        self.password_step()
        page = self.client.get("/dang-nhap/cai-mfa")
        key = page.context["key"].replace(" ", "")
        self.assertIn(f"secret={key}", AppDevice.objects.get().config_url)


class BackupCodeTests(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.add_mfa()
        self.codes = mfa.new_backup_codes(self.user)

    def use(self, code, client=None):
        client = client or HttpsClient()
        self.password_step(client)
        return client.post("/dang-nhap/ma", {"code": code, "cach": "du-phong"})

    def test_code_works_once_in_any_case(self):
        self.assertRedirects(
            self.use(self.codes[0].upper().replace("-", " ")), "/", fetch_redirect_response=False
        )
        self.assertContains(self.use(self.codes[0]), "Mã chưa đúng")
        self.assertEqual(mfa.codes_left(self.user), 7)

    def test_new_set_replaces_old_set(self):
        self.sign_in()
        page = self.client.post("/cai-dat/ma-du-phong", {"code": code_for(self.device)})
        self.assertEqual(len(page.context["codes"]), 8)
        self.assertContains(self.use(self.codes[1]), "Mã chưa đúng")
        self.clear_wait()
        self.assertEqual(self.use(page.context["codes"][1]).status_code, 302)

    def test_new_set_needs_mfa_code(self):
        self.sign_in()
        page = self.client.post("/cai-dat/ma-du-phong", {"code": "000000"})
        self.assertContains(page, "Mã chưa đúng")
        self.assertEqual(self.use(self.codes[2]).status_code, 302)


class PasswordTests(AccountTestCase):
    NEW = "cau-moi-cung-dai-lam"

    def change(self, old=PASSWORD, new=NEW, again=NEW):
        return self.client.post("/cai-dat/mat-khau", {"old": old, "new": new, "again": again})

    def test_change_signs_out_other_machines(self):
        other = HttpsClient()
        self.sign_in(other)
        self.sign_in()
        self.assertRedirects(self.change(), "/cai-dat")
        self.assertEqual(other.get(SIGNED_IN).status_code, 302)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(self.NEW))

    def test_errors_sit_next_to_the_field(self):
        self.sign_in()
        self.assertContains(self.change(old="sai"), "Mật khẩu hiện tại chưa đúng")
        self.assertContains(self.change(again="khac"), "chưa giống nhau")
        self.assertContains(self.change(new="ngan", again="ngan"), "từ 12 ký tự")
        self.assertContains(self.change(new="123456789012", again="123456789012"), "toàn số")


class CommandTests(AccountTestCase):
    def test_create_account_only_once(self):
        from django.core.management import CommandError, call_command

        with self.assertRaisesMessage(CommandError, "Đã có tài khoản"):
            call_command("tao_tai_khoan", "khac")
        self.user.delete()
        with mock.patch("getpass.getpass", return_value="ngan"):
            with self.assertRaisesMessage(CommandError, "12 ký tự"):
                call_command("tao_tai_khoan", "trung")
        with mock.patch("getpass.getpass", return_value=PASSWORD):
            call_command("tao_tai_khoan", "trung", stdout=mock.Mock())
        self.assertTrue(get_user_model().objects.get().check_password(PASSWORD))

    def test_reset_mfa_signs_out_and_unlocks(self):
        from django.core.management import call_command

        self.sign_in()
        for _ in range(5):
            self.password_step(HttpsClient(), password="sai")
        call_command("dat_lai_mfa", "trung", stdout=mock.Mock())
        self.assertEqual(self.client.get(SIGNED_IN).status_code, 302)
        self.assertEqual(
            Session.objects.filter(session_key=self.client.session.session_key).count(), 0
        )
        self.assertRedirects(
            self.password_step(HttpsClient()), "/dang-nhap/cai-mfa", fetch_redirect_response=False
        )


class SessionLimitTests(AccountTestCase):
    def test_busy_session_still_ends_after_12_hours(self):
        self.sign_in()
        session = self.client.session
        session[SIGNED_IN_AT] = int(time.time()) - 12 * 3600 + 60
        session.save()
        self.assertEqual(self.client.get(SIGNED_IN).status_code, 200)
        session[SIGNED_IN_AT] = int(time.time()) - 12 * 3600 - 1
        session.save()
        self.assertEqual(self.client.get(SIGNED_IN).status_code, 302)
        event = AuditEvent.objects.filter(action=AuditEvent.Action.LOGOUT).first()
        self.assertEqual(event.actor, self.user)
        self.assertIn("quá thời gian tối đa", event.summary)

    def test_session_from_before_the_limit_is_ended(self):
        self.sign_in()
        session = self.client.session
        del session[SIGNED_IN_AT]
        session.save()
        self.assertEqual(self.client.get(SIGNED_IN).status_code, 302)


class SealedKeyTests(AccountTestCase):
    def test_key_is_not_readable_in_the_database(self):
        device = self.add_mfa()
        plain = device.bin_key
        with connection.cursor() as cursor:
            cursor.execute("SELECT key FROM otp_totp_totpdevice")
            stored = cursor.fetchone()[0]
        self.assertTrue(stored.startswith(MARK))
        self.assertNotIn(plain.hex(), stored)
        self.assertNotIn(b32encode(plain).decode(), stored)

    def test_sealed_key_does_not_open_for_another_user(self):
        sealed = seal(b"x" * 20, 1)
        self.assertEqual(unseal(sealed, 1), b"x" * 20)
        with self.assertRaises(SealBroken):
            unseal(sealed, 2)

    def test_migration_keeps_existing_phones_working(self):
        plain = bytes(range(20))
        old = TOTPDevice.objects.create(user=self.user, confirmed=True, key=plain.hex())
        step = import_module("accounts.migrations.0002_ma_hoa_khoa_mfa")
        step.lock(apps, None)
        step.lock(apps, None)
        self.device = AppDevice.objects.get(pk=old.pk)
        self.assertEqual(self.device.bin_key, plain)
        self.sign_in()
        self.assertEqual(self.client.get(SIGNED_IN).status_code, 200)
        step.unlock(apps, None)
        old.refresh_from_db()
        self.assertEqual(old.key, plain.hex())

    def test_changed_secret_key_is_explained(self):
        device = self.add_mfa()
        code = code_for(device)
        self.password_step()
        with self.settings(SECRET_KEY="khoa-cua-may-moi-" * 4):
            self.password_step()
            page = self.client.post("/dang-nhap/ma", {"code": code})
            self.assertContains(page, "dat_lai_mfa")
            page = self.client.post("/dang-nhap/ma", {"code": "abcde-fghjk", "cach": "du-phong"})
            self.assertContains(page, "dat_lai_mfa")
            out = StringIO()
            call_command("sau_khoi_phuc", stdout=out)
            self.assertIn("MFA của trung", out.getvalue())
            self.assertEqual(self.client.get(SIGNED_IN).status_code, 302)
