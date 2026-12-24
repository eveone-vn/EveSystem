from io import BytesIO

from django.db import IntegrityError, transaction
from python_calamine import load_workbook

from audit.models import AuditEvent
from inventory.models import Device, ImportDraft
from inventory.tests.helpers import line, upload, xlsx
from inventory.tests.test_devices import InventoryTestCase
from ipam import excel, rules
from ipam.models import IpAddress, Subnet, Vlan


class IpamTestCase(InventoryTestCase):
    def setUp(self):
        super().setUp()
        self.lan = self.subnet("10.10.0.0/24", gateway="10.10.0.1")

    def subnet(self, network, site=None, **extra):
        return Subnet.objects.create(site=site or self.hq, network=network, **extra)

    def ip(self, address, subnet=None, **extra):
        values = {"name": "Máy in"} | extra
        return IpAddress.objects.create(subnet=subnet or self.lan, address=address, **values)

    def subnet_form(self, network, **extra):
        return {"site": self.hq.pk, "network": network} | extra

    def addresses(self):
        return set(IpAddress.objects.values_list("address", flat=True))


class SubnetTests(IpamTestCase):
    def test_add_with_a_new_vlan(self):
        data = self.subnet_form("10.10.50.0/28", vlan_number=50, vlan_name="DMZ")
        page = self.client.post("/ip/dai/them", data, follow=True)
        subnet = Subnet.objects.get(network="10.10.50.0/28")
        self.assertEqual(str(subnet.vlan), "VLAN 50, DMZ")
        self.assertContains(page, "Còn 14 IP")
        self.client.post(
            "/ip/dai/them", self.subnet_form("10.10.51.0/28", vlan_number=50), follow=True
        )
        self.assertEqual(Vlan.objects.get().name, "DMZ")
        self.assertEqual(Vlan.objects.get().subnets.count(), 2)

    def test_overlap_is_refused_inside_one_site_only(self):
        for network in ("10.10.0.0/25", "10.10.0.0/16", "10.10.0.0/24"):
            page = self.client.post("/ip/dai/them", self.subnet_form(network))
            self.assertContains(page, "Chồng lên dải 10.10.0.0/24")
        data = self.subnet_form("10.10.0.0/24") | {"site": self.branch.pk}
        self.client.post("/ip/dai/them", data)
        self.assertEqual(Subnet.objects.count(), 2)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.subnet("10.10.0.128/25")

    def test_wrong_values(self):
        for extra, text in (
            ({"network": "10.20.0.5/24"}, "có phải anh cần 10.20.0.0/24"),
            ({"network": "abc"}, "Dải IP chưa đúng"),
            ({"gateway": "10.21.0.1"}, "nằm ngoài dải"),
            ({"dhcp_from": "10.20.0.9"}, "Nhập đủ hai đầu"),
            ({"dhcp_from": "10.20.0.9", "dhcp_to": "10.20.0.2"}, "phải lớn hơn"),
            ({"vlan_number": 4095}, "từ 1 tới 4094"),
            ({"vlan_name": "DMZ"}, "Nhập số VLAN"),
        ):
            with self.subTest(extra):
                page = self.client.post("/ip/dai/them", self.subnet_form("10.20.0.0/24") | extra)
                self.assertContains(page, text)

    def test_shrinking_keeps_typed_addresses(self):
        self.ip("10.10.0.200")
        url = f"/ip/dai/{self.lan.pk}/sua"
        page = self.client.post(url, {"network": "10.10.0.0/25"})
        self.assertContains(page, "Còn 1 IP nằm ngoài dải mới, ví dụ 10.10.0.200")
        self.client.post(url, {"network": "10.10.0.0/23"})
        self.lan.refresh_from_db()
        self.assertEqual(str(self.lan), "10.10.0.0/23")

    def test_delete_needs_an_empty_subnet(self):
        row = self.ip("10.10.0.9")
        self.add_device(mgmt_ip="10.10.0.2")
        url = f"/ip/dai/{self.lan.pk}/xoa"
        self.assertContains(self.client.post(url, follow=True), "còn IP đã ghi")
        self.client.post(f"/ip/{row.pk}/thu-hoi")
        self.client.post(url)
        self.assertFalse(Subnet.objects.exists())
        self.assertEqual(Device.objects.get().mgmt_ip, "10.10.0.2")


