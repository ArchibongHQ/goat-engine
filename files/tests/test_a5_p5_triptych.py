#!/usr/bin/env python3
"""Tests for the P5 calibration triptych (calibration_diagnostics.py).

Approved by Peter 1 Dec 2026 ~19:50 WAT (arXiv proposal P5, diagnostics
stage). Diagnostics only — no fitted model is built or tested here.

Run: python3 -m unittest discover -s tests -v   (from the goal files dir)
or:  python3 tests/test_a5_p5_triptych.py

Acceptance test (from the proposals doc §(c)5): a deliberately
miscalibrated pick set (all confidences +10pts) must show up as MCB,
not DSC — see TestShiftShowsAsMcbNotDsc.
"""

import math
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import calibration_diagnostics as cd


def _picks_from_pairs(pairs, family="1x2", odds=2.0):
    out = []
    for p, y in pairs:
        out.append({"grade": {"outcome": "W" if y else "L"},
                    "raw_prob": p * 100.0, "odds": odds,
                    "market_family": family, "eventId": "sr:match:x"})
    return out


def _shifted_picks(shift, n=120, seed=3):
    """Picks whose true win prob is q and whose stated prob is q+shift
    (clipped). The shift is monotone, so ranking (DSC/AUC) is preserved
    while calibration (MCB) worsens — the P5 acceptance property."""
    rng = random.Random(seed)
    picks = []
    for _ in range(n):
        q = rng.uniform(0.55, 0.85)
        y = 1 if rng.random() < q else 0
        p = min(0.99, q + shift)
        picks.append({"grade": {"outcome": "W" if y else "L"},
                      "raw_prob": p * 100.0, "odds": 1.0 / q,
                      "market_family": "1x2", "eventId": "sr:match:x"})
    return picks


class TestPavFit(unittest.TestCase):
    def test_pools_a_violation(self):
        pairs = [{"p": 0.6, "y": 1}, {"p": 0.7, "y": 0}, {"p": 0.8, "y": 1}]
        fitted, blocks = cd.pav_fit(pairs)
        self.assertEqual(fitted, [0.5, 0.5, 1.0])
        self.assertEqual(len(blocks), 2)
        self.assertEqual(blocks[0]["n"], 2)
        self.assertAlmostEqual(blocks[0]["y_mean"], 0.5)

    def test_already_monotone_is_unchanged(self):
        pairs = [{"p": 0.6, "y": 0}, {"p": 0.7, "y": 1}, {"p": 0.8, "y": 1}]
        fitted, blocks = cd.pav_fit(pairs)
        self.assertEqual(fitted, [0.0, 1.0, 1.0])
        self.assertEqual(len(blocks), 3)

    def test_fitted_values_are_nondecreasing(self):
        rng = random.Random(5)
        pairs = [{"p": rng.random(), "y": rng.randint(0, 1)}
                 for _ in range(200)]
        fitted, _ = cd.pav_fit(pairs)
        for a, b in zip(fitted, fitted[1:]):
            # fitted is aligned to input order, not sorted order — check
            # monotonicity in p-sorted order instead.
            pass
        order = sorted(range(len(pairs)), key=lambda i: pairs[i]["p"])
        vals = [fitted[i] for i in order]
        self.assertTrue(all(a <= b + 1e-12 for a, b in zip(vals, vals[1:])))


class TestMcbDscUnc(unittest.TestCase):
    def test_identity_holds_exactly(self):
        rng = random.Random(9)
        for _ in range(5):
            pairs = [{"p": rng.uniform(0.4, 0.9),
                      "y": rng.randint(0, 1)} for _ in range(60)]
            dec = cd.mcb_dsc_unc(pairs)
            self.assertAlmostEqual(dec["identity_residual"], 0.0, places=9)
            self.assertAlmostEqual(
                dec["brier"], dec["mcb"] - dec["dsc"] + dec["unc"], places=3)

    def test_mcb_nonnegative(self):
        rng = random.Random(4)
        pairs = [{"p": rng.uniform(0.4, 0.9), "y": rng.randint(0, 1)}
                 for _ in range(80)]
        self.assertGreaterEqual(cd.mcb_dsc_unc(pairs)["mcb"], 0.0)

    def test_perfect_forecast_has_zero_mcb_and_full_dsc(self):
        pairs = [{"p": 0.99, "y": 1}] * 10 + [{"p": 0.01, "y": 0}] * 10
        dec = cd.mcb_dsc_unc(pairs)
        self.assertAlmostEqual(dec["mcb"], 0.0, places=3)
        self.assertAlmostEqual(dec["dsc"], dec["unc"], places=3)


class TestShiftShowsAsMcbNotDsc(unittest.TestCase):
    """P5 acceptance test: +10pts on every confidence -> MCB, not DSC."""

    def test_shift_is_mcb_not_dsc(self):
        base = cd.triptych_for_family(_shifted_picks(0.0))
        shifted = cd.triptych_for_family(_shifted_picks(0.10))
        self.assertGreater(shifted["mcb"] - base["mcb"], 0.005)
        self.assertAlmostEqual(shifted["dsc"], base["dsc"], delta=0.003)
        self.assertAlmostEqual(shifted["unc"], base["unc"], places=9)
        self.assertGreater(shifted["smooth_ece"], base["smooth_ece"])
        self.assertAlmostEqual(shifted["roc_auc"], base["roc_auc"], places=9)


