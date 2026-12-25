"""Bấm vào cảnh báo thì mở đúng trang, đúng dòng đang lỗi."""

import re
from urllib.parse import unquote

from django.urls import reverse
from django.utils import timezone

from alerts.fixes import fixes
from alerts.models import Kind
from backups.models import BackupJob, BackupSource

from .test_panel import AlertTestCase


class SpotTests(AlertTestCase):
    def go(self, incident):
        answer = self.client.get(f"/su-co/{incident.pk}/cho-loi")
        self.assertEqual(answer.status_code, 302)
        # Mã sự cố đi kèm để hiện dải hướng dẫn, không ảnh hưởng tới chỗ cần mở.
        return unquote(re.sub(r"[?&]tu-su-co=\d+", "", answer["Location"]))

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


class GuideTests(AlertTestCase):
    """Dải hướng dẫn, nút sửa nhanh ở trang mở từ cảnh báo."""

    def open(self, incident, **extra):
        answer = self.client.get(f"/su-co/{incident.pk}/cho-loi", follow=True, **extra)
        self.assertEqual(answer.status_code, 200)
        return answer

    def buttons(self, incident):
        return [fix.label for fix in fixes(incident, self.user)]

    def test_the_guide_follows_to_the_next_page(self):
        page = self.open(self.lost)
        self.assertContains(page, 'class="guide is-critical"')
        web = f"/thiet-bi/{self.switch.pk}/ssh?bang=web"
        self.assertContains(page, f"{web}&amp;tu-su-co={self.lost.pk}")
        self.assertContains(self.client.get(f"{web}&tu-su-co={self.lost.pk}"), 'class="guide')
        self.assertNotContains(self.client.get("/su-co"), 'class="guide')
        for wrong in ("abc", "999999", "-1"):
            self.assertNotContains(self.client.get(f"/?tu-su-co={wrong}"), 'class="guide')

    def test_device_page_says_it_once(self):
        page = f"/thiet-bi/{self.switch.pk}"
        self.assertContains(self.client.get(page), "alert-line")
        self.assertNotContains(self.client.get(f"{page}?tu-su-co={self.lost.pk}"), "alert-line")

    def test_opening_is_not_taking(self):
        self.open(self.lost)
        self.lost.refresh_from_db()
        self.assertIsNone(self.lost.acked_at)

    def test_take_it_then_stay_on_the_page(self):
        here = f"/so-do?dia-diem={self.site.pk}&tu-su-co={self.lost.pk}"
        answer = self.client.post(f"/su-co/{self.lost.pk}/nhan", {"ve-trang": here})
        self.assertRedirects(answer, here)
        self.assertContains(self.client.get(here), "trung đang xử lý")

    def test_never_goes_to_another_site(self):
        for back in ("//xau.example", "https://xau.example", "/\\xau.example", "javascript:x"):
            answer = self.client.post(f"/su-co/{self.lost.pk}/nhan", {"ve-trang": back})
            self.assertEqual(answer["Location"], self.lost.get_absolute_url())

    def test_ended_incident_offers_nothing_to_do(self):
        self.lost.ended_at = timezone.now()
        self.lost.save()
        page = self.open(self.lost)
        self.assertContains(page, "Đã hết lúc")
        self.assertNotContains(page, "Hướng xử lý</summary>")

    def test_every_button_opens(self):
        self.switch.accounts.create(protocol="ssh", username="admin", port=22)
        now = timezone.now()
        source = BackupSource.objects.create(device=self.switch)
        job = BackupJob.objects.create(source=source, name="ERP", first_at=now, last_at=now)
        self.lost.delete()
        for kind in Kind.values:
            item = f"job-{job.pk}" if kind == "backup" else ""
            row = self.incident(self.switch, "x", kind=kind, item=item)
            for fix in fixes(row, self.user):
                with self.subTest(kind=kind, fix=fix.label):
                    self.assertEqual(self.client.get(fix.url).status_code, 200)
            row.delete()

    def test_buttons_fit_the_trouble(self):
        self.assertEqual(self.buttons(self.lost), ["Mở trang quản trị", "Nhật ký lúc đó"])
        hot = self.incident(self.switch, "nóng", kind="cpu")
        self.assertEqual(self.buttons(hot), ["Mở trang quản trị", "Lần đổi cấu hình"])
        cut = self.incident(self.switch, "VPN", kind="vpn", item="HN / p2")
        self.assertEqual(self.buttons(cut)[0], "Mở trang quản trị, nối lại VPN")

    def test_an_ordinary_account_gets_only_what_it_can_open(self):
        self.set_admin(False)
        page = self.open(self.lost)
        self.assertContains(page, 'class="guide')
        self.assertNotContains(page, "/ssh?bang=")
