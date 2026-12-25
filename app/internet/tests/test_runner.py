from datetime import datetime, timedelta
from unittest import mock

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from internet import client, runner
from internet.models import NetSettings, SpeedTest

State = SpeedTest.State
RESULT = {"down": 482.0, "up": 201.0, "ping": 31.0, "jitter": 1.0, "server": "Singapore"}


def at(hour, minute=0, day=25):
    return timezone.make_aware(datetime(2026, 12, day, hour, minute))


class Box:
    def __init__(self, test):
        self.now, self.asked, self.is_down = {}, [], False
        for name in ("state", "measure", "list_servers"):
            patch = mock.patch.object(client, name, getattr(self, name))
            patch.start()
            test.addCleanup(patch.stop)

    def state(self):
        if self.is_down:
            raise client.BoxDown
        return self.now

    def measure(self, job, server):
        self.asked.append((job, server))
        self.now = {"job": job, "busy": True}
        return True

    def list_servers(self, job):
        return self.measure(job, None)

    def done(self, **result):
        self.now = {"job": self.now["job"], "busy": False} | result


class RunnerTests(TestCase):
    def setUp(self):
        self.box = Box(self)
        NetSettings.objects.create(pk=1, listed_at=at(0))

    def test_runs_twice_a_day(self):
        runner.tick(at(6, 29))
        self.assertFalse(SpeedTest.objects.exists())
        runner.tick(at(6, 30))
        test = SpeedTest.objects.get()
        self.assertEqual((test.state, test.by), (State.RUNNING, None))
        self.box.done(value=RESULT)
        runner.tick(at(6, 31))
        test.refresh_from_db()
        self.assertEqual((test.state, test.down, test.server), (State.DONE, 482, "Singapore"))
        runner.tick(at(6, 45))
        self.assertEqual(SpeedTest.objects.count(), 1)
        runner.tick(at(12, 31))
        self.assertEqual(SpeedTest.objects.count(), 2)

    def test_late_start_catches_up_for_one_hour(self):
        runner.tick(at(7, 31))
        self.assertFalse(SpeedTest.objects.exists())
        runner.tick(at(13, 29))
        self.assertTrue(SpeedTest.objects.exists())

    def test_switched_off(self):
        NetSettings.objects.update(is_on=False)
        runner.tick(at(6, 30))
        self.assertFalse(SpeedTest.objects.exists())

    def test_ten_minutes_apart(self):
        self.assertTrue(runner.add(at(9)))
        SpeedTest.objects.update(state=State.DONE)
        self.assertIsNone(runner.add(at(9, 9)))
        self.assertTrue(runner.add(at(9, 10)))

    def test_one_at_a_time(self):
        SpeedTest.objects.create(created_at=at(9))
        with self.assertRaises(IntegrityError), transaction.atomic():
            SpeedTest.objects.create(created_at=at(10))
        self.assertIsNone(runner.add(at(10)))

    def test_box_that_never_answers(self):
        self.box.is_down = True
        runner.add(at(9))
        runner.tick(at(9, 4))
        self.assertEqual(SpeedTest.objects.get().state, State.WAITING)
        runner.tick(at(9, 6))
        test = SpeedTest.objects.get()
        self.assertEqual((test.state, test.error), (State.FAILED, runner.NO_BOX))

    def test_failures_are_told(self):
        for answer, text in (
            ({"error": "Máy chủ đo không trả lời"}, "Máy chủ đo không trả lời"),
            ({"job": "", "busy": False}, "khởi động lại"),
        ):
            with self.subTest(text=text):
                SpeedTest.objects.all().delete()
                runner.add(at(9))
                runner.tick(at(9))
                self.box.done(**answer)
                runner.tick(at(9, 1))
                test = SpeedTest.objects.get()
                self.assertEqual(test.state, State.FAILED)
                self.assertIn(text, test.error)

    def test_server_list_every_week(self):
        NetSettings.objects.update(listed_at=None)
        runner.tick(at(9))
        self.assertEqual(self.box.asked, [("may-chu", None)])
        self.box.done(value=[[7, "Singapore"]])
        runner.tick(at(9, 1))
        setup = NetSettings.load()
        self.assertEqual(setup.servers, [[7, "Singapore"]])
        runner.tick(at(9, 2))
        self.assertEqual(len(self.box.asked), 1)
        NetSettings.objects.update(listed_at=at(9) - timedelta(days=8))
        self.box.done(error="lỗi")
        runner.tick(at(9, 3))
        setup.refresh_from_db()
        self.assertEqual(setup.servers, [[7, "Singapore"]])
        self.assertEqual(setup.listed_at, at(10, 3) - runner.LIST_AGAIN)
