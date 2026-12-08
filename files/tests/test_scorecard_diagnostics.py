#!/usr/bin/env python3
"""Tests for the scorecard calibration diagnostics wiring (E1).

Covers: Wilson 95% CIs on the by-confidence-band rows; the P5
triptych (claimed confidence + raw probability) in the score_board
summary; the triptych rendering in scorecard §7/§8; the
identity_residual reporting in calibration_gate.mcb_dsc_unc.

Run: python3 -m unittest discover -s tests -v   (from the files dir)
or:  python3 tests/test_scorecard_diagnostics.py
"""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import build_scorecard as builder_mod
import calibration_diagnostics as cal_diag_mod
import calibration_gate as cal_gate_mod
import scoring


def make_graded_row(confidence, grade, profit=0.0):
    """Minimal graded pick row for by_confidence_band_split."""
    return {"confidence": confidence,
            "grade": {"outcome": grade, "profit_units": profit}}


def make_verdict(i, confidence, raw_prob, odds=1.80):
    return {"eventId": "sr:match:diag-%d" % i,
            "home": "Home %d" % i, "away": "Away %d" % i,
            "league": "Test", "kickoff_wat": "2026-12-06 15:00:00+01:00",
            "verdict": "SELECTION", "market": "Match Result",
            "market_family": "1x2", "market_id": "1", "specifier": "",
            "outcome": "Home", "odds": odds,
            "confidence": confidence, "raw_prob": raw_prob,
            "raw_edge": 5.0, "combined_score": 60.0,
            "pivoted": False, "thin_data": False}


def make_result(i, home_score, away_score):
    return {"eventId": "sr:match:diag-%d" % i,
            "home": "Home %d" % i, "away": "Away %d" % i,
            "home_score": home_score, "away_score": away_score,
            "ht_home": 1, "ht_away": 0,
            "status": "Ended", "source": "test"}


class TestWilsonCI(unittest.TestCase):
    def test_ci_brackets_hit_rate(self):
        rows = ([make_graded_row(65, "W", 0.8)] * 7
                + [make_graded_row(65, "L", -1.0)] * 3)
        bands = scoring.by_confidence_band_split(rows)
        self.assertEqual(len(bands), 1)
        row = bands[0]
        self.assertEqual(row["band"], "60-70%")
        self.assertAlmostEqual(row["hit_rate"], 0.7, places=4)
        lo, hi = row["ci95"]
        self.assertLessEqual(lo, row["hit_rate"])
        self.assertGreaterEqual(hi, row["hit_rate"])
        self.assertGreater(lo, 0.0)
        self.assertLess(hi, 1.0)

    def test_ci_empty_band_is_none(self):
        self.assertEqual(scoring._wilson_ci(0, 0), (None, None))

    def test_ci_wide_when_thin(self):
        # 1 win in 2 picks: the interval must be wide (over half the range).
        lo, hi = scoring._wilson_ci(1, 2)
        self.assertGreater(hi - lo, 0.5)


class TestScoreBoardDiagnostics(unittest.TestCase):
    def _board(self, n=32):
        # 32 verdicts, alternating home win (W) / away win (L) on 1X2
        # Home, confidence 60 (claimed) vs raw_prob 80 (raw) so the two
        # triptychs must differ.
        verdicts, results = [], []
        for i in range(n):
            verdicts.append(make_verdict(i, confidence=60, raw_prob=80))
            if i % 2 == 0:
                results.append(make_result(i, 2, 1))
            else:
                results.append(make_result(i, 0, 2))
        # load_results reads the "fixtures" key (same shape as the
        # production results.json), not "results".
        return verdicts, {"fixtures": results, "missing": []}

    def test_summary_carries_both_triptychs(self):
        verdicts, results_doc = self._board()
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "verdicts.json"), "w") as f:
                json.dump(verdicts, f)
            with open(os.path.join(d, "results.json"), "w") as f:
                json.dump(results_doc, f)
            loaded = scoring.load_verdicts(os.path.join(d, "verdicts.json"))
            _, by_id = scoring.load_results(os.path.join(d, "results.json"))
            _, summary = scoring.score_board(loaded, by_id, {})
        diag = summary["diagnostics"]
        claimed = diag["claimed"]
        raw = diag["raw_prob"]
        self.assertEqual(claimed["p_field"], "confidence")
        self.assertEqual(raw["p_field"], "raw_prob")
        self.assertEqual(claimed["n_decisive"], 32)
        self.assertEqual(claimed["status"], "ok")
        self.assertIsNotNone(claimed["brier"])
        self.assertIsNotNone(claimed["mcb"])
        self.assertIsNotNone(claimed["smooth_ece"])
        self.assertEqual(claimed["identity_residual"], 0.0)
        # Claimed (60%) and raw (80%) are different probabilities, so
        # their Briers must differ on the same outcomes.
        self.assertNotEqual(claimed["brier"], raw["brier"])

    def test_insufficient_data_reports_counts_only(self):
        verdicts, results_doc = self._board(n=3)
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "verdicts.json"), "w") as f:
                json.dump(verdicts, f)
            with open(os.path.join(d, "results.json"), "w") as f:
                json.dump(results_doc, f)
            loaded = scoring.load_verdicts(os.path.join(d, "verdicts.json"))
            _, by_id = scoring.load_results(os.path.join(d, "results.json"))
            _, summary = scoring.score_board(loaded, by_id, {})
        claimed = summary["diagnostics"]["claimed"]
        self.assertEqual(claimed["status"], "insufficient_data")
        self.assertIsNone(claimed["brier"])
        self.assertEqual(claimed["n_decisive"], 3)


