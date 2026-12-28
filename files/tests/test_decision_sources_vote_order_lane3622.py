"""Slot 8 vote order tests (lane 3622, Issue 2).

Vote applying is order free. The sequential loop made the same
lawful votes land about 0.013 apart depending on arrival order.
One shared helper now computes the adjusted chance from the
before value in a single sum, preserving named weights and the
0.35 total cap, and records emit in canonical family, market,
specifier, outcome, probability order. Sorting votes and keeping
the sequential loop was refused, because order would still decide
the number. This branch stacks on slot 6 and must be restacked
after slot 7 lands; slot 7 waits on Peter decision 6.
"""
import itertools
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import decision_sources as ds


def votes():
    """Four lawful voting votes with unlike weights.

    Consensus fence, 28 December 2026: Perplexity and Gemini are
    audit only and never join a vote sum, so the cap test uses the
    four voting families with weights summing to 0.41.
    """
    rows = [
        ("betfair_exchange", 0.20, 0.9),
        ("live_odds_consensus", 0.10, 0.2),
        ("fixture_intel_panel", 0.06, 0.35),
        ("google_ai_mode", 0.05, 0.8),
    ]
    return [{"family": family, "weight": weight, "market": "1X2",
             "specifier": "", "outcome": "Home",
             "probability": probability, "source": "test"}
            for family, weight, probability in rows]


def leg():
    """One leg with a model chance of one half."""
    return {"market": "1X2", "specifier": "", "outcome": "Home",
            "p_stats": 0.5}


def candidate():
    """One candidate with a raw chance of one half."""
    return {"market": "1X2", "specifier": "", "outcome": "Home",
            "raw_prob": 0.5, "model_probability": 0.5}


class VoteOrderFree(unittest.TestCase):
    """Every arrival order lands on the same adjusted chance."""

    def test_leg_every_permutation_same_chance(self):
        results = set()
        for order in itertools.permutations(votes()):
            row = leg()
            ds.apply_votes_to_legs([row], list(order))
            results.add(round(row["p_stats"], 12))
        self.assertEqual(len(results), 1)

    def test_candidate_every_permutation_same_chance(self):
        results = set()
        for order in itertools.permutations(votes()):
            row = candidate()
            ds.apply_votes_to_candidates([row], list(order))
            results.add(round(row["raw_prob"], 12))
        self.assertEqual(len(results), 1)

    def test_records_emit_in_canonical_family_order(self):
        row = leg()
        records = ds.apply_votes_to_legs(
            [row], list(reversed(votes())))
        families = [record["family"] for record in records]
        self.assertEqual(families, sorted(families))

    def test_total_cap_preserved(self):
        # Named weights sum to 0.41, above the 0.35 cap, so the
        # scaled weights in the records must sum to the cap.
        row = leg()
        records = ds.apply_votes_to_legs([row], votes())
        self.assertAlmostEqual(
            sum(r["weight"] for r in records), 0.35, places=3)

    def test_single_vote_formula_unchanged(self):
        row = leg()
        ds.apply_votes_to_legs([row], votes()[:1])
        self.assertAlmostEqual(
            row["p_stats"], 0.5 + 0.20 * (0.9 - 0.5), places=12)


if __name__ == "__main__":
    unittest.main()
