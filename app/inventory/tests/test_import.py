import unicodedata
import zipfile
from datetime import date, timedelta
from io import BytesIO
from unittest import mock

from django.db import IntegrityError
from django.utils import timezone
from python_calamine import load_workbook

from accounts.tests.helpers import HttpsClient
from audit.models import AuditEvent
from core import jobs, sheets
from inventory.models import Device, ImportDraft

from .helpers import HEADERS, line, upload, xlsx
from .test_devices import InventoryTestCase


def read_back(response):
    book = load_workbook(BytesIO(b"".join(response.streaming_content)))
    return book.get_sheet_by_index(0).to_python()


def repack(content, change):
    """Sửa từng phần bên trong file .xlsx để giả file xấu."""
    out = BytesIO()
    with zipfile.ZipFile(BytesIO(content)) as old, zipfile.ZipFile(out, "w", 8) as new:
        for part in old.namelist():
            new.writestr(part, change(part, old.read(part)))
    return out.getvalue()


class ImportTests(InventoryTestCase):
    def send(self, content, name="thiet-bi.xlsx"):
        return self.client.post("/thiet-bi/nhap", {"file": upload(content, name)})

    def preview(self, rows, **kwargs):
        response = self.send(xlsx(rows, **kwargs))
        self.assertEqual(response.status_code, 302, response.content.decode()[-3000:])
        return response.headers["Location"]

    def test_100_rows_are_imported_and_logged(self):
        rows = [
            line(f"SW-{i:03d}", Serial=f"00{i}", **{"IP quản trị": f"10.10.1.{i}"})
            for i in range(1, 101)
        ]
        url = self.preview(rows)
        self.assertEqual(Device.objects.count(), 0)
        self.assertContains(self.client.get(url), "100 dòng đúng")
        self.client.post(f"{url}/luu")
        self.assertEqual(Device.objects.count(), 100)
        self.assertEqual(Device.objects.get(name="SW-007").serial, "007")
        self.assertIn("100 dòng", AuditEvent.objects.get(action="import").summary)

    def test_combining_marks_in_file_are_understood(self):
        def loose(text):
            return unicodedata.normalize("NFD", text)

        row = {loose(k): loose(v) for k, v in line("Máy chủ tệp").items()}
        url = self.preview([row], headers=[loose(h) for h in HEADERS])
        self.assertContains(self.client.get(url), "1 dòng đúng")
        self.client.post(f"{url}/luu")
        self.assertTrue(Device.objects.filter(name="Máy chủ tệp", site=self.hq).exists())

    def test_1000_rows_do_not_take_long(self):
        url = self.preview([line(f"SW-{i}") for i in range(1000)])
        start = timezone.now()
        self.client.post(f"{url}/luu")
        self.assertEqual(Device.objects.count(), 1000)
        # Bình thường khoảng 20 giây. Để rộng vì máy kiểm tra có lúc tải nặng.
        self.assertLess((timezone.now() - start).total_seconds(), 60)

    def test_bad_rows_are_explained_and_good_rows_still_go_in(self):
        old = self.add_device("SW-CU", vendor="Cisco")
        rows = [
            line("SW-MOI"),
            line("SW-IP", **{"IP quản trị": "10.10.0.300"}),
            line("SW-NGAY", **{"Bảo hành tới": "31/02/2027"}),
            line("sw-cu", Hãng="Khác"),
            line("SW-MOI"),
            line("SW-NOI", **{"Địa điểm": "Sao Hoả"}),
            line("SW-LOAI", Loại="Tủ lạnh"),
            line("", Serial="1"),
        ]
        url = self.preview(rows)
        page = self.client.get(url)
        found = {row.number: row.errors[0][2] for row in page.context["bad"]}
        self.assertEqual(sorted(found), [3, 4, 5, 6, 7, 8, 9])
        for number, text in (
            (3, "Không phải địa chỉ IP"),
            (4, "Ngày không đúng"),
            (5, "Tên đã có"),
            (6, "Trùng tên với dòng 2"),
            (7, "Chưa có địa điểm này"),
            (8, "Loại phải là một trong"),
            (9, "Nhập tên thiết bị"),
        ):
            self.assertIn(text, found[number])
        self.client.post(f"{url}/luu")
        self.assertEqual(set(Device.objects.values_list("name", flat=True)), {"SW-CU", "SW-MOI"})
        old.refresh_from_db()
        self.assertEqual(old.vendor, "Cisco")

    def test_update_keeps_old_value_when_cell_is_empty(self):
        old = self.add_device("FW", serial="ABC", vendor="Cũ", warranty_until=date(2027, 1, 2))
        url = self.preview([line("fw", Hãng="Fortinet", Loại="Tường lửa")])
        self.assertContains(self.client.get(f"{url}?cap-nhat=1"), "cập nhật 1")
        self.client.post(f"{url}/luu", {"cap-nhat": "1"})
        old.refresh_from_db()
        self.assertEqual((old.vendor, old.serial), ("Fortinet", "ABC"))
        self.assertEqual(old.warranty_until, date(2027, 1, 2))
        self.assertEqual(Device.objects.count(), 1)

    def test_excel_numbers_and_dates_are_read_as_text(self):
        url = self.preview(
            [line(1234, Serial=987654321012, **{"Bảo hành tới": date(2027, 12, 31)})]
        )
        self.client.post(f"{url}/luu")
        device = Device.objects.get()
        self.assertEqual((device.name, device.serial), ("1234", "987654321012"))
        self.assertEqual(device.warranty_until, date(2027, 12, 31))

    def test_columns_can_move_and_extra_columns_are_ignored(self):
        headers = ["Ghi thêm", "địa điểm *", "TÊN THIẾT BỊ", "Loại"]
        row = {"địa điểm *": "trụ sở", "TÊN THIẾT BỊ": "A", "Loại": "firewall"}
        url = self.preview([row], headers=headers)
        self.client.post(f"{url}/luu")
        self.assertEqual(Device.objects.get().kind, "firewall")

    def test_error_file_can_be_fixed_and_sent_again(self):
        url = self.preview([line("A", **{"IP quản trị": "sai"}), line("B")])
        table = read_back(self.client.get(f"{url}/loi.xlsx"))
        self.assertEqual(len(table), 2)
        self.assertEqual(table[1][0], "A")
        self.assertIn("IP quản trị: Không phải địa chỉ IP", table[1][-1])
        titles = [str(t).replace(" *", "") for t in table[0]]
        fixed = dict(zip(titles, table[1], strict=True)) | {"IP quản trị": "10.0.0.1"}
        url = self.preview([fixed], headers=titles)
        self.assertContains(self.client.get(url), "1 dòng đúng")

    def test_template_matches_what_the_reader_expects(self):
        table = read_back(self.client.get("/thiet-bi/nhap/mau.xlsx"))
        self.assertEqual([str(t).replace(" *", "") for t in table[0]], HEADERS)

    def test_formula_text_stays_text_in_error_file(self):
        url = self.preview([line("=1+1", Loại="'=cmd")])
        response = self.client.get(f"{url}/loi.xlsx")
        content = b"".join(response.streaming_content)
        with zipfile.ZipFile(BytesIO(content)) as book:
            self.assertNotIn(b"<f>", book.read("xl/worksheets/sheet1.xml"))

    def test_sending_twice_imports_once(self):
        url = self.preview([line("A")])
        self.client.post(f"{url}/luu")
        page = self.client.post(f"{url}/luu", follow=True)
        self.assertContains(page, "đã nhập rồi")
        self.assertEqual(Device.objects.count(), 1)

    def test_failure_in_the_middle_leaves_nothing_behind(self):
        url = self.preview([line("A"), line("B")])
        real = Device.save

        def save(device, *args, **kwargs):
            if device.name == "B":
                raise IntegrityError
            real(device, *args, **kwargs)

        with mock.patch.object(Device, "save", save):
            self.client.post(f"{url}/luu")
        self.assertEqual(Device.objects.count(), 0)
        self.assertTrue(ImportDraft.objects.exists())

    def test_draft_belongs_to_one_person_and_expires(self):
        url = self.preview([line("A")])
        type(self.user).objects.create_user("khac", password="x")
        ImportDraft.objects.update(user=type(self.user).objects.get(username="khac"))
        self.assertRedirects(self.client.get(url), "/thiet-bi/nhap")
        self.assertEqual(self.client.get(f"{url}/loi.xlsx").status_code, 404)
        self.client.post(f"{url}/luu")
        self.assertEqual(Device.objects.count(), 0)
        ImportDraft.objects.update(created_at=timezone.now() - timedelta(days=2))
        jobs.run_due()
        self.assertFalse(ImportDraft.objects.exists())

    def test_upload_needs_login(self):
        page = HttpsClient().post("/thiet-bi/nhap", {"file": upload(xlsx([line("A")]))})
        self.assertIn("/dang-nhap", page.headers["Location"])


