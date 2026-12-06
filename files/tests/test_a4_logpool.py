#!/usr/bin/env python3
"""Staged tests for P1 — the log-opinion-pool-weight gate (Pitcan 2026).

STAGED: these tests live in the A4 staging dir and import the staged
``logpool_gate`` module (same dir). They do NOT touch live files. The
coordinator lands them beside the module when the patch lands.

Grounding: Pitcan 2026, arXiv:2608.11505 — tuned Dixon-Coles, 7,220 Serie
A matches, 53.4% accuracy, RPS 0.1972 vs market 0.1905, fitted pool
weight 0.000 (boundary solution). The tests below reproduce the three
situations the proposal names: placebo w ≈ 0, genuinely informative
signal w > 0, and the mutation — a candidate that beats the market on
raw accuracy but earns w = 0 must be rejected.

Run: python3 tests/test_a4_logpool.py  (stdlib unittest only)
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from logpool_gate import (
    MIN_N, fit_logpool_weight, gate_for_rows, logpool_gate, pooled_probs,
)


def _rows(n, model_fn, market_fn, outcome_fn):
    rows = []
    for i in range(n):
        rows.append({"eventId": f"sr:match:200000{i}",
                     "probabilities": model_fn(i),
                     "market_probabilities": market_fn(i),
                     "outcome": outcome_fn(i)})
    return rows


def _outcome_70_15_15(i):
    # Deterministic 70% home / 15% draw / 15% away outcome stream.
    r = i % 20
    if r < 14:
        return "home"
    if r < 17:
        return "draw"
    return "away"


def _outcome_60_20_20(i):
    r = i % 10
    if r < 6:
        return "home"
    if r < 8:
        return "draw"
    return "away"


class TestLogpoolGate(unittest.TestCase):
    def test_placebo_flat_model_earns_w_zero(self):
        # Placebo: last-season-style flat ratings (1/3, 1/3, 1/3) vs an
        # informative market (0.6, 0.2, 0.2) on 60/20/20 outcomes.
        # Pooling toward flat can only worsen log-loss: w must be 0.
        rows = _rows(400, lambda i: (1 / 3, 1 / 3, 1 / 3),
                     lambda i: (0.6, 0.2, 0.2), _outcome_60_20_20)
        result = gate_for_rows(rows, market_source="sportybet-ng proportional")
        self.assertFalse(result["accept"])
        self.assertEqual(result["w"], 0.0)
        self.assertIn("w = 0.000", result["reason"])

    def test_informative_model_earns_w_positive_and_accepts(self):
        # Genuinely informative signal: model (0.75, 0.125, 0.125) vs
        # market (0.45, 0.275, 0.275) on 70/15/15 outcomes. The model
        # is better on log-loss by ~0.12 nats; w > 0 and the paired CI
        # on the improvement must exclude zero at n=400.
        rows = _rows(400, lambda i: (0.75, 0.125, 0.125),
                     lambda i: (0.45, 0.275, 0.275), _outcome_70_15_15)
        result = gate_for_rows(rows, market_source="sportybet-ng proportional")
        self.assertTrue(result["accept"], result)
        self.assertGreater(result["w"], 0.0)
        self.assertGreater(result["ci_lower"], 0.0)
        self.assertIn("never auto-applies", result["recommendation"])

    def test_mutation_competitive_accuracy_with_w_zero_is_rejected(self):
        # MUTATION TEST (proposal's own, stated precisely): a candidate
        # whose accuracy LOOKS competitive — here 60%, matching the
        # market's — but earns w = 0 must be rejected. This is Pitcan's
        # point: 53.4% accuracy looks competitive, yet the pool weight
        # is 0.000. The model is catastrophically overconfident (0.99
        # on home every row); its log-loss (2.13 nats) is far worse
        # than the market's (0.95), so no pool weight helps and w = 0.
        # Note on wording: against a CALIBRATED market no model can
        # strictly beat it on argmax accuracy without carrying signal
        # (a strictly-better argmax IS signal, and pooling would use
        # it) — so the honest form of this mutation is the
        # competitive-accuracy one, not a strict-beats one.
        rows = _rows(400, lambda i: (0.99, 0.005, 0.005),
                     lambda i: (0.6, 0.2, 0.2), _outcome_60_20_20)
        model_acc = 0.0
        market_acc = 0.0
        for r in rows:
            m_pick = ("home", "draw", "away")[r["probabilities"].index(
                max(r["probabilities"]))]
            f_pick = ("home", "draw", "away")[r["market_probabilities"].index(
                max(r["market_probabilities"]))]
            if m_pick == r["outcome"]:
                model_acc += 1
            if f_pick == r["outcome"]:
                market_acc += 1
        self.assertEqual(model_acc, market_acc)  # looks just as good
        self.assertGreaterEqual(model_acc / 400, 0.6)
        result = gate_for_rows(rows, market_source="sportybet-ng proportional")
        self.assertFalse(result["accept"], result)
        self.assertEqual(result["w"], 0.0)
        self.assertIn("w = 0.000", result["reason"])

    def test_fails_below_minn_even_with_informative_model(self):
        rows = _rows(263, lambda i: (0.75, 0.125, 0.125),
                     lambda i: (0.45, 0.275, 0.275), _outcome_70_15_15)
        result = gate_for_rows(rows, market_source="sportybet-ng proportional")
        self.assertFalse(result["accept"])
        self.assertIn("INSUFFICIENT_SAMPLES", result["reason"])
        self.assertEqual(result["n"], 263)
        self.assertLess(result["n"], MIN_N)

    def test_refuses_without_market_source_label(self):
        rows = _rows(400, lambda i: (0.75, 0.125, 0.125),
                     lambda i: (0.45, 0.275, 0.275), _outcome_70_15_15)
        result = gate_for_rows(rows, market_source=None)
        self.assertFalse(result["accept"])
        self.assertIn("REFUSED", result["reason"])
        self.assertIn("market_source", result["reason"])

    def test_pooled_probs_endpoints(self):
        m, f = (0.7, 0.2, 0.1), (0.4, 0.3, 0.3)
        self.assertEqual(pooled_probs(m, f, 0.0), f)
        self.assertEqual(pooled_probs(m, f, 1.0), m)
        mid = pooled_probs(m, f, 0.5)
        self.assertAlmostEqual(sum(mid), 1.0)
        # w=0.5 geometric pool favours the outcome the model rates
        # highest relative to the market: home share rises vs market.
        self.assertGreater(mid[0], f[0])

    def test_fit_is_deterministic(self):
        rows = _rows(400, lambda i: (0.75, 0.125, 0.125),
                     lambda i: (0.45, 0.275, 0.275), _outcome_70_15_15)
        a = gate_for_rows(rows, market_source="sportybet-ng proportional")
        b = gate_for_rows(rows, market_source="sportybet-ng proportional")
        self.assertEqual(a, b)

    def test_review_block_reports_slope_and_sharpness_separately(self):
        # Pitcan framing: calibration slope and sharpness are separate
        # numbers. A better-calibrated-but-less-sharp model must show
        # slope nearer 1 and sharpness lower than the market's.
        # (Varying triples on both sides: a constant triple has zero
        # variance, so its OLS slope is undefined by construction.)
        rows = _rows(400,
                     lambda i: (0.8, 0.1, 0.1) if i % 2 else (0.6, 0.2, 0.2),
                     lambda i: (0.5, 0.25, 0.25) if i % 2 else (0.4, 0.3, 0.3),
                     _outcome_70_15_15)
        result = gate_for_rows(rows, market_source="sportybet-ng proportional")
        rb = result["review_block"]
        self.assertEqual(rb["rows_scored"], 400)
        self.assertEqual(rb["rows_skipped"], 0)
        self.assertIn("slope", rb["model_home_calibration"])
        self.assertIsNotNone(rb["model_home_sharpness"])
        self.assertIsNotNone(rb["market_home_sharpness"])
        self.assertIsNotNone(rb["model_home_calibration"]["slope"])
        self.assertIsNotNone(rb["market_home_calibration"]["slope"])

    def test_per_family_label_is_carried(self):
        rows = _rows(400, lambda i: (0.75, 0.125, 0.125),
                     lambda i: (0.45, 0.275, 0.275), _outcome_70_15_15)
        result = gate_for_rows(rows, family="corners",
                               market_source="sportybet-ng proportional")
        self.assertEqual(result["family"], "corners")

    def test_rows_missing_market_triple_are_skipped_not_scored(self):
        rows = _rows(400, lambda i: (0.75, 0.125, 0.125),
                     lambda i: (0.45, 0.275, 0.275), _outcome_70_15_15)
        for r in rows[:50]:
            del r["market_probabilities"]
        result = gate_for_rows(rows, market_source="sportybet-ng proportional")
        self.assertEqual(result["review_block"]["rows_skipped"], 50)
        self.assertEqual(result["n"], 350)


if __name__ == "__main__":
    unittest.main(verbosity=2)
