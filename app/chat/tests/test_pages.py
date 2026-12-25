from io import BytesIO
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from PIL import Image

from brain.models import NotForAi, Page
from chat import actions, reading
from chat.models import Chat, Turn
from masking.mask import Masked
from playbooks.tests import test_playbooks
from playbooks.tests.test_content import block_ip
from work.models import Task

from .helpers import STATE, TURN, ChatTestCase

HOME = "/tro-chuyen"


def picture(**save):
    out = BytesIO()
    Image.new("RGB", (60, 40), "#0a5ce0").save(out, "JPEG", **save)
    return SimpleUploadedFile("goc.jpg", out.getvalue(), "image/jpeg")


class PageTests(ChatTestCase):
    def post(self, text="Xem giúp anh", url=HOME, **more):
        response = self.client.post(url, {"text": text} | more)
        self.assertEqual(response.status_code, 302, response.content.decode()[-3000:])
        return Turn.objects.latest("pk")

    def talk(self, *rounds, **more):
        self.play(*rounds)
        return self.go_on(self.post(**more))

    def show(self, turn):
        return self.client.get(turn.chat.get_absolute_url())

    def test_ask_wait_answer(self):
        page = self.page()
        self.look(page)
        self.play([("tim", {"cau": "vlan"})], f"Xem page:{page.pk}, page:999999. <script>")
        turn = self.post("VLAN nào cho camera?")
        self.assertContains(self.show(turn), "Đang xếp hàng")
        self.assertNotIn("HX-Refresh", self.client.get(f"{HOME}/{turn.chat_id}/song"))
        self.go_on(turn)
        self.assertEqual(self.client.get(f"{HOME}/{turn.chat_id}/song")["HX-Refresh"], "true")
        shown = self.show(turn)
        self.assertContains(shown, f'Xem <a href="/second-brain/trang/{page.pk}">Quy ước VLAN</a>')
        # Mã AI đặt ra, thẻ HTML thì chỉ là chữ.
        self.assertContains(shown, "page:999999. &lt;script&gt;")
        self.assertContains(shown, "Đã đọc:")
        self.assertContains(self.client.get(HOME), "VLAN nào cho camera?")

    def test_names_come_back(self):
        self.add_device("SW-KHO")
        turn = self.talk("[THIETBI-1] vẫn chạy.", text="SW-KHO sao rồi?")
        self.assertContains(self.show(turn), "SW-KHO vẫn chạy.")

    def test_look_page(self):
        page = self.page(body="Gateway 192.168.7.1, két ở phòng Hoa Lan")
        turn = self.talk([("doc_trang", {"trang": f"page:{page.pk}"})], "Xong.")
        url = f"{HOME}/buoc/{self.step(turn).pk}/xem"
        self.assertContains(self.show(turn), url)
        shown = self.client.get(url)
        self.assertContains(shown, "<mark>[MANG-1]</mark>.1")
        key = shown.context["key"]
        self.assertContains(
            self.client.post(url, {"trang": key, "che": 1, "text": "không có"}), "Không thấy đoạn"
        )
        self.client.post(url, {"trang": key, "che": 1, "text": "Hoa Lan"})
        # Bản cũ, trước khi che thêm, không gửi được nữa.
        old = {"trang": key, "ban": shown.context["digest"], "gui": 1}
        self.assertRedirects(self.client.post(url, old), url)
        fresh = self.client.get(url).context["digest"]
        self.client.post(url, {"trang": key, "ban": fresh, "gui": 1})
        self.assertEqual(self.go_on(turn).state, TURN.DONE)
        self.assertNotIn("Hoa Lan", self.sent_text())

    def test_not_sending_the_page(self):
        page = self.page()
        turn = self.talk([("doc_trang", {"trang": f"page:{page.pk}"})], "Vâng.")
        url = f"{HOME}/buoc/{self.step(turn).pk}/xem"
        key = self.client.get(url).context["key"]
        self.client.post(url, {"trang": key, "khong": 1})
        self.assertEqual(self.go_on(turn).state, TURN.DONE)
        self.assertRedirects(self.client.get(url), f"{turn.chat.get_absolute_url()}#cuoi")

    def test_page_with_secret_left_cannot_be_sent(self):
        page = self.page()
        entry = self.entry(page)
        turn = self.talk([("doc_trang", {"trang": f"page:{page.pk}"})], "Vâng.")
        step, key = self.step(turn), reading.key_of(entry)
        fake = (reading._seen(entry), Masked("x", 0, True), "d" * 64)
        with mock.patch.object(reading, "preview", return_value=fake):
            self.assertFalse(actions.allow_page(self.user, step.pk, key, "d" * 64))
            self.assertContains(self.client.get(f"{HOME}/buoc/{step.pk}/xem"), "giống mật khẩu")

    def test_agree_undo_redo_buttons(self):
        page = self.page()
        turn = self.talk([("xoa_ghi_chu", {"trang": f"page:{page.pk}"})], "Đã xoá.")
        url = f"{HOME}/buoc/{self.step(turn).pk}"
        self.assertContains(self.show(turn), "Đồng ý")
        self.assertEqual(self.client.get(f"{url}/dong-y").status_code, 405)
        self.client.post(f"{url}/dong-y")
        self.go_on(turn)
        self.assertContains(self.show(turn), "Hoàn tác")
        self.client.post(f"{url}/hoan-tac")
        self.assertTrue(Page.objects.alive().filter(pk=page.pk).exists())
        self.assertContains(self.show(turn), "Đã hoàn tác")
        self.client.post(f"{url}/lam-lai")
        self.assertFalse(Page.objects.alive().filter(pk=page.pk).exists())
        self.assertEqual(self.client.post(f"{url}/xoa-het").status_code, 404)

    def test_someone_else_sees_nothing(self):
        turn = self.talk("Xong.")
        other = get_user_model().objects.create_user("khac", password="mot-cau-dai-de-thu")
        Chat.objects.update(user=other)
        for url in ("", "/song"):
            self.assertEqual(self.client.get(f"{HOME}/{turn.chat_id}{url}").status_code, 404)
        for url in (f"{turn.chat_id}/dung", f"{turn.chat_id}/viec/ghim", f"cau/{turn.pk}/luu"):
            self.assertEqual(self.client.post(f"{HOME}/{url}").status_code, 404)
        self.assertEqual(self.client.get(f"{HOME}/cau/{turn.pk}/anh").status_code, 404)
        self.assertNotContains(self.client.get(HOME), "Xem giúp anh")

    def test_signed_out(self):
        response = Client().get(HOME, secure=True)
        self.assertEqual(response.status_code, 302)

    def test_stop_pin_off(self):
        turn = self.post()
        self.client.post(f"{HOME}/{turn.chat_id}/dung")
        self.assertContains(self.show(turn), "Đã dừng theo yêu cầu")
        self.client.post(f"{HOME}/{turn.chat_id}/viec/ghim")
        self.assertTrue(Chat.objects.get().is_pinned)
        self.off()
        shown = self.show(turn)
        self.assertContains(shown, "AI đang tắt")
        self.assertNotContains(shown, "Nhắn cho trợ lý")
        self.assertNotContains(self.client.get("/"), "Hỏi trợ lý")

    def test_secret_like_question_shows_error_or_is_hidden(self):
        turn = self.post("Mật khẩu WiFi: Hoa-Sen-88")
        self.assertNotIn("Hoa-Sen-88", self.show(turn).content.decode())

    def test_open_from_any_page(self):
        device = self.add_device("SW-KHO")
        self.assertContains(self.client.get("/"), f"{HOME}?tu=/")
        shown = self.client.get(f"{HOME}?tu=/thiet-bi/{device.pk}")
        self.assertContains(shown, "SW-KHO")
        self.assertEqual(shown.context["about"]["key"], f"device:{device.pk}")
        for path in ("/", "/khong-co", "//example.com", f"/thiet-bi/{device.pk + 99}", "x" * 500):
            self.assertIsNone(self.client.get(HOME, {"tu": path}).context["about"])
        self.assertIsNone(self.client.get(HOME, {"ve": "user:1"}).context["about"])
        NotForAi.objects.create(kind="device", object_id=device.pk)
        self.assertIsNone(self.client.get(f"{HOME}?ve=device:{device.pk}").context["about"])

    def test_ask_about_opened_page(self):
        device = self.add_device("SW-KHO")
        self.look(device, "device")
        turn = self.talk("Switch.", ve=f"device:{device.pk}")
        self.assertIn("Trang người dùng đang mở", self.sent_text())
        self.assertContains(self.show(turn), "Đã đọc:")

    def test_photo(self):
        url = f"{HOME}/anh"
        exif = Image.Exif()
        exif[0x010E] = "GHI-CHU-AN"
        data = {"text": "Lỗi này là gì?", "is_covered": "on"}
        for bad in ({}, data, {"text": "x", "anh": picture()}):
            self.assertEqual(self.client.post(url, bad).status_code, 200)
        not_photo = SimpleUploadedFile("a.jpg", b"<svg onload=alert(1)>", "image/jpeg")
        self.assertContains(
            self.client.post(url, data | {"anh": not_photo}), "Không đọc được ảnh này"
        )
        self.assertFalse(Turn.objects.exists())
        self.play([("tao_ghi_chu", {"tieu_de": "Lỗi", "noi_dung": "x"})], "Vâng.")
        self.client.post(url, data | {"anh": picture(exif=exif)})
        turn = self.go_on(Turn.objects.get())
        self.assertNotIn(b"GHI-CHU-AN", bytes(turn.image))
        # Chữ trong ảnh cũng có thể cài bẫy nên việc nhỏ phải hỏi trước.
        self.assertEqual((turn.state, self.step(turn).state), (TURN.HELD, STATE.ASK))
        self.assertIn("data:image/jpeg;base64,", self.sent_text())
        shown = self.client.get(f"{HOME}/cau/{turn.pk}/anh")
        self.assertEqual(shown["Content-Type"], "image/jpeg")

    def test_keep_as_note(self):
        device = self.add_device("SW-KHO")
        turn = self.talk(f"Theo device:{device.pk} thì ổn.")
        response = self.client.post(f"{HOME}/cau/{turn.pk}/luu", follow=True)
        self.assertContains(response, "Theo [[SW-KHO]] thì ổn.")
        self.assertFalse(Page.objects.filter(title=turn.chat.title).exists())

    def test_lesson_from_closed_task(self):
        task = Task.objects.create(kind="repair", title="Thay UPS", assignee=self.user)
        self.assertEqual(self.client.post(f"{HOME}/bai-hoc/{task.pk}").status_code, 404)
        task.close(self.user)
        self.assertContains(self.client.get(task.get_absolute_url()), "Rút bài học")
        self.client.post(f"{HOME}/bai-hoc/{task.pk}")
        turn = self.go_on(Turn.objects.get())
        self.assertEqual((turn.state, self.step(turn).state), (TURN.HELD, STATE.LOOK))

    def test_long_chat_is_folded(self):
        chat = Chat.objects.create(user=self.user, title="Dài")
        for number in range(25):
            chat.turns.create(text=f"Câu số {number}", masked="x", answer="y", state=TURN.DONE)
        self.assertNotContains(self.client.get(chat.get_absolute_url()), "Câu số 4<")
        self.assertContains(self.client.get(f"{chat.get_absolute_url()}?het=1"), "Câu số 4<")


class PlaybookLinkTests(ChatTestCase):
    make = test_playbooks.PlaybookTests.make
    approve = test_playbooks.PlaybookTests.approve

    def test_filled_values_open_in_playbook(self):
        playbook = self.make()
        self.approve(playbook)
        key = block_ip()["inputs"][0]["key"]
        call = {"kich_ban": f"playbook:{playbook.pk}", "gia_tri": {key: "203.0.113.9"}}
        turn = self.ask("Chặn", [("dien_san_kich_ban", call)], "Đã điền.")
        link = f"/chay-lenh/kich-ban/{playbook.pk}?tu-chat={self.step(turn).pk}"
        self.assertContains(self.client.get(turn.chat.get_absolute_url()), link)
        self.assertContains(self.client.get(link), 'value="203.0.113.9"')
        other = get_user_model().objects.create_user("khac", password="mot-cau-dai-de-thu")
        Chat.objects.update(user=other)
        self.assertNotContains(self.client.get(link), "203.0.113.9")
