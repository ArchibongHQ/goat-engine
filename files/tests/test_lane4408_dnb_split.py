"""Lane 4408, 28 December 2026: Draw No Bet split thrown away.

The 28 December 2026 board carried one Draw No Bet warning:
Nasarawa United v Abia Warriors FC, Draw No Bet Home chosen by
Oracle, verdict lacks structured p_win and p_draw. The board row
had recorded the fixture split, p_win 0.63 home and p_draw
0.235. Promotion popped both fields in the push-capable branch
without looking at the record, then pricing suppressed the edge
as push_split_unknown. These tests pin the carry: a recorded
split for the chosen side survives promotion on the
unconditional c_hat basis, and no split is ever invented when
the record does not prove one.
"""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_producer as producer  # noqa: E402

WAT = timezone(timedelta(hours=1))
NOW = datetime(2026, 12, 28, 3, 44, tzinfo=WAT)


def board_row(**over):
    """Pre-Arbiter row shaped like the Nasarawa record."""
    row = {
        "eventId": "sr:1", "home": "Home FC", "away": "Away FC",
        "league": "Premier League", "level": "Senior",
        "kickoff_wat": "2026-12-28 21:00:00+01:00",
        "verdict": "SELECTION", "market": "Home O/U",
        "specifier": "total=0.5", "outcome": "Over 0.5",
        "odds": 1.16, "confidence": 79.5, "c_hat": 45.6,
        "confidence_calibrated": 45.6, "raw_prob": 80.7,
        "implied_prob": 83.5, "value_edge": 0.4,
        "raw_edge": -2.8, "claimed_raw_edge_pts": 6.6,
        "edge_live_pts": -2.8, "ev_value": -47.1,
        "ev_printed_pts": -6.5, "p_push_pct": 0.0,
        "p_push": 0.0, "push_split_known": True,
        "p_win": 0.63, "p_draw": 0.235, "side": "home",
        "slip_eligible": True, "gate_labels": ["data_thin"],
        "thin_data": True, "data_score_published": 39,
        "story_data_100": 39, "story_thin_data": True,
        "combined_score": 41.3, "market_family": "team_totals",
        "family": "team_totals",
        "story_pick": {"market": "Home O/U",
                       "outcome": "Over 0.5",
                       "family": "team_totals"},
        "story_disagrees": True, "story_exact_match": False,
        "story_aligned_fallthrough": False,
        "rationale": "Analysis pick: Home O/U Over 0.5 @ 1.16.",
        "decision_reason": "Assigned Home O/U Over 0.5 @ 1.16.",
        "evaluated_families": {},
        "bookAs": {"market_name": "Home O/U",
                   "specifier": "total=0.5",
                   "selection_desc": "Over 0.5",
                   "market_id": "19"},
    }
    row.update(over)
    return row


def result_for(market, outcome, odds, probability, family,
               specifier=""):
    """Arbiter result choosing the Oracle leg, as on the board."""
    return {"fixtures": [{
        "event_id": "sr:1",
        "final_pick": {"market": market, "specifier": specifier,
                       "outcome": outcome, "odds": odds,
                       "probability": probability,
                       "chosen_engine": "oracle",
                       "agreement": False, "thin_data": True,
                       "data_tier": "thin",
                       "market_family": family,
                       "lower_bound_ev": probability * odds - 1.0,
                       "slip_score": 53.5849},
        "record": {"slip_eligible": True,
                   "path": "deterministic_fallback",
                   "reason": "chosen_b", "gate_failures": {}},
        "goat_card": {"leg": {"market_name": "Home O/U",
                              "specifier": "total=0.5",
                              "outcome": "Over 0.5"},
                      "core": {}, "decision": "pick"},
        "oracle_card": {"leg": {"market_name": market,
                                "specifier": specifier,
                                "outcome": outcome},
                        "core": {}, "decision": "pick"},
        "presentation": None}]}


