from datetime import date, time, timedelta

from django.db import DatabaseError, transaction

from audit.models import AuditEvent
from plans.models import Procedure
from reports.figures import Report
from work.models import Task, TaskNote
from work.views import period_range

from .helpers import WorkTestCase


class QuickTests(WorkTestCase):
    def test_three_fields_are_enough(self):
        form = self.quick()
        page = self.client.post("/ghi-nhanh", form)
        self.assertRedirects(page, "/cong-viec")
        task = Task.objects.get()
        self.assertTrue(task.is_closed)
        self.assertEqual(
            (task.device, task.site, task.assignee, task.worked_on),
            (self.fw, self.hq, self.user, self.today),
        )
        self.assertContains(self.client.get("/cong-viec"), "VPN mất kết nối")

    def test_missing_fields_are_named_and_input_is_kept(self):
        page = self.client.post("/ghi-nhanh", {"title": "", "done": "on", "result": "Đã thử"})
        for text in (
            "Chọn một loại việc",
            "hoặc chọn Không gắn thiết bị",
            "Ghi nội dung",
            "Đã thử",
        ):
            self.assertContains(page, text)
        self.assertFalse(Task.objects.exists())

    def test_htmx_gets_fragment_then_redirect(self):
        headers = {"HX-Request": "true"}
        page = self.client.post("/ghi-nhanh", self.quick(kind=""), headers=headers)
        self.assertNotContains(page, "<html")
        self.assertContains(page, "Chọn một loại việc")
        page = self.client.post("/ghi-nhanh", self.quick(), headers=headers)
        self.assertEqual(page.headers["HX-Redirect"], "/cong-viec")

    def test_from_device_page_returns_there(self):
        url = f"/ghi-nhanh?thiet-bi={self.fw.pk}"
        self.assertContains(self.client.get(url), f'<option value="{self.fw.pk}" selected>')
        self.assertRedirects(self.client.post(url, self.quick()), self.fw.get_absolute_url())

    def test_without_device_keeps_chosen_site(self):
        self.client.post("/ghi-nhanh", self.quick(device="0", site=self.branch.pk))
        task = Task.objects.get()
        self.assertEqual((task.device, task.site), (None, self.branch))

    def test_unfinished_and_planned_work(self):
        self.client.post("/ghi-nhanh", self.quick(done=""))
        self.assertEqual(Task.objects.get().state, "dang-lam")
        tomorrow = self.today + timedelta(days=1)
        page = self.client.post("/ghi-nhanh", self.quick(day=tomorrow.isoformat()))
        self.assertContains(page, "không thể sau hôm nay")
        self.client.post("/ghi-nhanh", self.quick(day=tomorrow.isoformat(), done=""))
        self.assertEqual(Task.objects.latest("id").state, "chua-lam")

    def test_retired_device_cannot_be_chosen(self):
        self.fw.is_active = False
        self.fw.save()
        page = self.client.post("/ghi-nhanh", self.quick())
        self.assertContains(page, "không có trong danh sách")

    def test_too_long_and_strange_values(self):
        page = self.client.post(
            "/ghi-nhanh", self.quick(title="a" * 201, start_time="25:00", day="x", site="abc")
        )
        for text in ("Dài quá 200 ký tự", "Giờ không đúng", "Ngày không đúng"):
            self.assertContains(page, text)


