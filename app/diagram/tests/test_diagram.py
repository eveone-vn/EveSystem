import json
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.db import IntegrityError, transaction
from django.utils import timezone

from diagram import checks, graphs, layout, lldp
from diagram.models import (
    BackupCopy,
    InternetLine,
    Link,
    LldpRead,
    Neighbour,
    OpenPolicy,
    ServerRole,
    Spot,
    Zone,
    ZoneRule,
    port_key,
)
from inventory.models import Device, Rack
from inventory.tests.test_devices import InventoryTestCase
from ipam.models import Vlan
from monitor.models import Monitor, SnmpAccount
from monitor.tests.helpers import FakePrometheus
from monitor.trial import NotReady
from vault.tests.fake import FakeVault
from work.tests.helpers import jpeg, upload


class DiagramTestCase(InventoryTestCase):
    def setUp(self):
        super().setUp()
        self.prometheus = FakePrometheus(self)
        self.fw = self.add_device()
        self.sw = self.add_device("SW-01", kind="switch")

    def link(self, a, b, a_port="", b_port="", **extra):
        return Link.objects.create(a=a, b=b, a_port=a_port, b_port=b_port, **extra)

    def titles(self, site=None):
        return [item.title for item in checks.network(graphs.network(site or self.hq))]


class LinkTests(DiagramTestCase):
    def test_add_edit_delete(self):
        self.assertContains(self.client.get("/so-do"), "Chưa khai đường nối nào")
        form = {"a": self.fw.pk, "a_port": " lan1 ", "b": self.sw.pk, "b_port": "Gi1/0/24"}
        page = self.client.post("/so-do/duong-noi/them", form | {"kind": "copper"}, follow=True)
        self.assertContains(page, "FW-TRUSO cổng lan1 với SW-01 cổng Gi1/0/24")
        link = Link.objects.get()
        self.assertEqual(link.source, "manual")
        page = self.client.post(
            f"/so-do/duong-noi/{link.pk}", form | {"kind": "fiber"}, follow=True
        )
        self.assertContains(page, "Cáp quang")
        self.client.post(f"/so-do/duong-noi/{link.pk}/xoa")
        self.assertFalse(Link.objects.exists())

    def test_two_ends_must_differ(self):
        form = {"a": self.fw.pk, "b": self.fw.pk, "kind": "copper"}
        page = self.client.post("/so-do/duong-noi/them", form)
        self.assertContains(page, "Hai đầu phải là hai thiết bị khác nhau")
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.link(self.fw, self.fw)

    def test_module_virtual_machine_and_stopped_device_have_no_link(self):
        module = self.add_device("SFP-01", kind="module", parent=self.sw)
        machine = self.add_device("DC01", kind="vm")
        old = self.add_device("SW-CU", kind="switch", is_active=False)
        for device in (module, machine, old):
            form = {"a": self.fw.pk, "b": device.pk, "kind": "copper"}
            page = self.client.post("/so-do/duong-noi/them", form)
            self.assertContains(page, "Mục này không chọn được")

    def test_moving_a_device_asks_to_confirm_its_links(self):
        link = self.link(self.fw, self.sw, "lan1", "Gi1/0/24")
        self.sw.site = self.branch
        self.sw.save()
        link.refresh_from_db()
        self.assertTrue(link.needs_check)
        # Cả hai địa điểm đều thấy sợi dây này.
        for site in (self.hq, self.branch):
            page = self.client.get("/so-do", {"dia-diem": site.pk})
            self.assertContains(page, "Cần xác nhận lại")
            self.assertIn("Đường nối cần xác nhận lại", self.titles(site))
        self.client.post(f"/so-do/duong-noi/{link.pk}/dung")
        link.refresh_from_db()
        self.assertFalse(link.needs_check)

    def test_retired_device_leaves_the_diagram_and_comes_back_unconfirmed(self):
        link = self.link(self.fw, self.sw)
        self.sw.is_active = False
        self.sw.save()
        self.assertEqual(graphs.network(self.hq).links, [])
        self.sw.is_active = True
        self.sw.save()
        link.refresh_from_db()
        self.assertTrue(link.needs_check)

    def test_other_changes_keep_the_link_confirmed(self):
        link = self.link(self.fw, self.sw)
        self.sw.note = "Đổi quạt"
        self.sw.save()
        link.refresh_from_db()
        self.assertFalse(link.needs_check)


