#!/usr/bin/env python3
"""D-63 early-pass gating + odds_check propagation tests (11 Dec 2026).

Evidence: early-pass picks were the worst cohort (-66.1% ROI) and
shipped exempt from the Batch A gate (recorded post-booking only);
story odds_check was dropped at merge, so R27's unverified-story-odds
FAIL could never fire on a final verdict.
"""
import copy
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import board_gate as bg  # noqa: E402
import goat_merge as gm  # noqa: E402


def verdict(**kw):
    v = {"eventId": "sr:match:1", "home": "Home FC", "away": "Away FC",
         "league": "League", "level": "Senior", "verdict": "SELECTION",
         "market": "1X2", "market_family": "1x2", "outcome": "Home",
         "odds": 1.90, "specifier": "", "confidence": 55.0,
         "value_edge": 3.0, "raw_edge": 2.0, "implied_prob": 52.6,
         "early_pass_done": True, "story_data_100": 75,
         "odds_check": {"book_odds": 1.90},
         "odds_retrieved_at": datetime.now(timezone.utc).isoformat(),
         "rationale": "Model lambda H 1.60 / A 1.00.",
         "score_breakdown": {"data": 80},
         "evaluated_families": {
             "1x2": {"selected": True,
                     "reason": "Priced. Selected: 1X2 Home."}}}
    v.update(kw)
    return v


class TestEarlyGating(unittest.TestCase):
    def test_early_longshot_labelled_before_booking(self):
        # F-351 C-plus: early longshot is labelled below-floor and
        # penalty-ranked before booking, not cut to No bet.
        v = verdict(confidence=17, odds=6.25)
        rep = bg.gate_early_verdicts([v])
        self.assertEqual(v["verdict"], "SELECTION")
        self.assertIn("below_confidence_floor", v["gate_labels"])
        self.assertGreater(v["ranking_penalty_pts"], 0)
        self.assertTrue(v["slip_eligible"])
        self.assertIsNone(v["no_bet_bucket"])
        self.assertEqual(rep["counts"]["selections_after"], 1)
        self.assertEqual(rep["counts"]["labelled_selections"], 1)
        self.assertNotIn("board_gate_early_exempt", v)

    def test_main_merge_still_exempts_booked_early_pick(self):
        # Booked signal required since 19 Dec 2026: early_pass_done
        # alone exempted 8 unbooked picks and withheld the board.
        v = verdict(confidence=17, odds=6.25, early_booked=True)
        rep = bg.apply_board_gate([v])  # default early_exempt=True
        self.assertEqual(v["verdict"], "SELECTION")
        self.assertIn("below_confidence_floor",
                      v["board_gate_early_exempt"])
        self.assertEqual(rep["counts"]["early_exempt"], 1)
        # 14 Dec 2026: exempt-from-rewrite must still stamp
        # gate_labels, else validator R27 FAILs the shipped pick as
        # an unlabelled violation (12 FAILs on 6 early fixtures).
        self.assertIn("below_confidence_floor", v["gate_labels"])
        self.assertGreater(v["ranking_penalty_pts"], 0)
        self.assertEqual(v["market"], "1X2")  # pick untouched

    def test_early_negative_edge_and_quarantine_labelled(self):
        # F-351 C-plus: negative edge and raw-edge quarantine are
        # labels + ranking penalty (quarantine still recorded in
        # the report), never early-pass No bets.
        neg = verdict(eventId="sr:match:2", value_edge=-1.0)
        quar = verdict(eventId="sr:match:3", raw_edge=78.6)
        rep = bg.gate_early_verdicts([neg, quar])
        self.assertEqual(neg["verdict"], "SELECTION")
        self.assertIn("negative_value_edge", neg["gate_labels"])
        self.assertEqual(quar["verdict"], "SELECTION")
        self.assertIn("raw_edge_quarantine", quar["gate_labels"])
        self.assertGreater(quar["ranking_penalty_pts"], 0)
        self.assertEqual(rep["counts"]["selections_after"], 2)
        self.assertEqual(rep["counts"]["quarantined"], 1)

    def test_early_clean_pick_ships(self):
        v = verdict()
        bg.gate_early_verdicts([v])
        self.assertEqual(v["verdict"], "SELECTION")


OC = {"checked": True, "story_odds": 1.90, "book_odds": None,
      "odds_source": "no odds recorded", "ratio": None,
      "match": False, "corrected": False, "story_fair_odds": 1.80}


def story(**kw):
    sv = {"market": "1X2", "outcome": "Home", "odds_check": copy.deepcopy(OC)}
    sv.update(kw)
    return sv


class TestOddsCheckPropagation(unittest.TestCase):
    def test_matching_pick_inherits_check(self):
        v = verdict(); del v["odds_check"]
        counts = gm.propagate_odds_check([v], {"sr:match:1": story()})
        self.assertEqual(counts["propagated"], 1)
        self.assertIsNone(v["odds_check"]["book_odds"])  # R27 fires

    def test_mismatched_pick_does_not_inherit(self):
        v = verdict(market="Over/Under", outcome="Over 2.5"); del v["odds_check"]
        counts = gm.propagate_odds_check([v], {"sr:match:1": story()})
        self.assertEqual(counts["mismatch"], 1)
        self.assertNotIn("odds_check", v)
        self.assertIn("odds_check_story_mismatch", v)

    def test_existing_check_untouched_and_no_bet_skipped(self):
        v = verdict(odds_check={"book_odds": 1.90})
        nb = verdict(eventId="sr:match:9", verdict="NO_BET"); del nb["odds_check"]
        counts = gm.propagate_odds_check(
            [v, nb], {"sr:match:1": story(), "sr:match:9": story()})
        self.assertEqual(counts["already_present"], 1)
        self.assertEqual(v["odds_check"], {"book_odds": 1.90})
        self.assertNotIn("odds_check", nb)

    def test_load_story_verdicts_carries_outer_odds_check(self):
        doc = {"verdicts": [{"eventId": "sr:match:1",
                             "odds_check": OC,
                             "story_verdict": {"market": "1X2",
                                               "outcome": "Home"}}]}
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "story_verdicts.json")
            with open(path, "w") as f:
                json.dump(doc, f)
            by_eid, status = gm.load_story_verdicts(path)
        self.assertEqual(status, "ok")
        self.assertEqual(by_eid["sr:match:1"]["odds_check"], OC)

    def test_emit_story_verdict_carries_odds_check(self):
        import story_selector as ss
        out = ss.emit_story_verdict(
            {"eventId": "sr:match:1", "no_bet": True,
             "no_bet_reason_code": "no_markets", "selection": None,
             "odds_check": OC})
        self.assertEqual(out["odds_check"], OC)


if __name__ == "__main__":
    unittest.main()
