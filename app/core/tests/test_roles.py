from django.urls import get_resolver

from access.needs import NEEDS, SUPER
from accounts.tests.helpers import AccountTestCase


class RoleTests(AccountTestCase):
    """Tài khoản chưa được giao vai trò nào thì không mở được gì ngoài trang của chính mình."""

    def setUp(self):
        super().setUp()
        self.user.is_superuser = False
        self.user.save()
        self.sign_in()

    def test_an_account_without_a_role_opens_nothing(self):
        zeros = "00000000-0000-0000-0000-000000000000"
        blanks = {"<int:": "1", "<uuid:": zeros, "<slug:": "a", "<str:": "a"}
        brake = "dung-khan-cap"
        for pattern in get_resolver().url_patterns:
            if pattern.name not in {*NEEDS, *SUPER} - {"home", brake}:
                continue
            parts = []
            for part in str(pattern.pattern).split("/"):
                kind = next((kind for kind in blanks if kind in part), None)
                parts.append(blanks[kind] if kind else part)
            address = "/" + "/".join(parts)
            for send in (self.client.get, self.client.post):
                with self.subTest(address=address, method=send.__name__):
                    self.assertEqual(send(address).status_code, 403)
