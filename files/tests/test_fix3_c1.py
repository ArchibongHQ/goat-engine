#!/usr/bin/env python3
"""Tests for the Slice A (fix round 3, 5 Dec 2026) goat_scoring fixes.

Diagnosis (see the Slice A report): criterion C1 fails because the
calibrated edge is raw edge minus the band discount (median raw edge
+6.3pts, median discount 11pts, so median calibrated edge -4.0), and
only 22/110 fixtures have ANY positive-edge candidate — no ranking
or computation change in the pick path can move C1. These tests pin
the genuine computation defects the diagnosis DID find in this file,
all in recorded_calibrated_edge() (the verifier's D4 re-derivation
and swap-candidate scoring path — it recomputes a leg's calibrated
edge from the verdict's own recorded fields):

  1. Unit: the batch-6 driver records the PICK's implied_prob as a
     FRACTION (0.41-0.83 on all 32 picks) while batches 4/5 and every
     best_line record PERCENT. The old code read the fraction as a
     percent, so a -4.6 leg recomputed as about +57 (errors up to
     +83pts on the proof-3 board). _implied_pct() normalises.
  2. DC: the old discount (raw_prob - confidence) counted the
     not-lose-to-win basis change as a discount (the confidence
     basis is P(win) of the favoured side, not the DC-outcome
     probability), overstating it by up to ~27pts: a real DC line
     at -19.8 recomputed as -53.5. The discount is now rebuilt from
     its components (band gap + thin -5).
  3. DNB: the old code took the win probability from the verdict's
     p_win field, whose meaning is pick-dependent, and the same
     wrong raw_prob - confidence discount. P(win) is now recovered
     exactly (raw_prob is the push-adjusted P(win)/(1-P(draw))).
  4. AH: the old code fell through to the non-EV branch
     (confidence - implied) although the AH edge is an EV edge —
     wrong by up to +/-65pts. The verdict records only the
     combination P(win) + 0.5*P(push), so the AH edge cannot be
     re-derived from verdict fields at all: it now returns None
     (callers fall back to the raw-edge delta, as for pre-v4
     boards) instead of inventing a number.
  5. 2nd Half Double Chance lines live under family "halves" but
     are EV lines; they take the DC branch by market name (ending
     in "Double Chance"). "Double Chance & Total" (a
     result_and_totals combo, priced as a joint probability) must
     NOT take it — it ends with "Total", not "Double Chance".

Also pinned here: REVIEW3 S4 (value_gate_passes parameter renamed
raw_edge_pts -> edge_pts — the three AH gates pass a calibrated
edge, so the old name misdescribed the input) and S1 (the raw_edge()
section header no longer states the absolute "never
band-discounted" claim; the AH exception is named).

Validation: the fixed function reproduces the recorded value_edge
on 107/110 picks and 984/1,206 best_lines of the proof-3 re-run
board to within rounding (<=0.5pts); the 3 pick misses are the AH
Nones above. The 8 best_line mismatches >0.5pts are 2 DC residuals
(~4.0pts, cause unexplained), 1 halves whole-line residual (4.7pts,
whole-line EV edges are not recomputable from best_line fields),
and 5 rounding-level cases (0.5-0.6pts, batch-6 integer confidence
and one both_halves boundary case).
"""
import importlib.util
import inspect
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
STAGE = os.path.dirname(HERE)

_spec = importlib.util.spec_from_file_location(
    "goat_scoring_fix3", os.path.join(STAGE, "goat_scoring.py"))
gs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gs)


class TestImpliedPct(unittest.TestCase):
    def test_fraction_scales_to_percent(self):
        # Batch-6 pick recording: 0.6081 means 60.81%.
        self.assertAlmostEqual(gs._implied_pct(0.6081), 60.81, places=2)

    def test_percent_passes_through(self):
        self.assertAlmostEqual(gs._implied_pct(60.81), 60.81, places=2)

    def test_none_and_nonnumeric(self):
        self.assertIsNone(gs._implied_pct(None))
        self.assertIsNone(gs._implied_pct("n/a"))


