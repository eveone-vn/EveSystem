from django.db import IntegrityError, connection, transaction
from django.test.utils import CaptureQueriesContext

from inventory import excel
from inventory.models import Device, ModuleMove, Rack

from .helpers import line, upload, xlsx
from .test_devices import InventoryTestCase


class RackTestCase(InventoryTestCase):
    def setUp(self):
        super().setUp()
        self.rack = Rack.objects.create(site=self.hq, name="RACK-01", room="Phòng máy", units=24)

    def in_rack(self, name, unit, height=1, **extra):
        return self.add_device(name, rack=self.rack, rack_unit=unit, rack_height=height, **extra)


class RackTests(RackTestCase):
    def test_add_rack_and_refuse_same_name_in_one_site(self):
        self.client.post("/tu-rack/them", {"name": "RACK-02", "site": self.hq.pk, "units": 42})
        self.assertTrue(Rack.objects.filter(name="RACK-02").exists())
        data = {"name": "rack-01", "site": self.hq.pk, "units": 42}
        self.assertContains(self.client.post("/tu-rack/them", data), "đã có tủ cùng tên")
        self.client.post("/tu-rack/them", data | {"site": self.branch.pk})
        self.assertEqual(Rack.objects.filter(name__iexact="rack-01").count(), 2)

    def test_list_counts_only_devices_in_use(self):
        self.in_rack("SRV-1", 18, 2)
        self.in_rack("SW-1", 23)
        self.in_rack("SW-CU", 5, is_active=False)
        page = self.client.get("/tu-rack")
        self.assertContains(page, "3 trên 24U")
        self.assertContains(page, "2 thiết bị")
        page = self.client.get(f"/thiet-bi?tu-rack={self.rack.pk}")
        self.assertEqual([d.name for d in page.context["page"]], ["SW-1", "SRV-1"])

    def test_rack_with_devices_cannot_shrink_move_or_be_deleted(self):
        self.in_rack("SRV-1", 18, 2)
        url = f"/tu-rack/{self.rack.pk}/sua"
        page = self.client.post(url, {"name": "RACK-01", "site": self.branch.pk, "units": 18})
        self.assertContains(page, "SRV-1 đang nằm ở U18 tới U19")
        self.client.post(url, {"name": "RACK-01", "site": self.branch.pk, "units": 19})
        self.rack.refresh_from_db()
        self.assertEqual((self.rack.units, self.rack.site), (19, self.hq))
        page = self.client.post(f"/tu-rack/{self.rack.pk}/xoa", follow=True)
        self.assertContains(page, "còn thiết bị")
        self.assertTrue(Rack.objects.filter(pk=self.rack.pk).exists())