class NetworkCheckTests(DiagramTestCase):
    def test_port_names_are_compared_in_short_form(self):
        self.assertEqual(port_key("GigabitEthernet1/0/5"), port_key("Gi 1/0/5"))
        self.assertEqual(port_key("TenGigabitEthernet1/1/1"), port_key("te1/1/1"))
        self.assertNotEqual(port_key("Gi1/0/5"), port_key("Gi1/0/50"))

    def test_same_port_twice(self):
        one, two = self.add_device("PC-1", kind="other"), self.add_device("PC-2", kind="other")
        self.link(self.sw, one, "Gi1/0/5")
        self.link(two, self.sw, "", "GigabitEthernet1/0/5")
        self.assertIn("SW-01 cổng Gi1/0/5 khai 2 lần", self.titles())

    def test_vpns_may_share_one_port(self):
        far = [self.add_device(f"RT-{i}", kind="router", site=self.branch) for i in range(2)]
        for device in far:
            self.link(self.fw, device, "wan1", kind="vpn")
        self.assertFalse([title for title in self.titles() if "khai 2 lần" in title])

    def test_single_point_of_failure(self):
        InternetLine.objects.create(device=self.fw, name="FTTH", port="wan1")
        self.link(self.fw, self.sw, "lan1", "24")
        ends = [self.add_device(f"PC-{i}", kind="other") for i in range(4)]
        for number, device in enumerate(ends):
            self.link(self.sw, device, str(number))
        self.assertIn("Mọi thiết bị đi qua một mình SW-01", self.titles())
        # Thêm một switch, mỗi máy cắm cả hai thì không còn điểm chết.
        spare = self.add_device("SW-02", kind="switch")
        self.link(self.fw, spare, "lan2", "24")
        for number, device in enumerate(ends):
            self.link(spare, device, str(number))
        self.assertFalse([title for title in self.titles() if "một mình" in title])

    def test_unlinked_and_missing_gateway(self):
        titles = self.titles()
        self.assertIn("2 thiết bị chưa có đường nối", titles)
        self.assertIn("Chưa biết thiết bị nào ra Internet", titles)
        self.link(self.fw, self.sw)
        InternetLine.objects.create(device=self.fw, name="FTTH")
        titles = self.titles()
        self.assertEqual(titles, ["Chỉ có một đường Internet"])

    def test_long_chain_does_not_break(self):
        """Tìm điểm chết không gọi đệ quy, 1.500 thiết bị nối đuôi nhau vẫn chạy."""
        near = {n: {n - 1, n + 1} & set(range(1500)) for n in range(1500)}
        lost = checks._cuts(near, 0)
        self.assertEqual(lost[1], 1498)
        nodes = [{"id": str(n), "w": 200, "h": 88} for n in range(1500)]
        edges = [{"a": str(n), "b": str(n + 1)} for n in range(1499)]
        self.assertEqual(len(layout.tree(nodes, edges, ["0"])), 1500)


class LayoutTests(DiagramTestCase):
    def test_cards_never_overlap(self):
        self.link(self.fw, self.sw)
        for number in range(40):
            self.link(self.sw, self.add_device(f"PC-{number:02d}", kind="other"))
        for number in range(9):
            self.add_device(f"ROI-{number}", kind="other")
        nodes = graphs.network(self.hq).graph.nodes
        self.assertEqual(len(nodes), 51)
        for index, one in enumerate(nodes):
            for two in nodes[index + 1 :]:
                apart = abs(one["x"] - two["x"]) >= 200 or abs(one["y"] - two["y"]) >= 88
                self.assertTrue(apart, (one["title"], two["title"]))

    def save(self, key, rows):
        return self.client.post("/so-do/bo-cuc", {"so-do": key, "cho": json.dumps(rows)})

    def test_moved_cards_stay_after_reload(self):
        key = f"mang-{self.hq.pk}"
        rows = [
            {"id": f"d{self.fw.pk}", "x": 500.4, "y": -20},
            {"id": f"d{self.sw.pk}", "x": 1, "y": 2},
        ]
        self.assertEqual(self.save(key, rows).status_code, 200)
        spots = {n["id"]: (n["x"], n["y"]) for n in graphs.network(self.hq).graph.nodes}
        self.assertEqual(spots[f"d{self.fw.pk}"], (500, -20))
        # Thiết bị thêm sau có chỗ riêng, không đè lên ô cũ.
        new = self.add_device("SW-MOI", kind="switch")
        spots = {n["id"]: (n["x"], n["y"]) for n in graphs.network(self.hq).graph.nodes}
        self.assertEqual(spots[f"d{self.sw.pk}"], (1, 2))
        self.assertGreater(spots[f"d{new.pk}"][1], 88)
        self.save(key, [])
        self.assertFalse(Spot.objects.exists())

    def test_strange_input_is_refused(self):
        self.assertEqual(self.save("mang-999999", []).status_code, 404)
        self.assertEqual(self.save("la-1", []).status_code, 404)
        key = f"mang-{self.hq.pk}"
        for body in ("", "{", "[1]", '[{"id": "a"}]', '[{"id":"a","x":NaN,"y":1}]', "null"):
            answer = self.client.post("/so-do/bo-cuc", {"so-do": key, "cho": body})
            self.assertEqual(answer.status_code, 400, body)
        self.save(key, [{"id": "x" * 99, "x": 1e12, "y": 0}])
        self.assertEqual(Spot.objects.get().x, 100_000)


