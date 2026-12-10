#!/usr/bin/env python3
"""D1 proof tests: pool-weight gate enforcement (goat_verifier_poolweight.py).

Mirrors test_logpool_gate.py over the weights-file verdicts: "pass"
(w > 0, CI excludes 0, n >= 300) may influence a pick; "blocked"
(w == 0 or CI includes 0) may not; "unknown" (no file/entry, n < 300)
may not by default, and only proceeds under an explicit opt-in that
flags every model-backed swap pool_weight_unverified. A leg is never
removed in any branch.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine import goat_verifier_poolweight as pw

ENGINE_PICK = {"market": "1X2 Home", "odds": 1.5}
MODEL_PICK = {"market": "1X2 Away", "odds": 2.0}


def _weights(family, entry):
    return {"version": "pool_weights 1.0", "date": "2026-12-03",
            "min_n": 300, "market_source": "power",
            "families": {family: entry}}


def _fit_rows(informative=True):
    """(market_probs, model_probs, outcome_index) for fit_pool_weight."""
    mkt, mdl, idx = [], [], []
    for _ in range(200):
        mkt.append([1 / 3, 1 / 3, 1 / 3])
        mdl.append([0.9, 0.05, 0.05] if informative else [1 / 3, 1 / 3, 1 / 3])
        idx.append(0)
    for _ in range(100):
        mkt.append([1 / 3, 1 / 3, 1 / 3])
        mdl.append([0.05, 0.05, 0.9] if informative else [1 / 3, 1 / 3, 1 / 3])
        idx.append(2)
    return mkt, mdl, idx


class TestFitPoolWeight(unittest.TestCase):
    def test_placebo_fits_w_zero(self):
        mkt, mdl, idx = _fit_rows(informative=False)
        res = pw.fit_pool_weight(mkt, mdl, idx, n_resamples=50)
        self.assertEqual(res["w"], 0.0)
        self.assertEqual(res["status"], "fitted")

    def test_informative_fits_w_positive(self):
        mkt, mdl, idx = _fit_rows(informative=True)
        res = pw.fit_pool_weight(mkt, mdl, idx, n_resamples=50)
        self.assertGreater(res["w"], 0.0)
        self.assertGreater(res["ci_low"], 0.0)


class TestMayInfluencePick(unittest.TestCase):
    def test_pass_allows(self):
        w = _weights("totals", {"w": 0.12, "ci_low": 0.03, "ci_high": 0.21,
                                "n": 412, "method": "log-opinion-pool"})
        allowed, status, _why = pw.may_influence_pick(w, "totals")
        self.assertTrue(allowed)
        self.assertEqual(status, "pass")

    def test_blocked_w_zero_blocks(self):
        w = _weights("totals", {"w": 0.0, "ci_low": 0.0, "ci_high": 0.0,
                                "n": 412, "method": "log-opinion-pool"})
        allowed, status, _why = pw.may_influence_pick(w, "totals")
        self.assertFalse(allowed)
        self.assertEqual(status, "blocked")

    def test_blocked_ci_includes_zero_blocks(self):
        w = _weights("totals", {"w": 0.12, "ci_low": -0.02, "ci_high": 0.25,
                                "n": 412, "method": "log-opinion-pool"})
        allowed, status, _why = pw.may_influence_pick(w, "totals")
        self.assertFalse(allowed)
        self.assertEqual(status, "blocked")

    def test_unknown_blocks_by_default(self):
        self.assertFalse(pw.may_influence_pick(None, "totals")[0])
        w = _weights("totals", {"w": 0.4, "ci_low": 0.1, "ci_high": 0.6,
                                "n": 120, "method": "log-opinion-pool"})
        allowed, status, _why = pw.may_influence_pick(w, "totals")
        self.assertFalse(allowed)
        self.assertEqual(status, "unknown")
        self.assertFalse(pw.may_influence_pick(_weights("other", {}), "totals")[0])


class TestApplyGateToPick(unittest.TestCase):
    def test_blocked_ships_engine_pick_unchanged(self):
        w = _weights("totals", {"w": 0.0, "ci_low": 0.0, "ci_high": 0.0,
                                "n": 412, "method": "log-opinion-pool"})
        res = pw.apply_gate_to_pick(ENGINE_PICK, MODEL_PICK, w, "totals")
        self.assertFalse(res["allowed"])
        self.assertFalse(res["changed"])
        self.assertEqual(res["pick"], ENGINE_PICK)
        self.assertFalse(res["record"]["leg_removed"])

    def test_pass_ships_model_pick(self):
        w = _weights("totals", {"w": 0.12, "ci_low": 0.03, "ci_high": 0.21,
                                "n": 412, "method": "log-opinion-pool"})
        res = pw.apply_gate_to_pick(ENGINE_PICK, MODEL_PICK, w, "totals")
        self.assertTrue(res["allowed"])
        self.assertTrue(res["changed"])
        self.assertEqual(res["pick"], MODEL_PICK)

    def test_unknown_opt_in_flags_unverified(self):
        res = pw.apply_gate_to_pick(ENGINE_PICK, MODEL_PICK, None, "totals",
                                    allow_unknown=True)
        self.assertTrue(res["allowed"])
        self.assertEqual(res["status"], "unknown (opt-in)")
        self.assertTrue(res["record"]["pool_weight_unverified"])
        self.assertEqual(res["pick"], MODEL_PICK)

    def test_unknown_default_blocks(self):
        res = pw.apply_gate_to_pick(ENGINE_PICK, MODEL_PICK, None, "totals")
        self.assertFalse(res["allowed"])
        self.assertEqual(res["pick"], ENGINE_PICK)


if __name__ == "__main__":
    unittest.main()
