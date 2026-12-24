from datetime import timedelta

from django.utils import timezone

from accounts.models import User
from audit.models import AuditEvent
from changes import steps
from changes.models import Change
from configs import runner
from configs.models import ConfigCopy, ConfigRun
from configs.tests.test_configs import EXPORT, ConfigTestCase, mikrotik
from connect.models import Session
from work.models import Task


class ChangeTestCase(ConfigTestCase):
    def fields(self, **data):
        start = timezone.localtime()
        return {
            "title": "Đổi đường VPN của Kho",
            "kind": "thuong",
            "devices": [self.fw.pk],
            "reason": "VPN chậm",
            "impact": "Kho mất ERP 2 phút",
            "plan_start": f"{start:%Y-%m-%dT%H:%M}",
            "plan_end": f"{start + timedelta(minutes=30):%Y-%m-%dT%H:%M}",
            "rollback": "Nạp lại bản cũ, 5 phút",
            "notified": "Thủ kho, qua Zalo",
            "way_in": "Safe Mode, dây console",
        } | data

    def new(self, query="", **data):
        answer = self.client.post(f"/thay-doi/them{query}", self.fields(**data))
        self.assertEqual(answer.status_code, 302, answer.context and answer.context["form"].errors)
        return Change.objects.latest("id")

    def do(self, change, action, **data):
        answer = self.client.post(f"/thay-doi/{change.pk}/{action}", data, follow=True)
        change.refresh_from_db()
        return answer


