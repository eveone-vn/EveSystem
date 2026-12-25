from importlib import import_module
from io import StringIO

from django.apps import apps
from django.core.exceptions import FieldError, ImproperlyConfigured
from django.core.management import call_command
from django.db import connection
from django.test import override_settings

from chat import seal
from chat.models import Chat, Hint, Turn

from .helpers import ChatTestCase

SAID = "Mật khẩu két ở phòng Hoa Lan"
COLUMNS = {
    "chat_chat": ("title", "labels"),
    "chat_turn": ("text", "masked", "answer", "image"),
    "chat_step": ("arguments", "said", "output", "pages", "closed", "result"),
}


def raw(table, *columns):
    """Đúng thứ nằm trong cơ sở dữ liệu, không qua lớp giải mã."""
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT {', '.join(columns)} FROM {table}")  # noqa: S608
        return [bytes(v) if isinstance(v, memoryview) else v for r in cursor for v in r]


class SealTests(ChatTestCase):
    def talk(self):
        self.look(self.page(title="Phòng Hoa Lan", body="Tủ rack ở phòng Hoa Lan"))
        call = [("tim", {"cau": "Hoa Lan"})]
        return self.ask("Phòng Hoa Lan ở đâu?", call, "Ở phòng Hoa Lan.", image=b"\xff\xd8Hoa Lan")

    def test_nothing_readable_is_stored(self):
        turn = self.talk()
        self.assertEqual(turn.answer, "Ở phòng Hoa Lan.")
        self.assertEqual(bytes(turn.image), b"\xff\xd8Hoa Lan")
        for table, columns in COLUMNS.items():
            stored = str(raw(table, *columns))
            with self.subTest(table=table):
                self.assertIn(seal.MARK, stored)
                self.assertNotIn("Hoa Lan", stored)

    def test_cannot_be_moved_to_another_column(self):
        turn = self.talk()
        with connection.cursor() as cursor:
            cursor.execute("UPDATE chat_turn SET answer = masked")
        self.assertEqual(Turn.objects.get(pk=turn.pk).answer, seal.LOST)

    def test_wrong_key_does_not_break_the_page(self):
        turn = self.talk()
        with override_settings(CHAT_SECRET="x" * 64):  # noqa: S106
            self.assertEqual(Turn.objects.get(pk=turn.pk).text, seal.LOST)
            shown = self.client.get(turn.chat.get_absolute_url())
            self.assertContains(shown, seal.LOST)
            self.assertNotContains(shown, "Hoa Lan")

    def test_no_key_no_write(self):
        with override_settings(CHAT_SECRET=""), self.assertRaises(ImproperlyConfigured):
            Chat.objects.create(user=self.user, title=SAID)

    def test_cannot_filter_by_content(self):
        with self.assertRaises(FieldError):
            Chat.objects.filter(title="x").exists()
        with self.assertRaises(FieldError):
            Turn.objects.filter(answer__contains="x").exists()

    def test_old_rows_are_sealed_by_the_migration(self):
        with seal.in_the_open():
            chat = Chat.objects.create(user=self.user, title=SAID, labels={"MAY-1": "SRV"})
            chat.turns.create(text=SAID, masked=SAID, answer=SAID)
        self.assertIn(SAID, raw("chat_chat", "title"))
        # Dòng ghi từ trước vẫn đọc được khi chưa kịp mã hoá.
        self.assertEqual(Chat.objects.get().title, SAID)
        import_module("chat.migrations.0005_seal_old_chats").seal(apps, None)
        self.assertNotIn("Hoa Lan", str(raw("chat_chat", "title") + raw("chat_turn", "text")))
        self.assertEqual((Chat.objects.get().title, Turn.objects.get().answer), (SAID, SAID))

    def test_open_for_going_back_a_version(self):
        turn = self.talk()
        call_command("mo_ma_tro_chuyen", stdout=StringIO())
        self.assertIn("Ở phòng Hoa Lan.", raw("chat_turn", "answer"))
        call_command("mo_ma_tro_chuyen", "--khoa", stdout=StringIO())
        self.assertNotIn("Hoa Lan", str(raw("chat_turn", "answer")))
        self.assertEqual(Turn.objects.get(pk=turn.pk).answer, "Ở phòng Hoa Lan.")

    def test_hint_is_sealed(self):
        turn = self.talk()
        Hint.objects.create(turn=turn, text=SAID)
        self.assertNotIn("Hoa Lan", str(raw("chat_hint", "text")))

    def test_each_row_has_its_own_nonce(self):
        for _ in range(2):
            Chat.objects.create(user=self.user, title=SAID)
        first, second = raw("chat_chat", "title")
        self.assertNotEqual(first, second)
