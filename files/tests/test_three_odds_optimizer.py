"""Seeded proof for the 3 odds hit-rate optimizer (20 Dec 2026).

Fewer legs win, thin and filler rejected, weak day skipped,
agreement ranking, no-agreement clean slip passes,
price gap rejected, dropped leg no replacement,
scoring by leg count. No network, no booking.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import three_odds_optimizer as opt  # noqa: E402

BUILD = {"target": 3.0, "ceiling": 4.0, "cap": 5,
         "joint_floor": 0.25, "fifth_key": "p_model_pct",
         "fifth_min": 75.0}


def leg(eid, odds, c_hat, p_model=None, p_market=None, **extra):
    row = {"eventId": eid, "ft_over15_odds": odds, "c_hat": c_hat,
           "p_model_pct": p_model if p_model is not None else c_hat,
           "p_market_pct": p_market if p_market is not None
           else round(100.0 / odds - 3.0, 1),
           "league": "Test League", "kickoff_wat": "20:00"}
    row.update(extra)
    return row


class OptimizerTests(unittest.TestCase):
    def test_fewer_legs_win_at_same_total_odds(self):
        # Three legs at 1.45 reach 3.05 with joint 0.72^3 = 37.3%.
        # Five legs at 1.25 reach 3.05 with joint 0.80^5 = 32.8%.
        pool = [leg("a%d" % i, 1.45, 72.0) for i in range(3)]
        pool += [leg("b%d" % i, 1.25, 80.0) for i in range(5)]
        result = opt.optimize(pool, BUILD)
        self.assertTrue(result["book"], result)
        self.assertEqual(result["leg_count"], 3)
        self.assertGreaterEqual(result["product"], 3.0)
        self.assertLess(result["product"], 4.0)
        self.assertAlmostEqual(result["joint_c_hat"], 0.3732, places=3)
        self.assertIsNotNone(result["one_in_n"])
        self.assertIsNotNone(result["ev"])
        self.assertIsNotNone(result["implied"])

    def test_thin_and_filler_rejected_never_padded(self):
        pool = [leg("clean1", 1.45, 72.0), leg("clean2", 1.45, 72.0),
                leg("thin1", 1.45, 90.0, thin_data=True),
                leg("gate1", 1.45, 90.0, slip_eligible=False),
                leg("audit1", 1.45, 90.0, audit_blocked=True)]
        result = opt.optimize(pool, BUILD)
        self.assertFalse(result["book"])
        self.assertEqual(result["legs"], [])
        self.assertEqual(result["rejected"]["thin_data"], 1)
        self.assertEqual(result["rejected"]["gate_blocked"], 1)
        self.assertEqual(result["rejected"]["audit_blocked"], 1)
        self.assertIn("never padded", result["failed_tests"][0])

    def test_weak_day_skipped_no_code(self):
        pool = [leg("w%d" % i, 1.45, 60.0) for i in range(4)]
        result = opt.optimize(pool, BUILD)
        self.assertFalse(result["book"])
        self.assertEqual(result["legs"], [])
        self.assertIn("weak day skipped", result["failed_tests"][0])
        self.assertEqual(len(result["would_be"]), 3)

    def test_agreement_ranking_breaks_tie(self):
        # Test-change-reason: booked minimum 3, Option A. Clean legs
        # carry 72.0 confidence so the triple clears the 25 percent
        # joint floor; 62.0 cubed is 23.8 percent and correctly
        # refuses to book.
        # Two identical triples reach the band; agreement picks
        # its triple and the chosen slip carries the badge.
        pool = [leg("x%d" % i, 1.45, 72.0) for i in range(3)]
        pool += [leg("y%d" % i, 1.45, 72.0) for i in range(3)]
        result = opt.optimize(pool, BUILD,
                              agreement_ids={"y0", "y1", "y2"})
        self.assertTrue(result["book"], result)
        ids = {row["eventId"] for row in result["legs"]}
        self.assertEqual(ids, {"y0", "y1", "y2"})
        self.assertTrue(all(row["optimizer_agreement"]
                            for row in result["legs"]))


    def test_no_agreement_clean_slip_passes(self):
        # Peter, 20 Dec 2026: Arbiter agreement is valid evidence,
        # never compulsory. A GOAT-only clean slip books with no
        # agreement data at all, and a disagreed clean leg stays
        # eligible; agreement only ranks higher all else equal.
        pool = [leg("g%d" % i, 1.45, 72.0) for i in range(3)]
        result = opt.optimize(pool, BUILD)
        self.assertTrue(result["book"], result)
        self.assertEqual(result["leg_count"], 3)
        self.assertFalse(any(row["optimizer_agreement"]
                             for row in result["legs"]))
        disagreed = opt.optimize(
            pool, BUILD, agreement_ids={"someone_else"})
        self.assertTrue(disagreed["book"], disagreed)
        self.assertEqual(
            {row["eventId"] for row in disagreed["legs"]},
            {"g0", "g1", "g2"})

    def test_price_gap_rejected(self):
        pool = [leg("gap1", 1.45, 95.0, p_market=60.0),
                leg("c1", 1.45, 72.0), leg("c2", 1.45, 72.0),
                leg("c3", 1.45, 72.0)]
        result = opt.optimize(pool, BUILD)
        self.assertTrue(result["book"], result)
        self.assertEqual(
            result["rejected"]["price_gap_quarantine"], 1)
        self.assertNotIn("gap1",
                         {row["eventId"] for row in result["legs"]})

    def test_goal_rich_priority_inside_clean_pool(self):
        # Test-change-reason: booked minimum 3, Option A. Clean
        # legs carry 72.0 confidence for the joint floor reason
        # stated in the agreement test above.
        pool = [leg("low%d" % i, 1.45, 72.0) for i in range(3)]
        pool += [leg("rich%d" % i, 1.45, 72.0) for i in range(3)]
        pool += [leg("thinrich", 1.74, 99.0, thin_data=True)]
        priority = lambda row: (0, "tier_a", "") if row[
            "eventId"].startswith("rich") else (4, "low", "")
        result = opt.optimize(pool, BUILD, priority_fn=priority)
        self.assertTrue(result["book"], result)
        self.assertEqual({row["eventId"] for row in result["legs"]},
                         {"rich0", "rich1", "rich2"})

    def test_dropped_leg_no_replacement(self):
        legs = [leg("d1", 1.45, 72.0), leg("d2", 1.45, 72.0),
                leg("d3", 1.45, 72.0)]
        result = opt.recheck_drop(legs, {"d2"}, BUILD)
        self.assertFalse(result["book"])
        self.assertEqual(result["legs"], [])
        self.assertEqual(len(result["would_be"]), 2)
        self.assertIn("no replacement", result["failed_tests"][0])

    def test_score_by_leg_count(self):
        rows = [
            {"leg_count": 3, "claimed_joint": 0.37, "result": "W"},
            {"leg_count": 3, "claimed_joint": 0.37, "result": "L"},
            {"leg_count": 5, "claimed_joint": 0.33, "result": "L"},
            {"leg_count": 5, "claimed_joint": 0.33, "result": "L"},
            {"leg_count": 5, "claimed_joint": 0.33, "result": "P"},
        ]
        scored = opt.score_by_leg_count(rows)
        self.assertEqual(scored[3]["hit_pct"], 50.0)
        self.assertEqual(scored[3]["claimed_pct"], 37.0)
        self.assertEqual(scored[5]["hit_pct"], 0.0)
        self.assertEqual(scored[5]["slips"], 2)


if __name__ == "__main__":
    unittest.main()