class PositionTests(RackTestCase):
    def post(self, **extra):
        return self.client.post("/thiet-bi/them", self.form(rack=self.rack.pk, **extra))

    def test_rack_is_locked_before_saving(self):
        # Không khoá tủ thì hai người lưu cùng lúc vào một chỗ sẽ khoá chéo nhau.
        with CaptureQueriesContext(connection) as queries:
            self.post(rack_unit=18)
        steps = [q["sql"] for q in queries if "FOR UPDATE" in q["sql"] or "INSERT" in q["sql"]]
        self.assertIn('FROM "inventory_rack"', steps[0])
        self.assertIn('INSERT INTO "inventory_device"', steps[1])

    def test_position_is_shown(self):
        self.post(rack_unit=18, rack_height=2, holder="Phòng IT")
        device = Device.objects.get(name="SW-KHO")
        page = self.client.get(device.get_absolute_url())
        self.assertContains(page, "Phòng máy, tủ RACK-01, U18 tới U19")
        self.assertContains(page, "Phòng IT")

    def test_taken_unit_names_the_other_device(self):
        self.in_rack("SRV-1", 18, 2)
        for unit, height in ((19, 1), (17, 2), (18, 2), (10, 12)):
            page = self.post(rack_unit=unit, rack_height=height)
            self.assertContains(page, "SRV-1 đang nằm ở U18 tới U19")
        self.post(rack_unit=20)
        self.assertTrue(Device.objects.filter(name="SW-KHO", rack_unit=20).exists())

    def test_wrong_positions(self):
        self.assertContains(self.post(rack_unit=24, rack_height=2), "chỉ có 24U")
        self.assertContains(self.post(rack_unit=1, site=self.branch.pk), "Tủ này ở Trụ sở")
        page = self.client.post("/thiet-bi/them", self.form(rack_unit=3))
        self.assertContains(page, "Chọn tủ rack hoặc bỏ trống vị trí U")
        self.assertFalse(Device.objects.exists())

    def test_database_refuses_two_devices_in_one_unit(self):
        self.in_rack("SRV-1", 18, 2)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.in_rack("SRV-2", 19)
        self.in_rack("SRV-3", 19, is_active=False)

    def test_device_without_unit_can_share_the_rack(self):
        self.in_rack("PDU-1", None)
        self.in_rack("PDU-2", None)

    def test_device_back_in_use_loses_a_taken_place(self):
        old = self.in_rack("SRV-CU", 18, is_active=False)
        self.in_rack("SRV-MOI", 18)
        url = f"/thiet-bi/{old.pk}/trang-thai"
        page = self.client.post(url, {"dang-dung": "1"}, follow=True)
        self.assertContains(page, "đã có SRV-MOI")
        old.refresh_from_db()
        self.assertEqual((old.is_active, old.rack, old.rack_unit), (True, self.rack, None))


class AssetCodeTests(RackTestCase):
    def test_code_is_made_and_kept(self):
        device = self.add_device()
        self.assertEqual(device.asset_code, f"TB-{device.pk:04d}")
        device.save()
        url = f"/thiet-bi/{device.pk}/sua"
        self.client.post(url, self.form(name=device.name, asset_code=""))
        device.refresh_from_db()
        self.assertEqual(device.asset_code, f"TB-{device.pk:04d}")

    def test_own_code_must_be_free(self):
        self.add_device(asset_code="IT-001")
        page = self.client.post("/thiet-bi/them", self.form(asset_code="it-001"))
        self.assertContains(page, "Mã này đang dùng cho FW-TRUSO")

    def test_made_code_avoids_one_typed_by_hand(self):
        first = self.add_device("A")
        self.add_device("B", asset_code=f"TB-{first.pk + 2:04d}")
        third = self.add_device("C")
        self.assertEqual(third.asset_code, f"TB-{third.pk:04d}-2")


