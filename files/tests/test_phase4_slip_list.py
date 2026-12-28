"""Strategy slip list (17 Dec 2026) replaces the Phase 4 list.

Test-change-reason: Top 5, 3 odds, 100/1000/20,000 odds, Defensible
10 and Match result 10 are retired. The board is 12 strategy slips
plus Lottery, xG 10 and NONSENIOR shadow, and Overnight.
Audit 18 Dec 2026 adds EV+ Six, Verified Three and Plus-Line Away
Five and restored three_odds for 20, PR #719 adds
three_odds_enhanced second for 21 categories in total.
Test-change-reason: Peter retired top_3_slip_score,
top_5_slip_score, top_8_slip_score, non_under_three,
verified_three and plus_line_away_five on 23 Dec 2026,
leaving twenty-one. Peter added five Best 40 categories
28 Dec 2026 for twenty-six active categories in total.
"""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import slip_builder as sb

class TestStrategyList(unittest.TestCase):
    def setUp(self):
        self.cfg = sb.load_config()
        self.cats = {c["name"]: c for c in self.cfg["categories"]}

    def test_approved_list(self):
        self.assertEqual(self.cfg["approved_slips"], [
            "three_odds", "three_odds_enhanced", "steady_2", "steady_5", "bold_10", "bold_20", "long_50",
            "long_100", "goal_rush", "corners_10", "halves_10",
            "value_picks", "banker_treble", "clean_sheet",
            "single_pick", "singles_basket", "ev_plus_six",
            "lottery_ticket", "xg_10", "nonsenior", "overnight",
            "oracle_best_40", "goat_best_40",
            "oracle_goat_best_40", "agreement_best_40",
            "arbiter_best_40"])

    def test_retired_not_built(self):
        for name in ("top_5", "hundred_odds",
                     "thousand_odds", "twenty_thousand_odds",
                     "defensible_10", "match_result_10",
                     "top_3_slip_score", "top_5_slip_score",
                     "top_8_slip_score", "non_under_three",
                     "verified_three", "plus_line_away_five"):
            self.assertNotIn(name, self.cats)
            self.assertIn(name, self.cfg["retired"])

    def test_shadow_flags(self):
        # Test-change-reason: xG 10 and the non-senior slip were
        # ordered live and both sit in the no-shadow ledger, so
        # neither must read shadow.
        self.assertFalse(self.cats["xg_10"].get("shadow"))
        self.assertFalse(self.cats["nonsenior"].get("shadow"))

    def test_rank_keys(self):
        self.assertEqual(self.cats["banker_treble"]["rank_key"],
                         "confidence")
        self.assertEqual(self.cats["value_picks"]["rank_key"], "edge")
        self.assertEqual(self.cats["lottery_ticket"]["rank_key_legacy"],
                         "combined_score")

    def test_caps(self):
        for cat in self.cfg["categories"]:
            self.assertLessEqual(cat["max_legs"], 50, cat["name"])
        self.assertEqual(self.cats["long_100"]["build"]["cap"], 30)

if __name__ == "__main__":
    unittest.main()
