from django.test import SimpleTestCase, TestCase

from accounts.tests.helpers import AccountTestCase
from inventory.models import Device, Site
from monitor import dhcp, infra, profiles
from monitor.models import DhcpPool, Monitor

from .helpers import FakePrometheus

ROUTER = """
/ip pool
add name=nhan-vien ranges=10.0.0.10-10.0.0.109
add name=khach ranges=10.0.9.0/25,10.0.9.200
add name=cu ranges=10.0.8.1-10.0.8.50
/ip dhcp-server
add address-pool=nhan-vien interface=bridge name=dhcp1
add address-pool=khach interface=vlan9 name=dhcp2
add address-pool=cu disabled=yes interface=vlan8 name=dhcp3
"""
FIREWALL = """
config system dhcp server
    edit 1
        set interface "lan"
        config ip-range
            edit 1
                set start-ip 10.0.0.10
                set end-ip 10.0.0.90
            next
        end
    next
    edit 2
        set interface "wifi-khach"
    next
    edit 3
        set status disable
        set interface "cu"
    next
end
"""


class ReadConfigTests(TestCase):
    def setUp(self):
        site = Site.objects.create(name="Kho")
        self.device = Device.objects.create(name="RT", kind="router", site=site)

    def test_mikrotik_counts_only_pools_in_use(self):
        dhcp.learn(self.device, "mikrotik_routeros", ROUTER)
        pool = DhcpPool.objects.get()
        self.assertEqual((pool.size, len(pool.names)), (100 + 128 + 1, 2))
        dhcp.learn(self.device, "mikrotik_routeros", "/ip address\nadd address=10.0.0.1/24")
        self.assertFalse(DhcpPool.objects.exists())

    def test_fortigate_gives_names(self):
        dhcp.learn(self.device, "fortinet", FIREWALL)
        pool = DhcpPool.objects.get()
        self.assertEqual((pool.size, pool.names), (None, {"1": "lan", "2": "wifi-khach"}))

    def test_same_number_in_two_vdoms_has_no_name(self):
        dhcp.learn(self.device, "fortinet", FIREWALL + FIREWALL.replace("edit 2", "edit 5"))
        self.assertEqual(set(DhcpPool.objects.get().names), {"2", "5"})

    def test_broken_or_other_config_is_ignored(self):
        text = ROUTER.replace("10.0.0.10-10.0.0.109", "hỏng-hỏng")
        dhcp.learn(self.device, "mikrotik_routeros", text)
        self.assertEqual(DhcpPool.objects.get().size, 129)
        dhcp.learn(self.device, "cisco_ios", "hostname SW")


class PageTests(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.sign_in()
        self.prometheus = FakePrometheus(self)
        site = Site.objects.create(name="Kho")
        self.device = Device.objects.create(name="MAY", kind="server", site=site)
        Monitor.objects.create(device=self.device)

    def show(self, *rows):
        self.prometheus.rows = {
            '"eve:.+"': [
                ({"__name__": f"eve:{name}", "device": self.device.pk} | labels, value)
                for name, value, labels in rows
            ]
        }
        page = self.client.get(f"/thiet-bi/{self.device.pk}/tinh-trang")
        self.assertEqual(page.status_code, 200)
        return page

    def test_ups(self):
        page = self.show(
            ("ups:on_battery", 1, {}),
            ("ups:minutes_left", 36, {}),
            ("ups:load_percent", 41, {}),
            ("ups:info", 1, {"model": "Smart-UPS 3000"}),
        )
        for text in ("Đang chạy bằng pin", "36 phút", "41%", "Smart-UPS 3000", 'data-spot="ups"'):
            self.assertContains(page, text)

    def test_three_kinds_of_dhcp(self):
        DhcpPool.objects.create(device=self.device, size=200, names={"1": "lan"})
        page = self.show(
            ("dhcp:used", 180, {"scope": "10.2.0.0"}),
            ("dhcp:size", 200, {"scope": "10.2.0.0"}),
            ("dhcp:percent", 90, {"scope": "10.2.0.0"}),
            ("dhcp:percent", 12, {"scope": "1.1"}),
            ("dhcp:info", 1, {"scope": "10.2.0.0", "name": "Văn phòng"}),
            ("dhcp:leases", 50, {}),
        )
        self.assertContains(page, "Đang cấp 180 trên 200 địa chỉ")
        self.assertContains(page, "Ước tính: đang cấp 50 trên 200 địa chỉ")
        scopes = page.context["now"].scopes
        found = [(scope.name, scope.shown, scope.level) for scope in scopes]
        wanted = [("Văn phòng", 90, "warning"), ("Dải DHCP", 25, ""), ("lan", 12, "")]
        self.assertEqual(found, wanted)

    def test_router_without_a_saved_config_shows_nothing(self):
        self.assertNotContains(self.show(("dhcp:leases", 50, {})), "<h2>DHCP</h2>")

    def test_directory(self):
        page = self.show(
            ("ad:locked", 6, {"domain": "cty.lan"}),
            ("ad:checked", 1_600_000_000, {}),
            ("ad:replication_failures", 4, {"partner": "DC02"}),
            ("ad:replication_last", 0, {"partner": "DC02"}),
        )
        for text in ("cty.lan", "6 tài khoản đang bị khoá", "Ngừng kiểm tra", "Lỗi 4 lần liền"):
            self.assertContains(page, text)


class SmallTests(SimpleTestCase):
    def test_ups_is_guessed_from_its_kind(self):
        self.assertEqual(profiles.guess(Device(kind="ups", vendor="Lạ")), "ups")
        self.assertEqual(profiles.guess(Device(kind="other", model="Smart-UPS 1500")), "ups")

    def test_never_synchronised_is_a_warning(self):
        self.assertEqual(infra.Partner("DC02", 5).level(), "warning")
        self.assertEqual(infra.Partner("DC02", 1).level(), "")
