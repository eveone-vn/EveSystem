from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone

from audit.models import AuditEvent
from chat import actions
from chat.models import Chat, Turn

from .test_manage import ManageTestCase

HOME, TRASH = "/tro-chuyen/kiem-tra", "/tro-chuyen/thung-rac"


class ReviewTests(ManageTestCase):
    def setUp(self):
        super().setUp()
        users = get_user_model().objects
        self.boss = users.create_superuser("sep", password="mot-cau-dai-de-thu")

    def views(self):
        return AuditEvent.objects.filter(action=AuditEvent.Action.VIEW)

    def test_reads_accounts_below_and_leaves_a_trace(self):
        chat = self.chat("Hỏi lương", user=self.other, answer="Câu trả lời riêng")
        self.assertContains(self.client.get(HOME), "khac")
        self.assertFalse(self.views().exists())
        listed = self.client.get(HOME, {"tai-khoan": self.other.pk})
        self.assertContains(listed, "Hỏi lương")
        found = self.client.get(HOME, {"tai-khoan": self.other.pk, "tim": "tra loi rieng"})
        self.assertContains(found, "Hỏi lương")
        self.assertContains(self.client.get(f"{HOME}/{chat.pk}"), "Câu trả lời riêng")
        self.assertEqual(self.views().count(), 3)
        for event in self.views():
            self.assertNotIn("Hỏi lương", str(vars(event)))
        self.assertEqual(self.client.post(f"{HOME}/{chat.pk}").status_code, 405)

    def test_trash_and_photos_leave_a_trace_too(self):
        chat = self.chat("Hỏi lương", user=self.other)
        turn = chat.turns.get()
        turn.image = b"\xff\xd8"
        turn.save(update_fields=["image"])
        self.client.get(f"{HOME}/anh/{turn.pk}")
        self.assertEqual(self.views().count(), 1)
        actions.throw_away(chat, self.other)
        self.client.get(TRASH)
        self.assertEqual(self.views().count(), 2)
        for event in self.views():
            self.assertIn("khac", event.summary)
            self.assertNotIn("Hỏi lương", str(vars(event)))

    def test_other_super_admins_are_out_of_reach(self):
        chat = self.chat("Của sếp", user=self.boss)
        actions.throw_away(chat, self.boss)
        kept = self.chat("Của sếp nữa", user=self.boss)
        for url in (HOME, f"{HOME}?tai-khoan={self.boss.pk}", TRASH):
            self.assertNotContains(self.client.get(url), "Của sếp")
        for pk in (chat.pk, kept.pk):
            self.assertEqual(self.client.get(f"{HOME}/{pk}").status_code, 404)
        self.assertEqual(self.client.post(f"{TRASH}/{chat.pk}/khoi-phuc").status_code, 404)

    def test_bring_back(self):
        chat = self.chat("Lỡ tay xoá", user=self.other)
        actions.throw_away(chat, self.other)
        Chat.every.update(deleted_at=timezone.now() - timedelta(days=60))
        shown = self.client.get(TRASH)
        self.assertContains(shown, "Lỡ tay xoá")
        self.assertRegex(shown.content.decode(), "còn (29|30) ngày")
        self.client.post(f"{TRASH}/{chat.pk}/khoi-phuc")
        self.assertEqual(Chat.objects.get().deleted_at, None)
        self.assertTrue(AuditEvent.objects.filter(action=AuditEvent.Action.UPDATE).exists())
        self.assertEqual(self.client.post(f"{TRASH}/{chat.pk}/khoi-phuc").status_code, 404)

    def test_own_trash(self):
        chat = self.chat("Của mình")
        self.assertRedirects(self.client.get(f"{HOME}/{chat.pk}"), chat.get_absolute_url())
        actions.throw_away(chat, self.user)
        self.assertContains(self.client.get(TRASH), "Của mình")
        self.assertContains(self.client.get(f"{HOME}/{chat.pk}"), "Khôi phục")

    def test_replaced_questions_and_photos_are_visible(self):
        chat = self.chat("Câu đầu", user=self.other)
        turn = chat.turns.get()
        Turn.objects.filter(pk=turn.pk).update(
            deleted_at=timezone.now(), image=b"\xff\xd8", has_image=True
        )
        self.assertContains(self.client.get(f"{HOME}/{chat.pk}"), "Câu đã bị thay")
        photo = self.client.get(f"{HOME}/anh/{turn.pk}")
        self.assertEqual((photo.status_code, photo.content), (200, b"\xff\xd8"))

    def test_ordinary_accounts_do_not_learn_of_the_trash(self):
        chat = self.chat("Của người thường")
        self.set_admin(False)
        for url in (HOME, TRASH, f"{HOME}/{chat.pk}"):
            self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(f"{TRASH}/{chat.pk}/khoi-phuc").status_code, 403)
        self.assertNotContains(self.client.get("/"), "Kiểm tra trò chuyện")
