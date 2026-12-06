"""Focused tests for D19 / Q8: game-state priors for the halves story.

Covers game_state_priors.py: the conditional Maia multipliers, the
stoppage-time uplift, the pre-match expectation over the half tensor,
exponential tilting, and the one-call halves hook.
Run from the staging dir:
    python3 -m unittest test_game_state_priors
"""

import unittest

from game_state_priors import (
    CLOSE_GAME_STOPPAGE_EXTRA_MIN,
    RED_CARD_GOAL_MULT,
    TRAILING_1_MULT,
    TRAILING_2_MULT,
    effective_second_half_minutes,
    expected_half_multipliers,
    state_adjusted_half_probs,
    state_goal_multiplier,
    tilt_tensor_for_second_half,
)


def _flat_tensor():
    """A symmetric toy tensor: every (h1,a1,h2,a2) with h,a in 0..1,
    equal weight -- P(home trails at HT) == P(away trails at HT)."""
    tensor = {}
    for h1 in (0, 1):
        for a1 in (0, 1):
            for h2 in (0, 1):
                for a2 in (0, 1):
                    tensor[(h1, a1, h2, a2)] = 1.0
    n = sum(tensor.values())
    return {k: v / n for k, v in tensor.items()}


def _flat_grid():
    return [[0.25, 0.25], [0.25, 0.25]]


class TestStateGoalMultiplier(unittest.TestCase):
    def test_maia_headline_numbers(self):
        self.assertEqual(state_goal_multiplier(-1), TRAILING_1_MULT)
        self.assertEqual(state_goal_multiplier(-1), 1.10)
        self.assertEqual(state_goal_multiplier(-2), TRAILING_2_MULT)
        self.assertEqual(state_goal_multiplier(-2), 1.20)
        self.assertEqual(state_goal_multiplier(-3), 1.20)

    def test_leading_is_unmeasured_not_zero(self):
        # Maia reports only the chasing side; the leader keeps 1.00.
        self.assertEqual(state_goal_multiplier(0), 1.00)
        self.assertEqual(state_goal_multiplier(1), 1.00)
        self.assertEqual(state_goal_multiplier(3), 1.00)

    def test_red_card_is_minus_thirty_percent(self):
        self.assertEqual(state_goal_multiplier(0, red_carded=True),
                         RED_CARD_GOAL_MULT)
        self.assertEqual(state_goal_multiplier(0, red_carded=True), 0.70)
        # Trailing by 1 AND a man down: the effects multiply.
        self.assertAlmostEqual(
            state_goal_multiplier(-1, red_carded=True), 1.10 * 0.70)

    def test_none_diff_rejected(self):
        with self.assertRaises(ValueError):
            state_goal_multiplier(None)


class TestEffectiveSecondHalfMinutes(unittest.TestCase):
    def test_close_game_runs_longer(self):
        mins, info = effective_second_half_minutes(1.0)
        self.assertEqual(mins, 45.0 + CLOSE_GAME_STOPPAGE_EXTRA_MIN)
        self.assertEqual(info["extra_min"], 1.0)

    def test_blowout_runs_nominal(self):
        mins, info = effective_second_half_minutes(0.0)
        self.assertEqual(mins, 45.0)
        self.assertEqual(info["extra_min"], 0.0)

    def test_half_close_is_half_extra(self):
        mins, _ = effective_second_half_minutes(0.5)
        self.assertEqual(mins, 45.5)


