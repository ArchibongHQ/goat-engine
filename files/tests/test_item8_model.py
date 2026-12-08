"""Standalone tests for item 8 model_core.py (ORACLE import item 8).

Run from the builds/item8 directory:
    python3 tests/test_item8_model.py
    python3 -m unittest tests.test_item8_model -v
    python3 -m unittest discover -s tests -v

Stdlib unittest only — no pytest, no numpy, no network, no I/O beyond
importing model_core. Every test is deterministic.

Coverage map (task requirements):
  - bivariate Poisson sums to 1 over a 0-8 grid (lambda_3 = 0 and > 0)
  - Skellam sums to 1 over -8..8 and matches the grid diff distribution
  - Dixon-Coles hand-computed case (lam_h=1.5, lam_a=1.0, rho=-0.1)
  - fit_lambdas_from_1x2 round-trips within 1pt
  - shrink-toward-market behaviour (0 = market, 1 = model, never 0.5)
  - P(Under 2.5) labelled internal in every return dict that carries it
  - evaluate_vs_market returns insufficient-data below minN 300
  - FH lambda-scaling regression test (the ORACLE trap, review L2):
    fails if lambda scaling is applied to the wrong team's goals,
    including the backtest divisor trap (away side divided by the
    wrong league mean).
  - AH Skellam-vs-grid cross-check; fit_rho scaffold; reliability cells.
"""

import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import model_core as mc


class TestBivariatePoisson(unittest.TestCase):
    def test_grid_sums_to_one_independent(self):
        grid = mc.scoreline_grid(1.5, 1.0, max_goals=8)
        # 0-8 grid: the truncated tail beyond 8 goals is ~4e-6, so
        # places=4, not 5 — the grid is complete, the tail is the gap.
        self.assertAlmostEqual(sum(grid.values()), 1.0, places=4)

    def test_grid_sums_to_one_with_lambda3(self):
        grid = mc.scoreline_grid(1.5, 1.0, lambda_3=0.2, max_goals=8)
        self.assertAlmostEqual(sum(grid.values()), 1.0, places=4)

    def test_lambda3_zero_is_independent(self):
        for (h, a) in [(0, 0), (1, 0), (0, 1), (2, 1), (3, 3)]:
            got = mc.bivariate_pmf(h, a, 1.5, 1.0, 0.0)
            want = mc.poisson_pmf(h, 1.5) * mc.poisson_pmf(a, 1.0)
            self.assertAlmostEqual(got, want, places=12)

    def test_lambda3_raises_draw_probability(self):
        # Correlation via the shared component must raise P(draw) at
        # fixed marginals — that is the whole point of the bivariate
        # model (independent Poisson underfits draws).
        ind = mc.match_probabilities(1.5, 1.0)
        biv = mc.match_probabilities(1.5, 1.0, lambda_3=0.25)
        self.assertGreater(biv["p_draw"], ind["p_draw"])
        self.assertGreater(biv["p_0_0"], ind["p_0_0"])

    def test_bivariate_pmf_known_value(self):
        # lam1 = 1.5-0.2 = 1.3, lam2 = 1.0-0.2 = 0.8, lam3 = 0.2.
        # P(0,0) = exp(-(1.3+0.8+0.2)) = exp(-2.3).
        self.assertAlmostEqual(
            mc.bivariate_pmf(0, 0, 1.5, 1.0, 0.2), math.exp(-2.3), places=12)
        # P(1,1) = exp(-2.3) * (lam3 + lam1*lam2)
        #   = exp(-2.3) * (0.2 + 1.3*0.8) = exp(-2.3) * 1.24
        self.assertAlmostEqual(
            mc.bivariate_pmf(1, 1, 1.5, 1.0, 0.2),
            math.exp(-2.3) * 1.24, places=12)

    def test_lambda3_validation(self):
        with self.assertRaises(ValueError):
            mc.bivariate_pmf(1, 1, 1.5, 1.0, 1.0)  # == min lambda
        with self.assertRaises(ValueError):
            mc.bivariate_pmf(1, 1, 1.5, 1.0, -0.1)
        with self.assertRaises(ValueError):
            mc.scoreline_grid(1.5, 1.0, lambda_3=0.2, rho=-0.1)


class TestSkellam(unittest.TestCase):
    def test_skellam_sums_to_one(self):
        dist = mc.skellam_distribution(1.5, 1.0, -8, 8)
        self.assertAlmostEqual(sum(dist.values()), 1.0, places=3)

    def test_skellam_matches_grid_diff_distribution(self):
        # The Skellam pmf must equal the goal-difference distribution
        # implied by the independent scoreline grid.
        grid = mc.scoreline_grid(1.5, 1.0, max_goals=10)
        diff = {}
        for (h, a), p in grid.items():
            diff[h - a] = diff.get(h - a, 0.0) + p
        for k in range(-5, 6):
            self.assertAlmostEqual(
                mc.skellam_pmf(k, 1.5, 1.0), diff[k], places=9)

    def test_skellam_known_p0(self):
        # P(D=0) = exp(-2.5) * I_0(2*sqrt(1.5)); cross-check against
        # the grid's draw probability (same quantity, other route).
        grid_draw = mc.match_probabilities(1.5, 1.0)["p_draw"]
        self.assertAlmostEqual(mc.skellam_pmf(0, 1.5, 1.0), grid_draw, places=9)

    def test_ah_skellam_matches_grid(self):
        # AH cross-check: Skellam vs scoreline grid, three lines.
        for line in (-0.5, -1.0, 1.5):
            s = mc.ah_probabilities_skellam(1.5, 1.0, line)
            g = mc.ah_probabilities_grid(1.5, 1.0, line)
            self.assertAlmostEqual(s["p_cover"], g["p_cover"], places=4)
            self.assertAlmostEqual(s["p_push"], g["p_push"], places=4)
            self.assertAlmostEqual(s["p_lose"], g["p_lose"], places=4)
            self.assertAlmostEqual(
                s["p_cover"] + s["p_push"] + s["p_lose"], 1.0, places=4)

    def test_ah_minus_half_equals_home_win(self):
        # AH home -0.5 covers exactly when home wins.
        s = mc.ah_probabilities_skellam(1.5, 1.0, -0.5)
        p_home = mc.match_probabilities(1.5, 1.0)["p_home"]
        self.assertAlmostEqual(s["p_cover"], p_home, places=4)
        self.assertAlmostEqual(s["p_push"], 0.0, places=9)

    def test_ah_minus_one_push_is_p_diff_one(self):
        # AH home -1.0 pushes exactly on a one-goal home win.
        s = mc.ah_probabilities_skellam(1.5, 1.0, -1.0)
        self.assertAlmostEqual(s["p_push"], mc.skellam_pmf(1, 1.5, 1.0), places=9)


