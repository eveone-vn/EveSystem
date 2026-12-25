from datetime import UTC, datetime, timedelta
from unittest import mock

from django.http import QueryDict
from django.test import SimpleTestCase

from logs import chart, store

LOOK = store.Look(start="2026-12-24T07:23:00Z", end="2026-12-25T07:23:00Z")
END = datetime(2026, 12, 25, 7, 23, tzinfo=UTC)


class ChartTests(SimpleTestCase):
    def draw(self, found, hours=24, query=""):
        with mock.patch.object(store, "over_time", return_value=found) as asked:
            drawn = chart.draw(LOOK, END - timedelta(hours=hours), END, QueryDict(query))
        self.step = asked.call_args.args[1] if asked.called else None
        return drawn

    def test_every_period_fits_in_one_row(self):
        for hours in (0.25, 1, 6, 24, 24 * 7, 24 * 30):
            with self.subTest(hours):
                drawn = self.draw({END: (1, 0)}, hours)
                self.assertLessEqual(len(drawn["bars"]), chart.MOST_BARS + 1)
                self.assertGreater(len(drawn["bars"]), 10)

    def test_too_long_a_period_has_no_chart(self):
        self.assertIsNone(self.draw({END: (1, 0)}, 24 * 365))
        self.assertIsNone(self.step)

    def test_lines_land_in_the_right_column(self):
        at = datetime(2026, 12, 25, 6, 30, tzinfo=UTC)
        drawn = self.draw({at: (200, 1), at + timedelta(minutes=30): (100, 100)})
        self.assertEqual((self.step, drawn["step"]), (30, "30 phút"))
        one, two = [bar for bar in drawn["bars"] if bar["total"]]
        self.assertEqual((one["at"], one["tall"], one["red"]), (at, 97, 3))
        self.assertEqual((two["tall"], two["red"]), (0, 50))
        self.assertEqual((drawn["total"], drawn["bad"], drawn["top"]), (300, 101, 200))

    def test_half_days_start_at_midnight_in_vietnam(self):
        drawn = self.draw({END: (1, 0)}, 24 * 30)
        self.assertEqual(
            {(bar["at"].hour, bar["at"].minute) for bar in drawn["bars"]}, {(5, 0), (17, 0)}
        )

    def test_a_column_opens_its_own_time_and_keeps_the_filters(self):
        at = datetime(2026, 12, 25, 6, 30, tzinfo=UTC)
        drawn = self.draw({at: (5, 0)}, query="khoang=24h&muc=loi&truoc=x")
        link = QueryDict(next(bar["link"] for bar in drawn["bars"] if bar["link"]))
        self.assertEqual(
            link.dict(),
            {"muc": "loi", "khoang": "chon", "tu": "2026-12-25T13:30", "den": "2026-12-25T14:00"},
        )

    def test_nothing_found_has_no_chart(self):
        self.assertIsNone(self.draw({}))
