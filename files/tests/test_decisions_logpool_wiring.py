#!/usr/bin/env python3
"""Logpool wiring ruling (7 Dec 2026): the D1 logpool gate
(logpool_gate.py) is NOT wired into the live verifier orchestrator,
and this file pins why — so a future reader does not "fix" the
missing import.

The gate consumes scored ROWS (1X2 triples + outcomes, plus a
market_source label). The live verifier at swap time holds only
pool_weights.json (fitted weights per family); it has no scored rows
in memory. The rule is already enforced at that call site by the
mirror in goat_verifier_poolweight.py, consulted by
goat_verifier_swap._apply_pool_gate: same accept condition (w > 0 AND
the 95% CI excludes zero, n >= 300) and same enforcement (blocked
swaps downgrade to a label, the original ships; unknown swaps proceed
flagged pool_weight_unverified). The gate IS wired where rows exist:
significance_gate calls logpool_gate.gate_for_rows in the review path.

Honest limit, recorded here and in the poolweight module docstring:
the two CIs are DIFFERENT statistics — the mirror's CI is on w, the
gate's is on the log-loss improvement at fitted w — so the agreement
asserted below is at the accept-condition level (allow vs block on
the same underlying state: informative model, placebo model, too
little data), not a claim that the two CIs are the same number.

Run: python3 -m unittest tests.test_decisions_logpool_wiring -v
"""
import inspect
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import logpool_gate
import significance_gate
from engine.goat_verifier_poolweight import may_influence_pick as mirror_may
from engine.goat_verifier_swap import _apply_pool_gate

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_IMPORT_RE = re.compile(r"^\s*(from|import)\s+logpool_gate\b", re.MULTILINE)


def _rows(n, model, market, outcome_fn):
    rows = []
    for i in range(n):
        rows.append({"eventId": "sr:match:300000%d" % i,
                     "probabilities": model,
                     "market_probabilities": market,
                     "outcome": outcome_fn(i)})
    return rows


def _outcome_70_15_15(i):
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


def _weights_entry(w, ci_low, ci_high, n):
    return {"families": {"totals": {"w": w, "ci_low": ci_low,
                                    "ci_high": ci_high, "n": n,
                                    "method": "log-opinion-pool"}}}


class TestWiringFacts(unittest.TestCase):
    def test_live_orchestrator_does_not_import_logpool_gate(self):
        # Phase 5: the verifier files moved into engine/; the
        # engine self-check is the live driver, goat_verifier.py the
        # merged verifier, goat_verifier_swap.py where the pool-weight
        # gate is enforced on swaps. None of them imports the gate —
        # the swap path enforces through the mirror instead.
        for name in ("goal_verifier.py", "goat_verifier.py",
                     "goat_verifier_swap.py"):
            with open(os.path.join(FILES, "engine", name),
                      encoding="utf-8") as fh:
                src = fh.read()
            self.assertIsNone(
                _IMPORT_RE.search(src),
                "%s imports logpool_gate — the 7 Dec 2026 ruling says "
                "it must not (see tests/test_decisions_logpool_wiring.py "
                "docstring); update the ruling first" % name)

    def test_gate_is_wired_where_rows_exist(self):
        # significance_gate is the review path: it holds scored rows,
        # so it can call the gate — and does.
        with open(os.path.join(FILES, "significance_gate.py"),
                  encoding="utf-8") as fh:
            src = fh.read()
        self.assertIn("from logpool_gate import gate_for_rows", src)
        self.assertIn("logpool_market_source",
                      inspect.signature(
                          significance_gate.gate_check_for_review).parameters)


class TestMirrorGateAgreement(unittest.TestCase):
    """Allow/block agreement at the accept-condition level.

    Each pair feeds the two modules their own native evidence for the
    SAME underlying state. The mirror's entry is the weights-file
    record a producer would write for that state (it is not derived
    from these rows — the two CIs differ, see the module docstring).
    """

    def test_informative_model_both_allow(self):
        rows = _rows(400, (0.75, 0.125, 0.125), (0.45, 0.275, 0.275),
                     _outcome_70_15_15)
        verdict = logpool_gate.gate_for_rows(
            rows, market_source="bookie-ng proportional")
        self.assertTrue(verdict["accept"], verdict)
        allowed, _why = logpool_gate.may_influence_pick(verdict)
        self.assertTrue(allowed)
        mirror_allowed, _s, _r = mirror_may(
            _weights_entry(0.12, 0.03, 0.21, 412), "totals")
        self.assertTrue(mirror_allowed)

    def test_placebo_model_both_block(self):
        rows = _rows(400, (1 / 3, 1 / 3, 1 / 3), (0.6, 0.2, 0.2),
                     _outcome_60_20_20)
        verdict = logpool_gate.gate_for_rows(
            rows, market_source="bookie-ng proportional")
        self.assertFalse(verdict["accept"], verdict)
        self.assertEqual(verdict["w"], 0.0)
        allowed, _why = logpool_gate.may_influence_pick(verdict)
        self.assertFalse(allowed)
        mirror_allowed, _s, _r = mirror_may(
            _weights_entry(0.0, 0.0, 0.0, 412), "totals")
        self.assertFalse(mirror_allowed)

    def test_too_little_data_both_block(self):
        rows = _rows(263, (0.75, 0.125, 0.125), (0.45, 0.275, 0.275),
                     _outcome_70_15_15)
        verdict = logpool_gate.gate_for_rows(
            rows, market_source="bookie-ng proportional")
        self.assertFalse(verdict["accept"], verdict)
        self.assertIn("INSUFFICIENT_SAMPLES", verdict["reason"])
        allowed, _why = logpool_gate.may_influence_pick(verdict)
        self.assertFalse(allowed)
        mirror_allowed, status, _r = mirror_may(
            _weights_entry(0.12, 0.03, 0.21, 263), "totals")
        self.assertFalse(mirror_allowed)
        self.assertEqual(status, "unknown")


class TestSwapPathEnforcesViaMirror(unittest.TestCase):
    """The live enforcement point is _apply_pool_gate, over the mirror."""

    def test_blocked_swap_downgrades_to_label(self):
        weights = {"families": {"p_mm": {"w": 0.0, "ci_low": 0.0,
                                          "ci_high": 0.0, "n": 412}}}
        action, rec = _apply_pool_gate(
            "swap", {}, "S1", {}, weights, {}, {})
        self.assertEqual(action, "label")
        self.assertEqual(rec["label"], "POOL_WEIGHT_BLOCKED")
        self.assertEqual(rec["pool_weight_status"], "blocked")

    def test_passing_swap_proceeds_with_weight_recorded(self):
        weights = {"families": {"p_mm": {"w": 0.12, "ci_low": 0.03,
                                          "ci_high": 0.21, "n": 412}}}
        rec = {}
        action, rec = _apply_pool_gate(
            "swap", rec, "S1", {}, weights, {}, {})
        self.assertEqual(action, "swap")
        self.assertEqual(rec["pool_weight_status"], "pass")
        self.assertEqual(rec["pool_weight_w"], 0.12)

    def test_unknown_swap_proceeds_flagged_unverified(self):
        rec = {}
        action, rec = _apply_pool_gate("swap", rec, "S1", {}, None, {}, {})
        self.assertEqual(action, "swap")
        self.assertEqual(rec["pool_weight_status"], "unknown")
        self.assertTrue(rec["pool_weight_unverified"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