class TestDixonColes(unittest.TestCase):
    def test_tau_hand_computed(self):
        # lam_h=1.5, lam_a=1.0, rho=-0.1, hand-computed:
        #   tau(0,0) = 1 - 1.5*1.0*(-0.1) = 1.15
        #   tau(1,0) = 1 + 1.0*(-0.1)     = 0.90
        #   tau(0,1) = 1 + 1.5*(-0.1)     = 0.85
        #   tau(1,1) = 1 - (-0.1)         = 1.10
        #   tau(2,0) = tau(0,2) = tau(2,2) = 1.00
        self.assertAlmostEqual(mc.dixon_coles_tau(0, 0, 1.5, 1.0, -0.1), 1.15)
        self.assertAlmostEqual(mc.dixon_coles_tau(1, 0, 1.5, 1.0, -0.1), 0.90)
        self.assertAlmostEqual(mc.dixon_coles_tau(0, 1, 1.5, 1.0, -0.1), 0.85)
        self.assertAlmostEqual(mc.dixon_coles_tau(1, 1, 1.5, 1.0, -0.1), 1.10)
        self.assertAlmostEqual(mc.dixon_coles_tau(2, 0, 1.5, 1.0, -0.1), 1.0)
        self.assertAlmostEqual(mc.dixon_coles_tau(0, 2, 1.5, 1.0, -0.1), 1.0)
        self.assertAlmostEqual(mc.dixon_coles_tau(2, 2, 1.5, 1.0, -0.1), 1.0)

    def test_pmf_shift_vs_independent(self):
        # Independent base: p(0,0) = exp(-2.5) = 0.082085.
        # DC with rho=-0.1: 0-0 x1.15, 1-0 x0.90, 0-1 x0.85, 1-1 x1.10.
        base00 = math.exp(-2.5)
        self.assertAlmostEqual(
            mc.dixon_coles_pmf(0, 0, 1.5, 1.0, -0.1), base00 * 1.15, places=9)
        self.assertAlmostEqual(
            mc.dixon_coles_pmf(1, 0, 1.5, 1.0, -0.1),
            base00 * 1.5 * 0.90, places=9)
        self.assertAlmostEqual(
            mc.dixon_coles_pmf(0, 1, 1.5, 1.0, -0.1),
            base00 * 1.0 * 0.85, places=9)
        self.assertAlmostEqual(
            mc.dixon_coles_pmf(1, 1, 1.5, 1.0, -0.1),
            base00 * 1.5 * 1.0 * 1.10, places=9)
        # Direction: rho=-0.1 inflates 0-0 and 1-1, deflates 1-0/0-1.
        self.assertGreater(
            mc.dixon_coles_pmf(0, 0, 1.5, 1.0, -0.1),
            mc.poisson_pmf(0, 1.5) * mc.poisson_pmf(0, 1.0))
        self.assertGreater(
            mc.dixon_coles_pmf(1, 1, 1.5, 1.0, -0.1),
            mc.poisson_pmf(1, 1.5) * mc.poisson_pmf(1, 1.0))
        self.assertLess(
            mc.dixon_coles_pmf(1, 0, 1.5, 1.0, -0.1),
            mc.poisson_pmf(1, 1.5) * mc.poisson_pmf(0, 1.0))
        self.assertLess(
            mc.dixon_coles_pmf(0, 1, 1.5, 1.0, -0.1),
            mc.poisson_pmf(0, 1.5) * mc.poisson_pmf(1, 1.0))

    def test_rho_zero_is_independent(self):
        for (h, a) in [(0, 0), (1, 0), (0, 1), (1, 1), (2, 1)]:
            self.assertAlmostEqual(
                mc.dixon_coles_pmf(h, a, 1.5, 1.0, 0.0),
                mc.poisson_pmf(h, 1.5) * mc.poisson_pmf(a, 1.0), places=12)

    def test_dc_grid_sums_to_one(self):
        # The four tau adjustments sum to zero, so the grid still
        # sums to 1 — a DC grid that does not sum to 1 is a bug.
        # (0-8 grid, truncated tail ~4e-6, hence places=4.)
        grid = mc.scoreline_grid(1.5, 1.0, rho=-0.1, max_goals=8)
        self.assertAlmostEqual(sum(grid.values()), 1.0, places=4)

    def test_dc_raises_draw_probability(self):
        ind = mc.match_probabilities(1.5, 1.0)
        dc = mc.match_probabilities(1.5, 1.0, rho=-0.1)
        self.assertGreater(dc["p_draw"], ind["p_draw"])
        self.assertGreater(dc["p_0_0"], ind["p_0_0"])

    def test_rho_validation(self):
        with self.assertRaises(ValueError):
            mc.dixon_coles_tau(0, 0, 1.5, 1.0, 0.6)
        with self.assertRaises(ValueError):
            mc.dixon_coles_tau(0, 0, 1.5, 1.0, -0.6)
        # tau(0,0) = 1 - 1.5*1.0*rho goes <= 0 at rho >= 2/3, outside
        # the allowed range anyway; use big lambdas to trip it
        # inside the range: lam 4.5/4.5, rho +0.5 ->
        # tau(0,0) = 1 - 20.25*0.5 < 0; and tau(1,0) = 1 + lam_a*rho
        # with rho -0.5, lam_a 4.5 -> 1 - 2.25 < 0.
        with self.assertRaises(ValueError):
            mc.dixon_coles_tau(0, 0, 4.5, 4.5, 0.5)
        with self.assertRaises(ValueError):
            mc.dixon_coles_tau(1, 0, 4.5, 4.5, -0.5)


