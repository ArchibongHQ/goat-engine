"""Draw-or-BTTS and Asian Totals genuinely compete (Slice C, 16 Dec 2026).

16 Dec 2026 board: Draw Or GG/NG offered on 45/143 fixtures and its
Yes leg built 45 times, yet the DRAW_OR_BTTS story was never scored
(no signal in story_scores), so it never entered the arbitration
order and always took a zero order bonus. Chosen 0 times. Asian
Total was offered on 0/143 that day, and the story selector did not
index the market at all, so no Asian Totals leg could ever compete
when the book does offer it. Both families are whitelisted (Q4,
10 Dec 2026); Yes/Over direction may ship, No/Under direction never
ships and pivots like GG-No / Under (Peter, 16 Dec 2026).

Run: python3 -m unittest tests.test_draw_btts_asian_compete -v
"""
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
sys.path.insert(0, PARENT)

import goat_scoring as gs
import story_selector as ss


def _event(markets):
    return {
        "eventId": "sr:match:50000003",
        "home": "Highfield United", "away": "Lowtown Rovers",
        "league": "Premier League", "kickoff_wat": "2026-12-16 20:00",
        "odds": {"markets": markets},
        "stats": {}, "external": {},
    }


def _mk(mid, name, outcomes):
    return {"id": mid, "name": name, "status": 0, "specifier": "",
            "outcomes": outcomes}


BASE = [
    _mk("1", "1X2", {"Home": 2.60, "Draw": 3.20, "Away": 2.80}),
    _mk("18", "Over/Under", {"Over 1.5": 1.30, "Under 1.5": 3.40,
                             "Over 2.5": 1.95, "Under 2.5": 1.85}),
    _mk("29", "GG/NG", {"Yes": 1.85, "No": 1.95}),
]


class TestDrawOrBttsScored(unittest.TestCase):
    def _scores(self, mu_home=1.6, mu_away=1.4):
        feats = {"counts": {"corners": {"home": 5.0, "away": 4.5},
                            "shots": {"home": 12.0, "away": 11.0}}}
        central = {"mu_home": mu_home, "mu_away": mu_away,
                   "mu_total": mu_home + mu_away, "mu_corners": 9.5}
        grid, _ = ss.dc_grid(mu_home, mu_away)
        hp = ss.half_probs_from_tensor(ss.half_tensor(grid))
        return ss.story_scores(feats, central, grid, hp)

    def test_draw_or_btts_story_is_scored(self):
        scores = self._scores()
        self.assertIn("DRAW_OR_BTTS", scores)
        self.assertIsNotNone(scores["DRAW_OR_BTTS"]["score"])

    def test_draw_or_btts_enters_arbitration_order(self):
        order = ss.arbitrate(self._scores(), {"DRAW_OR_BTTS": 0.05})
        self.assertIn("DRAW_OR_BTTS", order)

    def test_yes_leg_eligible_and_no_recorded_banned(self):
        ev = _event(BASE + [_mk("450010", "Draw Or GG/NG",
                                {"Yes": 1.45, "No": 2.70})])
        v = ss._select_fixture_impl(ev, {}, {}, {})
        yes = [l for l in v["legs"] if l["story"] == "DRAW_OR_BTTS"]
        self.assertEqual(len(yes), 1)
        self.assertTrue(yes[0]["eligible"])
        self.assertEqual(yes[0]["outcome"], "Yes")
        self.assertEqual(
            ss.family_of_market(yes[0]["market"], yes[0]["story"]),
            "draw_or_btts")
        no = [e for e in v["evaluated_not_selected"]
              if e.get("story") == "DRAW_OR_BTTS"]
        self.assertEqual(len(no), 1)
        self.assertEqual(no[0]["direction"], "no")
        self.assertFalse(no[0].get("eligible", False))


