"""Strategy slips 17 Dec 2026: Goal Rush is the goals slip, 8 legs."""
import json, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import slip_builder as sb

CFG = os.path.join(os.path.dirname(__file__), "..", "slips_config.json")

class TestGoalRush(unittest.TestCase):
    def setUp(self):
        self.cfg = sb.load_config(CFG)
        self.cats = {c["name"]: c for c in self.cfg["categories"]}

    def test_total_slips(self):
        # Test-change-reason: Peter retired six categories on
        # 23 Dec 2026 at 18:22 WAT, leaving twenty-one active,
        # then added five Best 40 categories 28 Dec 2026 for
        # twenty-six active in total.
        self.assertEqual(len(self.cfg["approved_slips"]), 26)
        self.assertIn("goal_rush", self.cfg["approved_slips"])
        self.assertEqual(self.cats["goal_rush"]["display"], "Goal Rush")
        self.assertEqual(self.cats["goal_rush"]["max_legs"], 8)

    def test_goals_definition(self):
        b = self.cats["goal_rush"]["build"]
        self.assertEqual(b["kind"], "top_n")
        self.assertEqual(b["n"], 8)
        self.assertEqual(b["family"], "goals")
        self.assertTrue(b["exclude_thin_data"])
        self.assertEqual(
            set(b["best_line_families"]),
            {"totals", "team_totals", "btts", "goal_bounds"})

    def test_goals_rich_active_only_goal_rush(self):
        g = self.cfg["global"]["goals_rich"]
        self.assertFalse(g["shadow"])
        self.assertTrue(sb._goals_rich_promoted(g, "goal_rush"))
        self.assertFalse(sb._goals_rich_promoted(g, "value_picks"))

    def test_steady_2_band(self):
        b = self.cats["steady_2"]["build"]
        self.assertEqual((b["target"], b["ceiling"]), (2.0, 3.0))
        # Audit 18 Dec 2026: Steady 2 is exactly 2 legs.
        self.assertEqual((b["min_legs"], b["cap"]), (2, 2))

if __name__ == "__main__":
    unittest.main()