class TaskTests(WorkTestCase):
    def edit(self, **extra):
        return {
            "kind": "check",
            "device": str(self.fw.pk),
            "title": "Kiểm tra tường lửa",
            "due_on": self.today.isoformat(),
        } | extra

    def test_save_then_close(self):
        task = self.add_task()
        self.client.post(
            task.get_absolute_url(),
            self.edit(start_time="23:30", end_time="00:15", overnight="on", result="Tốt"),
        )
        task.refresh_from_db()
        self.assertEqual((task.state, task.minutes), ("dang-lam", 45))
        page = self.client.post(
            task.get_absolute_url(), self.edit(result="Rất tốt", chot="1"), follow=True
        )
        self.assertContains(page, "Đã chốt việc")
        task.refresh_from_db()
        self.assertEqual((task.is_closed, task.worked_on), (True, self.today))

    def seen(self, task):
        return self.client.get(task.get_absolute_url()).context["form"]["seen"].value()

    def test_second_person_is_told_what_the_first_wrote(self):
        """QA-64."""
        task = self.add_task()
        url, mark = task.get_absolute_url(), self.seen(task)
        self.client.post(url, self.edit(seen=mark, result="Hà Nội: đã thay dây"))
        late = self.edit(seen=mark, result="Đà Nẵng: đã gọi hãng")
        page = self.client.post(url, late | {"chot": "1"})
        self.assertContains(page, "Người khác vừa đổi ô này thành: Hà Nội: đã thay dây")
        self.assertContains(page, "Đà Nẵng: đã gọi hãng</textarea>")
        task.refresh_from_db()
        self.assertEqual((task.result, task.is_closed), ("Hà Nội: đã thay dây", False))
        self.client.post(url, late | {"seen": page.context["form"]["seen"].value()})
        task.refresh_from_db()
        self.assertEqual(task.result, "Đà Nẵng: đã gọi hãng")

    def test_box_only_the_first_person_changed_is_kept(self):
        task = self.add_task()
        url, mark = task.get_absolute_url(), self.seen(task)
        day = (self.today + timedelta(days=3)).isoformat()
        first = {"due_on": day, "device": "0", "site": self.branch.pk, "start_time": "08:00"}
        self.client.post(url, self.edit(seen=mark, **first))
        body = {"site": self.hq.pk, "result": "Dòng một\r\nDòng hai"}
        self.client.post(url, self.edit(seen=mark, **body))
        task.refresh_from_db()
        self.assertEqual((task.due_on.isoformat(), task.device), (day, None))
        self.assertEqual((task.site, task.start_time), (self.branch, time(8)))
        self.assertEqual(task.result.splitlines(), ["Dòng một", "Dòng hai"])

    def test_broken_mark_is_ignored(self):
        task = self.add_task()
        for mark in ("", "la", "[1]", '{"result": 5}', "null"):
            with self.subTest(mark=mark):
                self.client.post(task.get_absolute_url(), self.edit(seen=mark, result=f"x{mark}"))
                task.refresh_from_db()
                self.assertTrue(task.result.startswith("x"))

    def test_error_does_not_change_title_or_data(self):
        task = self.add_task()
        page = self.client.post(task.get_absolute_url(), self.edit(title="Tên khác", due_on=""))
        self.assertContains(page, "Chọn ngày")
        self.assertContains(page, "<h1>Kiểm tra tường lửa</h1>")
        task.refresh_from_db()
        self.assertEqual(task.title, "Kiểm tra tường lửa")

    def test_closed_task_cannot_change_from_the_site(self):
        task = self.add_task(closed=True)
        page = self.client.post(
            task.get_absolute_url(), self.edit(title="Sửa lén", chot="1"), follow=True
        )
        self.assertContains(page, "Việc đã chốt nên không sửa được")
        task.refresh_from_db()
        self.assertEqual(task.title, "Kiểm tra tường lửa")
        self.assertNotContains(page, 'name="title"')

    def test_database_refuses_changes_after_closing(self):
        task = self.add_task(closed=True)
        note = TaskNote.objects.create(task=task, author=self.user, text="x")
        for change in (
            lambda: Task.objects.filter(pk=task.pk).update(title="Sửa lén"),
            lambda: Task.objects.filter(pk=task.pk).update(closed_at=None),
            lambda: Task.objects.filter(pk=task.pk)._raw_delete("default"),
            lambda: TaskNote.objects.filter(pk=note.pk).update(text="Sửa lén"),
            lambda: TaskNote.objects.filter(pk=note.pk).delete(),
        ):
            with self.assertRaises(DatabaseError), transaction.atomic():
                change()
        task.refresh_from_db()
        self.assertEqual(task.title, "Kiểm tra tường lửa")

    def test_notes_are_added_and_logged(self):
        task = self.add_task(closed=True)
        self.client.post(task.get_absolute_url(), {"text": "Đã theo dõi thêm\n1 ngày"})
        self.assertContains(self.client.get(task.get_absolute_url()), "Đã theo dõi thêm<br>1 ngày")
        self.assertTrue(
            AuditEvent.objects.filter(action="create", object_type="ghi bổ sung").exists()
        )
        page = self.client.post(task.get_absolute_url(), {"text": " "})
        self.assertContains(page, "Ghi nội dung bổ sung")
        self.assertEqual(task.notes.count(), 1)

    def test_history_keeps_site_after_device_moves(self):
        task = self.add_task(closed=True)
        opened = self.add_task("Còn mở")
        self.fw.site = self.branch
        self.fw.save()
        self.client.post(opened.get_absolute_url(), self.edit(title="Còn mở"))
        opened.refresh_from_db()
        task.refresh_from_db()
        self.assertEqual((task.site, opened.site), (self.hq, self.hq))

    def test_retired_device_stays_on_open_task(self):
        task = self.add_task()
        self.fw.is_active = False
        self.fw.save()
        self.client.post(task.get_absolute_url(), self.edit(chot="1"))
        task.refresh_from_db()
        self.assertEqual((task.is_closed, task.device), (True, self.fw))

    def test_site_with_tasks_cannot_be_deleted(self):
        self.add_task(device=None, site=self.branch)
        page = self.client.post(f"/dia-diem/{self.branch.pk}/xoa", follow=True)
        self.assertContains(page, "nên chưa xoá được")

    def test_minutes(self):
        task = Task(start_time=time(9, 10), end_time=time(9, 35))
        self.assertEqual(task.minutes, 25)
        self.assertIsNone(Task(start_time=time(9, 10)).minutes)

    def test_content_is_escaped(self):
        task = self.add_task("<b>x</b>", result="<script>1</script>", closed=True)
        for path in (
            "/cong-viec",
            task.get_absolute_url(),
            self.fw.get_absolute_url(),
            "/tim?tim=x",
        ):
            page = self.client.get(path)
            self.assertNotContains(page, "<b>x</b>")
            self.assertNotContains(page, "<script>1")


