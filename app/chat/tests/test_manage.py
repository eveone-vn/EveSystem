from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone

from assistant.models import AiSettings
from audit.models import AuditEvent
from brain.models import Page
from chat import actions, hints, listing, models
from chat.models import Attachment, Chat, Folder, Hint, Turn
from work.models import Task

from .helpers import TURN, ChatTestCase

HOME = "/tro-chuyen"
CONFIG = b"interface Gi1/0/24\n ip address 10.20.30.4 255.255.255.0\n snmp-server host 10.20.30.9\n"


def upload(data=CONFIG, name="sw.cfg"):
    return SimpleUploadedFile(name, data, "text/plain")


class ManageTestCase(ChatTestCase):
    def setUp(self):
        super().setUp()
        self.other = get_user_model().objects.create_user("khac", password="mot-cau-dai-de-thu")

    def chat(self, title="VPN rớt buổi trưa", days=0, user=None, answer="WAN2 mất gói", **more):
        chat = Chat.objects.create(user=user or self.user, title=title, **more)
        chat.turns.create(text=title, masked=title, answer=answer, state=TURN.DONE)
        Chat.every.filter(pk=chat.pk).update(updated_at=timezone.now() - timedelta(days=days))
        return Chat.every.get(pk=chat.pk)

    def do(self, chat, choice, htmx=True, **data):
        headers = {"HX-Request": "true"} if htmx else {}
        return self.client.post(f"{HOME}/{chat.pk}/viec/{choice}", data, headers=headers)