class TestTriptychPField(unittest.TestCase):
    def test_p_field_threads_through(self):
        picks = []
        for i in range(12):
            picks.append({"grade": {"outcome": "W" if i % 2 == 0 else "L"},
                          "confidence": 60.0, "raw_prob": 80.0, "odds": 1.8,
                          "market_family": "1x2",
                          "eventId": "sr:match:x-%d" % i})
        claimed = cal_diag_mod.triptych_for_family(picks, p_field="confidence")
        raw = cal_diag_mod.triptych_for_family(picks, p_field="raw_prob")
        self.assertEqual(claimed["p_field"], "confidence")
        self.assertEqual(raw["p_field"], "raw_prob")
        self.assertNotEqual(claimed["brier"], raw["brier"])
        both = cal_diag_mod.triptych_for_picks(picks, p_field="confidence")
        self.assertEqual(both["ALL"]["p_field"], "confidence")
        self.assertEqual(both["families"]["1x2"]["p_field"], "confidence")


class TestGateIdentityResidual(unittest.TestCase):
    def test_residual_matches_definition(self):
        # Forecasts that VARY inside one PAV block: low probabilities
        # win, high probabilities lose, so PAV pools everything into a
        # single block and the cross-term is non-zero — the identity
        # does not hold exactly, and the residual must say so.
        probs = [0.60, 0.62, 0.64, 0.66, 0.68,
                 0.70, 0.72, 0.74, 0.76, 0.78]
        outcomes = [1, 1, 1, 1, 1, 0, 0, 0, 0, 0]
        dec = cal_gate_mod.mcb_dsc_unc(probs, outcomes)
        expected = dec["brier"] - (dec["unc"] - dec["dsc"] + dec["mcb"])
        self.assertAlmostEqual(dec["identity_residual"], expected, places=5)
        self.assertFalse(dec["identity_holds"])
        self.assertGreater(abs(dec["identity_residual"]), 0.0)


class TestScorecardRendering(unittest.TestCase):
    def test_s7_renders_ci_column(self):
        rows = ([make_graded_row(65, "W", 0.8)] * 7
                + [make_graded_row(65, "L", -1.0)] * 3)
        bands = scoring.by_confidence_band_split(rows)
        html = builder_mod.section_s7({"scores": {"by_confidence_band": bands}})
        self.assertIn("95% CI", html)
        lo, hi = bands[0]["ci95"]
        self.assertIn("%.1f%%" % (lo * 100), html)
        self.assertIn("%.1f%%" % (hi * 100), html)

    def test_s7_renders_without_ci_for_old_scores(self):
        # Scores files written before the wiring landed have no ci95.
        bands = [{"band": "60-70%", "n": 10, "n_graded": 10, "n_win": 7,
                  "n_loss": 3, "n_push": 0, "hit_rate": 0.7,
                  "profit_units": 1.0, "roi": 0.1, "ranked": True,
                  "claimed": 0.65, "gap": 0.05}]
        html = builder_mod.section_s7({"scores": {"by_confidence_band": bands}})
        self.assertIn("95% CI", html)
        self.assertIn("—", html)

    def test_s8_renders_triptych_when_present(self):
        picks = []
        for i in range(12):
            picks.append({"grade": {"outcome": "W" if i % 2 == 0 else "L"},
                          "confidence": 60.0, "raw_prob": 80.0, "odds": 1.8,
                          "market_family": "1x2",
                          "eventId": "sr:match:x-%d" % i})
        diagnostics = {
            "claimed": cal_diag_mod.triptych_for_family(
                picks, p_field="confidence"),
            "raw_prob": cal_diag_mod.triptych_for_family(
                picks, p_field="raw_prob"),
        }
        data = {"has_scores": True,
                "scores": {"summary": {"diagnostics": diagnostics}}}
        clv = {"mean_pct": 0.5, "n_with": 12, "n_picks": 12,
               "computed_share": 0.5, "usable": []}
        html = builder_mod.section_s8(data, clv)
        self.assertIn("Brier, taken apart", html)
        self.assertIn("Board's claimed confidence", html)
        self.assertIn("Raw model probability", html)

    def test_s8_renders_without_diagnostics(self):
        # Old scores files have no diagnostics: no triptych block, no crash.
        data = {"has_scores": True, "scores": {"summary": {}}}
        clv = {"mean_pct": 0.5, "n_with": 12, "n_picks": 12,
               "computed_share": 0.5, "usable": []}
        html = builder_mod.section_s8(data, clv)
        self.assertNotIn("Brier, taken apart", html)
        self.assertIn("Closing-line value", html)


if __name__ == "__main__":
    unittest.main()