class StateTests(DiagramTestCase):
    def watch(self, device, address, **extra):
        device.mgmt_ip = address
        device.save()
        return Monitor.objects.create(device=device, method="ping", **extra)

    def test_state_comes_from_monitoring(self):
        self.watch(self.fw, "10.10.0.1", is_gateway=True)
        self.watch(self.sw, "10.10.0.2")
        self.prometheus.rows["probe_success"] = [
            ({"device": self.fw.pk}, 1),
            ({"device": self.sw.pk}, 0),
        ]
        self.link(self.fw, self.sw, "lan1")
        net = graphs.network(self.hq)
        states = {node["title"]: node["state"] for node in net.graph.nodes}
        self.assertEqual(states, {"FW-TRUSO": "Đang tốt", "SW-01": "Mất kết nối"})
        self.assertEqual(net.graph.edges[0]["level"], "danger")
        self.assertEqual(net.gateway, self.fw)

    def test_page_opens_when_monitoring_is_down(self):
        self.watch(self.fw, "10.10.0.1")
        self.prometheus.is_down = True
        for path in ("", "/lien-dia-diem", "/may-chu", "/tu-rack"):
            page = self.client.get(f"/so-do{path}")
            self.assertEqual(page.status_code, 200, path)
        self.assertContains(self.client.get("/so-do"), "Chưa đọc được số liệu giám sát")

    def test_sites_with_latency_and_broken_vpn(self):
        far = self.add_device("RT-CN1", kind="router", site=self.branch)
        self.watch(far, "10.20.0.1", is_gateway=True)
        self.prometheus.rows["eve:latency:ms"] = [({"device": far.pk}, 148)]
        self.assertIn("Địa điểm chưa có", self._site_findings()[0])
        self.link(self.fw, far, "VPN-CN1", kind="vpn")
        self.prometheus.rows["eve:vpn:up"] = [({"device": self.fw.pk, "name": "vpn-cn1"}, 0)]
        graph, *_ = graphs.sites()
        branch = next(node for node in graph.nodes if node["title"] == "Chi nhánh 1")
        self.assertEqual((branch["state"], branch["level"]), ("Độ trễ 148 ms, chậm", "warning"))
        self.assertEqual(graph.edges[0]["label"], "VPN, đang đứt")
        self.assertEqual(self._site_findings(), [])

    def _site_findings(self):
        _, rows, pairs, _ = graphs.sites()
        return [item.title for item in checks.sites(rows, pairs)]


ANSWER = Path(__file__).with_name("lldp.txt").read_text()


