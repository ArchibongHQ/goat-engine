#!/usr/bin/env python3
"""F-247 (9 Dec 2026): band-discounted confidence can exceed 100%.

The F7 fitted bands carry NEGATIVE discounts at 70%+ (-3.8), so
raw - gap exceeds 100: Esperance v Hammam Sousse, 2nd Half Double
Chance @1.04, raw_prob 97.4, confidence 101.2 on the 9 Dec board.
A confidence IS a probability and must stay in [0, 100].

The clip lives in three places: goat_scoring.confidence_from_raw
(the ONE place the band gap is subtracted for batch drivers),
the three inline `cand_conf = prob*100 - gap` sites in
goat_verifier_swap.evaluate_candidates, and the inline
`conf = raw_pct - band_gap(...)` in build_early_analysis.score_cand
(the early pass).

Run targeted only:
    cd files && python3 -m unittest tests.test_f247_confidence_clip -v
"""
import ast
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
STAGE = os.path.dirname(HERE)

import goat_scoring as gs


def _exec_defs(path, names, extra_ns):
    """Exec only the named top-level defs from a driver source (the
    drivers are scripts: importing them would run the whole analysis).
    Same pattern as test_fix2_f8._helpers."""
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    ns = dict(extra_ns)
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in names:
            code = ast.Module(body=[node], type_ignores=[])
            exec(compile(code, path, "exec"), ns)
    return ns


class TestConfidenceFromRawClip(unittest.TestCase):
    def test_fitted_negative_gap_saturates_at_99(self):
        # The 9 Dec Esperance case: raw 97.4, fitted uplift at 96.
        # Monotone map live (14 Dec 2026): clip is [1, 99], never 100.
        self.assertEqual(gs.confidence_from_raw(97.4, 96.0), 99.0)

    def test_low_end_saturates_at_1(self):
        # raw 0 with the corner -4 and thin -5 discounts on top of a
        # positive gap must not go below the [1, 99] floor.
        self.assertEqual(
            gs.confidence_from_raw(0.0, 30.0, corner=True, thin=True), 1.0)

    def test_interior_values_unchanged(self):
        # Fitted gap at the 50-60 midpoint (55) is -2.0, so
        # 80 - (-2.0) = 82.0 under the monotone map too (anchors
        # preserve band midpoints).
        self.assertAlmostEqual(gs.confidence_from_raw(80.0, 55.0), 82.0,
                               places=9)


class TestEarlyScoreCandClip(unittest.TestCase):
    def test_score_cand_clips_to_100(self):
        ns = _exec_defs(
            os.path.join(STAGE, "build_early_analysis.py"),
            {"band_gap", "lowvar", "score", "score_cand"},
            {"gs": gs,
             "MODEL": {"sr:match:1": {"data": 70}}})
        out = ns["score_cand"](
            "sr:match:1",
            {"raw": 0.974, "imp": 0.96, "ev": False,
             "conf_extra": 0, "news": 70})
        self.assertEqual(out["conf"], 100.0)

    def test_score_cand_low_end_clips_to_0(self):
        ns = _exec_defs(
            os.path.join(STAGE, "build_early_analysis.py"),
            {"band_gap", "lowvar", "score", "score_cand"},
            {"gs": gs,
             "MODEL": {"sr:match:1": {"data": 70}}})
        out = ns["score_cand"](
            "sr:match:1",
            {"raw": 0.0, "imp": 0.30, "ev": False,
             "conf_extra": 5, "news": 70})
        self.assertEqual(out["conf"], 0.0)


class TestVerifierSwapClipSites(unittest.TestCase):
    """goat_verifier_swap.py cannot drive evaluate_candidates without
    a full re-derived fixture, so these are source-text checks in the
    same style as test_f226_cut_family_keys.py: every inline
    cand_conf assignment must carry the [0, 100] clip."""

    def test_all_three_cand_conf_sites_clipped(self):
        with open(os.path.join(STAGE, "engine", "goat_verifier_swap.py"),
                  encoding="utf-8") as f:
            src = f.read()
        sites = [line.strip() for line in src.splitlines()
                 if "cand_conf =" in line or "cand_conf=" in line]
        self.assertEqual(len(sites), 3, sites)
        for line in sites:
            self.assertIn("min(100.0, max(0.0,", line, line)
        self.assertNotIn("cand_conf = prob * 100 - gap\n", src)
