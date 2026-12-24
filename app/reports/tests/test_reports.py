import re
from datetime import date, datetime, timedelta
from io import BytesIO
from unittest import mock

import python_calamine
from django.db import IntegrityError, transaction
from django.utils import timezone

from alerts.models import Incident, Maintenance
from audit.models import AuditEvent
from backups.models import BackupJob, BackupResult, BackupSource
from core import pdf as core_pdf
from delivery import loop
from delivery.tests.helpers import FakeInternet, declare
from expiry.models import Expiry
from reports import export
from reports.figures import Report, months
from reports.mail import due_report
from reports.models import ReportMail, ReportNote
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

    def test_preview_opens_in_the_browser(self):
        page, content = self.get("xem")
        self.assertTrue(page["Content-Disposition"].startswith("inline"))
        self.assertTrue(content.startswith(b"%PDF"))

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
        with mock.patch.object(core_pdf, "HTML") as html:
            export.pdf(Report(NOVEMBER), "<b>Nhận xét</b>", "trung")
        text = html.call_args.kwargs["string"]
        self.assertIn("&lt;b&gt;Nhận xét&lt;/b&gt;", text)
        self.assertEqual(re.findall(r"<td><strong>(\d+)</strong>", text)[:4], ["6", "5", "1", "2"])
        self.assertIn("Bỏ quên", text)

    def test_pdf_cannot_read_other_files_or_addresses(self):
        fetcher = core_pdf.OnlyOurFonts(allowed_protocols=["file"], allow_redirects=False)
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


def moment(month, day, hour=0, minute=0):
    return timezone.make_aware(datetime(2026, month, day, hour, minute))


class OutageTests(ReportTestCase):
    def incident(self, start, end, kind="lost", level="critical", site=None, **extra):
        return Incident.objects.create(
            kind=kind,
            level=level,
            title=f"{kind} {start:%d %H}",
            started_at=start,
            ended_at=end,
            site=site or self.hq,
            alerted_at=start,
            **extra,
        )

    def test_overlap_counts_once_and_stays_inside_the_month(self):
        self.incident(moment(10, 31, 23), moment(11, 1, 1))
        self.incident(moment(11, 5, 9), moment(11, 5, 10))
        self.incident(moment(11, 5, 9, 30), moment(11, 5, 11), site=self.branch)
        self.incident(moment(11, 5, 9, 40), moment(11, 5, 9, 50))
        self.incident(moment(11, 30, 23), moment(12, 1, 5))
        # Camera mất kết nối, ổ đĩa đầy là sự cố nhưng không phải gián đoạn.
        self.incident(moment(11, 7), moment(11, 9), level="warning")
        self.incident(moment(11, 7), moment(11, 9), kind="disk")
        self.incident(moment(10, 1), moment(10, 2))
        self.incident(moment(11, 20), moment(11, 21), kind="no-data")
        report = Report(NOVEMBER)
        self.assertEqual((len(report.incidents), report.outage), (7, 4 * 3600))
        self.assertEqual(report.incidents[0].kind, "disk")
        self.assertEqual(Report(NOVEMBER, self.branch).outage, 1.5 * 3600)

    def test_maintenance_is_left_out_unless_it_was_told(self):
        plan = Maintenance.objects.create(
            site=self.hq, starts_at=moment(11, 5), ends_at=moment(11, 6), reason="đổi switch"
        )
        row = self.incident(moment(11, 5, 9), moment(11, 5, 10), maintenance=plan)
        self.assertEqual(len(Report(NOVEMBER).incidents), 1)
        row.alerted_at = None
        row.save()
        self.assertEqual(Report(NOVEMBER).incidents, [])

    def test_open_incident_counts_until_now(self):
        with mock.patch.object(timezone, "now", lambda: moment(12, 23, 10)):
            self.incident(moment(12, 23, 9), None)
            self.assertEqual(Report(date(2026, 12, 1)).outage, 3600)
            self.assertEqual(Report(NOVEMBER).outage, 0)

    def test_backup(self):
        self.assertIsNone(Report(NOVEMBER).backup_percent)
        source = BackupSource.objects.create(device=self.add_device("NAS", kind="storage"))
        job = BackupJob.objects.create(
            source=source, name="SRV-FILE", first_at=moment(11, 1), last_at=moment(11, 4)
        )
        for day, state in ((1, "ok"), (2, "ok"), (3, "failed"), (4, "partial")):
            BackupResult.objects.create(source=source, job=job, state=state, at=moment(11, day))
        BackupResult.objects.create(source=source, state="unread", at=moment(11, 5))
        report = Report(NOVEMBER)
        self.assertEqual(report.backup_percent, 50)
        self.assertEqual(report.backups[0]["last"], moment(11, 2))
        self.assertIsNone(Report(NOVEMBER, self.branch).backup_percent)
        BackupResult.objects.filter(state="ok").delete()
        self.assertEqual(Report(NOVEMBER).backup_percent, 0)
        page = self.client.get("/bao-cao")
        self.assertContains(page, "<strong>0%</strong>")
        self.assertContains(page, "0 trên 2")
        _, content = ExportTests.get(self, "excel")
        rows = python_calamine.load_workbook(BytesIO(content)).get_sheet_by_name("Backup")
        self.assertEqual(rows.to_python()[1][:4], ["SRV-FILE", "NAS", 2, 0])
        self.assertGreater(len(ExportTests.get(self, "pdf")[1]), 1000)


