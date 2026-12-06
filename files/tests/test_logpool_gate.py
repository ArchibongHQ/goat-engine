#!/usr/bin/env python3
"""D1 proof tests: the P1 log-pool-weight gate, enforced (logpool_gate.py).

Proof test (per the slice brief): a model with w <= 0 cannot change a
pick; a model with w > 0 can. Includes the Pitcan mutation test: a model
that BEATS the market on raw accuracy (73.3% vs 66.7%) but earns w = 0
must still be rejected — accuracy alone never passes.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import logpool_gate as lg

SOURCE = "test (synthetic scored rows)"


def _accuracy(probs, outcomes):
    n = len(outcomes)
    good = 0
    for p, o in zip(probs, outcomes):
        if ("home", "draw", "away")[max(range(3), key=lambda i: p[i])] == o:
            good += 1
    return good / n


def _mutation_rows():
    """Model beats the market on accuracy but earns w = 0.

    200 home-win rows: model modest-right (0.40, 0.30, 0.30), market
    (0.6, 0.2, 0.2). 20 away rows: model confident-right. 80 away rows:
    model confident-WRONG (0.99 on home). Market is (0.34, 0.33, 0.33)
    on all away rows (wrong by argmax, decent probability). The 80
    catastrophic errors dominate the model's log-loss (2.02 vs the
    market's 0.71) even though its argmax accuracy is higher.
    """
    mkt, mdl, out = [], [], []
    for _ in range(200):
        mkt.append((0.6, 0.2, 0.2))
        mdl.append((0.40, 0.30, 0.30))
        out.append("home")
    for _ in range(20):
        mkt.append((0.34, 0.33, 0.33))
        mdl.append((0.005, 0.005, 0.99))
        out.append("away")
    for _ in range(80):
        mkt.append((0.34, 0.33, 0.33))
        mdl.append((0.99, 0.005, 0.005))
        out.append("away")
    return mdl, mkt, out


def _informative_rows():
    """Model genuinely informative vs a flat market: w > 0, CI clean."""
    mdl, mkt, out = [], [], []
    for _ in range(200):
        mkt.append((1 / 3, 1 / 3, 1 / 3))
        mdl.append((0.9, 0.05, 0.05))
        out.append("home")
    for _ in range(100):
        mkt.append((1 / 3, 1 / 3, 1 / 3))
        mdl.append((0.05, 0.05, 0.9))
        out.append("away")
    return mdl, mkt, out


ENGINE_PICK = {"market": "1X2 Home", "odds": 1.5}
MODEL_PICK = {"market": "1X2 Away", "odds": 2.0}


class TestGateRejectsWZero(unittest.TestCase):
    def test_mutation_accuracy_beats_market_but_w_is_zero(self):
        mdl, mkt, out = _mutation_rows()
        self.assertGreater(_accuracy(mdl, out), _accuracy(mkt, out))
        w, ll_pooled, ll_market = lg.fit_logpool_weight(mdl, mkt, out)
        self.assertEqual(w, 0.0)
        self.assertGreater(lg.mean_logloss(mdl, out), lg.mean_logloss(mkt, out))

    def test_may_influence_pick_blocks_w_zero(self):
        mdl, mkt, out = _mutation_rows()
        verdict = lg.logpool_gate(mdl, mkt, out, market_source=SOURCE)
        self.assertFalse(verdict["accept"])
        self.assertEqual(verdict["w"], 0.0)
        allowed, _why = lg.may_influence_pick(verdict)
        self.assertFalse(allowed)

    def test_apply_gate_ships_engine_pick_unchanged(self):
        mdl, mkt, out = _mutation_rows()
        verdict = lg.logpool_gate(mdl, mkt, out, market_source=SOURCE)
        res = lg.apply_gate_to_pick(ENGINE_PICK, MODEL_PICK, verdict)
        self.assertFalse(res["allowed"])
        self.assertFalse(res["changed"])
        self.assertEqual(res["pick"], ENGINE_PICK)
        self.assertFalse(res["record"]["leg_removed"])

    def test_placebo_model_earns_w_zero(self):
        # Model == market exactly: no information, boundary solution.
        mkt = [(0.5, 0.3, 0.2)] * 300
        out = ["home"] * 150 + ["draw"] * 50 + ["away"] * 100
        verdict = lg.logpool_gate(mkt, mkt, out, market_source=SOURCE)
        self.assertFalse(verdict["accept"])
        self.assertEqual(verdict["w"], 0.0)
        self.assertFalse(lg.may_influence_pick(verdict)[0])


class TestGateAllowsWPositive(unittest.TestCase):
    def test_informative_model_fits_w_positive(self):
        mdl, mkt, out = _informative_rows()
        verdict = lg.logpool_gate(mdl, mkt, out, market_source=SOURCE)
        self.assertTrue(verdict["accept"])
        self.assertGreater(verdict["w"], 0.0)
        self.assertGreater(verdict["ci_lower"], 0.0)
        allowed, _why = lg.may_influence_pick(verdict)
        self.assertTrue(allowed)

    def test_apply_gate_ships_model_pick_when_allowed(self):
        mdl, mkt, out = _informative_rows()
        verdict = lg.logpool_gate(mdl, mkt, out, market_source=SOURCE)
        res = lg.apply_gate_to_pick(ENGINE_PICK, MODEL_PICK, verdict)
        self.assertTrue(res["allowed"])
        self.assertTrue(res["changed"])
        self.assertEqual(res["pick"], MODEL_PICK)
        self.assertFalse(res["record"]["leg_removed"])

    def test_gate_and_apply_convenience(self):
        mdl, mkt, out = _informative_rows()
        res = lg.gate_and_apply(mdl, mkt, out, ENGINE_PICK, MODEL_PICK,
                                market_source=SOURCE)
        self.assertTrue(res["allowed"])
        self.assertEqual(res["pick"], MODEL_PICK)
        self.assertIn("gate_verdict", res)
        mdl2, mkt2, out2 = _mutation_rows()
        res2 = lg.gate_and_apply(mdl2, mkt2, out2, ENGINE_PICK, MODEL_PICK,
                                 market_source=SOURCE)
        self.assertFalse(res2["allowed"])
        self.assertEqual(res2["pick"], ENGINE_PICK)


class TestGateRefusals(unittest.TestCase):
    def test_no_market_source_refuses(self):
        mdl, mkt, out = _informative_rows()
        verdict = lg.logpool_gate(mdl, mkt, out, market_source=None)
        self.assertFalse(verdict["accept"])
        self.assertFalse(lg.may_influence_pick(verdict)[0])

    def test_insufficient_samples_blocks(self):
        mdl, mkt, out = _informative_rows()
        verdict = lg.logpool_gate(mdl[:50], mkt[:50], out[:50],
                                  market_source=SOURCE)
        self.assertFalse(verdict["accept"])
        self.assertFalse(lg.may_influence_pick(verdict)[0])

    def test_may_influence_rejects_non_verdict(self):
        self.assertFalse(lg.may_influence_pick(None)[0])
        self.assertFalse(lg.may_influence_pick({})[0])


if __name__ == "__main__":
    unittest.main()