class LookupTests(WorkTestCase):
    def setUp(self):
        super().setUp()
        self.sw = self.add_device("SW-KHO", kind="switch", site=self.branch, serial="S-99")
        day = timedelta(days=1)
        self.add_task("Đang chờ", due_on=self.today)
        self.add_task("Trễ hạn", due_on=self.today - day)
        self.add_task("Đang dở", due_on=self.today, is_started=True)
        old = self.add_task(
            "Thay nguồn", kind="repair", device=self.sw, site=self.branch,
            worked_on=self.today - 800 * day, result="Đổi adapter", closed=True,
        )  # fmt: skip
        TaskNote.objects.create(task=old, author=self.user, text="Bảo hành trả lại nguồn cũ")

    def names(self, query):
        page = self.client.get(f"/cong-viec?{query}")
        return {t.title for t in page.context["page"]}

    def test_filters(self):
        every = {"Đang chờ", "Trễ hạn", "Đang dở", "Thay nguồn"}
        old = (self.today - timedelta(days=800)).isoformat()
        for query, expected in {
            "": every,
            "tim=sw-kho": {"Thay nguồn"},
            "tim=S-99": {"Thay nguồn"},
            "tim=adapter+chi": {"Thay nguồn"},
            "tim=trả+lại": {"Thay nguồn"},
            "loai=repair": {"Thay nguồn"},
            f"thiet-bi={self.sw.pk}": {"Thay nguồn"},
            f"dia-diem={self.branch.pk}": {"Thay nguồn"},
            "trang-thai=qua-han": {"Trễ hạn"},
            "trang-thai=dang-lam": {"Đang dở"},
            "trang-thai=chua-lam": {"Đang chờ"},
            "trang-thai=da-chot": {"Thay nguồn"},
            f"thoi-gian=tu-chon&tu={old}&den={old}": {"Thay nguồn"},
            f"thoi-gian=tu-chon&tu={self.today}": {"Đang chờ", "Đang dở"},
            "thoi-gian=tu-chon&tu=sai&den=": every,
            "loai=x&thiet-bi=x&trang-thai=x&thoi-gian=x&trang=x": every,
            "tim=%00": every,
        }.items():
            with self.subTest(query):
                self.assertEqual(self.names(query), expected)

    def test_header_search_finds_devices_and_tasks(self):
        page = self.client.get("/tim?tim=sw-kho")
        self.assertContains(page, "Thay nguồn")
        self.assertContains(page, self.sw.get_absolute_url())
        self.assertEqual(self.client.get("/tim").status_code, 200)

    def test_device_page_shows_history(self):
        page = self.client.get(self.sw.get_absolute_url())
        self.assertContains(page, "Lịch sử: 1 việc")
        self.assertContains(page, "Đổi adapter")

    def test_period_edges(self):
        day = date(2026, 12, 23)
        self.assertEqual(period_range("thang", day), (date(2026, 12, 1), date(2026, 12, 31)))
        self.assertEqual(period_range("quy", day), (date(2026, 10, 1), date(2026, 12, 31)))
        self.assertEqual(period_range("nam", day), (date(2026, 1, 1), date(2026, 12, 31)))
        self.assertEqual(
            period_range("quy", date(2028, 2, 29)), (date(2028, 1, 1), date(2028, 3, 31))
        )

    def test_pages_need_login(self):
        self.client.post("/dang-xuat")
        for path in ("/cong-viec", "/ghi-nhanh", "/tim?tim=a", "/cong-viec/1", "/them"):
            self.assertEqual(self.client.get(path).status_code, 302, path)


