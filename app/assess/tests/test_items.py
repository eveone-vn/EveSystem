from types import SimpleNamespace

from ..criteria import BAD, BY_KEY, CRITERIA, GOOD, Found
from ..facts import Facts
from ..items import (
    Item,
    build,
    firewall_flow,
    nas_specs,
    pick,
    server_specs,
    solved,
    storage_specs,
    switch,
    ups_size,
)
from ..models import Choice, Rulebook
from ..score import Result
from .helpers import AssessTestCase


def item(key, tier=1, solves=("a",), needs="", stage=1):
    return Item(key, "lam", "ok", key, tier, stage, list(solves), "", [], "", "", needs=needs)


class BuildTests(AssessTestCase):
    def results(self, *keys, state=BAD):
        """Kết quả tự đặt: các tiêu chí này chưa đạt, còn lại đạt."""
        return [
            Result(row, Found(state if row.key in keys else GOOD, "Bằng chứng."), False)
            for row in CRITERIA
        ]

    def build(self, *keys):
        return {row.key: row for row in build(self.facts(), self.results(*keys))}

    def test_every_failed_criterion_has_a_way_to_fix(self):
        """Kể cả khi quản trị viên tự khai Chưa đạt nên không có tên thiết bị nào."""
        self.need.rank = 3
        self.need.save()
        for row in CRITERIA:
            if row.key in ("eos", "swcu", "bh"):
                continue
            with self.subTest(key=row.key):
                found = self.build(row.key)
                self.assertTrue(any(row.key in item.solves for item in found.values()))
        for key in ("eos", "swcu", "bh"):
            results = self.results(key)
            next(row for row in results if row.key == key).found.devices = [self.fw]
            found = build(self.facts(), results)
            self.assertTrue(any(key in item.solves for item in found), key)

    def test_items_explain_themselves(self):
        for found in self.build(*BY_KEY).values():
            for text in (found.title, found.why, found.math, found.risk, found.stage_name):
                self.assertTrue(text, found.key)
            self.assertTrue(found.specs, found.key)
            self.assertLessEqual(len(found.key), 40)
            self.assertIn(found.tier, Choice.Tier.values)

    def test_nothing_wrong_nothing_to_buy(self):
        self.assertEqual(self.build(), {})

    def test_backup_on_its_own_host_needs_a_box(self):
        self.dc.server_role.__class__.objects.update(backup_to=self.esxi)
        found, _ = self.items()
        self.assertIn("nas-1", found)

    def test_sizes_show_their_formula(self):
        facts = self.facts()
        flow, how = firewall_flow(facts)
        self.assertEqual(flow, "900 Mbps")
        self.assertIn("600 Mbps × 1,5", how)
        specs, how = server_specs(facts)
        self.assertIn("RAM từ 192 GB", specs)
        self.assertIn("142 GB × 1,2 = 171 GB", how)
        specs, how = storage_specs(facts)
        self.assertIn("Dung lượng dùng được từ 13 TB", specs)
        self.assertIn("7,4 TB đang dùng × 1,2 ÷ 0,7 = 13 TB", how)
        self.assertEqual(ups_size(facts)[0], "3")
        self.assertIn("2,01 kVA", ups_size(facts)[1])

    def test_no_number_no_guess(self):
        self.need.internet = self.need.ram = self.need.storage = self.need.watts = None
        self.need.save()
        facts = self.facts()
        for size, how in (firewall_flow(facts), ups_size(facts)):
            self.assertEqual(size, "")
            self.assertIn("Phiếu nhu cầu chưa có số này", how)
        for specs, how in (server_specs(facts), nas_specs(facts)):
            self.assertIn("chưa tính được", specs[0])
            self.assertIn("Phiếu nhu cầu chưa có số này", how)

    def test_factor_changes_the_size(self):
        facts = Facts(self.hq, book=Rulebook(factors={"tuong-lua": 2, "cong-suat": 0.7}))
        self.assertEqual(firewall_flow(facts)[0], "1,2 Gbps")
        self.assertIn("÷ 0,7 ", ups_size(facts)[1])


class PickTests(AssessTestCase):
    ITEMS = (
        item("one"),
        item("two", 2),
        item("three", 3, needs="two"),
        item("four", 3, ("a", "b")),
    )

    def test_pick_by_tier_then_by_hand(self):
        self.assertEqual(pick(self.ITEMS, 1), {"one"})
        self.assertEqual(pick(self.ITEMS, 3), {"one", "two", "three", "four"})
        self.assertEqual(pick(self.ITEMS, 1, dropped=["one"], added=["four", "la"]), {"four"})

    def test_item_goes_when_what_it_needs_goes(self):
        self.assertEqual(pick(self.ITEMS, 3, dropped=["two"]), {"one", "four"})
        self.assertEqual(pick((item("x", needs="gone"),), 1), {"x"})

    def test_criterion_is_solved_only_when_all_its_items_are_done(self):
        self.assertEqual(solved(self.ITEMS, {"one", "two", "three"}), set())
        self.assertEqual(solved(self.ITEMS, {"four"}), {"b"})
        self.assertEqual(solved(self.ITEMS, {"one", "two", "three", "four"}), {"a", "b"})

    def test_switch_pulls_in_what_is_needed(self):
        choice = SimpleNamespace(tier=1, dropped=["cu"], added=[])
        self.assertEqual(switch(choice, self.ITEMS, "three").key, "two")
        self.assertEqual((choice.dropped, choice.added), ([], ["three", "two"]))
        self.assertIsNone(switch(choice, self.ITEMS, "one"))
        self.assertEqual(choice.dropped, ["one"])
        switch(choice, self.ITEMS, "one")
        switch(choice, self.ITEMS, "two")
        self.assertEqual((choice.dropped, choice.added), ([], ["three"]))
        self.assertEqual(pick(self.ITEMS, 1, choice.dropped, choice.added), {"one"})
        self.assertIsNone(switch(choice, self.ITEMS, "khong-co"))
