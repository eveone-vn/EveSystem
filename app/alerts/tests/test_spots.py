"""Bấm vào cảnh báo thì mở đúng trang, đúng dòng đang lỗi."""

import re
from urllib.parse import unquote

from django.urls import reverse
from django.utils import timezone

from alerts.models import Kind
from backups.models import BackupJob, BackupSource

from .test_panel import AlertTestCase


class SpotTests(AlertTestCase):
    def go(self, incident):
        answer = self.client.get(f"/su-co/{incident.pk}/cho-loi")
        self.assertEqual(answer.status_code, 302)
        return unquote(answer["Location"])

    def test_lost_device_is_chosen_on_the_map(self):
        url = self.go(self.lost)
        self.assertEqual(url, f"/so-do?dia-diem={self.site.pk}&thiet-bi={self.switch.pk}")
        self.add("A-KHAC")
        self.assertEqual(self.client.get(url).context["graph"].start, f"d{self.switch.pk}")

    def test_lost_virtual_machine_opens_its_own_page(self):
        guest = self.add("DC01", "vm")
        self.assertEqual(
            self.go(self.incident(guest, "DC01 mất kết nối")), guest.get_absolute_url()
        )

    def test_every_kind_opens_a_page_that_exists(self):
        for kind in Kind.values:
            with self.subTest(kind=kind):
                row = self.incident(self.switch, "x", kind=kind, item="lạ|?&#")
                page = self.go(row).partition("#")[0]
                self.assertEqual(self.client.get(page).status_code, 200)
                row.delete()

    def test_disk_and_part_point_to_the_row_on_the_device_page(self):
        labels = {"device": self.switch.pk, "disk": 'C:\\ "Dữ liệu"'}
        self.prometheus.rows = {
            '"eve:.+"': [
                (labels | {"__name__": "eve:disk:percent"}, 95),
                (
                    {"__name__": "eve:hardware:state", "part": "fan", "name": "Fan 1"}
                    | {"device": self.switch.pk},
                    2,
                ),
            ]
        }
        page = self.client.get(f"/thiet-bi/{self.switch.pk}/tinh-trang").content.decode()
        page = page.replace("&quot;", '"')
        spots = re.findall(r'data-spot="(.+?)"(?: class|>)', page)
        for kind, item in (("disk", labels["disk"]), ("part", "fan:Fan 1")):
            url = self.go(self.incident(self.switch, "x", kind=kind, item=item))
            self.assertIn(url.partition("#loi=")[2], spots)

    def test_backup_opens_the_job(self):
        now = timezone.now()
        source = BackupSource.objects.create(device=self.switch)
        job = BackupJob.objects.create(source=source, name="Backup ERP", first_at=now, last_at=now)
        row = self.incident(self.switch, "Backup lỗi", kind="backup", item=f"job-{job.pk}")
        self.assertEqual(self.go(row), reverse("backup-job", args=[job.pk]))

    def test_monitoring_settings_only_for_super_admin(self):
        row = self.incident(self.switch, "x", kind="unread")
        self.assertIn("/giam-sat", self.go(row))
        self.user.is_superuser = False
        self.user.save()
        self.assertEqual(self.go(row), self.switch.get_absolute_url())

    def test_incident_without_device_opens_itself(self):
        row = self.incident(self.switch, "x", kind="disk")
        row.device = None
        row.save()
        self.assertEqual(self.go(row), row.get_absolute_url())

    def test_needs_login(self):
        self.client.logout()
        self.assertIn("/dang-nhap", self.go(self.lost))
