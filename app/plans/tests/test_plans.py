from datetime import date, timedelta
from unittest import mock

from django.db import DatabaseError, IntegrityError, transaction
from django.test import SimpleTestCase

from audit.models import AuditEvent
from core import jobs
from plans import cycles, runner
from plans.models import Plan, Procedure, ProcedureVersion
from work.models import StepsLeft, Task, TaskStep
from work.tests.helpers import WorkTestCase


class CycleTests(SimpleTestCase):
    def days(self, anchor, cycle, count):
        return [cycles.occurrence(anchor, cycle, i) for i in range(count)]

    def test_month_end_does_not_drift(self):
        self.assertEqual(
            self.days(date(2027, 1, 31), "month", 4),
            [date(2027, 1, 31), date(2027, 2, 28), date(2027, 3, 31), date(2027, 4, 30)],
        )
        self.assertEqual(
            self.days(date(2028, 2, 29), "year", 5)[1:],
            [date(2029, 2, 28), date(2030, 2, 28), date(2031, 2, 28), date(2032, 2, 29)],
        )
        self.assertEqual(
            self.days(date(2026, 11, 30), "quarter", 3),
            [date(2026, 11, 30), date(2027, 2, 28), date(2027, 5, 30)],
        )

    def test_next_after_matches_a_day_by_day_search(self):
        for cycle in ("week", "month", "quarter", "year"):
            for anchor in (date(2026, 12, 23), date(2027, 1, 31), date(2028, 2, 29)):
                every = self.days(anchor, cycle, 150)
                for offset in range(-3, 900, 7):
                    day = anchor + timedelta(days=offset)
                    expected = next(d for d in every if d > day)
                    self.assertEqual(cycles.next_after(anchor, cycle, day), expected)

    def test_words(self):
        wednesday = date(2026, 12, 23)
        self.assertEqual(cycles.describe(wednesday, "week"), "Mỗi tuần, thứ Tư")
        self.assertEqual(cycles.describe(date(2027, 1, 5), "quarter"), "Mỗi quý, ngày 05")
        self.assertEqual(cycles.describe(wednesday, "year"), "Mỗi năm, ngày 23/12")
        self.assertIn("hoặc ngày cuối tháng", cycles.describe(date(2027, 1, 31), "month"))


class PlanTestCase(WorkTestCase):
    def add_plan(self, name="Kiểm tra tường lửa hằng tuần", day=None, **extra):
        day = day or self.today
        values = {
            "kind": "check", "cycle": "week", "device": self.fw, "site": self.hq,
            "anchor": day, "next_on": day, "owner": self.user, "assignee": self.user,
        }  # fmt: skip
        return Plan.objects.create(name=name, **(values | extra))

    def plan_form(self, **extra):
        return {
            "name": "Kiểm tra NAS",
            "kind": "check",
            "device": str(self.fw.pk),
            "cycle": "month",
            "next_on": self.today.isoformat(),
        } | extra


