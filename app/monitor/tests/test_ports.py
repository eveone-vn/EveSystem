"""Trang Cổng switch: xếp mặt trước, cổng cần chú ý, dây khai trên sơ đồ."""

from itertools import pairwise

from django.test import SimpleTestCase

from accounts.tests.helpers import AccountTestCase
from diagram.models import Link
from inventory.models import Device, Site
from monitor import ports
from monitor.models import Monitor
from monitor.status import Port

from .helpers import FakePrometheus


def board(*items, links=()):
    return ports._board(
        1, [port if isinstance(port, Port) else Port(port) for port in items], links
    )


def shape(face):
    return "".join("Q" if socket.is_fiber else "D" for socket in face.sockets)


class FaceTests(SimpleTestCase):
    def test_port_names_of_every_maker(self):
        for name, wanted in {
            "Gi1/0/24": ("Gi", ["1", "0", "24"]),
            "GigabitEthernet 0/1": ("GigabitEthernet", ["0", "1"]),
            "1/1/3": ("", ["1", "1", "3"]),
            "7": ("", ["7"]),
            "ether1": ("ether", ["1"]),
            "ether2-WAN": ("ether", ["2"]),
            "sfp-sfpplus1": ("sfp-sfpplus", ["1"]),
            "wan1": ("wan", ["1"]),
        }.items():
            self.assertEqual(ports.split(name), wanted, name)
        for name in ("Vl10", "Po1", "bridge", "Loopback0", "Gi1/0/1.100", "vmk0", "tunnel_1"):
            self.assertIsNone(ports.split(name), name)

    def test_cisco_uplink_module_is_fiber_even_when_named_gigabit(self):
        (face,) = board("Gi1/0/1", "Gi1/0/2", "Gi1/1/1", "Te1/1/2").faces
        self.assertEqual(sorted(shape(face)), ["D", "D", "Q", "Q", "Q"])

    def test_aruba_cx_ports_stay_copper(self):
        (face,) = board("1/1/1", "1/1/2").faces
        self.assertEqual(shape(face), "DD")

    def test_missing_numbers_are_drawn_as_switched_off(self):
        (face,) = board("ether1", "ether4").faces
        self.assertEqual([s.level for s in face.sockets], ["ok", "off", "off", "ok"])
        self.assertEqual([s.name for s in face.sockets[1:3]], ["ether2", "ether3"])

    def test_every_stack_member_has_its_own_face(self):
        faces = board("Gi1/0/1", "Gi1/0/2", "Gi2/0/1", "Gi2/0/2", "Fa0", "Vl1").faces
        self.assertEqual([face.number for face in faces], ["1", "2"])

    def test_huge_numbers_do_not_fill_the_page(self):
        (face,) = board("ether1", "ether99999").faces
        self.assertEqual(len(face.sockets), 2)

    def test_odd_ports_are_on_top_and_do_not_overlap(self):
        (face,) = board(*[f"Gi1/0/{n}" for n in range(1, 49)], "Te1/1/1", "Te1/1/2").faces
        self.assertTrue(all(s.is_top == (int(s.number) % 2 == 1) for s in face.sockets))
        spots = sorted(s.x for s in face.sockets if s.is_top)
        self.assertTrue(all(right - left >= 36 for left, right in pairwise(spots)))
        self.assertGreater(face.width, spots[-1] + 46)


class JudgeTests(SimpleTestCase):
    def test_levels(self):
        for port, link, wanted in (
            (Port("Gi1/0/1", is_up=True, speed_bps=1e9), None, ("ok", "Đang nối")),
            (Port("Gi1/0/1", is_up=True, speed_bps=1e8), None, ("warning", "Nối ở 100 Mbps")),
            (Port("Fa0/1", is_up=True, speed_bps=1e8), None, ("ok", "Đang nối")),
            (Port("Gi1/0/1", is_up=True, errors=0.2), None, ("warning", "Có gói lỗi")),
            (Port("Gi1/0/1", is_up=True, errors=40), None, ("danger", "Có gói lỗi")),
            (Port("Gi1/0/1", is_up=False), None, ("", "Chưa cắm dây")),
            (Port("Gi1/0/1", is_up=False), "AP", ("danger", "Mất tín hiệu")),
        ):
            self.assertEqual(ports.judge(port, link), wanted)