class TestExpectedHalfMultipliers(unittest.TestCase):
    def test_symmetric_tensor_gives_equal_multipliers(self):
        mults, info = expected_half_multipliers(_flat_tensor(), _flat_grid())
        self.assertAlmostEqual(mults["mult_h2_home"],
                              mults["mult_h2_away"], places=6)
        self.assertTrue(info["applied"])
        # Both trail equally often, so both multipliers exceed 1.0
        # (chasing uplift) plus the stoppage uplift.
        self.assertGreater(mults["mult_h2_home"], 1.0)

    def test_home_favourite_trails_less(self):
        # Tensor where home leads 1-0 at HT with prob 1: home never
        # chases (mult 1.0 x stoppage), away always chases by 1 (1.10).
        tensor = {(1, 0, 0, 0): 0.5, (1, 0, 1, 0): 0.5}
        mults, info = expected_half_multipliers(tensor, _flat_grid())
        self.assertLess(mults["mult_h2_away"], mults["mult_h2_home"] * 2)
        self.assertGreater(mults["mult_h2_away"], mults["mult_h2_home"])
        # Home: state mult 1.00 * stoppage (p_close=1 -> 46/45).
        self.assertAlmostEqual(mults["mult_h2_home"], 46.0 / 45.0, places=4)

    def test_empty_tensor_not_applied(self):
        mults, info = expected_half_multipliers({}, None)
        self.assertFalse(info["applied"])
        self.assertEqual(mults["mult_h2_home"], 1.0)

    def test_red_card_base_rate_term_is_tiny(self):
        # 0.10 red cards/match: 1 - 0.30 * 0.05 * 0.5 = 0.9925.
        mults, info = expected_half_multipliers(
            _flat_tensor(), _flat_grid(),
            red_card_rates={"home": 0.10, "away": 0.10})
        self.assertAlmostEqual(mults["red_card_mult_home"], 0.9925, places=4)
        self.assertTrue(info["red_card_rates_known"])

    def test_no_red_rates_flagged(self):
        _mults, info = expected_half_multipliers(_flat_tensor(), _flat_grid())
        self.assertFalse(info["red_card_rates_known"])
        self.assertEqual(info["red_card_mult_home"], 1.0)


class TestTiltTensor(unittest.TestCase):
    def test_tilt_preserves_total_mass(self):
        tilted = tilt_tensor_for_second_half(_flat_tensor(), 1.15, 1.05)
        self.assertAlmostEqual(sum(tilted.values()), 1.0, places=9)

    def test_unit_multipliers_leave_tensor_unchanged(self):
        tensor = _flat_tensor()
        tilted = tilt_tensor_for_second_half(tensor, 1.0, 1.0)
        for k in tensor:
            self.assertAlmostEqual(tilted[k], tensor[k], places=9)

    def test_tilt_raises_second_half_goal_mass(self):
        tensor = _flat_tensor()
        tilted = tilt_tensor_for_second_half(tensor, 1.20, 1.00)
        e_h2_before = sum(p * h2 for (_h1, _a1, h2, _a2), p in tensor.items())
        e_h2_after = sum(p * h2 for (_h1, _a1, h2, _a2), p in tilted.items())
        self.assertGreater(e_h2_after, e_h2_before)

    def test_empty_tensor(self):
        self.assertEqual(tilt_tensor_for_second_half({}, 1.2, 1.2), {})

    def test_nonpositive_multiplier_rejected(self):
        with self.assertRaises(ValueError):
            tilt_tensor_for_second_half(_flat_tensor(), 0.0, 1.0)


class TestStateAdjustedHalfProbs(unittest.TestCase):
    def test_returns_all_half_keys(self):
        probs, info = state_adjusted_half_probs(_flat_tensor(), _flat_grid())
        self.assertTrue(info["applied"])
        for key in ("p_h1_home", "p_h1_draw", "p_h1_away", "p_h2_home",
                    "p_h2_draw", "p_h2_away", "p_weh_home", "p_weh_away",
                    "p_1h_over05", "p_2h_over05", "p_bhu15_no"):
            self.assertIn(key, probs)
            self.assertGreaterEqual(probs[key], 0.0)
            self.assertLessEqual(probs[key], 1.0)

    def test_second_half_over_rises_with_chasing(self):
        # On the symmetric tensor the chasing + stoppage uplift raises
        # P(2H Over 0.5) vs the untilted tensor.
        from story_selector import half_probs_from_tensor
        base = half_probs_from_tensor(_flat_tensor())
        adj, _info = state_adjusted_half_probs(_flat_tensor(), _flat_grid())
        self.assertGreater(adj["p_2h_over05"], base["p_2h_over05"])
        # First-half probabilities are untouched by a 2H-only tilt.
        self.assertAlmostEqual(adj["p_1h_over05"], base["p_1h_over05"],
                               places=9)

    def test_empty_tensor_returns_empty(self):
        probs, info = state_adjusted_half_probs({}, None)
        self.assertEqual(probs, {})
        self.assertFalse(info["applied"])


if __name__ == "__main__":
    unittest.main()
