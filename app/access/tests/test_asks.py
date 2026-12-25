from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone

from access.models import Ask
from accounts.tests.helpers import AccountTestCase
from alerts.models import Maintenance, Message
from audit.models import AuditEvent
from inventory.models import Device, Site
from ipam.models import Subnet

from .helpers import hire, role_of

ASKS = "/cai-dat/cho-duyet"
EXPORT = "/ip/xuat.xlsx"


class AskCase(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.hq, self.dn = (
            Site.objects.create(name=name, code=code)
            for name, code in (("Trụ sở", "HQ"), ("Đà Nẵng", "DN"))
        )
        self.switch = Device.objects.create(name="SW-HQ", kind="switch", site=self.hq)
        Subnet.objects.create(site=self.hq, network="10.0.0.0/24")
        self.sign_in()
        self.ha = self.client_of(hire("ha", role_of(4, risk=1), self.hq))

    def answer(self, word="duyet", client=None):
        row = Ask.objects.latest("pk")
        return (client or self.client).post(f"{ASKS}/{row.pk}", {word: "1", "tra-loi": "ok"})


class AskTests(AskCase):
    def export(self):
        return self.ha.post(EXPORT)

    def start(self, reason="Gửi kiểm kê"):
        page = self.export()
        self.assertTrue(page.url.startswith("/xin-duyet?"), page.url)
        self.assertContains(self.ha.get(page.url), "Xuất dữ liệu ra file")
        ticket = self.ha.get(page.url).context["ticket"]
        return self.ha.post("/xin-duyet", {"viec": ticket, "reason": reason})

    def test_ask_approve_use_once(self):
        self.assertRedirects(self.start(), ASKS)
        row = Ask.objects.get()
        self.assertEqual((row.user.username, row.risk, row.state), ("ha", "xd", "waiting"))
        self.assertTrue(Message.objects.filter(subject__startswith="Chờ duyệt: ha xin").exists())
        self.assertContains(self.client.get(ASKS), "Gửi kiểm kê")
        self.assertRedirects(self.answer(), ASKS)
        self.assertContains(self.ha.get(ASKS), "Làm tiếp")
        self.assertEqual(self.export().status_code, 200)
        self.assertEqual(self.export().status_code, 302)
        self.assertContains(self.ha.get(ASKS), "Đã dùng")

    def test_refused_or_late_answer_opens_nothing(self):
        self.start()
        self.answer("tu-choi")
        self.assertEqual(self.export().status_code, 302)
        self.start()
        self.answer()
        Ask.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.export().status_code, 302)

    def test_approval_is_for_one_target_only(self):
        self.start()
        self.answer()
        Ask.objects.update(path="/ip/xuat.xlsx?khac")
        self.assertEqual(self.export().status_code, 302)

    def test_nobody_answers_for_himself_or_without_the_right(self):
        self.start()
        self.assertEqual(self.answer(client=self.ha).status_code, 403)
        other = self.client_of(hire("an", role_of(4, risk=1), self.hq))
        self.assertEqual(self.answer(client=other).status_code, 403)
        self.assertEqual(Ask.objects.get().state, "waiting")
        self.assertNotContains(other.get(ASKS), "Gửi kiểm kê")

    def test_admin_of_another_branch_cannot_answer(self):
        self.start()
        Ask.objects.update(site=self.hq)
        there = self.client_of(hire("huy", role_of(4), self.dn))
        self.assertEqual(self.answer(client=there).status_code, 403)
        here = self.client_of(hire("khoa", role_of(4), self.hq))
        self.assertRedirects(self.answer(client=here), ASKS)
        self.assertEqual(Ask.objects.get().by.username, "khoa")

    def test_ticket_cannot_be_borrowed_or_forged(self):
        ticket = self.export().url.partition("viec=")[2]
        other = self.client_of(hire("an", role_of(4, risk=1), self.hq))
        for client, text in ((other, ticket), (self.ha, ticket[:-3] + "abc"), (self.ha, "x")):
            answer = client.post("/xin-duyet", {"viec": text, "reason": "x"})
            self.assertRedirects(answer, ASKS)
        self.assertFalse(Ask.objects.exists())

    def test_reason_is_needed_and_asking_twice_makes_one(self):
        self.assertContains(self.start(" "), "Ghi lý do")
        self.start()
        self.assertRedirects(self.ha.get(self.export().url), ASKS)
        self.assertEqual(Ask.objects.count(), 1)

    def test_answer_twice(self):
        self.start()
        self.answer()
        self.answer("tu-choi")
        self.assertEqual(Ask.objects.get().state, "yes")

    def test_free_and_denied(self):
        free = self.client_of(hire("an", role_of(4), self.hq))
        self.assertEqual(free.post(EXPORT).status_code, 200)
        denied = self.client_of(hire("huy", role_of(4, risk=0), self.hq))
        self.assertEqual(denied.post(EXPORT).status_code, 403)

    def test_everything_is_in_the_audit_log(self):
        self.start()
        self.answer()
        words = " ".join(AuditEvent.objects.values_list("summary", flat=True))
        self.assertIn("Xin duyệt: Xuất dữ liệu ra file", words)
        self.assertIn("Duyệt yêu cầu của ha", words)


class MaintenanceTests(AskCase):
    def test_silencing_alerts_needs_approval_too(self):
        body = {"place": f"site-{self.hq.pk}", "reason": "Thay UPS"}
        self.ha.post("/cai-dat/bao-tri", body)
        self.assertFalse(Maintenance.objects.exists())


class TrimTests(AskCase):
    """Nút, link, form không dùng được thì không hiện."""

    def test_viewer_sees_no_buttons(self):
        self.assertContains(self.client.get("/thiet-bi"), "/thiet-bi/them")
        viewer = self.client_of(hire("an", role_of(1), self.hq))
        page = viewer.get("/thiet-bi")
        self.assertContains(page, "SW-HQ")
        self.assertNotContains(page, 'href="/thiet-bi/them"')
        detail = viewer.get(self.switch.get_absolute_url())
        self.assertNotContains(detail, "/sua")
        self.assertNotContains(detail, 'method="post" action="/thiet-bi')

    def test_menu_shows_only_what_opens(self):
        client = self.client_of(hire("tt", "thuc-tap", self.hq))
        page = client.get("/hom-nay").content.decode()
        self.assertIn('href="/thiet-bi"', page)
        for path in ("/bao-mat", "/backup-thiet-bi", "/tro-chuyen", "/chay-lenh", "/ip"):
            self.assertNotIn(f'href="{path}"', page)

    def test_changed_role_of_a_known_user_is_read_again(self):
        user = get_user_model().objects.get(username="ha")
        user.member.role.levels["tb"] = 0
        user.member.role.save()
        self.assertEqual(self.ha.get("/thiet-bi").status_code, 403)
