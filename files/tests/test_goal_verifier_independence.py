#!/usr/bin/env python3
"""Integration tests: D3 independence labels in goal_verifier.py
(decide_goal_action + build_independence_audit) and the D23 guard's
wiring point.

Covers:
  * independence hold escalates KEEP -> KEEP_LABELLED (leg kept, flagged)
  * independence hold never fires a swap and never removes a leg
  * a NE32 swap still fires with an independence hold present (swap
    rule untouched; label recorded in the reason)
  * noise / absent payload leaves the action unchanged
  * build_independence_audit degrades to not_available, never raises

Stdlib unittest only. Run from the slice-b-verifier staging dir:
    python3 -m unittest test_goal_verifier_independence -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from engine import goal_verifier as gv
from engine.goal_verifier import (
    build_independence_audit, decide_goal_action,
)
from verifier_independence import independence_audit


def make_verdict(**extra):
    v = {"eventId": "sr:match:9001", "home": "Alpha FC", "away": "Beta FC",
         "league": "Test League", "verdict": "SELECTION",
         "market": "Over/Under", "market_id": "18", "specifier": "2.5",
         "outcome": "Over 2.5", "odds": 2.00, "raw_prob": 70.0,
         "raw_edge": 0.0, "value_edge": 0.0, "confidence": 50,
         "implied_prob": 50.0, "edge_basis": "implied",
         "combined_score": 70.0, "market_family": "totals",
         "thin_data": False}
    v.update(extra)
    return v


def make_event():
    markets = [
        {"id": "1", "name": "1X2", "specifier": "",
         "outcomes": {"Home": 2.00, "Draw": 3.50, "Away": 4.00}},
        {"id": "18", "name": "Over/Under", "specifier": "2.5",
         "outcomes": {"Over": 2.00, "Under": 1.80}},
        {"id": "18", "name": "Over/Under", "specifier": "1.5",
         "outcomes": {"Over": 1.50, "Under": 2.60}},
    ]
    return {"eventId": "sr:match:9001", "home": "Alpha FC",
            "away": "Beta FC", "league": "Test League",
            "odds": {"markets": markets},
            "kickoff_wat": "2026-12-02T12:00:00+01:00"}


def make_target(implied_prob=63.4, probability=0.75, odds=1.50,
                outcome="Over 1.5", specifier="1.5"):
    return {"market": "Over/Under", "market_id": "18",
            "specifier": specifier, "outcome": outcome, "odds": odds,
            "probability": probability, "p_mm": None, "ev_mm": None,
            "edge": round((probability * odds - 1.0) * 100, 1),
            "confidence": round(probability * 100, 1),
            "combined_score": 60.0, "family": "totals",
            "evidence_kind": "model", "implied_prob": implied_prob}


AUDIT_OK = {"recomputed_prob": 70.0, "delta_pts": 0.0,
            "verdict": "SUPPORTED", "flags": [], "evidence": "x"}
AUDIT_BAD = {"recomputed_prob": 50.0, "delta_pts": -20.0,
             "verdict": "NOT_SUPPORTED", "flags": ["delta_-20.0pts"],
             "evidence": "x"}


def hold_payload(**overrides):
    """An independence payload whose label is GENUINE (8pp gap)."""
    p = {"engine_p": 0.70, "verifier_p": 0.62,
         "engine_best": "totals|Over 2.5",
         "verifier_best": "totals|Over 2.5",
         "engine_value": True, "verifier_value": True,
         "close_q": 0.66}
    p.update(overrides)
    return p


class TestBuildIndependenceAudit(unittest.TestCase):
    def test_absent_payload_is_not_available_never_raises(self):
        audit = build_independence_audit(make_verdict())
        self.assertEqual(audit["status"], "not_available")
        self.assertFalse(audit["hold"])

    def test_none_verdict_is_not_available(self):
        self.assertEqual(build_independence_audit(None)["status"],
                         "not_available")

    def test_payload_is_audited(self):
        verdict = make_verdict(
            verifier_independence=hold_payload())
        audit = build_independence_audit(verdict)
        self.assertEqual(audit["label"]["label"], "GENUINE_DISAGREEMENT")
        self.assertTrue(audit["hold"])

    def test_malformed_payload_never_raises(self):
        verdict = make_verdict(verifier_independence="garbage")
        audit = build_independence_audit(verdict)
        self.assertEqual(audit["status"], "not_available")
        self.assertFalse(audit["hold"])


class TestDecideGoalActionIndependence(unittest.TestCase):
    def setUp(self):
        self.verdict = make_verdict()
        self.event = make_event()

    def test_keep_without_independence_stays_keep(self):
        action, got, trigger, _ = decide_goal_action(
            self.verdict, AUDIT_OK, None, [], event=self.event)
        self.assertEqual(action, "KEEP")
        self.assertIsNone(got)
        self.assertEqual(trigger, "NONE")

    def test_noise_independence_leaves_keep_alone(self):
        ind = independence_audit(hold_payload(engine_p=0.70,
                                              verifier_p=0.69))
        self.assertEqual(ind["label"]["label"], "NOISE")
        action, got, trigger, reason = decide_goal_action(
            self.verdict, AUDIT_OK, None, [], event=self.event,
            independence=ind)
        self.assertEqual(action, "KEEP")
        self.assertIsNone(got)

    def test_genuine_independence_escalates_keep_to_keep_labelled(self):
        ind = independence_audit(hold_payload())
        self.assertTrue(ind["hold"])
        action, got, trigger, reason = decide_goal_action(
            self.verdict, AUDIT_OK, None, [], event=self.event,
            independence=ind)
        self.assertEqual(action, "KEEP_LABELLED")
        self.assertIsNone(got)  # the leg is kept, not removed, not swapped
        self.assertIn("GENUINE_DISAGREEMENT", reason)

    def test_outlier_independence_escalates_keep_to_keep_labelled(self):
        ind = independence_audit(hold_payload(close_q=0.55))
        self.assertEqual(ind["label"]["label"], "OUTLIER")
        action, got, _, reason = decide_goal_action(
            self.verdict, AUDIT_OK, None, [], event=self.event,
            independence=ind)
        self.assertEqual(action, "KEEP_LABELLED")
        self.assertIsNone(got)
        self.assertIn("OUTLIER", reason)

    def test_independence_hold_alone_never_causes_a_swap(self):
        # A passing target exists, but clause (A) did not fire and the
        # independence hold is labels-only: no swap may result.
        ind = independence_audit(hold_payload())
        target = make_target()
        action, got, _, _ = decide_goal_action(
            self.verdict, AUDIT_OK, None, [target], event=self.event,
            independence=ind)
        self.assertEqual(action, "KEEP_LABELLED")
        self.assertIsNone(got)

    def test_ne32_swap_still_fires_with_independence_hold_present(self):
        # NE32 untouched: audit NOT_SUPPORTED + a target clearing (B)
        # and (C) (ĉ 66.0 vs engine 50.0) still SWAPS, and the reason
        # records the independence label.
        ind = independence_audit(hold_payload())
        target = make_target()
        action, got, trigger, reason = decide_goal_action(
            self.verdict, AUDIT_BAD, None, [target], event=self.event,
            independence=ind)
        self.assertEqual(action, "SWAP")
        self.assertIs(got, target)
        self.assertEqual(trigger, "GOAL_AUDIT")
        self.assertIn("GENUINE_DISAGREEMENT", reason)

    def test_ne32_swap_unchanged_without_independence(self):
        target = make_target()
        action, got, trigger, _ = decide_goal_action(
            self.verdict, AUDIT_BAD, None, [target], event=self.event)
        self.assertEqual(action, "SWAP")
        self.assertIs(got, target)

    def test_keep_labelled_without_swap_target_keeps_label(self):
        # Audit failed, no target clears: KEEP_LABELLED as before, with
        # the independence note appended (not replacing the trigger).
        ind = independence_audit(hold_payload())
        action, got, trigger, reason = decide_goal_action(
            self.verdict, AUDIT_BAD, None, [], event=self.event,
            independence=ind)
        self.assertEqual(action, "KEEP_LABELLED")
        self.assertIsNone(got)
        self.assertEqual(trigger, "GOAL_AUDIT")
        self.assertIn("GENUINE_DISAGREEMENT", reason)

    def test_not_available_independence_changes_nothing(self):
        ind = build_independence_audit(make_verdict())
        action, got, trigger, _ = decide_goal_action(
            self.verdict, AUDIT_OK, None, [], event=self.event,
            independence=ind)
        self.assertEqual(action, "KEEP")
        self.assertEqual(trigger, "NONE")

    def test_sweep_better_market_missed_holds_without_swap(self):
        # The sweep names a better market; the leg is still only
        # labelled — the sweep never swaps or removes.
        ind = independence_audit({
            "engine_p": 0.70, "verifier_p": 0.69,
            "engine_best": "totals|Over 2.5",
            "verifier_best": "totals|Over 2.5",
            "candidates": [
                {"market": "Over/Under", "outcome": "Over",
                 "specifier": "2.5", "odds": 2.00, "verifier_p": 0.62,
                 "devigged_q": 0.50},
                {"market": "1X2", "outcome": "Home", "specifier": "",
                 "odds": 2.00, "verifier_p": 0.70, "devigged_q": 0.65}],
            "selected": {"market": "Over/Under", "outcome": "Over",
                         "specifier": "2.5"}})
        self.assertTrue(ind["sweep"]["better_market_missed"])
        self.assertTrue(ind["hold"])
        action, got, _, _ = decide_goal_action(
            self.verdict, AUDIT_OK, None, [], event=self.event,
            independence=ind)
        self.assertEqual(action, "KEEP_LABELLED")
        self.assertIsNone(got)

    def test_no_action_ever_removes_a_leg(self):
        # Every (action, target) pair decide_goal_action can return
        # keeps the leg on the board: SWAP replaces the market,
        # KEEP/KEEP_LABELLED keep the original pick.
        for ind in (None, independence_audit(hold_payload()),
                    independence_audit(hold_payload(close_q=0.55))):
            for audit in (AUDIT_OK, AUDIT_BAD):
                action, got, _, _ = decide_goal_action(
                    self.verdict, audit, None, [make_target()],
                    event=self.event, independence=ind)
                self.assertIn(action, ("KEEP", "KEEP_LABELLED", "SWAP"))
                if action in ("KEEP", "KEEP_LABELLED"):
                    self.assertIsNone(got)


class TestEvidenceExtension(unittest.TestCase):
    def test_extension_carries_independence_when_present(self):
        ind = independence_audit(hold_payload())
        ext = gv._goal_evidence_extension(AUDIT_OK, AUDIT_OK, ind)
        self.assertEqual(ext["independence"], ind)

    def test_extension_without_independence_is_unchanged_shape(self):
        ext = gv._goal_evidence_extension(AUDIT_OK, AUDIT_OK)
        self.assertEqual(set(ext), {"agreement", "evidence_audit"})


if __name__ == "__main__":
    unittest.main()


class TestUnderPivotIntegrity(unittest.TestCase):
    """F-351 C-plus: never-ship-Under is an integrity rule kept
    under C-plus. An Under-direction leg pivots to the best
    compliant candidate even when its calibrated chance is lower
    (clause (C) gain does not apply to a pivot), and is labelled
    when no compliant candidate exists -- never a plain KEEP."""

    def test_under_leg_swaps_even_without_chat_gain(self):
        verdict = make_verdict(outcome="Under 2.5", odds=1.80)
        target = make_target(probability=0.40, implied_prob=63.4)
        action, got, trigger, reason = decide_goal_action(
            verdict, AUDIT_OK, None, [target], event=make_event())
        self.assertEqual(action, "SWAP")
        self.assertIs(got, target)
        self.assertEqual(trigger, "S5")
        self.assertIn("Under", reason)

    def test_under_leg_without_candidate_is_labelled_not_kept(self):
        verdict = make_verdict(outcome="Under 2.5", odds=1.80)
        action, got, trigger, reason = decide_goal_action(
            verdict, AUDIT_OK, None, [], event=make_event())
        self.assertEqual(action, "KEEP_LABELLED")
        self.assertIsNone(got)
        self.assertEqual(trigger, "S5")
