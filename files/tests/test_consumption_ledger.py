"""Slice 5 consumption ledger: AST readers, display only vs pricing.

Every named shadow candidate must be accounted for. A pricing reader
with no promotion bar is unexplained and fails. A display only reader
is allowed and named. Registration of a bar is not promotion.

Run: python3 -m unittest tests.test_consumption_ledger (from files/)
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import consumption_ledger as cl
import promotion_bars as pb

CANDIDATES = ("ht_conversion", "referee", "travel", "altitude")


class TestConsumptionLedger(unittest.TestCase):
    def test_every_candidate_has_a_dated_bar(self):
        ids = {b["id"] for b in pb.load()["bars"]}
        for cand in CANDIDATES:
            self.assertIn("slice5-" + cand.replace("_", "-"), ids, cand)
        self.assertEqual(pb.check_registry(), [])

    def test_bars_are_not_lowered_and_roi_is_never_gate(self):
        bars = {b["id"]: b for b in pb.load()["bars"]}
        for cand in CANDIDATES:
            bar = bars["slice5-" + cand.replace("_", "-")]
            self.assertGreaterEqual(bar["min_days"], 7, cand)
            self.assertGreaterEqual(bar["min_paired_picks"], 3000, cand)
            self.assertLessEqual(bar["max_family_share"], 0.35, cand)
            self.assertFalse(bar["roi_is_gate"], cand)
            self.assertTrue(bar["doctrine_change"], cand)

    def test_no_unexplained_pricing_reader(self):
        ledger = cl.build_ledger()
        self.assertEqual(cl.unexplained(ledger), [])
        for cand in CANDIDATES:
            self.assertIn(cand, ledger["candidates"], cand)

    def test_referee_pricing_reader_is_named_not_hidden(self):
        entry = cl.build_ledger()["candidates"]["referee"]
        pricing = {(r["file"], r["key"]) for r in entry["pricing_readers"]}
        self.assertTrue(
            any(f == "story_selector.py" for f, _ in pricing), pricing)
        self.assertEqual(entry["bar_id"], "slice5-referee")
        self.assertFalse(entry["promoted"])

    def test_display_only_candidates_have_no_pricing_reader(self):
        ledger = cl.build_ledger()
        for cand in ("ht_conversion", "travel", "altitude"):
            entry = ledger["candidates"][cand]
            self.assertEqual(entry["pricing_readers"], [], cand)
            self.assertFalse(entry["promoted"], cand)

    def test_synthetic_pricing_reader_without_bar_is_unexplained(self):
        ledger = {"candidates": {"travel": {
            "bar_id": None, "promoted": False,
            "display_only_readers": [],
            "pricing_readers": [{"file": "story_selector.py",
                                 "line": 1, "key": "travel_distance"}]}}}
        self.assertTrue(cl.unexplained(ledger))

    def test_promotion_needs_bar_result_and_owner(self):
        bar = next(b for b in pb.load()["bars"]
                   if b["id"] == "slice5-referee")
        ok, reasons = pb.evaluate(bar, {})
        self.assertFalse(ok)
        self.assertTrue(reasons)


if __name__ == "__main__":
    unittest.main()
