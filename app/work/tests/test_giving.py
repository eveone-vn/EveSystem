"""Giao việc cho người khác, ai được sửa, ai được chốt (QA-61)."""

from access.tests.helpers import hire, role_of
from inventory.models import Site
from work.models import Task

from .helpers import WorkTestCase


class GivingTests(WorkTestCase):
    def setUp(self):
        super().setUp()
        self.ha = hire("ha", "helpdesk", self.hq)
        self.far = hire("xa", "helpdesk", Site.objects.create(name="Chi nhánh xa"))

    def give(self, to, client=None, **extra):
        data = self.quick(assignee=str(to.pk), **extra)
        data.pop("done")
        return (client or self.client).post("/ghi-nhanh", data)

    def test_give_then_the_other_closes(self):
        self.assertEqual(self.give(self.ha).status_code, 302)
        task = Task.objects.get()
        self.assertEqual((task.assignee, task.giver), (self.ha, self.user))
        client = self.client_of(self.ha)
        self.assertContains(client.get("/cong-viec"), "VPN mất kết nối")
        body = {"kind": "repair", "device": self.fw.pk, "title": task.title, "result": "Xong",
                "due_on": self.today.isoformat(), "chot": "1"}  # fmt: skip
        client.post(f"/cong-viec/{task.pk}", body)
        task.refresh_from_db()
        self.assertEqual((task.is_closed, task.closed_by), (True, self.ha))
        self.assertContains(self.client.get(f"/cong-viec/{task.pk}"), "ha")

    def test_cannot_give_to_someone_without_that_branch(self):
        self.assertContains(self.give(self.far), "không được giao chi nhánh này")
        self.assertFalse(Task.objects.exists())

    def test_only_full_rights_give_to_others(self):
        client = self.client_of(self.ha)
        self.assertNotContains(client.get("/ghi-nhanh"), "Giao cho")
        self.give(self.user, client)
        self.assertEqual(Task.objects.get().assignee, self.ha)

    def test_someone_else_can_read_but_not_touch(self):
        task = self.add_task("Việc của Trung")
        client = self.client_of(self.ha)
        url = f"/cong-viec/{task.pk}"
        self.assertContains(client.get(url), "Việc của Trung")
        self.assertNotContains(client.get(url), "<textarea")
        for path in (url, f"{url}/huy", f"{url}/anh"):
            self.assertEqual(client.post(path, {"reason": "x"}).status_code, 403, path)
        boss = self.client_of(hire("khoa", role_of(4), self.hq))
        self.assertContains(boss.get(url), "Giao cho")
