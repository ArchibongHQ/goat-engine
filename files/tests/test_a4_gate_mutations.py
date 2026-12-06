#!/usr/bin/env python3
"""Staged MUTATION tests for the RPS significance gate (A4 ratification).

STAGED: these tests live in the A4 staging dir and import the LIVE
``significance_gate`` module read-only (they never modify it). They prove
the gate can go red and can block a sub-minN move — i.e. that each guard
in the gate is load-bearing, by showing the exact mutant that removes it
would let a bad move through. If any of these tests ever fails, the guard
it covers has silently died.

The live suite (test_item4_gate.py) already covers the gate's normal
behaviour; these tests cover the mutants. A gate that has never been seen
going red is not a gate (A3's prove-it-can-go-red rule).

Run: python3 tests/test_a4_gate_mutations.py  (stdlib unittest only)
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(
    os.path.expanduser("~"),
    "workspace/goals/daily-oracle-report-pipeline/files"))

from significance_gate import (
    MIN_N, EFFECT_FLOOR, gate_check_for_review, significance_accept_gate,
)


def _rps_rows(n, baseline_probs, candidate_probs=None):
    """SYNTHETIC build_rows-shaped rows (same generator as the live
    suite): outcomes cycle home/draw/away 6/2/2."""
    outcomes = (["home"] * 6 + ["draw"] * 2 + ["away"] * 2)
    base_rows, cand_rows = [], []
    for i in range(n):
        outcome = outcomes[i % 10]
        base_rows.append({"eventId": f"sr:match:100000{i}",
                          "probabilities": dict(zip(
                              ("home", "draw", "away"), baseline_probs)),
                          "outcome": outcome})
        if candidate_probs is not None:
            cand_rows.append({"eventId": f"sr:match:100000{i}",
                              "probabilities": dict(zip(
                                  ("home", "draw", "away"), candidate_probs)),
                              "outcome": outcome})
    return base_rows, (cand_rows or None)


class TestGateMutations(unittest.TestCase):
    def test_mutation_minn_30_would_accept_n263(self):
        # The 2 Dec population (n=263) with a genuinely better candidate
        # (RPS 0.021 vs 0.234): the REAL gate blocks it
        # (INSUFFICIENT_SAMPLES). The MUTANT with min_n lowered to 30
        # accepts it. minN 300 is therefore the load-bearing guard —
        # remove it and the 2 Dec review would move weights on 263 rows.
        rows, cand = _rps_rows(263, (0.4, 0.3, 0.3), (0.6, 0.2, 0.2))
        real = gate_check_for_review(rows, candidate_rows=cand)
        self.assertFalse(real["accept"])
        self.assertIn("INSUFFICIENT_SAMPLES", real["reason"])
        # drive the mutant through the low-level gate with min_n=30:
        from significance_gate import rps_series
        base = rps_series(rows)
        cand_s = rps_series(cand)
        mutant_low = significance_accept_gate(base, cand_s, min_n=30)
        self.assertTrue(mutant_low["accept"], mutant_low)
        self.assertLess(mutant_low["delta"], -0.01)

    def test_mutation_inverted_ci_would_accept_noise(self):
        # Noise candidate: mean delta -0.005 but sd 0.2 over 400 rows —
        # the 95% CI straddles zero. The REAL gate rejects (CI upper >=
        # 0). The MUTANT with the comparison flipped (accept iff
        # ci_upper >= 0) accepts it. The CI direction is load-bearing.
        baseline = [0.20] * 400
        candidate = [0.20 + d for d in ([0.195] * 200 + [-0.205] * 200)]
        real = significance_accept_gate(baseline, candidate)
        self.assertFalse(real["accept"])
        self.assertGreaterEqual(real["ci_upper"], 0.0)
        # mutant: same numbers, inverted accept rule
        mutant_accepts = real["ci_upper"] >= 0
        self.assertTrue(mutant_accepts)

    def test_mutation_floor_removed_would_pass_trivial_delta(self):
        # Trivial delta |d| = 0.001 < floor 0.002 at n=400 with a tight
        # CI (constant diffs, so the CI is a point). The REAL gate
        # rejects BELOW_EFFECT_SIZE_FLOOR before bootstrapping. The
        # MUTANT with the floor removed (floor=0) accepts it — a
        # meaningless 0.001 RPS "improvement" would ship.
        baseline = [0.20] * 400
        candidate = [0.199] * 400
        real = significance_accept_gate(baseline, candidate)
        self.assertFalse(real["accept"])
        self.assertIn("BELOW_EFFECT_SIZE_FLOOR", real["reason"])
        mutant = significance_accept_gate(baseline, candidate,
                                          effect_size_floor=0.0)
        self.assertTrue(mutant["accept"], mutant)
        self.assertEqual(mutant["effect_size"], 0.001)

    def test_gate_blocks_sub_minn_even_when_effect_is_huge(self):
        # A massive effect (delta -0.20, twenty times the floor) at
        # n=299 is STILL blocked: minN is a hard bar, not a trade-off
        # against effect size. At n=300 the same effect passes.
        base = [0.40] * 299
        cand = [0.20] * 299
        blocked = significance_accept_gate(base, cand)
        self.assertFalse(blocked["accept"])
        self.assertIn("INSUFFICIENT_SAMPLES", blocked["reason"])
        base300 = [0.40] * 300
        cand300 = [0.20] * 300
        passed = significance_accept_gate(base300, cand300)
        self.assertTrue(passed["accept"], passed)

    def test_gate_goes_red_on_the_2dec_review_shape(self):
        # The exact 2 Dec 06:30 review shape, twice (plan H4): no
        # candidate, and a genuinely better candidate — both FAIL
        # measurement-only. This is the ratification's own proof that
        # the live gate goes red on the real population size.
        rows, _ = _rps_rows(263, (0.4, 0.3, 0.3))
        no_cand = gate_check_for_review(rows)
        self.assertFalse(no_cand["accept"])
        self.assertIn("MEASUREMENT ONLY", no_cand["reason"])
        self.assertEqual(no_cand["summary"]["n"], 263)
        rows2, cand2 = _rps_rows(263, (0.4, 0.3, 0.3), (0.6, 0.2, 0.2))
        with_cand = gate_check_for_review(rows2, candidate_rows=cand2)
        self.assertFalse(with_cand["accept"])
        self.assertIn("INSUFFICIENT_SAMPLES", with_cand["reason"])
        # the candidate is genuinely better on RPS, yet still blocked:
        # (this generator's numbers are 0.225 vs 0.200; the item-4
        # builder's stored evidence gate_263_with_candidate.json shows
        # the same shape at 0.234 vs 0.021 with a sharper candidate.)
        self.assertLess(with_cand["summary"]["candidate_rps"],
                        with_cand["summary"]["baseline_rps"])

    def test_gate_constants_are_the_plan_values(self):
        # The plan's numbers, pinned: minN 300, floor 0.002. If a
        # future edit changes either, this test — not a silent drift —
        # is what catches it.
        self.assertEqual(MIN_N, 300)
        self.assertEqual(EFFECT_FLOOR, 0.002)


if __name__ == "__main__":
    unittest.main(verbosity=2)
