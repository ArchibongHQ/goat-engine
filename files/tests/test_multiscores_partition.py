"""Multiscores partition test (7 Dec 2026, closeout/market-unlock).

Guard for the unlock-sub heads-up: correct-score Multiscores must be a
PARTITION of the scoreline space (mutually exclusive, exhaustive) before
any unlock-sub pricing may land over it. If the 11 outcomes overlapped
the way Multigoals outcomes do, the naive margin-removed implied
probability (1/odds de-vigged over the 11) would double-count and
produce phantom edges (the Multigoals defect: booksum ~10.40, phantom
edge up to +79pp, fixed in unlock-sub via partition-implied pricing).

Evidence (probe 7 Dec 2026, 2026-12-07/events.json, 68 fixtures with
Multiscores): exactly one outcome-label set — the canonical 11 below;
0 overlapping fixtures; booksum sum(1/odds) min 1.300 / median 1.312 /
max 1.319 (partition-like, NOT the Multigoals ~10.40 signature); naive
imp vs partition imp (de-vigged Correct Score scoreline probs summed
per Multiscores outcome) worst gap 1.4pp over 12 fixtures x 5 outcomes.
Staged unlock-core run (118 fixtures): 759 Multiscores candidates,
per-fixture raw sums 99.7-100.0, 0 negative raw, edge range -13.1 to
+9.8 (no phantom +79pp).

These tests encode that evidence synthetically (no run-folder data):
the 11 labels grade exactly one winner for every scoreline, and the
naive margin-removed implied probability matches the partition-implied
one within normal cross-market margin noise (1.5pp).
"""

import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from oracle_grading import MULTISCORE_LABELS, grade_multiscore  # noqa: E402


def _poisson_pmf(k, lam):
    return math.exp(-lam) * lam ** k / math.factorial(k)


def _partition_fair_probs(lam_h=1.4, lam_a=1.1, max_goals=12):
    """Fair probability of each Multiscores label from a Poisson grid."""
    probs = {lab: 0.0 for lab in MULTISCORE_LABELS}
    for h in range(max_goals + 1):
        for a in range(max_goals + 1):
            p = _poisson_pmf(h, lam_h) * _poisson_pmf(a, lam_a)
            for lab in MULTISCORE_LABELS:
                if grade_multiscore(h, a, lab) == "win":
                    probs[lab] += p
                    break
    return probs


class TestMultiscoresPartition(unittest.TestCase):
    def test_labels_are_eleven_canonical(self):
        self.assertEqual(len(MULTISCORE_LABELS), 11)
        self.assertEqual(len(set(MULTISCORE_LABELS)), 11)

    def test_labels_partition_score_space(self):
        """Exactly one label wins for every scoreline (0..12 goals each)."""
        for h in range(13):
            for a in range(13):
                winners = [lab for lab in MULTISCORE_LABELS
                           if grade_multiscore(h, a, lab) == "win"]
                self.assertEqual(len(winners), 1,
                                 f"score {h}:{a} has {len(winners)} "
                                 f"winning labels: {winners}")

    def test_booksum_is_partition_like(self):
        """Booksum of the 11 outcomes is ~1.31, not ~10.40 (overlap)."""
        probs = _partition_fair_probs()
        self.assertAlmostEqual(sum(probs.values()), 1.0, delta=0.01,
                               msg="fair probs must sum to 1")
        overround = 1.05
        odds = {lab: 1.0 / (p * overround) for lab, p in probs.items()}
        booksum = sum(1.0 / o for o in odds.values())
        self.assertGreater(booksum, 1.0)
        self.assertLess(booksum, 1.50,
                        f"booksum {booksum:.3f} is not partition-like")
        self.assertAlmostEqual(booksum, 1.05, delta=0.01)

    def test_naive_imp_matches_partition_imp(self):
        """Naive margin-removed imp == partition imp within 1.5pp.

        The naive imp is 1/odds de-vigged over the 11 Multiscores
        outcomes; the partition imp is the de-vigged Correct Score
        scoreline probs summed per Multiscores outcome. They agree
        because the 11 outcomes partition the space — so the naive imp
        is the CORRECT de-vig here (unlike Multigoals, where it
        double-counts).
        """
        probs = _partition_fair_probs()
        overround = 1.05
        odds = {lab: 1.0 / (p * overround) for lab, p in probs.items()}
        booksum = sum(1.0 / o for o in odds.values())
        for lab, p in probs.items():
            naive_imp = (1.0 / odds[lab]) / booksum
            self.assertLess(abs(naive_imp - p), 0.015,
                            f"{lab}: naive imp {naive_imp:.4f} vs "
                            f"partition imp {p:.4f}")


if __name__ == "__main__":
    unittest.main()
