import re
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.utils import timezone

from access import invites
from access.catalog import EDIT, FULL, HIDDEN, VIEW
from access.models import Invite, Member, Own, Role
from access.rights import Rights
from accounts.models import AppDevice
from accounts.tests.helpers import PASSWORD, AccountTestCase, code_for
from audit.models import AuditEvent
from delivery.tests.helpers import FakeInternet, declare
from inventory.models import Site

from .helpers import hire, role_of

PAGE = "/cai-dat/nhan-su"
NEW = "con-ngua-xanh-chay-nhanh"


class PeopleCase(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.hq, self.dn = (
            Site.objects.create(name=name, code=code)
            for name, code in (("Trụ sở", "HQ"), ("Đà Nẵng", "DN"))
        )
        self.helpdesk = Role.objects.get(code="helpdesk")
        self.sign_in()


class RightsTests(PeopleCase):
    def level(self, user, *ask):
        return Rights(get_user_model().objects.get(pk=user.pk)).level(*ask)

    def test_branch_beats_person_beats_role(self):
        user = hire("ha", "helpdesk", self.hq, self.dn, own=[("vt", 2, None), ("vt", 0, self.dn)])
        self.assertEqual(self.level(user, "tb", self.hq.pk), VIEW)
        self.assertEqual(self.level(user, "vt", self.hq.pk), EDIT)
        self.assertEqual(self.level(user, "vt", self.dn.pk), HIDDEN)

    def test_a_branch_not_given_shows_nothing_unless_named(self):
        user = hire("ha", "admin", self.hq, own=[("tb", 1, self.dn)])
        self.assertEqual(self.level(user, "sc", self.dn.pk), HIDDEN)
        self.assertEqual(self.level(user, "tb", self.dn.pk), VIEW)

    def test_own_rights_end_by_themselves(self):
        user = hire("ha", "helpdesk", self.hq, own=[("vt", 4, None)])
        Own.objects.update(until=timezone.localdate())
        self.assertEqual(self.level(user, "vt", self.hq.pk), FULL)
        Own.objects.update(until=timezone.localdate() - timedelta(days=1))
        self.assertEqual(self.level(user, "vt", self.hq.pk), VIEW)

    def test_no_member_or_expired_member_has_nothing(self):
        user = hire("ha", "admin", self.hq)
        Member.objects.update(ends_on=timezone.localdate() - timedelta(days=1))
        self.assertEqual(self.level(user, "tb"), HIDDEN)
        Member.objects.all().delete()
        self.assertEqual(self.level(user, "tb"), HIDDEN)

    def test_risks_take_the_strictest_place(self):
        user = hire("ha", role_of(4, risk=2), self.hq, self.dn, own=[("!mk", 1, self.dn)])
        rights = Rights(get_user_model().objects.get(pk=user.pk))
        self.assertEqual([rights.risk("mk", x) for x in (self.hq.pk, self.dn.pk, None)], [2, 1, 1])


class PagesTests(PeopleCase):
    def test_only_super_admin(self):
        member = hire("ha", role_of(4)).member
        client = self.client_of(member.user)
        for path in ("", "/them", f"/{member.pk}"):
            self.assertEqual(client.get(PAGE + path).status_code, 403, path)
        body = {"role": self.helpdesk.pk, "is_everywhere": "on"}
        self.assertEqual(client.post(f"{PAGE}/{member.pk}", body).status_code, 403)
        self.assertEqual(client.post(f"{PAGE}/{member.pk}/quyen", {"q-kg": "4"}).status_code, 403)
        self.assertEqual(client.get("/cai-dat/vai-tro").status_code, 403)
        self.assertNotContains(client.get("/cai-dat/gioi-thieu"), PAGE)

    def test_list_search_and_filters(self):
        hire("ha", "helpdesk", self.hq, job="Trực ca", own=[("vt", 2, None)])
        hire("an", "support", self.dn)
        page = self.client.get(PAGE)
        self.assertContains(page, "1 quyền chỉnh riêng")
        self.assertContains(page, "Super Admin luôn toàn quyền")
        self.assertEqual([str(row) for row in page.context["rows"]], ["an", "ha"])
        for query, names in (("tim=dn", ["an"]), ("tim=trực", ["ha"]), ("loc=rieng", ["ha"]),
                             (f"vai-tro={self.helpdesk.pk}", ["ha"]), ("loc=cho", [])):  # fmt: skip
            rows = self.client.get(f"{PAGE}?{query}").context["rows"]
            self.assertEqual([str(row) for row in rows], names, query)

    def test_ticks_become_own_rights_and_going_back_removes_them(self):
        member = hire("ha", "helpdesk", self.hq).member
        ticks = {f"q-{code}": level for code, level in self.helpdesk.levels.items() if level}
        url = f"{PAGE}/{member.pk}/quyen"
        self.client.post(url, ticks | {"q-vt": ["1", "2"], "until": ""})
        self.assertEqual([(x.code, x.level, x.site) for x in Own.objects.all()], [("vt", 2, None)])
        self.client.post(url, ticks | {"q-vt": "1", "o": self.hq.pk})
        own = Own.objects.get(site=self.hq)
        self.assertEqual((own.code, own.level), ("vt", 1))
        page = self.client.get(f"{PAGE}/{member.pk}?o={self.hq.pk}")
        self.assertContains(page, '<tr data-code="vt" class="is-own">')
        self.client.post(url, {"bo-het": "1"})
        self.assertFalse(Own.objects.exists())
        words = "; ".join(AuditEvent.objects.values_list("summary", flat=True))
        self.assertIn("Quyền riêng của ha: Kho vật tư, bàn giao, xem, sửa", words)

    def test_bad_input_is_refused(self):
        member = hire("ha", "helpdesk", self.hq).member
        url = f"{PAGE}/{member.pk}/quyen"
        self.client.post(url, {"q-vt": ["9", "abc", "²"], "until": "2020-01-01"})
        self.assertFalse(Own.objects.exists())
        self.client.post(url, {"q-nt": "4", "muc": "rui-ro", "r-mk": "7"})
        self.assertFalse(Own.objects.filter(level__gt=0).exists())
        page = self.client.post(f"{PAGE}/{member.pk}", {"role": self.helpdesk.pk})
        self.assertContains(page, "Chọn ít nhất một chi nhánh")

    def test_copy_rights_but_not_branches(self):
        source = hire("ha", "support", self.hq, own=[("vt", 4, None), ("!mk", 2, None),
                                                     ("tb", 0, self.hq)]).member  # fmt: skip
        target = hire("an", "helpdesk", self.dn).member
        self.client.post(f"{PAGE}/{target.pk}/chep", {"tu": source.pk})
        target.refresh_from_db()
        self.assertEqual(target.role.code, "support")
        self.assertEqual(list(target.sites.all()), [self.dn])
        self.assertEqual(set(target.own.values_list("code", "level")), {("vt", 4), ("!mk", 2)})

    def test_roles_edit_add_reset_delete(self):
        url = "/cai-dat/vai-tro"
        hire("ha", "helpdesk", self.hq)
        body = {"vai-tro": self.helpdesk.pk, "name": "IT Helpdesk", "note": "", "q-tb": "3"}
        self.client.post(url, body | {"r-mk": "1"})
        self.helpdesk.refresh_from_db()
        self.assertEqual((self.helpdesk.levels["tb"], self.helpdesk.levels["cv"]), (3, 0))
        self.assertEqual(self.helpdesk.risks["mk"], 1)
        self.client.post(url, {"vai-tro": self.helpdesk.pk, "ve-goc": "1"})
        self.helpdesk.refresh_from_db()
        self.assertEqual(self.helpdesk.levels["cv"], 2)
        self.client.post(f"{url}/them", {"tu": self.helpdesk.pk, "name": "Trực đêm"})
        new = Role.objects.get(name="Trực đêm")
        self.assertEqual(new.levels, self.helpdesk.levels)
        self.client.post(f"{url}/{self.helpdesk.pk}/xoa")
        self.client.post(f"{url}/{new.pk}/xoa")
        self.assertEqual(Role.objects.filter(code__startswith="rieng-").count(), 0)
        self.assertTrue(Role.objects.filter(code="helpdesk").exists())
        self.assertContains(self.client.get(f"{url}?so=1"), "Chép, dán qua phiên RDP")

    def test_new_rights_work_from_the_next_page(self):
        user = hire("ha", "thuc-tap", self.hq)
        client = self.client_of(user)
        self.assertEqual(client.get("/ip").status_code, 403)
        self.client.post(f"{PAGE}/{user.pk}/quyen", {"q-ip": "1"})
        self.assertEqual(client.get("/ip").status_code, 200)

    def test_locking_ends_every_session(self):
        user = hire("ha", "helpdesk", self.hq)
        client = self.client_of(user)
        self.client.post(f"{PAGE}/{user.pk}/trang-thai")
        self.assertRedirects(client.get("/hom-nay"), "/dang-nhap?next=/hom-nay")
        self.assertContains(self.client.get(f"{PAGE}?loc=khoa"), "Đã khoá")
        self.assertEqual(self.password_step(self.client_class(), username="ha").status_code, 200)

    def test_kick_out_without_locking(self):
        user = hire("ha", "helpdesk", self.hq)
        client = self.client_of(user)
        later = timezone.now() + timedelta(seconds=2)
        with mock.patch("access.views.timezone.now", return_value=later):
            self.client.post(f"{PAGE}/{user.pk}/trang-thai", {"dang-xuat": "1"})
        self.assertEqual(client.get("/hom-nay").status_code, 302)
        user.refresh_from_db()
        self.assertTrue(user.is_active)


class InviteTests(PeopleCase):
    def setUp(self):
        super().setUp()
        declare()
        self.net = FakeInternet(self)
        self.texts = []
        real = self.net.send_mail

        def keep(setup, subject, text, files=(), to=None):
            real(setup, subject, text, files, to)
            self.texts.append(text)

        patch = mock.patch("delivery.senders.send_mail", keep)
        patch.start()
        self.addCleanup(patch.stop)

    def make(self, **extra):
        body = {"name": "Nguyễn Văn An", "email": "an@congty.example", "username": "an.nguyen",
                "role": self.helpdesk.pk, "sites": [self.hq.pk]}  # fmt: skip
        return self.client.post(f"{PAGE}/them", body | extra)

    def letter(self):
        """(đường dẫn, mật khẩu tạm) trong thư vừa gửi."""
        invites.send_waiting()
        text = self.texts[-1]
        return (
            re.search(r"https://[^/]+(/kich-hoat/\S+)", text)[1],
            re.search(r"Mật khẩu tạm: (\S+)", text)[1],
        )

    def test_from_letter_to_first_page(self):
        self.assertEqual(self.make().status_code, 302)
        invite = Invite.objects.get()
        self.assertNotIn("Mật khẩu", invite.sealed_text)
        url, password = self.letter()
        self.assertEqual(self.net.to, "an@congty.example")
        invite.refresh_from_db()
        self.assertEqual((invite.sealed_text, bool(invite.sent_at)), ("", True))
        guest = self.client_class()
        # Chưa kích hoạt thì mật khẩu tạm không đăng nhập được ở trang thường.
        self.assertEqual(self.password_step(guest, password, "an.nguyen").status_code, 200)
        self.assertContains(guest.get(url), "Bước 1 trên 4")
        self.assertContains(guest.post(url, {"password": "sai"}), "Mật khẩu tạm chưa đúng")
        self.assertRedirects(guest.post(url, {"password": password}), url)
        self.assertContains(
            guest.post(url, {"new": password, "again": password}), "khác mật khẩu tạm"
        )
        answer = guest.post(url, {"new": NEW, "again": NEW})
        self.assertRedirects(answer, "/dang-nhap/cai-mfa")
        user = get_user_model().objects.get(username="an.nguyen")
        guest.post("/dang-nhap/cai-mfa", {"code": code_for(AppDevice.objects.get(user=user))})
        self.assertRedirects(guest.get("/hom-nay"), "/thong-bao", fetch_redirect_response=False)
        self.assertContains(guest.get("/thong-bao"), "Super Admin có thể mở xem")
        guest.post("/thong-bao")
        self.assertEqual(guest.get("/hom-nay").status_code, 200)
        # Link đã dùng thì hết.
        self.assertEqual(self.client_class().get(url).status_code, 404)

    def test_second_letter_kills_the_first(self):
        self.make()
        old, password = self.letter()
        member = Member.objects.get()
        self.client.post(f"{PAGE}/{member.pk}/gui-lai")
        guest = self.client_class()
        self.assertEqual(guest.get(old).status_code, 404)
        new, _ = self.letter()
        self.assertContains(guest.post(new, {"password": password}), "Mật khẩu tạm chưa đúng")

    def test_letter_ends_after_a_day(self):
        self.make()
        url, _ = self.letter()
        Invite.objects.update(expires_at=timezone.now())
        self.assertEqual(self.client_class().get(url).status_code, 404)

    def test_guessing_the_temporary_password_locks(self):
        self.make()
        url, password = self.letter()
        guest = self.client_class()
        for _ in range(5):
            guest.post(url, {"password": "sai"})
        self.assertContains(guest.post(url, {"password": password}), "Nhập sai quá nhiều lần")

    def test_step_two_needs_step_one(self):
        self.make()
        url, _ = self.letter()
        self.client_class().post(url, {"new": NEW, "again": NEW})
        self.assertFalse(get_user_model().objects.get(username="an.nguyen").check_password(NEW))

    def test_reset_with_mfa_forgets_the_phone_and_ends_sessions(self):
        user = hire("ha", "helpdesk", self.hq)
        client = self.client_of(user)
        self.client.post(f"{PAGE}/{user.pk}/gui-lai", {"mfa": "1"})
        self.assertFalse(AppDevice.objects.filter(user=user).exists())
        self.assertEqual(client.get("/hom-nay").status_code, 302)
        self.assertEqual(self.password_step(self.client_class(), PASSWORD, "ha").status_code, 200)

    def test_broken_mail_is_told_and_nothing_stays_readable(self):
        self.net.broken["mail"] = "Gmail từ chối App Password"
        self.make()
        invites.send_waiting()
        self.assertEqual(Invite.objects.get().sealed_text, "")
        page = self.client.get(f"{PAGE}/{Member.objects.get().pk}")
        self.assertContains(page, "Chưa gửi được email: Gmail từ chối App Password")

    def test_form_errors(self):
        for extra, text in (
            ({"username": "Trung"}, "Tên đăng nhập này đã có"),
            ({"username": "a b"}, "Chỉ dùng chữ thường"),
            ({"sites": []}, "Chọn ít nhất một chi nhánh"),
            ({"role": ""}, "Chọn vai trò"),
            ({"ends_on": "2020-01-01"}, "Ngày này đã qua"),
        ):
            self.assertContains(self.make(**extra), text)
        self.assertEqual(get_user_model().objects.count(), 1)

    def test_without_mail_setup_nothing_is_created(self):
        declare(mail_user="")
        self.assertContains(self.make(), "Khai hộp thư Gmail ở Kênh gửi trước")
        self.assertFalse(Member.objects.exists())
