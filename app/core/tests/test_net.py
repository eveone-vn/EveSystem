from django.test import RequestFactory, SimpleTestCase

from core.net import client_ip


class ClientIpTests(SimpleTestCase):
    def test_uses_address_written_by_caddy(self):
        make = RequestFactory().get
        cases = [
            ({"HTTP_X_FORWARDED_FOR": "10.0.0.5"}, "10.0.0.5"),
            ({"HTTP_X_FORWARDED_FOR": "1.1.1.1, 10.0.0.5"}, "10.0.0.5"),
            ({"HTTP_X_FORWARDED_FOR": "rác"}, "127.0.0.1"),
            ({}, "127.0.0.1"),
        ]
        for headers, expected in cases:
            with self.subTest(headers):
                self.assertEqual(client_ip(make("/", **headers)), expected)
