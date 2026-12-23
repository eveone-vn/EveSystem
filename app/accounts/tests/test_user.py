from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase


class UserTests(TestCase):
    def test_password_is_hashed_with_argon2(self):
        user = get_user_model().objects.create_user("trung", password="mot-cau-dai-de-thu")
        self.assertTrue(user.password.startswith("argon2"))


class PasswordRuleTests(SimpleTestCase):
    def test_short_password_is_refused(self):
        with self.assertRaises(ValidationError):
            validate_password("ngan-qua")
