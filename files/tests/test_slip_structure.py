"""Slip structure under strategy slips (17 Dec 2026).

Test-change-reason: Tier 1 calibrated pool, composite and Top 5
structure tests encoded the retired board. Band, family and
guardrail behaviour is covered in test_strategy_slips.py; this file
pins structure: order, bands, family definitions, rename.
"""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import slip_builder as sb

class TestStructure(unittest.TestCase):
    def setUp(self):
        self.cfg = sb.load_config()
        self.cats = {c["name"]: c for c in self.cfg["categories"]}

    def test_board_order_matches_approved(self):
        self.assertEqual(self.cfg["global"]["board_order"],
                         self.cfg["approved_slips"])

    def test_bands(self):
        want = {"steady_2": (2.0, 3.0, 3, 5),
                "steady_5": (5.0, 10.0, 5, 8),
                "bold_10": (10.0, 20.0, 8, 12),
                "bold_20": (20.0, 50.0, 10, 16),
                "long_50": (50.0, 100.0, 14, 20),
                "long_100": (100.0, None, 18, 30)}
        for name, (floor, ceil, min_legs, cap) in want.items():
            b = self.cats[name]["build"]
            self.assertEqual(b["target"], floor, name)
            self.assertEqual(b["ceiling"], ceil, name)
            self.assertEqual(b["min_legs"], min_legs, name)
            self.assertEqual(b["cap"], cap, name)
            self.assertTrue(b["exclude_thin_data"], name)

    def test_family_definitions(self):
        self.assertEqual(self.cats["corners_10"]["build"]["family"],
                         "corners")
        self.assertEqual(self.cats["halves_10"]["build"]["family"],
                         "halves_goals")
        self.assertEqual(self.cats["clean_sheet"]["build"]["family"],
                         "clean_sheet")
        self.assertEqual(self.cats["goal_rush"]["build"]["n"], 8)

    def test_overnight_early_pass(self):
        self.assertEqual(self.cats["overnight"].get("source"),
                         "early_pass")
        self.assertTrue(self.cats["overnight"].get("never_rebook"))

    def test_rename_achieved(self):
        disp, renamed, _ = sb.achieved_display_name(
            "long_50", 4.73, self.cfg, n_legs=6)
        self.assertTrue(renamed)
        self.assertEqual(disp, "Long 50 (achieved 4.73 odds)")
        disp, renamed, _ = sb.achieved_display_name(
            "corners_10", 9.0, self.cfg, n_legs=4)
        self.assertEqual(disp, "Corners 10 (4 legs)")

    def test_overlap_cap_config(self):
        self.assertEqual(
            self.cfg["global"]["overlap_cap"]["cap"], 3)

if __name__ == "__main__":
    unittest.main()