class RunnerTests(PlanTestCase):
    def test_due_task_appears_once(self):
        plan = self.add_plan()
        for _ in range(3):
            jobs.run_due()
        task = Task.objects.get(plan=plan)
        self.assertEqual(
            (task.title, task.due_on, task.device, task.site, task.assignee, task.state),
            (plan.name, self.today, self.fw, self.hq, self.user, "chua-lam"),
        )
        plan.refresh_from_db()
        self.assertEqual(plan.next_on, self.today + timedelta(days=7))
        event = AuditEvent.objects.get(action="create", object_type="việc", object_id=task.pk)
        self.assertEqual(event.actor_name, "Hệ thống")

    def test_machine_off_for_weeks_makes_every_missed_task(self):
        start = self.today - timedelta(days=24)
        self.add_plan(day=start)
        jobs.run_due()
        expected = [start + timedelta(days=7 * i) for i in range(4)]
        self.assertEqual(sorted(Task.objects.values_list("due_on", flat=True)), expected)

    def test_not_yet_due(self):
        self.add_plan(day=self.today + timedelta(days=1))
        jobs.run_due()
        self.assertFalse(Task.objects.exists())

    def test_database_refuses_second_task_for_same_day(self):
        plan = self.add_plan()
        runner.run_plan(plan.pk)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.add_task(plan=plan, plan_day=self.today)
        # Ngày tới hạn bị lùi lại, ví dụ sau khi khôi phục backup, vẫn không tạo trùng.
        Plan.objects.update(next_on=self.today)
        self.assertEqual(runner.run_plan(plan.pk), 0)

    def test_failure_rolls_back_and_other_plans_still_run(self):
        self.add_plan("A", day=self.today - timedelta(days=7))
        self.add_plan("B")
        real = Task.save

        def save(task, *args, **kwargs):
            if task.title == "A" and task.due_on == self.today:
                raise RuntimeError
            real(task, *args, **kwargs)

        with mock.patch.object(Task, "save", save):
            jobs.run_due()
        self.assertEqual([t.title for t in Task.objects.all()], ["B"])
        jobs.run_due()
        self.assertEqual(Task.objects.filter(title="A").count(), 2)

    def test_retired_device_and_paused_plan_make_nothing(self):
        self.add_plan("Tạm dừng", is_active=False)
        waiting = self.add_plan("Chờ")
        self.fw.is_active = False
        self.fw.save()
        jobs.run_due()
        self.assertFalse(Task.objects.exists())
        waiting.refresh_from_db()
        self.assertGreater(waiting.next_on, self.today)

    def test_steps_are_copied_and_stay_when_procedure_changes(self):
        procedure = Procedure.objects.get(name="Kiểm tra tường lửa")
        plan = self.add_plan(procedure=procedure)
        runner.run_plan(plan.pk)
        task = Task.objects.get()
        self.assertEqual(
            [(s.text, s.required) for s in task.steps.all()],
            [(s["text"], s["required"]) for s in procedure.current.steps],
        )
        ProcedureVersion.objects.create(
            procedure=procedure, number=2, steps=[{"text": "Mới", "required": True}]
        )
        self.assertEqual(task.steps.count(), 6)
        self.assertEqual(task.version.number, 1)


class PlanScreenTests(PlanTestCase):
    def test_add_plan_due_today_makes_task_now(self):
        page = self.client.post("/ke-hoach/them", self.plan_form(), follow=True)
        self.assertContains(page, "đã tạo việc hôm nay")
        self.assertContains(page, "Mỗi tháng, ngày")
        self.assertEqual(Task.objects.count(), 1)

    def test_errors(self):
        yesterday = (self.today - timedelta(days=1)).isoformat()
        page = self.client.post("/ke-hoach/them", {"name": "", "next_on": yesterday})
        for text in ("Nhập tên kế hoạch", "Chọn loại việc", "Chọn chu kỳ", "Chọn hôm nay"):
            self.assertContains(page, text)

    def test_edit_without_new_schedule_keeps_anchor(self):
        plan = self.add_plan(
            cycle="month", anchor=date(2026, 1, 31), next_on=self.today + timedelta(days=9)
        )
        form = self.plan_form(name="Tên mới", next_on=plan.next_on.isoformat())
        self.client.post(f"/ke-hoach/{plan.pk}/sua", form)
        plan.refresh_from_db()
        self.assertEqual((plan.name, plan.anchor), ("Tên mới", date(2026, 1, 31)))
        self.client.post(f"/ke-hoach/{plan.pk}/sua", form | {"cycle": "week"})
        plan.refresh_from_db()
        self.assertEqual((plan.cycle, plan.anchor), ("week", plan.next_on))

    def test_resume_does_not_fill_the_paused_time(self):
        plan = self.add_plan(day=self.today - timedelta(days=20))
        Plan.objects.update(is_active=False)
        self.client.post(f"/ke-hoach/{plan.pk}/trang-thai", {"chay": "1"})
        self.assertFalse(Task.objects.exists())
        plan.refresh_from_db()
        self.assertEqual(plan.next_on, self.today + timedelta(days=1))

    def test_cannot_resume_with_a_retired_procedure(self):
        procedure = Procedure.objects.first()
        plan = self.add_plan(procedure=procedure, is_active=False)
        self.client.post(f"/quy-trinh/{procedure.pk}/trang-thai", {"dang-dung": "0"})
        url = f"/ke-hoach/{plan.pk}/trang-thai"
        page = self.client.post(url, {"chay": "1"}, follow=True)
        self.assertContains(page, "đã ngừng dùng")
        plan.refresh_from_db()
        self.assertFalse(plan.is_active)
        self.assertFalse(Task.objects.exists())

    def test_week_counts_open_tasks_and_coming_plans(self):
        self.add_task(due_on=self.today)
        self.add_task("Đã xong", closed=True)
        self.add_plan(day=self.today + timedelta(days=2))
        week = self.client.get("/ke-hoach").context["week"]
        self.assertEqual([count for _, _, count in week], [1, 0, 1, 0, 0, 0, 0])
        self.assertContains(self.client.get(self.fw.get_absolute_url()), "Kế hoạch đang áp dụng")


