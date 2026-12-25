import json
import subprocess
import sys
import unicodedata
import zipfile
from datetime import timedelta
from io import BytesIO
from unittest import mock

import xlsxwriter
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import DatabaseError, transaction
from django.test import SimpleTestCase
from django.utils import timezone

from accounts.models import AppDevice
from accounts.tests.helpers import code_for
from alerts.models import Incident
from audit.models import AuditEvent
from backups.models import BackupJob, BackupSource
from brain import documents, extract, index, words
from brain.markdown import names, render
from brain.models import Document, Entry, Kind, NotForAi, Page
from diagram.models import Link, Zone
from inventory.models import Device
from ipam.models import IpAddress, Subnet, Vlan
from plans.models import Procedure, ProcedureVersion
from work.models import TaskNote
from work.tests.helpers import WorkTestCase

BASE = "/second-brain"


def titles(text, **options):
    return [entry.title for entry in index.search(text, **options)[0]]


class WordTests(SimpleTestCase):
    def test_fold_keeps_length(self):
        for text in ("Địa chỉ ĐƯỜNG Truyền", "e\u0301 İ ß ﬁ 한글 😀", ""):
            self.assertEqual(len(words.fold(text)), len(text))
        self.assertEqual(words.fold("Đổi Mật Khẩu"), "doi mat khau")

    def test_snippet_marks_original_text(self):
        text = "Mở đầu dài dòng. " * 30 + "VLAN 30 dành cho Camera kho" + " kết thúc." * 40
        parts = words.snippet(text, ["camera", "vlan"])
        self.assertEqual([part for part, hit in parts if hit], ["VLAN", "Camera"])
        self.assertLess(len("".join(part for part, _ in parts)), 500)
        self.assertEqual(words.snippet("", ["a"]), [])
        self.assertEqual(words.snippet("ngắn", []), [("ngắn", False)])

    def test_marks_are_not_shown(self):
        text = "# Đầu\n> Trích\n- Xem [[Trang A]], **đậm**\n"
        text += "| VLAN | Tên |\n|---|:---:|\n| 30 | SW-KHO |"
        clean = " ".join(words.tidy(text).split())
        self.assertEqual(clean, "Đầu Trích Xem Trang A, đậm VLAN Tên 30 SW-KHO")


class MarkdownTests(SimpleTestCase):
    def test_nothing_dangerous_survives(self):
        for text in (
            "<script>alert(1)</script>",
            "[a](javascript:alert(1))",
            "[a](data:text/html,x)",
            "<img src=x onerror=alert(1)>",
            "![a](https://ngoai.example/x.png)",
            '<a href="#" onclick="x">a</a>',
            "[[<b onmouseover=x>]]",
            "<javascript:alert(1)>",
        ):
            html = render(text, {})
            with self.subTest(text=text):
                self.assertNotRegex(html, r"<(?:script|img|b)\b|<[^>]*(?:javascript|data):")
                self.assertNotRegex(html, r"<[^>]*\son\w+=")

    def test_links_between_pages(self):
        html = render("Xem [[Quy ước IP]], [[Chưa có]], `[[mã]]`", {"quy ước ip": "/x/1"})
        self.assertIn('<a href="/x/1" rel="noopener noreferrer">Quy ước IP</a>', html)
        self.assertIn('<span class="missing">Chưa có</span>', html)
        self.assertIn("<code>[[mã]]</code>", html)
        self.assertEqual(names("[[A]] [[ B  c ]] [[A]]"), ["A", "B c"])

    def test_headings_go_below_page_title(self):
        self.assertIn("<h2>Một</h2>", render("# Một", {}))
        self.assertIn("<table>", render("|a|b|\n|-|-|\n|1|2|", {}))


