#!/usr/bin/env python3
"""D15 tests: log-loss as the primary gate metric (calibration_gate.py).

The dual-score gate itself is unchanged (Brier AND log-loss must
improve — Foster & Hart); D15 names log-loss the PRIMARY of the two and
adds the constants. RPS is not a gate input anywhere here.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import calibration_gate as cg


def _rows(n, p_win, p_lose):
    probs, outcomes = [], []
    for i in range(n):
        if i % 2 == 0:
            probs.append(p_win)
            outcomes.append(1.0)
        else:
            probs.append(p_lose)
            outcomes.append(0.0)
    return probs, outcomes


class TestGateMetricConstants(unittest.TestCase):
    def test_log_loss_is_primary(self):
        self.assertEqual(cg.PRIMARY_GATE_METRIC, "log_loss")
        self.assertEqual(cg.SECONDARY_GATE_METRIC, "brier")
        self.assertEqual(cg.REPORTING_METRIC, "rps")


class TestDualScoreGate(unittest.TestCase):
    def test_accept_records_primary_metric(self):
        # Overconfident baseline (0.9 on every row, wins and losses):
        # T=2 flattens toward 0.5 and improves BOTH scores.
        base_p = [0.9] * 300
        out = [1.0, 0.0] * 150
        cand_p = [cg.apply_temperature_scale(p, 2.0) for p in base_p]
        res = cg.dual_score_gate(base_p, cand_p, out, family="totals")
        self.assertEqual(res["primary_metric"], "log_loss")
        self.assertIn("logloss", res)
        self.assertIn("brier", res)
        self.assertTrue(res["accept"])

    def test_insufficient_samples(self):
        base_p, out = _rows(50, 0.9, 0.1)
        cand_p = [cg.apply_temperature_scale(p, 2.0) for p in base_p]
        res = cg.dual_score_gate(base_p, cand_p, out, family="totals")
        self.assertFalse(res["accept"])
        self.assertIn("INSUFFICIENT_SAMPLES", res["reason"])

    def test_brier_only_win_rejected(self):
        # Genuine Foster & Hart case: the candidate improves Brier (CI
        # excludes zero) but NOT log-loss — one catastrophic
        # confident-wrong row (p=0.999999 on a loss) costs 13.8 nats,
        # outweighing small calibration gains elsewhere. The gate must
        # reject and say so.
        outcomes = [1.0, 0.0] * 150
        base = [0.6] * 300
        cand = []
        for i, y in enumerate(outcomes):
            if y == 1.0:
                cand.append(0.62)
            elif i == 1:
                cand.append(0.999999)  # catastrophic confident-wrong row
            else:
                cand.append(0.58)
        res = cg.dual_score_gate(base, cand, outcomes, family="totals")
        self.assertFalse(res["accept"])
        self.assertTrue(res["brier"]["improves"])
        self.assertFalse(res["logloss"]["improves"])
        self.assertIn("Brier improves but log-loss does not", res["reason"])

    def test_mean_scores_logloss_primary(self):
        b, l = cg.mean_scores([0.7, 0.3], [1.0, 0.0])
        self.assertAlmostEqual(b, ((0.7 - 1) ** 2 + (0.3 - 0) ** 2) / 2)
        import math
        self.assertAlmostEqual(l, (-math.log(0.7) - math.log(0.7)) / 2)


if __name__ == "__main__":
    unittest.main()