class TestAsianTotalsCompete(unittest.TestCase):
    def test_over_legs_built_under_recorded_banned(self):
        ev = _event(BASE + [_mk("450011", "Asian Total",
                                {"Over 1.5": 1.32, "Under 1.5": 3.30,
                                 "Over 2.5": 2.05, "Under 2.5": 1.78,
                                 "Over 2": 1.70, "Under 2": 2.10})])
        v = ss._select_fixture_impl(ev, {}, {}, {})
        at = [l for l in v["legs"] if l["market"] == "Asian Total"]
        self.assertEqual({l["line"] for l in at}, {1.5, 2.5, 2.0})
        for leg in at:
            self.assertTrue(leg["eligible"])
            self.assertEqual(leg["direction"], "over")
            self.assertEqual(leg["outcome"], "Over %g" % leg["line"])
            self.assertEqual(leg["specifier"], "total=%g" % leg["line"])
            self.assertEqual(
                ss.family_of_market(leg["market"], leg["story"]),
                "asian_totals")
        # Whole line carries push mass; half lines do not.
        whole = next(l for l in at if l["line"] == 2.0)
        self.assertGreater(whole["p_push"], 0.0)
        ens = [e for e in v["evaluated_not_selected"]
               if e.get("market") == "Asian Total"]
        self.assertEqual({e["line"] for e in ens}, {1.5, 2.5, 2.0})
        self.assertTrue(all(e["direction"] == "under" for e in ens))
        self.assertTrue(all(not e.get("eligible", False) for e in ens))

    def test_asian_total_family_and_engine_name(self):
        self.assertEqual(ss.family_of_market("Asian Total"),
                         "asian_totals")
        leg = {"market": "Asian Total", "line": 2.5,
               "outcome": "Over 2.5", "story": "GOALS"}
        self.assertEqual(ss.engine_market_for_leg(leg), "Asian Total")
        self.assertEqual(ss.outcome_for_leg(leg), "Over 2.5")
        self.assertTrue(ss.markets_agree("Over/Under", "Asian Total"))


class TestYesAndOverCanShipNoAndUnderNever(unittest.TestCase):
    def test_draw_or_btts_yes_can_be_selected(self):
        ev = _event([_mk("1", "1X2", {"Home": 2.60, "Draw": 3.20,
                                      "Away": 2.80}),
                     _mk("2", "Draw Or GG/NG",
                         {"Yes": 2.10, "No": 1.70})])
        v = ss._select_fixture_impl(ev, {}, {}, {})
        self.assertEqual(v["story"], "DRAW_OR_BTTS")
        self.assertEqual(v["selection"]["market"], "Draw or BTTS")
        self.assertEqual(v["selection"]["outcome"], "Yes")

    def test_asian_over_can_be_selected(self):
        # Test-change-reason: the market ladder bonus is now bounded
        # so arbitration decides among fairly priced legs. At Home
        # 2.60 this fixture was a close call that only the old
        # unbounded ladder won for the Asian leg. Home 2.20 prices
        # the home side as the favourite the model already rates
        # it, so the generous Asian Over price wins on merit. The
        # assertions below are unchanged.
        ev = _event([_mk("1", "1X2", {"Home": 2.20, "Draw": 3.20,
                                      "Away": 2.80}),
                     _mk("2", "Asian Total",
                         {"Over 2.5": 2.20, "Under 2.5": 1.40})])
        v = ss._select_fixture_impl(ev, {}, {}, {})
        self.assertEqual(v["selection"]["market"], "Asian Total")
        self.assertEqual(v["selection"]["outcome"], "Over 2.5")
        self.assertEqual(v["selection"]["family"], "asian_totals")

    def test_no_side_never_in_eligible_legs(self):
        ev = _event(BASE + [_mk("2", "Draw Or GG/NG",
                                {"Yes": 1.90, "No": 1.90}),
                            _mk("3", "Asian Total",
                                {"Over 2.5": 2.60, "Under 2.5": 1.50})])
        v = ss._select_fixture_impl(ev, {}, {}, {})
        for leg in v["legs"]:
            self.assertNotEqual(leg.get("outcome"), "No")
            self.assertFalse(
                str(leg.get("outcome") or "").startswith("Under"))
        self.assertNotEqual((v.get("selection") or {}).get("outcome"),
                            "No")


class TestPhase1FlagDefaultOn(unittest.TestCase):
    def test_unset_is_on_explicit_off_is_kill_switch(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GOAT_PHASE1_NEW_FAMILIES", None)
            self.assertTrue(gs.phase1_new_families_enabled())
            os.environ["GOAT_PHASE1_NEW_FAMILIES"] = "0"
            self.assertFalse(gs.phase1_new_families_enabled())
            os.environ["GOAT_PHASE1_NEW_FAMILIES"] = "1"
            self.assertTrue(gs.phase1_new_families_enabled())


if __name__ == "__main__":
    unittest.main()