class MailTests(ReportTestCase):
    def setUp(self):
        super().setUp()
        self.internet = FakeInternet(self)
        declare(report_to="sep@example.com")

    def send(self, step="dong-y", **extra):
        data = {"text": "Ổn định", "to": "sep@example.com", "subject": "Báo cáo", "gui": step}
        return self.client.post("/bao-cao", data | extra)

    def test_nothing_goes_before_the_second_press(self):
        page = self.client.get("/bao-cao")
        self.assertContains(page, 'value="sep@example.com"')
        self.assertContains(page, 'value="Báo cáo IT tháng 11/2026"')
        page = self.send("hoi")
        self.assertContains(page, "Đồng ý, gửi")
        self.assertContains(page, "bao-cao-2026-11.pdf")
        self.assertEqual(ReportNote.objects.get().text, "Ổn định")
        self.assertFalse(ReportMail.objects.exists())

    def test_sent_with_both_files_then_files_are_removed(self):
        self.assertRedirects(self.send(), "/bao-cao#gui", fetch_redirect_response=False)
        row = ReportMail.objects.get()
        self.assertContains(self.client.get("/bao-cao"), f"/bao-cao/gui/{row.pk}")
        self.assertIn("Ổn định", row.text)
        loop.tick()
        self.assertEqual((self.internet.mails, self.internet.to), (["Báo cáo"], "sep@example.com"))
        names = [name for name, *_ in self.internet.files]
        self.assertEqual(names, ["bao-cao-2026-11.pdf", "bao-cao-2026-11.xlsx"])
        self.assertTrue(self.internet.files[0][1].startswith(b"%PDF"))
        row.refresh_from_db()
        self.assertEqual((bytes(row.pdf), bytes(row.excel), row.is_sent), (b"", b"", True))
        self.assertContains(self.client.get(f"/bao-cao/gui/{row.pk}"), "Đã gửi lúc")
        events = AuditEvent.objects.filter(action="export").order_by("pk")
        self.assertEqual(
            [event.summary for event in events],
            [
                "Bấm gửi email Báo cáo tháng 11/2026 tới sep@example.com",
                "Gửi email báo cáo Tháng 11/2026 xong, tới sep@example.com",
            ],
        )
        self.assertEqual({event.actor for event in events}, {self.user})
        loop.tick()
        self.assertEqual(len(self.internet.mails), 1)

    def test_pressing_twice_sends_once(self):
        self.send()
        self.send()
        self.assertEqual(ReportMail.objects.count(), 1)

    def test_problem_is_shown_and_not_tried_again(self):
        self.internet.broken["mail"] = "Gmail không nhận App Password"
        self.send()
        loop.tick()
        self.internet.broken.clear()
        loop.tick()
        self.assertEqual(self.internet.mails, [])
        page = self.client.get("/bao-cao")
        self.assertContains(page, "Gmail không nhận App Password")
        self.assertNotContains(page, "<h2>Đã gửi</h2>")
        self.send()
        loop.tick()
        self.assertEqual(self.internet.mails, ["Báo cáo"])

    def test_interrupted_or_late_mail_is_never_sent_by_itself(self):
        self.send()
        ReportMail.objects.update(is_taken=True)
        loop.tick()
        self.assertIn("bị ngắt", ReportMail.objects.first().error)
        self.send()
        ReportMail.objects.filter(done_at=None).update(
            created_at=timezone.now() - timedelta(minutes=3)
        )
        self.assertContains(self.client.get("/bao-cao"), "Bộ gửi tin không chạy")
        loop.tick()
        self.assertEqual(self.internet.mails, [])
        self.send()
        loop.tick()
        self.assertEqual(self.internet.mails, ["Báo cáo"])

    def test_wrong_address(self):
        for to, problem in (("sep", "sep không phải địa chỉ email"), ("", "bắt buộc")):
            self.assertContains(self.send(to=to), problem)
        self.assertFalse(ReportMail.objects.exists())

    def test_needs_a_mailbox(self):
        declare(mail_user="", report_to="")
        self.assertContains(self.client.get("/bao-cao"), "Khai báo hộp thư Gmail")
        self.send()
        self.assertFalse(ReportMail.objects.exists())

    def test_reminder(self):
        self.assertEqual(due_report(date(2026, 12, 1)), NOVEMBER)
        self.assertIsNone(due_report(date(2026, 12, 11)))
        self.assertNotContains(self.client.get("/"), "chưa gửi")
        with mock.patch.object(timezone, "localdate", lambda *args: date(2026, 12, 2)):
            self.assertContains(self.client.get("/"), "Báo cáo tháng 11/2026 chưa gửi")
            self.send()
            loop.tick()
            self.assertNotContains(self.client.get("/"), "Báo cáo tháng 11/2026 chưa gửi")
            self.assertIsNone(due_report(date(2026, 12, 2)))
