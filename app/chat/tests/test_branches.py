"""AI chỉ đọc, chỉ làm được những gì chính người hỏi làm được."""

from access.tests.helpers import hire, role_of
from chat import actions
from inventory.models import Device, Site
from work.models import Task

from .helpers import STATE, ChatTestCase


class BranchTests(ChatTestCase):
    def setUp(self):
        super().setUp()
        self.far = Site.objects.create(name="Chi nhánh xa")
        self.near = Device.objects.create(name="SW-GAN", site=self.hq, kind="switch")
        self.away = Device.objects.create(name="SW-XA", site=self.far, kind="switch")

    def by(self, user, *rounds):
        self.play(*rounds)
        return self.go_on(actions.ask(user, "Xem giúp"))

    def test_list_shows_only_own_branch(self):
        calls = [("liet_ke", {"loai": "thiet_bi"})]
        for user, count in ((self.user, 2), (hire("ha", role_of(2), self.hq), 1)):
            print("RAW")
            text = self.step(self.by(user, calls, "Đây."), 0).output
            self.assertIn(f"Thiết bị đang dùng: {count}", text)

    def test_other_branch_device_does_not_exist(self):
        ha = hire("ha", role_of(2), self.hq)
        turn = self.by(ha, [("doc_trang", {"trang": f"device:{self.away.pk}"})], "Không thấy.")
        self.assertNotEqual(self.step(turn).state, STATE.DONE)

    def test_reader_gets_no_tool_that_writes(self):
        viewer = hire("an", role_of(1, tl=2), self.hq)
        call = ("tao_viec", {"tieu_de": "Lén tạo", "loai": "kiem_tra"})
        turn = self.by(viewer, [call], "Không được.")
        self.assertEqual(self.step(turn).state, STATE.REFUSED)
        self.assertFalse(Task.objects.exists())
