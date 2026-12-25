from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from accounts.tests.helpers import AccountTestCase, HttpsClient
from alerts.models import Incident, Message
from alerts.tests.world import World
from audit.models import AuditEvent
from backups import inbox
from backups.models import BackupJob, BackupResult, BackupSource
from delivery.tests.helpers import declare
from inventory.models import Device, Site

DONE = b'Backup task "SRV-FILE" on NAS-1 has been completed.'
FAILED = b'Backup task "SRV-FILE" on NAS-1 has failed.'
NAS = "10.0.0.20"


def add_source():
    site = Site.objects.create(name="Trụ sở")
    device = Device.objects.create(name="NAS-1", kind="storage", site=site, mgmt_ip=NAS)
    source = BackupSource(device=device)
    token = source.new_token()
    source.save()
    return source, token


class InboxTests(TestCase):
    def setUp(self):
        self.source, self.token = add_source()
        self.client = HttpsClient(enforce_csrf_checks=True)

    def send(self, body=DONE, token=None, address=NAS):
        url = reverse("nhan-backup", args=[token or self.token])
        return self.client.post(
            url, body, content_type="application/json", headers={"x-forwarded-for": address}
        )

    def test_result_is_saved(self):
        self.assertEqual(self.send().status_code, 204)
        self.assertEqual(self.send(FAILED).status_code, 204)
        job = BackupJob.objects.get()
        self.assertEqual((job.name, job.last_state), ("SRV-FILE", "failed"))
        self.assertLess(job.last_ok_at, job.last_at)
        self.assertEqual(job.results.count(), 2)
        self.assertNotIn(self.token, self.source.token_hash)

    def test_strangers_get_the_same_answer(self):
        with self.assertNoLogs("django.request"):
            self.assertEqual(self.send(token="sai").status_code, 404)
            self.assertEqual(self.send(address="10.0.0.99").status_code, 404)
            self.assertEqual(self.client.get(f"/nhan/backup/{self.token}").status_code, 405)
        self.assertFalse(BackupResult.objects.exists())
        self.source.refresh_from_db()
        self.assertEqual(self.source.refused_ip, "10.0.0.99")

    def test_secret_stays_out_of_the_log_when_saving_fails(self):
        fail = mock.patch("backups.views.receive", side_effect=RuntimeError("hỏng"))
        with fail, self.assertLogs(level="ERROR") as logs:
            self.assertEqual(self.send().status_code, 500)
        self.assertNotIn(self.token, "\n".join(logs.output))

    def test_limits(self):
        self.assertEqual(self.send(b"a" * 70_000).status_code, 413)
        with mock.patch.object(inbox, "MAX_IN_WINDOW", 2):
            self.assertEqual([self.send().status_code for _ in range(3)], [204, 204, 429])
        with mock.patch.object(inbox, "MAX_JOBS", 1):
            self.send(b'Backup task "SRV-2" on NAS-1 has been completed.')
        self.assertEqual(BackupJob.objects.count(), 1)

    def test_only_a_few_unread_messages_are_kept(self):
        for number in range(8):
            self.send(f"Tin {number}".encode())
        texts = [row.text for row in self.source.results.all()]
        self.assertEqual(texts, ["Tin 7", "Tin 6", "Tin 5", "Tin 4", "Tin 3"])

    def test_old_results_are_dropped(self):
        self.send()
        BackupResult.objects.update(at=timezone.now() - inbox.KEPT - timedelta(days=1))
        inbox.drop_old()
        self.assertFalse(BackupResult.objects.exists())


class IncidentTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser("trung", password="x")
        self.world = World(self)
        declare()
        self.source, self.token = add_source()

    def send(self, body):
        inbox.receive(self.token, NAS, body, self.world.now)

    def told(self):
        rows = Message.objects.exclude(released_at=None).exclude(kind="morning")
        return list(rows.values_list("subject", flat=True))

    def test_failed_job_then_fixed(self):
        self.send(FAILED)
        self.world.run(30)
        self.assertEqual(self.told(), ["CẢNH BÁO: Backup SRV-FILE lỗi"])
        self.send(DONE)
        self.world.run(75)
        self.assertEqual(self.told()[-1], "ĐÃ HẾT: Backup SRV-FILE lỗi")

    def test_failing_again_after_being_seen_tells_again(self):
        self.send(FAILED)
        self.world.run(30)
        Incident.objects.update(acked_at=self.world.now, acked_by=self.user, remind_at=None)
        self.world.run(75)
        self.assertEqual(len(self.told()), 1)
        self.send(FAILED)
        self.world.run(75)
        self.assertEqual(len(self.told()), 2)
        self.assertEqual(Incident.objects.count(), 1)

    def test_no_result_for_26_hours(self):
        self.send(DONE)
        self.world.go_to(24, 10, 59)
        self.world.run(30)
        self.assertEqual(Incident.objects.count(), 0)
        self.world.go_to(24, 11, 1)
        self.world.run(30)
        title = "Backup SRV-FILE quá 26 giờ không có kết quả"
        self.assertEqual(Incident.objects.get().title, title)

    def test_night_failure_waits_for_the_morning_message(self):
        self.world.go_to(24, 1)
        self.send(FAILED)
        self.send(b'Backup task "SRV-2" on NAS-1 has been completed.')
        self.world.run(60)
        self.assertEqual(self.told(), [])
        self.world.go_to(24, 8)
        self.world.run(30)
        text = Message.objects.get(kind="morning").text
        self.assertIn("- Backup SRV-FILE lỗi, từ 01:00, đang mở", text)
        self.assertIn("Backup 24 giờ qua: 1 job đạt, 1 chưa đạt", text)

    def test_job_no_longer_watched_ends_quietly(self):
        self.send(FAILED)
        self.world.run(30)
        BackupJob.objects.update(is_watched=False)
        self.world.run(75)
        self.assertEqual(len(self.told()), 1)
        self.assertFalse(Incident.objects.open().exists())

    def test_works_while_prometheus_is_down(self):
        self.world.is_prometheus_down = True
        self.send(FAILED)
        self.world.run(30)
        self.assertEqual(Incident.objects.get().kind, "backup")


class PageTests(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.sign_in()

    def test_pages_need_sign_in(self):
        self.client.logout()
        self.assertEqual(self.client.get("/backup").status_code, 302)

    def test_add_source_shows_the_address_once(self):
        site = Site.objects.create(name="Trụ sở")
        nas = Device.objects.create(name="NAS-1", kind="storage", site=site, mgmt_ip=NAS)
        other = Device.objects.create(name="SW-1", kind="switch", site=site, mgmt_ip="10.0.0.2")
        self.assertContains(
            self.client.post("/backup/nguon/them", {"device": other.pk}), "field-error"
        )
        page = self.client.post("/backup/nguon/them", {"device": nas.pk})
        token = page.context["address"].rpartition("/")[2]
        self.assertContains(page, token)
        source = BackupSource.objects.get()
        self.assertNotContains(self.client.get(f"/backup/nguon/{source.pk}"), token)
        inbox.receive(token, NAS, FAILED)
        self.client.post(f"/backup/nguon/{source.pk}/ma")
        with self.assertRaises(inbox.Refused):
            inbox.receive(token, NAS, DONE)
        self.assertFalse(AuditEvent.objects.filter(summary__contains=token).exists())

    def test_list_does_not_ask_the_database_once_per_source(self):
        site = Site.objects.create(name="Kho")

        def add(number):
            address = f"10.0.9.{number}"
            nas = Device.objects.create(
                name=f"NAS-{number}", kind="storage", site=site, mgmt_ip=address
            )
            source = BackupSource(device=nas)
            token = source.new_token()
            source.save()
            for _ in range(4):
                inbox.receive(token, address, b"This is a test message")

        add(1)
        self.client.get("/backup")
        with CaptureQueriesContext(connection) as few:
            self.client.get("/backup")
        for number in range(2, 6):
            add(number)
        with CaptureQueriesContext(connection) as many:
            page = self.client.get("/backup")
        self.assertEqual(len(many), len(few))
        for source in page.context["sources"]:
            self.assertEqual(len(source.unread), 3)

    def test_list_job_and_delete(self):
        source, token = add_source()
        self.assertContains(self.client.get("/backup"), "Chưa nhận tin nào")
        inbox.receive(token, NAS, DONE, timezone.now() - timedelta(days=1))
        inbox.receive(token, NAS, FAILED)
        inbox.receive(token, NAS, b"This is a test message")
        page = self.client.get("/backup")
        self.assertContains(page, "SRV-FILE lỗi lúc")
        self.assertContains(page, "This is a test message")
        self.assertContains(page, "night-ok")
        job = BackupJob.objects.get()
        url = f"/backup/job/{job.pk}"
        self.assertContains(self.client.post(url, {"max_hours": "1"}), "Nhập từ 2 tới 800")
        self.client.post(url, {"max_hours": "170"})
        job.refresh_from_db()
        self.assertEqual((job.max_hours, job.is_watched), (170, False))
        self.client.post(f"/backup/nguon/{source.pk}/xoa")
        self.assertTrue(BackupSource.objects.exists())
        self.client.post(f"/backup/nguon/{source.pk}/xoa", {"dong-y": "1"})
        self.assertFalse(BackupJob.objects.exists())
