#!/usr/bin/env python3
"""Staged wiring test — RUNS ONLY AFTER patch_02 lands.

This test asserts the patch_02 wiring in the LIVE ``significance_gate``
module: the informational ``logpool`` block appears when a labelled
market_source is supplied, AND the RPS accept decision is IDENTICAL
with and without it. It SKIPS (does not fail) before landing, by
checking for the ``logpool_market_source`` parameter first — a skipped
test before landing, a real assertion after.

Run after landing: python3 tests/test_a4_wiring_after_landing.py
"""
import inspect
import os
import sys
import unittest

sys.path.insert(0, os.path.join(
    os.path.expanduser("~"),
    "workspace/goals/daily-oracle-report-pipeline/files"))

import significance_gate


def _rows(n):
    outcomes = (["home"] * 6 + ["draw"] * 2 + ["away"] * 2)
    rows = []
    for i in range(n):
        o = outcomes[i % 10]
        rows.append({"eventId": f"sr:match:100000{i}",
                     "probabilities": {"home": 0.75, "draw": 0.125,
                                       "away": 0.125},
                     "market_probabilities": {"home": 0.45, "draw": 0.275,
                                              "away": 0.275},
                     "outcome": o})
    return rows


_HAS_WIRING = ("logpool_market_source" in
               inspect.signature(significance_gate.gate_check_for_review)
               .parameters)


@unittest.skipUnless(_HAS_WIRING,
                     "patch_02 not landed yet (no logpool_market_source "
                     "parameter) — run this test after landing")
class TestLogpoolWiring(unittest.TestCase):
    def test_logpool_block_present_and_rps_decision_unchanged(self):
        rows = _rows(400)
        plain = significance_gate.gate_check_for_review(rows)
        wired = significance_gate.gate_check_for_review(
            rows, logpool_market_source="sportybet-ng proportional")
        # the RPS decision is identical with and without the block:
        self.assertEqual(plain["accept"], wired["accept"])
        self.assertEqual(plain["delta"], wired["delta"])
        self.assertEqual(plain["ci_lower"], wired["ci_lower"])
        self.assertEqual(plain["ci_upper"], wired["ci_upper"])
        # and the block itself ran and accepted (informative model):
        self.assertEqual(wired["summary"]["logpool"]["status"], "ok")
        self.assertTrue(wired["summary"]["logpool"]["accept"])
        self.assertGreater(wired["summary"]["logpool"]["w"], 0.0)

    def test_logpool_block_not_available_without_market_source(self):
        rows = _rows(400)
        result = significance_gate.gate_check_for_review(rows)
        self.assertEqual(result["summary"]["logpool"]["status"],
                         "not_available")


if __name__ == "__main__":
    unittest.main(verbosity=2)