class AddressTests(IpamTestCase):
    def post(self, **data):
        return self.client.post(
            f"/ip/dai/{self.lan.pk}/them", {"state": "used"} | data, follow=True
        )

    def test_taken_address_names_the_device(self):
        self.add_device("WEB01", mgmt_ip="10.10.0.4")
        page = self.post(address="10.10.0.4", name="Máy mới")
        self.assertContains(page, "IP này đang gắn với WEB01, ghi ngày")
        self.assertEqual(IpAddress.objects.count(), 1)

    def test_wrong_addresses(self):
        for address in ("10.10.0.0", "10.10.0.255", "10.11.0.1"):
            self.assertContains(self.post(address=address, name="X"), "không gán được")
        self.assertContains(self.post(address="10.10.0.7"), "ghi IP này dùng cho việc gì")

    def test_next_free_skips_gateway_dhcp_and_used(self):
        self.lan.dhcp_from, self.lan.dhcp_to = "10.10.0.3", "10.10.0.100"
        self.lan.save()
        self.ip("10.10.0.2")
        self.assertContains(self.client.get("/ip"), "Lấy IP trống tiếp theo: 10.10.0.101")
        self.assertEqual(rules.usage(self.lan, {"10.10.0.2"})["used"], 100)

    def test_edit_and_release(self):
        row = self.ip("10.10.0.9")
        self.client.post(
            f"/ip/{row.pk}/sua", {"address": "10.10.0.10", "state": "reserved", "name": "Dự phòng"}
        )
        row.refresh_from_db()
        self.assertEqual((row.address, row.state), ("10.10.0.10", "reserved"))
        self.client.post(f"/ip/{row.pk}/thu-hoi")
        self.assertFalse(IpAddress.objects.exists())
        self.assertTrue(AuditEvent.objects.filter(action="delete", summary__contains="10.10.0.10"))

    def test_pages_need_login(self):
        self.client.post("/dang-xuat")
        for path in ("/ip", "/ip/vlan", "/ip/nhap", "/ip/dai/them"):
            self.assertEqual(self.client.get(path).status_code, 302, path)

    def test_big_and_ipv6_ranges_open(self):
        big = self.subnet("172.16.0.0/20")
        six = self.subnet("fd00:1::/64")
        self.ip("fd00:1::5", six)
        page = self.client.get(f"/ip?dai={big.pk}&khoi=3")
        self.assertContains(page, "172.16.3.0, còn trống")
        self.assertContains(page, "Còn 4094 IP")
        page = self.client.get(f"/ip?dai={big.pk}&khoi=999")
        self.assertEqual(page.context["block"], 15)
        self.assertContains(self.client.get(f"/ip?dai={six.pk}"), "fd00:1::5")

    def test_search_box_finds_typed_addresses(self):
        self.ip("10.10.0.77", name="Máy chấm công")
        for text in ("cham cong", "10.0.77"):
            self.assertContains(self.client.get("/tim", {"tim": text}), "Máy chấm công")


class DeviceSyncTests(IpamTestCase):
    def test_management_ip_follows_the_device(self):
        device = self.add_device(mgmt_ip="10.10.0.2")
        row = IpAddress.objects.get()
        self.assertEqual((row.device, row.is_mgmt), (device, True))
        device.mgmt_ip = "10.10.0.3"
        device.save()
        self.assertEqual(self.addresses(), {"10.10.0.3"})
        device.site = self.branch
        device.save()
        self.assertEqual(self.addresses(), set())
        device.site = self.hq
        device.save()
        device.is_active = False
        device.save()
        self.assertEqual(self.addresses(), set())

    def test_new_subnet_adopts_devices_already_there(self):
        self.add_device("A", mgmt_ip="10.30.0.2")
        self.add_device("B", mgmt_ip="10.30.0.2")
        self.add_device("C", mgmt_ip="10.31.0.2")
        self.client.post("/ip/dai/them", self.subnet_form("10.30.0.0/24"))
        self.assertEqual(self.addresses(), {"10.30.0.2"})
        page = self.client.get("/ip")
        self.assertContains(page, "ghi IP quản trị 10.30.0.2, trùng với")
        # Thiết bị đang giữ IP được sửa thì thiết bị còn lại nhận IP đó.
        first = Device.objects.get(name="A")
        first.mgmt_ip = "10.30.0.3"
        first.save()
        self.assertEqual(IpAddress.objects.get(address="10.30.0.2").device.name, "B")
        self.assertNotContains(self.client.get("/ip"), "trùng với")

    def test_device_form_refuses_an_address_in_use(self):
        self.add_device("WEB01", mgmt_ip="10.10.0.4")
        page = self.client.post("/thiet-bi/them", self.form(mgmt_ip="10.10.0.4"))
        self.assertContains(page, "IP này đang gắn với WEB01")
        data = self.form(mgmt_ip="10.10.0.4", site=self.branch.pk)
        self.client.post("/thiet-bi/them", data)
        self.assertTrue(Device.objects.filter(name="SW-KHO").exists())

    def test_device_takes_over_a_typed_address_without_device(self):
        self.ip("10.10.0.9", name="Camera cổng", state="reserved")
        device = self.add_device("CAM-1", mgmt_ip="10.10.0.9")
        row = IpAddress.objects.get()
        self.assertEqual((row.device, row.name, row.state), (device, "Camera cổng", "used"))

    def test_management_row_is_edited_on_the_device_page(self):
        device = self.add_device(mgmt_ip="10.10.0.2")
        row = IpAddress.objects.get()
        page = self.client.get(f"/ip/{row.pk}/sua")
        self.assertRedirects(page, f"/thiet-bi/{device.pk}/sua")
        self.assertEqual(self.client.post(f"/ip/{row.pk}/thu-hoi").status_code, 404)

    def test_two_lines_of_a_device_file_cannot_share_an_address(self):
        rows = [
            line("A", **{"IP quản trị": "10.10.0.8"}),
            line("B", **{"IP quản trị": "10.10.0.8"}),
        ]
        self.client.post("/thiet-bi/nhap", {"file": upload(xlsx(rows))})
        page = self.client.get(f"/thiet-bi/nhap/{ImportDraft.objects.get().pk}")
        self.assertContains(page, "Trùng IP với dòng 2")


