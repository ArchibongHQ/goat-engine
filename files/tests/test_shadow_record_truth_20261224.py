import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from market_register import classify_market, is_under_direction
import promotion_bars
import shadow_market_pricing as smp


GRID = [[0.10, 0.10, 0.05],
        [0.10, 0.20, 0.10],
        [0.05, 0.10, 0.20]]
# H1 grid concentrated on 1-0, H2 grid on 0-1.
H1 = [[0.0, 0.0], [1.0, 0.0]]
H2 = [[0.0, 1.0], [0.0, 0.0]]
TENSOR = {(1, 0, 0, 1): 1.0}


def event():
    return {"eventId": "sr:match:1", "odds": {"markets": [
        {"name": "Exact Goals", "specifier": "variant=sr:exact_goals:3+",
         "status": 0, "outcomes": {"0": 9.0, "1": 4.0, "2": 3.0,
                                   "3+": 2.5}},
        {"name": "Home Team Exact Goals", "status": 0,
         "outcomes": {"0": 3.0, "1": 2.5, "2": 4.0, "3+": 9.0}},
        {"name": "1st Half - Multigoals", "status": 0,
         "outcomes": {"No goal": 5.0, "1-2": 1.8, "4+": 20.0}},
        {"name": "Odd/Even", "status": 0,
         "outcomes": {"Odd": 1.9, "Even": 1.9}},
        {"name": "HT Home Total Odd/Even", "status": 0,
         "outcomes": {"Odd": 1.9, "Even": 1.9}},
        {"name": "Winning Margin", "status": 0,
         "outcomes": {"Home by 1": 4.0, "Home by 2": 6.0,
                      "Home by 3+": 15.0, "Draw": 3.5,
                      "Away by 1": 4.5, "Away by 2": 8.0,
                      "Away by 3+": 20.0}},
        {"name": "Which Team To Score", "status": 0,
         "outcomes": {"None": 9.0, "Only Home": 3.5,
                      "Only Away": 4.0, "Both teams": 1.8}},
        {"name": "1X2 & GG/NG", "status": 0,
         "outcomes": {"Home & yes": 3.0, "Home & no": 5.0,
                      "Draw & yes": 6.0, "Draw & no": 8.0,
                      "Away & yes": 4.0, "Away & no": 6.0}},
        {"name": "DC & 1st Half Both Teams Score", "status": 0,
         "outcomes": {"Home/Draw & Yes": 4.0, "Home/Draw & No": 1.5,
                      "Home/Away & Yes": 3.5, "Home/Away & No": 1.6,
                      "Draw/Away & Yes": 4.5,
                      "Draw/Away & No": 1.4}},
        {"name": "Smart Combo", "specifier": "id=abc", "status": 0,
         "outcomes": {"Home / Over 1.5 / GG": 3.0}},
        {"name": "Smart Combo", "specifier": "id=def", "status": 0,
         "outcomes": {"Home / Over 1.5 / NG": 3.0}},
        {"name": "Home Team Total Corners", "specifier": "total=5.5",
         "status": 0, "outcomes": {"Over 5.5": 1.9, "Under 5.5": 1.9}},
        {"name": "Correct Score", "status": 0,
         "outcomes": {"1:0": 8.0, "0:0": 9.0}},
        {"name": "Home To Score In Both Halves", "status": 0,
         "outcomes": {"Yes": 4.0, "No": 1.25}},
    ]}}


class ClassificationTruthTest(unittest.TestCase):
    def test_team_both_halves_is_not_player_prop(self):
        for name in ("Home To Score In Both Halves",
                     "Away To Score In Both Halves"):
            cls = classify_market(name)
            self.assertEqual(cls["family"], "both_halves", name)
            self.assertEqual(cls["stage"], "selectable", name)
        self.assertTrue(is_under_direction(
            "Home To Score In Both Halves", "No"))
        self.assertFalse(is_under_direction(
            "Home To Score In Both Halves", "Yes"))

    def test_smart_combo_is_shadow_combo_and_ng_under_banned(self):
        cls = classify_market("Smart Combo")
        self.assertEqual((cls["family"], cls["stage"]),
                         ("combos", "shadow"))
        self.assertTrue(is_under_direction(
            "Smart Combo", "Home / Over 1.5 / NG"))
        self.assertTrue(is_under_direction(
            "Smart Combo", "Away / Under 2.5"))
        self.assertFalse(is_under_direction(
            "Smart Combo", "Home / Over 1.5 / GG"))

    def test_low_exact_and_none_are_under_direction(self):
        self.assertTrue(is_under_direction("Exact Goals", "0"))
        self.assertTrue(is_under_direction("Multigoals", "No goal"))
        self.assertTrue(is_under_direction(
            "Which Team To Score", "None"))
        self.assertFalse(is_under_direction("Exact Goals", "2"))
        self.assertFalse(is_under_direction(
            "Both Halves Under X.5", "No"))
        self.assertTrue(is_under_direction(
            "Both Halves Under X.5", "Yes"))


