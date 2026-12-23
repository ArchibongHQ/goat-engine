"""Root-cause regressions, 17 Dec 2026 Lottery probe (Peter: get all
issues fixed). Market id 864/92 are groups of named markets sharing
id+specifier+outcome desc; identity must include market name."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import leg_parity
import p0_live
import refresh_selection_odds as rso

GROUP = {"data": {"markets": [
    {"id": 864, "name": "Draw Or Any Clean Sheet", "specifier": "",
     "outcomes": [{"desc": "Yes", "odds": 1.24},
                  {"desc": "No", "odds": 3.60}]},
    {"id": 864, "name": "Away Team Clean Sheet", "specifier": "",
     "outcomes": [{"desc": "Yes", "odds": 2.30},
                  {"desc": "No", "odds": 1.55}]},
    {"id": 92, "name": "Away O/U", "specifier": "total=1.5",
     "outcomes": [{"desc": "Over 1.5", "odds": 1.69},
                  {"desc": "Under 1.5", "odds": 2.05}]},
    {"id": 92, "name": "Home O/U", "specifier": "total=1.5",
     "outcomes": [{"desc": "Over 1.5", "odds": 3.10},
                  {"desc": "Under 1.5", "odds": 1.32}]},
]}}
# Home O/U listed after Away: first-match by id+spec+desc would still
# hit Away here, so reorder in the Wisla case below via reversed list.


class TestLotteryRootCauses(unittest.TestCase):
    def test_refresh_price_name_exact_clean_sheet(self):
        book = {"market_id": "864", "market_name": "Away Team Clean Sheet",
                "specifier": "", "selection_desc": "Yes"}
        self.assertTrue(rso.find_price(GROUP, book) == 2.30)

    def test_refresh_price_name_exact_team_total(self):
        payload = {"data": {"markets": list(reversed(GROUP["data"]["markets"]))}}
        book = {"market_id": "92", "market_name": "Away O/U",
                "specifier": "total=1.5", "selection_desc": "Over 1.5"}
        self.assertTrue(rso.find_price(payload, book) == 1.69)

    def test_refresh_implied_name_exact(self):
        book = {"market_id": "864", "market_name": "Away Team Clean Sheet",
                "specifier": "", "selection_desc": "Yes"}
        imp = rso.find_market_implied(GROUP, book)
        self.assertTrue(imp is not None and 35.0 < imp < 45.0)

    def test_p0_market_odds_name_exact(self):
        event = {"odds": {"markets": [
            {"id": "864", "name": "Draw Or Any Clean Sheet", "specifier": "",
             "outcomes": {"Yes": 1.24, "No": 3.60}},
            {"id": "864", "name": "Away Team Clean Sheet", "specifier": "",
             "outcomes": {"Yes": 2.30, "No": 1.55}}]}}
        verdict = {"market_id": "864", "market": "Away Team Clean Sheet",
                   "specifier": "", "outcome": "Yes"}
        odds, idx = p0_live._market_odds(event, verdict)
        self.assertTrue(odds[idx] == 2.30)


    def _leg(self, **kw):
        leg = {"market": "Away Team Clean Sheet", "outcome": "Yes",
               "odds": 2.30, "c_hat": 55.0, "confidence": 55.0,
               "lb_ev": -0.10, "implied_prob": 40.0, "thin_data": False,
               "story_exact_match": True, "story_aligned_fallthrough": False}
        leg.update(kw)
        return leg

    def test_lottery_thin_excluded_at_admission(self):
        self.assertFalse(leg_parity.slip_admission_ok(
            "lottery_ticket", self._leg(thin_data=True)))

    def test_lottery_unaligned_labelled_not_excluded(self):
        # Peter, 23 Dec 2026: story disagreement labels the
        # Lottery leg; sanity fences still decide admission.
        self.assertTrue(leg_parity.slip_admission_ok(
            "lottery_ticket",
            self._leg(story_exact_match=False,
                      story_aligned_fallthrough=False,
                      story_disagrees=True)))

    def test_lottery_short_price_excluded_at_admission(self):
        self.assertFalse(leg_parity.slip_admission_ok(
            "lottery_ticket", self._leg(odds=1.02, c_hat=95.5,
                                   implied_prob=98.0, lb_ev=-0.08)))

    def test_lottery_config_matches_built_behaviour(self):
        path = os.path.join(os.path.dirname(__file__), "..",
                            "slips_config.json")
        cfg = json.load(open(path))
        cats = cfg["categories"] if isinstance(cfg, dict) else cfg
        lot = [c for c in cats if c.get("name") == "lottery_ticket"][0]
        build = lot["build"]
        self.assertTrue(build.get("exclude_thin_data") is True)
        self.assertFalse(build.get("quota"), "40 is a target from eligible pool, never padded")
        self.assertTrue(build.get("shortfall_when_short") is True)
        self.assertTrue("thin" in lot["note"].lower())



if __name__ == "__main__":
    unittest.main()
