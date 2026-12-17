import unittest
from oracle_adopt import market_anchored_cap, data_tier, corroboration_count, unique_pick_scoreboard, paired_grading

class OracleAdopt(unittest.TestCase):
    def test_cap(self):
        self.assertAlmostEqual(market_anchored_cap(0.60, 0.55, 10), 0.57)
        self.assertAlmostEqual(market_anchored_cap(0.60, 0.55, 80), 0.60)
        self.assertAlmostEqual(market_anchored_cap(0.50, None, 0), 0.50)
    def test_tier_corr(self):
        self.assertEqual(data_tier(80), "A"); self.assertEqual(data_tier(50), "B"); self.assertEqual(data_tier(1), "C")
        self.assertEqual(corroboration_count({"previews_found": 1, "fd_covered": 1}), 2)
    def test_scoreboard_dedupe(self):
        p = [{"eventId": 1, "market": "1X2", "outcome": "H", "odds": 2.0, "result": "win"}] * 3
        s = unique_pick_scoreboard(p)
        self.assertEqual(s["total"]["graded"], 1); self.assertEqual(s["total"]["hit_rate"], 1.0)
    def test_paired(self):
        o = [{"eventId": 1, "market": "A", "outcome": "x", "odds": 2.0, "result": "win"}]
        g = [{"eventId": 1, "market": "B", "outcome": "y", "odds": 2.0, "result": "loss"}]
        self.assertEqual(paired_grading(o, g)["buckets"]["oracle_hit_goat_loss"], 1)

if __name__ == "__main__":
    unittest.main()
