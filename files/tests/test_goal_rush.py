"""Peter 13 Dec 2026: goals-rich active on 3 odds; Goal Rush duplicate max50."""
import json, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import slip_builder as sb

CFG = os.path.join(os.path.dirname(__file__), "..", "slips_config.json")

class TestGoalRush(unittest.TestCase):
    def setUp(self):
        self.cfg = sb.load_config(CFG)
        self.cats = {c["name"]: c for c in self.cfg["categories"]}

    def test_total_slips_plus_one(self):
        self.assertEqual(len(self.cfg["approved_slips"]), 14)
        self.assertIn("goal_rush", self.cfg["approved_slips"])
        self.assertEqual(self.cats["goal_rush"]["display"], "Goal Rush")
        self.assertEqual(self.cats["goal_rush"]["max_legs"], 50)

    def test_duplicate_methodology(self):
        a, b = self.cats["three_odds"]["build"], self.cats["goal_rush"]["build"]
        for k in ("kind", "pool", "pool_source", "band_cap", "admit_band_c",
                  "exclude_thin_data", "strict_tier", "joint_input"):
            self.assertEqual(a[k], b[k], k)
        self.assertEqual(b["cap"], 50)
        self.assertTrue(b["no_band_stop"])

    def test_goals_rich_active_only_three_odds_and_rush(self):
        g = self.cfg["global"]["goals_rich"]
        self.assertFalse(g["shadow"])
        self.assertTrue(sb._goals_rich_promoted(g, "three_odds"))
        self.assertTrue(sb._goals_rich_promoted(g, "goal_rush"))
        self.assertFalse(sb._goals_rich_promoted(g, "top_5"))

    def test_rush_accumulates_past_band_to_cap_not_quota(self):
        ranked = [{"eventId": str(i), "ft_over15_odds": 1.30,
                   "p_model_pct": 80.0, "p_model": 0.80, "c_hat": 80.0}
                  for i in range(60)]
        build = dict(self.cats["goal_rush"]["build"])
        acc = sb._tier1_accumulate(ranked, build)
        self.assertEqual(len(acc["legs"]), 50)  # max, pool had 60
        acc2 = sb._tier1_accumulate(ranked[:7], build)
        self.assertEqual(len(acc2["legs"]), 7)  # not quota: short pool ships short
        self.assertTrue(acc2["book"])

    def test_three_odds_unchanged_band(self):
        ranked = [{"eventId": str(i), "ft_over15_odds": 1.30,
                   "p_model_pct": 80.0, "p_model": 0.80, "c_hat": 80.0}
                  for i in range(60)]
        acc = sb._tier1_accumulate(ranked, dict(self.cats["three_odds"]["build"]))
        self.assertLessEqual(len(acc["legs"]), 5)
        self.assertLess(acc["product"], 4.0)

if __name__ == "__main__":
    unittest.main()
