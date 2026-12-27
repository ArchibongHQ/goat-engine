"""Slot 4 apply guard tests (lane 3622, Issue 2).

Both apply paths trusted a vote probability directly, so a vote
carrying 100 moved a leg chance of 0.5 to the 0.999 saturation
clip. Words agree with slot 3: source probabilities are fractions,
anything else earns nothing. A refused vote leaves the leg and the
candidate byte for byte unchanged and writes no contribution. The
designed saturation clip for lawful votes stays.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import decision_sources as ds


def vote(probability):
    """One matching vote carrying the given probability."""
    return {"family": "betfair_exchange", "weight": 0.12,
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


UNLAWFUL = [100, 62, 1.5, 1, 0, -0.5, float("nan"), float("inf"),
            True, 10 ** 400, None, "present"]


class LegApplyRefusesUnlawfulVotes(unittest.TestCase):
    """apply_votes_to_legs earns nothing from unlawful votes."""

    def test_each_unlawful_vote_leaves_leg_unchanged(self):
        for probability in UNLAWFUL:
            with self.subTest(probability=repr(probability)):
                row = leg()
                records = ds.apply_votes_to_legs(
                    [row], [vote(probability)])
                self.assertEqual(records, [])
                self.assertEqual(row["p_stats"], 0.5)
                self.assertFalse(row["decision_sources"]["affects_selections"])

    def test_lawful_vote_still_moves_leg(self):
        row = leg()
        records = ds.apply_votes_to_legs([row], [vote(0.9)])
        self.assertEqual(len(records), 1)
        self.assertGreater(row["p_stats"], 0.5)
        self.assertLess(row["p_stats"], 0.9)

    def test_unlawful_vote_beside_lawful_earns_nothing(self):
        row, clean = leg(), leg()
        ds.apply_votes_to_legs([row], [vote(100), vote(0.9)])
        ds.apply_votes_to_legs([clean], [vote(0.9)])
        self.assertEqual(row["p_stats"], clean["p_stats"])


class CandidateApplyRefusesUnlawfulVotes(unittest.TestCase):
    """apply_votes_to_candidates earns nothing from unlawful votes."""

    def test_each_unlawful_vote_leaves_candidate_unchanged(self):
        for probability in UNLAWFUL:
            with self.subTest(probability=repr(probability)):
                row = candidate()
                records = ds.apply_votes_to_candidates(
                    [row], [vote(probability)])
                self.assertEqual(records, [])
                self.assertEqual(row["raw_prob"], 0.5)
                self.assertFalse(row["decision_sources"]["affects_selections"])

    def test_lawful_vote_still_moves_candidate(self):
        row = candidate()
        records = ds.apply_votes_to_candidates([row], [vote(0.9)])
        self.assertEqual(len(records), 1)
        self.assertGreater(row["raw_prob"], 0.5)

    def test_candidate_percent_raw_shape_stays_lawful(self):
        # The candidate raw field has a documented percent shape;
        # slot 3 left its divide untouched and so does this slot.
        row = candidate()
        row["raw_prob"] = 62
        row["model_probability"] = 62
        ds.apply_votes_to_candidates([row], [vote(0.62)])
        self.assertAlmostEqual(row["raw_prob"], 0.62, places=6)


if __name__ == "__main__":
    unittest.main()
