"""Bàn giao ca: ai giao, ai nhận, phiếu đã nhận thì không đổi được."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.utils import timezone

from alerts.tests.test_panel import AlertTestCase
from audit.models import AuditEvent
from backups.models import BackupJob, BackupSource
from changes.models import Change
from shifts.models import Handover, on_duty
from work.models import Task


class ShiftTests(AlertTestCase):
    def setUp(self):
        super().setUp()
        self.other = get_user_model().objects.create_user("ca-toi")

    def give(self, **extra):
        return self.client.post(
            "/giao-ca/them", {"receiver": self.other.pk, "note": "Theo dõi SW-KHO"} | extra
        )

    def swap(self, row):
        """Đổi vai: phiếu thành của người kia giao cho người đang đăng nhập."""
        Handover.objects.filter(pk=row.pk).update(giver=self.other, receiver=self.user)

    def test_first_shift_is_taken_without_a_giver(self):
        self.assertIsNone(on_duty())
        self.client.post("/giao-ca/tu-nhan")
        self.assertEqual(on_duty().receiver, self.user)
        self.assertIsNone(on_duty().giver)
        self.client.post("/giao-ca/tu-nhan")
        self.assertEqual(Handover.objects.count(), 1)

    def test_note_and_summary_are_kept_as_they_were(self):
        Task.objects.create(kind="repair", title="Thay nguồn", assignee=self.user)
        self.assertRedirects(self.give(), f"/giao-ca/{Handover.objects.get().pk}")
        row = Handover.objects.get()
        self.assertEqual(row.giver, self.user)
        self.lost.ended_at = timezone.now()
        self.lost.save()
        page = self.client.get(row.get_absolute_url())
        for text in ("Theo dõi SW-KHO", "SW-KHO mất kết nối", "Thay nguồn", "chưa ai nhận"):
            self.assertContains(page, text)
        # Chờ người kia xác nhận thì người trực vẫn chưa đổi.
        self.assertIsNone(on_duty())

    def test_only_the_named_person_receives_and_then_it_is_locked(self):
        self.give()
        row = Handover.objects.get()
        self.assertEqual(self.client.post(f"/giao-ca/{row.pk}/nhan").status_code, 403)
        self.swap(row)
        self.assertContains(self.client.get("/hom-nay"), "Xem rồi nhận ca")
        self.client.post(f"/giao-ca/{row.pk}/nhan")
        self.assertEqual(on_duty().receiver, self.user)
        first = on_duty().received_at
        for path in ("nhan", "thu-hoi", "sua"):
            self.client.post(f"/giao-ca/{row.pk}/{path}", {"receiver": self.other.pk, "note": "x"})
        row.refresh_from_db()
        self.assertEqual((row.received_at, row.note), (first, "Theo dõi SW-KHO"))
        self.assertNotContains(self.client.get("/hom-nay"), "Xem rồi nhận ca")

    def test_giver_edits_or_withdraws_while_waiting(self):
        self.give()
        row = Handover.objects.get()
        self.client.post(f"/giao-ca/{row.pk}/sua", {"receiver": self.other.pk, "note": "Sửa lại"})
        row.refresh_from_db()
        self.assertEqual(row.note, "Sửa lại")
        self.swap(row)
        page = self.client.post(
            f"/giao-ca/{row.pk}/sua", {"receiver": self.other.pk, "note": "của người khác"}
        )
        self.assertEqual(page.status_code, 403)
        self.user.is_superuser = False
        self.user.save()
        self.assertEqual(self.client.post(f"/giao-ca/{row.pk}/thu-hoi").status_code, 403)
        Handover.objects.update(giver=self.user, receiver=self.other)
        self.client.post(f"/giao-ca/{row.pk}/thu-hoi")
        self.assertFalse(Handover.objects.exists())
        kinds = set(AuditEvent.objects.filter(summary__contains="giao ca").values_list("action"))
        self.assertEqual(kinds, {("create",), ("update",), ("delete",)})

    def test_one_waiting_handover_at_a_time(self):
        self.give()
        self.give()
        self.client.post("/giao-ca/tu-nhan")
        self.assertEqual(Handover.objects.count(), 1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Handover.objects.create(receiver=self.other, began_at=timezone.now())

    def test_only_the_person_on_duty_gives(self):
        now = timezone.now()
        Handover.objects.create(receiver=self.other, began_at=now, received_at=now)
        self.give()
        self.assertEqual(Handover.objects.count(), 1)
        self.assertContains(self.client.get("/giao-ca"), "Tự nhận ca")

    def test_giving_to_oneself_is_refused(self):
        page = self.give(receiver=self.user.pk)
        self.assertEqual(page.status_code, 200)
        self.assertFalse(Handover.objects.exists())

    def test_changes_are_hidden_from_normal_accounts(self):
        now = timezone.now()
        Change.objects.create(
            title="Đổi VLAN bí mật",
            plan_start=now,
            plan_end=now + timedelta(hours=1),
            requester=self.user,
            approver=self.user,
            performer=self.user,
        )
        self.give()
        row = Handover.objects.get()
        self.assertContains(self.client.get(row.get_absolute_url()), "Đổi VLAN bí mật")
        self.user.is_superuser = False
        self.user.save()
        self.assertNotContains(self.client.get(row.get_absolute_url()), "Đổi VLAN bí mật")

    def test_summary_lists_failed_backups_and_only_this_shift(self):
        old = self.incident(self.switch, "Hôm kia", ended_at=timezone.now() - timedelta(days=2))
        recent = self.incident(self.switch, "Vừa hết", ended_at=timezone.now())
        source = BackupSource.objects.create(device=self.add("NAS", "storage"))
        now = timezone.now()
        BackupJob.objects.create(
            source=source, name="ERP-HANG-NGAY", last_state="failed", first_at=now, last_at=now
        )
        page = self.client.get("/giao-ca/them")
        for text in (recent.title, "ERP-HANG-NGAY"):
            self.assertContains(page, text)
        self.assertNotContains(page, old.title)