class TestMatchProbabilities(unittest.TestCase):
    def test_1x2_sums_to_one(self):
        m = mc.match_probabilities(1.5, 1.0)
        self.assertAlmostEqual(m["p_home"] + m["p_draw"] + m["p_away"], 1.0,
                               places=5)

    def test_first_class_draw_and_low_scorelines(self):
        m = mc.match_probabilities(1.5, 1.0)
        # p_draw must equal the sum of the diagonal; p_0_0 the (0,0) cell.
        self.assertAlmostEqual(m["p_0_0"], math.exp(-2.5), places=9)
        self.assertGreater(m["p_draw"], m["p_0_0"])
        self.assertGreater(m["p_1_1"], 0.0)
        self.assertAlmostEqual(m["expected_total_goals"], 2.5)
        self.assertAlmostEqual(m["p_over_2_5"] + m["p_under_2_5_internal"],
                               1.0, places=9)

    def test_under_2_5_labelled_internal_everywhere(self):
        # RULE 17 (review L3): every return dict that carries P(Under
        # 2.5) must label it internal. There is exactly one such
        # function; assert the full labelling contract on its output.
        for (lh, la) in [(1.5, 1.0), (0.8, 0.8), (2.5, 2.0)]:
            m = mc.match_probabilities(lh, la)
            self.assertIn("p_under_2_5_internal", m)
            self.assertNotIn("p_under_2_5", m)
            self.assertTrue(m["under_2_5_is_internal_only"])
            note = m["p_under_2_5_internal_note"]
            self.assertIn("MODEL-INTERNAL ONLY", note)
            self.assertIn("rule 17", note)
            self.assertIn("never a selectable market", note)

    def test_low_scoring_flag(self):
        low = mc.match_probabilities(0.9, 0.8)
        self.assertTrue(low["low_scoring"])  # total 1.7 < 2.2
        self.assertIn("1.70", low["low_scoring_reason"])
        high = mc.match_probabilities(1.5, 1.0)
        self.assertFalse(high["low_scoring"])  # total 2.5 >= 2.2
        # Flag is a regime descriptor, not a market: no Under key is
        # ever promoted to a selection-shaped field.
        self.assertNotIn("selection", low)
        self.assertNotIn("selection", high)

    def test_dc_helpers_sum(self):
        m = mc.match_probabilities(1.5, 1.0)
        # DC helpers: P(1X) + P(X2) + P(12) = 2 (never normalised to 1).
        p12 = 1.0 - m["p_draw"]
        total = m["p_home_win_or_draw"] + m["p_away_win_or_draw"] + p12
        # Grid truncated at 10 goals: total is 2.0 to ~6e-7.
        self.assertAlmostEqual(total, 2.0, places=5)


class TestFitLambdas(unittest.TestCase):
    def _odds_from_probs(self, p_home, p_draw, p_away, margin=0.05):
        # Build decimal odds with a known margin from true probs.
        return (1.0 / p_home * (1.0 + margin),
                1.0 / p_draw * (1.0 + margin),
                1.0 / p_away * (1.0 + margin))

    def test_round_trip_balanced(self):
        p_home, p_draw, p_away = mc._model_1x2(1.8, 1.2)
        odds = self._odds_from_probs(p_home, p_draw, p_away)
        fit = mc.fit_lambdas_from_1x2(*odds)
        self.assertTrue(fit["converged"])
        self.assertLess(fit["max_abs_error"], 0.01)  # within 1pt
        self.assertAlmostEqual(fit["lambda_home"], 1.8, delta=0.05)
        self.assertAlmostEqual(fit["lambda_away"], 1.2, delta=0.05)

    def test_round_trip_favourite(self):
        p_home, p_draw, p_away = mc._model_1x2(2.2, 0.7)
        odds = self._odds_from_probs(p_home, p_draw, p_away)
        fit = mc.fit_lambdas_from_1x2(*odds)
        self.assertTrue(fit["converged"])
        self.assertLess(fit["max_abs_error"], 0.01)
        self.assertAlmostEqual(fit["lambda_home"], 2.2, delta=0.05)
        self.assertAlmostEqual(fit["lambda_away"], 0.7, delta=0.05)

    def test_round_trip_real_odds_coventry_ipswich(self):
        # Real Bookie Nigeria odds, 1 Dec 2026 (MEMORY.md):
        # Coventry v Ipswich 2.44 / 3.59 / 3.03. The fit must
        # reproduce the margin-removed 1X2 within 1pt.
        fit = mc.fit_lambdas_from_1x2(2.44, 3.59, 3.03)
        self.assertTrue(fit["converged"])
        self.assertLess(fit["max_abs_error"], 0.01)
        target = mc.margin_remove_1x2(2.44, 3.59, 3.03)
        self.assertAlmostEqual(fit["model_p_home"], target["p_home"], delta=0.01)
        self.assertAlmostEqual(fit["model_p_draw"], target["p_draw"], delta=0.01)
        self.assertAlmostEqual(fit["model_p_away"], target["p_away"], delta=0.01)
        self.assertEqual(fit["lambda_3"], 0.0)
        self.assertEqual(fit["rho"], 0.0)

    def test_margin_remove(self):
        t = mc.margin_remove_1x2(2.44, 3.59, 3.03)
        self.assertAlmostEqual(t["p_home"] + t["p_draw"] + t["p_away"], 1.0)
        self.assertGreater(t["margin"], 0.0)
        self.assertLess(t["margin"], 0.10)
        with self.assertRaises(ValueError):
            mc.margin_remove_1x2(1.0, 3.59, 3.03)