class SearchTests(WorkTestCase):
    def setUp(self):
        super().setUp()
        self.page = Page.objects.create(
            title="Ghi chú camera", body="VLAN 77 dành cho camera kho.\nWiFi khách ở tầng 2."
        )

    def test_without_accents_and_same_meaning(self):
        self.assertEqual(titles("ghi chu CAMERA"), ["Ghi chú camera"])
        self.assertEqual(titles("vlan 77 kho"), ["Ghi chú camera"])
        self.assertIn("Ghi chú camera", titles("wi-fi khach"))
        self.assertEqual(titles("camera khongcotunay"), [])

    def test_device_is_found_by_every_field(self):
        device = self.add_device(name="SW-KHO-9", mgmt_ip="10.77.5.23", serial="ABC99X")
        for text in ("sw-kho-9", "10.77.5", "abc99", "kho-9"):
            with self.subTest(text=text):
                self.assertIn(device.name, titles(text))

    def test_odd_input_is_harmless(self):
        for text in ("'", "\\", "a' | b", "a:*", "!!", "& | !", "()", "<->", "%", "_", "x" * 100):
            with self.subTest(text=text):
                self.assertEqual(self.client.get(BASE, {"tim": text}).status_code, 200)

    def test_index_follows_the_data(self):
        task = self.add_task("Thay nguồn dự phòng", result="Đã gọi hãng Zeta")
        self.assertIn(task.title, titles("zeta"))
        self.fw.name = "FW-MOI"
        self.fw.save()
        self.assertIn(task.title, titles("fw-moi nguon"))
        task.close(self.user)
        TaskNote.objects.create(task=task, author=self.user, text="Bổ sung ghi Omega")
        self.assertIn(task.title, titles("omega"))
        other = self.add_task("Việc ghi nhầm Sigma")
        other.cancel("nhầm", self.user)
        self.assertEqual(titles("sigma"), [])

    def test_incident_and_backup(self):
        now = timezone.now()
        incident = Incident.objects.create(
            kind="lost", level="critical", title="Epsilon mất kết nối", device=self.fw,
            site=self.fw.site, started_at=now,
        )  # fmt: skip
        self.assertEqual(titles("epsilon dang mo"), [incident.title])
        page = self.client.get(f"{BASE}/thiet-bi/{self.fw.pk}")
        self.assertContains(page, incident.get_absolute_url())
        incident.ended_at = now
        incident.save(update_fields=["ended_at"])
        self.assertEqual(titles("epsilon dang mo"), [])
        self.assertEqual(titles("epsilon da het"), [incident.title])

        nas = self.add_device(name="NAS-1", kind="storage")
        source = BackupSource.objects.create(device=nas, token_hash="x")
        job = BackupJob.objects.create(
            source=source, name="Sao luu Omicron", first_at=now, last_at=now, last_state="failed"
        )
        nas.name = "NAS-MOI"
        nas.save()
        self.assertEqual(titles("nas-moi omicron"), [job.name])
        source.delete()
        self.assertEqual(titles("omicron"), [])

    def test_procedure_uses_latest_version(self):
        procedure = Procedure.objects.create(name="Quy trình Kappa", kind="check")
        for number, text in ((1, "Bước cũ lambda"), (2, "Bước mới theta")):
            ProcedureVersion.objects.create(
                procedure=procedure, number=number, steps=[{"text": text, "required": True}]
            )
        self.assertEqual(titles("theta"), ["Quy trình Kappa"])
        self.assertEqual(titles("lambda"), [])

    def test_secret_in_old_note_is_not_indexed(self):
        self.fw.note = "Mật khẩu admin: Hoa-Sen-88"
        self.fw.save()
        self.assertEqual(titles("hoa-sen-88"), [])
        response = self.client.get(f"{BASE}/thiet-bi/{self.fw.pk}")
        self.assertNotContains(response, "Hoa-Sen-88")
        self.assertContains(response, "[đã ẩn]")

    def test_sync_rebuilds_everything(self):
        before = set(Entry.objects.values_list("kind", "object_id", "part", "key"))
        self.assertTrue(before)
        Entry.objects.all().delete()
        Entry.objects.create(kind=Kind.TASK, object_id="999999", title="mồ côi", body="")
        index.sync()
        after = set(Entry.objects.values_list("kind", "object_id", "part", "key"))
        self.assertLessEqual(before, after)
        self.assertFalse(Entry.objects.filter(object_id="999999").exists())
        # Ba trang có sẵn chỉ vào chỉ mục khi đối chiếu.
        self.assertIn("Quy ước IP, VLAN", titles("quy uoc vlan"))

    def test_broken_index_never_blocks_saving(self):
        with (
            mock.patch("brain.index._write", side_effect=DatabaseError),
            self.assertLogs("eve.brain", "ERROR"),
        ):
            self.add_device(name="SW-VAN-LUU")
        self.assertTrue(Device.objects.filter(name="SW-VAN-LUU").exists())

    def test_not_for_ai_is_skipped(self):
        url = f"{BASE}/ai/page/{self.page.pk}"
        self.client.post(url, {"chan": "1"})
        self.assertEqual(titles("camera kho", for_ai=True), [])
        self.assertEqual(titles("camera kho"), ["Ghi chú camera"])
        self.assertTrue(AuditEvent.objects.filter(summary__contains="không gửi cho AI").exists())
        # Xoá rồi lấy lại thì dấu vẫn còn.
        self.client.post(f"{BASE}/xoa/page/{self.page.pk}")
        self.client.post(f"{BASE}/lay-lai/page/{self.page.pk}")
        self.assertEqual(titles("camera kho", for_ai=True), [])
        self.client.post(url, {"chan": "0"})
        self.assertFalse(NotForAi.objects.exists())

    def test_every_result_opens(self):
        self.add_task("Việc thử")
        index.sync()
        for entry in Entry.objects.filter(part=0):
            with self.subTest(kind=entry.kind):
                self.assertEqual(self.client.get(index.url_of(entry)).status_code, 200)
        for query in ("", "?loai=thiet-bi", "?loai=lạ", "?tim=vlan&loai=trang&trang=99"):
            self.assertEqual(self.client.get(BASE + query).status_code, 200)

    def test_diagram_follows_links_and_names(self):
        core = self.add_device(name="SW-LOI", kind="switch")
        link = Link.objects.create(a=core, a_port="Gi1/0/48", b=self.fw, b_port="port7")

        def text():
            return "".join(Entry.objects.filter(kind="diagram").values_list("body", flat=True))

        self.assertIn(f"SW-LOI cổng Gi1/0/48 nối {self.fw.name} cổng port7", text())
        core.name = "SW-LOI-MOI"
        core.save()
        self.assertIn("SW-LOI-MOI cổng Gi1/0/48", text())
        zone = Zone.objects.create(site=self.hq, name="Máy chủ", trust="core")
        self.assertIn("Vùng an ninh:\n- Máy chủ, Máy chủ, quản trị", text())
        page = self.client.get(f"{BASE}/so-do/{self.hq.pk}")
        self.assertContains(page, "SW-LOI-MOI cổng Gi1/0/48")
        self.assertContains(page, f"/so-do?dia-diem={self.hq.pk}")
        zone.delete()
        link.delete()
        self.assertEqual(text(), "")
        page = self.client.get(f"{BASE}/so-do/{self.hq.pk}")
        self.assertRedirects(page, f"/so-do?dia-diem={self.hq.pk}")

    def test_subnet_lists_its_addresses(self):
        vlan = Vlan.objects.create(site=self.hq, number=30, name="Camera")
        net = Subnet.objects.create(site=self.hq, network="10.30.0.0/24", vlan=vlan)
        IpAddress.objects.create(subnet=net, address="10.30.0.7", name="Đầu ghi tầng 3")
        self.assertIn("Dải IP 10.30.0.0/24, VLAN 30, Camera", titles("dau ghi tang 3"))
        self.assertIn(f"Sơ đồ mạng {self.hq.name}", titles("vlan 30 camera"))
        IpAddress.objects.all().delete()
        self.assertEqual(titles("dau ghi tang 3"), [])
        self.hq.name = "Trụ sở mới"
        self.hq.save()
        self.assertIn("Địa điểm: Trụ sở mới", Entry.objects.get(kind="subnet").body)

    def test_closed_site_closes_its_diagram(self):
        core = self.add_device(name="SW-LOI", kind="switch")
        Link.objects.create(a=core, a_port="Gi1/0/48", b=self.fw)
        self.client.post(f"{BASE}/ai/site/{self.hq.pk}", {"chan": "1"})
        self.assertEqual(titles("gi1/0/48", for_ai=True), [])
        self.assertIn(f"Sơ đồ mạng {self.hq.name}", titles("gi1/0/48"))
        self.assertContains(self.client.get(f"{BASE}/so-do/{self.hq.pk}"), "cũng không được gửi")

    def test_site_page(self):
        response = self.client.get(f"{BASE}/dia-diem/{self.hq.pk}")
        self.assertContains(response, 'aria-current="page"', 2)  # menu máy tính, điện thoại
        self.assertContains(response, self.fw.name)


