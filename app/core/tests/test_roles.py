from accounts.tests.helpers import AccountTestCase
from eve.urls import SUPER_ADMIN, urlpatterns


class RoleTests(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.set_admin(False)
        self.sign_in()

    def test_new_parts_are_for_the_super_admin(self):
        addresses = {str(route.pattern) for route in urlpatterns}
        addresses = {address for address in addresses if address.startswith(SUPER_ADMIN)}
        self.assertGreater(len(addresses), 80)
        zeros = "00000000-0000-0000-0000-000000000000"
        blanks = {"<int:pk>": "1", "<int:device_pk>": "1", "<int:number>": "1", "<uuid:pk>": zeros}
        blanks |= {"<int:playbook_pk>": "1", "<slug:kind>": "page", "<slug:pk>": "1"}
        blanks |= {"<slug:choice>": "a", "<str:job>": "a", "<str:kind>": "a", "<str:pk>": "1"}
        blanks |= {"<slug:key>": "canh-bao", "<slug:way>": "openai", "<slug:name>": "gia"}
        for address in addresses - {"chay-lenh/dung-khan-cap"}:
            for blank, value in blanks.items():
                address = address.replace(blank, value)
            self.assertNotIn("<", address)
            for send in (self.client.get, self.client.post):
                with self.subTest(address=address, method=send.__name__):
                    self.assertEqual(send(f"/{address}").status_code, 403)

    def test_anyone_can_pull_the_brake(self):
        self.assertEqual(self.client.post("/chay-lenh/dung-khan-cap").status_code, 302)