class TestShrinkTowardMarket(unittest.TestCase):
    def test_weight_zero_is_market(self):
        self.assertEqual(mc.shrink_probability(0.8, 0.3, 0.0), 0.3)

    def test_weight_one_is_model(self):
        self.assertEqual(mc.shrink_probability(0.8, 0.3, 1.0), 0.8)

    def test_half_weight_is_midpoint_of_model_and_market(self):
        self.assertAlmostEqual(mc.shrink_probability(0.8, 0.3, 0.5), 0.55)

    def test_never_toward_coin_flip(self):
        # Model 0.9, market 0.2, weight 0.5 -> 0.55, NOT 0.5. The
        # blend pulls toward the market (0.2), never toward 0.5.
        self.assertAlmostEqual(mc.shrink_probability(0.9, 0.2, 0.5), 0.55)
        self.assertNotEqual(mc.shrink_probability(0.9, 0.2, 0.5), 0.5)
        # The only way 0.5 comes out is if the market (or model) is 0.5.
        self.assertAlmostEqual(mc.shrink_probability(0.8, 0.5, 0.5), 0.65)

    def test_shrink_1x2_sums_to_one(self):
        out = mc.shrink_1x2({"p_home": 0.5, "p_draw": 0.3, "p_away": 0.2},
                            {"p_home": 0.4, "p_draw": 0.3, "p_away": 0.3},
                            0.5)
        self.assertAlmostEqual(out["p_home"] + out["p_draw"] + out["p_away"],
                               1.0, places=9)
        self.assertAlmostEqual(out["p_home"], 0.45)

    def test_weight_validation(self):
        with self.assertRaises(ValueError):
            mc.shrink_probability(0.8, 0.3, 1.5)
        with self.assertRaises(ValueError):
            mc.shrink_probability(0.8, 0.3, -0.1)


class TestFHLambdaScalingTrap(unittest.TestCase):
    """FH lambda-scaling regression test (review L2 — belongs HERE,
    not item 5: G.O.A.T. had no lambda code before item 8).

    The ORACLE trap: first-half lambda scaling applied to the WRONG
    team's goals. With symmetric lambdas the swap is invisible, so
    these tests use ASYMMETRIC lambdas (2.0 home vs 0.5 away) where a
    swap changes the answer. A swapped implementation fails both
    tests below. Companion trap from the backtest (bug 1): the away
    side divided by the wrong league mean.
    """

    def test_first_half_scales_each_teams_own_lambda(self):
        fh_home, fh_away = mc.first_half_lambdas(2.0, 0.5)
        # fh_share = 0.4469: home 2.0*0.4469 = 0.8938, away 0.5*0.4469.
        self.assertAlmostEqual(fh_home, 2.0 * 0.4469, places=9)
        self.assertAlmostEqual(fh_away, 0.5 * 0.4469, places=9)
        self.assertGreater(fh_home, fh_away)
        # A swapped implementation would return (0.22345, 0.8938):
        # assert the swapped values are NOT what we got.
        self.assertNotAlmostEqual(fh_home, 0.5 * 0.4469, places=9)
        self.assertNotAlmostEqual(fh_away, 2.0 * 0.4469, places=9)

    def test_first_plus_second_half_reconstructs_full_match(self):
        fh = mc.first_half_lambdas(2.0, 0.5)
        sh = mc.second_half_lambdas(2.0, 0.5)
        self.assertAlmostEqual(fh[0] + sh[0], 2.0, places=9)
        self.assertAlmostEqual(fh[1] + sh[1], 0.5, places=9)
        # Second half must also keep each team's own lambda.
        self.assertAlmostEqual(sh[0], 2.0 * (1 - 0.4469), places=9)
        self.assertAlmostEqual(sh[1], 0.5 * (1 - 0.4469), places=9)

    def test_expected_goals_divisor_trap(self):
        # Asymmetric league means: avg_home_goals 1.6, avg_away 1.2.
        # Correct (backtest bug-1 fix):
        #   lam_h = 1.9 * 2.4 / 1.6 = 2.85
        #   lam_a = 1.39 * 0.55 / 1.2 = 0.6370833...
        lam_h, lam_a = mc.expected_goals_from_rates(
            home_att=1.9, away_def=2.4, away_att=1.39, home_def=0.55,
            avg_home_goals=1.6, avg_away_goals=1.2)
        self.assertAlmostEqual(lam_h, 2.85, places=9)
        self.assertAlmostEqual(lam_a, 0.6370833333, places=9)
        # WRONG-divisor values (away side divided by avg_away_goals
        # for the home lambda and vice versa):
        #   lam_h_wrong = 1.9*2.4/1.2 = 3.80, lam_a_wrong = 1.39*0.55/1.6
        #   = 0.4778. A swapped implementation returns these and FAILS.
        self.assertNotAlmostEqual(lam_h, 3.80, places=9)
        self.assertNotAlmostEqual(lam_a, 0.4778125, places=9)

    def test_expected_goals_uses_league_relative_not_raw_averages(self):
        # Same raw per-game averages, different league means -> the
        # lambdas MUST differ (rule 20: never raw averages alone).
        a = mc.expected_goals_from_rates(1.9, 2.4, 1.39, 0.55, 1.6, 1.2)
        b = mc.expected_goals_from_rates(1.9, 2.4, 1.39, 0.55, 2.0, 1.0)
        self.assertNotEqual(a, b)