class ShadowPricingTest(unittest.TestCase):
    def rows(self):
        return smp.build_shadow_rows(
            event(), ft_grid=GRID, h1_grid=H1, h2_grid=H2,
            tensor=TENSOR, date="2026-12-24")

    def find(self, rows, market, outcome):
        return next(r for r in rows if r["market"] == market
                    and r["outcome"] == outcome)

    def test_exact_variant_dimensions_price_from_right_grid(self):
        rows = self.rows()
        # FT total exactly 2: cells (0,2)(1,1)(2,0) = .05+.20+.05
        self.assertAlmostEqual(
            self.find(rows, "Exact Goals", "2")["p"], 0.30)
        # Home exactly 1: row 1 sum = .40, not FT total 1 (.30)
        self.assertAlmostEqual(
            self.find(rows, "Home Team Exact Goals", "1")["p"], 0.40)
        # H1 multigoals 1-2 from H1 grid (1-0 certain)
        self.assertAlmostEqual(
            self.find(rows, "1st Half - Multigoals", "1-2")["p"], 1.0)
        # HT home odd from H1 grid, not FT grid
        self.assertAlmostEqual(
            self.find(rows, "HT Home Total Odd/Even", "Odd")["p"], 1.0)
        self.assertAlmostEqual(
            self.find(rows, "Which Team To Score", "Only Home")["p"],
            0.15)
        self.assertAlmostEqual(
            self.find(rows, "Winning Margin", "Home by 1")["p"], 0.20)
        self.assertAlmostEqual(
            self.find(rows, "1X2 & GG/NG", "Home & yes")["p"], 0.10)
        # DC home/draw (FT 1-1) and H1 BTTS no (H1 1-0): tensor joint
        self.assertAlmostEqual(
            self.find(rows, "DC & 1st Half Both Teams Score",
                      "Home/Draw & No")["p"], 1.0)
        smart = [r for r in rows if r["market"] == "Smart Combo"]
        self.assertAlmostEqual(
            next(r for r in smart if "GG" in r["outcome"])["p"], 0.10)
        self.assertTrue(
            next(r for r in smart if "NG" in r["outcome"])
            ["banned_direction"])

    def test_shadow_rows_never_selectable_and_record_only_absent(self):
        rows = self.rows()
        self.assertTrue(rows)
        self.assertTrue(all(r["track"] == "shadow" for r in rows))
        self.assertTrue(all(r["selectable"] is False for r in rows))
        self.assertFalse(any(r["market"] == "Correct Score"
                             for r in rows))
        self.assertFalse(any("To Score In Both Halves" in r["market"]
                             for r in rows))
        corners = self.find(rows, "Home Team Total Corners", "Over 5.5")
        self.assertIsNone(corners["p"])
        self.assertIn("negative-binomial", corners["unpriced_reason"])

    def test_missing_half_basis_is_named_not_invented(self):
        rows = smp.build_shadow_rows(event(), ft_grid=GRID)
        row = self.find(rows, "1st Half - Multigoals", "1-2")
        self.assertIsNone(row["p"])
        self.assertIn("half", row["unpriced_reason"])
        joint = self.find(rows, "DC & 1st Half Both Teams Score",
                          "Home/Draw & No")
        self.assertIsNone(joint["p"])
        self.assertIn("joint", joint["unpriced_reason"])

    def test_settlement_grades_shadow_rows(self):
        rows = self.rows()
        settled = smp.settle_shadow_rows(
            rows, ht_home=1, ht_away=0, ft_home=1, ft_away=1)
        self.assertEqual(
            self.find(settled, "Exact Goals", "2")["outcome_grade"],
            "win")
        self.assertEqual(
            self.find(settled, "Exact Goals", "0")["outcome_grade"],
            "loss")
        self.assertEqual(
            self.find(settled, "Home Team Total Corners", "Over 5.5")
            ["outcome_grade"], None)


class PromotionGateTest(unittest.TestCase):
    def test_shadow_families_have_registered_bars(self):
        registry = promotion_bars.load()
        self.assertEqual(promotion_bars.check_registry(registry), [])
        ids = {b["id"] for b in registry["bars"]}
        for bar_id in ("exact-goals", "odd-even", "winning-margin",
                       "which-team-to-score", "combos",
                       "shots-on-target", "corners-nb"):
            self.assertIn(bar_id, ids)
        for bar in registry["bars"]:
            if bar["id"] in ("exact-goals", "odd-even",
                             "winning-margin", "which-team-to-score",
                             "combos", "shots-on-target"):
                self.assertGreaterEqual(bar["min_days"], 7)
                self.assertGreaterEqual(bar["min_paired_picks"], 3000)
                self.assertTrue(bar["clv_secondary"])
                self.assertTrue(bar["doctrine_change"])

    def test_promotion_evaluation_fails_closed_and_never_auto(self):
        rows = []
        for day in range(1, 9):
            for i in range(500):
                rows.append({
                    "family": "exact_goals", "track": "shadow",
                    "date": "2026-12-%02d" % day, "p": 0.9,
                    "fair_prob": 0.5, "odds": 1.5,
                    "outcome_grade": "win" if i % 10 else "loss",
                    "banned_direction": False})
        result = smp.promotion_evaluation(
            rows, "exact_goals", owner_approved=False,
            clv_coverage=0.9, clv_mean=0.01, family_share=0.2)
        self.assertFalse(result["promotable"])
        self.assertTrue(any("owner" in r for r in result["reasons"]))
        self.assertEqual(result["action"], "owner_decision_required")
        thin = smp.promotion_evaluation(
            rows[:10], "exact_goals", owner_approved=True,
            clv_coverage=0.9, clv_mean=0.01, family_share=0.2)
        self.assertFalse(thin["promotable"])


class StoryWiringTest(unittest.TestCase):
    def test_attach_shadow_rows_to_verdict(self):
        import story_selector
        verdict = {}
        story_selector.attach_shadow_market_rows(
            verdict, event(), GRID, TENSOR)
        summary = verdict["shadow_market_summary"]
        self.assertEqual(summary["selectable"], 0)
        self.assertGreater(summary["priced"], 0)
        self.assertTrue(all(
            r["selectable"] is False
            for r in verdict["shadow_market_rows"]))
        self.assertIn("exact_goals", summary["by_family"])


if __name__ == "__main__":
    unittest.main()
