from django.db import Error, IntegrityError, transaction

from audit.models import AuditEvent
from stock import rules
from stock.models import Handover, HandoverLine, HandoverPhoto, Item, Slip
from work.tests.helpers import WorkTestCase, jpeg, upload


class StockTestCase(WorkTestCase):
    def setUp(self):
        super().setUp()
        self.cable = Item.objects.create(name="Dây mạng CAT6, 2 m", unit="Sợi", min_level=10)

    def slip(self, kind, quantity, item=None, **extra):
        values = {"item": (item or self.cable).pk, "quantity": quantity, "reason": "Thử"}
        values |= {"day": self.today.isoformat()} | extra
        path = "/kho/nhap" if kind == "in" else "/kho/xuat"
        return self.client.post(path, values, follow=True)

    def handover(self, kind="give", **extra):
        values = {"kind": kind, "person": "Nguyễn An", "staff": "trung"} | extra
        return Handover.objects.create(**values)

    def blocked(self, change):
        with self.assertRaises(Error), transaction.atomic():
            change()


class SlipTests(StockTestCase):
    def test_stock_is_the_sum_of_slips(self):
        self.slip("in", 20)
        page = self.slip("out", 12, device=self.fw.pk)
        self.assertContains(page, "Tồn 8 sợi")
        self.assertContains(page, "PX-")
        self.assertEqual(rules.stock_of(self.cable), 8)
        page = self.client.get("/kho")
        self.assertContains(page, "Sắp hết")
        self.assertContains(page, "1 loại vật tư đã chạm hoặc dưới mức báo")
        self.assertContains(self.client.get("/hom-nay"), "Vật tư sắp hết")

    def test_cannot_take_more_than_the_stock(self):
        self.slip("in", 5)
        page = self.slip("out", 6)
        self.assertContains(page, "chỉ còn 5 sợi")
        self.assertEqual(rules.stock_of(self.cable), 5)
        # Bỏ qua ứng dụng, ghi thẳng vào cơ sở dữ liệu cũng bị chặn.
        with self.assertRaises(IntegrityError), transaction.atomic():
            Slip.objects.create(
                kind="out", item=self.cable, quantity=6, reason="Lách", by=self.user
            )

    def test_wrong_quantities(self):
        for quantity in ("0", "-1", "1.5", "abc", "", "99999999999"):
            with self.subTest(quantity):
                self.assertEqual(self.slip("in", quantity).status_code, 200)
        self.assertFalse(Slip.objects.exists())

    def test_slips_cannot_change(self):
        self.slip("in", 5)
        slip = Slip.objects.get()
        slip.quantity = 50
        self.blocked(slip.save)
        self.blocked(Slip.objects.all().delete)

    def test_count_writes_the_difference(self):
        self.slip("in", 5)
        url = f"/kho/vat-tu/{self.cable.pk}/kiem-ke"
        self.client.post(url, {"counted": 3})
        self.assertEqual(rules.stock_of(self.cable), 3)
        self.assertEqual(Slip.objects.first().reason, "Kiểm kê: sổ ghi 5, đếm được 3")
        self.assertContains(self.client.post(url, {"counted": 3}, follow=True), "Số đếm khớp")
        self.client.post(url, {"counted": 9})
        self.assertEqual(rules.stock_of(self.cable), 9)
        self.assertContains(self.client.post(url, {"counted": "-2"}, follow=True), "không nhỏ hơn")

    def test_item_names_are_unique(self):
        data = {"name": "dây mạng cat6,  2 m", "unit": "Sợi", "min_level": 0}
        self.assertContains(self.client.post("/kho/vat-tu/them", data), "Đã có vật tư này")

    def test_pages_need_login(self):
        self.client.post("/dang-xuat")
        for path in ("/kho", "/kho/nhap", "/ban-giao", "/ban-giao/them"):
            self.assertEqual(self.client.get(path).status_code, 302, path)


class ListTests(StockTestCase):
    def test_list_keeps_one_order_across_pages(self):
        for name in ("Ổ cứng", "Bút lông", "Ắc quy"):
            Item.objects.create(name=name, unit="Cái")
        items = self.client.get("/kho").context["page"].paginator.object_list
        self.assertTrue(items.ordered)
        self.assertEqual(list(items), list(Item.objects.order_by("name", "pk")))