class TestFitRho(unittest.TestCase):
    def test_insufficient_data_below_30(self):
        matches = [{"home_goals": 0, "away_goals": 0,
                    "lambda_home": 1.0, "lambda_away": 1.0}] * 29
        out = mc.fit_rho(matches)
        self.assertEqual(out["status"], "insufficient-data")
        self.assertEqual(out["rho"], 0.0)
        self.assertIsNone(out["log_likelihood"])
        self.assertEqual(out["n_matches"], 29)

    def test_all_nil_nil_pushes_rho_negative(self):
        # 40 matches, all 0-0, lam_h = lam_a = 1.0. P(0,0) grows as
        # rho goes negative (tau = 1 - rho), so the grid search must
        # land on the most negative rho allowed.
        matches = [{"home_goals": 0, "away_goals": 0,
                    "lambda_home": 1.0, "lambda_away": 1.0}] * 40
        out = mc.fit_rho(matches)
        self.assertEqual(out["status"], "fitted")
        self.assertEqual(out["rho"], -0.5)
        self.assertEqual(out["n_matches"], 40)
        self.assertEqual(out["n_low_scorelines"], 40)
        self.assertGreater(out["improvement"], 0.0)

    def test_rho_zero_baseline_on_balanced_data(self):
        # A hand-built set whose low scorelines sit near the
        # independent rates must not fit an extreme rho.
        matches = (
            [{"home_goals": 0, "away_goals": 0,
              "lambda_home": 1.0, "lambda_away": 1.0}] * 5
            + [{"home_goals": 1, "away_goals": 0,
                "lambda_home": 1.0, "lambda_away": 1.0}] * 5
            + [{"home_goals": 0, "away_goals": 1,
                "lambda_home": 1.0, "lambda_away": 1.0}] * 5
            + [{"home_goals": 1, "away_goals": 1,
                "lambda_home": 1.0, "lambda_away": 1.0}] * 5
            + [{"home_goals": 2, "away_goals": 1,
                "lambda_home": 1.0, "lambda_away": 1.0}] * 10
            + [{"home_goals": 1, "away_goals": 2,
                "lambda_home": 1.0, "lambda_away": 1.0}] * 10
        )
        out = mc.fit_rho(matches)
        self.assertEqual(out["status"], "fitted")
        self.assertGreaterEqual(out["rho"], -0.5)
        self.assertLessEqual(out["rho"], 0.5)
        self.assertEqual(out["n_matches"], 40)
        self.assertEqual(out["n_low_scorelines"], 20)

    def test_schema_validation(self):
        good = {"home_goals": 1, "away_goals": 0,
                "lambda_home": 1.0, "lambda_away": 1.0}
        with self.assertRaises(ValueError):
            mc.fit_rho([{k: v for k, v in good.items() if k != "away_goals"}] * 30)
        with self.assertRaises(ValueError):
            mc.fit_rho([dict(good, home_goals=-1)] * 30)
        with self.assertRaises(ValueError):
            mc.fit_rho([dict(good, lambda_home=0.0)] * 30)


class TestCalibrationByBand(unittest.TestCase):
    def test_bands_match_plan_map(self):
        # Plan SS15 interim discounts, in order. Weekly-review item 1
        # (6 Dec 2026): 20-30% 18->23, 30-40% 15->20, 70-80% 12->7,
        # 80%+ pinned 12 (was None).
        self.assertEqual(
            [d for (_, _, _, d) in mc.PLAN_BANDS],
            [33, 23, 23, 20, 11, 11, 9, 7, 12])

    def test_cell_arithmetic(self):
        rows = [{"model_prob": 0.55, "outcome": 1}] * 6 + \
               [{"model_prob": 0.55, "outcome": 0}] * 4
        cells = mc.calibration_by_band(rows)
        cell = next(c for c in cells if c["band"] == "50-60%")
        self.assertEqual(cell["n"], 10)
        self.assertAlmostEqual(cell["mean_prob"], 0.55)
        self.assertAlmostEqual(cell["actual_rate"], 0.6)
        self.assertAlmostEqual(cell["gap_pts"], -5.0)
        # Brier: (6 * 0.45^2 + 4 * 0.55^2) / 10 = 0.2425.
        self.assertAlmostEqual(cell["brier"], 0.2425, places=9)
        self.assertEqual(cell["discount_pts"], 11)

    def test_empty_bands_are_none(self):
        cells = mc.calibration_by_band(
            [{"model_prob": 0.55, "outcome": 1}])
        empty = next(c for c in cells if c["band"] == "0-10%")
        self.assertEqual(empty["n"], 0)
        self.assertIsNone(empty["mean_prob"])
        self.assertIsNone(empty["actual_rate"])
        self.assertIsNone(empty["gap_pts"])
        self.assertIsNone(empty["brier"])


