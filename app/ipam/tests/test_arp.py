from datetime import timedelta

from django.utils import timezone

from connect.models import DeviceAccount
from ipam import arp
from ipam.models import ArpSeen, IpAddress

from .test_ipam import IpamTestCase

MAC, OTHER = "52:55:0A:00:02:02", "52:55:0A:00:02:03"


class ArpTests(IpamTestCase):
    def setUp(self):
        super().setUp()
        self.router = self.add_device(name="RT-1")
        self.now = timezone.now()
        self.lan.dhcp_from, self.lan.dhcp_to = "10.10.0.100", "10.10.0.200"
        self.lan.save()

    def advice(self):
        return [(a.kind, a.address) for a in arp.advice(self.hq, [self.lan], self.now)]

    def test_unknown_address_is_suggested_until_declared_or_ignored(self):
        table = {"10.10.0.9": MAC, "10.10.0.1": MAC, "10.10.0.150": MAC, "8.8.8.8": MAC}
        arp.save_seen(self.router, table, self.now)
        # Gateway, dải DHCP, địa chỉ ngoài dải đã khai thì không nhắc.
        self.assertEqual(self.advice(), [("la", "10.10.0.9")])
        self.set_admin()
        page = self.client.get("/ip")
        self.assertContains(page, "IP lạ, chưa khai báo")
        self.client.post(f"/ip/arp/{ArpSeen.objects.get(address='10.10.0.9').pk}/bo-qua")
        self.assertEqual(self.advice(), [])
        arp.save_seen(self.router, {"10.10.0.8": MAC}, self.now)
        self.ip("10.10.0.8")
        self.assertEqual(self.advice(), [])

    def test_quiet_address_needs_thirty_days_of_watching(self):
        self.ip("10.10.0.20")
        self.ip("10.10.0.21")
        self.ip("10.10.0.22", state="reserved")
        IpAddress.objects.update(created_at=self.now - timedelta(days=90))
        arp.save_seen(self.router, {"10.10.0.20": MAC}, self.now - timedelta(days=20))
        self.assertEqual(self.advice(), [])
        ArpSeen.objects.update(first_seen=self.now - timedelta(days=40))
        arp.save_seen(self.router, {"10.10.0.20": MAC}, self.now)
        self.assertEqual(self.advice(), [("vang", "10.10.0.21")])
        # Không còn đọc được bảng ARP thì không kết luận gì.
        ArpSeen.objects.update(last_seen=self.now - timedelta(days=35))
        self.assertEqual(self.advice(), [])

    def test_changed_mac_stays_until_someone_checks(self):
        self.ip("10.10.0.20")
        arp.save_seen(self.router, {"10.10.0.20": MAC}, self.now - timedelta(days=1))
        arp.save_seen(self.router, {"10.10.0.20": OTHER}, self.now)
        arp.save_seen(self.router, {"10.10.0.20": OTHER}, self.now)
        self.assertEqual(self.advice(), [("doi-mac", "10.10.0.20")])
        self.set_admin()
        self.client.post(f"/ip/arp/{ArpSeen.objects.get().pk}/da-xem")
        self.assertEqual(self.advice(), [])
        self.assertEqual(IpAddress.objects.count(), 1)

    def test_only_super_admin_sees_it(self):
        arp.save_seen(self.router, {"10.10.0.9": MAC}, self.now)
        self.assertNotContains(self.client.get("/ip"), "So với bảng ARP")
        for url in (f"/ip/arp/{self.hq.pk}/doc", f"/ip/arp/{ArpSeen.objects.get().pk}/bo-qua"):
            self.assertEqual(self.client.post(url).status_code, 403)

    def test_a_table_of_another_network_is_not_a_match(self):
        self.set_admin()
        self.router.mgmt_ip = "10.10.0.5"
        self.router.save()
        DeviceAccount.objects.create(
            device=self.router,
            purpose="read",
            username="doc",
            platform="mikrotik_routeros",
            reads_arp=True,
        )
        arp.save_seen(self.router, {"172.16.9.9": MAC}, self.now)
        self.assertContains(self.client.get("/ip"), "So với bảng ARP: chưa có số liệu")
        arp.save_seen(self.router, {"10.10.0.1": MAC}, self.now)
        self.assertContains(self.client.get("/ip"), "So với bảng ARP: khớp")

    def test_compare_now_without_a_reader(self):
        self.set_admin()
        self.assertContains(self.client.post(f"/ip/arp/{self.hq.pk}/doc"), "Chưa có thiết bị nào")

    def set_admin(self):
        self.user.is_superuser = True
        self.user.save()
