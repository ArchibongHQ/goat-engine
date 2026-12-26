"""Slot 2 clamp laundering tests (lane 3622, Issue 2).

A meaningless measurement must earn nothing. Not-a-number, infinity,
a boolean, and an integer too large to convert used to clamp to a
perfect 1.0 (or crash), so a corrupted card scored as fully
supported. The fix returns None, which every caller already treats
as missing and scores as zero. Lawful finite values keep clamping
exactly as before. Imported Oracle clamps are untouched.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_core as arb


class ClampRefusesMeaningless(unittest.TestCase):
    """_clamp01 refuses values that are not measurements."""

    def test_nan_is_missing_not_perfect(self):
        self.assertIsNone(arb._clamp01(float("nan")))

    def test_positive_infinity_is_missing(self):
        self.assertIsNone(arb._clamp01(float("inf")))

    def test_negative_infinity_is_missing(self):
        self.assertIsNone(arb._clamp01(float("-inf")))

    def test_true_is_missing_not_perfect(self):
        self.assertIsNone(arb._clamp01(True))

    def test_false_is_missing(self):
        self.assertIsNone(arb._clamp01(False))

    def test_huge_integer_is_missing_not_a_crash(self):
        self.assertIsNone(arb._clamp01(10 ** 400))

    def test_nan_word_is_missing(self):
        self.assertIsNone(arb._clamp01("nan"))

    def test_infinity_word_is_missing(self):
        self.assertIsNone(arb._clamp01("inf"))


class ClampKeepsLawfulValues(unittest.TestCase):
    """Finite measurements clamp exactly as before the fix."""

    def test_fraction_passes_through(self):
        self.assertEqual(arb._clamp01(0.5), 0.5)

    def test_zero_and_one_pass_through(self):
        self.assertEqual(arb._clamp01(0), 0.0)
        self.assertEqual(arb._clamp01(1), 1.0)

    def test_finite_above_one_still_clamps(self):
        self.assertEqual(arb._clamp01(1.5), 1.0)

    def test_finite_below_zero_still_clamps(self):
        self.assertEqual(arb._clamp01(-0.5), 0.0)

    def test_missing_and_garbage_stay_missing(self):
        self.assertIsNone(arb._clamp01(None))
        self.assertIsNone(arb._clamp01("present"))


class CoverageRefusesMeaningless(unittest.TestCase):
    """Coverage fractions earn nothing from meaningless values."""

    def test_boolean_coverage_earns_nothing(self):
        self.assertEqual(
            arb._coverage_fraction({"weather": True}), 0.0)

    def test_nan_and_infinity_coverage_earn_nothing(self):
        self.assertEqual(
            arb._coverage_fraction({"weather": float("nan")}), 0.0)
        self.assertEqual(
            arb._coverage_fraction({"weather": float("inf")}), 0.0)

    def test_word_and_number_coverage_unchanged(self):
        self.assertEqual(
            arb._coverage_fraction({"weather": "fresh"}), 1.0)
        self.assertEqual(
            arb._coverage_fraction({"weather": 0.5}), 0.5)


class ScoreCardNamesMeaninglessMissing(unittest.TestCase):
    """A corrupted honesty value scores zero and is named missing."""

    def test_nan_honesty_scores_zero_and_is_named(self):
        result = arb.score_card({"honesty_prior": float("nan")})
        self.assertEqual(result["components"]["honesty"], 0.0)
        self.assertIn("honesty", result["missing"])

    def test_true_honesty_scores_zero_and_is_named(self):
        result = arb.score_card({"honesty_prior": True})
        self.assertEqual(result["components"]["honesty"], 0.0)
        self.assertIn("honesty", result["missing"])


if __name__ == "__main__":
    unittest.main()