class LldpTests(DiagramTestCase):
    def setUp(self):
        super().setUp()
        FakeVault(self)
        self.account = SnmpAccount(name="CHI-DOC", version="2")
        self.account.set_secret("community", "thu-nghiem")
        self.account.save()
        self.sw.mgmt_ip = "10.10.0.2"
        self.sw.save()
        Monitor.objects.create(device=self.sw, method="snmp2", account=self.account)

    def read(self, body=ANSWER, status=200):
        with mock.patch.object(lldp, "fetch", return_value=(status, body)):
            return self.client.post(f"/so-do/lldp?dia-diem={self.hq.pk}", follow=True)

    def test_reading_the_exporter_answer(self):
        first, second = lldp.parse(ANSWER)
        self.assertEqual(
            (first.port, first.name, first.other_port, first.address),
            ("Gi1/0/1", "fw-truso.cty.lan", "lan1", "10.10.0.1"),
        )
        self.assertEqual((second.name, second.other_port), ('PHONE "A"', "SW port"))
        self.assertEqual(lldp.parse("rác { không phải số liệu"), [])

    def test_hint_becomes_a_link_only_after_confirming(self):
        page = self.read()
        self.assertContains(page, "SW-01 cổng Gi1/0/1 với FW-TRUSO cổng lan1")
        self.assertContains(page, "LLDP thấy nhưng danh mục chưa có: 1")
        self.assertFalse(Link.objects.exists())
        row = Neighbour.objects.get(port="Gi1/0/1")
        self.client.post(f"/so-do/lldp/{row.pk}/dung")
        link = Link.objects.get()
        self.assertEqual((link.a, link.b, link.source), (self.sw, self.fw, "lldp"))
        self.assertNotContains(self.read(), "LLDP gợi ý")
        # Bấm hai lần không sinh thêm dây.
        self.client.post(f"/so-do/lldp/{row.pk}/dung")
        self.assertEqual(Link.objects.count(), 1)

    def test_hint_that_differs_from_the_declared_link(self):
        other = self.add_device("PC-1", kind="other")
        link = self.link(self.sw, other, "GigabitEthernet1/0/1")
        page = self.read()
        self.assertContains(page, "Đang khai khác")
        self.client.post(f"/so-do/lldp/{Neighbour.objects.get(port='Gi1/0/1').pk}/dung")
        link.refresh_from_db()
        self.assertEqual({link.a, link.b}, {self.sw, self.fw})

    def test_declared_link_is_not_suggested_again(self):
        self.link(self.fw, self.sw, "lan1", "gi1/0/1")
        self.assertNotContains(self.read(), "LLDP gợi ý")

    def test_ignored_hint_stays_ignored(self):
        self.read()
        self.client.post(f"/so-do/lldp/{Neighbour.objects.get(port='Gi1/0/1').pk}/bo-qua")
        self.assertNotContains(self.read(), "LLDP gợi ý")

    def test_unplugged_cable_removes_the_hint(self):
        self.read()
        self.read("")
        self.assertFalse(Neighbour.objects.exists())

    def test_broken_device_keeps_old_hints(self):
        self.read()
        self.assertContains(self.read("timeout", 500), "1 thiết bị không trả lời")
        self.assertEqual(Neighbour.objects.count(), 2)

    def test_exporter_down(self):
        with mock.patch.object(lldp, "fetch", side_effect=NotReady):
            page = self.client.post(f"/so-do/lldp?dia-diem={self.hq.pk}", follow=True)
        self.assertContains(page, "Phần đọc SNMP của EveSystem chưa chạy")

    def test_background_read_once_a_day(self):
        now = timezone.now()
        with mock.patch.object(lldp, "fetch", return_value=(200, ANSWER)):
            self.assertTrue(lldp.refresh_next(now))
            self.assertIsNone(lldp.refresh_next(now + timedelta(hours=23)))
            self.assertTrue(lldp.refresh_next(now + timedelta(hours=25)))
        self.assertEqual(LldpRead.objects.get().problem, "")


class ServerTests(DiagramTestCase):
    def setUp(self):
        super().setUp()
        self.host = self.add_device("ESXI-01", kind="server")
        self.nas = self.add_device("NAS-01", kind="storage")
        self.vm = self.add_device("DC01", kind="vm")

    def findings(self):
        _, hosts, stores, machines, _ = graphs.servers(self.hq)
        return [item.title for item in checks.servers(hosts, stores, machines)]

    def test_virtual_machine_host_and_backup(self):
        page = self.client.get("/so-do/may-chu")
        self.assertContains(page, "Chưa chọn máy chủ")
        form = {"role": "AD DS, DNS", "host": self.host.pk, "backup_to": self.nas.pk}
        page = self.client.post(f"/so-do/may-chu/{self.vm.pk}", form, follow=True)
        self.assertContains(page, "AD DS, DNS")
        self.assertContains(page, "Giữ backup của 1 máy")
        self.assertEqual(self.findings(), ["NAS-01 thiếu bản sao thứ ba"])
        copy = {"nas": self.nas.pk, "name": "Ổ USB"}
        self.client.post("/so-do/ban-sao/them", copy)
        self.assertEqual(self.findings(), ["NAS-01 chưa có bản sao ở nơi khác"])
        row = BackupCopy.objects.get()
        self.client.post(f"/so-do/ban-sao/{row.pk}", copy | {"is_offsite": "on"})
        self.assertEqual(self.findings(), [])

    def test_virtual_machines_follow_their_host(self):
        ServerRole.objects.create(device=self.vm, host=self.host)
        self.host.site = self.branch
        self.host.save()
        self.vm.refresh_from_db()
        self.assertEqual(self.vm.site, self.branch)
        self.assertEqual(ServerRole.objects.get(device=self.vm).host, self.host)

    def test_virtual_machine_moved_alone_loses_its_host(self):
        role = ServerRole.objects.create(device=self.vm, host=self.host)
        self.vm.site = self.branch
        self.vm.save()
        role.refresh_from_db()
        self.assertIsNone(role.host)

    def test_virtual_machine_is_not_in_a_rack(self):
        rack = Rack.objects.create(site=self.hq, name="RACK-01")
        page = self.client.post(
            f"/thiet-bi/{self.vm.pk}/sua", self.form(name="DC01", kind="vm", rack=rack.pk)
        )
        self.assertContains(page, "Máy ảo không nằm trong tủ")


