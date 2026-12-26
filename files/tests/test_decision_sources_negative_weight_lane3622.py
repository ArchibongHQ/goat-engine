"""Slot 6 negative weight tests (lane 3622, Issue 2).

Lawful producers never write a negative weight. The apply boundary
scaled by the signed weight sum, so near-zero cancelling weights
landed a chance at the saturation clip and exactly cancelling
weights divided by zero and crashed. A weight below zero is now
refused by name, zero earns nothing, and a corrupt weight earns
nothing. Refusals are named in the decision_sources block and
never appear as contributions.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import decision_sources as ds


def vote(weight, probability=0.9):
    """One matching vote carrying the given weight."""
    return {"family": "betfair_exchange", "weight": weight,
            "market": "1X2", "specifier": "", "outcome": "Home",
            "probability": probability, "source": "test"}


def leg():
    """One leg with a model chance of one half."""
    return {"market": "1X2", "specifier": "", "outcome": "Home",
            "p_stats": 0.5}


def candidate():
    """One candidate with a raw chance of one half."""
    return {"market": "1X2", "specifier": "", "outcome": "Home",
            "raw_prob": 0.5, "model_probability": 0.5}


class NegativeWeightRefused(unittest.TestCase):
    """Negative, zero, and corrupt weights earn nothing, by name."""

    def test_negative_weight_leg_unchanged_and_named(self):
        row = leg()
        records = ds.apply_votes_to_legs([row], [vote(-0.12)])
        self.assertEqual(records, [])
        self.assertEqual(row["p_stats"], 0.5)
        block = row["decision_sources"]
        self.assertFalse(block["affects_selections"])
        self.assertEqual(block["contributions"], [])
        self.assertIn("negative_weight_refused",
                      [r["reason"] for r in block["refusals"]])

    def test_cancelling_weights_do_not_crash_or_saturate(self):
        row = leg()
        records = ds.apply_votes_to_legs(
            [row], [vote(0.12), vote(-0.12, 0.1)])
        self.assertEqual(len(records), 1)
        self.assertGreater(row["p_stats"], 0.5)
        self.assertLess(row["p_stats"], 0.9)

    def test_zero_weight_earns_nothing(self):
        row = leg()
        records = ds.apply_votes_to_legs([row], [vote(0)])
        self.assertEqual(records, [])
        self.assertEqual(row["p_stats"], 0.5)
        self.assertFalse(
            row["decision_sources"]["affects_selections"])

    def test_corrupt_weights_earn_nothing(self):
        for weight in (float("nan"), float("inf"), True,
                       10 ** 400, None, "heavy"):
            with self.subTest(weight=repr(weight)):
                row = leg()
                records = ds.apply_votes_to_legs(
                    [row], [vote(weight)])
                self.assertEqual(records, [])
                self.assertEqual(row["p_stats"], 0.5)

    def test_negative_weight_candidate_unchanged_and_named(self):
        row = candidate()
        records = ds.apply_votes_to_candidates([row], [vote(-0.12)])
        self.assertEqual(records, [])
        self.assertEqual(row["raw_prob"], 0.5)
        block = row["decision_sources"]
        self.assertFalse(block["affects_selections"])
        self.assertIn("negative_weight_refused",
                      [r["reason"] for r in block["refusals"]])

    def test_lawful_weight_still_moves_both_paths(self):
        row, cand = leg(), candidate()
        self.assertEqual(len(ds.apply_votes_to_legs(
            [row], [vote(0.12)])), 1)
        self.assertEqual(len(ds.apply_votes_to_candidates(
            [cand], [vote(0.12)])), 1)
        self.assertGreater(row["p_stats"], 0.5)
        self.assertGreater(cand["raw_prob"], 0.5)
        self.assertTrue(
            row["decision_sources"]["affects_selections"])


if __name__ == "__main__":
    unittest.main()
