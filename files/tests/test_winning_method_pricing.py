"""Tests for winning method pricing candidate, lane 4410.

Purpose: prove the partition, the refusal paths, and that no fitted
input is ever replaced by an invented default.
"""

import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from winning_method_pricing import price_winning_method  # noqa: E402

SIX = [
    "Home in regular time",
    "Away in regular time",
    "Home in overtime",
    "Away in overtime",
    "Home on penalties",
    "Away on penalties",
]

FIT = {"value": 0.34, "source": "scored cup fit", "sample": 412}
SHOOT = {"value": 0.54, "source": "scored shootout fit", "sample": 96}


def offered(outcomes, odds=3.0):
    """Build offered rows with an exact identity triple."""
    return [
        {"market": "Winning Method", "specifier": "", "outcome": o,
         "odds": odds}
        for o in outcomes
    ]


def price(outcomes=SIX, **kw):
    """Price with fitted inputs unless a test removes them."""
    kw.setdefault("lh", 1.55)
    kw.setdefault("la", 1.10)
    kw.setdefault("overtime_scale", FIT)
    kw.setdefault("shootout_home", SHOOT)
    return price_winning_method(offered(outcomes), **kw)


class WinningMethodTest(unittest.TestCase):
    """Behaviour contract for slice 11a candidate."""

    def test_outcomes_sum_to_one(self):
        rows = price()
        self.assertEqual(len(rows), 6)
        total = sum(r["probability"] for r in rows)
        self.assertAlmostEqual(total, 1.0, places=9)
        self.assertTrue(all(r["selectable"] for r in rows))

    def test_regular_time_matches_grid(self):
        rows = {r["outcome"]: r for r in price()}
        # Independent Poisson check for the draw mass.
        pd = sum(
            math.exp(-1.55) * 1.55 ** k / math.factorial(k)
            * math.exp(-1.10) * 1.10 ** k / math.factorial(k)
            for k in range(25)
        )
        advance = (rows["Home in overtime"]["probability"]
                   + rows["Away in overtime"]["probability"]
                   + rows["Home on penalties"]["probability"]
                   + rows["Away on penalties"]["probability"])
        self.assertAlmostEqual(advance, pd, places=6)

    def test_missing_fitted_inputs_named_not_invented(self):
        rows = price(overtime_scale=None, shootout_home=None)
        by = {r["outcome"]: r for r in rows}
        self.assertIsNotNone(by["Home in regular time"]["probability"])
        for name in SIX[2:]:
            self.assertIsNone(by[name]["probability"])
            self.assertFalse(by[name]["selectable"])
            self.assertIn("fitted", by[name]["reason"])

    def test_unprovenanced_input_refused(self):
        rows = price(overtime_scale={"value": 0.34})
        by = {r["outcome"]: r for r in rows}
        self.assertIsNone(by["Home in overtime"]["probability"])
        self.assertIn("provenance", by["Home in overtime"]["reason"])

    def test_unknown_spelling_refused_by_name(self):
        rows = price(["Home in regular time", "Home wins somehow"])
        self.assertEqual(len(rows), 2)
        self.assertIsNone(rows[1]["probability"])
        self.assertIn("spelling", rows[1]["reason"])

    def test_draw_regular_overlap_named(self):
        rows = price(SIX + ["Draw in regular time"])
        draw = rows[-1]
        self.assertIsNotNone(draw["probability"])
        self.assertIn("overlap", draw["reason"])

    def test_two_legged_tie_skipped_and_named(self):
        rows = price(two_legged=True)
        self.assertTrue(all(r["probability"] is None for r in rows))
        self.assertTrue(all("two-legged" in r["reason"] for r in rows))

    def test_missing_rates_not_publicly_available(self):
        rows = price(lh=None)
        self.assertTrue(all(r["probability"] is None for r in rows))
        self.assertTrue(
            all("Not publicly available" in r["reason"] for r in rows))

    def test_advance_disagreement_printed(self):
        rows = price(to_qualify_home=0.99)
        self.assertTrue(
            any("disagreement" in (r["reason"] or "") for r in rows))

    def test_exact_triple_on_every_row(self):
        for r in price():
            self.assertEqual(r["market"], "Winning Method")
            self.assertEqual(r["specifier"], "")
            self.assertIn(r["outcome"], SIX)


if __name__ == "__main__":
    unittest.main()
