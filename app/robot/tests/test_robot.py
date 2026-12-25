"""Trợ lý Eve: nút nhanh không cần AI, câu hỏi khác chuyển cho trợ lý, không lộ sang người khác."""

from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase
from django.utils import timezone

from alerts.tests.test_panel import AlertTestCase
from assistant.models import AiSettings
from audit.models import AuditEvent
from backups.models import BackupJob, BackupSource
from chat.models import Chat, Turn
from expiry.models import Expiry
from monitor.prometheus import PrometheusDown
from robot.answers import BUTTONS, understand
from robot.models import Choice, Contact, https_only
from work.models import Task


class RobotTests(AlertTestCase):
    def say(self, status=200, **fields):
        answer = self.client.post("/robot/noi", fields)
        self.assertEqual(answer.status_code, status, answer.content)
        return answer.content.decode()

    def ai(self, is_on=True):
        AiSettings.objects.update_or_create(pk=1, defaults={"is_on": is_on})

    def plain(self):
        """Tài khoản thường, không mở được trang của Super Admin."""
        self.user.is_superuser = False
        self.user.save()

    # Robot trên trang

    def test_on_every_page_but_the_chat(self):
        page = self.client.get("/hom-nay")
        self.assertContains(page, 'id="robot"')
        self.assertContains(page, '<b class="rb-count" data-count title="Sự cố đang mở">')
        self.assertNotContains(self.client.get("/tro-chuyen"), 'id="robot"')
        self.client.post("/cai-dat/tro-ly-eve", {"robot": "tat"})
        self.assertNotContains(self.client.get("/hom-nay"), 'id="robot"')

    def test_greeting_points_at_the_worst_one(self):
        page = self.client.get("/robot")
        self.assertContains(page, f"/su-co/{self.lost.pk}/cho-loi")
        self.assertContains(page, "Làm trước:")
        self.lost.ended_at = timezone.now()
        self.lost.save()

    # Nút nhanh

    def test_every_button_answers(self):
        source = BackupSource.objects.create(device=self.switch)
        now = timezone.now()
        BackupJob.objects.create(
            source=source, name="File Server", last_state="failed", first_at=now, last_at=now
        )
        soon = timezone.localdate() + timedelta(days=6)
        Expiry.objects.create(kind="ssl", name="SSL mail", expires_on=soon)
        wanted = {
            "canh-bao": self.lost.title,
            "bao-cao": "Hôm nay, tính tới",
            "backup": "File Server",
            "internet": "Chưa chọn thiết bị cửa ngõ",
            "them-viec": "Nội dung việc",
            "ket-noi": "Tìm thiết bị",
            "het-han": "SSL mail",
            "lien-he": "https://zalo.me/0813333656",
        }
        self.assertEqual(set(wanted), set(BUTTONS))
        for key, text in wanted.items():
            with self.subTest(key=key):
                self.assertIn(text, self.say(nut=key))
        # Sang trang khác, mở lại vẫn còn đủ. Bấm lại thì không lặp.
        self.say(nut="canh-bao")
        page = self.client.get("/robot").content.decode()
        for key in wanted:
            self.assertEqual(page.count(f'data-key="{key}"'), 1, key)
        self.client.post("/robot/moi")
        self.assertNotContains(self.client.get("/robot"), "data-key")

    def test_reports_for_the_week_and_the_month(self):
        Task.objects.create(kind="repair", title="Thay nguồn", assignee=self.user)
        for more, title in (("tuan", "Tuần này"), ("thang", "Tháng này"), ("x", "Hôm nay")):
            page = self.say(nut="bao-cao", them=more)
            self.assertIn(f"<p>{title}, tính tới", page)
            self.assertIn("<strong>0/1</strong>", page)

    def test_metrics_down_is_said_plainly(self):
        with mock.patch("robot.answers.Desk", side_effect=PrometheusDown):
            self.assertIn("Chưa đọc được số liệu", self.say(nut="internet"))

    def test_unknown_button(self):
        self.say(status=404, nut="xoa-het")

    # Thêm việc

    def test_add_undo_and_move_a_task(self):
        here = f"/thiet-bi/{self.switch.pk}"
        page = self.say(text="Thêm việc: Thay quạt <b>nguồn</b>", trang=here)
        self.assertIn("Thay quạt &lt;b&gt;nguồn&lt;/b&gt;", page)
        task = Task.objects.get()
        self.assertEqual((task.device, task.site), (self.switch, self.switch.site))
        self.assertEqual((task.kind, task.assignee), (Task.Kind.REPAIR, self.user))
        self.client.post(f"/robot/viec/{task.pk}", {"lam": "mai"})
        task.refresh_from_db()
        self.assertEqual(task.due_on, timezone.localdate() + timedelta(days=1))
        answer = self.client.post(f"/robot/viec/{task.pk}", {"lam": "bo"})
        self.assertContains(answer, "Đã hoàn tác")
        task.refresh_from_db()
        # Không xoá, chỉ huỷ kèm lý do nên về sau vẫn tra được.
        self.assertTrue(task.is_closed)
        self.assertIn("Hoàn tác", task.cancel_reason)

    def test_only_tasks_added_here_can_be_undone(self):
        task = Task.objects.create(kind="check", title="Việc cũ", assignee=self.user)
        self.assertEqual(self.client.post(f"/robot/viec/{task.pk}", {"lam": "bo"}).status_code, 404)

    def test_closed_task_is_left_alone(self):
        self.say(nut="them-viec", them="Kiểm tra tủ rack")
        task = Task.objects.get()
        task.close()
        self.client.post(f"/robot/viec/{task.pk}", {"lam": "bo"})
        task.refresh_from_db()
        self.assertEqual(task.cancel_reason, "")

    # Kết nối

    def test_find_a_device_to_open(self):
        page = self.say(text=f"ssh {self.switch.name.lower()}")
        self.assertIn(f"/thiet-bi/{self.switch.pk}/ssh", page)
        self.assertIn("Không có thiết bị nào khớp", self.say(nut="ket-noi", them="khong co <i>"))

    # Hỏi AI

    def test_other_questions_go_to_the_assistant(self):
        self.ai()
        here = f"/thiet-bi/{self.switch.pk}"
        page = self.say(text="Vì sao SW-KHO hay lỗi?", trang=here)
        turn = Turn.objects.get()
        self.assertIn(f'data-busy="/robot/cau/{turn.pk}"', page)
        self.assertNotIn("SW-KHO", turn.masked)
        self.assertEqual(turn.steps.get().arguments, f'{{"trang": "device:{self.switch.pk}"}}')
        # Câu trước chưa xong thì nói rõ, không mất chữ.
        self.assertIn("Câu trước chưa xong", self.say(status=422, text="Còn gì nữa?", trang=here))
        turn.state, turn.answer = Turn.State.DONE, "Do <script>nguồn</script>"
        turn.save()
        page = self.client.get(f"/robot/cau/{turn.pk}").content.decode()
        self.assertIn("&lt;script&gt;", page)
        self.assertNotIn("data-busy", page)
        # Hỏi tiếp thì cùng một cuộc, trang đã đọc rồi không gửi lại.
        self.say(text="Vậy thay gì trước?", trang=here)
        self.assertEqual(Chat.objects.count(), 1)
        self.assertFalse(Turn.objects.latest("pk").steps.exists())
        self.client.post("/robot/moi")
        self.assertEqual(Chat.objects.count(), 1)

    def test_risky_work_is_answered_in_the_chat_page(self):
        self.ai()
        self.say(text="Khởi động lại SW-KHO giúp anh")
        turn = Turn.objects.get()
        Turn.objects.update(state=Turn.State.HELD)
        page = self.client.get(f"/robot/cau/{turn.pk}")
        self.assertContains(page, "Xem, trả lời trong Trò chuyện")
        self.assertNotContains(page, "<form")

    def test_without_ai_the_buttons_still_work(self):
        self.ai(is_on=False)
        self.assertIn("Trợ lý AI đang tắt", self.say(text="Vì sao mạng chậm?"))
        self.assertIn("job backup", self.say(text="tối qua backup có ổn không"))
        self.assertFalse(Chat.objects.exists())

    def test_nobody_sees_the_talk_of_another(self):
        other = get_user_model().objects.create_user("khac")
        turn = Chat.objects.create(user=other, title="riêng").turns.create(text="riêng", masked="")
        self.assertEqual(self.client.get(f"/robot/cau/{turn.pk}").status_code, 404)

    # Quyền

    def test_plain_account_gets_no_ai_and_no_closed_page(self):
        self.ai()
        self.plain()
        page = self.client.get("/robot")
        self.assertNotContains(page, "Mở trong Trò chuyện")
        self.assertIn("Trợ lý AI đang tắt", self.say(text="Vì sao mạng chậm?"))
        self.assertFalse(Chat.objects.exists())
        self.assertNotContains(self.client.get("/cai-dat/tro-ly-eve"), "Nơi liên hệ")
        answer = self.client.post("/cai-dat/tro-ly-eve", {"lien-he": "1", "mail": "a@b.vn"})
        self.assertEqual(answer.status_code, 403)

    # Tuỳ chọn

    def test_pick_and_order_the_buttons(self):
        url = "/cai-dat/tro-ly-eve"
        self.client.post(url, {"tat": "backup"})
        self.client.post(url, {"len": "internet"})
        self.client.post(url, {"len": "canh-bao"})
        self.client.post(url, {"xuong": "khong-co"})
        keys = Choice.objects.get().buttons
        self.assertEqual(keys[:3], ["canh-bao", "internet", "bao-cao"])
        self.assertNotIn("backup", keys)
        page = self.client.get("/robot").content.decode()
        self.assertNotIn('data-rb-say="backup"', page)
        self.assertLess(page.index('say="internet"'), page.index('say="bao-cao"'))
        self.client.post(url, {"bat": "backup"})
        self.assertEqual(Choice.objects.get().buttons[-1], "backup")

    def test_contacts(self):
        url, fine = "/cai-dat/tro-ly-eve", {"lien-he": "1", "mail": "it@example.com", "fanpage": ""}
        bad = self.client.post(url, fine | {"zalo": "javascript:alert(1)"})
        self.assertContains(bad, "Địa chỉ phải bắt đầu bằng https://")
        self.client.post(url, fine | {"zalo": "https://zalo.me/1"})
        self.assertEqual(Contact.load().mail, "it@example.com")
        self.assertTrue(AuditEvent.objects.filter(summary__contains="ơi liên hệ").exists())
        page = self.say(nut="lien-he")
        self.assertIn("mailto:it@example.com", page)
        self.assertNotIn("Fanpage", page)


class WordsTests(SimpleTestCase):
    def test_familiar_words_do_not_reach_the_ai(self):
        for text, wanted in {
            "Cảnh báo": ("canh-bao", ""),
            "cho anh xem các cảnh báo đang mở": ("canh-bao", ""),
            "bao cao tuan nay": ("bao-cao", "tuan"),
            "Báo cáo hôm nay": ("bao-cao", ""),
            "tóm tắt tháng này": ("bao-cao", "thang"),
            "Internet?": ("internet", ""),
            "ghi việc gia hạn SSL": ("them-viec", "gia hạn SSL"),
            "Thêm việc": ("them-viec", ""),
            "vì sao cảnh báo này lặp lại": ("", ""),
            "backup của SRV-SQL lỗi gì": ("", ""),
        }.items():
            with self.subTest(text=text):
                self.assertEqual(understand(text, None), wanted)

    def test_only_https_links(self):
        for wrong in ("http://a.vn", "https://", "https://a@b.vn", "//a.vn", "https://[x"):
            with self.subTest(wrong=wrong), self.assertRaises(ValidationError):
                https_only(wrong)
        https_only("https://zalo.me/0813333656")