class ListTests(ManageTestCase):
    def names(self, **query):
        return [name for name, _ in self.client.get(f"{HOME}/danh-sach", query).context["groups"]]

    def test_groups(self):
        self.chat("a", 400, is_pinned=True)
        self.chat("b", 3, is_unread=True)
        for days in (0, 1, 5, 20, 90):
            self.chat(f"c{days}", days)
        self.chat("d", archived_at=timezone.now())
        ages = ["Hôm nay", "Hôm qua", "7 ngày qua", "30 ngày qua", "Cũ hơn"]
        self.assertEqual(self.names(), ["Đã ghim", "Chưa đọc", *ages])
        self.assertEqual(self.names(**{"luu-tru": "1"}), ["Hôm nay"])

    def test_actions(self):
        chat = self.chat()
        for choice, field, value in (
            ("ghim", "is_pinned", True),
            ("bo-ghim", "is_pinned", False),
            ("chua-doc", "is_unread", True),
            ("da-doc", "is_unread", False),
        ):
            self.assertContains(self.do(chat, choice), "tc-list")
            self.assertEqual(getattr(Chat.objects.get(), field), value, choice)
        self.assertEqual(self.do(chat, "khong-co").status_code, 404)
        self.assertContains(self.do(chat, "doi-ten", name="  Tên   mới "), "Tên mới")
        self.assertContains(self.do(chat, "doi-ten", name=" "), "Nhập tên")
        self.assertEqual(Chat.objects.get().title, "Tên mới")
        self.do(chat, "luu-tru")
        self.assertNotContains(self.client.get(f"{HOME}/danh-sach"), "Tên mới")
        self.do(chat, "tra-lai")
        self.assertContains(self.client.get(f"{HOME}/danh-sach"), "Tên mới")

    def test_opened_chat_goes_home_after_leaving_the_list(self):
        chat = self.chat()
        self.assertEqual(self.do(chat, "xoa", **{"dang-mo": chat.pk})["HX-Redirect"], HOME)
        other = self.chat()
        self.assertRedirects(self.do(other, "ghim", htmx=False), other.get_absolute_url())

    def test_opening_marks_as_read(self):
        chat = self.chat(is_unread=True)
        self.client.get(chat.get_absolute_url())
        self.assertFalse(Chat.objects.get().is_unread)

    def test_answer_leaves_the_chat_unread(self):
        turn = self.ask("Xem giúp anh", "Xong.")
        self.assertTrue(Chat.objects.get(pk=turn.chat_id).is_unread)

    def test_folders(self):
        chat = self.chat()
        url = self.client.post(f"{HOME}/thu-muc", {"name": "Cần Thơ"})["HX-Redirect"]
        folder = Folder.objects.get()
        self.assertEqual(url, f"{HOME}?thu-muc={folder.pk}")
        self.do(chat, "chuyen", vao=folder.pk)
        self.assertEqual(Chat.objects.get().folder, folder)
        inside = self.client.get(f"{HOME}/danh-sach", {"thu-muc": folder.pk})
        self.assertContains(inside, chat.title)
        self.assertNotContains(
            self.client.get(f"{HOME}/danh-sach", {"thu-muc": "khong"}), chat.title
        )
        self.play("Vâng.")
        self.client.post(HOME, {"text": "Câu mới", "thu-muc": folder.pk})
        self.assertEqual(Chat.objects.latest("pk").folder, folder)
        self.client.post(f"{HOME}/thu-muc/{folder.pk}/doi-ten", {"name": "Hà Nội"})
        self.assertEqual(Folder.objects.get().name, "Hà Nội")
        self.do(chat, "chuyen", vao="")
        self.do(chat, "chuyen", name="Kho")
        self.assertEqual(Chat.objects.get(pk=chat.pk).folder.name, "Kho")
        self.client.post(f"{HOME}/thu-muc/{folder.pk}/xoa")
        self.assertEqual(Chat.objects.count(), 2)

    def test_someone_elses_folder(self):
        folder = Folder.objects.create(user=self.other, name="Của Khác")
        chat = self.chat()
        self.assertEqual(self.do(chat, "chuyen", vao=folder.pk).status_code, 404)
        for choice in ("doi-ten", "xoa"):
            sent = self.client.post(f"{HOME}/thu-muc/{folder.pk}/{choice}", {"name": "x"})
            self.assertEqual(sent.status_code, 404)
        for url in (HOME, f"{HOME}/{chat.pk}/menu", f"{HOME}/danh-sach?thu-muc={folder.pk}"):
            self.assertNotContains(self.client.get(url), "Của Khác")

    def test_search(self):
        chat = self.chat("VPN rớt")
        self.chat("Khác", user=self.other)
        self.chat("Đã bỏ", deleted_at=timezone.now())
        for text in ("wan2", "MAT GOI", "vpn wan2"):
            found, _ = listing.find(self.user, text)
            self.assertEqual([row.pk for row in found], [chat.pk], text)
        for text in ("khong-co", "bo", "100%", ""):
            self.assertEqual(listing.find(self.user, text)[0], [], text)
        shown = self.client.get(f"{HOME}/danh-sach", {"tim": "wan2"})
        self.assertContains(shown, "<mark>WAN2</mark>")
        self.assertContains(shown, f"?het=1#cau-{chat.turns.get().pk}")

    def test_search_reads_real_names(self):
        self.chat("Máy", answer="[THIETBI-1] tắt", labels={"THIETBI-1": "SW-KHO"})
        self.assertEqual(len(listing.find(self.user, "sw-kho")[0]), 1)

    def test_second_brain_finds_my_chats(self):
        self.chat("VPN rớt")
        self.chat("Lương tháng 12", user=self.other, answer="WAN2")
        shown = self.client.get("/second-brain", {"tim": "wan2"})
        self.assertContains(shown, "Trong trò chuyện")
        self.assertContains(shown, "VPN rớt")
        for query in ({"tim": "wan2"}, {"loai": "tro-chuyen"}):
            page = self.client.get("/second-brain", query)
            self.assertContains(page, "VPN rớt")
            self.assertNotContains(page, "Lương tháng")

    def test_export(self):
        chat = self.chat("Lỗi <b>", answer="[MAY-1] ổn", labels={"MAY-1": "SRV"})
        file = self.client.get(f"{HOME}/{chat.pk}/xuat")
        self.assertIn("SRV ổn", file.content.decode())
        self.assertIn("attachment", file["Content-Disposition"])
        event = AuditEvent.objects.latest("pk")
        self.assertEqual(event.action, AuditEvent.Action.EXPORT)
        self.assertNotIn("Lỗi", str(vars(event)))


