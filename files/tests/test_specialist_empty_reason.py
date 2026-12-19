#!/usr/bin/env python3
"""Specialist empty reasons tell the counted truth (19 Dec 2026).

A family pool draws only from eligible senior selections. When the
pool is empty because positive-edge best lines sat on fixtures the
pool may not use, the empty reason must say so with counts, not
claim no positive-edge line existed. Pool counts must also agree
with shipped legs after the overlap cap and duplicate dedup.

Run from files/tests:
python3 -m unittest test_specialist_empty_reason -v
"""
import copy
import os
import sys
import unittest
from unittest import mock

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import slip_builder  # noqa: E402

CONFIG = os.path.join(STAGE, "slips_config.json")
PROOF = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                     "fixtures", "corners_proof_passing.json")


def corners_line(edge=8.0):
    return {"market": "Corners - Over/Under", "outcome": "Over 7.5",
            "market_id": "166", "specifier": "total=7.5",
            "odds": 1.34, "value_edge": edge, "raw_prob": 80.0,
            "confidence": 80.0, "implied_prob": 74.6,
            "combined_score": 60.0,
            "score_breakdown": {"edge": 58.0, "confidence": 80,
                                "data": 70, "lowvar": 85, "news": 70,
                                "total": 60.0}}


def verdict(i, verdict_name="SELECTION", audit="SUPPORTED",
            level="Senior", thin=False):
    return {
        "eventId": "sr:match:930000%02d" % i,
        "home": "Home %d" % i, "away": "Away %d" % i,
        "league": "Synthetic League", "level": level,
        "kickoff_wat": "2026-12-20 12:00:00+01:00",
        "verdict": verdict_name, "market": "Over/Under",
        "outcome": "Over 2.5", "market_family": "totals",
        "market_id": "18", "specifier": "total=2.5", "odds": 1.50,
        "raw_prob": 70.0, "combined_score": 60.0, "confidence": 92,
        "c_hat": 92.0, "ev_value": 38.0, "lb_ev": 0.05,
        "implied_prob": 84.0, "value_edge": 5.0,
        "story_pick": {"market": "Over/Under", "outcome": "Over 2.5"},
        "story_disagrees": False,
        "score_breakdown": {"edge": 55.0, "confidence": 92,
                            "data": 70, "lowvar": 85, "news": 70,
                            "total": 60.0},
        "thin_data": thin, "early_pass_done": False, "pivoted": False,
        "bookAs": {"market_id": "18", "market_name": "Over/Under",
                   "specifier": "total=2.5",
                   "selection_desc": "Over 2.5"},
        "goal_verifier": {
            "action": "KEEP", "trigger": "NONE",
            "evidence_audit": {"verdict": audit, "delta_pts": 0.5,
                               "evidence": "synthetic", "flags": [],
                               "recomputed_prob": 70.0},
            "swap_target_audit": None},
        "evaluated_families": {"corners": {
            "reason": "Corner lambdas H 5.8 / A 3.7 / total 9.5 "
                      "(last-5, n=5, synthetic)",
            "best_line": corners_line()}},
    }


class SpecialistEmptyReason(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {
            "GOAT_BATCHC_CORNERS_NB": "1",
            "GOAT_CORNERS_PROOF_FILE": PROOF})
        env.start()
        self.addCleanup(env.stop)

    def test_family_pool_counts_drop_reasons(self):
        verdicts = [
            verdict(1, verdict_name="NO_BET"),
            verdict(2, audit="NOT_SUPPORTED"),
            verdict(3, thin=True),
            verdict(4, level="U21"),
        ]
        cat = {"name": "corners_10",
               "build": {"family": "corners", "kind": "top_n", "n": 10,
                         "best_line_families": ["corners"],
                         "exclude_thin_data": True}}
        pool, counts = slip_builder._family_candidates(
            cat, [], verdicts, {"global": {"families": {}}})
        self.assertEqual(pool, [])
        drops = counts["drop_reasons"]
        self.assertEqual(drops["best_line_on_no_bet"], 1)
        self.assertEqual(drops["audit_not_supported"], 1)
        self.assertEqual(drops["thin_data"], 1)
        self.assertEqual(drops["nonsenior"], 1)

    def test_empty_reason_uses_counted_drop_reasons(self):
        cfg = slip_builder.load_config(CONFIG)
        with mock.patch.object(slip_builder, "_phase4_enabled",
                               return_value=True), \
                mock.patch.object(slip_builder,
                                  "_early_overnight_legs",
                                  return_value=None):
            out = slip_builder.build_slips(
                [copy.deepcopy(verdict(1, verdict_name="NO_BET"))],
                None, cfg)
        info = out["corners_10"]
        self.assertEqual(info["legs"], [])
        self.assertIn("best_line_on_no_bet=1", info["empty_reason"])
        self.assertNotIn("no positive-edge", info["empty_reason"])
        self.assertEqual(
            info["pool_counts"]["drop_reasons"]["best_line_on_no_bet"],
            1)
        self.assertEqual(info["pool_counts"]["legs"], 0)

    def test_pool_counts_legs_recomputed_after_overlap_cap(self):
        leg = {"eventId": "sr:match:1", "market": "Clean Sheet",
               "outcome": "Yes", "odds": 1.90}
        built = {}
        for name in ("three_odds", "banker_treble", "verified_three"):
            built[name] = {"legs": [dict(leg)],
                           "pool_counts": {"legs": 1}}
        built["clean_sheet"] = {"legs": [dict(leg)],
                                "pool_counts": {"legs": 1}}
        cfg = {"global": {"overlap_cap": {"cap": 3}},
               "categories": [{"name": "clean_sheet",
                               "build": {"kind": "top_n", "n": 5}}]}
        slip_builder.apply_overlap_cap(
            built, cfg, eligible=[], verdicts=[])
        self.assertEqual(built["clean_sheet"]["legs"], [])
        self.assertEqual(built["clean_sheet"]["pool_counts"]["legs"], 0)

    def test_pool_counts_legs_recomputed_after_dedup(self):
        leg = {"eventId": "sr:match:1", "market": "Over/Under",
               "outcome": "Over 2.5", "odds": 1.50}
        built = {
            "value_picks": {"legs": [dict(leg)],
                            "pool_counts": {"legs": 1}},
            "steady_5": {"legs": [dict(leg)],
                         "pool_counts": {"legs": 1},
                         "category": {"build": {}}},
        }
        slip_builder.apply_exact_duplicate_dedup(built)
        self.assertEqual(built["steady_5"]["legs"], [])
        self.assertEqual(built["steady_5"]["pool_counts"]["legs"], 0)


if __name__ == "__main__":
    unittest.main()