class TestRecordedCalibratedEdgeNonEV(unittest.TestCase):
    def test_fraction_implied_pick(self):
        # sr:match:73294884 (Goal Bounds 1-3, batch 6): the recorded
        # implied_prob is the fraction 0.6081; the leg's edge is -3.6.
        # The old code returned 57 - 0.61 = +56.4.
        v = {"confidence": 57.0, "raw_prob": 66.2, "odds": 1.47,
             "implied_prob": 0.6081, "thin_data": False}
        self.assertAlmostEqual(
            gs.recorded_calibrated_edge(v, "goal_bounds"), -3.6, delta=0.5)

    def test_percent_implied_unchanged(self):
        v = {"confidence": 73.5, "raw_prob": 85.5, "odds": 1.16,
             "implied_prob": 79.1, "thin_data": False}
        self.assertAlmostEqual(
            gs.recorded_calibrated_edge(v, "second_half_goals"), -5.6,
            delta=0.5)

    def test_missing_fields_returns_none(self):
        self.assertIsNone(gs.recorded_calibrated_edge({}, "totals"))
        self.assertIsNone(gs.recorded_calibrated_edge(
            {"confidence": 50.0}, "totals"))


class TestRecordedCalibratedEdgeDC(unittest.TestCase):
    # These scenarios pin band-map values (written before the F7 flip).
    # Force the flag off so the scenario is exact; the fitted map is
    # covered by test_f7_interim_calibration.py. Never delete a pin.
    def setUp(self):
        self._saved = gs.F7_INTERIM_ENABLED
        gs.F7_INTERIM_ENABLED = False
        # Monotone map live by default (14 Dec 2026): historical
        # step-map reconstructions pin under its kill switch.
        self._saved_mono = os.environ.get("GOAT_MONOTONE_BAND_MAP")
        os.environ["GOAT_MONOTONE_BAND_MAP"] = "0"

    def tearDown(self):
        gs.F7_INTERIM_ENABLED = self._saved
        if self._saved_mono is None:
            os.environ.pop("GOAT_MONOTONE_BAND_MAP", None)
        else:
            os.environ["GOAT_MONOTONE_BAND_MAP"] = self._saved_mono

    # Real DC best_line numbers (proof-3 board): DC 12 @1.25,
    # P(DC) 76.1%, margin-removed implied 74.0%, confidence 37.2
    # (= P(win) of the favoured side 49.2 - 12 band gap), true
    # calibrated EV edge -19.8. Old code: -53.5.
    DC = {"confidence": 37.2, "raw_prob": 76.1, "odds": 1.25,
          "implied_prob": 74.0, "thin_data": False}

    def test_dc_recomputes_true_edge(self):
        self.assertAlmostEqual(
            gs.recorded_calibrated_edge(self.DC, "double_chance"),
            -19.8, delta=0.5)

    def test_dc_thin_adds_five_to_discount(self):
        thin = dict(self.DC, thin_data=True)
        # Discount 12 -> 17: p_cal 0.641 -> 0.591, fair 1.560 ->
        # 1.692, EV -19.9 -> -26.1.
        self.assertAlmostEqual(
            gs.recorded_calibrated_edge(thin, "double_chance"),
            -26.1, delta=0.5)

    def test_second_half_dc_under_halves(self):
        # sr:match:72478746 2H-DC best_line: Draw or Away @1.57,
        # P(DC) 67.3%, implied 60.4%, confidence 19, true edge -8.5.
        v = {"confidence": 19.0, "raw_prob": 67.3, "odds": 1.57,
             "implied_prob": 60.4, "thin_data": False,
             "market": "2nd Half - Double Chance"}
        self.assertAlmostEqual(
            gs.recorded_calibrated_edge(v, "halves"), -8.5, delta=0.5)

    def test_double_chance_and_total_is_not_dc(self):
        # "Double Chance & Total" is a result_and_totals combo priced
        # as a joint probability (non-EV): confidence - implied.
        # sr:match:72546204-ish numbers: conf 60, implied 60.76.
        v = {"confidence": 60.0, "raw_prob": 68.9, "odds": 1.4,
             "implied_prob": 60.76, "thin_data": False,
             "market": "Double Chance & Total"}
        self.assertAlmostEqual(
            gs.recorded_calibrated_edge(v, "result_and_totals"),
            -0.76, delta=0.5)


