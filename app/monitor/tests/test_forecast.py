from datetime import timedelta

from django.test import SimpleTestCase
from django.utils import timezone

from monitor.forecast import DAY, guess, of_devices

from .helpers import FakePrometheus


def days(*values):
    return {number * DAY: value for number, value in enumerate(values)}


class ForecastTests(SimpleTestCase):
    def test_needs_seven_days(self):
        self.assertFalse(guess({}).is_enough)
        self.assertFalse(guess(days(*range(50, 57))).is_enough)
        self.assertEqual(guess(days(*range(50, 58))).days, 43)

    def test_days_without_numbers_do_not_matter(self):
        self.assertEqual(guess({0: 50, DAY: 51, 9 * DAY: 59}).days, 41)

    def test_steady_or_shrinking_disk_never_fills(self):
        for values in (
            [60] * 20,
            range(80, 60, -1),
            [60, 61] * 10,
            [60 + n / 100 for n in range(20)],
        ):
            found = guess(days(*values))
            self.assertEqual((found.is_enough, found.days), (True, None))
            self.assertIn("một năm", found.text)

    def test_one_big_copy_or_clean_up_does_not_mislead(self):
        copied = [40] * 25 + [75, 75, 75]
        self.assertIsNone(guess(days(*copied)).days)
        growing = [60 + n for n in range(28)]
        cleaned = [value - (10 if n >= 24 else 0) for n, value in enumerate(growing)]
        self.assertAlmostEqual(guess(days(*cleaned)).days, 23, delta=2)

    def test_disk_that_grows_once_a_week(self):
        weekly = [50 + 3 * (n // 7) for n in range(29)]
        self.assertAlmostEqual(guess(days(*weekly)).days, 38 / 3 * 7, delta=12)

    def test_reads_each_disk(self):
        fake = FakePrometheus(self)
        rows = [({"device": "4", "disk": "C:"}, list(days(*range(80, 90)).items()))]
        fake.rows = {"eve:disk:percent": rows}
        found = of_devices([4])[4]["C:"]
        self.assertIn('{device=~"4"}[1d]', fake.asked[0])
        self.assertEqual(found.day, timezone.localdate() + timedelta(days=11))
        self.assertIn(f"{found.day:%d/%m/%Y}", found.text)
