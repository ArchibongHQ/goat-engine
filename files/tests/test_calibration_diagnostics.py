#!/usr/bin/env python3
"""D7 tests: provisional band labels + triptych preserved (calibration_diagnostics.py).

The band table here must agree with goat_scoring.PLAN_BANDS (the single
definition of the interim map); the drift test imports the live
goat_scoring module and asserts agreement.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import calibration_diagnostics as cd
import goat_scoring


class TestProvisionalBandLabel(unittest.TestCase):
    def test_boundaries(self):
        self.assertEqual(cd.provisional_band_label(0.05)["band"], "0-10%")
        self.assertEqual(cd.provisional_band_label(0.65)["band"], "60-70%")
        self.assertEqual(cd.provisional_band_label(0.65)["discount_pts"], 9)
        self.assertEqual(cd.provisional_band_label(0.75)["band"], "70-80%")
        # Weekly review item 5 (6 Dec 2026): 70–80% band 12 -> 7.
        self.assertEqual(cd.provisional_band_label(0.75)["discount_pts"], 7)

    def test_percent_units(self):
        self.assertEqual(cd.provisional_band_label(65)["band"], "60-70%")
        self.assertEqual(cd.provisional_band_label(5)["band"], "0-10%")

    def test_80_plus_extension_flagged(self):
        lab = cd.provisional_band_label(0.95)
        self.assertEqual(lab["band"], "80%+")
        self.assertEqual(lab["discount_pts"], 12)
        self.assertIn("80%", lab["note"])

    def test_every_label_is_provisional(self):
        for p in (0.05, 0.15, 0.25, 0.35, 0.45, 0.55, 0.65, 0.75, 0.95):
            lab = cd.provisional_band_label(p)
            self.assertEqual(lab["status"], "provisional")
            self.assertIn("gated", lab["note"])

    def test_bad_inputs(self):
        self.assertIsNone(cd.provisional_band_label(None))
        self.assertIsNone(cd.provisional_band_label("x"))
        self.assertIsNone(cd.provisional_band_label(150))

    def test_table_matches_goat_scoring(self):
        # Drift guard: the provisional table must mirror PLAN_BANDS.
        live = [(lo, hi, label, disc)
                for lo, hi, label, disc in goat_scoring.PLAN_BANDS]
        self.assertEqual(cd.PROVISIONAL_BANDS, live)


class TestBandLabelsForPicks(unittest.TestCase):
    def test_counts_and_unlabelled(self):
        picks = [{"eventId": "a", "odds": 1.5},   # q=0.667 -> 60-70%
                 {"eventId": "b", "odds": 3.0},   # q=0.333 -> 30-40%
                 {"eventId": "c"}]                # no odds -> unlabelled
        out = cd.band_labels_for_picks(picks)
        self.assertEqual(out["counts"], {"60-70%": 1, "30-40%": 1})
        self.assertEqual(out["n"], 2)
        self.assertEqual(out["n_unlabelled"], 1)
        self.assertEqual(out["status"], "provisional")
        self.assertEqual(out["labels"][0]["basis"], "raw implied (1/odds)")
        self.assertEqual(out["labels"][0]["eventId"], "a")

    def test_empty(self):
        out = cd.band_labels_for_picks([])
        self.assertEqual(out["n"], 0)
        self.assertEqual(out["counts"], {})


class TestTriptychPreserved(unittest.TestCase):
    def test_mcb_dsc_unc_identity(self):
        # A deliberately miscalibrated set shows up as MCB, not DSC.
        pairs = [{"p": min(0.95, 0.5 + 0.04 * i), "y": 1 if i % 2 else 0,
                  "q": 0.5, "eventId": str(i)} for i in range(40)]
        dec = cd.mcb_dsc_unc(pairs)
        self.assertAlmostEqual(dec["brier"],
                               dec["mcb"] - dec["dsc"] + dec["unc"], places=3)
        self.assertAlmostEqual(dec["identity_residual"], 0.0, places=6)

    def test_triptych_insufficient_data(self):
        picks = [{"grade": {"outcome": "W"}, "raw_prob": 70, "odds": 1.5}] * 5
        rep = cd.triptych_for_family(picks)
        self.assertEqual(rep["status"], "insufficient_data")
        self.assertIsNone(rep["brier"])

    def test_elementary_score_integrates_to_brier(self):
        # int S_theta d theta == (p - y)^2 (numeric check).
        import math
        for p, y in ((0.7, 1), (0.7, 0), (0.3, 1)):
            total = sum(cd.elementary_score(p, y, t / 1000.0)
                        for t in range(1001)) / 1000.0
            self.assertAlmostEqual(total, (p - y) ** 2, places=2)


if __name__ == "__main__":
    unittest.main()