class TestCalibrationFactorGate(unittest.TestCase):
    """The calibration acceptance gate (ORACLE compute_calibration.py,
    correction C13, 1 Dec 2026): accepted = 0.7 <= factor <= 1.0 AND
    Brier improves (b_after < b_before). The Brier condition is the
    stricter half the proposal omitted."""

    def test_raw_factor_known_value(self):
        # f* = sum(mp*o)/sum(mp^2): (0.5*1 + 0.5*0)/(0.25 + 0.25) = 1.0.
        self.assertAlmostEqual(
            mc.raw_calibration_factor([0.5, 0.5], [1, 0]), 1.0)
        # (0.8*1 + 0.2*0)/(0.64 + 0.04) = 0.8/0.68.
        self.assertAlmostEqual(
            mc.raw_calibration_factor([0.8, 0.2], [1, 0]),
            0.8 / 0.68)

    def test_raw_factor_none_when_no_signal(self):
        self.assertIsNone(mc.raw_calibration_factor([0.0, 0.0], [1, 0]))

    def test_shrink_formula(self):
        # f* 0.8, n=50, N0=50 -> 1.0 + (-0.2)*0.5 = 0.9.
        self.assertAlmostEqual(
            mc.shrunk_calibration_factor(0.8, 50), 0.9)
        # At n=0 the factor stays 1.0 (no data, no move).
        self.assertAlmostEqual(
            mc.shrunk_calibration_factor(0.8, 0), 1.0)
        self.assertIsNone(mc.shrunk_calibration_factor(None, 50))

    def test_accepted_when_in_range_and_brier_improves(self):
        ok, reason = mc.calibration_factor_accepted(0.9, 0.25, 0.24)
        self.assertTrue(ok, reason)

    def test_rejected_when_factor_above_one(self):
        ok, _ = mc.calibration_factor_accepted(1.05, 0.25, 0.24)
        self.assertFalse(ok)

    def test_rejected_when_factor_below_0_7(self):
        ok, _ = mc.calibration_factor_accepted(0.6, 0.25, 0.24)
        self.assertFalse(ok)

    def test_rejected_when_brier_does_not_improve(self):
        # Same Brier: rejected. Worse Brier: rejected. The factor being
        # in range is not enough.
        ok, _ = mc.calibration_factor_accepted(0.9, 0.24, 0.24)
        self.assertFalse(ok)
        ok, _ = mc.calibration_factor_accepted(0.9, 0.24, 0.25)
        self.assertFalse(ok)

    def test_rejected_when_no_factor(self):
        ok, _ = mc.calibration_factor_accepted(None, 0.25, 0.24)
        self.assertFalse(ok)


class TestEvaluateVsMarket(unittest.TestCase):
    def _rows(self, n=400):
        # Deterministic: alternating outcomes; model 0.9/0.1 (right),
        # market 0.6/0.4 (right but weaker).
        outcomes = [i % 2 for i in range(n)]
        model = [0.9 if o == 1 else 0.1 for o in outcomes]
        market = [0.6 if o == 1 else 0.4 for o in outcomes]
        return model, market, outcomes

    def test_insufficient_data_below_min_n(self):
        model, market, outcomes = self._rows(299)
        out = mc.evaluate_vs_market(model, market, outcomes)
        self.assertEqual(out["verdict"], "insufficient-data")
        self.assertFalse(out["ship"])
        self.assertEqual(out["n"], 299)
        self.assertEqual(out["min_n"], 300)

    def test_insufficient_data_at_263_rows(self):
        # Review H4: the 2 Dec 06:30 review population is ~263 rows —
        # below the gate. It must NOT ship anything.
        model, market, outcomes = self._rows(263)
        out = mc.evaluate_vs_market(model, market, outcomes, held_out=True)
        self.assertEqual(out["verdict"], "insufficient-data")
        self.assertFalse(out["ship"])

    def test_insufficient_data_count_without_outcomes(self):
        model, market, _ = self._rows(400)
        out = mc.evaluate_vs_market(model, market, 400)
        self.assertEqual(out["verdict"], "insufficient-data")
        self.assertFalse(out["ship"])

    def test_no_flip_when_model_loses(self):
        model, market, outcomes = self._rows(400)
        # Swap: the "model" is now the weaker one.
        out = mc.evaluate_vs_market(market, model, outcomes, held_out=True)
        self.assertEqual(out["verdict"], "no-flip")
        self.assertFalse(out["ship"])
        self.assertLess(out["brier_improvement"], 0.0)

    def test_no_flip_when_not_held_out(self):
        model, market, outcomes = self._rows(400)
        out = mc.evaluate_vs_market(model, market, outcomes, held_out=False)
        self.assertEqual(out["verdict"], "no-flip")
        self.assertFalse(out["ship"])
        self.assertGreater(out["brier_improvement"], 0.0)  # wins, but...

    def test_ship_when_beating_market_on_held_out(self):
        model, market, outcomes = self._rows(400)
        out = mc.evaluate_vs_market(model, market, outcomes, held_out=True)
        self.assertEqual(out["verdict"], "ship")
        self.assertTrue(out["ship"])
        self.assertAlmostEqual(out["model_brier"], 0.01, places=9)
        self.assertAlmostEqual(out["market_brier"], 0.16, places=9)
        self.assertGreaterEqual(out["brier_improvement"], 0.002)
        self.assertLess(out["model_log_loss"], out["market_log_loss"])

    def test_ship_requires_brier_floor(self):
        # Model beats market, but by less than the 0.002 effect floor.
        # Brier(model 0.601) = 0.399^2 = 0.159201 vs market 0.16:
        # improvement 0.000799 < 0.002.
        outcomes = [i % 2 for i in range(400)]
        market = [0.6 if o == 1 else 0.4 for o in outcomes]
        model = [0.601 if o == 1 else 0.399 for o in outcomes]
        out = mc.evaluate_vs_market(model, market, outcomes, held_out=True)
        self.assertEqual(out["verdict"], "no-flip")
        self.assertFalse(out["ship"])
        self.assertLess(out["brier_improvement"], 0.002)

    def test_scored_rows_as_dicts(self):
        model, market, outcomes = self._rows(400)
        rows = [{"outcome": o} for o in outcomes]
        out = mc.evaluate_vs_market(model, market, rows, held_out=True)
        self.assertEqual(out["verdict"], "ship")

    def test_brier_and_logloss(self):
        self.assertAlmostEqual(mc.brier_score([1.0, 0.0], [1, 0]), 0.0)
        self.assertAlmostEqual(mc.brier_score([0.5, 0.5], [1, 0]), 0.25)
        self.assertAlmostEqual(mc.log_loss([1.0, 0.0], [1, 0]), 0.0, places=5)
        with self.assertRaises(ValueError):
            mc.brier_score([0.5], [1, 0])


