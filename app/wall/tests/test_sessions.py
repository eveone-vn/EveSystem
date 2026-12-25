"""Tài khoản chỉ xem, phiên chạy 24/24: vào được từ đâu, giữ tới lúc nào, mở được gì."""

from datetime import timedelta
from unittest import mock

from django.utils import timezone

from accounts.lock import LOCKED
from accounts.tests.helpers import PASSWORD, HttpsClient, code_for
from audit.models import AuditEvent
from wall.models import WallPage, WallSession
from wall.sessions import COOKIE, WRONG

from .helpers import SECRET, WallTestCase


class LoginTests(WallTestCase):
    def test_login_opens_the_chosen_screen(self):
        answer = self.log_in(number=2)
        self.assertRedirects(answer, "/man-hinh/2", fetch_redirect_response=False)
        cookie = answer.cookies[COOKIE]
        self.assertTrue(cookie["secure"] and cookie["httponly"])
        self.assertEqual(
            (cookie["samesite"], cookie["max-age"], cookie["path"]), ("Strict", "", "/")
        )
        self.assertNotIn("sessionid", " ".join(answer.cookies))
        self.assertNotIn(cookie.value, str(WallSession.objects.values()))
        self.assertEqual(self.ask(self.open(number=2)).status_code, 200)

    def test_every_mistake_gets_the_same_answer(self):
        self.viewer.networks = ["10.0.0.0/29"]
        self.viewer.save()
        wrong = [{"username": "khong-co"}, {"password": "sai-roi-nhe"}, {"code": "000000"}]
        wrong += [{"code": ""}, {"username": "trung", "password": PASSWORD}]
        for change in wrong:
            with self.subTest(change=change):
                self.clear_wait()
                self.assertContains(self.log_in(**change), WRONG)
        self.assertFalse(WallSession.objects.exists())

    def test_only_from_the_allowed_addresses(self):
        self.viewer.networks = ["10.10.0.21", "10.20.0.0/24"]
        self.viewer.save()
        # Vẫn băm mật khẩu một lần, nếu không đo thời gian là biết tên này có thật.
        with mock.patch("wall.sessions.make_password") as hashed:
            self.assertContains(self.log_in(), WRONG)
        hashed.assert_called_once()
        for ip, status in (("10.10.0.22", 200), ("10.10.0.21", 302), ("10.20.0.9", 302)):
            self.code.refresh_from_db()
            self.code.last_t = -1
            self.code.save()
            client = HttpsClient()
            client.defaults["HTTP_X_FORWARDED_FOR"] = ip
            self.assertEqual(self.log_in(client).status_code, status, ip)

    def test_too_many_mistakes_lock_the_account(self):
        for _ in range(5):
            self.log_in(password="sai-mat-khau")
        self.assertContains(self.log_in(), LOCKED)
        self.assertFalse(WallSession.objects.exists())

    def test_a_code_works_only_once(self):
        code = code_for(self.code)
        self.assertEqual(self.log_in(code=code).status_code, 302)
        self.assertEqual(self.log_in(HttpsClient(), code=code).status_code, 200)

    def test_without_mfa_only_when_turned_off(self):
        self.code.delete()
        self.assertContains(self.log_in(code=""), WRONG)
        self.viewer.needs_code, self.viewer.networks = False, ["10.0.0.5"]
        self.viewer.save()
        self.assertEqual(self.log_in(code="").status_code, 302)


class ReachTests(WallTestCase):
    def test_the_viewer_cannot_use_the_ordinary_login(self):
        answer = self.password_step(HttpsClient(), SECRET, "tivi")
        self.assertEqual(answer.status_code, 200)
        self.assertContains(answer, "chưa đúng")

    def test_the_wall_cookie_opens_nothing_else(self):
        self.log_in()
        for page in ("/", "/su-co", "/su-co/tin", "/thiet-bi", "/cai-dat/man-hinh", "/tro-chuyen"):
            answer = self.tv.get(page)
            self.assertEqual(answer.status_code, 302, page)
            self.assertTrue(answer["Location"].startswith("/dang-nhap"), page)

    def test_the_admin_session_alone_does_not_open_the_wall(self):
        answer = self.client.get("/man-hinh/1")
        self.assertRedirects(answer, "/man-hinh/vao?so=1", fetch_redirect_response=False)

    def test_an_ordinary_account_cannot_manage_screens(self):
        self.set_admin(False, mh=0)
        for page in (
            "/cai-dat/man-hinh",
            "/cai-dat/man-hinh/1",
            "/cai-dat/man-hinh/tai-khoan/them",
        ):
            self.assertEqual(self.client.get(page).status_code, 403, page)
        self.assertEqual(self.client.post("/cai-dat/man-hinh/1/mo").status_code, 403)

    def test_the_admin_opens_a_screen_with_one_button(self):
        admin = self.client
        self.assertRedirects(
            admin.post("/cai-dat/man-hinh/1/mo"), "/man-hinh/1", fetch_redirect_response=False
        )
        key = self.open(admin)
        ends = admin.session.get_expiry_date()
        self.assertEqual(self.ask(key, admin).status_code, 200)
        self.assertLess(abs(admin.session.get_expiry_date() - ends), timedelta(seconds=5))
        # Màn hình thứ hai dùng chung phiên, thoát trang quản trị thì màn hình vẫn chạy.
        admin.post("/cai-dat/man-hinh/2/mo")
        self.open(admin, 2)
        self.assertEqual(WallSession.objects.count(), 1)
        admin.post("/dang-xuat")
        self.assertEqual(self.ask(key, admin).status_code, 200)
        self.set_admin(False, mh=0)
        self.assertEqual(self.ask(key, admin).status_code, 401)


