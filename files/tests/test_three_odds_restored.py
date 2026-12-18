import json
import os
import unittest

FILES = os.path.join(os.path.dirname(__file__), "..")


class TestThreeOddsRestored(unittest.TestCase):
    def test_category_present_over15_only(self):
        cfg = json.load(open(os.path.join(FILES, "slips_config.json")))
        self.assertIn("three_odds", cfg["approved_slips"])
        self.assertEqual(cfg["global"]["board_order"][0], "three_odds")
        cat = [c for c in cfg["categories"] if c["name"] == "three_odds"]
        self.assertEqual(len(cat), 1)
        cat = cat[0]
        self.assertEqual(cat["display"], "3 odds")
        self.assertEqual(cat["build"]["pool_source"], "tier1_calibrated_pool")
        self.assertEqual(cat["build"]["product_floor"], 3.0)
        self.assertEqual(cat["build"]["ceiling"], 4.0)
        self.assertTrue(cat["build"]["exclude_thin_data"])
        self.assertIn("Over 1.5 goals only", cat["note"])

    def test_wiring_lists_include_it(self):
        import run_checklist
        import build_telegram_codes_message as tg
        self.assertIn("3 odds", run_checklist.APPROVED_CATEGORIES)
        self.assertIn("3 odds", tg.CATEGORY_ORDER)


if __name__ == "__main__":
    unittest.main()


class TestTier1Agreement(unittest.TestCase):
    def test_evaluated_leg_not_in_board_pool_agrees(self):
        import slip_builder
        import slip_eligibility
        cfg = slip_builder.load_config(
            os.path.join(FILES, "slips_config.json"))
        leg = {"eventId": "sr:match:1", "market": "Over/Under",
               "outcome": "Over 1.5", "odds": 1.40,
               "sourced_from": "tier1_calibrated_pool",
               "evaluated_not_selected": True}
        built = {"three_odds": {"legs": [leg]}}
        self.assertTrue(slip_eligibility.assert_eligibility_agreement(
            built, [], cfg))
