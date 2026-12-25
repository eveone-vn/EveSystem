from io import BytesIO

from django.contrib.auth import get_user_model
from django.db import DatabaseError, connection, transaction
from python_calamine import load_workbook

from accounts.tests.helpers import PASSWORD, AccountTestCase
from audit.log import record
from audit.models import AuditEvent
from inventory.models import Site


def last(action):
    return AuditEvent.objects.filter(action=action).first()


class AuditTests(AccountTestCase):
    def test_login_logout_and_failures_are_logged_with_ip(self):
        self.password_step(password="sai")
        event = last("login_failed")
        self.assertEqual(event.summary, "Sai mật khẩu: trung")
        self.assertEqual((event.actor, event.actor_name), (None, "Chưa đăng nhập"))
        self.sign_in()
        event = last("login")
        self.assertEqual((event.actor, event.ip), (self.user, "10.0.0.5"))
        self.client.post("/dang-xuat")
        self.assertEqual(last("logout").actor, self.user)

    def test_wrong_code_is_logged(self):
        self.add_mfa()
        self.password_step()
        self.client.post("/dang-nhap/ma", {"code": "000000"})
        self.assertEqual(last("login_failed").summary, "Sai mã MFA: trung")

    def test_password_typed_as_username_is_not_stored(self):
        self.password_step(username=PASSWORD)
        self.assertNotIn(PASSWORD, last("login_failed").summary)

    def test_create_update_delete_are_logged(self):
        User = get_user_model()
        user = User.objects.create_user("moi", password=PASSWORD)
        self.assertEqual(last("create").object_id, str(user.pk))
        user.first_name = "Mới"
        user.set_password("mot-cau-khac-that-dai")
        user.save()
        event = last("update")
        self.assertEqual(event.actor_name, "Hệ thống")
        self.assertIn(["", "Mới"], event.changes.values())
        self.assertIn(["(ẩn)", "(ẩn)"], event.changes.values())
        self.assertNotIn("argon2", str(event.changes))
        count = AuditEvent.objects.count()
        user.save()
        self.assertEqual(AuditEvent.objects.count(), count)
        user.delete()
        self.assertEqual(last("delete").summary, "Người dùng moi")

    def test_change_deep_inside_long_text_is_visible(self):
        site = Site.objects.create(name="Kho", note="a" * 500 + "cũ")
        site.note = "a" * 500 + "mới"
        site.save()
        before, after = last("update").changes["ghi chú"]
        self.assertTrue(before.startswith("…") and before.endswith("cũ"))
        self.assertTrue(after.endswith("mới"))
        site.note = "b" + "a" * 900
        site.save()
        before, after = last("update").changes["ghi chú"]
        self.assertEqual((before[0], after[0], len(after)), ("a", "b", 200))

    def test_change_made_on_a_page_names_the_person(self):
        self.sign_in()
        new = "cau-moi-cung-dai-lam"
        self.client.post("/cai-dat/mat-khau", {"old": PASSWORD, "new": new, "again": new})
        self.assertEqual((last("update").actor, last("update").ip), (self.user, "10.0.0.5"))

    def test_database_refuses_change_and_delete(self):
        event = record("create", "Thử")
        for sql in (
            "UPDATE audit_auditevent SET summary = 'x'",
            "DELETE FROM audit_auditevent",
            "TRUNCATE audit_auditevent",
        ):
            with self.subTest(sql), self.assertRaises(DatabaseError), transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute(sql)
        with self.assertRaises(TypeError):
            event.save()
        with self.assertRaises(TypeError):
            event.delete()

    def test_page_filters_and_pages(self):
        for i in range(30):
            record("export", f"Dòng {i:02d}")
        self.sign_in()
        page = self.client.get("/cai-dat/nhat-ky", {"hanh-dong": "export"})
        self.assertContains(page, "Dòng 29")
        self.assertNotContains(page, "Dòng 04")
        page = self.client.get("/cai-dat/nhat-ky", {"hanh-dong": "export", "trang": 2})
        self.assertContains(page, "Dòng 04")
        self.assertEqual(self.client.get("/cai-dat/nhat-ky", {"trang": "x"}).status_code, 200)

    def test_ordinary_account_sees_only_its_own_lines_and_cannot_export(self):
        record(AuditEvent.Action.CREATE, "Việc của người khác")
        self.set_admin(False)
        self.sign_in()
        page = self.client.get("/cai-dat/nhat-ky")
        self.assertNotContains(page, "Việc của người khác")
        self.assertNotContains(page, "Tải Excel")
        self.assertTrue(all(event.actor == self.user for event in page.context["page"]))
        self.assertEqual(self.client.post("/cai-dat/nhat-ky.xlsx").status_code, 403)

    def test_page_escapes_content(self):
        record("create", "<script>alert(1)</script>")
        self.sign_in()
        self.assertNotContains(self.client.get("/cai-dat/nhat-ky"), "<script>alert(1)")

    def test_excel_export_is_logged_and_has_no_formula(self):
        record("create", "=1+1", changes={"tên": ["a", "b"]})
        self.sign_in()
        self.assertEqual(self.client.get("/cai-dat/nhat-ky.xlsx").status_code, 405)
        response = self.client.post("/cai-dat/nhat-ky.xlsx")
        rows = load_workbook(BytesIO(b"".join(response.streaming_content))).get_sheet_by_index(0)
        rows = rows.to_python()
        self.assertEqual(len(rows) - 1, AuditEvent.objects.count())
        self.assertIn("=1+1", [r[3] for r in rows])
        self.assertIn("tên: a → b", [r[4] for r in rows])
        self.assertEqual(last("export").actor, self.user)


class LoginAlertTests(AccountTestCase):
    NOTE = "Từ lần đăng nhập trước"

    def fail(self, times):
        for _ in range(times):
            record(AuditEvent.Action.LOGIN_FAILED, "Sai mật khẩu: trung")

    def test_a_few_typos_are_not_reported(self):
        self.fail(4)
        self.sign_in()
        self.assertNotContains(self.client.get("/hom-nay"), self.NOTE)

    def test_many_failures_are_reported_until_the_next_login(self):
        self.fail(5)
        self.sign_in()
        self.assertContains(self.client.get("/hom-nay"), "5 lần đăng nhập sai")
        self.client.post("/dang-xuat")
        self.sign_in()
        self.assertNotContains(self.client.get("/hom-nay"), self.NOTE)

    def test_lockout_is_reported_with_a_working_link(self):
        record(AuditEvent.Action.LOCKED, "Tạm khoá")
        self.sign_in()
        page = self.client.get("/hom-nay")
        self.assertContains(page, "1 lần tạm khoá")
        self.assertContains(page, "/cai-dat/nhat-ky?hanh-dong=locked")
        self.assertContains(self.client.get("/cai-dat?hanh-dong=locked", follow=True), "Tạm khoá")
