"""Đăng nhập từ máy lạ, dò mật khẩu, nguồn nhật ký lạ (SEC-20, 23, 26)."""

from datetime import timedelta
from unittest import mock

from django.utils import timezone

from accounts.models import KnownPlace
from journal import alarm, watch
from journal.models import Alarm, Seen
from logs import store

from .test_watch import WatchTestCase

Kind = Alarm.Kind
LOGIN = "user {} logged in from {} via winbox"
EDIT = "filter rule changed by winbox-4/tcp-msg(winbox):{}@{}/terminal (x)"


class AlarmTestCase(WatchTestCase):
    def setUp(self):
        super().setUp()
        self.wrong, self.volume, self.day = [], [], []
        self.enterContext(mock.patch.object(store, "failures", lambda look: self.wrong))
        self.enterContext(mock.patch.object(store, "loudest", self.loudest))

    def loudest(self, look, limit):
        is_day = timezone.now() - store._time(look.start) > timedelta(hours=2)
        return self.day if is_day else self.volume

    def alarms(self):
        rows = Alarm.objects.filter(until__gt=timezone.now()).order_by("kind")
        return [(row.kind, row.device, row.is_urgent) for row in rows]


class StrangerTests(AlarmTestCase):
    def test_strange_address_then_an_edit(self):
        self.hear(LOGIN.format("admin", "10.0.0.66"))
        watch.collect(timezone.now())
        self.assertEqual(self.alarms(), [(Kind.LOGIN, self.fw, False)])
        self.hear(EDIT.format("admin", "10.0.0.66"))
        watch.collect(timezone.now())
        self.assertEqual(self.alarms(), [(Kind.LOGIN, self.fw, True)])

    def test_edit_alone_says_nothing(self):
        self.hear(EDIT.format("admin", "10.0.0.66"))
        watch.collect(timezone.now())
        self.assertEqual(self.alarms(), [])

    def test_place_known_from_evesystem_is_familiar(self):
        KnownPlace.objects.create(user=self.user, ip="10.0.0.7", seen_at=timezone.now())
        self.hear(LOGIN.format("admin", "10.0.0.7"))
        watch.collect(timezone.now())
        self.assertEqual(self.alarms(), [])

    def test_address_seen_last_week_is_familiar_yesterday_is_not(self):
        self.hear(LOGIN.format("admin", "10.0.0.7"))
        for days, is_strange in ((1, True), (8, False)):
            with self.subTest(days=days):
                Seen.objects.all().delete()
                Alarm.objects.all().delete()
                at = timezone.now() - timedelta(days=days)
                Seen.objects.create(
                    device=self.fw, at=at, mark="x", kind=Seen.Kind.LOGIN, address="10.0.0.7"
                )
                watch.collect(timezone.now())
                self.assertEqual(bool(self.alarms()), is_strange)

    def test_own_login_says_nothing(self):
        self.add_reader()
        name = self.fw.accounts.get(purpose="read").username
        self.hear(LOGIN.format(name, "10.0.0.66"))
        watch.collect(timezone.now())
        self.assertEqual(self.alarms(), [])


class GuessTests(AlarmTestCase):
    def test_five_wrong_then_a_login(self):
        now, places = timezone.now(), {"127.0.0.1": self.fw}
        self.wrong = [("127.0.0.1", 4)]
        alarm.watch_guesses(places, now)
        self.assertEqual(self.alarms(), [])
        self.wrong = [("127.0.0.1", 5), ("10.9.9.9", 50)]
        alarm.watch_guesses(places, now)
        self.assertEqual(self.alarms(), [(Kind.GUESS, self.fw, False)])
        KnownPlace.objects.create(user=self.user, ip="10.0.0.7", seen_at=now)
        self.hear(LOGIN.format("admin", "10.0.0.7"))
        watch.collect(timezone.now())
        self.assertEqual(self.alarms(), [(Kind.GUESS, self.fw, True)])

    def test_over_alarm_starts_afresh(self):
        now = timezone.now()
        alarm.raise_alarm(Kind.GUESS, self.fw, now - timedelta(days=1), alarm.LASTS, is_urgent=True)
        alarm.raise_alarm(Kind.GUESS, self.fw, now, alarm.LASTS)
        row = Alarm.objects.get()
        self.assertEqual((row.began_at, row.is_urgent), (now, False))


class VolumeTests(AlarmTestCase):
    def test_source_that_is_no_device(self):
        self.volume = [("127.0.0.1", 10)]
        alarm.watch_volume(timezone.now())
        self.assertEqual(self.alarms(), [])
        self.volume = [("127.0.0.1", 10), ("10.9.9.9", 1)]
        alarm.watch_volume(timezone.now())
        self.assertEqual(self.alarms(), [(Kind.SOURCE, None, False)])

    def test_burst_needs_both_a_floor_and_ten_times_the_usual(self):
        for lately, day, is_burst in (
            (49_000, 49_000, False),
            (60_000, 60_000, True),
            (60_000, 60_000 * 144, False),
        ):
            with self.subTest(lately=lately, day=day):
                Alarm.objects.all().delete()
                self.volume, self.day = [("127.0.0.1", lately)], [("127.0.0.1", day)]
                alarm.watch_volume(timezone.now())
                self.assertEqual(bool(self.alarms()), is_burst)