class ZoneTests(DiagramTestCase):
    def zone(self, name, trust):
        return Zone.objects.create(site=self.hq, name=name, trust=trust)

    def test_zones_rules_and_policies(self):
        vlan = Vlan.objects.create(site=self.hq, number=50)
        path = f"/so-do/vung/them?dia-diem={self.hq.pk}"
        self.client.post(path, {"name": "DMZ", "trust": "public", "vlans": [vlan.pk]})
        dmz, core = Zone.objects.get(), self.zone("Máy chủ", "core")
        rule = {"source": dmz.pk, "target": core.pk, "is_allowed": "0"}
        path = f"/so-do/quy-dinh/them?dia-diem={self.hq.pk}"
        self.client.post(path, rule)
        self.assertFalse(ZoneRule.objects.get().is_allowed)
        self.assertContains(self.client.post(path, rule), "Chiều này đã có quy định")
        policy = {"name": "DMZ-to-NAS", "source": dmz.pk, "target": core.pk, "services": "445"}
        page = self.client.post(f"/so-do/policy/them?dia-diem={self.hq.pk}", policy, follow=True)
        self.assertContains(page, "chưa khớp quy định")
        self.assertContains(page, "VLAN 50")
        row = OpenPolicy.objects.get()
        page = self.client.post(
            f"/so-do/policy/{row.pk}", policy | {"reason": "Backup đêm"}, follow=True
        )
        self.assertNotContains(page, "chưa khớp quy định")

    def test_zone_of_another_site_is_refused(self):
        self.zone("DMZ", "public")
        core = self.zone("LAN", "user")
        far = Zone.objects.create(site=self.branch, name="LAN", trust="user")
        rule = {"source": core.pk, "target": far.pk, "is_allowed": "1"}
        page = self.client.post(f"/so-do/quy-dinh/them?dia-diem={self.hq.pk}", rule)
        self.assertContains(page, "Mục này không chọn được")


class RackAndExportTests(DiagramTestCase):
    def test_rack_front_view(self):
        rack = Rack.objects.create(site=self.hq, name="RACK-01", units=10)
        Device.objects.filter(pk=self.sw.pk).update(rack=rack, rack_unit=9)
        Device.objects.filter(pk=self.fw.pk).update(rack=rack, rack_unit=4, rack_height=2)
        page = self.client.get("/so-do/tu-rack")
        # Người điều khiển bằng giọng nói đọc đúng chữ nhìn thấy trên hình.
        for box in page.context["boxes"]:
            self.assertContains(page, f'aria-label="{box["device"].name}, ')
        self.assertContains(page, "3/10 U")
        self.assertContains(page, "U10, U6 tới U8, U1 tới U3")
        self.assertContains(page, "<dt>Trống liền nhau</dt><dd>3 U</dd>")
        # Số đo trong SVG phải dùng dấu chấm, dấu phẩy thì trình duyệt không hiểu.
        self.assertNotRegex(page.content.decode(), r' (?:x|y|width|height)="\d+,\d')

    def test_pdf(self):
        self.link(self.fw, self.sw, "lan1", "Gi1/0/24")
        key = f"mang-{self.hq.pk}"
        page = self.client.post("/so-do/xuat.pdf", {"so-do": key, "anh": upload(jpeg())})
        body = b"".join(page.streaming_content)
        self.assertTrue(body.startswith(b"%PDF"))
        self.assertGreater(len(body), 5000)
        for form in ({"so-do": key}, {"so-do": "la", "anh": upload(jpeg())}):
            self.assertEqual(self.client.post("/so-do/xuat.pdf", form).status_code, 400)
        fake = {"so-do": key, "anh": upload(b"<svg></svg>")}
        self.assertEqual(self.client.post("/so-do/xuat.pdf", fake).status_code, 400)

    def test_every_page_needs_login(self):
        self.client.post("/dang-xuat")
        for path in ("", "/lien-dia-diem", "/may-chu", "/vung", "/tu-rack", "/duong-noi/them"):
            self.assertEqual(self.client.get(f"/so-do{path}").status_code, 302, path)

    def test_names_cannot_break_out_of_the_page(self):
        self.add_device("</script><b>x", kind="switch")
        page = self.client.get("/so-do")
        self.assertNotContains(page, "</script><b>x")
