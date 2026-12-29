"""Slot 3 percent probability tests (lane 3622, Issue 2).

Source probabilities are fractions. A value above one used to be
divided by one hundred, so a corrupt 1.5 voted at 0.015 and a
percent-shaped 62 voted at 0.62 with no record saying which shape
the producer meant. Above one is now refused and earns no vote.
The lawful candidate raw probability divide in the apply path is a
different field with a documented percent shape and is untouched.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import decision_sources as ds


def context(probability):
    """One present family row carrying a single probability."""
    return {"betfair_exchange": {
        "status": "present", "source": "test",
        "retrieved_at": "2026-12-29T06:00:00+00:00",
        "value": {"probability": probability, "outcome": "Home",
                  "market": "1X2", "specifier": ""}}}


class ProbIsFractionOnly(unittest.TestCase):
    """_prob accepts fractions and refuses everything else."""

    def test_fraction_passes_through(self):
        self.assertEqual(ds._prob(0.62), 0.62)

    def test_percent_shape_is_refused(self):
        self.assertIsNone(ds._prob(62))

    def test_just_above_one_is_refused_not_divided(self):
        self.assertIsNone(ds._prob(1.5))

    def test_hundred_is_refused(self):
        self.assertIsNone(ds._prob(100))

    def test_zero_and_one_stay_refused(self):
        self.assertIsNone(ds._prob(0))
        self.assertIsNone(ds._prob(1))

    def test_negative_nan_infinity_refused(self):
        self.assertIsNone(ds._prob(-0.5))
        self.assertIsNone(ds._prob(float("nan")))
        self.assertIsNone(ds._prob(float("inf")))

    def test_boolean_and_huge_integer_refused(self):
        self.assertIsNone(ds._prob(True))
        self.assertIsNone(ds._prob(10 ** 400))


class PercentVoteEarnsNothing(unittest.TestCase):
    """A percent-shaped source row produces no vote at all."""

    def test_percent_row_makes_no_vote(self):
        self.assertEqual(ds.votes_from_context(context(62)), [])

    def test_fraction_row_still_votes(self):
        votes = ds.votes_from_context(context(0.62))
        self.assertEqual(len(votes), 1)
        self.assertEqual(votes[0]["probability"], 0.62)


if __name__ == "__main__":
    unittest.main()
