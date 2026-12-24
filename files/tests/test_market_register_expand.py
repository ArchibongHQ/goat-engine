"""F-327 expanded market register / story pool tests."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PARENT = os.path.dirname(HERE)
sys.path.insert(0, PARENT)

import market_coverage as mc  # noqa: E402
import market_register as mr  # noqa: E402
import story_selector as ss  # noqa: E402


def _event():
    markets = [
        {"id": "1", "name": "1X2", "status": 0,
         "outcomes": {"Home": 1.85, "Draw": 3.8, "Away": 4.5}},
        {"id": "2", "name": "Over/Under", "status": 0, "outcomes": {
            "Over 2.5": 2.0, "Under 2.5": 1.85}},
        # Real book AH: name Handicap, Asian in desc (F-327 root cause)
        {"id": "3", "name": "Handicap", "desc": "Asian Handicap -0.5",
         "status": 0, "outcomes": {"Home (-0.5)": 1.85,
                                   "Away (+0.5)": 2.0}},
        {"id": "4", "name": "Handicap", "desc": "Handicap 0:1",
         "status": 0, "outcomes": {"Home (0:1)": 3.4, "Draw (0:1)": 3.6,
                                   "Away (0:1)": 2.0}},
        {"id": "5", "name": "Home O/U", "status": 0, "outcomes": {
            "Over 0.5": 1.15, "Under 0.5": 5.0, "Over 1.5": 2.1,
            "Under 1.5": 1.7, "Over 2.5": 4.0, "Under 2.5": 1.25}},
        {"id": "6", "name": "Away O/U", "status": 0, "outcomes": {
            "Over 0.5": 1.2, "Under 0.5": 4.5, "Over 1.5": 2.4,
            "Under 1.5": 1.6}},
        {"id": "7", "name": "Home Team Clean Sheet", "status": 0,
         "outcomes": {"Yes": 2.6, "No": 1.5}},
        {"id": "8", "name": "Away Team Clean Sheet", "status": 0,
         "outcomes": {"Yes": 4.5, "No": 1.2}},
        {"id": "9", "name": "Draw Or GG/NG", "status": 0,
         "outcomes": {"Yes": 1.7, "No": 2.1}},
        {"id": "10", "name": "Excluded Goals", "status": 0, "outcomes": {
            "0": 9.0, "1": 4.5, "2": 3.4, "3": 3.8, "4": 5.0, "5+": 6.0}},
        {"id": "11", "name": "Goal Bounds", "status": 0, "outcomes": {
            "0": 9.0, "1": 4.5, "2": 3.4, "3": 3.8, "4": 5.0, "5+": 6.0,
            "1-2": 2.4, "1-3": 1.65, "2-4": 1.9}},
        {"id": "12", "name": "Corner Handicap", "status": 0,
         "outcomes": {"Home (-1.5)": 2.0, "Away (+1.5)": 1.8}},
        {"id": "13", "name": "Double Chance & Total", "status": 0,
         "outcomes": {
             "Home/Draw & Over 1.5": 1.6, "Home/Away & Over 1.5": 1.5,
             "Draw/Away & Over 1.5": 1.9, "Home/Draw & Under 1.5": 2.4,
             "Home/Away & Under 1.5": 2.7, "Draw/Away & Under 1.5": 2.0}},
        {"id": "14", "name": "Player Goals", "status": 0,
         "outcomes": {"Someone 1+": 2.5}},
    ]
    return {"eventId": "sr:match:1", "home": "H", "away": "A",
            "odds": {"markets": markets}}


def _legs():
    ev = _event()
    idx = ss.index_inventory(ev)
    grid, _ = ss.dc_grid(1.7, 1.1)
    central = {"mu_total": 2.8, "mu_home": 1.7, "mu_away": 1.1,
               "goal_diff": 0.6}
    half = {"p_weh_home": 0.6, "p_weh_away": 0.4, "p_h1_home": 0.4,
            "p_h1_away": 0.25, "p_h2_home": 0.42, "p_h2_away": 0.27,
            "p_h2_draw": 0.31, "p_2h_over05": 0.8}
    feats = {"counts": {"corners": {"home": 5.5, "away": 4.5,
                                     "n_home": 10, "n_away": 10}}}
    legs, ens, notes = ss.build_legs(ev, feats, central, grid, half, idx,
                                     {"1x2_fair": [0.5, 0.27, 0.23]})
    return idx, legs


class RegisterTest(unittest.TestCase):
    def test_classification_stages(self):
        self.assertEqual(mr.classify_market("Corner Handicap")["stage"],
                         "shadow")
        self.assertEqual(mr.classify_market(
            "Handicap", "Asian Handicap -0.5")["family"],
            "asian_handicap")
        self.assertEqual(mr.classify_market(
            "Handicap", "Handicap 0:1")["family"], "handicap_3way")
        self.assertEqual(mr.classify_market("Player Goals")["stage"],
                         "record_only")
        self.assertEqual(mr.classify_market("Home O/U")["stage"],
                         "selectable")
        self.assertEqual(mr.classify_market("Nonsense XYZ")["family"],
                         "unmapped")

    def test_summary_denominator(self):
        s = mr.register_summary([("1X2", ""), ("Player Goals", ""),
                                 ("Corner Range", "")])
        self.assertEqual(s["rows"], 3)
        self.assertEqual(s["by_stage"]["selectable"]["rows"], 1)
        self.assertEqual(s["unmapped_names"], [])


class StoryPoolTest(unittest.TestCase):
    def test_ah_indexed_by_desc(self):
        idx, legs = _legs()
        self.assertEqual(len(idx["ah_asian"]), 1)
        self.assertTrue(any(l["market"] == "AH" for l in legs))

    def test_team_totals_all_lines(self):
        idx, legs = _legs()
        tt = [l for l in legs if l["market"] == "Team Over"]
        self.assertEqual(sorted({l["line"] for l in tt}), [0.5, 1.5, 2.5])
        self.assertTrue(all(l["p_fair_method"].startswith("pair")
                            for l in tt))

    def test_new_arms(self):
        idx, legs = _legs()
        markets = {l["market"] for l in legs}
        for m in ("Handicap", "Clean Sheet", "Draw or BTTS",
                  "Excluded Goals", "Goal Bounds",
                  "Double Chance & Total"):
            self.assertIn(m, markets)
        cs = [l for l in legs if l["market"] == "Clean Sheet"]
        # Test-change-reason: register stage is selectable and Peter
        # turned clean sheet on 16 Dec 2026; the old shadow/ineligible
        # assertion contradicted both (19:48 WAT directive audit).
        self.assertTrue(cs)
        self.assertTrue(all(l["eligible"] and not l.get("shadow")
                            for l in cs))
        gb = {l["line"] for l in legs if l["market"] == "Goal Bounds"}
        # 1-2 is low Goal Bounds, Under-direction banned; lawful
        # ranges and exact outcomes price instead (24 Dec 2026).
        self.assertTrue({"1-3", "2-4"} <= gb)
        self.assertNotIn("1-2", gb)

    def test_corner_handicap_not_in_goals_handicap(self):
        idx, legs = _legs()
        self.assertFalse(any("Corner" in str(h.get("desc"))
                             for h in idx["ah_euro"] + idx["ah_asian"]))


class CoverageTest(unittest.TestCase):
    def test_offered_priced_selectable(self):
        board = mc.board_coverage([{
            "markets_offered": ["1X2", "Corner Handicap", "Player Goals"],
            "evaluated_families": {"1x2": {"best_line": {}}},
            "priced_families": {"1x2", "corners"}}])
        self.assertEqual(board["families"]["1x2"]["selectable"], 1)
        self.assertEqual(board["families"]["corners"]["selectable"], 0)
        self.assertEqual(board["register"]["rows"], 3)
        self.assertIn("selectable", mc.render_coverage_table(board))


if __name__ == "__main__":
    unittest.main()
