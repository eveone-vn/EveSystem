"""Bản tóm tắt sự cố, nút nhờ AI, gom vào báo cáo tháng."""

from datetime import datetime, timedelta

import python_calamine
from django.utils import timezone

from alerts.models import Incident, IncidentEvent
from assistant.answers import read
from assistant.models import AiSettings, Ask, Job, State
from audit.models import AuditEvent
from reports import export
from reports.figures import Report
from reports.models import IncidentBrief
from work.models import TaskNote

from .test_reports import NOVEMBER, ReportTestCase

ANSWER = """{"dien_bien": "09:00 mất kết nối\\n09:20 có lại", "anh_huong": "Kho mất mạng 20 phút",
 "nguyen_nhan": "Chưa xác định", "xu_ly": "Cắm lại dây", "phong_ngua": "Thay dây"}"""


class BriefTests(ReportTestCase):
    def setUp(self):
        super().setUp()
        self.switch = self.add_device("SW-KHO", site=self.branch)
        self.start = timezone.make_aware(datetime(2026, 11, 5, 9))
        self.incident = self.add_incident()
        self.url = f"/su-co/{self.incident.pk}/tom-tat"
        self.data = {"what": "Dây uplink bị chuột cắn", "cause": "Dây đi dưới sàn"}

    def add_incident(self, title="SW-KHO mất kết nối", **fields):
        row = Incident.objects.create(
            **{
                "kind": "lost",
                "level": "critical",
                "title": title,
                "device": self.switch,
                "site": self.branch,
                "started_at": self.start,
                "ended_at": self.start + timedelta(minutes=20),
                "alerted_at": self.start,
            }
            | fields
        )
        row.tell(IncidentEvent.Kind.OPENED, "Không trả lời ping", at=self.start)
        row.tell(IncidentEvent.Kind.SENT, "Đã gửi Zalo", at=self.start)
        return row

    def save(self, **more):
        return self.client.post(self.url, self.data | {"in_monthly": "on"} | more)

    def test_first_draft_comes_from_the_timeline(self):
        task = self.done("Thay dây", self.start.date(), result="Đã thay dây uplink")
        TaskNote.objects.create(task=task, author=self.user, text="Bọc thêm ống")
        Incident.objects.filter(pk=self.incident.pk).update(task=task)
        page = self.client.get(self.url)
        first = page.context["form"].initial
        self.assertEqual(first["what"], "09:00 05/11: Không trả lời ping")
        self.assertIn("Kéo dài 20 phút", first["impact"])
        self.assertEqual(first["fix"], "Đã thay dây uplink\nBọc thêm ống")
        self.assertContains(page, "chưa lưu")
        self.assertFalse(IncidentBrief.objects.exists())

    def test_long_timeline_is_shortened(self):
        for minute in range(40):
            self.incident.tell("raised", f"Lần {minute}", at=self.start + timedelta(minutes=minute))
        text = self.client.get(self.url).context["form"].initial["what"]
        self.assertEqual(len(text.splitlines()), 20)
        self.assertIn("bỏ bớt 22 dòng", text)
        self.assertIn("Lần 39", text)

    def test_save_then_read_again(self):
        self.assertContains(self.client.get(f"/su-co/{self.incident.pk}"), "Viết tóm tắt")
        self.assertRedirects(self.save(), self.url)
        page = self.client.get(self.url)
        self.assertContains(page, "Dây uplink bị chuột cắn")
        self.assertNotContains(page, "chưa lưu")
        self.assertContains(self.client.get(f"/su-co/{self.incident.pk}"), "Bản tóm tắt")
        self.assertContains(self.save(what=""), "Ghi diễn biến")
        self.assertTrue(AuditEvent.objects.filter(summary__contains="Tóm tắt sự cố").exists())

    def test_does_not_overwrite_what_somebody_just_saved(self):
        self.save()
        old = self.client.get(self.url).context["form"].stamp
        self.assertRedirects(self.save(seen=old, what="Bản của A"), self.url)
        self.assertContains(self.save(seen=old, what="Bản của B"), "vừa lưu bản khác")
        self.assertContains(self.save(what="Bản của C"), "vừa lưu bản khác")
        self.assertEqual(IncidentBrief.objects.get().what, "Bản của A")

    def test_monthly_report_gathers_them(self):
        other = self.add_incident("SW-2 mất kết nối")
        self.add_incident("Ổ đĩa đầy", level="warning", kind="disk")
        self.save()
        report = Report(NOVEMBER)
        self.assertEqual([row.incident for row in report.briefs], [self.incident])
        self.assertEqual(report.unwritten, [other])
        page = self.client.get("/bao-cao?thang=2026-11")
        self.assertContains(page, "1 bản đưa vào báo cáo")
        self.assertContains(page, f'href="/su-co/{other.pk}/tom-tat"')
        book = python_calamine.CalamineWorkbook.from_object(export.excel(report, ""))
        rows = book.get_sheet_by_name("Tóm tắt sự cố").to_python()
        self.assertEqual(rows[1][0], self.incident.title)
        self.assertIn("Dây đi dưới sàn", rows[1])
        self.assertEqual(Report(NOVEMBER, self.hq).briefs, [])

    def test_brief_kept_out_of_the_monthly_report(self):
        self.client.post(self.url, self.data)
        self.assertEqual((Report(NOVEMBER).briefs, Report(NOVEMBER).unwritten), ([], []))

    def test_ai_only_fills_the_boxes(self):
        AiSettings.objects.update_or_create(pk=1, defaults={"is_on": True})
        self.assertContains(self.client.get(self.url), "Nhờ AI viết")
        answer = self.client.post(f"/hoi-ai/tu/brief/incident/{self.incident.pk}")
        ask = Ask.objects.get(job=Job.BRIEF)
        self.assertRedirects(answer, ask.get_absolute_url())
        self.assertIn("Không trả lời ping", ask.masked_data)
        self.assertNotIn("SW-KHO", ask.masked_question + ask.masked_data)
        ask.answer, ask.state = ANSWER, State.DONE
        ask.result = read(ask)
        ask.save()
        self.assertContains(self.client.get(ask.get_absolute_url()), "Đưa vào bản tóm tắt")
        page = self.client.get(f"{self.url}?tu-ai={ask.pk}")
        self.assertContains(page, "Kho mất mạng 20 phút")
        self.assertContains(page, "AI viết, chưa lưu")
        self.assertFalse(IncidentBrief.objects.exists())
        other = self.add_incident("Khác")
        page = self.client.get(f"/su-co/{other.pk}/tom-tat?tu-ai={ask.pk}")
        self.assertNotContains(page, "Kho mất mạng 20 phút")
