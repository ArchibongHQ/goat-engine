"""P0-5 devig shadow: sum-to-1, longshot shrinkage, push-aware."""
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import devig_shadow as ds  # noqa: E402


class TestDevigShadow(unittest.TestCase):
    def test_3way_uses_shin_sums_to_1(self):
        rec = ds.shadow_record({"odds": [1.50, 3.80, 6.00],
                                "family": "1x2"})
        self.assertEqual(rec["method"], "shin")
        self.assertFalse(rec["decides"])
        for key in ("shadow_p", "power_p", "proportional_p"):
            self.assertAlmostEqual(sum(rec[key]), 1.0, places=5)

    def test_longshot_shrinkage_direction(self):
        # favourite-longshot: Shin/power give the longshot LESS than
        # proportional, the favourite MORE.
        rec = ds.shadow_record({"odds": [1.50, 3.80, 6.00],
                                "family": "1x2"})
        self.assertLess(rec["shadow_p"][2], rec["proportional_p"][2])
        self.assertGreater(rec["shadow_p"][0], rec["proportional_p"][0])
        self.assertLess(rec["shadow_minus_proportional"][2], 0)

    def test_2way_power_fallback_logged(self):
        rec = ds.shadow_record({"odds": [1.90, 1.90], "family": "btts"})
        self.assertEqual(rec["method"], "power")
        self.assertAlmostEqual(sum(rec["shadow_p"]), 1.0, places=5)

    def test_edge_recomputed_per_method(self):
        rec = ds.shadow_record({"odds": [1.50, 3.80, 6.00],
                                "family": "1x2",
                                "model_p": [0.65, 0.22, 0.13]})
        # longshot edge looks smaller under Shin than proportional:
        # proportional inflates longshot fair p, hiding negative edge
        # ... here model 0.13 < both, Shin edge is less negative.
        self.assertGreater(rec["edge_shadow"][2],
                           rec["edge_proportional"][2])

    def test_push_unknown_never_derived(self):
        rec = ds.shadow_record({"odds": [1.95, 1.95], "family": "dnb"})
        self.assertTrue(rec["push_capable"])
        self.assertIsNone(rec["push_prob"])
        self.assertIsNone(rec["unconditional_p"])
        self.assertAlmostEqual(sum(rec["conditional_p"]), 1.0, places=5)

    def test_push_external_source_unconditional_sums_to_1(self):
        rec = ds.shadow_record({
            "odds": [1.80, 2.10], "family": "ah", "line": -1.0,
            "push_prob": 0.12, "push_source": "scoreline model v1"})
        self.assertAlmostEqual(sum(rec["unconditional_p"]), 1.0,
                               places=5)
        self.assertEqual(rec["unconditional_p"][1], 0.12)

    def test_push_derived_from_prices_rejected(self):
        with self.assertRaises(ValueError):
            ds.shadow_record({
                "odds": [1.80, 2.10], "family": "ah", "line": -1.0,
                "push_prob": 0.12,
                "push_source": "derived from odds"})
        with self.assertRaises(ValueError):
            ds.shadow_record({
                "odds": [1.80, 2.10], "family": "ah", "line": -1.0,
                "push_prob": 0.12})  # no source named

    def test_whole_total_push_capable_half_total_not(self):
        whole = ds.shadow_record({"odds": [1.90, 1.90],
                                  "family": "totals", "line": 3.0})
        half = ds.shadow_record({"odds": [1.90, 1.90],
                                 "family": "totals", "line": 2.5})
        self.assertTrue(whole["push_capable"])
        self.assertNotIn("push_capable", half)

    def test_calibration_slope_recovers_known_truth(self):
        # outcomes drawn from Shin fair probs: slope ~1 for shadow,
        # proportional over-dispersed (slope >1 needed to fix it is
        # wrong direction check: fitted b on logit(prop p) > 1 means
        # prop p too close to uniform... assert shadow closer to 1)
        rng = random.Random(42)
        rows = []
        books = [[1.40, 4.20, 8.00], [2.10, 3.30, 3.60],
                 [1.80, 3.60, 4.50], [2.60, 3.10, 2.90]]
        for i in range(4000):
            odds = books[i % len(books)]
            p = ds.shadow_record({"odds": odds, "family": "1x2"})["shadow_p"]
            u, acc, oi = rng.random(), 0.0, 2
            for j, pj in enumerate(p):
                acc += pj
                if u <= acc:
                    oi = j
                    break
            rows.append({"odds": odds, "outcome": oi, "family": "1x2",
                         "date": "2026-12-%02d" % (1 + i % 28)})
        rep = ds.calibration_report(rows)
        self.assertEqual(rep["status"], "ok")
        self.assertAlmostEqual(rep["methods"]["shadow"]["slope"], 1.0,
                               delta=0.15)
        self.assertLess(rep["methods"]["shadow"]["brier"],
                        rep["methods"]["proportional"]["brier"])

    def test_calibration_insufficient_below_min_n(self):
        rep = ds.calibration_report(
            [{"odds": [1.5, 3.8, 6.0], "outcome": 0, "family": "1x2"}])
        self.assertEqual(rep["status"], "insufficient_data")


if __name__ == "__main__":
    unittest.main()
