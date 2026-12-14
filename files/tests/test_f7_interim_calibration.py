#!/usr/bin/env python3
"""Tests for the F7-interim backtest-fitted calibration map.

The fitted map (F7_INTERIM_BANDS) replaces the interim band discounts
(PLAN_BANDS) only when F7_INTERIM_ENABLED is True; the flag defaults
False, so the band map stays live until review activates it. Provenance:
walk-forward re-run of the book-derived engine over the football-data
corpus (38,642 matches, seasons 2122-2627); pooled held-out n=31,327,
fitted log-loss 0.6613 vs band map 0.6980 (+0.0367, 95% CI
[+0.0336, +0.0395]). Full record:
week3/f7-interim/LANDING-RECORD-F7-INTERIM.md.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))  # files/: goat_scoring.py

import goat_scoring as gs

# Shipped fitted discounts (1-decimal, round-half-up from the all-data fit).
EXPECTED = {
    "0-10%": -1.0, "10-20%": -1.0, "20-30%": -1.0, "30-40%": 0.7,
    "40-50%": -0.3, "50-60%": -2.0, "60-70%": -3.0, "70-80%": -3.8,
    "80%+": -3.8,
}


class TestF7InterimCalibration(unittest.TestCase):
    def setUp(self):
        # Step-map pins: monotone map is live by default (14 Dec 2026),
        # so pin these scenarios under its kill switch. Live monotone
        # behaviour is covered by test_p0_monotone_band_map.py.
        self._saved_mono = os.environ.get("GOAT_MONOTONE_BAND_MAP")
        os.environ["GOAT_MONOTONE_BAND_MAP"] = "0"
        self._saved = gs.F7_INTERIM_ENABLED

    def tearDown(self):
        gs.F7_INTERIM_ENABLED = self._saved
        if self._saved_mono is None:
            os.environ.pop("GOAT_MONOTONE_BAND_MAP", None)
        else:
            os.environ["GOAT_MONOTONE_BAND_MAP"] = self._saved_mono

    def test_flag_is_on_after_activation(self):
        # Pinned ON by the 9 Dec 2026 flip (PR #77 merged, Phase B GO).
        # The pin stays: nobody flips this silently either way.
        self.assertTrue(gs.F7_INTERIM_ENABLED)

    def test_band_gap_off_is_the_interim_map(self):
        gs.F7_INTERIM_ENABLED = False
        self.assertEqual(gs.band_gap(5.0), 33)
        self.assertEqual(gs.band_gap(15.0), 23)
        self.assertEqual(gs.band_gap(25.0), 18)
        self.assertEqual(gs.band_gap(35.0), 15)
        self.assertEqual(gs.band_gap(45.0), 11)
        self.assertEqual(gs.band_gap(55.0), 11)
        self.assertEqual(gs.band_gap(65.0), 9)
        self.assertEqual(gs.band_gap(75.0), 12)
        self.assertEqual(gs.band_gap(85.0), 12)

    def test_fitted_table_matches_the_landing_record(self):
        got = {label: disc for (_lo, _hi, label, disc)
               in gs.F7_INTERIM_BANDS}
        self.assertEqual(got, EXPECTED)
        labels = [label for (_lo, _hi, label, _d) in gs.F7_INTERIM_BANDS]
        plan_labels = [label for (_lo, _hi, label, _d) in gs.PLAN_BANDS]
        self.assertEqual(labels, plan_labels)  # same bands, same order

    def test_band_gap_on_returns_the_fitted_discount(self):
        gs.F7_INTERIM_ENABLED = True
        for imp, want in ((5.0, -1.0), (15.0, -1.0), (25.0, -1.0),
                          (35.0, 0.7), (45.0, -0.3), (55.0, -2.0),
                          (65.0, -3.0), (75.0, -3.8), (85.0, -3.8)):
            self.assertEqual(gs.band_gap(imp), want)

    def test_confidence_from_raw_follows_the_flag(self):
        # raw 65% at implied 65%: band map discounts 9 -> 56;
        # fitted map discounts -3.0 -> 68 (the engine is underconfident
        # in the 60-70% band on the backtest corpus).
        gs.F7_INTERIM_ENABLED = False
        self.assertEqual(gs.confidence_from_raw(65.0, 65.0), 56.0)
        gs.F7_INTERIM_ENABLED = True
        self.assertEqual(gs.confidence_from_raw(65.0, 65.0), 68.0)

    def test_fitted_map_beats_the_band_map_on_held_out_spot_check(self):
        # Spot check of the proof on two held-out-style rows (not the
        # proof itself — the full walk-forward proof is in the landing
        # record §5): a 65%-stated pick that wins scores better under
        # the fitted confidence (68) than under the band confidence
        # (56), because the observed rate in the 60-70% band is 67.64.
        import math
        gs.F7_INTERIM_ENABLED = False
        p_band = gs.confidence_from_raw(65.0, 65.0) / 100.0
        gs.F7_INTERIM_ENABLED = True
        p_fit = gs.confidence_from_raw(65.0, 65.0) / 100.0
        ll_band = -math.log(p_band)
        ll_fit = -math.log(p_fit)
        self.assertLess(ll_fit, ll_band)


if __name__ == "__main__":
    unittest.main()
