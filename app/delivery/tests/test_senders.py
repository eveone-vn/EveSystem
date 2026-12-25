import json
from io import BytesIO
from unittest import TestCase, mock
from urllib.error import HTTPError, URLError

from django.conf import settings
from django.test import SimpleTestCase

from delivery import letter, senders
from delivery.models import DeliverySettings
from delivery.senders import SendError


def setup(kind="zalo"):
    row = DeliverySettings(pk=1, chat_kind=kind, zalo_chat="c1", telegram_chat="c2")
    for name in DeliverySettings.SECRETS:
        row.set_secret(name, "123:bi-mat")
    return row


class Answer(BytesIO):
    status = 200


class SenderTests(TestCase):
    def call(self, work, answer):
        """answer: (mã, nội dung) hoặc lỗi. Trả về yêu cầu đã gửi."""
        if isinstance(answer, tuple):
            status, body = answer
            raw = json.dumps(body).encode()
            answer = Answer(raw) if status == 200 else HTTPError("x", status, "x", {}, BytesIO(raw))
        effect = [answer] if isinstance(answer, Answer) else answer
        with mock.patch("delivery.senders.urlopen", side_effect=effect) as urlopen:
            self.result = work()
        return urlopen.call_args.args[0]

    def test_zalo(self):
        long = "á" * 3000
        request = self.call(lambda: senders.send_chat(setup(), long), (200, {"ok": True}))
        self.assertEqual(
            request.full_url, "https://bot-api.zaloplatforms.com/bot123:bi-mat/sendMessage"
        )
        body = json.loads(request.data)
        self.assertEqual((body["chat_id"], len(body["text"])), ("c1", 2000))

    def test_telegram(self):
        request = self.call(lambda: senders.send_chat(setup("telegram"), "a"), (200, {"ok": True}))
        self.assertTrue(request.full_url.startswith("https://api.telegram.org/bot"))
        self.assertEqual(json.loads(request.data)["chat_id"], "c2")

    def test_problems_are_explained_without_the_key(self):
        leak = {"ok": False, "error_code": 400, "description": "bad 123:bi-mat"}
        for answer, wanted in (
            ((429, {}), "hết hạn mức"),
            ((200, {"ok": False, "error_code": 429}), "hết hạn mức"),
            ((401, {}), "không nhận khoá bot"),
            ((400, leak), "bad ***"),
            (URLError("123:bi-mat"), "Không kết nối được tới Zalo Bot"),
        ):
            with self.subTest(answer), self.assertRaises(SendError) as caught:
                self.call(lambda: senders.send_chat(setup(), "a"), answer)
            self.assertIn(wanted, str(caught.exception))
            self.assertNotIn("bi-mat", str(caught.exception))

    def test_find_chats_reads_both_shapes(self):
        person = {"id": "u1", "display_name": "Trung"}
        zalo = {"ok": True, "result": {"message": {"from": person, "chat": {"id": "z1"}}}}
        self.call(lambda: senders.find_chats(setup()), (200, zalo))
        self.assertEqual(self.result, [{"id": "z1", "name": "Trung"}])
        chat = {"id": -5, "title": "Nhóm IT"}
        updates = {"ok": True, "result": [{"message": {"chat": chat}}, {"message": {"chat": chat}}]}
        self.call(lambda: senders.find_chats(setup("telegram")), (200, updates))
        self.assertEqual(self.result, [{"id": "-5", "name": "Nhóm IT"}])
        self.call(lambda: senders.find_chats(setup()), (408, {}))
        self.assertEqual(self.result, [])

    def test_pause_sends_the_key_in_a_header(self):
        request = self.call(lambda: senders.pause(setup()), (200, {}))
        self.assertEqual(request.get_header("X-api-key"), "123:bi-mat")

    def test_mail(self):
        row = setup()
        row.mail_user, row.mail_to = "eve@example.com", "a@example.com, b@example.com"
        with mock.patch("smtplib.SMTP_SSL") as box:
            files = [("a.pdf", b"1", "application/pdf")]
            senders.send_mail(row, "Tiêu đề\nBcc: x@example.com", "Chữ", files)
            mail = box.return_value.send_message.call_args.args[0]
            box.return_value.login.side_effect = OSError
            with self.assertRaises(SendError):
                senders.send_mail(row, "a", "b")
        self.assertEqual(mail["To"], "a@example.com, b@example.com")
        self.assertEqual(mail.get_body(("plain",)).get_content().strip(), "Chữ")
        self.assertIn("Chữ", mail.get_body(("html",)).get_content())
        self.assertIsNone(mail["Bcc"])
        self.assertEqual([part.get_filename() for part in mail.iter_attachments()], ["a.pdf"])


class LetterTests(SimpleTestCase):
    def html(self, *lines):
        return letter.html("Tiêu đề", "\n".join(lines))

    def test_same_words_as_the_text(self):
        page = self.html("KHẨN CẤP: FW-01", "- <b>Nguồn 2</b> lỗi", "Kiểm tra dây nguồn")
        self.assertIn("&lt;b&gt;Nguồn 2&lt;/b&gt; lỗi", page)
        self.assertIn("#c5161d", page)
        self.assertIn("Kiểm tra dây nguồn", page)

    def test_only_our_links_become_buttons(self):
        ours = f"https://{settings.EVE_HOST}/su-co"
        self.assertIn(f'href="{ours}"', self.html("Tin", f"Xem: {ours}"))
        for other in ("https://xau.example/a", f"https://{settings.EVE_HOST}.xau.example/a"):
            self.assertNotIn("href", self.html("Tin", f"Xem: {other}"))

    def test_nothing_is_loaded_from_outside(self):
        page = self.html("Tin", "- Một")
        for word in ("<img", "<link", "url(", "src="):
            self.assertNotIn(word, page)
