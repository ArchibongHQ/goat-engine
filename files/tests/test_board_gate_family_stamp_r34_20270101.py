#!/usr/bin/env python3
"""Rule R34 stale family stamp replay, 2 January 2027 early board.

The analysis pick was a first half home clean sheet. The board gate
quarantined it and fell through to 1X2 Home, whose candidate record
carries no family field. The shipped pick must carry the family its
own market proves, 1x2, never the clean sheet stamp left behind by
the gated pick. A stale stamp made grading preflight refuse a
gradeable 1X2 Home pick and withheld the early board.
"""
import os
import sys
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import board_gate as bg  # noqa: E402
import grading_preflight as gp  # noqa: E402


def _verdict():
    return {
        "eventId": "sr:match:72897492",
        "home": "Wellington Phoenix FC",
        "away": "Newcastle United Jets",
        "league": "A-League",
        "level": "Senior",
        "verdict": "SELECTION",
        "market": "1st Half - Home Clean Sheet",
        "market_family": "clean_sheet",
        "family": "clean_sheet",
        "outcome": "Yes",
        "odds": 1.85,
        "specifier": "",
        "confidence": 55.5,
        "value_edge": 5.5,
        "raw_edge": 5.5,
        "implied_prob": 50.0,
        "raw_prob": 55.5,
        "thin_data": False,
        "story_data_100": 55,
        "story_pick": {"market": "Handicap", "specifier": "hcp=0",
                       "outcome": "Home (0)", "family": "handicap_3way"},
        "story_disagrees": True,
        "story_thin_data": False,
        "news_rows_verified": 0,
        "odds_check": {"book_odds": 1.85},
        "odds_retrieved_at": datetime.now(timezone.utc).isoformat(),
        "rationale": "Model lambda H 2.22 / A 1.07.",
        "score_breakdown": {"data": 55, "confidence": 55.5, "edge": 60,
                            "lowvar": 25, "news": 100, "total": 58},
        "evaluated_families": {
            "1x2": {"family": "1x2", "selected": False,
                    "reason": "Priced. Not selected.",
                    "combined_score": 53.3},
            "clean_sheet": {"family": "clean_sheet", "selected": True,
                            "reason": "Priced. Selected: clean sheet.",
                            "combined_score": 60.0},
        },
    }


def _candidate():
    # Exact candidate shape persisted for 1X2 Home on the early
    # board: no family, no market id and no specifier fields.
    return {"label": "1X2 Home", "raw": 0.5188602812951539,
            "odds": 1.98, "imp": 0.48190143916266903,
            "edge": 3.6958842132484904, "eligible": True,
            "score": {"conf": 52.7, "value_edge": 4.5, "total": 53.3,
                      "breakdown": {"edge": 61.3, "confidence": 52.7,
                                    "data": 55, "lowvar": 25.0,
                                    "news": 100, "total": 53.3}},
            "raw_prob": 51.886028129515395,
            "market": "1X2", "outcome": "Home"}


class TestFamilyStampFollowsShippedMarket(unittest.TestCase):
    def test_swap_to_family_less_candidate_stamps_its_own_family(self):
        v = _verdict()
        cands = {v["eventId"]: {"cands": [_candidate()]}}
        bg.apply_board_gate([v], cands)
        self.assertEqual((v["market"], v["outcome"]), ("1X2", "Home"))
        self.assertEqual(v["market_family"], "1x2")
        self.assertEqual(v.get("family"), "1x2")
        fams = v["evaluated_families"]
        self.assertTrue(fams["1x2"]["selected"])
        self.assertFalse(fams["clean_sheet"]["selected"])
        self.assertNotEqual(
            (fams["clean_sheet"].get("best_line") or {}).get("market"),
            "1X2")
        report = gp.assess_board(verdicts=[v])
        self.assertEqual(report["counts"]["gradeable"], 1)
        self.assertEqual(
            report["counts"]["unmapped_hard_incidents"], 0)

    def test_reconcile_never_stamps_stale_selected_flag(self):
        v = _verdict()
        v.update({"market": "1X2", "outcome": "Home", "odds": 1.98,
                  "confidence": 51.9, "market_family": None})
        bg.reconcile_reasons(v)
        self.assertEqual(v["market_family"], "1x2")
        self.assertTrue(v["evaluated_families"]["1x2"]["selected"])
        self.assertFalse(
            v["evaluated_families"]["clean_sheet"]["selected"])

    def test_reconcile_corrects_stale_stamp_on_shipped_market(self):
        v = _verdict()
        v.update({"market": "1X2", "outcome": "Home", "odds": 1.98,
                  "confidence": 51.9, "market_family": "clean_sheet"})
        bg.reconcile_reasons(v)
        self.assertEqual(v["market_family"], "1x2")
        self.assertEqual(v.get("family"), "1x2")


    def test_honest_half_away_team_total_keeps_team_totals(self):
        # Review probe at head ff96adf09: producers stamp
        # 1st Half - Away O/U as team_totals, and the shared
        # inference must agree or reconcile rewrites the grading
        # key from team totals to match totals.
        v = _verdict()
        v.update({"market": "1st Half - Away O/U",
                  "outcome": "Over 0.5", "odds": 1.60,
                  "confidence": 70.0,
                  "market_family": "team_totals",
                  "family": "team_totals",
                  "evaluated_families": {
                      "halves": {"family": "halves",
                                 "selected": False,
                                 "reason": "Priced. Not selected.",
                                 "combined_score": 50.0},
                      "team_totals": {
                          "family": "team_totals", "selected": True,
                          "reason": "Priced. Selected.",
                          "combined_score": 65.0,
                          "best_line": {
                              "market": "1st Half - Away O/U",
                              "outcome": "Over 0.5", "specifier": "",
                              "odds": 1.60, "confidence": 70.0}}}})
        bg.reconcile_reasons(v)
        self.assertEqual(v["market_family"], "team_totals")
        self.assertEqual(v.get("family"), "team_totals")
        self.assertTrue(
            v["evaluated_families"]["team_totals"]["selected"])
        cand = bg._cand_fields({"market": "1st Half - Away O/U",
                                "outcome": "Over 0.5", "odds": 1.60})
        self.assertEqual(cand["family"], "team_totals")


if __name__ == "__main__":
    unittest.main()