class ChangeTests(ChangeTestCase):
    def test_whole_life_with_config_before_and_after(self):
        self.add_reader()
        change = self.new()
        self.assertEqual(
            (change.requester, change.approver, change.code), (self.user, self.user, change.code)
        )
        self.assertContains(self.do(change, "duyet"), "còn thiếu: Bản sao lưu cấu hình")
        runner.work(self.pool)
        self.assertEqual(change.runs.get().why, "truoc")
        self.do(change, "duyet")
        self.assertIsNotNone(change.approved_at)
        self.do(change, "bat-dau")
        self.router.answers[EXPORT] = mikrotik(source="10.0.0.0/8")
        self.do(change, "xong")
        runner.work(self.pool)
        copy = change.configs.get()
        self.assertEqual((copy.added, copy.removed, copy.needs_look), (1, 1, False))
        page = self.do(change, "dong", outcome="dat", result="")
        self.assertContains(page, "Ghi đã kiểm tra lại ra sao")
        self.assertIsNone(change.closed_at)
        self.do(change, "dong", outcome="dat", result="VPN thông, trễ 12 ms")
        self.assertEqual((change.step, change.state), (5, ("ok", "Đã đóng")))
        self.assertContains(self.do(change, "huy", reason="x"), "đã đóng")

    def test_normal_change_cannot_start_without_backup_or_rollback(self):
        change = self.new(rollback="", backup_note="Snapshot VM 10:00")
        page = self.do(change, "duyet")
        self.assertContains(page, "còn thiếu: Cách quay về như cũ")
        self.assertContains(self.do(change, "bat-dau"), "Duyệt phiếu trước")
        self.assertIsNone(change.started_at)

    def test_backup_must_be_fresh_when_the_work_starts(self):
        self.add_reader()
        change = self.new()
        runner.work(self.pool)
        self.do(change, "duyet")
        old = timezone.now() - timedelta(hours=30)
        Change.objects.update(created_at=old)
        ConfigRun.objects.update(done_at=old)
        ConfigCopy.objects.update(taken_at=old)
        self.assertContains(self.do(change, "bat-dau"), "24 giờ")
        self.do(change, "sao-luu")
        runner.work(self.pool)
        self.do(change, "bat-dau")
        self.assertIsNotNone(change.started_at)

    def test_urgent_change_starts_and_records_what_was_missing(self):
        change = self.new(kind="khan-cap", rollback="", way_in="")
        self.do(change, "bat-dau")
        self.assertIsNotNone(change.approved_at)
        self.assertEqual(
            change.missing,
            "Bản sao lưu cấu hình, Cách quay về như cũ, Đường vào dự phòng khi mất kết nối",
        )

    def test_edit_after_approval_needs_a_new_approval(self):
        change = self.new(backup_note="Snapshot VM 10:00")
        self.do(change, "duyet")
        url = f"/thay-doi/{change.pk}/sua"
        self.client.post(url, self.fields(backup_note="Snapshot VM 10:00", impact="Cả công ty"))
        change.refresh_from_db()
        self.assertIsNone(change.approved_at)
        self.do(change, "duyet")
        self.do(change, "bat-dau")
        self.assertEqual(self.client.get(url).status_code, 302)
        with self.assertRaises(steps.NotReady):
            steps.move(change.pk, "bat-dau", self.user)
        self.assertContains(self.do(change, "huy", reason="nhầm"), "không huỷ được")

    def test_night_change_without_ticket_gets_one_afterwards(self):
        self.add_reader()
        self.read()
        self.router.answers[EXPORT] = mikrotik(source="10.0.0.0/8")
        copy = self.read(why="dem").copy
        self.assertContains(self.client.get("/thay-doi"), "Cấu hình đổi mà chưa có phiếu: 1")
        page = self.client.get(f"/thay-doi/them?cau-hinh={copy.pk}")
        self.assertContains(page, "Phiếu bổ sung")
        change = self.new(f"?cau-hinh={copy.pk}", kind="khan-cap")
        copy.refresh_from_db()
        self.assertEqual(copy.change, change)
        self.assertNotContains(self.client.get("/thay-doi"), "chưa có phiếu:")

    def test_night_copy_during_a_change_belongs_to_it(self):
        self.add_reader()
        self.read()
        change = self.new()
        runner.work(self.pool)
        self.do(change, "duyet")
        self.do(change, "bat-dau")
        self.router.answers[EXPORT] = mikrotik(source="10.0.0.0/8")
        self.assertEqual(self.read(why="dem").copy.change, change)

    def test_people_are_asked_only_when_there_are_several(self):
        self.assertNotContains(self.client.get("/thay-doi/them"), 'name="approver"')
        other = User.objects.create_user("nhan-vien", password="mot-cau-dai-de-thu")
        self.assertContains(self.client.get("/thay-doi/them"), 'name="approver"')
        people = {"requester": other.pk, "approver": self.user.pk, "performer": other.pk}
        self.assertEqual(self.new(**people).requester, other)

    def test_bad_hours_and_missing_device(self):
        data = self.fields(devices=[], plan_end="2020-01-01T00:00")
        page = self.client.post("/thay-doi/them", data)
        self.assertContains(page, "Chọn ít nhất một thiết bị")
        self.assertContains(page, "Giờ xong phải sau giờ bắt đầu")

    def test_search_and_audit(self):
        change = self.new()
        for text in (change.code, "td-1", "doi duong vpn", self.fw.name):
            if text == "td-1" and change.pk != 1:
                continue
            self.assertContains(self.client.get("/thay-doi", {"tim": text}), change.code)
        self.assertNotContains(self.client.get("/thay-doi", {"tim": "khongco"}), change.code)
        self.do(change, "huy", reason="Lập nhầm")
        summary = AuditEvent.objects.latest("id").summary
        self.assertIn("lý do huỷ", summary)

    def test_ssh_session_note_goes_to_the_task_of_the_ticket(self):
        change = self.new()
        session = Session.objects.create(
            device=self.fw, username="eve", user=self.user, reason="phieu", change=change
        )
        self.client.post(f"/phien-ket-noi/{session.pk}/ghi", {"text": "Đã đổi đường VPN"})
        task = Task.objects.get()
        change.refresh_from_db()
        self.assertEqual((change.task, task.title), (task, str(change)))
        self.assertContains(self.client.get(change.get_absolute_url()), "Phiên kết nối")
