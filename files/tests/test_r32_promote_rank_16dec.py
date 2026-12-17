"""16 Dec 2026 replacement board: R32 + slip-build rank.

Post-self-check promote/gate swapped picks priced from stale
candidates while the verdict kept its fresh snapshot stamp and the
odds_check reverted to the inventory check: validator R32 FAIL
(124 odds_check snapshot mismatch + 1 missing). A gate swap must
never keep a snapshot stamp the swapped price was not taken from;
it marks needs_odds_refresh so one fresh snapshot reprices the
promoted board before slips or booking.

Slip-build: thousand/match/halves/corners FAILed rank order
because the checklist filled family best-line legs with the final
selection's goal_verifier labels, inflating their penalty tier
past the builder's own leg penalty. Alternative-market legs rank
on their own fields only.
"""
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import board_gate  # noqa: E402
import run_checklist  # noqa: E402

SNAP = "snap-20261216T031055Z-862b5511"


def _verdict():
    return {
        "eventId": "sr:match:1", "verdict": "SELECTION",
        "market": "Handicap", "outcome": "Away (+2.5)",
        "market_family": "handicap", "odds": 1.30,
        "specifier": "hcp=2.5", "confidence": 71.9,
        "value_edge": -2.0, "raw_edge": -2.0, "implied_prob": 76.9,
        "raw_prob": 74.9, "odds_snapshot_id": SNAP,
        "odds_check": {"checked": True, "book_odds": 1.30,
                       "market": "Handicap",
                       "outcome": "Away (+2.5)",
                       "checked_at": "2026-12-16T03:11:22Z",
                       "snapshot_id": SNAP},
    }


def _candidate(**kw):
    c = {"market": "Handicap", "outcome": "Away (+2.0)",
         "family": "handicap", "odds": 1.48, "specifier": "hcp=2",
         "confidence": 58.6, "value_edge": 1.0, "raw_edge": 1.0,
         "implied_prob": 67.6, "raw_prob": 68.6, "market_id": "16"}
    c.update(kw)
    return c


class SwapSnapshotTest(unittest.TestCase):
    def test_stale_candidate_check_drops_stamp_and_marks_refresh(self):
        v = _verdict()
        c = _candidate(odds_check={
            "checked": True, "book_odds": 1.55, "market": "Handicap",
            "outcome": "Away (+2.0)",
            "checked_at": "2026-12-15T21:06:42Z",
            "odds_source": "inventory_exact"})
        board_gate._swap_to(v, c, ["negative_ev"])
        self.assertTrue(v.get("needs_odds_refresh"))
        self.assertNotIn("odds_snapshot_id", v)
        self.assertNotEqual(
            (v.get("odds_check") or {}).get("snapshot_id"), SNAP)

    def test_inherited_check_never_carries_stamp_to_new_market(self):
        v = _verdict()
        board_gate._swap_to(v, _candidate(), ["negative_ev"])
        self.assertTrue(v.get("needs_odds_refresh"))
        self.assertNotIn("odds_snapshot_id", v)
        self.assertNotEqual(
            (v.get("odds_check") or {}).get("snapshot_id"), SNAP)

    def test_same_snapshot_candidate_check_keeps_stamp(self):
        v = _verdict()
        c = _candidate(odds_check={
            "checked": True, "book_odds": 1.48, "market": "Handicap",
            "outcome": "Away (+2.0)",
            "checked_at": "2026-12-16T03:11:22Z",
            "snapshot_id": SNAP})
        board_gate._swap_to(v, c, ["negative_ev"])
        self.assertFalse(v.get("needs_odds_refresh"))
        self.assertEqual(v.get("odds_snapshot_id"), SNAP)
        self.assertEqual(v["odds_check"]["snapshot_id"], SNAP)


class FamilyLegRankTest(unittest.TestCase):
    def test_verdict_verifier_labels_do_not_inflate_family_leg(self):
        with mock.patch.dict(os.environ,
                             {"GOAT_PHASE4_PRICE_BLIND_RANKING": "1"}):
            cats, err = run_checklist.load_slip_categories()
            self.assertIsNone(err)
            cat = cats["value_picks"]  # strategy family/edge slip
            legs = []
            verdicts = {}
            for i, edge in enumerate((4.0, 2.6, 2.4)):
                eid = "sr:match:%d" % i
                legs.append({
                    "eventId": eid,
                    "kickoff_wat": "2026-12-16 21:00:00+01:00",
                    "sourced_from": "family_best_line:double_chance",
                    "gate_labels": ["negative_ev", "story_unaligned"],
                    "ranking_penalty_pts": 50.0,
                    "value_edge": edge, "combined_score": 50.0,
                    "raw_prob": 80.0, "lb_ev": -0.12,
                    "implied_prob": 85.0, "p_push": 0.0,
                })
                # Final selection carries extra verifier labels;
                # they belong to that pick, not the family leg.
                verdicts[eid] = {
                    "eventId": eid,
                    "goal_verifier": {
                        "action": "KEEP_LABELLED",
                        "evidence_audit": {
                            "verdict": "WEAKLY_SUPPORTED"}},
                } if i == 0 else {"eventId": eid,
                                  "goal_verifier": {"action": "KEEP"}}
            keys = run_checklist.slip_rank_keys(
                cat, "edge", legs, verdicts)
            self.assertEqual(keys, sorted(keys))


if __name__ == "__main__":
    unittest.main()