class TestFootballDataParameterisation(unittest.TestCase):
    """Uses 1, 3, 4 — league base rates, league-mean shrinkage targets,
    xG-first lambdas. Inline dicts below are REAL values copied from
    ~/workspace/daily-runs/2026-12-01/football_data/derived.json
    (season 2627, run 2026-12-01): E0 league entry, Brighton and
    Liverpool E0 team entries, SC1 league entry, Ayr and Arbroath
    SC1 team entries. The only non-derived numbers are the
    avg_home_goals / avg_away_goals supplied to the goals fallback
    (derived.json league entries carry no split goals means) — those
    are labelled test-supplied in the test itself.
    """

    E0_LEAGUE = {
        "matches": 120, "home_win_pct": 0.4166666666666667,
        "draw_pct": 0.275, "away_win_pct": 0.30833333333333335,
        "over_2_5_pct": 0.49166666666666664,
        "over_1_5_pct": 0.775, "under_2_5_pct": 0.5083333333333333,
        "btts_pct": 0.49166666666666664,
        "both_halves_under_1_5_pct": 0.35,
        "both_halves_under_1_5_no_pct": 0.65,
        "avg_goals_per_match": 2.8, "avg_corners_per_match": 9.525,
        "avg_cards_per_match": 4.383333333333334,
        "avg_shots_per_match": 27.433333333333334,
        "avg_shots_on_target_per_match": 8.741666666666667,
        "avg_fouls_per_match": 23.633333333333333,
        "avg_home_xg": 1.6136666666666666,
        "avg_away_xg": 1.3481666666666667,
        "xg_populated": 120, "referee_populated": 120,
    }
    BRIGHTON = {
        "matches_home": 6, "matches_away": 6, "matches": 12,
        "goals_for_home": 2.5, "goals_against_home": 0.3333333333333333,
        "goals_for_away": 1.8333333333333333,
        "goals_against_away": 1.3333333333333333,
        "xg_for_home": 2.186666666666667,
        "xg_against_home": 1.1283333333333332,
        "xg_for_away": 1.6933333333333334, "xg_against_away": 1.61,
    }
    LIVERPOOL = {
        "matches_home": 6, "matches_away": 6, "matches": 12,
        "goals_for_home": 1.3333333333333333, "goals_against_home": 1.0,
        "goals_for_away": 1.8333333333333333,
        "goals_against_away": 0.8333333333333334,
        "xg_for_home": 1.7616666666666667, "xg_against_home": 1.2,
        "xg_for_away": 1.865, "xg_against_away": 1.2183333333333333,
    }
    SC1_LEAGUE = {
        "matches": 77, "home_win_pct": 0.44155844155844154,
        "draw_pct": 0.22077922077922077,
        "away_win_pct": 0.33766233766233766,
        "over_2_5_pct": 0.35064935064935066,
        "over_1_5_pct": 0.7272727272727273,
        "under_2_5_pct": 0.6493506493506493,
        "btts_pct": 0.4025974025974026,
        "both_halves_under_1_5_pct": 0.4025974025974026,
        "both_halves_under_1_5_no_pct": 0.5974025974025974,
        "avg_goals_per_match": 2.311688311688312,
        "avg_corners_per_match": 9.597402597402597,
        "avg_cards_per_match": 3.948051948051948,
        "avg_shots_per_match": 16.25974025974026,
        "avg_shots_on_target_per_match": 7.363636363636363,
        "avg_fouls_per_match": 23.545454545454547,
        "avg_home_xg": None, "avg_away_xg": None,
        "xg_populated": 0, "referee_populated": 77,
    }
    AYR = {
        "matches_home": 8, "matches_away": 7, "matches": 15,
        "goals_for_home": 1.375, "goals_against_home": 1.25,
        "goals_for_away": 0.8571428571428571,
        "goals_against_away": 1.2857142857142858,
        "xg_for_home": None, "xg_against_home": None,
        "xg_for_away": None, "xg_against_away": None,
    }
    ARBROATH = {
        "matches_home": 8, "matches_away": 7, "matches": 15,
        "goals_for_home": 1.375, "goals_against_home": 1.25,
        "goals_for_away": 0.2857142857142857,
        "goals_against_away": 2.0,
        "xg_for_home": None, "xg_against_home": None,
        "xg_for_away": None, "xg_against_away": None,
    }

    def test_league_anchor_real_e0_rates(self):
        a = mc.league_anchor(self.E0_LEAGUE)
        self.assertAlmostEqual(a["p_home_base"], 0.4166666666666667)
        self.assertAlmostEqual(a["p_draw_base"], 0.275)
        self.assertAlmostEqual(a["p_away_base"], 0.30833333333333335)
        self.assertAlmostEqual(a["avg_goals_per_match"], 2.8)
        self.assertAlmostEqual(a["avg_home_xg"], 1.6136666666666666)
        self.assertEqual(a["matches"], 120)
        self.assertIn("anchor", a["anchor_note"])

    def test_league_anchor_parameterised_not_hardcoded(self):
        # A different league entry must return different base rates —
        # the anchor comes from the input, never from a constant.
        a_e0 = mc.league_anchor(self.E0_LEAGUE)
        a_sc1 = mc.league_anchor(self.SC1_LEAGUE)
        self.assertNotEqual(a_e0["p_home_base"], a_sc1["p_home_base"])
        self.assertAlmostEqual(a_sc1["p_draw_base"], 0.22077922077922077)
        self.assertIsNone(a_sc1["avg_home_xg"])  # SC1 carries no xG
        self.assertEqual(a_sc1["xg_populated"], 0)

    def test_league_anchor_validation(self):
        bad = dict(self.E0_LEAGUE, home_win_pct=0.5, draw_pct=0.5,
                   away_win_pct=0.5)
        with self.assertRaises(ValueError):  # sums to 1.5, not ~1
            mc.league_anchor(bad)
        with self.assertRaises(ValueError):
            mc.league_anchor({"home_win_pct": 0.4})

    def test_league_means_real_e0(self):
        m = mc.league_means_from_derived(self.E0_LEAGUE)
        self.assertAlmostEqual(m["avg_goals_per_match"], 2.8)
        self.assertAlmostEqual(m["avg_corners_per_match"], 9.525)
        self.assertAlmostEqual(m["avg_cards_per_match"], 4.383333333333334)
        self.assertAlmostEqual(m["avg_shots_per_match"], 27.433333333333334)
        self.assertAlmostEqual(m["avg_shots_on_target_per_match"],
                               8.741666666666667)
        self.assertAlmostEqual(m["avg_fouls_per_match"], 23.633333333333333)
        self.assertAlmostEqual(m["avg_home_xg"], 1.6136666666666666)
        with self.assertRaises(ValueError):
            mc.league_means_from_derived(
                {k: v for k, v in self.E0_LEAGUE.items()
                 if k != "avg_corners_per_match"})

    def test_league_means_sc1_xg_none_allowed(self):
        m = mc.league_means_from_derived(self.SC1_LEAGUE)
        self.assertIsNone(m["avg_home_xg"])
        self.assertIsNone(m["avg_away_xg"])
        self.assertAlmostEqual(m["avg_goals_per_match"], 2.311688311688312)

    def test_shrink_rate_to_league_mean(self):
        # n=0 -> league mean exactly; n=prior -> midpoint; large n -> obs.
        self.assertAlmostEqual(
            mc.shrink_rate_to_league_mean(2.5, 1.4, 0), 1.4)
        self.assertAlmostEqual(
            mc.shrink_rate_to_league_mean(2.5, 1.4, 10), 1.95)
        self.assertAlmostEqual(
            mc.shrink_rate_to_league_mean(2.5, 1.4, 1000),
            (1000 * 2.5 + 10 * 1.4) / 1010, places=9)
        with self.assertRaises(ValueError):
            mc.shrink_rate_to_league_mean(2.5, 1.4, -1)

    def test_shrink_to_league_base(self):
        self.assertAlmostEqual(mc.shrink_to_league_base(0.7, 0.4167, 0),
                               0.4167)
        self.assertAlmostEqual(
            mc.shrink_to_league_base(0.7, 0.4167, 10),
            (10 * 0.7 + 10 * 0.4167) / 20, places=9)

    def test_gap_vs_anchor(self):
        anchor = mc.league_anchor(self.E0_LEAGUE)
        gaps = mc.gap_vs_anchor(
            {"p_home": 0.5, "p_draw": 0.25, "p_away": 0.25}, anchor)
        self.assertAlmostEqual(gaps["gap_home_pts"],
                               (0.5 - 0.4166666666666667) * 100)
        self.assertAlmostEqual(gaps["gap_draw_pts"], (0.25 - 0.275) * 100)
        self.assertAlmostEqual(gaps["max_abs_gap_pts"],
                               abs(gaps["gap_home_pts"]))

    def test_lambdas_from_xg_brighton_liverpool(self):
        lam_h, lam_a = mc.lambdas_from_xg(
            2.186666666666667, 1.2183333333333333,
            1.865, 1.1283333333333332,
            1.6136666666666666, 1.3481666666666667)
        # lam_h = 2.186667*1.218333/1.613667; lam_a = 1.865*1.128333/1.348167
        self.assertAlmostEqual(lam_h, 1.650953659712181, places=9)
        self.assertAlmostEqual(lam_a, 1.5608913339102484, places=9)

    def test_lambdas_from_team_records_xg_path(self):
        out = mc.lambdas_from_team_records(
            self.BRIGHTON, self.LIVERPOOL, self.E0_LEAGUE)
        self.assertEqual(out["source"], "xg")
        self.assertTrue(out["xg_available"])
        self.assertIsNone(out["fallback_reason"])
        self.assertAlmostEqual(out["lambda_home"], 1.650953659712181, places=9)
        self.assertAlmostEqual(out["lambda_away"], 1.5608913339102484, places=9)

    def test_lambdas_from_team_records_goals_fallback_sc1(self):
        # SC1 carries no xG (xg_populated 0) — the goals fallback must
        # fire. Split means are TEST-SUPPLIED (1.35 / 0.96, summing to
        # ~avg_goals 2.31); derived.json carries no split goals means.
        out = mc.lambdas_from_team_records(
            self.AYR, self.ARBROATH, self.SC1_LEAGUE,
            avg_home_goals=1.35, avg_away_goals=0.96)
        self.assertEqual(out["source"], "goals")
        self.assertFalse(out["xg_available"])
        self.assertIn("rule 20", out["fallback_reason"])
        # lam_h = 1.375*2.0/1.35; lam_a = 0.2857142857*1.25/0.96
        self.assertAlmostEqual(out["lambda_home"], 2.037037037037037, places=9)
        self.assertAlmostEqual(out["lambda_away"], 0.3720238095238095, places=9)

    def test_lambdas_from_team_records_refuses_to_invent_split_means(self):
        # xG absent AND no split means supplied -> ValueError, not a
        # guessed divisor. The caller must supply the means from the
        # match history.
        with self.assertRaises(ValueError):
            mc.lambdas_from_team_records(
                self.AYR, self.ARBROATH, self.SC1_LEAGUE)


if __name__ == "__main__":
    unittest.main(verbosity=2)
