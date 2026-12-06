#!/usr/bin/env python3
"""Tests for significance_gate.py (ORACLE import item 4, gate half).

Standalone: python3 tests/test_item4_gate.py  (stdlib unittest only).
The gate is a verbatim port of ORACLE tools/walkforward_backtest.py:70-104
(RPS, min_n 300, floor 0.002, CI_upper < 0, bootstrap n=1000, advisory
only). Synthetic rows are clearly labelled SYNTHETIC.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from significance_gate import (
    MIN_N, EFFECT_FLOOR, GATE_BOOTSTRAP_RESAMPLES, bootstrap_ci,
    deflated_floor, adjusted_ci_level, gate_check,
    gate_check_for_review, rps, significance_accept_gate,
)


def synthetic_rps_rows(n, baseline_probs, candidate_probs=None, seed=7):
    """SYNTHETIC build_rows-shaped rows: n fixtures, outcomes cycling
    home/draw/away in a fixed 6/2/2 pattern, with 1X2 probabilities.
    Returns (baseline_rows, candidate_rows or None). Deterministic."""
    outcomes = (["home"] * 6 + ["draw"] * 2 + ["away"] * 2)
    base_rows = []
    cand_rows = []
    for i in range(n):
        outcome = outcomes[i % 10]
        base_rows.append({"eventId": f"sr:match:100000{i}",
                          "probabilities": dict(zip(
                              ("home", "draw", "away"), baseline_probs)),
                          "outcome": outcome,
                          "returned": 1.5 if outcome == "home" else 0.0,
                          "odds": 1.5})
        if candidate_probs is not None:
            cand_rows.append({"eventId": f"sr:match:100000{i}",
                              "probabilities": dict(zip(
                                  ("home", "draw", "away"), candidate_probs)),
                              "outcome": outcome,
                              "returned": 1.5 if outcome == "home" else 0.0,
                              "odds": 1.5})
    return base_rows, (cand_rows or None)


class TestWalkforwardGateVerbatim(unittest.TestCase):
    def test_fails_at_n263_the_2dec_population(self):
        # The 2 Dec 06:30 review population: v3 62 + v4 70 + 93 fallback
        # picks + NU4BPM 38 legs = ~263 rows. No candidate config exists
        # yet AND n < 300: measurement-only on two independent grounds.
        rows, _ = synthetic_rps_rows(263, (0.4, 0.3, 0.3))
        result = gate_check_for_review(rows)
        self.assertFalse(result["accept"])
        self.assertIn("MEASUREMENT ONLY", result["reason"])
        self.assertIn("below minN 300", result["reason"])
        self.assertEqual(result["summary"]["n"], 263)
        self.assertLess(result["summary"]["n"], MIN_N)

    def test_fails_at_n263_even_with_candidate(self):
        rows, cand = synthetic_rps_rows(263, (0.4, 0.3, 0.3), (0.6, 0.2, 0.2))
        result = gate_check_for_review(rows, candidate_rows=cand)
        self.assertFalse(result["accept"])
        self.assertIn("INSUFFICIENT_SAMPLES", result["reason"])

    def test_fails_at_n299(self):
        rows, cand = synthetic_rps_rows(299, (0.4, 0.3, 0.3), (0.6, 0.2, 0.2))
        result = gate_check_for_review(rows, candidate_rows=cand)
        self.assertFalse(result["accept"])

    def test_accepts_synthetic_n400_with_real_rps_improvement(self):
        # SYNTHETIC: 400 fixtures, candidate (0.6,0.2,0.2) vs baseline
        # (0.4,0.3,0.3) against a 6/2/2 home/draw/away outcome mix:
        # mean RPS delta ≈ -0.025, CI upper < 0.
        rows, cand = synthetic_rps_rows(400, (0.4, 0.3, 0.3), (0.6, 0.2, 0.2))
        result = gate_check_for_review(rows, candidate_rows=cand)
        self.assertTrue(result["accept"], result)
        self.assertLess(result["delta"], -0.01)
        self.assertLess(result["ci_upper"], 0.0)
        self.assertIn("ACCEPTED", result["reason"])
        self.assertIn("never auto-applies", result["recommendation"])

    def test_rejects_when_ci_upper_above_zero(self):
        # SYNTHETIC paired RPS diffs: mean -0.005 (above the floor) but
        # sd 0.2 over 400 rows -> the 95% CI straddles zero.
        baseline = [0.20] * 400
        candidate = [0.20 + d for d in ([0.195] * 200 + [-0.205] * 200)]
        result = significance_accept_gate(baseline, candidate)
        self.assertFalse(result["accept"])
        self.assertGreaterEqual(result["ci_upper"], 0.0)
        self.assertIn("CI upper", result["reason"])

    def test_rejects_below_effect_floor(self):
        baseline = [0.20] * 400
        candidate = [0.199] * 400  # |delta| = 0.001 < 0.002
        result = significance_accept_gate(baseline, candidate)
        self.assertFalse(result["accept"])
        self.assertIn("BELOW_EFFECT_SIZE_FLOOR", result["reason"])

    def test_rps_values(self):
        # Certain home win priced (1.0, 0, 0) scores 0; a (0.5,0.25,0.25)
        # triple against a home win scores (0.25+0.0625)/2 = 0.15625.
        self.assertAlmostEqual(rps({"home": 1.0, "draw": 0.0, "away": 0.0}, "home"), 0.0)
        self.assertAlmostEqual(
            rps({"home": 0.5, "draw": 0.25, "away": 0.25}, "home"), 0.15625)

    def test_seeded_reproducible(self):
        baseline = [0.20 + (i % 7) * 0.01 for i in range(400)]
        candidate = [b - 0.03 - (i % 5) * 0.002 for i, b in enumerate(baseline)]
        a = significance_accept_gate(baseline, candidate)
        b = significance_accept_gate(baseline, candidate)
        self.assertEqual(a, b)
        c = significance_accept_gate(baseline, candidate, seed=99)
        self.assertNotEqual((a["ci_lower"], a["ci_upper"]),
                            (c["ci_lower"], c["ci_upper"]))


class TestGateTrials(unittest.TestCase):
    def test_trial_count_deflates_the_bar(self):
        self.assertAlmostEqual(deflated_floor(1), EFFECT_FLOOR)
        self.assertAlmostEqual(deflated_floor(4), EFFECT_FLOOR * 2.0)
        self.assertAlmostEqual(adjusted_ci_level(1), 0.95)
        self.assertAlmostEqual(adjusted_ci_level(5), 0.99)

    def test_marginal_effect_passes_at_1_trial_fails_at_10(self):
        # SYNTHETIC: paired diffs with mean -0.004 — clears the 1-trial
        # floor (0.002) but not the 10-trial floor (0.002*sqrt(10)).
        baseline = [0.20] * 400
        candidate = [0.20 - 0.004] * 400
        # drive the gate with the trial-deflated floor/level directly:
        # trials=1 is the verbatim ORACLE gate, trials=10 deflates it.
        r1 = significance_accept_gate(
            baseline, candidate, effect_size_floor=deflated_floor(1),
            alpha=adjusted_ci_level(1))
        self.assertTrue(r1["accept"], r1)
        r10 = significance_accept_gate(
            baseline, candidate, effect_size_floor=deflated_floor(10),
            alpha=adjusted_ci_level(10))
        self.assertFalse(r10["accept"])
        self.assertIn("BELOW_EFFECT_SIZE_FLOOR", r10["reason"])

    def test_gate_never_auto_applies(self):
        rows, cand = synthetic_rps_rows(400, (0.4, 0.3, 0.3), (0.6, 0.2, 0.2))
        result = gate_check_for_review(rows, candidate_rows=cand)
        self.assertTrue(result["accept"])
        self.assertIn("never auto-applies", result["recommendation"])
        self.assertIn("human decision", result["recommendation"])


class TestSecondaryRoiCheck(unittest.TestCase):
    """gate_check (ROI, bootstrap 2000) is supporting evidence only."""

    def test_passes_synthetic_n400_with_real_effect(self):
        values = [0.5 if i % 5 else -1.0 for i in range(400)]
        result = gate_check(400, 0.2, values=values)
        self.assertEqual(result["decision"], "PASS", result)
        self.assertGreater(result["ci_lo"], 0.0)

    def test_fails_when_ci_includes_zero(self):
        values = [1.0] * 202 + [-1.0] * 198
        effect = sum(values) / len(values)
        self.assertAlmostEqual(effect, 0.01)
        result = gate_check(400, effect, values=values)
        self.assertEqual(result["decision"], "FAIL", result)
        self.assertIn("includes zero", result["reason"])

    def test_fails_at_n263(self):
        values = [0.5 if i % 5 else -1.0 for i in range(263)]
        result = gate_check(263, 0.2, values=values)
        self.assertEqual(result["decision"], "FAIL")
        self.assertIn("insufficient data", result["reason"])

    def test_bootstrap_seeded_reproducible(self):
        values = [0.5, -1.0, 1.2, -1.0, 0.3] * 80
        self.assertEqual(bootstrap_ci(values), bootstrap_ci(values))
        self.assertNotEqual(bootstrap_ci(values),
                            bootstrap_ci(values, seed=999))


class TestSharpFieldsOptional(unittest.TestCase):
    """sharp_clv / clvSourceQuality are optional, informational-only,
    and never change the gate decision (Peter-approved probe follow-up)."""

    def test_sharp_absent_summary_is_none_gate_unaffected(self):
        rows, cand = synthetic_rps_rows(400, (0.4, 0.3, 0.3), (0.6, 0.2, 0.2))
        result = gate_check_for_review(rows, candidate_rows=cand)
        self.assertTrue(result["accept"])
        self.assertIsNone(result["summary"]["sharp"])

    def test_sharp_present_is_reported_not_decisive(self):
        rows, cand = synthetic_rps_rows(400, (0.4, 0.3, 0.3), (0.6, 0.2, 0.2))
        for i, r in enumerate(rows):
            r["sharp_clv"] = 0.02 if i % 2 == 0 else -0.01
            r["clvSourceQuality"] = "TICK_LEVEL" if i % 3 else "KICKOFF_PROXY"
        result = gate_check_for_review(rows, candidate_rows=cand)
        self.assertTrue(result["accept"])  # same decision as without sharp
        sharp = result["summary"]["sharp"]
        self.assertEqual(sharp["n_sharp"], 400)
        self.assertAlmostEqual(sharp["mean_sharp_clv"], 0.005, places=6)
        self.assertEqual(sharp["by_quality"]["TICK_LEVEL"]["n"], 400 - 134)
        self.assertEqual(sharp["by_quality"]["KICKOFF_PROXY"]["n"], 134)
        # and the same rows WITHOUT sharp fields decide identically
        plain_rows, plain_cand = synthetic_rps_rows(
            400, (0.4, 0.3, 0.3), (0.6, 0.2, 0.2))
        plain = gate_check_for_review(plain_rows, candidate_rows=plain_cand)
        self.assertEqual(plain["accept"], result["accept"])
        self.assertEqual(plain["delta"], result["delta"])

    def test_sharp_partial_coverage_counts_only_present_rows(self):
        rows, _ = synthetic_rps_rows(263, (0.4, 0.3, 0.3))
        rows[0]["sharp_clv"] = 0.05
        rows[0]["clvSourceQuality"] = "TICK_LEVEL"
        result = gate_check_for_review(rows)
        self.assertFalse(result["accept"])  # still measurement-only
        self.assertEqual(result["summary"]["sharp"]["n_sharp"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