class StepTests(PlanTestCase):
    def setUp(self):
        super().setUp()
        self.procedure = Procedure.objects.get(name="Kiểm tra tường lửa")
        self.task = self.add_task()
        self.task.copy_steps(self.procedure.current)
        self.form = {
            "kind": "check",
            "device": str(self.fw.pk),
            "title": self.task.title,
            "due_on": self.today.isoformat(),
            "result": "Đang làm dở",
            "chot": "1",
        }

    def tick(self, step, done="1", **kwargs):
        return self.client.post(f"/buoc/{step.pk}", {"xong": done}, **kwargs)

    def test_required_steps_block_closing_but_input_is_saved(self):
        page = self.client.post(self.task.get_absolute_url(), self.form, follow=True)
        self.assertContains(page, "còn 5 bước bắt buộc chưa xong")
        self.task.refresh_from_db()
        self.assertEqual((self.task.is_closed, self.task.result), (False, "Đang làm dở"))
        with self.assertRaises(StepsLeft):
            self.task.close(self.user)
        for step in self.task.steps.filter(required=True):
            self.tick(step)
        page = self.client.post(self.task.get_absolute_url(), self.form, follow=True)
        self.assertContains(page, "Đã chốt việc")
        self.assertContains(page, "Không làm")

    def test_tick_and_untick(self):
        step = self.task.steps.first()
        page = self.tick(step, headers={"HX-Request": "true"})
        self.assertContains(page, "Đã xong 1/6 bước")
        self.assertNotContains(page, "<html")
        first = TaskStep.objects.get(pk=step.pk).done_at
        self.tick(step)
        self.assertEqual(TaskStep.objects.get(pk=step.pk).done_at, first)
        self.task.refresh_from_db()
        self.assertEqual(self.task.state, "dang-lam")
        self.assertRedirects(self.tick(step, "0"), self.task.get_absolute_url())
        self.assertIsNone(TaskStep.objects.get(pk=step.pk).done_at)

    def test_steps_are_locked_after_closing(self):
        self.task.steps.filter(required=True).update(done_at=self.task.due_on.isoformat())
        self.task.close(self.user)
        step = self.task.steps.first()
        page = self.tick(step, "0", follow=True)
        self.assertContains(page, "không sửa được các bước")
        for change in (
            lambda: TaskStep.objects.filter(pk=step.pk).update(done_at=None),
            lambda: TaskStep.objects.filter(pk=step.pk).delete(),
            lambda: self.task.steps.create(order=99, text="x"),
        ):
            with self.assertRaises(DatabaseError), transaction.atomic():
                change()