class KeepTests(WallTestCase):
    def setUp(self):
        super().setUp()
        self.log_in()
        self.key = self.open()

    def passed(self, **gap):
        """Máy chủ không nghe gì từ màn hình trong khoảng này."""
        at = timezone.now() - timedelta(**gap)
        WallSession.objects.update(seen_at=at)
        WallPage.objects.update(seen_at=at)

    def test_reload_right_away_needs_no_login(self):
        self.passed(seconds=12)
        self.assertEqual(self.ask(self.open()).status_code, 200)

    def test_opening_again_later_needs_a_login(self):
        self.passed(seconds=20)
        self.assertRedirects(
            self.tv.get("/man-hinh/1"),
            "/man-hinh/vao?so=1&vi-sao=het",
            fetch_redirect_response=False,
        )
        self.assertEqual(self.ask(self.key).status_code, 401)
        self.assertIsNotNone(self.session.ended_at)

    def test_a_lost_network_comes_back_by_itself(self):
        self.passed(minutes=110)
        self.assertEqual(self.ask(self.key).status_code, 200)
        self.passed(minutes=121)
        self.assertEqual(self.ask(self.key).status_code, 401)
        self.assertEqual(self.session.end_reason, "Mất liên lạc quá 2 giờ")

    def test_the_cookie_alone_gives_no_data(self):
        self.assertEqual(self.ask("").status_code, 401)
        self.assertEqual(self.ask("sai").status_code, 401)
        # Hỏi sai khoá không làm tắt màn hình đang chạy.
        self.assertEqual(self.ask(self.key).status_code, 200)

    def test_a_copied_cookie_does_not_work_elsewhere(self):
        thief = HttpsClient()
        thief.cookies = self.tv.cookies
        thief.defaults["HTTP_X_FORWARDED_FOR"] = "10.0.0.66"
        self.assertEqual(thief.get("/man-hinh/1").status_code, 302)
        self.assertEqual(self.ask(self.key, thief).status_code, 401)
        self.assertTrue(AuditEvent.objects.filter(action="blocked", summary__contains="tivi"))
        self.assertIsNone(self.session.ended_at)

    def test_changes_to_the_account_end_the_session(self):
        def password():
            self.viewer.user.set_password("mat-khau-moi-hoan-toan")
            self.viewer.user.save()

        def networks():
            self.viewer.networks = ["10.0.0.6"]
            self.viewer.save()

        def off():
            self.viewer.is_on = False
            self.viewer.save()

        before = self.viewer.user.password
        for change in (password, networks, off):
            with self.subTest(change=change.__name__):
                WallSession.objects.update(ended_at=None)
                self.viewer.user.password, self.viewer.networks = before, []
                self.viewer.user.save()
                self.viewer.save()
                key = self.open()
                self.assertEqual(self.ask(key).status_code, 200)
                change()
                self.assertEqual(self.ask(key).status_code, 401)

    def test_the_admin_can_cut_it(self):
        answer = self.client.get("/cai-dat/man-hinh")
        self.assertContains(answer, "10.0.0.5")
        self.client.post(f"/cai-dat/man-hinh/phien/{self.session.pk}/ngat")
        self.assertEqual(self.ask(self.key).status_code, 401)
        self.assertIn("trung bấm Ngắt", self.session.end_reason)

    def test_logout_button(self):
        self.assertEqual(self.tv.post("/man-hinh/thoat").status_code, 401)
        answer = self.tv.post("/man-hinh/thoat", headers={"X-Eve-Khoa": self.key})
        self.assertEqual(answer.status_code, 204)
        self.assertEqual(self.tv.get("/man-hinh/1").status_code, 302)