class PageTests(WorkTestCase):
    def save(self, url=f"{BASE}/them", **values):
        data = {"title": "Trang thử", "body": "Nội dung một", "base": "0"} | values
        return self.client.post(url, data)

    def make(self, **values):
        self.save(**values)
        return Page.objects.alive().get(title=values.get("title", "Trang thử"))

    def test_write_edit_restore(self):
        page = self.make()
        edit = f"{BASE}/trang/{page.pk}/sua"
        self.save(edit, body="Nội dung hai", base="1", summary="thêm ý")
        page.refresh_from_db()
        self.assertEqual((page.number, page.body), (2, "Nội dung hai"))
        self.assertContains(self.client.get(page.get_absolute_url()), "thêm ý")
        self.assertContains(self.client.get(f"{BASE}/trang/{page.pk}/ban/1"), "Nội dung một")
        self.client.post(f"{BASE}/trang/{page.pk}/ban/1/khoi-phuc")
        page.refresh_from_db()
        self.assertEqual((page.number, page.body), (3, "Nội dung một"))
        self.assertEqual(page.versions.count(), 3)

    def test_old_version_is_locked_in_database(self):
        version = self.make().versions.get()
        version.body = "sửa lén"
        with self.assertRaises(DatabaseError), transaction.atomic():
            version.save()

    def test_secret_is_refused_with_line_number(self):
        response = self.save(body="Dòng một\nDòng hai\nMật khẩu WiFi: Hoa-Sen-88")
        self.assertContains(response, "dòng 3 giống mật khẩu")
        self.assertContains(response, "Dòng hai")
        self.assertFalse(Page.objects.filter(title="Trang thử").exists())
        self.assertContains(self.save(title="mk: Hoa-Sen-88"), "giống mật khẩu")
        self.assertFalse(AuditEvent.objects.filter(summary__contains="Hoa-Sen").exists())

    def test_someone_else_saved_first(self):
        page = self.make()
        edit = f"{BASE}/trang/{page.pk}/sua"
        self.save(edit, body="Của máy khác", base="1")
        response = self.save(edit, body="Của tôi", base="1")
        self.assertContains(response, "vừa được lưu bản 2")
        self.assertContains(response, "Của tôi")
        self.assertContains(response, 'name="base" value="2"')
        page.refresh_from_db()
        self.assertEqual(page.body, "Của máy khác")
        self.save(edit, body="Của tôi", base="2")
        page.refresh_from_db()
        self.assertEqual((page.number, page.body), (3, "Của tôi"))

    def test_nothing_changed_makes_no_version(self):
        page = self.make()
        self.save(f"{BASE}/trang/{page.pk}/sua", base="1")
        page.refresh_from_db()
        self.assertEqual(page.number, 1)

    def test_preview_does_not_save(self):
        response = self.save(body="**đậm**", **{"xem-truoc": "1"})
        self.assertContains(response, "<strong>đậm</strong>")
        self.assertFalse(Page.objects.filter(title="Trang thử").exists())

    def test_titles_are_unique_until_deleted(self):
        page = self.make()
        self.assertContains(self.save(title="TRANG THỬ"), "Đã có trang tên này")
        self.assertContains(self.save(title="a [b]"), "không dùng các dấu")
        self.client.post(f"{BASE}/xoa/page/{page.pk}")
        self.assertEqual(self.client.get(page.get_absolute_url()).status_code, 404)
        self.assertEqual(titles("noi dung mot"), [])
        again = self.make()
        self.assertNotEqual(again.pk, page.pk)
        response = self.client.post(f"{BASE}/lay-lai/page/{page.pk}", follow=True)
        self.assertContains(response, "Đã có Trang thử khác")

    def test_link_survives_rename(self):
        target = self.make(title="Tên cũ")
        source = self.make(title="Trang nguồn", body=f"Xem [[tên cũ]] và [[{self.fw.name}]]")
        self.save(f"{BASE}/trang/{target.pk}/sua", title="Tên mới", base="1")
        html = self.client.get(source.get_absolute_url()).content.decode()
        self.assertIn(f'href="{target.get_absolute_url()}"', html)
        self.assertIn(f'href="{BASE}/thiet-bi/{self.fw.pk}"', html)
        self.assertContains(self.client.get(target.get_absolute_url()), "Trang nguồn")
        self.assertContains(self.client.get(f"{BASE}/thiet-bi/{self.fw.pk}"), "Trang nguồn")

    def test_note_for_a_device(self):
        form = self.client.get(f"{BASE}/them?thiet-bi={self.fw.pk}")
        self.assertContains(form, f"Ghi chú {self.fw.name}")
        self.make(device=str(self.fw.pk), body="Gọi tổng đài trước")
        response = self.client.get(f"{BASE}/thiet-bi/{self.fw.pk}")
        self.assertContains(response, "Gọi tổng đài trước")

    def test_trash_is_emptied_after_30_days(self):
        page = self.make()
        self.client.post(f"{BASE}/xoa/page/{page.pk}")
        self.assertContains(self.client.get(f"{BASE}/da-xoa"), "Trang thử")
        index.remove_expired()
        self.assertTrue(Page.objects.filter(pk=page.pk).exists())
        Page.objects.filter(pk=page.pk).update(deleted_at=timezone.now() - timedelta(days=31))
        self.assertNotContains(self.client.get(f"{BASE}/da-xoa"), "Trang thử")
        index.remove_expired()
        self.assertFalse(Page.objects.filter(pk=page.pk).exists())

    def test_wrong_addresses(self):
        for url in ("xoa/page/abc", "xoa/task/1", "lay-lai/document/1", "ai/task/1", "ai/page/0"):
            with self.subTest(url=url):
                self.assertEqual(self.client.post(f"{BASE}/{url}").status_code, 404)

    def test_needs_sign_in(self):
        self.client.logout()
        for url in ("", "/them", "/tai-len", "/xuat", "/da-xoa", f"/thiet-bi/{self.fw.pk}"):
            self.assertEqual(self.client.get(BASE + url).status_code, 302)


