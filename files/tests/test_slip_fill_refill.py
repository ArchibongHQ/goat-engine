#!/usr/bin/env python3
"""Slip-builder fill (Peter 16 Dec 2026): slips fill to their name
from the best admitted picks. The clean lb_ev gate applies BEFORE
the take, so a below-floor leg ranked in the top N never leaves the
slip short while admitted legs sit below it in the pool. Lottery
keeps below-floor legs labelled inside its sanity fence
(Option A, 17 Dec 2026: odds 1.10-2.50, confidence at least
50%, story aligned, lb_ev at least -0.35). Goal Rush fills past the 3-odds
band (no ceiling, no 5th-leg gate) up to its cap / pool."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import slip_builder as sb  # noqa: E402


def verdict(i, lb_ev, edge):
    return {
        "eventId": "sr:match:910000%02d" % i,
        "home": "Home %d" % i, "away": "Away %d" % i,
        "league": "Synthetic League", "level": "Senior",
        "kickoff_wat": "2026-12-16 12:00:00+01:00",
        "verdict": "SELECTION", "market": "Over/Under",
        # Test-change-reason: 23 Dec 2026 booking cap reserve.
        # Real verdict legs carry a market family and the booking
        # gate caps any one family at 35 percent, counting a
        # missing family as one shared unknown family. A fixture
        # with no family on every leg built a 20-leg Lottery the
        # gate would trim to 4 with no reserve. Families rotate
        # so the fill assertion judges fill, not a missing field.
        "market_family": ("totals", "team_totals",
                          "second_half_goals", "both_halves")[i % 4],
        "market_id": "18", "specifier": "total=1.5",
        "outcome": "Over 1.5", "odds": 1.60,
        "raw_prob": 70.0, "combined_score": 60.0 + edge,
        "confidence": 70.0, "c_hat": 70.0,
        "confidence_calibrated": 70.0, "ev_value": 12.0,
        "lb_ev": lb_ev, "lb_chance": 0.65, "implied_prob": 62.5,
        "score_breakdown": {"edge": edge},
        # value_edge derived from confidence and odds (70 at
        # 1.60) so quarantine agrees; ranking rides on
        # combined_score and score_breakdown edge as before.
        "value_edge": round(70.0 - 100.0 / 1.60, 2),
        "odds_age_hours": 1.0, "thin_data": False,
        "early_pass_done": False, "pivoted": False,
        "gate_labels": [], "ranking_penalty_pts": 0.0,
        "story_pick": {"market": "Over/Under",
                       "outcome": "Over 1.5"},
        "story_disagrees": False,
        "goal_verifier": {
            "action": "KEEP",
            "agreement": {"agree": True},
            # Exact-leg audit stamp (Q4/Q17).
            "evidence_audit": {"verdict": "SUPPORTED",
                               "audited_market": "Over/Under",
                               "audited_specifier": "total=1.5",
                               "audited_outcome": "Over 1.5",
                               "audited_odds": 1.60},
            "reason": "no strong disagreement", "swap": None},
    }


class TestFillToName(unittest.TestCase):
    def board(self, admitted=15):
        # Best-ranked 5 are below the clean floor but inside the
        # Lottery fence; the admitted legs sit below them.
        vs = [verdict(i, -0.30, 30.0 - i) for i in range(5)]
        vs += [verdict(10 + i, 0.05, 20.0 - i * 0.1)
               for i in range(admitted)]
        return sb.build_slips(vs, cfg=sb.load_config())

    def test_value_picks_fills_to_6_from_admitted(self):
        # Test-change-reason: defensible_10 retired with strategy
        # slips; Value Picks is the top_n fill-to-name slip.
        # Coverage first overlap priority (21 Dec 2026) spends
        # fixture appearances on long and bold slips first, so
        # this fill proof uses a wider admitted pool. The fill
        # assertion is unchanged.
        built = self.board(admitted=60)
        legs = built["value_picks"]["legs"]
        self.assertEqual(len(legs), 6)
        self.assertTrue(all(l["lb_ev"] >= 0 for l in legs))

    def test_long_100_fills_from_admitted(self):
        # Long 100+ needs 18 legs minimum; the small board cannot
        # fill it under the overlap cap, so use a wider pool. The
        # below-floor top 5 must still never enter.
        vs = [verdict(i, -0.50, 100.0 - i) for i in range(5)]
        vs += [verdict(10 + i, 0.05, 90.0 - i * 0.1)
               for i in range(40)]
        built = sb.build_slips(vs, cfg=sb.load_config())
        legs = built["long_100"]["legs"]
        self.assertEqual(len(legs), 18)
        self.assertGreaterEqual(built["long_100"]["combined_odds"], 100)
        self.assertTrue(all(l["lb_ev"] >= 0 for l in legs))

    def test_lottery_keeps_below_floor_labelled(self):
        built = self.board()
        legs = built["lottery_ticket"]["legs"]
        self.assertEqual(len(legs), 20)
        self.assertTrue(any(l["lb_ev"] < 0 for l in legs))


class TestGoalRushFill(unittest.TestCase):
    def test_no_band_ceiling_fills_to_eight(self):
        # Goal Rush is top_n 8 under strategy slips: no odds-band
        # ceiling stops it at the old 3-odds band.
        # Wider pool for the same coverage first overlap
        # priority reason as Value Picks above.
        vs = [verdict(10 + i, 0.05, 20.0 - i * 0.1)
              for i in range(60)]
        built = sb.build_slips(vs, cfg=sb.load_config())
        legs = built["goal_rush"]["legs"]
        self.assertEqual(len(legs), 8)
        self.assertGreater(built["goal_rush"]["combined_odds"], 4.0)


if __name__ == "__main__":
    unittest.main()