class PrivateTests(ManageTestCase):
    def test_nothing_of_another_account(self):
        chat = self.chat("Chuyện riêng", user=self.other)
        turn = chat.turns.get()
        Hint.objects.create(turn=turn, text="x", state=TURN.DONE)
        file = Attachment.objects.create(user=self.other, name="luong.txt", text="1", is_seen=True)
        gets = ("", "/song", "/menu", "/xuat")
        for url in (*(f"{chat.pk}{end}" for end in gets), f"cau/{turn.pk}/goi-y"):
            self.assertEqual(self.client.get(f"{HOME}/{url}").status_code, 404, url)
        posts = (f"{chat.pk}/viec/xoa", f"cau/{turn.pk}/sua", f"cau/{turn.pk}/tao-viec")
        for url in (*posts, f"tep/{file.pk}/dung", f"tep/{file.pk}/bo"):
            sent = self.client.post(f"{HOME}/{url}", {"text": "x"})
            self.assertEqual(sent.status_code, 404, url)
        self.client.post(HOME, {"text": "Đọc file", "tep": file.pk})
        self.assertFalse(Turn.objects.latest("pk").files.exists())

    def test_deleted_chat_is_gone_for_its_owner(self):
        chat = self.chat()
        actions.throw_away(chat, self.user)
        self.assertEqual(self.client.get(chat.get_absolute_url()).status_code, 404)
        self.assertEqual(self.do(chat, "ghim").status_code, 404)

    def test_private_note_stays_with_its_owner(self):
        note = ("tao_ghi_chu", {"tieu_de": "Két sắt", "noi_dung": "Mở bằng chìa ở phòng Lan"})
        self.ask("Ghi lại", [note], "Xong.")
        page = Page.every.get(title="Két sắt")
        self.assertEqual(page.owner, self.user)
        self.assertNotIn("Két sắt", str(list(AuditEvent.objects.values())))
        self.assertContains(self.client.get("/second-brain?tim=chia"), "Két sắt")
        page.owner = self.other
        page.save()
        for url in ("/second-brain", "/second-brain?tim=chia", f"{HOME}/ghi-chu?tim=chia"):
            self.assertNotContains(self.client.get(url), "Két sắt")
        self.assertEqual(self.client.get(page.get_absolute_url()).status_code, 404)
        self.look_for("chia")
        self.assertNotIn("phòng Lan", self.sent_text())

    def look_for(self, text):
        return self.ask("Tìm giúp anh", [("tim", {"cau": text})], "Không thấy.")

    def test_sharing_a_note(self):
        page = self.page(owner=self.user)
        self.assertFalse(Page.objects.filter(pk=page.pk).exists())
        self.client.post(f"/second-brain/trang/{page.pk}/chia-se")
        self.assertTrue(Page.objects.filter(pk=page.pk, owner=None).exists())


class TrashTests(ManageTestCase):
    def later(self, days):
        """Bộ dọn chạy ở container không có khoá trò chuyện."""
        with override_settings(CHAT_SECRET=""):
            models.drop_old(timezone.now() + timedelta(days=days))

    def test_ninety_days(self):
        chat = self.chat()
        actions.throw_away(chat, self.user)
        self.later(89)
        self.assertTrue(Chat.every.exists())
        self.later(91)
        self.assertFalse(Chat.every.exists() or Turn.every.exists())

    def test_unused_for_a_year(self):
        self.chat("Cũ", 370)
        self.chat("Ghim", 370, is_pinned=True)
        self.later(0)
        self.assertEqual([chat.title for chat in Chat.objects.all()], ["Ghim"])
        self.assertEqual(Chat.every.count(), 2)

    def test_money_still_counts_after_deleting(self):
        turn = self.chat().turns.get()
        Turn.objects.update(way="openai", cost=3, started_at=timezone.now())
        before = AiSettings.load().spent()
        actions.throw_away(turn.chat, self.user)
        self.assertEqual((before, AiSettings.load().spent()), (3, 3))

    def test_deleting_stops_the_answer(self):
        turn = actions.ask(self.user, "Xem giúp anh")
        actions.throw_away(turn.chat, self.user)
        self.assertEqual(Turn.every.get().state, TURN.FAILED)

    def test_ask_again(self):
        turn = self.ask("Câu cũ", "Trả lời cũ.")
        self.play("Trả lời mới.")
        self.client.post(f"{HOME}/cau/{turn.pk}/sua", {"text": "Câu mới"})
        fresh = self.go_on(Turn.objects.get())
        self.assertEqual((fresh.text, fresh.answer), ("Câu mới", "Trả lời mới."))
        self.assertNotIn("Trả lời cũ", self.sent_text())
        shown = self.client.get(fresh.chat.get_absolute_url())
        self.assertNotContains(shown, "Câu cũ</p>")
        self.assertEqual(Turn.every.count(), 2)


