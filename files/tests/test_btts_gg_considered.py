"""BTTS is GG/NG: the story must be scored and named as one market.

16 Dec 2026 board: GG/NG offered on 120/143 fixtures, BTTS story legs
built on 120, yet BTTS was unscored on 143/143 (its only story signal
needed xG, and no fixture had an xG pair), so it never entered the
arbitration order and its leg always took a zero order bonus while the
winning leg took a median bonus of 11. Chosen 0 times.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import story_selector as ss


def _scores(mu_home=1.6, mu_away=1.4, **feats_extra):
    feats = {"counts": {"corners": {"home": 5.0, "away": 4.5},
                        "shots": {"home": 12.0, "away": 11.0}}}
    feats.update(feats_extra)
    central = {"mu_home": mu_home, "mu_away": mu_away,
               "mu_total": mu_home + mu_away, "mu_corners": 9.5}
    grid, _ = ss.dc_grid(mu_home, mu_away)
    hp = ss.half_probs_from_tensor(ss.half_tensor(grid))
    return ss.story_scores(feats, central, grid, hp)


class TestBttsStoryScoredWithoutXg(unittest.TestCase):
    def test_btts_scored_from_mu_when_no_xg(self):
        scores = _scores()
        self.assertIsNotNone(scores["BTTS"]["score"])
        self.assertIn("both_mu", scores["BTTS"]["signals"])

    def test_btts_enters_arbitration_order(self):
        scores = _scores()
        order = ss.arbitrate(scores, {"BTTS": 0.05})
        self.assertIn("BTTS", order)

    def test_xg_signal_still_wins_when_present(self):
        scores = _scores(xg_home_pg=1.8, xg_away_pg=1.5,
                         xg_home_conc_pg=1.1, xg_away_conc_pg=1.2)
        self.assertIn("both_xg", scores["BTTS"]["signals"])
        self.assertNotIn("both_mu", scores["BTTS"]["signals"])


class TestGgNgNaming(unittest.TestCase):
    def test_gg_ng_is_btts_family(self):
        self.assertEqual(ss.family_of_market("GG/NG"), "btts")
        self.assertEqual(ss.family_of_market("BTTS"), "btts")
        self.assertEqual(ss.family_of_market("Both Teams To Score"),
                         "btts")

    def test_gg_compounds_are_not_plain_btts(self):
        self.assertEqual(ss.family_of_market("Draw Or GG/NG"),
                         "draw_or_btts")
        self.assertNotEqual(ss.family_of_market("1X2 & GG/NG"), "btts")
        self.assertNotEqual(ss.family_of_market("GG/NG 2+"), "btts")

    def test_exact_match_gg_ng_vs_btts_story(self):
        v = {"market": "GG/NG", "outcome": "Yes",
             "story_pick": {"market": "BTTS", "outcome": "Yes",
                            "story": "BTTS"}}
        self.assertTrue(ss.exact_match_by_family(v))


if __name__ == "__main__":
    unittest.main()