class CancelTests(WorkTestCase):
    def cancel(self, task, reason="Tạo nhầm"):
        return self.client.post(f"/cong-viec/{task.pk}/huy", {"reason": reason}, follow=True)

    def test_cancelled_work_is_kept_but_not_counted(self):
        task = self.add_task(title="Việc thừa")
        self.assertContains(self.client.get(task.get_absolute_url()), "Không làm việc này")
        page = self.cancel(task, "  Tạo   nhầm ")
        self.assertContains(page, "Lý do huỷ")
        task.refresh_from_db()
        self.assertEqual(
            (task.state, task.cancel_reason, task.worked_on), ("da-huy", "Tạo nhầm", None)
        )
        for url in ("/cong-viec", "/cong-viec?trang-thai=da-chot", "/hom-nay", "/tim?tim=thừa"):
            self.assertNotContains(self.client.get(url), "Việc thừa")
        self.assertContains(self.client.get("/cong-viec?trang-thai=da-huy"), "Việc thừa")
        self.assertEqual(Report(self.today, today=self.today).total, 0)
        self.assertIn("lý do huỷ", AuditEvent.objects.first().summary)

    def test_reason_is_required_and_closed_work_stays(self):
        task = self.add_task()
        self.assertContains(self.cancel(task, " "), "Ghi lý do")
        self.assertContains(self.cancel(task, "a" * 301), "Dài quá 300 ký tự")
        task.refresh_from_db()
        self.assertEqual(task.state, "chua-lam")
        task.close(self.user)
        self.assertContains(self.cancel(task), "đã được chốt hoặc huỷ")
        task.refresh_from_db()
        self.assertEqual(task.state, "da-chot")

    def test_required_steps_do_not_block_and_database_locks(self):
        task = self.add_task()
        task.copy_steps(Procedure.objects.first().current)
        self.cancel(task)
        task.refresh_from_db()
        self.assertEqual(task.state, "da-huy")
        with self.assertRaises(DatabaseError), transaction.atomic():
            Task.objects.filter(pk=task.pk).update(cancel_reason="", closed_at=None)
        self.assertEqual(self.client.get(f"/cong-viec/{task.pk}/huy").status_code, 405)


class OvernightTests(WorkTestCase):
    def test_backwards_hours_need_a_tick(self):
        form = self.quick(start_time="09:30", end_time="09:00")
        self.assertNotContains(self.client.get("/ghi-nhanh"), "qua nửa đêm")
        page = self.client.post("/ghi-nhanh", form)
        self.assertContains(page, "Nhỏ hơn giờ bắt đầu")
        self.assertContains(page, 'name="overnight"')
        self.assertFalse(Task.objects.exists())
        self.client.post(
            "/ghi-nhanh", form | {"start_time": "23:00", "end_time": "01:00", "overnight": "on"}
        )
        self.assertEqual(Task.objects.get().minutes, 120)

    def test_saved_overnight_work_keeps_its_tick(self):
        task = self.add_task(start_time=time(23), end_time=time(1))
        self.assertContains(
            self.client.get(task.get_absolute_url()),
            '<input type="checkbox" name="overnight" id="id_overnight" checked>',
            html=True,
        )