class PageTests(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.sign_in()
        self.prometheus = FakePrometheus(self)
        self.site = Site.objects.create(name="Trụ sở")
        self.switch = self.add("SW-1", "switch")
        self.camera = self.add("CAM-1", "camera")

    def add(self, name, kind, **fields):
        return Device.objects.create(
            name=name, kind=kind, site=self.site, mgmt_ip="10.0.0.9", **fields
        )

    def watch(self, **up):
        Monitor.objects.create(device=self.switch)
        rows = [
            ({"__name__": "eve:port:up", "device": self.switch.pk, "port": name}, value)
            for name, value in up.items()
        ]
        self.prometheus.rows = {'"eve:port': rows}

    def cable(self, port, **fields):
        return Link.objects.create(a=self.switch, a_port=port, b=self.camera, b_port="1", **fields)

    def test_declared_cable_without_signal_comes_first(self):
        self.watch(**{"Gi1/0/1": 1, "Gi1/0/2": 0, "Gi1/0/3": 0})
        self.cable("GigabitEthernet1/0/2")
        self.cable("Gi1/0/9")
        page = self.client.get(f"/cong-switch/{self.switch.pk}")
        rows = page.context["board"].alerts
        self.assertEqual(
            [(row.port.name, row.level) for row in rows],
            [("Gi1/0/2", "danger"), ("Gi1/0/9", "warning")],
        )
        self.assertContains(page, "Mặt trước, 1/3 cổng đang nối")
        self.assertContains(page, "CAM-1")

    def test_vpn_is_not_a_cable(self):
        self.watch(**{"Gi1/0/1": 0})
        self.cable("Gi1/0/1", kind="vpn")
        self.assertEqual(ports.boards([self.switch.pk])[self.switch.pk].alerts, [])

    def test_switch_without_monitoring_lists_declared_cables(self):
        self.cable("Gi1/0/5")
        page = self.client.get(f"/cong-switch/{self.switch.pk}")
        self.assertContains(page, "chưa bật giám sát")
        self.assertContains(page, "Gi1/0/5")
        self.assertNotContains(page, 'class="face"')

    def test_prometheus_down(self):
        self.watch(**{"Gi1/0/1": 1})
        self.prometheus.is_down = True
        for path in ("/cong-switch", f"/cong-switch/{self.switch.pk}"):
            self.assertContains(self.client.get(path), "Không đọc được số liệu cổng")
        # Trang giữ số đang hiện khi nhận mã này.
        self.assertEqual(self.client.get(f"/cong-switch/{self.switch.pk}/so-lieu").status_code, 503)

    def test_list_puts_trouble_first(self):
        self.add("A-SW", "switch")
        self.watch(**{"Gi1/0/1": 0})
        self.cable("Gi1/0/1")
        page = self.client.get("/cong-switch")
        self.assertEqual([row["device"].name for row in page.context["rows"]], ["SW-1", "A-SW"])
        self.assertContains(page, "0/1")
        self.assertNotContains(page, "CAM-1</strong>")

    def test_names_are_escaped(self):
        self.watch(**{"<b>x</b>1": 1, "Gi1/0/1": 1})
        page = self.client.get(f"/cong-switch/{self.switch.pk}")
        self.assertNotContains(page, "<b>x</b>")

    def test_pages_need_login(self):
        self.client.logout()
        for path in ("/cong-switch", f"/cong-switch/{self.switch.pk}"):
            self.assertEqual(self.client.get(path).status_code, 302)

    def test_only_super_admin_sees_connect(self):
        self.watch(**{"Gi1/0/1": 1})
        path = f"/cong-switch/{self.switch.pk}"
        self.assertContains(self.client.get(path), f"/thiet-bi/{self.switch.pk}/ssh")
        self.user.is_superuser = False
        self.user.save()
        self.assertNotContains(self.client.get(path), f"/thiet-bi/{self.switch.pk}/ssh")
