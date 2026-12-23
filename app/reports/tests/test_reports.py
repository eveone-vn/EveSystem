import re
from datetime import date, timedelta
from io import BytesIO
from unittest import mock

import python_calamine
from django.db import IntegrityError, transaction
from django.utils import timezone

from audit.models import AuditEvent
from expiry.models import Expiry
from reports import export
from reports.figures import Report, months
from reports.models import ReportNote
from work.models import Task
from work.tests.helpers import WorkTestCase

NOVEMBER = date(2026, 11, 1)
TODAY = date(2026, 12, 23)


class ReportTestCase(WorkTestCase):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(timezone, "localdate", lambda *args: TODAY)
        patch.start()
        self.addCleanup(patch.stop)
        self.today = TODAY

    def done(self, title, day, due=None, **extra):
        return self.add_task(title, closed=True, worked_on=day, due_on=due or day, **extra)

    def sample(self):
        self.switch = self.add_device("SW-KHO", site=self.branch)
        self.done("Sửa 1", date(2026, 11, 3), kind="repair")
        self.done("Sửa 2", date(2026, 11, 27), date(2026, 11, 25), kind="repair")
        self.done("Sửa 3", date(2026, 11, 19), kind="repair", device=self.switch, site=self.branch)
        self.done("Kiểm tra cuối tháng", date(2026, 11, 30))
        # Hạn tháng 10, làm tháng 11 thì tính cho tháng 11.
        self.done("Làm sang tháng", date(2026, 11, 1), date(2026, 10, 30))
        self.done("Tháng 10", date(2026, 10, 31))
        self.done("Tháng 12", date(2026, 12, 1), date(2026, 11, 30))
        self.add_task("Bỏ quên", due_on=date(2026, 11, 10))


class FigureTests(ReportTestCase):
    def test_numbers(self):
        self.sample()
        report = Report(NOVEMBER)
        numbers = (report.total, report.closed, report.overdue, report.closed_late)
        self.assertEqual(numbers, (6, 5, 1, 2))
        self.assertEqual([row["count"] for row in report.kinds], [3, 3, 0, 0])
        repaired = [(row["device"].name, row["count"], row["last"]) for row in report.repaired]
        self.assertEqual(
            repaired,
            [(self.fw.name, 2, date(2026, 11, 27)), ("SW-KHO", 1, date(2026, 11, 19))],
        )
        self.assertEqual(Report(NOVEMBER, self.branch).total, 1)
        self.assertEqual(Report(date(2026, 9, 1)).total, 0)

    def test_every_link_opens_work_list_with_the_same_count(self):
        self.sample()
        for site in (None, self.hq, self.branch):
            report = Report(NOVEMBER, site)
            pairs = [(row["url"], row["count"]) for row in (*report.kinds, *report.repaired)]
            pairs += [
                (report.work_url(), report.total),
                (report.work_url(**{"trang-thai": "da-chot"}), report.closed),
                (report.work_url(**{"trang-thai": "qua-han"}), report.overdue),
            ]
            for url, count in pairs:
                self.assertEqual(self.client.get(url).context["page"].paginator.count, count, url)

    def test_months(self):
        self.assertEqual(months(date(2027, 1, 5)), [date(2027, 1, 1), date(2026, 12, 1)])
        self.done("Cũ", date(2026, 10, 9))
        self.assertEqual([m.month for m in months(TODAY)], [12, 11, 10])
        Task.objects.create(title="Năm sai", kind="check", assignee=self.user, due_on=date(1, 1, 1))
        self.assertEqual(len(months(TODAY)), 60)

    def test_expiring_follows_site(self):
        soon = TODAY + timedelta(days=9)
        Expiry.objects.create(name="Chung", kind="domain", expires_on=soon)
        Expiry.objects.create(name="Của kho", kind="ssl", expires_on=soon, site=self.branch)
        self.assertEqual(len(Report(NOVEMBER).expiring), 2)
        self.assertEqual([i.name for i in Report(NOVEMBER, self.branch).expiring], ["Của kho"])


