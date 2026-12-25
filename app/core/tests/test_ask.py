"""Mọi nút hỏi lại phải có đủ câu hỏi, hậu quả, chữ trên nút xác nhận."""

import re

from django.conf import settings
from django.test import SimpleTestCase

BUTTON = re.compile(r"<button\b[^>]*\bdata-ask=[^>]*>")


class AskTests(SimpleTestCase):
    def test_every_question_is_complete(self):
        found = 0
        for path in settings.BASE_DIR.glob("templates/**/*.html"):
            for button in BUTTON.findall(path.read_text()):
                found += 1
                with self.subTest(path.name, button=button[:80]):
                    self.assertIn('type="submit"', button)
                    self.assertIn("btn-risk", button)
                    self.assertRegex(button, r'data-ask="[^"]+\?"')
                    self.assertRegex(button, r'data-ask-text="[^"]+\."')
                    self.assertRegex(button, r'data-ask-yes="[^"]+"')
        self.assertGreater(found, 25)
