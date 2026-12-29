"""Goal Bounds considered (16 Dec 2026 probe, Slice L).

The live book offers Goal Bounds ranges labelled with an open tail
("1-5+", "2-5+", "3-5+") and closed ranges ("1-2" .. "3-4"); it never
offers closed "2-5" / "3-5". The story arm asked for the closed labels,
so those two ranges built no leg on any fixture, and the widest ranges
were never in the story pool. Excluded Goals legs also carried a
"total=<k>" specifier while the book market carries specifier "" (the
excluded number is the outcome), and were family-labelled goal_bounds
instead of the register family excluded_number_of_goals.

Run: python3 -m unittest tests.test_goal_bounds_considered -v
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
sys.path.insert(0, PARENT)

import story_selector as ss


def _event():
    return {
        "eventId": "sr:match:50000002",
        "home": "Highfield United", "away": "Lowtown Rovers",
        "league": "Premier League", "kickoff_wat": "2026-12-16 20:00",
        "odds": {"markets": [
            {"id": "1", "name": "1X2", "status": 0, "specifier": "",
             "outcomes": {"Home": 1.85, "Draw": 3.80, "Away": 4.50}},
            {"id": "18", "name": "Over/Under", "status": 0,
             "specifier": "",
             "outcomes": {"Over 1.5": 1.22, "Under 1.5": 4.20,
                          "Over 2.5": 2.00, "Under 2.5": 1.85}},
            # Book shape, 16 Dec 2026 payload: id 450001, specifier "".
            {"id": "450001", "name": "Goal Bounds", "status": 0,
             "specifier": "",
             "outcomes": {"0": 12.00, "1": 4.50, "2": 3.40, "3": 3.80,
                          "4": 6.50, "5+": 9.00, "0-1": 3.20,
                          "0-2": 1.90, "0-3": 1.45, "0-4": 1.18,
                          "1-2": 2.20, "1-3": 1.55, "1-4": 1.28,
                          "1-5+": 1.08, "2-3": 2.00, "2-4": 1.60,
                          "2-5+": 1.35, "3-4": 3.20, "3-5+": 2.10,
                          "4-5+": 4.00}},
            {"id": "450004", "name": "Excluded Goals", "status": 0,
             "specifier": "",
             "outcomes": {"0": 1.05, "1": 1.25, "2": 1.35, "3": 1.30,
                          "4": 1.15, "5+": 1.10}},
        ]},
        "stats": {}, "external": {},
    }


class TestGoalBoundsConsidered(unittest.TestCase):
    def setUp(self):
        self.verdict = ss._select_fixture_impl(_event(), {}, {}, {})
        self.legs = self.verdict.get("legs") or []

    def test_open_tail_ranges_build_legs(self):
        gb = {l.get("outcome") for l in self.legs
              if l.get("market") == "Goal Bounds"}
        # Every lawful outcome the book offers is priced: exact
        # counts, wide 0-anchored ranges and open tails. Low shapes
        # 0, 0-1, 0-2 and 1-2 are Under-direction and stay banned
        # (24 Dec 2026 pricing arms B corrected the old set, which
        # shipped banned 1-2 and omitted lawful exact outcomes).
        self.assertEqual(gb, {"1", "2", "3", "4", "5+", "0-3",
                              "0-4", "1-3", "1-4", "1-5+", "2-3",
                              "2-4", "2-5+", "3-4", "3-5+", "4-5+"})

    def test_open_tail_probability_includes_tail(self):
        leg = next(l for l in self.legs
                   if l.get("market") == "Goal Bounds"
                   and l.get("outcome") == "2-5+")
        leg24 = next(l for l in self.legs
                     if l.get("market") == "Goal Bounds"
                     and l.get("outcome") == "2-4")
        # P(total >= 2) strictly exceeds P(2-4): the 5+ tail counts.
        self.assertGreater(leg["p_win"], leg24["p_win"])
        self.assertEqual(leg["specifier"], "")
        self.assertEqual(leg["odds"], 1.35)

    def test_excluded_goals_identity_matches_book(self):
        ex = [l for l in self.legs if l.get("market") == "Excluded Goals"]
        # Excluding 0 or 4 is lawful and priced; excluding the 5+
        # tail settles as four or fewer and stays banned.
        self.assertEqual({l.get("outcome") for l in ex},
                         {"0", "1", "2", "3", "4"})
        for leg in ex:
            # Book identity is name + specifier "" + outcome.
            self.assertEqual(leg["specifier"], "")
            self.assertEqual(
                ss.family_of_market(leg["market"], leg["story"]),
                "excluded_number_of_goals")

    def test_goal_bounds_family_stays_goal_bounds(self):
        self.assertEqual(
            ss.family_of_market("Goal Bounds", "GOAL_BOUNDS"),
            "goal_bounds")


if __name__ == "__main__":
    unittest.main()
