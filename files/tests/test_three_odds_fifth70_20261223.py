"""3 odds fifth-leg floor 70 and reserve order, 23 Dec 2026.

Evidence: the clean five-leg combination that could reach the
band had a weakest leg at 73.8 percent, so the old 75 percent
fifth-leg floor emptied both rollovers. The floor is 70 now.
Every other fence stands: below 70 still blocks, and the joint
floor still skips a weak day. Overlap reserve takes three_odds
explicitly first, before Enhanced and every other clean slip.
"""
import copy
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import slip_builder  # noqa: E402
import three_odds_enhanced  # noqa: E402
import three_odds_optimizer as opt  # noqa: E402

CFG = json.load(open(os.path.join(FILES, "slips_config.json")))
CATS = {c["name"]: c for c in CFG["categories"]}
BUILD = {"target": 3.0, "ceiling": 4.0, "cap": 5,
         "joint_floor": 0.25, "fifth_key": "p_model_pct"}


def leg(eid, p_model, odds=1.25):
    return {"eventId": eid, "ft_over15_odds": odds, "odds": odds,
            "c_hat": 80.0, "p_model_pct": p_model,
            "p_market_pct": 77.0, "league": "Test League",
            "kickoff_wat": "2027-12-12T21:00:00+01:00",
            "market": "Over/Under", "outcome": "Over 1.5",
            "specifier": "total=1.5", "thin_data": False}


def pool(weakest):
    # Only all five legs reach the band: 1.25^4 = 2.44, 1.25^5 = 3.05.
    return [leg("a", 80.0), leg("b", 80.0), leg("c", 80.0),
            leg("d", 80.0), leg("e", weakest)]


class TestFifthFloor70(unittest.TestCase):
    def test_config_and_defaults_are_70(self):
        for name in ("three_odds", "three_odds_enhanced"):
            self.assertEqual(
                CATS[name]["build"]["fifth_min"], 70.0, name)
        self.assertEqual(opt.DEFAULTS["fifth_min"], 70.0)

    def test_weakest_73_8_fills_both_rollovers(self):
        for name in ("three_odds", "three_odds_enhanced"):
            result = opt.optimize(pool(73.8), CATS[name]["build"])
            self.assertTrue(result["book"], (name, result))
            self.assertEqual(result["leg_count"], 5, name)
            self.assertGreaterEqual(result["product"], 3.0, name)
            self.assertLess(result["product"], 4.0, name)

    def test_default_fallbacks_accept_73_8(self):
        # No fifth_min anywhere: optimizer default, Enhanced
        # fallback and slip_builder fallback all read 70.
        result = opt.optimize(pool(73.8), BUILD)
        self.assertTrue(result["book"], result)
        enhanced = three_odds_enhanced.accumulate_shadow(
            pool(73.8), dict(BUILD))
        self.assertEqual(len(enhanced["legs"]), 5, enhanced)
        self.assertTrue(enhanced["band_reached"], enhanced)
        build = dict(BUILD, joint_input="p_model",
                     product_floor=3.0)
        acc = slip_builder._tier1_accumulate(pool(73.8), build)
        self.assertTrue(acc["book"], acc)
        self.assertEqual(len(acc["legs"]), 5, acc)

    def test_below_70_still_blocks(self):
        result = opt.optimize(pool(69.9), BUILD)
        self.assertFalse(result["book"], result)
        self.assertEqual(result["legs"], [])
        enhanced = three_odds_enhanced.accumulate_shadow(
            pool(69.9), dict(BUILD))
        self.assertEqual(len(enhanced["legs"]), 4, enhanced)
        self.assertFalse(enhanced["band_reached"], enhanced)

    def test_joint_floor_still_blocks(self):
        # Every leg clears 70 and the band is reached, but the
        # joint 0.738^5 = 21.9 percent sits below the 25 floor.
        weak = [leg(eid, 73.8) for eid in "abcde"]
        result = opt.optimize(weak, BUILD)
        self.assertFalse(result["book"], result)
        self.assertEqual(result["legs"], [])
        self.assertIn("weak day skipped",
                      " ".join(result["failed_tests"]))


class TestReserveOrder(unittest.TestCase):
    def test_three_odds_reserves_before_core_enhanced_exempt(self):
        # Cap one makes core reserve order visible. Three Odds
        # reserves before other core. Enhanced is optional and
        # exempt from the overlap cap after Peter decision on
        # 23 Dec 2026, so it keeps its legs without spending
        # core appearances. Exact duplicate dedup still binds
        # it in the full builder.
        cfg = copy.deepcopy(CFG)
        cfg.setdefault("global", {})["overlap_cap"] = {"cap": 1}
        built = {
            "three_odds_enhanced": {
                "legs": [leg("a", 80.0), leg("b", 80.0)],
                "notes": []},
            "three_odds": {
                "legs": [leg(eid, 80.0) for eid in "abcde"],
                "notes": []},
            "steady_5": {
                "legs": [leg(eid, 80.0) for eid in "abcde"],
                "notes": []},
        }
        slip_builder.apply_overlap_cap(
            built, cfg, eligible=[], verdicts=[])
        self.assertEqual(
            [row["eventId"] for row in built["three_odds"]["legs"]],
            list("abcde"))
        self.assertEqual(
            [row["eventId"] for row in
             built["three_odds_enhanced"]["legs"]], ["a", "b"])


if __name__ == "__main__":
    unittest.main()
