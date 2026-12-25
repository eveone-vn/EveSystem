"""Tài khoản thường không được thấy nút, đường dẫn bấm vào chỉ báo thiếu quyền."""

import re
from html import unescape

from django.utils import timezone

from accounts.roles import can_open
from alerts.tests.test_panel import AlertTestCase
from assistant.models import AiSettings
from backups.models import BackupJob, BackupSource
from work.models import Task

ADDRESS = re.compile(r'(?:href|action|formaction|hx-get|hx-post)="(/[^"#]*)"')


class LinkTests(AlertTestCase):
    def setUp(self):
        super().setUp()
        now = timezone.now()
        self.assertTrue(AiSettings.load().is_on)
        source = BackupSource.objects.create(device=self.switch)
        BackupJob.objects.create(source=source, name="Backup ERP", first_at=now, last_at=now)
        self.task = Task.objects.create(title="Thay dây", kind="repair", assignee=self.user)
        self.closed = Task.objects.create(
            title="Đã thay",
            kind="repair",
            assignee=self.user,
            worked_on=timezone.localdate(),
            closed_at=now,
        )
        self.user.is_superuser = False
        self.user.save()

    def pages(self):
        key = self.switch.pk
        return (
            *("/", "/hom-nay", "/them", "/cai-dat", "/cai-dat/giao-dien", "/cai-dat/bao-tri"),
            *("/cai-dat/gioi-thieu", "/cai-dat/sao-luu", "/cai-dat/nhat-ky", "/cai-dat/snmp"),
            *("/su-co", f"/su-co/{self.lost.pk}", "/su-co/bang", "/tim?tim=a", "/tim/nhanh"),
            *("/tim/nhanh?tim=cau", "/thiet-bi", f"/thiet-bi/{key}", "/cong-switch"),
            *(f"/cong-switch/{key}", f"/so-do?dia-diem={self.site.pk}", "/so-do/tu-rack"),
            *("/backup", "/bao-cao", "/ip", "/kho", "/het-han", "/giao-ca", "/ke-hoach"),
            *("/quy-trinh", "/cong-viec", self.task.get_absolute_url()),
            self.closed.get_absolute_url(),
        )

    def test_every_link_can_be_opened(self):
        for page in self.pages():
            answer = self.client.get(page, follow=True)
            self.assertEqual(answer.status_code, 200, page)
            links = {unescape(link) for link in ADDRESS.findall(answer.content.decode())}
            links = {link for link in links if not link.startswith("/static/")}
            self.assertTrue(links or page.startswith(("/su-co/bang", "/tim/nhanh")), page)
            with self.subTest(page=page):
                self.assertEqual([link for link in links if not can_open(self.user, link)], [])
