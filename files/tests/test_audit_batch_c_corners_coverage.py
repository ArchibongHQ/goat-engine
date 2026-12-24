"""Batch C (F-312/F-313): pricing coverage + NB corners pricing.

Fail-before: corners_pricing / market_coverage do not exist on base and
the batch drivers price corners with plain Poisson on a fixed line set.
"""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import corners_pricing as cp
import market_coverage as mc


def ngr(hf, ha, af, aa, n=5):
    def side(f, a):
        return {"matches_with_data": n,
                "per_match": [{"corners_for": f, "corners_against": a}
                              for _ in range(n)]}
    return {"home": side(hf, ha), "away": side(af, aa)}


class NbModelTest(unittest.TestCase):
    def test_nb_wider_than_poisson_below_mean_line(self):
        # Over a line below the mean: wider spread => lower Over prob.
        mu, line = 10.0, 8.5
        pois = 1 - sum(math.exp(-mu) * mu ** k / math.factorial(k)
                       for k in range(9))
        win, push = cp.nb_over_prob(mu, line)
        self.assertEqual(push, 0.0)
        self.assertLess(win, pois)
        self.assertGreater(win, 0.5)

    def test_nb_fatter_upper_tail(self):
        mu, line = 10.0, 13.5
        pois = 1 - sum(math.exp(-mu) * mu ** k / math.factorial(k)
                       for k in range(14))
        win, _ = cp.nb_over_prob(mu, line)
        self.assertGreater(win, pois)

    def test_whole_line_push(self):
        win, push = cp.nb_over_prob(9.0, 9)
        self.assertGreater(push, 0.05)
        self.assertLess(win + push, 1.0)

    def test_team_expectations_multiplicative_and_venue(self):
        exp = cp.team_expectations(ngr(6, 4, 5, 6))
        self.assertIsNotNone(exp)
        # home wins many, away concedes many => home expectation highest;
        # venue split moves home up / away down, total preserved pre-split.
        self.assertGreater(exp["home"], exp["away"])
        self.assertAlmostEqual(exp["total"], exp["home"] + exp["away"])

    def test_thin_sample_quarantined(self):
        self.assertIsNone(cp.team_expectations(ngr(6, 4, 5, 6, n=2)))
        self.assertIsNone(cp.team_expectations({}))
        self.assertIsNone(cp.team_expectations(None))


class PriceCornersTest(unittest.TestCase):
    MARKETS = {
        "Corners - Over/Under": {"Over 8.5": 1.40, "Under 8.5": 2.90,
                                 "Over 6.5": 1.12, "Under 6.5": 5.50},
        "Home Team Total Corners": {"Over 3.5": 1.30, "Under 3.5": 3.30},
        "Away Team Total Corners": {"Over 3.5": 1.50, "Under 3.5": 2.50},
    }

    def test_prices_all_offered_over_lines_only(self):
        cands = cp.price_corners(self.MARKETS, ngr(6, 4, 5, 6))
        self.assertEqual(len(cands), 4)  # every Over line, no Under
        for c in cands:
            self.assertTrue(c["outcome"].startswith("Over"))
            self.assertEqual(c["family"], "corners")
            self.assertGreater(c["raw"], 0.0)
            self.assertLess(c["raw"], 1.0)

    def test_gate_confidence_floor_and_positive_edge(self):
        # Test-change-reason (24 Dec 2026 corners funnel fix):
        # in_set is judged on raw probability and raw edge before
        # the corner and low-line discounts. The discounts stay in
        # confidence and calibrated edge for ranking and labels.
        cands = cp.price_corners(self.MARKETS, ngr(6, 4, 5, 6))
        for c in cands:
            if c["in_set"]:
                self.assertGreaterEqual(c["raw"] * 100.0, 40.0)
                self.assertGreater(c["edge"], 0.0)
                self.assertLessEqual(c["edge"], cp.EDGE_CAP_PTS)
        # A line the model strongly disagrees with is priced, not gated in.
        bad = cp.price_corners(
            {"Corners - Over/Under": {"Over 12.5": 1.30, "Under 12.5": 3.40}},
            ngr(3, 6, 3, 6))
        self.assertEqual(len(bad), 1)
        self.assertFalse(bad[0]["in_set"])

    def test_no_data_no_candidates(self):
        self.assertEqual(cp.price_corners(self.MARKETS, {}), [])
        self.assertEqual(cp.price_corners({}, ngr(6, 4, 5, 6)), [])