class DrawNoBetSplitCarryTest(unittest.TestCase):
    def apply(self, row, result):
        return producer.apply_to_verdicts(
            result, [row], now=NOW)[0]

    def test_recorded_row_split_survives_promotion(self):
        row = self.apply(board_row(), result_for(
            "Draw No Bet", "Home", 1.12, 0.836613,
            "draw_no_bet"))
        self.assertEqual(row["market_family"], "draw_no_bet")
        self.assertAlmostEqual(row["p_win"], 0.63, places=6)
        self.assertAlmostEqual(row["p_draw"], 0.235, places=6)
        self.assertAlmostEqual(row["p_push"], 0.235, places=6)
        self.assertAlmostEqual(row["p_push_pct"], 23.5, places=6)
        self.assertIs(row["push_split_known"], True)
        self.assertNotEqual(row["push_split_source"],
                            "promotion_no_push_record")
        # Chosen conditional claim preserved, c_hat unconditional:
        # 83.6613 * (1 - 0.235) = 64.001.
        self.assertAlmostEqual(row["raw_prob"], 83.6613, places=3)
        self.assertAlmostEqual(
            row["p_conditional_win_pct"], 83.6613, places=3)
        self.assertAlmostEqual(row["c_hat"], 64.001, places=2)
        self.assertAlmostEqual(
            row["ev_value"],
            row["c_hat"] * row["odds"] + row["p_push_pct"]
            - 100.0, places=3)
        self.assertFalse(row.get("edge_suppressed"))
        total = (row["p_win_pct"] + row["p_push_pct"]
                 + row["p_lose_pct"])
        self.assertAlmostEqual(total, 100.0, places=3)

    def test_cover_record_split_carries_for_away(self):
        row = board_row(
            p_win=None, p_draw=None, side="home",
            evaluated_families={"double_chance": {
                "selected": False,
                "reason": "DC X2 @1.10 P 85.0% imp 82.6%; "
                          "DC 12 @1.18 P 78.6% imp 77.0%; "
                          "DC 1X @2.25 P 36.5% imp 40.4%",
                "best_line": {"market": "Double Chance",
                              "outcome": "Draw or Away",
                              "odds": 1.10}}})
        row = self.apply(row, result_for(
            "Draw No Bet", "Away", 1.10, 0.90, "draw_no_bet"))
        # Cover arithmetic: home 0.1505, draw 0.2145,
        # away 0.6355.
        self.assertAlmostEqual(row["p_win"], 0.6355, places=3)
        self.assertAlmostEqual(row["p_draw"], 0.2145, places=3)
        self.assertIs(row["push_split_known"], True)

    def test_no_record_still_names_unknown(self):
        row = self.apply(
            board_row(p_win=None, p_draw=None),
            result_for("Draw No Bet", "Home", 1.12, 0.836613,
                       "draw_no_bet"))
        self.assertNotIn("p_win", row)
        self.assertNotIn("p_draw", row)
        self.assertIs(row["push_split_known"], False)
        self.assertEqual(row["push_split_source"],
                         "promotion_no_push_record")
        self.assertTrue(row.get("edge_suppressed"))

    def test_wrong_side_record_is_not_carried(self):
        # Row split describes the home side only. The chosen
        # away leg must not borrow it.
        row = self.apply(board_row(), result_for(
            "Draw No Bet", "Away", 2.40, 0.45, "draw_no_bet"))
        self.assertNotIn("p_win", row)
        self.assertIs(row["push_split_known"], False)

    def test_out_of_range_record_is_refused(self):
        row = self.apply(
            board_row(p_win=0.90, p_draw=0.50),
            result_for("Draw No Bet", "Home", 1.12, 0.836613,
                       "draw_no_bet"))
        self.assertNotIn("p_win", row)
        self.assertIs(row["push_split_known"], False)

    def test_asian_handicap_unchanged(self):
        row = self.apply(board_row(), result_for(
            "Asian Handicap", "Home 0", 1.12, 0.836613,
            "asian_handicap", specifier="hcp=0"))
        self.assertNotIn("p_win", row)
        self.assertIs(row["push_split_known"], False)
        self.assertEqual(row["push_split_source"],
                         "promotion_no_push_record")


if __name__ == "__main__":
    unittest.main()