class BadFileTests(InventoryTestCase):
    def refuse(self, content, message, name="thiet-bi.xlsx"):
        page = self.client.post("/thiet-bi/nhap", {"file": upload(content, name)})
        self.assertContains(page, message)
        self.assertFalse(ImportDraft.objects.exists())

    def test_not_excel(self):
        self.refuse(b"ten,loai\n", "Không đọc được file")
        self.refuse(b"", "File này rỗng")
        self.refuse(xlsx([line("A")])[:-400], "Không đọc được file")
        buffer = BytesIO()
        with zipfile.ZipFile(buffer, "w") as empty:
            empty.writestr("a.txt", "x")
        self.refuse(buffer.getvalue(), "Không đọc được file")

    def test_wrong_columns_and_empty_sheet(self):
        self.refuse(xlsx([{"Tên": "A"}], headers=["Tên"]), "Không thấy cột Tên thiết bị")
        self.refuse(xlsx([line("A")], headers=["Tên thiết bị", "Loại"]), "Thiếu cột Địa điểm")
        self.refuse(xlsx([]), "chưa có dòng thiết bị nào")

    def test_too_big(self):
        self.refuse(b"0" * (sheets.MAX_BYTES + 1), "lớn hơn 5 MB")
        self.refuse(xlsx([line(f"A{i}") for i in range(1001)]), "hơn 1.000 dòng")

    def test_zip_bomb(self):
        bomb = repack(
            xlsx([line("A")]),
            lambda part, data: (
                b" " * (sheets.MAX_UNPACKED + 1) if part.endswith("styles.xml") else data
            ),
        )
        self.assertLess(len(bomb), sheets.MAX_BYTES)
        self.refuse(bomb, "bung ra quá lớn")

    def test_cell_at_the_far_corner(self):
        def far(part, data):
            if not part.endswith("sheet1.xml"):
                return data
            cell = b'<row r="1048576"><c r="XFD1048576"><v>1</v></c></row></sheetData>'
            return data.replace(b"</sheetData>", cell)

        self.refuse(repack(xlsx([line("A")]), far), "ô nằm quá xa")

    def test_declared_size_is_not_trusted(self):
        """Khai kích thước khổng lồ nhưng dữ liệu nhỏ thì vẫn đọc bình thường, không tốn bộ nhớ."""
        content = repack(
            xlsx([line("A")]),
            lambda part, data: data.replace(b'ref="A1:L2"', b'ref="A1:XFD1048576"'),
        )
        page = self.client.post("/thiet-bi/nhap", {"file": upload(content)})
        self.assertEqual(page.status_code, 302)