class CoverageTest(unittest.TestCase):
    def test_offered_not_priced_says_not_priced(self):
        cov = mc.fixture_coverage(
            ["Corners - Over/Under", "Anytime Goalscorer", "1X2"],
            {"1x2": {"combined_score": 55.0, "best_line": {"market": "1X2"}},
             "corners": {"combined_score": 0.0, "best_line": None},
             "anytime_goalscorer": {"combined_score": 0.0,
                                    "best_line": None}})
        self.assertEqual(cov["1x2"]["status"], "priced")
        self.assertEqual(cov["corners"]["status"], "not priced")
        self.assertIn("not priced", cov["corners"]["label"])
        self.assertEqual(cov["anytime_goalscorer"]["status"], "not priced")
        self.assertEqual(cov["btts"]["status"], "not offered")

    def test_board_aggregate_and_table(self):
        fixtures = []
        for i in range(4):
            fixtures.append({
                "markets_offered": ["1X2", "Corners - Over/Under"] * (i + 1),
                "evaluated_families": {
                    "1x2": {"combined_score": 50.0, "best_line": {}},
                    "corners": {"combined_score": 60.0 if i < 1 else 0.0,
                                "best_line": {} if i < 1 else None}}})
        board = mc.board_coverage(fixtures)
        self.assertEqual(board["fixtures"], 4)
        self.assertEqual(board["families"]["corners"]["offered"], 4)
        self.assertEqual(board["families"]["corners"]["priced"], 1)
        self.assertEqual(board["families"]["corners"]["offered_not_priced"], 3)
        table = mc.render_coverage_table(board)
        self.assertIn("corners", table)
        self.assertIn("not priced", table)

    def test_staged_families_marked_partial(self):
        for fam in ("team_totals", "asian_handicap", "handicap_3way"):
            self.assertEqual(mc.FAMILY_STAGE[fam], "partial")
        self.assertEqual(mc.FAMILY_STAGE["anytime_goalscorer"], "not priced")
        # F-327: canonical 22 + double_chance_total
        self.assertEqual(len(mc.FAMILY_MARKETS), 23)
        self.assertIn("double_chance_total", mc.FAMILY_MARKETS)


if __name__ == "__main__":
    unittest.main()


class MuRefitTest(unittest.TestCase):
    def test_refit_constants(self):
        self.assertEqual(cp.SHRINKAGE_K, 15.0)
        self.assertEqual(cp.BOOKIE_MU_BLEND, 0.85)
        self.assertEqual(cp.EDGE_CAP_PTS, 8.0)

    def test_bookie_mu_inversion_and_blend(self):
        book = {"Over 8.5": 1.40, "Under 8.5": 2.90,
                "Over 9.5": 1.75, "Under 9.5": 2.05}
        mu = cp.bookie_implied_mu(book)
        self.assertGreater(mu, 9.0)
        self.assertLess(mu, 11.0)
        cands = cp.price_corners({"Corners - Over/Under": book},
                                 ngr(9, 2, 9, 2))
        for c in cands:  # blended mu pulled toward bookie, edge capped
            self.assertLess(c["model_mu"], 12.0)
            if c["in_set"]:
                self.assertLessEqual(c["calibrated_edge"], 8.0)

    def test_season_blend_longer_window(self):
        base = ngr(8, 4, 5, 6)
        with_season = ngr(8, 4, 5, 6)
        with_season["home"]["season_average_fallback"] = {
            "corner_kicks": {"avg": 3.0, "matches": 15}}
        self.assertLess(cp.team_expectations(with_season)["home"],
                        cp.team_expectations(base)["home"])
