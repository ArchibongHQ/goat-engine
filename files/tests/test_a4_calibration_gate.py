#!/usr/bin/env python3
"""Staged tests for P5 — the dual-score calibration-map gate + diagnostics.

STAGED: these tests live in the A4 staging dir and import the staged
``calibration_gate`` module (same dir). They do NOT touch live files.

Grounding: Foster & Hart 2026, arXiv:2605.26703 (calibeating need not
imply proper calibeating — a Brier-only win does not guarantee a log-loss
win); Wheatcroft 2019, arXiv:1908.08980 (ignorance/log-loss score
identifies perfect forecasts fastest; RPS is for reporting, not
decisions); Guo et al. 2017, arXiv:1706.04599 (temperature scaling);
Dimitriadis et al. 2023, arXiv:2301.10803 (MCB/DSC/UNC triptych);
Błasiok & Nakkiran 2023, arXiv:2309.12236 (SmoothECE).

The gate: a fitted calibration map ships ONLY if it improves BOTH
held-out Brier AND held-out log-loss, each with a paired 95% bootstrap
CI excluding zero, at n >= 300. A map that fails either is rejected and
the band map stays.

Run: python3 tests/test_a4_calibration_gate.py  (stdlib unittest only)
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from calibration_gate import (
    MIN_N, apply_temperature_scale, diagnostics_block, dual_score_gate,
    fit_temperature_scale, mcb_dsc_unc, reliability_table, smooth_ece,
)


def _outcomes_rate(rate_num, rate_den, n, offset=0):
    """Deterministic binary outcomes with win rate rate_num/rate_den."""
    return [1.0 if ((i + offset) % rate_den) < rate_num else 0.0
            for i in range(n)]


class TestDualScoreGate(unittest.TestCase):
    def test_accepts_map_improving_both_scores(self):
        # Overconfident baseline (claims 0.8, true rate 0.6) vs a
        # calibrated candidate (claims 0.6). Both Brier and log-loss
        # improve, CIs exclude zero at n=400.
        y = _outcomes_rate(6, 10, 400)
        base = [0.8] * 400
        cand = [0.6] * 400
        result = dual_score_gate(base, cand, y, family="1x2")
        self.assertTrue(result["accept"], result)
        self.assertTrue(result["brier"]["improves"])
        self.assertTrue(result["logloss"]["improves"])
        self.assertIn("never auto-applies", result["recommendation"])

    def test_rejects_brier_only_improvement(self):
        # Foster & Hart case: Brier improves but log-loss does NOT, so
        # the map must be rejected and the band map stays. Baseline
        # p=0.55 (true rate 0.65); candidate p=0.65 on 99% of rows and
        # confidently wrong (0.95) on 1% of rows that all lose. The
        # Brier gain in the bulk (+0.01/row) beats the tail loss; the
        # log-loss tail loss (-2.2/row) beats the bulk gain. n=8000 so
        # the Brier CI excludes zero while the log-loss CI includes it.
        # (Outlier rows are i%100==15: i%20==15, hence losers under the
        # 13/20 outcome pattern — verified, not assumed.)
        n = 8000
        y = _outcomes_rate(13, 20, n)  # 65% wins
        base = [0.55] * n
        cand = [0.95 if i % 100 == 15 else 0.65 for i in range(n)]
        self.assertTrue(all(y[i] == 0.0 for i in range(n) if i % 100 == 15))
        result = dual_score_gate(base, cand, y, family="1x2")
        self.assertFalse(result["accept"], result)
        self.assertTrue(result["brier"]["improves"])
        self.assertFalse(result["logloss"]["improves"])
        # The log-loss point estimate may be slightly positive; the
        # rejection is on the CI including zero — the gain is
        # indistinguishable from noise, which is exactly the Foster &
        # Hart point.
        self.assertLessEqual(result["logloss"]["ci95"][0], 0.0)
        self.assertIn("band map stays", result["reason"])

    def test_rejects_logloss_only_improvement(self):
        # Mirror case: log-loss improves but Brier WORSENS, so the map
        # must be rejected. Baseline p=0.6 on 98% of rows + confidently
        # wrong (0.999 on losing rows) on 2%; candidate p=0.75 on the
        # bulk (worse Brier) but 0.5 on the tail rows (fixes the
        # log-loss blow-up). n=1000.
        n = 1000
        y = []
        base = []
        cand = []
        for i in range(n):
            if i % 50 == 0:
                y.append(0.0)          # tail rows: all losers
                base.append(0.999)
                cand.append(0.5)
            else:
                y.append(1.0 if i % 10 < 6 else 0.0)  # 60% wins
                base.append(0.6)
                cand.append(0.75)
        result = dual_score_gate(base, cand, y, family="1x2")
        self.assertFalse(result["accept"], result)
        self.assertFalse(result["brier"]["improves"])
        self.assertTrue(result["logloss"]["improves"])
        self.assertIn("band map stays", result["reason"])

    def test_rejects_when_neither_improves(self):
        y = _outcomes_rate(6, 10, 400)
        base = [0.6] * 400
        cand = [0.5] * 400  # worse on both scores at a 60% win rate
        result = dual_score_gate(base, cand, y, family="1x2")
        self.assertFalse(result["accept"])
        self.assertFalse(result["brier"]["improves"])
        self.assertFalse(result["logloss"]["improves"])

    def test_fails_below_minn(self):
        y = _outcomes_rate(6, 10, 263)
        result = dual_score_gate([0.8] * 263, [0.6] * 263, y, family="1x2")
        self.assertFalse(result["accept"])
        self.assertIn("INSUFFICIENT_SAMPLES", result["reason"])
        self.assertEqual(result["n"], 263)
        self.assertLess(result["n"], MIN_N)

    def test_temperature_fit_then_gate_accepts_on_held_out(self):
        # End-to-end P5 flow: fit T on train rows (overconfident 0.8,
        # true rate 0.6), apply to HELD-OUT rows, gate judges. T > 1
        # (flattening) and the held-out map improves both scores.
        train_y = _outcomes_rate(6, 10, 400)
        test_y = _outcomes_rate(6, 10, 400, offset=3)
        T = fit_temperature_scale([0.8] * 400, train_y)
        self.assertGreater(T, 1.0)
        base = [0.8] * 400
        cand = [apply_temperature_scale(0.8, T)] * 400
        result = dual_score_gate(base, cand, test_y, family="1x2")
        self.assertTrue(result["accept"], result)

    def test_gate_is_deterministic(self):
        y = _outcomes_rate(6, 10, 400)
        a = dual_score_gate([0.8] * 400, [0.6] * 400, y, family="1x2")
        b = dual_score_gate([0.8] * 400, [0.6] * 400, y, family="1x2")
        self.assertEqual(a, b)

    def test_per_family_label_is_carried(self):
        y = _outcomes_rate(6, 10, 400)
        result = dual_score_gate([0.8] * 400, [0.6] * 400, y,
                                 family="corners")
        self.assertEqual(result["family"], "corners")


class TestCalibrationDiagnostics(unittest.TestCase):
    def test_miscalibration_shows_as_mcb_not_dsc(self):
        # A deliberately miscalibrated pick set (all confidences +10pts:
        # claims 0.7, true rate 0.6) must show up as MCB, not DSC.
        y = _outcomes_rate(6, 10, 400)
        cal = mcb_dsc_unc([0.6] * 400, y)
        mis = mcb_dsc_unc([0.7] * 400, y)
        self.assertTrue(cal["identity_holds"])
        self.assertTrue(mis["identity_holds"])
        self.assertGreater(mis["mcb"], cal["mcb"])
        self.assertGreater(mis["mcb"], 0.005)
        self.assertLess(cal["mcb"], 0.001)

    def test_smooth_ece_near_zero_when_calibrated(self):
        y = _outcomes_rate(6, 10, 400)
        self.assertLess(smooth_ece([0.6] * 400, y), 0.05)
        self.assertGreater(smooth_ece([0.8] * 400, y), 0.1)

    def test_reliability_table_counts_add_up(self):
        y = _outcomes_rate(6, 10, 400)
        probs = [0.6 if i % 2 else 0.8 for i in range(400)]
        table = reliability_table(probs, y)
        self.assertEqual(sum(b["n"] for b in table), 400)
        # the 0.6 bin's observed rate is near 0.6, the 0.8 bin's near 0.6
        b6 = table[6]
        b8 = table[8]
        self.assertEqual(b6["n"], 200)
        self.assertEqual(b8["n"], 200)
        self.assertAlmostEqual(b6["observed_rate"], 0.6, places=1)
        self.assertAlmostEqual(b8["observed_rate"], 0.6, places=1)

    def test_diagnostics_block_is_report_only(self):
        y = _outcomes_rate(6, 10, 400)
        block = diagnostics_block([0.7] * 400, y, family="totals")
        self.assertEqual(block["family"], "totals")
        self.assertEqual(block["n"], 400)
        self.assertIn("smooth_ece", block)
        self.assertIn("decomposition", block)
        self.assertTrue(block["decomposition"]["identity_holds"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