class TestRecordedCalibratedEdgeDNB(unittest.TestCase):
    # Real DNB best_line numbers (proof-3 board): DNB Away @1.44,
    # push-adjusted raw 64.6%, confidence 40.2 (= P(win) 49.2 - 9
    # band gap), P(draw) 0.239, true calibrated EV edge -18.2.
    # Old code: -40.4 (and -72.5 with the home-side p_win).
    DNB = {"confidence": 40.2, "raw_prob": 64.6, "odds": 1.44,
           "implied_prob": 64.4, "p_draw": 0.239, "thin_data": False}

    def test_dnb_recomputes_true_edge(self):
        self.assertAlmostEqual(
            gs.recorded_calibrated_edge(self.DNB, "draw_no_bet"),
            -18.2, delta=0.5)

    def test_dnb_ignores_verdict_p_win(self):
        # p_win's meaning is pick-dependent; the reconstruction must
        # not depend on it at all.
        with_win = dict(self.DNB, p_win=0.269)
        without_win = dict(self.DNB)
        self.assertEqual(
            gs.recorded_calibrated_edge(with_win, "draw_no_bet"),
            gs.recorded_calibrated_edge(without_win, "draw_no_bet"))

    def test_dnb_missing_p_draw_returns_none(self):
        v = dict(self.DNB)
        del v["p_draw"]
        self.assertIsNone(gs.recorded_calibrated_edge(v, "draw_no_bet"))

    def test_dnb_inconsistent_fields_returns_none(self):
        # Confidence above the win probability it was discounted
        # from: the driver never produces this (the discount is a
        # sum of non-negative terms). Fail closed, don't invent an
        # EV edge from a negative discount.
        v = {"confidence": 78.0, "raw_prob": 85.0, "odds": 1.90,
             "p_draw": 0.25}
        self.assertIsNone(gs.recorded_calibrated_edge(v, "draw_no_bet"))


class TestRecordedCalibratedEdgeAH(unittest.TestCase):
    def test_ah_returns_none(self):
        # sr:match:72513346 AH Away (+1.0) @4.6: the verdict records
        # only raw_prob = P(win) + 0.5*P(push) = 52.5, never the two
        # separately — the EV edge cannot be re-derived. The old
        # code returned confidence - implied (+13.8 here, +51.5 on
        # the fraction-implied batch-6 AH pick) — invented numbers.
        v = {"confidence": 34.5, "raw_prob": 52.5, "odds": 4.6,
             "implied_prob": 20.7, "p_win": 0.145, "p_draw": 0.146,
             "thin_data": False}
        self.assertIsNone(
            gs.recorded_calibrated_edge(v, "asian_handicap"))


class TestValueGateRenameS4(unittest.TestCase):
    # test_score_from_raw_gate_still_works pins a band-map value
    # (written before the F7 flip). Force the flag off so the
    # scenario is exact; the fitted map is covered by
    # test_f7_interim_calibration.py. Never delete a pin.
    def setUp(self):
        self._saved = gs.F7_INTERIM_ENABLED
        gs.F7_INTERIM_ENABLED = False
        # Monotone map live by default (14 Dec 2026): historical
        # step-map reconstructions pin under its kill switch.
        self._saved_mono = os.environ.get("GOAT_MONOTONE_BAND_MAP")
        os.environ["GOAT_MONOTONE_BAND_MAP"] = "0"

    def tearDown(self):
        gs.F7_INTERIM_ENABLED = self._saved
        if self._saved_mono is None:
            os.environ.pop("GOAT_MONOTONE_BAND_MAP", None)
        else:
            os.environ["GOAT_MONOTONE_BAND_MAP"] = self._saved_mono

    def test_parameter_is_named_edge_pts(self):
        params = list(inspect.signature(gs.value_gate_passes).parameters)
        self.assertEqual(params[0], "edge_pts")

    def test_positional_calls_still_work(self):
        self.assertTrue(gs.value_gate_passes(3.0))
        self.assertFalse(gs.value_gate_passes(2.99))
        self.assertTrue(gs.value_gate_passes(-4.0, threshold=-5.0))

    def test_new_keyword_works_old_keyword_gone(self):
        self.assertTrue(gs.value_gate_passes(edge_pts=3.0))
        with self.assertRaises(TypeError):
            gs.value_gate_passes(raw_edge_pts=3.0)

    def test_score_from_raw_gate_still_works(self):
        # score_from_raw calls the gate positionally (goat_scoring
        # internal call site); the rename must not disturb it.
        out = gs.score_from_raw(85.5, 79.1, 40, 100)
        self.assertTrue(out["gate_passes"])
        self.assertAlmostEqual(out["calibrated_edge"], -5.6, delta=0.2)


class TestRawEdgeHeaderS1(unittest.TestCase):
    def test_header_no_longer_states_absolute_claim(self):
        with open(os.path.join(STAGE, "goat_scoring.py")) as f:
            src = f.read()
        self.assertNotIn("the gate's input (never band-discounted)", src)
        self.assertIn("rule-18 AH pivot gates", src)
        doc = gs.raw_edge.__doc__
        self.assertIn("AH pivot gates", doc)


if __name__ == "__main__":
    unittest.main()
