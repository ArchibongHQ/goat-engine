"""Slice M (16 Dec 2026): first-half and second-half goals considered.

Peter 09:29 WAT lifted the 1st Half Over 0.5 cut: it competes on
merit like every other half-total line. Second-half goals best lines
must reach the Halves 10 pool (they were priced into
second_half_goals but the pool only read halves + both_halves).
Never Under-direction: Win Either Half No stays banned by the
existing under-direction checks, untouched here.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import goat_merge
import slip_builder


class TestFhOver05CutLifted(unittest.TestCase):
    def test_slip_whitelist_admits_fh_over_05(self):
        leg = {"market_family": "halves", "market": "1st Half - Over/Under",
               "outcome": "Over 0.5", "specifier": "total=0.5"}
        ok, reason = slip_builder.whitelist_check(leg)
        self.assertTrue(ok, reason)

    def test_merge_infers_halves_for_fh_over_05(self):
        self.assertEqual(
            goat_merge._infer_family("1st Half - Over/Under", "Over 0.5"),
            "halves")

    def test_story_builds_h1_over_05_leg(self):
        # Selector extraction stage five moved the market mapping into
        # selector_market_mapping.py beside story_selector.py.
        base = os.path.join(os.path.dirname(__file__), "..")
        src = (open(os.path.join(base, "story_selector.py")).read()
               + open(os.path.join(
                   base, "selector_market_mapping.py")).read())
        self.assertIn('("h1", "p_1h_over05")', src)
        self.assertIn('"H1 Over 0.5": "1st Half - Over/Under"', src)

    def test_batch5_prices_fh_every_offered_line(self):
        src = open(os.path.join(os.path.dirname(__file__), "..",
                                "build_batch5.py")).read()
        self.assertNotIn("for line in [1.5]:", src)


class TestHalves10PoolIncludesSecondHalfGoals(unittest.TestCase):
    def test_config_best_line_families(self):
        cfg = json.load(open(os.path.join(os.path.dirname(__file__), "..",
                                          "slips_config.json")))
        halves = [c for c in cfg["categories"]
                  if c["name"] == "halves_10"][0]
        self.assertIn("second_half_goals",
                      halves["build"]["best_line_families"])

    def test_fallback_sources(self):
        self.assertIn("second_half_goals",
                      slip_builder.FAMILY_BEST_LINE_SOURCES["halves"])


if __name__ == "__main__":
    unittest.main()
