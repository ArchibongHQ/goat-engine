"""All-markets integration stack wiring regressions, 24 Dec 2026.

Three gaps the census replay on the real 24 December payload found
after the lane merges: second-half totals priced by the exact arm
but blocked by its family gate, Home and Away To Score In Both
Halves missing from the variant arm, and non-favourite 1X2 outcomes
with no priced record. Each outcome must price or record with exact
identity, never read market_unmodeled.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import story_selector as ss
from market_manifest import build_manifest


def _mkt(mid, name, outcomes, specifier=""):
    return {"id": mid, "name": name, "desc": name,
            "specifier": specifier, "status": 0, "outcomes": outcomes}


def _event():
    return {
        "eventId": "sr:match:50000025",
        "home": "Highfield United", "away": "Lowtown Rovers",
        "league": "Premier League", "kickoff_wat": "2026-12-24 20:00",
        "odds": {"markets": [
            _mkt("1", "1X2", {"Home": 1.85, "Draw": 3.80,
                              "Away": 4.50}),
            _mkt("2", "2nd Half - Total",
                 {"Over 1.5": 2.10, "Under 1.5": 1.70}, "total=1.5"),
            _mkt("3", "Home To Score In Both Halves",
                 {"Yes": 3.20, "No": 1.35}),
            _mkt("4", "Away To Score In Both Halves",
                 {"Yes": 4.10, "No": 1.22}),
        ]},
        "stats": {}, "external": {},
    }


class StackWiringTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.event = _event()
        idx = ss.index_inventory(cls.event)
        grid, _ = ss.dc_grid(1.6, 1.1)
        tensor = ss.half_tensor(grid, 0.45)
        half = ss.half_probs_from_tensor(tensor)
        central = {"mu_total": 2.7, "mu_home": 1.6, "mu_away": 1.1,
                   "goal_diff": 0.5}
        feats = {"counts": {"corners": {
            "home": 5.5, "away": 4.5, "n_home": 10, "n_away": 10}}}
        cls.legs, cls.ens, _ = ss.build_legs(
            cls.event, feats, central, grid, half, idx,
            {"1x2_fair": [0.48, 0.28, 0.24]}, half_tensor=tensor,
            tensor=tensor, h1_share=0.45)

    def _leg(self, market, outcome):
        return next((leg for leg in self.legs
                     if (leg.get("market_name") or leg.get("market"))
                     == market and leg.get("outcome") == outcome),
                    None)

    def test_second_half_total_over_priced(self):
        leg = self._leg("2nd Half - Total", "Over 1.5")
        self.assertIsNotNone(leg)
        self.assertTrue(leg["eligible"])
        self.assertEqual(leg["specifier"], "total=1.5")

    def test_to_score_in_both_halves_yes_leg_no_banned(self):
        for market in ("Home To Score In Both Halves",
                       "Away To Score In Both Halves"):
            leg = self._leg(market, "Yes")
            self.assertIsNotNone(leg, market)
            self.assertTrue(leg["eligible"], market)
            self.assertIsNone(self._leg(market, "No"), market)
            banned = [row for row in self.ens
                      if (row.get("market_name") or row.get("market"))
                      == market and row.get("outcome") == "No"]
            self.assertEqual(len(banned), 1, market)
            self.assertFalse(banned[0]["eligible"], market)

    def test_non_favourite_1x2_outcomes_evaluated(self):
        evaluated = {(row.get("market_name"), row.get("outcome"))
                     for row in self.ens}
        self.assertIn(("1X2", "Draw"), evaluated)
        self.assertIn(("1X2", "Away"), evaluated)
        self.assertIsNotNone(self._leg("1X2", "Home"))

    def test_manifest_no_unmodeled(self):
        manifest = build_manifest(self.event, self.legs, self.ens)
        unmodeled = [row for row in manifest["rows"]
                     if row["disposition"] == "market_unmodeled"]
        self.assertEqual(unmodeled, [])


if __name__ == "__main__":
    unittest.main()
