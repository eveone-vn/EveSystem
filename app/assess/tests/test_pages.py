import zipfile
from datetime import timedelta
from io import BytesIO

from django.utils import timezone
from lxml import etree

from audit.models import AuditEvent
from changes.models import Change
from diagram.models import Zone
from plans.models import Plan
from work.models import Task

from .. import design
from ..models import Choice, LifeEnd, Made, Need, Rulebook, Score, Statement
from ..study import Study, score_line
from .helpers import AssessTestCase

HOME = "/so-do/danh-gia"
PAGES = (HOME, f"{HOME}/so-do", f"{HOME}/so-do?xem=nay", f"{HOME}/thiet-bi", f"{HOME}/lo-trinh")


class PageTests(AssessTestCase):
    def url(self, path):
        return f"{HOME}/{path}"

    def choose(self, **data):
        return self.client.post(self.url(f"chon/{self.hq.pk}"), data)

    def study(self):
        return Study(self.hq)

    def test_pages_open(self):
        for page in PAGES:
            with self.subTest(page=page):
                answer = self.client.get(page)
                self.assertContains(answer, "Đánh giá hệ thống, Trụ sở")
                self.assertContains(answer, "không thay cho chứng nhận ISO")
        self.assertContains(self.client.get("/so-do"), f'href="{HOME}?dia-diem={self.hq.pk}"')

    def test_empty_site_and_no_site(self):
        for page in PAGES:
            answer = self.client.get(page, {"dia-diem": self.branch.pk})
            self.assertContains(answer, "Chưa có thiết bị nào ở địa điểm này")

    def test_results_show_evidence_source_and_fix(self):
        page = self.client.get(HOME)
        self.assertContains(page, "Chỉ có FPT của FW-TRUSO, 400 Mbps")
        self.assertContains(page, "TCVN 14423:2026")
        self.assertContains(page, f"thiet-bi?dia-diem={self.hq.pk}#muc-internet-2")
        self.assertContains(page, self.url(f"khai/{self.hq.pk}/khoa"))

    def test_only_super_admin_sees_the_tab(self):
        self.set_admin(False)
        self.assertNotContains(self.client.get("/so-do"), "danh-gia")
        self.assertEqual(self.client.get(HOME).status_code, 403)

    # ---- Phương án

    def test_choose_plan_then_change_items(self):
        full = self.study()
        self.assertEqual(full.choice.tier, Choice.Tier.BALANCED)
        answer = self.choose(**{"phuong-an": "1", "ve": "danh-gia-lo-trinh"})
        self.assertRedirects(answer, f"{HOME}/lo-trinh?dia-diem={self.hq.pk}")
        saving = self.study()
        self.assertEqual(saving.choice.tier, 1)
        self.assertLess(saving.after.points, full.after.points)
        self.choose(**{"hang-muc": "internet-2"})
        study = self.study()
        self.assertIn("internet-2", study.keys)
        self.assertEqual(study.changes, 1)
        self.assertGreater(study.after.points, saving.after.points)
        self.choose(**{"phuong-an": "1"})
        self.assertEqual(self.study().changes, 0)

    def test_bad_choices_change_nothing(self):
        before = self.study().keys
        for data in ({}, {"phuong-an": "9"}, {"phuong-an": "x"}, {"hang-muc": "'; drop"}):
            self.assertEqual(self.choose(**data).status_code, 302)
        self.assertEqual(self.study().keys, before)
        self.assertRedirects(self.choose(ve="https://xau.vn"), f"{HOME}?dia-diem={self.hq.pk}")

    def test_price_is_typed_by_hand_and_summed(self):
        self.choose(**{"hang-muc": "internet-2", "gia": "12.500.000 đ"})
        page = self.client.get(self.url("thiet-bi"))
        self.assertContains(page, 'value="12.500.000"')
        self.assertContains(page, "Tổng: 12.500.000 đồng, còn")
        self.choose(**{"hang-muc": "internet-2", "gia": "9" * 15})
        self.assertEqual(self.study().choice.prices["internet-2"], 10**12)
        for text in ("1500000.00", "1.500.000,5", "1,500,000 VND", " 1 500 000 "):
            self.choose(**{"hang-muc": "internet-2", "gia": text})
            self.assertEqual(self.study().choice.prices["internet-2"], 1_500_000, text)
        for text in ("1,5 triệu", "-5", "9" * 40, "1.50.000"):
            page = self.client.post(
                f"{HOME}/chon/{self.hq.pk}", {"hang-muc": "internet-2", "gia": text}, follow=True
            )
            self.assertContains(page, "Đơn giá chưa lưu")
            self.assertEqual(self.study().choice.prices["internet-2"], 1_500_000, text)
        self.choose(**{"hang-muc": "internet-2", "gia": ""})
        self.assertEqual(self.study().choice.prices, {})

    # ---- Sơ đồ

    def test_picture_adds_new_boxes_and_wires(self):
        now, _ = design.build(self.study(), False)
        later, panels = design.build(self.study(), True)
        titles = {row["title"]: row for row in later.nodes}
        self.assertIn("Tường lửa thứ hai", titles)
        self.assertEqual(titles["Tường lửa thứ hai"]["state"], "Thêm")
        self.assertEqual(titles["Internet thứ hai"]["y"], titles["Internet"]["y"])
        self.assertGreater(len(later.edges), len(now.edges))
        self.assertTrue(any(row["level"] == "ok" for row in later.edges))
        self.assertFalse(any(row["level"] for row in now.edges))
        self.assertEqual(len({row["id"] for row in later.nodes}), len(later.nodes))
        ends = {row["id"] for row in later.nodes}
        self.assertTrue(all({row["a"], row["b"]} <= ends for row in later.edges))
        spots = [(row["x"], row["y"]) for row in later.nodes]
        self.assertEqual(len(set(spots)), len(spots))
        self.assertTrue(any(panel.is_new and panel.items for panel in panels))
        states = {row["title"]: row["state"] for row in now.nodes}
        self.assertIn("Cần sửa", states["FW-TRUSO"])

    def test_dropped_item_leaves_the_picture(self):
        self.choose(**{"hang-muc": "tuong-lua-2"})
        later, _ = design.build(self.study(), True)
        self.assertNotIn("Tường lửa thứ hai", [row["title"] for row in later.nodes])

    def test_zone_table(self):
        self.assertEqual({row["now"].text for row in design.zones(self.study())}, {"Chưa rõ"})
        self.zone("LAN", Zone.Trust.USER)
        rows = {row["title"]: row for row in design.zones(self.study())}
        self.assertEqual(rows["Người dùng"]["now"].text, "Đã có")
        self.assertEqual(rows["DMZ"]["now"].text, "Chưa có")
        self.assertEqual(rows["DMZ"]["later"].text, "Thêm")

    # ---- Phiếu nhu cầu, khai tay

    def test_need_form_starts_from_inventory(self):
        Need.objects.all().delete()
        self.add_device("CAM-01", kind="camera")
        page = self.client.get(self.url(f"nhu-cau/{self.hq.pk}"))
        self.assertEqual(page.context["form"].initial["cameras"], 1)
        data = {"people": 85, "growth": 20, "cameras": 16, "aps": 8, "pause": "gio", "rank": 2}
        self.assertEqual(self.client.post(self.url(f"nhu-cau/{self.hq.pk}"), data).status_code, 302)
        self.assertEqual(Need.objects.get().people, 85)
        self.assertEqual(Score.objects.filter(site=self.hq).count(), 1)
        page = self.client.post(self.url(f"nhu-cau/{self.hq.pk}"), data | {"people": -4})
        self.assertEqual(page.status_code, 200)
        self.assertTrue(page.context["form"].errors)

    def test_statement_is_dated_signed_and_can_be_removed(self):
        address = self.url(f"khai/{self.hq.pk}/khoa")
        today = timezone.localdate()
        data = {"is_good": "1", "text": "Snapshot khoá 14 ngày trên NAS", "on": today.isoformat()}
        self.assertEqual(self.client.post(address, data).status_code, 302)
        row = Statement.objects.get()
        self.assertEqual((row.user, row.is_good), (self.user, True))
        self.assertContains(self.client.get(HOME), "Snapshot khoá 14 ngày")
        late = data | {"on": (today + timedelta(days=1)).isoformat()}
        self.assertContains(self.client.post(address, late), "không được ở tương lai")
        self.assertContains(self.client.post(address, data | {"text": ""}), "Ghi bằng chứng")
        self.client.post(address, {"bo": "1"})
        self.assertFalse(Statement.objects.exists())

    def test_cannot_state_what_evesystem_sees_itself(self):
        for key in ("net2", "khong-co"):
            answer = self.client.get(self.url(f"khai/{self.hq.pk}/{key}"))
            self.assertEqual(answer.status_code, 404)

    # ---- Bộ tiêu chí, vòng đời

    def rules(self, **changes):
        page = self.client.get(self.url("bo-tieu-chi"))
        data = {name: field.initial for name, field in page.context["form"].fields.items()}
        data = {name: "on" if value is True else value for name, value in data.items()} | changes
        return {
            name: value for name, value in data.items() if value is not None and value is not False
        }

    def test_rules_keep_only_what_differs(self):
        self.client.post(self.url("bo-tieu-chi"), self.rules())
        book = Rulebook.load()
        self.assertEqual((book.weights, book.factors, book.off), ({}, {}, []))
        data = self.rules(**{"nhom-kien": 40, "so-tuong-lua": 2, "dung-net2": None})
        self.client.post(self.url("bo-tieu-chi"), data)
        book = Rulebook.load()
        self.assertEqual(book.weights, {"kien": 40})
        self.assertEqual((book.factors, book.off), ({"tuong-lua": 2}, ["net2"]))
        self.assertNotIn("internet-2", self.study().keys)
        self.client.post(self.url("bo-tieu-chi"), {"mac-dinh": "1"})
        self.assertEqual(Rulebook.load().off, [])

    def test_rules_refuse_out_of_range(self):
        for changes in ({"so-cong-suat": 0}, {"so-tai-o": "nan"}, {"nhom-kien": 101}):
            page = self.client.post(self.url("bo-tieu-chi"), self.rules(**changes))
            self.assertTrue(page.context["form"].errors, changes)
        zeros = {f"nhom-{key}": 0 for key in ("kien", "vung", "vong", "may", "bak", "dien", "qt")}
        page = self.client.post(self.url("bo-tieu-chi"), self.rules(**zeros))
        self.assertContains(page, "Cần ít nhất một nhóm")
        self.assertFalse(Rulebook.objects.exists())

    def test_life_table(self):
        data = {"vendor": "Hãng A", "model": "X100", "ends_on": "2030-01-31"}
        data |= {"source": "https://example.com/x100", "note": ""}
        self.assertEqual(self.client.post(self.url("vong-doi/them"), data).status_code, 302)
        row = LifeEnd.objects.get(vendor="Hãng A")
        self.assertContains(self.client.get(self.url("vong-doi")), "X100")
        page = self.client.post(self.url("vong-doi/them"), data | {"vendor": "HÃNG A"})
        self.assertEqual(page.status_code, 200)
        for source in ("javascript:alert(1)", "ftp://a.vn/x", ""):
            page = self.client.post(self.url("vong-doi/them"), data | {"source": source})
            self.assertTrue(page.context["form"].errors)
        self.client.post(self.url(f"vong-doi/{row.pk}/xoa"))
        self.assertFalse(LifeEnd.objects.filter(vendor="Hãng A").exists())

    # ---- Lộ trình

    def test_make_work_once(self):
        address = self.url(f"tao-viec/{self.hq.pk}")
        self.client.post(address)
        study = self.study()
        self.assertEqual(Made.objects.count(), len(study.keys))
        self.assertEqual(Task.objects.count() + Plan.objects.count(), len(study.keys))
        due = {task.due_on - timezone.localdate() for task in Task.objects.all()}
        self.assertLessEqual({day.days for day in due}, {30, 90, 365})
        change = Change.objects.first()
        self.assertIsNone(change.approved_at)
        self.assertTrue(change.devices.exists() and change.task)
        before = Task.objects.count(), Change.objects.count(), Plan.objects.count()
        page = self.client.post(address, follow=True)
        self.assertContains(page, "đã có việc")
        after = Task.objects.count(), Change.objects.count(), Plan.objects.count()
        self.assertEqual(before, after)

    def test_new_work_when_old_work_was_closed_long_ago(self):
        self.client.post(self.url(f"tao-viec/{self.hq.pk}"))
        made = Made.objects.exclude(task=None).filter(change=None).first()
        when = timezone.now() - timedelta(days=60)
        Task.objects.filter(pk=made.task_id).update(worked_on=when.date(), closed_at=when)
        self.client.post(self.url(f"tao-viec/{self.hq.pk}"))
        self.assertNotEqual(Made.objects.get(pk=made.pk).task_id, made.task_id)

    def test_score_line_follows_days(self):
        self.client.post(self.url(f"cham/{self.hq.pk}"))
        self.client.post(self.url(f"cham/{self.hq.pk}"))
        self.assertEqual(Score.objects.count(), 1)
        self.assertContains(self.client.get(self.url("lo-trinh")), "Mới có một ngày có điểm")
        day = timezone.localdate() - timedelta(days=30)
        Score.objects.create(site=self.hq, day=day, points=20, grade="Rủi ro cao", mark="x")
        self.assertContains(self.client.get(self.url("lo-trinh")), "assess-chart")
        line = score_line(list(self.hq.scores.order_by("day")))
        self.assertEqual([dot["x"] for dot in line], [30, 570])

    # ---- File xuất

    def test_odd_names_do_not_break_the_files(self):
        self.core.name = "SW\x0b<b>&CORE"
        self.core.save()
        for kind in ("docx", "xlsx"):
            answer = self.client.get(self.url(f"tai/{self.hq.pk}/{kind}"))
            with zipfile.ZipFile(BytesIO(b"".join(answer.streaming_content))) as box:
                for name in box.namelist():
                    etree.fromstring(box.read(name))
        self.assertNotContains(self.client.get(HOME), "<b>&CORE")

    def test_exports(self):
        self.choose(**{"hang-muc": "internet-2", "gia": "12500000"})
        self.fw.mgmt_ip = "10.9.8.7"
        self.fw.save()
        for kind in ("docx", "xlsx", "pdf"):
            answer = self.client.get(self.url(f"tai/{self.hq.pk}/{kind}"))
            content = b"".join(answer.streaming_content)
            self.assertIn(f".{kind}", answer["Content-Disposition"])
            if kind == "pdf":
                self.assertTrue(content.startswith(b"%PDF"))
                continue
            with zipfile.ZipFile(BytesIO(content)) as box:
                text = "".join(
                    box.read(name).decode() for name in box.namelist() if name.endswith(".xml")
                )
            for word in ("Nội bộ", "Thêm đường Internet thứ hai", "Threat Protection"):
                self.assertIn(word, text, kind)
            self.assertTrue("12.500.000" in text or "12500000" in text)
            self.assertNotIn("10.9.8.7", text)
        self.assertEqual(AuditEvent.objects.filter(action=AuditEvent.Action.EXPORT).count(), 3)
        self.assertEqual(self.client.get(self.url(f"tai/{self.hq.pk}/exe")).status_code, 404)
