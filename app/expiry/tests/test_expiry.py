from datetime import date, timedelta

from django.db import IntegrityError, connection, transaction
from django.test.utils import CaptureQueriesContext

from audit.models import AuditEvent
from expiry.items import due_soon, items
from expiry.models import Expiry
from plans.models import Procedure
from work.tests.helpers import WorkTestCase


class ExpiryTestCase(WorkTestCase):
    def add(self, name="SSL mail", left=10, **extra):
        values = {"kind": "ssl", "expires_on": self.today + timedelta(days=left)}
        return Expiry.objects.create(name=name, **(values | extra))

    def form(self, **extra):
        return {
            "name": "FortiGuard",
            "kind": "license",
            "device": str(self.fw.pk),
            "expires_on": (self.today + timedelta(days=30)).isoformat(),
        } | extra


class HomeTests(ExpiryTestCase):
    def test_milestones(self):
        expected = {
            -3: ("chip-danger", "Quá hạn 3 ngày"),
            0: ("chip-danger", "Hết hạn hôm nay"),
            7: ("chip-danger", "Còn 7 ngày"),
            8: ("chip-warning", "Còn 8 ngày"),
            30: ("chip-warning", "Còn 30 ngày"),
            31: ("chip-primary", "Còn 31 ngày"),
            60: ("chip-primary", "Còn 60 ngày"),
        }
        for left in (*expected, 61):
            self.add(f"Mục {left}", left)
        shown = {item.left: (item.level, item.text) for item in due_soon()}
        self.assertEqual(shown, expected)
        page = self.client.get("/hom-nay")
        self.assertContains(page, "Sắp hết hạn: 6 mục")
        self.assertContains(page, "Đã quá hạn: 1 mục")
        self.assertNotContains(page, "Mục 61")

    def test_warranty_comes_from_active_devices(self):
        self.fw.warranty_until = self.today + timedelta(days=5)
        self.fw.save()
        self.assertContains(self.client.get("/hom-nay"), f"Bảo hành {self.fw.name}")
        self.fw.is_active = False
        self.fw.save()
        self.assertEqual(due_soon(), [])

    def test_tasks_of_today(self):
        self.add_task("Trễ", due_on=self.today - timedelta(days=2))
        task = self.add_task("Đang làm", due_on=self.today)
        task.copy_steps(Procedure.objects.get(name="Kiểm tra tường lửa").current)
        self.client.post(f"/buoc/{task.steps.first().pk}", {"xong": "1"})
        self.add_task("Ngày mai", due_on=self.today + timedelta(days=1))
        self.add_task("Xong rồi", closed=True)
        page = self.client.get("/hom-nay")
        for text in ("Quá hạn: 1 việc", "Trễ 2 ngày", "Hôm nay: 1 việc", "1/6 bước", "Đã xong 1"):
            self.assertContains(page, text)
        for text in ("Ngày mai", "Xong rồi"):
            self.assertNotContains(page, text)

    def test_empty_and_long(self):
        page = self.client.get("/hom-nay")
        self.assertContains(page, "Không còn việc nào tới hạn hôm nay")
        self.assertContains(page, "Không có mục nào hết hạn trong 60 ngày tới")
        for i in range(12):
            self.add_task(f"Trễ {i}", due_on=self.today - timedelta(days=1))
            self.add(f"Mục {i}")
        page = self.client.get("/hom-nay")
        self.assertContains(page, "Xem tất cả 12 việc quá hạn")
        self.assertContains(page, "Trễ 1 ngày", count=10)
        self.assertContains(page, "Sắp hết hạn: 12 mục")

    def test_old_warranties_never_hide_what_expires_soon(self):
        for i in range(15):
            self.add_device(name=f"cu-{i}", warranty_until=self.today - timedelta(days=400 + i))
        self.add("SSL mail", 7)
        self.add("SSL web", -1)
        page = self.client.get("/hom-nay")
        for text in ("Sắp hết hạn: 1 mục", "SSL mail", "Đã quá hạn: 16 mục", "SSL web"):
            self.assertContains(page, text)
        self.assertContains(page, "Xem đủ 16 mục đã quá hạn")
        self.assertLess(
            page.content.index(b"SSL mail"), page.content.index("Bảo hành cu-0".encode())
        )
        # Bảo hành không đẩy mục quan trọng xuống, dù mới hết hạn hơn.
        self.assertLess(
            page.content.index(b"SSL web"), page.content.index("Bảo hành cu-0".encode())
        )

    def test_last_seven_days_are_always_complete(self):
        for i in range(14):
            self.add(f"Gấp {i}", 3)
        self.add("Còn lâu", 40)
        page = self.client.get("/hom-nay")
        self.assertContains(page, "Còn 3 ngày", count=14)
        self.assertNotContains(page, "Còn lâu")
        self.assertContains(page, "Xem đủ 15 mục sắp hết hạn")

    def test_number_of_queries_does_not_grow(self):
        def add(count):
            for i in range(count):
                self.add_task(f"a{i}", due_on=self.today)
                self.add(f"b{i}", device=self.fw)

        add(1)
        before = self.count_home()
        add(8)
        self.assertEqual(self.count_home(), before)

    def count_home(self):
        with CaptureQueriesContext(connection) as queries:
            self.client.get("/hom-nay")
        return len(queries)