class ProcedureTests(PlanTestCase):
    def post(self, path, steps, name="Quy trình thử", needs=None):
        needs = needs or ["1"] * len(steps)
        data = {"name": name, "kind": "check", "buoc": steps, "bat-buoc": needs}
        return self.client.post(path, data, follow=True)

    def test_samples_are_ready(self):
        page = self.client.get("/quy-trinh")
        for text in ("Nhân viên vào làm", "Nhân viên nghỉ việc", "11 bước, 11 bắt buộc"):
            self.assertContains(page, text)

    def test_each_change_of_steps_is_a_new_version(self):
        self.post("/quy-trinh/them", ["Một", " ", "Hai"], needs=["1", "1", "0"])
        procedure = Procedure.objects.get(name="Quy trình thử")
        self.assertEqual(
            procedure.current.steps,
            [{"text": "Một", "required": True}, {"text": "Hai", "required": False}],
        )
        path = f"/quy-trinh/{procedure.pk}/sua"
        self.post(path, ["Một", "Hai"], needs=["1", "0"], name="Tên khác")
        self.assertEqual(procedure.versions.count(), 1)
        page = self.post(path, ["Hai", "Một"], name="Tên khác")
        self.assertContains(page, "Bản 2")
        self.assertContains(page, "Các bản trước: 1")
        with self.assertRaises(DatabaseError), transaction.atomic():
            procedure.versions.update(steps=[])

    def test_errors_keep_steps(self):
        page = self.post("/quy-trinh/them", ["Giữ lại"], name="kiểm tra tường lửa")
        self.assertContains(page, "Đã có quy trình tên này")
        self.assertContains(page, "Giữ lại")
        self.assertContains(self.post("/quy-trinh/them", [" "]), "Ghi ít nhất một bước")
        self.assertContains(self.post("/quy-trinh/them", ["a"] * 51), "tối đa 50 bước")
        self.assertContains(self.post("/quy-trinh/them", ["a" * 201]), "tối đa 200 ký tự")

    def test_task_from_procedure(self):
        procedure = Procedure.objects.get(name="Nhân viên nghỉ việc")
        url = f"/ghi-nhanh?quy-trinh={procedure.pk}"
        self.assertNotContains(self.client.get(url), "chốt luôn")
        form = {"kind": "support", "device": "0", "title": "Nghỉ việc: A", "done": "on"}
        self.client.post(url, form | {"day": self.today.isoformat()})
        task = Task.objects.get()
        self.assertEqual((task.is_closed, task.steps.count()), (False, 11))
        self.assertContains(self.client.get(procedure.get_absolute_url()), "Dùng 1 lần")

    def test_used_procedure_cannot_be_retired(self):
        procedure = Procedure.objects.get(name="Kiểm tra backup")
        plan = self.add_plan(procedure=procedure)
        path = f"/quy-trinh/{procedure.pk}/trang-thai"
        page = self.client.post(path, {"dang-dung": "0"}, follow=True)
        self.assertContains(page, "Còn kế hoạch đang dùng")
        plan.is_active = False
        plan.save()
        self.client.post(path, {"dang-dung": "0"})
        procedure.refresh_from_db()
        self.assertFalse(procedure.is_active)
        # Quy trình đã ngừng dùng thì không tạo việc mới từ mẫu này được.
        self.assertContains(self.client.get(f"/ghi-nhanh?quy-trinh={procedure.pk}"), "chốt luôn")

    def test_pages(self):
        for path in ("/quy-trinh/them", "/ke-hoach/them", "/ke-hoach", "/them"):
            self.assertEqual(self.client.get(path).status_code, 200, path)
        self.assertEqual(self.client.get("/quy-trinh/999").status_code, 404)
        self.client.post("/dang-xuat")
        for path in ("/quy-trinh", "/ke-hoach", "/ke-hoach/them"):
            self.assertEqual(self.client.get(path).status_code, 302, path)
