"""Cột danh mục Cài đặt, menu tài khoản, trang Giới thiệu."""

import unittest

from django.conf import settings
from django.contrib.auth import get_user_model

from accounts.tests.helpers import AccountTestCase
from core import notices
from eve import VERSION

LOOK = "/cai-dat/giao-dien"


class SettingsTests(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.sign_in()

    def test_side_menu_marks_the_open_page_only(self):
        for path in ("/cai-dat", LOOK, "/cai-dat/nguong", "/cai-dat/nhat-ky", "/cai-dat/sao-luu"):
            page = self.client.get(path)
            self.assertContains(page, f'<a href="{path}" aria-current="page">', msg_prefix=path)
            self.assertEqual(page.content.count(b'class="card set-nav"'), 1, path)
            nav = page.content.split(b'class="card set-nav"')[1].split(b"</nav>")[0]
            self.assertEqual(nav.count(b"aria-current"), 1, path)

    def test_ordinary_account_sees_only_what_opens(self):
        self.user.is_superuser = False
        self.user.save()
        page = self.client.get(LOOK)
        self.assertNotContains(page, 'href="/cai-dat/nguong"')
        self.assertContains(page, 'href="/cai-dat/bao-tri"')

    def test_wall_page_does_not_light_up_settings(self):
        self.assertNotContains(
            self.client.get("/cai-dat/man-hinh"), 'title="Cài đặt" aria-current="page"'
        )

    def test_corner_keeps_version_owner_and_fold_button(self):
        corner = self.client.get("/hom-nay").content.decode().split('class="menu-end"')[1]
        corner = corner.split("</nav>")[0]
        self.assertIn(f"v{VERSION}", corner)
        self.assertIn("© 2026", corner)
        self.assertIn("data-menu-fold", corner)
        self.assertEqual((corner.count("<button"), corner.count("<a ")), (1, 0))

    def test_quick_choice_tells_the_hours(self):
        answer = self.client.post(LOOK, {"nhanh": "1", "light_from": "07:00"})
        self.assertEqual((answer.status_code, answer["X-Eve-Gio"]), (204, "07:00-18:00"))
        answer = self.client.post(LOOK, {"nhanh": "1", "dark_from": "07:00"})
        self.assertEqual(answer.status_code, 400)
        self.assertEqual(answer["Content-Type"], "text/plain; charset=utf-8")
        self.assertIn("phải khác giờ", answer.content.decode())

    def test_follows_the_tone_of_the_machine(self):
        self.client.post(LOOK, {"nhanh": "1", "background": "may", "size": "nho"})
        self.assertContains(self.client.get(LOOK), 'data-nen="sang"')
        self.client.cookies["eve_may"] = "toi"
        page = self.client.get(LOOK)
        self.assertContains(page, 'data-nen="toi"')
        self.assertContains(page, ' data-may data-chu="nho"')

    def test_name_changes_but_login_name_stays(self):
        login = self.user.username
        answer = self.client.post("/cai-dat/ten", {"name": "  Ngô  Thành Trung ", "tiep": "/kho"})
        self.assertRedirects(answer, "/kho", fetch_redirect_response=False)
        user = get_user_model().objects.get(pk=self.user.pk)
        self.assertEqual((user.shown_name, user.username), ("Ngô Thành Trung", login))
        self.assertContains(self.client.get("/cai-dat"), "Ngô Thành Trung")

    def test_wrong_name_and_outside_address_are_refused(self):
        for name in ("", "a" * 41, "a\u202eb"):
            data = {"name": name, "tiep": "https://xau.example/"}
            self.assertRedirects(self.client.post("/cai-dat/ten", data), "/cai-dat")
        self.assertEqual(get_user_model().objects.get(pk=self.user.pk).first_name, "")
        self.assertEqual(self.client.get("/cai-dat/ten").status_code, 405)
        self.client.logout()
        self.assertEqual(self.client.post("/cai-dat/ten", {"name": "x"}).status_code, 302)

    def test_about_and_open_source_list(self):
        self.assertContains(self.client.get("/cai-dat/gioi-thieu"), VERSION)
        page = self.client.get("/cai-dat/gioi-thieu/ma-nguon-mo")
        self.assertContains(page, "HTMX")
        self.assertContains(page, "<table>")

    def test_list_matches_the_one_in_the_repository(self):
        root = settings.BASE_DIR.parent / "THIRD-PARTY-NOTICES.md"
        if not root.exists():
            raise unittest.SkipTest("Image chỉ có thư mục app")
        self.assertEqual(notices.FILE.read_text("utf-8"), root.read_text("utf-8"))
