"""P0-6 goals-rich harm monitor: always-valid CS, HARM flag."""
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import goals_rich_harm_monitor as hm  # noqa: E402


def rows(diffs, cat="three_odds"):
    return [{"category": cat, "date": "2026-12-14",
             "profit_with": d, "profit_without": 0.0} for d in diffs]


class TestHarmMonitor(unittest.TestCase):
    def test_pair_profit(self):
        self.assertEqual(hm.pair_profit(2.5, "win"), 1.5)
        self.assertEqual(hm.pair_profit(2.5, "lose"), -1.0)
        self.assertEqual(hm.pair_profit(2.5, "push"), 0.0)

    def test_clear_harm_flags(self):
        rng = random.Random(7)
        diffs = [rng.choice([-1.0, -0.8, 0.2]) for _ in range(300)]
        rep = hm.monitor(rows(diffs), kill_switch=False)
        self.assertEqual(rep["status"], "HARM")
        self.assertLess(rep["primary_pooled"]["cs_hi"], -hm.DELTA_HARM)
        self.assertIn("SAME DAY", rep["recommendation"])
        self.assertIn("never flips", rep["recommendation"])
        self.assertFalse(rep["decides"])

    def test_no_diff_no_harm(self):
        rng = random.Random(11)
        diffs = [rng.choice([-0.5, 0.5]) for _ in range(300)]
        rep = hm.monitor(rows(diffs))
        self.assertIn(rep["status"], ("OK", "WATCH"))
        self.assertLess(rep["primary_pooled"]["cs_lo"], 0.0)
        self.assertGreater(rep["primary_pooled"]["cs_hi"], 0.0)

    def test_benefit_not_harm(self):
        rng = random.Random(3)
        diffs = [rng.choice([0.8, 1.0, -0.2]) for _ in range(300)]
        rep = hm.monitor(rows(diffs, cat="goal_rush"))
        self.assertEqual(rep["status"], "OK")
        self.assertGreater(rep["primary_pooled"]["cs_lo"], 0.0)

    def test_insufficient_below_min_n_even_if_awful(self):
        rep = hm.monitor(rows([-1.0] * 10))
        self.assertEqual(rep["status"], "INSUFFICIENT")

    def test_other_categories_ignored(self):
        rep = hm.monitor(rows([-1.0] * 100, cat="top_5"))
        self.assertEqual(rep["rows_ignored_other_category"], 100)
        self.assertEqual(rep["status"], "INSUFFICIENT")

    def test_out_of_bound_diff_rejected_not_clipped(self):
        with self.assertRaises(ValueError):
            hm.confidence_sequence([4.0] * 50)

    def test_cs_coverage_at_true_mean(self):
        # always-valid CS should cover the true mean ~95%+ of runs
        rng = random.Random(99)
        covered = 0
        trials = 60
        for _ in range(trials):
            diffs = [rng.choice([-1.0, 1.4]) for _ in range(120)]
            true_mean = 0.2  # 0.5*(-1)+0.5*1.4
            lo, hi = hm.confidence_sequence(diffs)
            if lo <= true_mean <= hi:
                covered += 1
        self.assertGreaterEqual(covered / trials, 0.88)

    def test_leg_form_rows(self):
        r = [{"category": "goal_rush",
              "with": {"odds": 2.0, "result": "lose"},
              "without": {"odds": 2.0, "result": "win"}}] * 40
        rep = hm.monitor(r)
        self.assertEqual(rep["primary_pooled"]["mean_diff_per_unit"],
                         -2.0)


    def test_min_30_gate_exact(self):
        self.assertEqual(hm.monitor(rows([-1.0] * 29))["status"],
                         "INSUFFICIENT")
        rep = hm.monitor(rows([-1.0] * 30))
        self.assertEqual(rep["status"], "HARM")
        self.assertLess(rep["primary_pooled"]["cs_hi"], -0.02)

    def test_cs_threshold_boundary_strict(self):
        # HARM iff cs_hi < -0.02 exactly: at -0.02 it is not HARM.
        orig = hm.confidence_sequence
        try:
            for hi, expected in ((-0.020001, "HARM"),
                                 (-0.02, "WATCH"),
                                 (-0.019999, "WATCH")):
                hm.confidence_sequence = (
                    lambda diffs, alpha=hm.ALPHA, bound=hm.BOUND_R,
                    _hi=hi: (-0.5, _hi))
                rep = hm.monitor(rows([-0.1] * 40))
                self.assertEqual(rep["status"], expected, hi)
        finally:
            hm.confidence_sequence = orig

    def test_reconstructed_never_mixed_with_live(self):
        live = rows([0.1] * 40)
        recon = [dict(r, source="reconstructed")
                 for r in rows([-1.0] * 100)]
        rep = hm.monitor(live + recon)
        self.assertEqual(rep["n_live_paired_units"], 40)
        self.assertEqual(rep["n_reconstructed_paired_units"], 100)
        self.assertEqual(rep["primary_pooled"]["n"], 40)
        self.assertNotEqual(rep["status"], "HARM")
        self.assertEqual(rep["reconstructed"]["pooled"]["n"], 100)
        # reconstructed alone cannot reach a verdict either
        rep2 = hm.monitor(recon)
        self.assertEqual(rep2["status"], "INSUFFICIENT")
        self.assertEqual(rep2["primary_pooled"]["n"], 0)

    def test_kill_switch_human_only(self):
        rep = hm.monitor(rows([-1.0] * 60), kill_switch=False)
        self.assertEqual(rep["status"], "HARM")
        self.assertFalse(rep["decides"])
        self.assertFalse(rep["kill_switch_current"])
        self.assertIn("never flips", rep["recommendation"])
        # the monitor module writes no config anywhere
        with open(hm.__file__, encoding="utf-8") as f:
            src = f.read()
        self.assertNotIn("slips_config.json", src.replace(
            "slips_config \"\n            \"global.goals_rich.kill_switch",
            ""))
        self.assertNotIn("open(", src.split("def main")[0])


if __name__ == "__main__":
    unittest.main()