class VlanTests(IpamTestCase):
    def test_add_refuse_same_number_and_delete(self):
        data = {"site": self.hq.pk, "number": 10, "name": "Văn phòng"}
        self.client.post("/ip/vlan/them", data)
        self.assertContains(self.client.post("/ip/vlan/them", data), "đã có VLAN 10, Văn phòng")
        vlan = Vlan.objects.get()
        self.lan.vlan = vlan
        self.lan.save()
        page = self.client.post(f"/ip/vlan/{vlan.pk}/xoa", follow=True)
        self.assertContains(page, "còn dải IP")
        self.lan.vlan = None
        self.lan.save()
        self.client.post(f"/ip/vlan/{vlan.pk}/xoa")
        self.assertFalse(Vlan.objects.exists())


class ExcelTests(IpamTestCase):
    HEADERS = [title for _, title, _, _ in excel.COLUMNS]

    def row(self, address, **extra):
        return {"Địa điểm": "Trụ sở", "Địa chỉ IP": address, "Dùng cho": "Máy in"} | extra

    def send(self, *rows):
        file = upload(xlsx(rows, self.HEADERS))
        page = self.client.post("/ip/nhap", {"file": file})
        self.assertEqual(page.status_code, 302)
        return page.url

    def test_import_new_and_report_bad_lines(self):
        self.add_device("WEB01", mgmt_ip="10.10.0.4")
        url = self.send(
            self.row("10.10.0.20", **{"Trạng thái": "Giữ chỗ"}),
            self.row("10.10.0.21", **{"Thiết bị": "web01", "Dùng cho": ""}),
            self.row("10.10.0.4"),
            self.row("10.99.0.4"),
            self.row("10.10.0.20"),
            self.row("10.10.0.300"),
            self.row("10.10.0.22", **{"Thiết bị": "KHONG-CO"}),
            self.row("10.10.0.23", **{"Địa điểm": "Kho lạ"}),
        )
        page = self.client.get(url)
        self.assertContains(page, "2 dòng đúng")
        for text in (
            "IP đang gắn với WEB01",
            "chưa khai báo dải IP",
            "Trùng IP với dòng 2",
            "Không phải địa chỉ IP",
            "không có thiết bị đang dùng",
            "Chưa có địa điểm này",
        ):
            self.assertContains(page, text)
        self.assertEqual(self.client.get(f"{url}/loi.xlsx").status_code, 200)
        self.client.post(f"{url}/luu")
        self.assertEqual(self.addresses(), {"10.10.0.4", "10.10.0.20", "10.10.0.21"})
        self.assertEqual(IpAddress.objects.get(address="10.10.0.21").device.name, "WEB01")

    def test_exported_file_can_be_imported_again(self):
        self.ip("10.10.0.20", name="=1+1", note="Tầng 2")
        response = self.client.post("/ip/xuat.xlsx")
        content = b"".join(response.streaming_content)
        book = load_workbook(BytesIO(content))
        self.assertEqual(book.sheet_names, ["Địa chỉ IP", "Dải IP"])
        self.assertTrue(AuditEvent.objects.filter(action="export").exists())
        url = self.client.post("/ip/nhap", {"file": upload(content)}).url
        self.assertContains(self.client.get(url), "0 dòng đúng")
        self.assertContains(self.client.get(f"{url}?cap-nhat=1"), "cập nhật 1")
        self.client.post(f"{url}/luu", {"cap-nhat": "1"})
        self.assertEqual(IpAddress.objects.get().name, "=1+1")

    def test_ip_draft_is_not_opened_as_a_device_draft(self):
        self.send(self.row("10.10.0.20"))
        pk = ImportDraft.objects.get().pk
        self.assertRedirects(self.client.get(f"/thiet-bi/nhap/{pk}"), "/thiet-bi/nhap")
        self.client.post(f"/thiet-bi/nhap/{pk}/luu")
        self.assertFalse(IpAddress.objects.exists())
