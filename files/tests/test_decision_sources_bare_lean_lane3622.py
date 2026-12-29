"""Slot 5 bare lean tests (lane 3622, Issue 2).

A direction word with no recorded magnitude used to vote at an
invented 62 percent. Bare lean now earns nothing until a lawful
fraction magnitude is recorded beside it. A corrupt magnitude
earns nothing too, and a percent-shaped magnitude stays refused
under slot 3 words instead of being entrenched here.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import decision_sources as ds


def context(value):
    """One present family row carrying the given value block."""
    return {"betfair_exchange": {
        "status": "present", "source": "test",
        "retrieved_at": "2026-12-29T06:00:00+00:00",
        "value": value}}


class BareLeanEarnsNothing(unittest.TestCase):
    """Direction alone, or with a corrupt magnitude, makes no vote."""

    def test_bare_home_lean_makes_no_vote(self):
        self.assertEqual(
            ds.votes_from_context(context({"lean": "home"})), [])

    def test_bare_direction_word_makes_no_vote(self):
        self.assertEqual(
            ds.votes_from_context(context({"direction": "over"})), [])

    def test_corrupt_magnitude_makes_no_vote(self):
        for magnitude in (62, 1.5, 0, 1, -0.5, float("nan"),
                          float("inf"), True, 10 ** 400, "strong"):
            with self.subTest(magnitude=repr(magnitude)):
                self.assertEqual(ds.votes_from_context(context(
                    {"lean": "home",
                     "lean_probability": magnitude})), [])


class MeasuredLeanStillVotes(unittest.TestCase):
    """A lean with a lawful fraction magnitude votes as before."""

    def test_measured_lean_votes_at_recorded_magnitude(self):
        votes = ds.votes_from_context(context(
            {"lean": "home", "lean_probability": 0.7}))
        self.assertEqual(len(votes), 1)
        self.assertEqual(votes[0]["probability"], 0.7)
        self.assertEqual(votes[0]["outcome"], "Home")


if __name__ == "__main__":
    unittest.main()
