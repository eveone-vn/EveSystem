"""Hàng rào mạng của cong-ai, gui-tin. Ở đây chỉ xem chữ của luật, chay-thu.sh thử luật thật."""

import ipaddress
from unittest import mock

from django.test import SimpleTestCase

import fence

# 172.20.0.0/16 nối thẳng qua eth0, đường mặc định qua 172.20.0.1.
ROUTES = """Iface Destination Gateway Flags RefCnt Use Metric Mask MTU Window IRTT
eth0 00000000 010014AC 0003 0 0 0 00000000 0 0 0
eth0 000014AC 00000000 0001 0 0 0 0000FFFF 0 0 0
"""


class FenceTests(SimpleTestCase):
    def test_blocks_inside_before_opening_ports(self):
        text = fence.rules("443 465", "", ROUTES)
        self.assertIn("policy drop", text)
        self.assertLess(text.index("10.0.0.0/8"), text.index("tcp dport { 443, 465 } accept"))
        self.assertEqual(text.count("accept"), 3)

    def test_name_opens_only_its_own_network(self):
        with mock.patch("fence.socket.gethostbyname", return_value="172.20.0.7"):
            text = fence.rules("443", "postgres:5432", ROUTES)
        opened = text.index("ip daddr 172.20.0.0/16 tcp dport 5432 accept")
        self.assertLess(opened, text.index("reject"))

    def test_name_outside_joined_networks_is_refused(self):
        with (
            mock.patch("fence.socket.gethostbyname", return_value="8.8.8.8"),
            self.assertRaises(ValueError),
        ):
            fence.rules("443", "postgres:5432", ROUTES)

    def test_address_opens_only_one_machine(self):
        places = list(fence.places("10.10.0.50:11434", ROUTES))
        self.assertEqual(places, [(ipaddress.IPv4Address("10.10.0.50"), 11434)])

    def test_wrong_places_are_refused(self):
        wrong = ("10.10.0.50", "10.10.0.50:0", "10.10.0.50:70000", "10.10.0.0/16:443", "la:443")
        for text in wrong:
            with (
                self.subTest(text),
                mock.patch("fence.socket.gethostbyname", side_effect=OSError),
                self.assertRaises((ValueError, OSError)),
            ):
                fence.rules("443", text, ROUTES)

    def test_program_never_runs_as_root(self):
        self.assertEqual(fence.owner("1000:1001"), ("1000", "1001"))
        # Cài bằng root thì kho backup do root sở hữu.
        self.assertEqual(fence.owner("0:0"), ("0", "0"))
        for text in ("1000", "", "eve:eve", "-1:5"):
            with self.subTest(text), self.assertRaises(ValueError):
                fence.owner(text)