class HandoverTests(StockTestCase):
    def test_from_the_device_page_to_signed(self):
        self.slip("in", 5)
        page = self.client.get(f"/ban-giao/them?thiet-bi={self.fw.pk}")
        self.assertContains(page, f'value="{self.today:%Y-%m-%d}"')
        page = self.client.post(
            f"/ban-giao/them?thiet-bi={self.fw.pk}",
            {"kind": "give", "day": self.today, "person": "Nguyễn An", "staff": "trung"},
            follow=True,
        )
        handover = Handover.objects.get()
        line = handover.lines.get()
        self.assertEqual((line.device, line.serial), (self.fw, self.fw.serial))
        url = f"/ban-giao/{handover.pk}"
        self.assertContains(page, "Chờ ký")
        page = self.client.post(f"{url}/dong", {"item": self.cable.pk, "quantity": 9})
        self.assertContains(page, "Chỉ còn 5 sợi")
        self.client.post(f"{url}/dong", {"item": self.cable.pk, "quantity": 2})
        # Lập biên bản chưa đụng tới kho, ký xong mới trừ.
        self.assertEqual(rules.stock_of(self.cable), 5)
        self.client.post(f"{url}/ky")
        self.fw.refresh_from_db()
        self.assertEqual(self.fw.holder, "Nguyễn An")
        self.assertEqual(rules.stock_of(self.cable), 3)
        self.assertEqual(handover.slips.get().quantity, 2)
        page = self.client.post(f"{url}/ky", follow=True)
        self.assertContains(page, "đã khoá")
        self.assertEqual(rules.stock_of(self.cable), 3)
        self.assertContains(self.client.get(self.fw.get_absolute_url()), handover.code)

    def test_return_clears_the_holder_and_adds_stock(self):
        self.fw.holder = "Nguyễn An"
        self.fw.save()
        page = self.client.get(f"/ban-giao/them?thiet-bi={self.fw.pk}&loai=thu-hoi")
        self.assertContains(page, 'value="Nguyễn An"')
        handover = self.handover("return")
        self.client.post(f"/ban-giao/{handover.pk}/dong", {"device": self.fw.pk})
        self.client.post(f"/ban-giao/{handover.pk}/dong", {"item": self.cable.pk, "quantity": 4})
        self.client.post(f"/ban-giao/{handover.pk}/ky")
        self.fw.refresh_from_db()
        self.assertEqual(self.fw.holder, "")
        self.assertEqual(rules.stock_of(self.cable), 4)

    def test_signing_is_all_or_nothing(self):
        self.slip("in", 5)
        handover = self.handover()
        self.client.post(f"/ban-giao/{handover.pk}/dong", {"device": self.fw.pk})
        self.client.post(f"/ban-giao/{handover.pk}/dong", {"item": self.cable.pk, "quantity": 5})
        self.slip("out", 1)
        page = self.client.post(f"/ban-giao/{handover.pk}/ky", follow=True)
        self.assertContains(page, "chỉ còn 4 sợi")
        self.fw.refresh_from_db()
        handover.refresh_from_db()
        self.assertEqual((self.fw.holder, handover.signed_at), ("", None))

    def test_lines_need_one_thing(self):
        handover = self.handover()
        url = f"/ban-giao/{handover.pk}/dong"
        self.assertContains(self.client.post(url, {"quantity": 1}), "Chọn một thiết bị hoặc")
        both = {"device": self.fw.pk, "item": self.cable.pk, "quantity": 1}
        self.assertContains(self.client.post(url, both), "Mỗi dòng chỉ chọn một")
        self.client.post(url, {"device": self.fw.pk, "quantity": 1})
        page = self.client.post(url, {"device": self.fw.pk, "quantity": 1})
        self.assertEqual((page.status_code, handover.lines.count()), (200, 1))
        page = self.client.post(f"/ban-giao/{self.handover().pk}/ky", follow=True)
        self.assertContains(page, "Thêm ít nhất một")

    def test_signed_or_cancelled_is_locked(self):
        handover = self.handover()
        self.client.post(f"/ban-giao/{handover.pk}/dong", {"device": self.fw.pk})
        line = handover.lines.get()
        self.client.post(f"/ban-giao/{handover.pk}/huy", {"reason": ""})
        handover.refresh_from_db()
        self.assertFalse(handover.is_locked)
        self.client.post(f"/ban-giao/{handover.pk}/huy", {"reason": "Lập nhầm"})
        self.client.post(f"/ban-giao/dong/{line.pk}/xoa")
        self.client.post(f"/ban-giao/{handover.pk}/dong", {"item": self.cable.pk, "quantity": 1})
        self.client.post(
            f"/ban-giao/{handover.pk}/sua",
            {"kind": "give", "day": self.today, "person": "Khác", "staff": "trung"},
        )
        handover.refresh_from_db()
        self.assertEqual((handover.person, handover.lines.count()), ("Nguyễn An", 1))
        handover.person = "Khác"
        self.blocked(handover.save)
        self.blocked(line.delete)
        self.blocked(
            lambda: HandoverLine.objects.create(handover=handover, item=self.cable, name="X")
        )

    def test_photos_and_the_signed_copy(self):
        handover = self.handover()
        url = f"/ban-giao/{handover.pk}"
        self.client.post(f"{url}/dong", {"device": self.fw.pk})
        self.client.post(f"{url}/anh", {"photos": [upload(jpeg()), upload(jpeg())]})
        first, second = handover.photos.all()
        response = self.client.get(f"/ban-giao/anh/{first.pk}")
        self.assertEqual(response["Content-Type"], "image/jpeg")
        self.client.post(f"/ban-giao/anh/{second.pk}/xoa")
        self.client.post(f"{url}/ky")
        self.client.post(f"{url}/anh", {"photos": [upload(jpeg())]})
        self.client.post(f"{url}/anh", {"photos": [upload(jpeg())], "ban-ky": "1"})
        self.client.post(f"/ban-giao/anh/{first.pk}/xoa")
        self.assertEqual(
            list(HandoverPhoto.objects.values_list("is_signed", flat=True)), [False, True]
        )

    def test_pdf(self):
        handover = self.handover(person="<b>An</b>")
        self.client.post(f"/ban-giao/{handover.pk}/dong", {"device": self.fw.pk})
        page = self.client.get(f"/ban-giao/{handover.pk}/bien-ban.pdf")
        self.assertTrue(b"".join(page.streaming_content).startswith(b"%PDF-"))
        self.assertIn(f"bien-ban-bg-{handover.pk:04d}.pdf", page["Content-Disposition"])
        self.assertTrue(AuditEvent.objects.filter(action="export").exists())

    def test_search(self):
        handover = self.handover()
        self.client.post(f"/ban-giao/{handover.pk}/dong", {"device": self.fw.pk})
        other = self.handover(person="Trần Bình")
        for text in (handover.code.lower(), "nguyen an", self.fw.name):
            page = self.client.get("/ban-giao", {"tim": text})
            self.assertContains(page, f">{handover.code}<")
            self.assertNotContains(page, f">{other.code}<")
