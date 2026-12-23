from datetime import timedelta
from unittest import mock

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from core import jobs
from core.models import JobRun


class JobTests(TestCase):
    def setUp(self):
        self.now = timezone.now()
        self.calls = []
        self.job = jobs.Job("thu", timedelta(days=1), lambda: self.calls.append(1))

    def test_runs_first_time_then_waits(self):
        self.assertEqual(jobs.run_due([self.job], self.now), ["thu"])
        self.assertEqual(jobs.run_due([self.job], self.now + timedelta(hours=23)), [])
        self.assertEqual(len(self.calls), 1)

    def test_catches_up_after_long_power_off(self):
        jobs.run_due([self.job], self.now)
        self.assertEqual(jobs.run_due([self.job], self.now + timedelta(days=9)), ["thu"])

    def test_clock_moved_back_does_not_block_job(self):
        jobs.run_due([self.job], self.now + timedelta(days=30))
        self.assertEqual(jobs.run_due([self.job], self.now), ["thu"])

    def test_failure_is_recorded_retried_and_does_not_stop_others(self):
        bad = jobs.Job("hong", timedelta(days=1), mock.Mock(side_effect=ValueError("bí mật")))
        with self.assertLogs("eve.jobs", "ERROR"):
            self.assertEqual(jobs.run_due([bad, self.job], self.now), ["thu"])
        row = JobRun.objects.get(name="hong")
        self.assertIsNone(row.last_success_at)
        self.assertEqual(row.last_error, "ValueError")
        bad.run.side_effect = None
        self.assertEqual(jobs.run_due([bad], self.now + jobs.TICK), ["hong"])

    def test_worker_command_marks_worker_alive(self):
        self.assertFalse(jobs.worker_alive())
        call_command("chay_nen", "--mot-lan")
        self.assertTrue(jobs.worker_alive())
        self.assertFalse(jobs.worker_alive(timezone.now() + timedelta(hours=1)))
