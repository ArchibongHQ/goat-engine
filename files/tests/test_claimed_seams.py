#!/usr/bin/env python3
"""Claimed seams: coherence, slip leg, panel, scoring, morning."""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import claimed_probability as cp
import coherence_gate as cg
import slip_builder as sb

IDENT = {"event_id": "sr:match:1", "market": "Over/Under",
         "specifier": "2.5", "outcome": "Over"}


def claim(fraction=0.6, engine="goat", ident=None, source="verdict"):
    return cp.build_claimed_probability(
        probability_fraction=fraction, chosen_engine=engine,
        identity=dict(ident or IDENT), board_date="2026-12-26",
        generation_id="gen-1", generation_binding_limit=None,
        signed_at_wat="2026-12-26T01:00:00+01:00",
        source_card_field="clean.probability",
        probability_source=source)


def verdict(**over):
    v = {"eventId": "sr:match:1", "market": "Over/Under",
         "specifier": "2.5", "outcome": "Over", "odds": 1.8,
         "raw_prob": 70.0, "implied_prob": 55.6,
         "chosen_engine": "goat", "claimed_probability": claim(),
         "confidence": 60.0, "confidence_calibrated": 60.0,
         "c_hat": 60.0, "p_win_pct": 60.0,
         "confidence_source": "arbiter_signed_final"}
    v.update(over)
    return v


class TestCoherenceSeam(unittest.TestCase):
    def test_normalise_preserves_signed_mirrors_goat_names(self):
        v = verdict()
        before = copy.deepcopy(v["claimed_probability"])
        cg.normalise(v)
        self.assertEqual(v["claimed_probability"], before)
        self.assertEqual(v["confidence"], 60.0)
        self.assertEqual(v["c_hat"], 60.0)
        self.assertIn("goat_coherence_confidence_pct", v)
        self.assertNotEqual(v["goat_coherence_confidence_pct"], 60.0)
        self.assertTrue(
            v["claimed_probability_conflict"]["conflict"])
        self.assertEqual(cg.probability_truth_violations(v), [])

    def test_identity_change_clears_claim(self):
        v = verdict(outcome="Under")
        cg.normalise(v)
        self.assertNotIn("claimed_probability", v)
        self.assertEqual(v["claimed_probability_stale_reason"],
                         "identity_changed_after_signing")

    def test_hidden_conflict_is_violation(self):
        v = verdict(goat_coherence_confidence_pct=70.0,
                    goat_coherence_c_hat_pct=70.0, ev_value=26.0)
        self.assertIn("claimed_conflict_hidden",
                      cg.probability_truth_violations(v))

    def test_unsigned_row_keeps_existing_behaviour(self):
        v = verdict()
        del v["claimed_probability"]
        cg.normalise(v)
        self.assertEqual(v["confidence"], v["c_hat"])
        self.assertNotIn("goat_coherence_confidence_pct", v)


class TestSlipLegSeam(unittest.TestCase):
    def test_exact_leg_copies_deep(self):
        v = verdict()
        leg = {"eventId": "sr:match:1", "market": "Over/Under",
               "specifier": "2.5", "outcome": "Over", "odds": 1.9}
        sb._carry_exact_leg_gate_fields(leg, v)
        self.assertEqual(leg["claimed_probability_status"], "present")
        leg["claimed_probability"]["probability_fraction"] = 0.1
        self.assertEqual(
            v["claimed_probability"]["probability_fraction"], 0.6)

    def test_synthetic_leg_missing_never_inherits(self):
        v = verdict()
        leg = {"eventId": "sr:match:1", "market": "BTTS",
               "specifier": "", "outcome": "Yes", "odds": 1.9,
               "claimed_probability": claim()}
        sb._carry_exact_leg_gate_fields(leg, v)
        self.assertNotIn("claimed_probability", leg)
        self.assertEqual(leg["claimed_probability_status"], "missing")
        self.assertEqual(leg["claimed_probability_reason"],
                         "claimed_probability_identity_mismatch")

    def test_final_option_deep_copy_exact_only(self):
        v = verdict()
        leg = sb._final_option(v)
        leg["claimed_probability"]["probability_fraction"] = 0.1
        self.assertEqual(
            v["claimed_probability"]["probability_fraction"], 0.6)
        moved = verdict(outcome="Under")
        leg2 = sb._final_option(moved)
        self.assertNotIn("claimed_probability", leg2)
        self.assertEqual(leg2["claimed_probability_status"], "missing")


if __name__ == "__main__":
    unittest.main()
