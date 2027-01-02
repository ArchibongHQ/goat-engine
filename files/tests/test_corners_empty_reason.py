#!/usr/bin/env python3
"""Corners 10 empty reason truth (19 Dec 2026, slice CZ).

On the 19 Dec shipped board Corners 10 had 0 legs and the
empty reason claimed no positive-edge corners best line,
while 62 fixtures carried a corners best line and 32 had
positive edge. The legs died on parity evidence, audit and
clean gates. The reason must name the counted drops, once
per fixture, and never claim no signal existed.

Restacked 29 Dec 2026 onto current main: the clean floor is now
a ranking label, so the negative cases use gates that still drop
today (invalid best line, clean-pool coherence quarantine). The
reason contract is unchanged: counted drop names in the empty
reason, no "no positive-edge" claim.

Run from files/tests:
  python3 -m unittest test_corners_empty_reason -v
"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_empty_slip_categories import build, family_board  # noqa: E402


class TestCornersEmptyReason(unittest.TestCase):
    def setUp(self):
        self._env = mock.patch.dict(os.environ, {
            "GOAT_BATCHC_CORNERS_NB": "1",
            "GOAT_CORNERS_PROOF_FILE": os.path.join(
                os.path.dirname(os.path.abspath(__file__)),
                "fixtures", "corners_proof_passing.json")})
        self._env.start()
        self.addCleanup(self._env.stop)

    def test_invalid_best_line_drops_are_counted_not_denied(self):
        vs = family_board(6)
        for v in vs:
            # A family signal exists (the recorded best_line) but
            # the line is not valid, so no candidate is built.
            v["evaluated_families"]["corners"]["best_line"]["odds"] = 0
        out = build(vs)
        slip = out["corners_10"]
        self.assertEqual(slip["legs"], [])
        reason = slip["empty_reason"] or ""
        self.assertNotIn("no positive-edge", reason)
        self.assertIn("invalid_best_line=6", reason)

    def test_clean_gate_drops_are_counted(self):
        vs = family_board(4)
        for v in vs:
            # Probability proof basis mismatch drops every
            # corners synthetic leg at parity, before the
            # clean pool. The empty reason names that exact
            # counted gate, never a vaguer clean_gate label.
            bl = v["evaluated_families"]["corners"]["best_line"]
            bl["raw_prob"] = 1.0
            bl["confidence"] = 1.0
            bl["c_hat"] = 1.0
        out = build(vs)
        slip = out["corners_10"]
        self.assertEqual(slip["legs"], [])
        reason = slip["empty_reason"] or ""
        self.assertNotIn("no positive-edge", reason)
        self.assertIn("ev_basis_mismatch=4", reason)


if __name__ == "__main__":
    unittest.main()