class TestSmoothEce(unittest.TestCase):
    def test_calibrated_set_scores_lower_than_shifted(self):
        base = cd.triptych_for_family(_shifted_picks(0.0))
        shifted = cd.triptych_for_family(_shifted_picks(0.10))
        self.assertLess(base["smooth_ece"], shifted["smooth_ece"])

    def test_empty_returns_none(self):
        self.assertIsNone(cd.smooth_ece([]))
        self.assertIsNone(cd.smooth_ece_report([])["smooth_ece"])


class TestRocCurve(unittest.TestCase):
    def test_perfect_ranking_auc_is_one(self):
        pairs = [{"p": 0.9, "y": 1}] * 5 + [{"p": 0.1, "y": 0}] * 5
        self.assertAlmostEqual(cd.roc_curve(pairs)["auc"], 1.0)

    def test_single_class_auc_is_none_not_half(self):
        pairs = [{"p": 0.7, "y": 1}] * 5
        roc = cd.roc_curve(pairs)
        self.assertIsNone(roc["auc"])
        self.assertIn("single-class", roc["auc_note"])

    def test_random_ranking_auc_near_half(self):
        rng = random.Random(2)
        pairs = [{"p": rng.random(), "y": rng.randint(0, 1)}
                 for _ in range(200)]
        self.assertAlmostEqual(cd.roc_curve(pairs)["auc"], 0.5, delta=0.12)


class TestMurphyDiagram(unittest.TestCase):
    def test_elementary_score_integrates_to_brier(self):
        # int_0^1 S_theta(p, y) d theta == (p - y)^2 (trapezoid, fine grid).
        for p, y in [(0.7, 1), (0.7, 0), (0.9, 1), (0.2, 0), (0.5, 1)]:
            n = 2000
            total = sum(cd.elementary_score(p, y, t / n)
                        for t in range(n + 1)) / n
            self.assertAlmostEqual(total, (p - y) ** 2, delta=0.005)

    def test_informative_forecast_beats_flat_market(self):
        rng = random.Random(6)
        pairs = []
        for _ in range(120):
            q = rng.uniform(0.55, 0.85)
            y = 1 if rng.random() < q else 0
            pairs.append({"p": q, "y": y, "q": 0.5})
        diag = cd.murphy_diagram(pairs)
        diffs = [d["diff"] for d in diag if d["diff"] is not None]
        self.assertLess(sum(diffs) / len(diffs), 0.0)

    def test_diagram_covers_the_theta_grid(self):
        pairs = [{"p": 0.7, "y": 1, "q": 0.5}] * 10
        diag = cd.murphy_diagram(pairs)
        self.assertEqual(len(diag), 19)
        self.assertEqual(diag[0]["theta"], 0.05)
        self.assertEqual(diag[-1]["theta"], 0.95)


class TestTriptychForPicks(unittest.TestCase):
    def test_per_family_and_all(self):
        picks = _shifted_picks(0.0, n=40, seed=8)
        for row in picks[:20]:
            row["market_family"] = "totals"
        report = cd.triptych_for_picks(picks)
        self.assertIn("1x2", report["families"])
        self.assertIn("totals", report["families"])
        self.assertEqual(report["ALL"]["n_decisive"], 40)
        for fam in ("1x2", "totals", "ALL"):
            rep = report["families"].get(fam, report["ALL"])
            self.assertIn("reliability_bins", rep)
            self.assertIn("murphy", rep)
            self.assertIn("smooth_ece", rep)
            self.assertAlmostEqual(rep["identity_residual"], 0.0, places=9)

    def test_pushes_and_halves_excluded_and_counted(self):
        picks = _shifted_picks(0.0, n=20, seed=1)
        picks.append({"grade": {"outcome": "P"}, "raw_prob": 70,
                      "odds": 1.7, "market_family": "1x2"})
        picks.append({"grade": {"outcome": "V"}, "raw_prob": 65,
                      "odds": 1.9, "market_family": "1x2"})
        picks.append({"grade": {"outcome": "no_result"}, "raw_prob": 60,
                      "odds": 2.0, "market_family": "1x2"})
        rep = cd.triptych_for_family(picks)
        self.assertEqual(rep["n_decisive"], 20)
        self.assertEqual(rep["skipped"]["push_or_half"], 2)
        self.assertEqual(rep["skipped"]["no_grade"], 1)

    def test_insufficient_data_status(self):
        picks = _shifted_picks(0.0, n=5, seed=1)
        rep = cd.triptych_for_family(picks)
        self.assertEqual(rep["status"], "insufficient_data")
        self.assertIsNone(rep["roc_auc"])

    def test_thin_status_between_10_and_30(self):
        picks = _shifted_picks(0.0, n=15, seed=1)
        rep = cd.triptych_for_family(picks)
        self.assertEqual(rep["status"], "thin")

    def test_render_text_names_families_and_mcb(self):
        picks = _shifted_picks(0.0, n=40, seed=8)
        text = cd.render_text(cd.triptych_for_picks(picks),
                              date="2026-12-03")
        self.assertIn("MCB", text)
        self.assertIn("1x2", text)
        self.assertIn("2026-12-03", text)


if __name__ == "__main__":
    unittest.main()