class ComposerTests(ManageTestCase):
    def attach(self, *args):
        shown = self.client.post(f"{HOME}/tep", {"file": upload(*args)})
        return shown, Attachment.objects.last()

    def test_file_is_read_after_being_seen(self):
        shown, file = self.attach()
        self.assertContains(shown, "[MANG-1]")
        self.assertNotContains(shown, "10.20.30.4")
        self.play("Vâng.", "Vâng.")
        # Chưa bấm Đính kèm thì file không đi theo câu hỏi.
        self.client.post(HOME, {"text": "Đọc file", "tep": file.pk})
        self.assertFalse(Turn.objects.get().files.exists())
        self.go_on(Turn.objects.get())
        self.assertContains(self.client.post(f"{HOME}/tep/{file.pk}/dung"), f'value="{file.pk}"')
        self.client.post(HOME, {"text": "Đọc file", "tep": file.pk})
        turn = self.go_on(Turn.objects.latest("pk"))
        self.assertIn("interface", self.sent_text())
        self.assertNotIn("10.20.30.4", self.sent_text())
        self.assertTrue(turn.chat.read_outside)
        self.assertContains(self.client.get(turn.chat.get_absolute_url()), "sw.cfg")
        # Đã gửi rồi thì không gỡ, không gửi lại ở cuộc khác được.
        self.assertEqual(self.client.post(f"{HOME}/tep/{file.pk}/bo").status_code, 404)

    def test_bad_files(self):
        for data, name in ((b"MZ\x00\x01", "a.exe"), (b"", "a.txt"), (b"   ", "b.log")):
            shown, file = self.attach(data, name)
            self.assertContains(shown, "Không đính kèm được")
            self.assertIsNone(file)
        self.assertContains(self.client.post(f"{HOME}/tep"), "Chọn một file")

    def test_unsent_files_are_dropped(self):
        self.attach()
        models.drop_old(timezone.now() + timedelta(days=2))
        self.assertFalse(Attachment.objects.exists())

    def test_model_of_one_chat(self):
        name = self.pay().model_names[-1]
        self.play("Vâng.")
        self.client.post(HOME, {"text": "Chào", "chon": f"openai|{name}", "muc": "high"})
        chat = Chat.objects.get()
        self.assertEqual((chat.way, chat.model, chat.effort), ("openai", name, "high"))
        turn = self.go_on(Turn.objects.get())
        self.assertEqual((turn.way, turn.model), ("openai", name))
        self.play("Vâng.")
        self.client.post(chat.get_absolute_url(), {"text": "Tiếp", "chon": "", "muc": ""})
        self.assertEqual(Chat.objects.get().way, "")
        # Trang giả mạo chọn thẻ không có, mức không có thì về mặc định.
        self.go_on(Turn.objects.latest("pk"))
        self.client.post(chat.get_absolute_url(), {"text": "x", "chon": "la|y", "muc": "z"})
        chat.refresh_from_db()
        self.assertEqual((chat.way, chat.effort), ("", ""))

    def test_picked_model_no_longer_connected(self):
        """Không được lặng lẽ chuyển sang nơi khác, nhất là khi đang chọn máy trong nhà."""
        chat = self.chat(way="ollama", model="qwen3:8b")
        turn = self.go_on(actions.ask(self.user, "Tiếp", chat))
        self.assertEqual(turn.state, TURN.FAILED)
        self.assertEqual(self.openai.calls, [])

    def test_hint(self):
        self.play("Xong.", "Vậy khi nào xong?")
        self.client.post(HOME, {"text": "Chào", "goi-y": "1"})
        turn = self.go_on(Turn.objects.get())
        url = f"{HOME}/cau/{turn.pk}/goi-y"
        hints.tick()
        self.assertContains(self.client.get(url), 'data-tc-hint="Vậy khi nào xong?"')
        self.ask("Khác", "Xong.")
        self.assertEqual(Hint.objects.count(), 1)

    def test_dead_hint_does_not_poll_forever(self):
        turn = self.chat().turns.get()
        Hint.objects.create(turn=turn, state=TURN.RUNNING)
        hints.recover()
        shown = self.client.get(f"{HOME}/cau/{turn.pk}/goi-y")
        self.assertNotContains(shown, "hx-get")

    def test_make_task(self):
        turn = self.chat("Thay pin UPS tầng 2").turns.get()
        page = self.client.post(f"{HOME}/cau/{turn.pk}/tao-viec", follow=True)
        self.assertContains(page, "Thay pin UPS tầng 2</textarea>")
        self.assertFalse(Task.objects.exists())

    def test_note_picker(self):
        self.page(title="Quy ước VLAN")
        self.assertContains(self.client.get(f"{HOME}/ghi-chu"), "Quy ước VLAN")
        self.assertContains(self.client.get(f"{HOME}/ghi-chu?tim=xyz"), "Không có trang nào")
