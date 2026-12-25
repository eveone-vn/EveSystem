from datetime import timedelta
from unittest import mock

from django.utils import timezone

from core.models import JobRun
from logs import store

from .. import rescore
from ..models import Need, Score, Statement
from .helpers import AssessTestCase


class RescoreTests(AssessTestCase):
    def setUp(self):
        super().setUp()
        self.now = timezone.now()

    def run_at(self, **later):
        rescore.run(self.now + timedelta(**later))
        return Score.objects.count()

    def test_first_time_then_monthly(self):
        self.assertEqual(self.run_at(), 1)
        self.assertEqual(self.run_at(days=2), 1)
        self.assertEqual(self.run_at(days=31), 2)

    def test_change_of_diagram_need_or_rules(self):
        self.run_at()
        self.add_device("SW-TANG3", kind="switch")
        first = Score.objects.get().at
        self.run_at(minutes=30)
        self.assertEqual(Score.objects.get().at, first)
        self.assertEqual(self.run_at(days=1, hours=2), 2)
        self.need.people = 200
        self.need.save()
        self.assertEqual(self.run_at(days=2, hours=4), 3)
        self.assertEqual(self.run_at(days=3, hours=6), 3)

    def test_statement_running_out_counts_at_the_monthly_run(self):
        Statement.objects.create(
            site=self.hq, criterion="khoa", is_good=True, text="Có", user=self.user
        )
        self.run_at()
        self.assertEqual(Score.objects.get().results["khoa"], "dat")
        self.run_at(days=400)
        self.assertEqual(Score.objects.order_by("-day").first().results["khoa"], "ro")

    def test_only_sites_that_someone_looked_at(self):
        Need.objects.all().delete()
        self.assertEqual(self.run_at(), 0)

    def test_no_numbers_no_score(self):
        self.watch(self.fw)
        self.prometheus.is_down = True
        self.assertEqual(self.run_at(), 0)

    def test_log_result_is_carried_over(self):
        Score.objects.create(
            site=self.hq, day=self.now.date() - timedelta(days=40), grade="", mark="x",
            at=self.now - timedelta(days=40), results={"log": "dat"},
        )  # fmt: skip
        with mock.patch.object(store, "sources", side_effect=store.StoreDown):
            self.run_at()
        self.assertEqual(Score.objects.order_by("-day").first().results["log"], "dat")

    def test_one_bad_site_does_not_stop_others_and_ticks_are_spaced(self):
        with mock.patch.object(rescore, "Study", side_effect=ValueError), self.assertLogs("eve"):
            rescore.tick(self.now)
        self.assertTrue(JobRun.objects.filter(name=rescore.JOB).exists())
        rescore.tick(self.now + timedelta(minutes=5))
        self.assertEqual(Score.objects.count(), 0)
        rescore.tick(self.now + timedelta(minutes=11))
        self.assertEqual(Score.objects.count(), 1)