class ModuleTests(RackTestCase):
    def setUp(self):
        super().setUp()
        self.router = self.in_rack("RT-KHO", 10)
        self.module = self.add_device("SFP-01", kind="module", place="Ngăn kéo")

    def attach(self, device, **data):
        return self.client.post(f"/thiet-bi/{device.pk}/module", data)

    def test_module_follows_its_device_to_another_site(self):
        self.attach(self.router, module=self.module.pk, note="Cổng 1")
        self.client.post(
            f"/thiet-bi/{self.router.pk}/sua",
            self.form(name="RT-KHO", kind="router", site=self.branch.pk),
        )
        self.module.refresh_from_db()
        self.assertEqual((self.module.parent, self.module.site), (self.router, self.branch))
        self.assertEqual(self.module.place, "")
        self.assertContains(self.client.get(self.router.get_absolute_url()), "SFP-01")

    def test_moves_are_kept(self):
        other = self.add_device("SW-CN1", kind="switch", site=self.branch)
        self.attach(self.router, module=self.module.pk)
        self.attach(self.module, parent=other.pk, note="Thay SFP hỏng")
        self.client.post(f"/thiet-bi/{self.module.pk}/module/thao")
        self.assertEqual(
            [move.text for move in ModuleMove.objects.all()],
            ["Tháo khỏi SW-CN1", "Chuyển từ RT-KHO sang SW-CN1", "Gắn vào RT-KHO"],
        )
        self.module.refresh_from_db()
        self.assertEqual((self.module.parent, self.module.site), (None, self.branch))
        page = self.client.get(self.module.get_absolute_url())
        self.assertContains(page, "Thay SFP hỏng")

    def test_new_module_from_the_device_page(self):
        url = f"/thiet-bi/them?gan-vao={self.router.pk}"
        self.assertNotContains(self.client.get(url), 'name="site"')
        page = self.client.post(url, {"name": "PSU-01", "kind": "module"})
        self.assertRedirects(page, self.router.get_absolute_url())
        module = Device.objects.get(name="PSU-01")
        self.assertEqual((module.parent, module.site), (self.router, self.hq))
        self.assertEqual(module.moves.count(), 1)

    def test_only_one_level(self):
        self.attach(self.router, module=self.module.pk)
        other = self.add_device("SFP-02", kind="module")
        self.assertContains(self.attach(other, module=self.router.pk), "không chọn được")
        self.assertContains(self.attach(self.module, parent=self.module.pk), "không chọn được")
        self.assertEqual(
            self.client.get(f"/thiet-bi/them?gan-vao={self.module.pk}").status_code, 404
        )

    def test_attached_device_leaves_the_rack(self):
        card = self.in_rack("CARD-1", 5)
        self.attach(self.router, module=card.pk)
        card.refresh_from_db()
        self.assertEqual((card.rack, card.rack_unit), (None, None))


class ImportPositionTests(RackTestCase):
    def check(self, *rows, update=False):
        return excel.check(excel.read(upload(xlsx(rows))), self.user, update)

    def test_rack_is_found_by_name_in_the_site(self):
        good, wrong_site, over = self.check(
            line("SW-1", **{"Tủ rack": "rack-01", "Vị trí U": 3, "Người giữ": "IT"}),
            line("SW-2", **{"Tủ rack": "RACK-01", "Địa điểm": "Chi nhánh 1"}),
            line("SW-3", **{"Tủ rack": "RACK-01", "Vị trí U": 25}),
        )
        self.assertEqual(good.errors, [])
        saved = good.form.save()
        self.assertEqual((saved.rack, saved.rack_unit, saved.holder), (self.rack, 3, "IT"))
        self.assertIn("chưa có tủ đó", wrong_site.errors[0][2])
        self.assertIn("chỉ có 24U", over.errors[0][2])

    def test_two_lines_cannot_take_one_unit_or_code(self):
        rows = self.check(
            line("SW-1", **{"Tủ rack": "RACK-01", "Vị trí U": 3, "Số U chiếm": 2}),
            line("SW-2", **{"Tủ rack": "RACK-01", "Vị trí U": 4}),
            line("SW-3", **{"Mã tài sản": "IT-1"}),
            line("SW-4", **{"Mã tài sản": "it-1"}),
        )
        self.assertEqual([bool(row.errors) for row in rows], [False, True, False, True])
        self.assertIn("đã xếp cho dòng 2", rows[1].errors[0][2])
        self.assertIn("Trùng mã tài sản với dòng 4", rows[3].errors[0][2])

    def test_module_keeps_the_site_of_its_device(self):
        parent = self.in_rack("RT-KHO", 10)
        module = self.add_device("SFP-01", kind="module", parent=parent)
        stay, move = (
            self.check(line("SFP-01", **{"Loại": "Module", "Địa điểm": site}), update=True)[0]
            for site in ("Trụ sở", "Chi nhánh 1")
        )
        self.assertEqual(stay.errors, [])
        stay.form.save()
        module.refresh_from_db()
        self.assertEqual(module.parent, parent)
        self.assertIn("gắn vào RT-KHO", move.errors[0][2])