class ListTests(ExpiryTestCase):
    def names(self, query=""):
        return [item.name for item in self.client.get(f"/het-han{query}").context["page"]]

    def test_filters(self):
        self.fw.warranty_until = self.today + timedelta(days=100)
        self.fw.save()
        self.add("Quá hạn", -1)
        self.add("Hôm nay", 0)
        self.add("Xa", 300, kind="domain")
        self.add("Bỏ", 5, is_active=False)
        warranty = f"Bảo hành {self.fw.name}"
        self.assertEqual(self.names(), ["Quá hạn", "Hôm nay", warranty, "Xa"])
        self.assertEqual(self.names("?thoi-gian=60-ngay"), ["Hôm nay"])
        self.assertEqual(self.names("?thoi-gian=qua-han"), ["Quá hạn"])
        self.assertEqual(self.names("?thoi-gian=ngung"), ["Bỏ"])
        self.assertEqual(self.names("?loai=warranty"), [warranty])
        self.assertEqual(self.names("?loai=domain"), ["Xa"])
        self.assertEqual(len(self.names("?loai=la&thoi-gian=la&trang=99")), 4)

    def test_add_edit_stop(self):
        page = self.client.post("/het-han/them", self.form(site=self.branch.pk), follow=True)
        self.assertContains(page, "Đã lưu FortiGuard")
        expiry = Expiry.objects.get()
        # Có thiết bị thì địa điểm đi theo thiết bị.
        self.assertEqual((expiry.device, expiry.site), (self.fw, None))
        self.assertEqual(items()[0].site, self.hq)
        self.assertContains(self.client.get(self.fw.get_absolute_url()), "FortiGuard")
        path = f"/het-han/{expiry.pk}"
        self.client.post(f"{path}/sua", self.form(device="0", site=self.branch.pk))
        expiry.refresh_from_db()
        self.assertEqual((expiry.device, expiry.site), (None, self.branch))
        self.client.post(f"{path}/trang-thai", {"theo-doi": "0"})
        self.assertEqual(due_soon(), [])
        self.client.post(f"{path}/trang-thai", {"theo-doi": "1"})
        self.assertEqual(len(due_soon()), 1)

    def test_form_errors_keep_input(self):
        page = self.client.post("/het-han/them", {"note": "Giữ lại <b>"})
        for text in ("Nhập tên mục", "Chọn loại", "Chọn thiết bị", "Chọn ngày"):
            self.assertContains(page, text)
        self.assertContains(page, "Giữ lại &lt;b&gt;")
        page = self.client.post("/het-han/them", self.form(kind="warranty"))
        self.assertEqual(page.status_code, 200)
        self.assertFalse(Expiry.objects.exists())

    def test_database_keeps_one_place(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.add(device=self.fw, site=self.hq)

    def test_used_site_cannot_be_deleted(self):
        self.add(site=self.branch)
        page = self.client.post(f"/dia-diem/{self.branch.pk}/xoa", follow=True)
        self.assertContains(page, "nên chưa xoá được")

    def test_login_needed(self):
        expiry = self.add()
        self.client.post("/dang-xuat")
        for path in ("", "/them", f"/{expiry.pk}/sua", f"/{expiry.pk}/gia-han"):
            self.assertEqual(self.client.get(f"/het-han{path}").status_code, 302, path)


class RenewTests(ExpiryTestCase):
    def test_renew_expiry(self):
        expiry = self.add(left=5)
        path = f"/het-han/{expiry.pk}/gia-han"
        self.assertContains(self.client.get(path), "Đang gợi ý thêm 1 năm")
        for day in (expiry.expires_on, self.today - timedelta(days=1)):
            page = self.client.post(path, {"day": day.isoformat()})
            self.assertContains(page, "Chọn ngày sau")
        new = expiry.expires_on + timedelta(days=365)
        page = self.client.post(path, {"day": new.isoformat()}, follow=True)
        self.assertContains(page, "Đã gia hạn SSL mail")
        self.assertEqual(due_soon(), [])
        changes = AuditEvent.objects.filter(action="update", object_type="mục hết hạn").get()
        self.assertIn(expiry.expires_on.strftime("%Y"), str(changes.changes))

    def test_long_expired_has_no_suggestion(self):
        expiry = self.add(left=-800)
        path = f"/het-han/{expiry.pk}/gia-han"
        self.assertNotContains(self.client.get(path), "Đang gợi ý")
        day = (self.today - timedelta(days=10)).isoformat()
        self.assertContains(self.client.post(path, {"day": day}), "Ngày này đã qua")

    def test_renew_warranty(self):
        path = f"/thiet-bi/{self.fw.pk}/gia-han"
        self.fw.warranty_until = None
        self.fw.save()
        self.assertEqual(self.client.get(path).status_code, 404)
        self.fw.warranty_until = self.today
        self.fw.save()
        new = self.today + timedelta(days=700)
        self.client.post(path, {"day": new.isoformat()})
        self.fw.refresh_from_db()
        self.assertEqual(self.fw.warranty_until, new)


class NoEndTests(ExpiryTestCase):
    def test_permanent_licence_opens_and_explains(self):
        row = self.add("Bản quyền vĩnh viễn", expires_on=date.max)
        url = f"/het-han/{row.pk}/gia-han"
        self.assertContains(self.client.get(url), "31/12/9999")
        self.assertContains(self.client.post(url, {"day": "2030-01-01"}), "không hết hạn")