def docx(body, extra=None, head=""):
    space = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    text = f'{head}<w:document xmlns:w="{space}"><w:body>{body}</w:body></w:document>'
    out = BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", text)
        for name, content in (extra or {}).items():
            archive.writestr(name, content)
    return out.getvalue()


def line(text):
    return f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"


def xlsx(rows):
    out = BytesIO()
    with xlsxwriter.Workbook(out) as book:
        sheet = book.add_worksheet("Danh sách")
        for number, row in enumerate(rows):
            sheet.write_row(number, 0, row)
    return out.getvalue()


def pdf(*pages):
    from weasyprint import HTML

    html = "".join(f'<p style="page-break-after:always">{page}</p>' for page in pages)
    return HTML(string=html).write_pdf()


class DocumentTests(WorkTestCase):
    def send(self, content, name="tai-lieu.txt", **extra):
        if isinstance(content, str):
            content = content.encode()
        data = {"file": SimpleUploadedFile(name, content)} | extra
        return self.client.post(f"{BASE}/tai-len", data, follow=True)

    def test_every_kind_is_read_and_found(self):
        table = "<w:tbl><w:tr><w:tc>{}</w:tc><w:tc>{}</w:tc></w:tr></w:tbl>"
        files = {
            "a.txt": "Hướng dẫn đầu ghi Alpha".encode("utf-16"),
            "b.md": "# Hướng dẫn đầu ghi Alpha",
            "c.docx": docx(line("Hướng dẫn") + table.format(line("đầu ghi"), line("Alpha"))),
            "d.xlsx": xlsx([["Hướng dẫn", "đầu ghi"], ["Alpha", 5]]),
            "e.pdf": pdf("Trang đầu", "Hướng dẫn đầu ghi Alpha"),
        }
        for name, content in files.items():
            with self.subTest(name=name):
                self.assertContains(self.send(content, name), "Alpha")
        self.assertCountEqual(titles("huong dan dau ghi alpha"), files)
        entry = next(e for e in index.search("alpha dau ghi")[0] if e.title == "e.pdf")
        self.assertEqual(entry.label, "Trang 2")

    def test_secret_in_document_is_hidden_but_file_kept(self):
        response = self.send(xlsx([["Máy", "Mật khẩu"], ["NAS", "HoaSen88"]]), "may.xlsx")
        self.assertContains(response, "Đã ẩn 1 chỗ")
        self.assertNotContains(response, "HoaSen88")
        self.assertEqual(titles("hoasen88"), [])
        document = Document.objects.get()
        file = self.client.get(f"{BASE}/tai-lieu/{document.pk}/file")
        self.assertIn("attachment", file["Content-Disposition"])
        self.assertEqual(file["Content-Type"], "application/octet-stream")
        self.assertEqual(b"".join(file.streaming_content)[:2], b"PK")

    def test_refused_files(self):
        bomb = docx(line("x"), {"word/to.xml": b"0" * (extract.MAX_UNPACKED + 1)})
        entity = '<!DOCTYPE a [<!ENTITY b "c">]>'
        cases = [
            ("a.exe", b"MZ", "Chỉ nhận"),
            ("a.docm", docx(line("x")), "Chỉ nhận"),
            ("a.pdf", b"khong phai", "không đúng loại"),
            ("a.docx", b"PKhong", "Không mở được"),
            ("a.docx", xlsx([["x"]]), "không đúng loại"),
            ("a.docx", docx(line("x"), {"word/vbaProject.bin": b"x"}), "macro"),
            ("a.docx", docx(line("x"), head=entity), "cấu trúc lạ"),
            ("a.docx", bomb, "quá lớn"),
            ("a.txt", b"\xff\xfa\x00abc", "UTF-8"),
            ("a.txt", b"abc\x00def", "không phải file chữ"),
            ("a.txt", b"", "rỗng"),
        ]  # fmt: skip
        for name, content, message in cases:
            with self.subTest(name=name, message=message):
                self.assertContains(self.send(content, name), message)
        self.assertFalse(Document.objects.exists())

    def test_locked_and_scanned_pdf(self):
        from pypdf import PdfReader, PdfWriter

        writer = PdfWriter(PdfReader(BytesIO(pdf("Bí mật"))))
        writer.encrypt("abc")
        locked = BytesIO()
        writer.write(locked)
        self.assertContains(self.send(locked.getvalue(), "khoa.pdf"), "đặt mật khẩu")
        self.assertContains(self.send(pdf(""), "quet.pdf"), "Không đọc được chữ nào")
        self.assertEqual(titles("quet.pdf"), ["quet.pdf"])

    def test_accents_from_a_mac(self):
        name = unicodedata.normalize("NFD", "Đầu ghi.txt")
        self.send(unicodedata.normalize("NFD", "Hướng dẫn"), name)
        self.assertEqual(titles("huong dan"), ["Đầu ghi.txt"])

    def test_same_file_twice(self):
        self.send("một", "a.txt")
        self.assertContains(self.send("một", "b.txt"), "đã có, tên là a.txt")
        self.assertEqual(Document.objects.count(), 1)

    def test_delete_restore_expire(self):
        self.send("Nội dung Beta", "a.txt")
        document = Document.objects.get()
        self.client.post(f"{BASE}/xoa/document/{document.pk}")
        self.assertEqual(titles("beta"), [])
        self.client.post(f"{BASE}/lay-lai/document/{document.pk}")
        self.assertEqual(titles("beta"), ["a.txt"])
        Document.objects.update(deleted_at=timezone.now() - timedelta(days=31))
        index.remove_expired()
        self.assertFalse(Document.objects.exists())
        self.assertFalse(default_storage.exists(document.file))

    def test_reader_cannot_see_secrets_or_run_wild(self):
        seen = {}

        def spy(command, **options):
            seen.update(options, command=command)
            return subprocess.CompletedProcess(command, -9, b"", b"")

        with mock.patch("brain.documents.subprocess.run", spy):
            self.assertContains(self.send("x", "a.txt"), "Không đọc được file này")
        self.assertEqual(seen["env"], {"LANG": "C.UTF-8"})
        self.assertEqual(seen["command"][:2], [sys.executable, "-I"])
        timeout = subprocess.TimeoutExpired("x", 1)
        with mock.patch("brain.documents.subprocess.run", side_effect=timeout):
            self.assertContains(self.send("x", "a.txt"), "quá phức tạp")
        # Lượt đọc phải được trả lại sau khi hỏng.
        self.assertContains(self.send("x", "a.txt"), "Đã lưu a.txt")

    def test_long_file_is_cut(self):
        with mock.patch.object(extract, "MAX_CHARS", 7000):
            result = extract.read("txt", ("dòng chữ\n" * 2000).encode())
        self.assertTrue(result["cut"])
        self.assertEqual([part["label"] for part in result["parts"]], ["Phần 1", "Phần 2"])
        json.dumps(result)

    def test_export_needs_code(self):
        self.send("Nội dung Gamma", "a.txt")
        Page.objects.create(title="CON: a/b", body="Thân trang")
        self.assertContains(self.client.post(f"{BASE}/xuat", {"code": "000000"}), "chưa đúng")
        self.clear_wait()
        AppDevice.objects.update(last_t=-1)
        response = self.client.post(f"{BASE}/xuat", {"code": code_for(self.device)})
        with zipfile.ZipFile(BytesIO(b"".join(response.streaming_content))) as archive:
            self.assertIn("trang/CON- a-b.md", archive.namelist())
            self.assertIn("Gamma", archive.read("tai-lieu.md").decode())
            self.assertIn(self.fw.name, archive.read("thiet-bi.md").decode())
        self.assertTrue(AuditEvent.objects.filter(action="export").exists())


class ReaderProcessTests(SimpleTestCase):
    def test_runs_alone(self):
        result = documents.extract("txt", "xin chào".encode())
        self.assertEqual(result["parts"], [{"label": "Phần 1", "text": "xin chào"}])