class PageTests(ReportTestCase):
    def test_default_is_last_month(self):
        self.sample()
        page = self.client.get("/bao-cao")
        self.assertContains(page, "Báo cáo tháng 11/2026")
        self.assertContains(page, "6 việc trong tháng, 1 việc quá hạn")
        self.assertContains(self.client.get("/bao-cao?thang=2026-12"), "Tháng này chưa hết")
        for strange in ("2026-13", "x", "1999-01", "2026-11-05"):
            page = self.client.get("/bao-cao", {"thang": strange})
            self.assertEqual(page.context["report"].month, NOVEMBER)
        self.assertEqual(self.client.get("/bao-cao?dia-diem=999").status_code, 404)

    def test_note_is_kept_for_each_month_and_site(self):
        self.client.post("/bao-cao", {"text": "Router lỗi 3 lần"})
        self.client.post(f"/bao-cao?dia-diem={self.branch.pk}", {"text": "Riêng kho"})
        self.assertContains(self.client.get("/bao-cao"), "Router lỗi 3 lần")
        self.assertNotContains(self.client.get("/bao-cao?thang=2026-12"), "Router lỗi")
        self.assertEqual(ReportNote.objects.count(), 2)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ReportNote.objects.create(month=NOVEMBER)
        page = self.client.post("/bao-cao", {"text": "a" * 4001, "tep": "pdf"})
        self.assertContains(page, "Dài quá 4.000 ký tự")

    def test_empty_note_makes_nothing(self):
        self.client.post("/bao-cao", {"text": "", "tep": "excel"})
        self.assertFalse(ReportNote.objects.exists())

    def test_login_needed(self):
        self.client.post("/dang-xuat")
        self.assertEqual(self.client.get("/bao-cao").status_code, 302)
        self.assertEqual(self.client.post("/bao-cao", {"tep": "pdf"}).status_code, 302)


class ExportTests(ReportTestCase):
    def get(self, kind, text="", query=""):
        page = self.client.post(f"/bao-cao{query}", {"text": text, "tep": kind})
        self.assertEqual(page.status_code, 200)
        return page, b"".join(page.streaming_content)

    def test_excel_matches_the_page(self):
        self.sample()
        task = Task.objects.get(title="Sửa 1")
        task.notes.create(author=self.user, text="=2+5")
        page, content = self.get("excel", "=cmd|' /C calc'!A0")
        self.assertIn("bao-cao-2026-11.xlsx", page["Content-Disposition"])
        book = python_calamine.load_workbook(BytesIO(content))
        summary = dict(book.get_sheet_by_name("Tổng hợp").to_python()[1:])
        self.assertEqual(summary["Nhận xét của IT"], "=cmd|' /C calc'!A0")
        self.assertEqual((summary["Tổng số việc"], summary["Quá hạn chưa xong"]), (6, 1))
        rows = book.get_sheet_by_name("Danh sách việc").to_python()[1:]
        self.assertEqual(len(rows), 6)
        self.assertEqual(rows[0][:3], [date(2026, 11, 1), "Kiểm tra", "Làm sang tháng"])
        self.assertIn("=2+5", [row[10] for row in rows])
        self.assertEqual(len(book.get_sheet_by_name("Thiết bị sửa nhiều").to_python()), 3)
        event = AuditEvent.objects.get(action="export")
        self.assertEqual(event.summary, "Báo cáo tháng 11/2026, Tất cả địa điểm, Excel")

    def test_too_long_cell_is_cut_with_a_reason(self):
        task = self.done("Nhiều ghi chú", date(2026, 11, 3))
        for _ in range(9):
            task.notes.create(author=self.user, text="ghi 🙂" * 790)
        _, content = self.get("excel")
        rows = python_calamine.load_workbook(BytesIO(content)).get_sheet_by_name("Danh sách việc")
        text = rows.to_python()[1][10]
        self.assertIn("Đã cắt bớt", text)
        self.assertLessEqual(len(text.encode("utf-16-le")) // 2, 32_767)

    def test_pdf(self):
        self.sample()
        with self.assertNoLogs("weasyprint", "WARNING"):
            page, content = self.get("pdf", "Đề xuất thay router", f"?dia-diem={self.hq.pk}")
        self.assertTrue(content.startswith(b"%PDF-"))
        self.assertIn(f"bao-cao-2026-11-dia-diem-{self.hq.pk}.pdf", page["Content-Disposition"])
        self.assertEqual(ReportNote.objects.get().text, "Đề xuất thay router")

    def test_pdf_template_has_the_same_numbers(self):
        self.sample()
        with mock.patch.object(export, "HTML") as html:
            export.pdf(Report(NOVEMBER), "<b>Nhận xét</b>", "trung")
        text = html.call_args.kwargs["string"]
        self.assertIn("&lt;b&gt;Nhận xét&lt;/b&gt;", text)
        self.assertEqual(re.findall(r"<td><strong>(\d+)</strong>", text), ["6", "5", "1", "2"])
        self.assertIn("Bỏ quên", text)

    def test_pdf_cannot_read_other_files_or_addresses(self):
        fetcher = export.OnlyOurFonts(allowed_protocols=["file"], allow_redirects=False)
        for url in (
            "file:///etc/passwd",
            "http://127.0.0.1/",
            "phong-chu:../../eve/settings.py",
            "phong-chu:LICENSE.txt",
            "BeVietnamPro-Regular.ttf",
            "data:text/css,a",
        ):
            with self.assertRaises(ValueError):
                fetcher.fetch(url)
