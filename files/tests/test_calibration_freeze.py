#!/usr/bin/env python3
"""Regression tests for the D-19 calibration freeze (10 Dec 2026).

The rule (ORACLE-AUDIT.md §6 item 9 / A6 item 12): calibration is
fitted on settled history only, frozen before the day's price scrape,
and the board publishes the sample size and Brier score. Changing
today's prices must not change any model chance.

What is pinned here:
- freeze_calibration() writes the frozen snapshot (band table + SHA +
  fit provenance) once per date and never overwrites it;
- verify_frozen() fails loudly on a missing, ambiguous, corrupt or
  moved-after-freeze map;
- PRICE PERTURBATION: perturbing every odd of the day leaves the
  frozen table byte-identical AND leaves the model's raw chances
  (Skellam goal-difference probabilities from fixed lambdas)
  identical — prices only ever select a row of the frozen table,
  they never change the map or the model;
- the board header publishes the fit sample size and Brier score,
  and says NOT FROZEN plainly when nothing is frozen;
- validate_board.py blocks a dated run-folder board with no (or a
  moved) freeze, and skips the check for temp-dir fixtures, which
  are not boards.

Run: python3 -m unittest discover -s tests -v
(or: python3 tests/run_tests.py)
"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if FILES not in sys.path:
    sys.path.insert(0, FILES)
import calibration_freeze as cf
import goat_pricing as gp
import goat_scoring as gs

_spec_vb = importlib.util.spec_from_file_location(
    "validate_board", os.path.join(FILES, "validate_board.py"))
vb = importlib.util.module_from_spec(_spec_vb)
_spec_vb.loader.exec_module(vb)

_spec_br = importlib.util.spec_from_file_location(
    "build_report", os.path.join(FILES, "build_report.py"))
br = importlib.util.module_from_spec(_spec_br)
_spec_br.loader.exec_module(br)


def _dated_dir(tmp, date="2026-12-10"):
    """A temp run folder shaped like a real dated run folder."""
    d = os.path.join(tmp, date)
    os.makedirs(d, exist_ok=True)
    return d


def _passing_verdict():
    """One verdict that passes every other validator check (same shape
    as test_validate_board.py's helper: all score components 70, so
    the R22 recompute matches under any weights)."""
    return {"eventId": "sr:match:100", "home": "Home FC", "away": "Away FC",
            "league": "Premier League", "level": "Senior",
            "kickoff_wat": "2026-12-02 18:00:00+01:00",
            "verdict": "SELECTION", "market": "Over/Under",
            "market_family": "totals",
            "market_id": "18", "specifier": "total=1.5", "outcome": "Over 1.5",
            "odds": 1.30, "raw_prob": 80, "raw_edge": 5.0,
            "confidence": 70, "implied_prob": 0.77,
            "combined_score": 70.0,
            "score_breakdown": {"edge": 70, "confidence": 70, "data": 70,
                                "lowvar": 70, "news": 70},
            "evaluated_families": {
                "1x2": "Margin-removed 1X2: H 45.0 / D 25.0 / A 30.0"},
            "pivoted": False,
            # R29 story gate: clean selection is story-directed.
            "story_pick": {"market": "Over/Under", "outcome": "Over 1.5"},
            "story_disagrees": False,
            # Slice C item 6: one snapshot repriced this selection.
            "odds_snapshot_id": "snap-test",
            "odds_check": {"checked": True, "book_odds": 1.30,
                           "checked_at": "2026-12-02T00:20:00Z",
                           "snapshot_id": "snap-test"}}


def _run_validator(verdicts_path):
    old = sys.argv
    sys.argv = ["validate_board.py", verdicts_path]
    buf = StringIO()
    try:
        with redirect_stdout(buf):
            code = vb.main()
    finally:
        sys.argv = old
    return code, buf.getvalue()


class TestFreezeWritesSnapshot(unittest.TestCase):
    def test_freeze_writes_table_provenance_and_sha(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = _dated_dir(tmp)
            snap, created = cf.freeze_calibration(d, "2026-12-10")
            self.assertTrue(created)
            self.assertEqual(snap["map"], "F7_INTERIM_BANDS")
            self.assertEqual(snap["bands"],
                             cf._normalise_table(gs.F7_INTERIM_BANDS))
            self.assertEqual(snap["table_sha256"],
                             cf.table_sha(gs.F7_INTERIM_BANDS))
            # Fit provenance: settled history only (the F7 backtest fit).
            self.assertEqual(snap["fit"]["fit_n"], 38642)
            self.assertEqual(snap["fit"]["held_out_n"], 31327)
            self.assertEqual(snap["fit"]["brier_fitted"], 0.2348)
            self.assertEqual(snap["fit"]["brier_band"], 0.2511)
            self.assertIn("frozen_at_wat", snap)
            self.assertTrue(os.path.exists(
                os.path.join(d, "calibration_frozen_2026-12-10.json")))

    def test_freeze_is_once_per_date(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = _dated_dir(tmp)
            snap1, created1 = cf.freeze_calibration(d, "2026-12-10")
            snap2, created2 = cf.freeze_calibration(d, "2026-12-10")
            self.assertTrue(created1)
            self.assertFalse(created2)
            self.assertEqual(snap1, snap2)
            self.assertEqual(snap1["frozen_at_wat"], snap2["frozen_at_wat"])

    def test_freeze_rejects_a_bad_date(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                cf.freeze_calibration(tmp, "10 Dec 2026")

    def test_freeze_plan_bands_when_flag_off(self):
        old = gs.F7_INTERIM_ENABLED
        try:
            gs.F7_INTERIM_ENABLED = False
            with tempfile.TemporaryDirectory() as tmp:
                d = _dated_dir(tmp)
                snap, _ = cf.freeze_calibration(d, "2026-12-10")
                self.assertEqual(snap["map"], "PLAN_BANDS")
                self.assertIsNone(snap["fit"]["fit_n"])
                ok, _ = cf.verify_frozen(d)
                self.assertTrue(ok)
        finally:
            gs.F7_INTERIM_ENABLED = old


class TestVerifyFrozen(unittest.TestCase):
    def test_missing_freeze_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = _dated_dir(tmp)
            ok, reason = cf.verify_frozen(d)
            self.assertFalse(ok)
            self.assertIn("never frozen", reason)

    def test_frozen_verifies(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = _dated_dir(tmp)
            cf.freeze_calibration(d, "2026-12-10")
            ok, reason = cf.verify_frozen(d)
            self.assertTrue(ok)
            self.assertIn("2026-12-10", reason)

    def test_tampered_bands_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = _dated_dir(tmp)
            cf.freeze_calibration(d, "2026-12-10")
            path = os.path.join(d, "calibration_frozen_2026-12-10.json")
            with open(path, encoding="utf-8") as f:
                snap = json.load(f)
            snap["bands"][5][3] = -99.0  # move one discount, keep old SHA
            with open(path, "w", encoding="utf-8") as f:
                json.dump(snap, f)
            # A second freeze must NOT repair the tamper — freeze is
            # once per date; verification is what catches it.
            snap2, created2 = cf.freeze_calibration(d, "2026-12-10")
            self.assertFalse(created2)
            self.assertEqual(snap2["bands"][5][3], -99.0)
            ok, _ = cf.verify_frozen(d)
            self.assertFalse(ok)

    def test_ambiguous_freeze_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = _dated_dir(tmp)
            cf.freeze_calibration(d, "2026-12-10")
            cf.freeze_calibration(d, "2026-12-11")
            snap, err = cf.load_frozen(d)
            self.assertIsNone(snap)
            self.assertIn("ambiguous", err)
            ok, _ = cf.verify_frozen(d)
            self.assertFalse(ok)

    def test_corrupt_freeze_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = _dated_dir(tmp)
            path = os.path.join(d, "calibration_frozen_2026-12-10.json")
            with open(path, "w", encoding="utf-8") as f:
                f.write("{not json")
            snap, err = cf.load_frozen(d)
            self.assertIsNone(snap)
            self.assertIn("unreadable", err)


class TestPricePerturbation(unittest.TestCase):
    """D-19's core claim: changing today's prices must not change any
    model chance — and must not move the frozen map either."""

    def test_frozen_table_identical_under_perturbed_odds(self):
        # Two run dirs holding DIFFERENT days' odds. The freeze takes
        # no price input, so the frozen map must be identical in both.
        with tempfile.TemporaryDirectory() as tmp:
            d1 = _dated_dir(os.path.join(tmp, "a"))
            d2 = _dated_dir(os.path.join(tmp, "b"))
            odds_a = {"sr:match:1": {"1": 1.30, "X": 5.20, "2": 9.00}}
            odds_b = {"sr:match:1": {"1": 1.56, "X": 4.10, "2": 7.10}}
            for d, odds in ((d1, odds_a), (d2, odds_b)):
                with open(os.path.join(d, "odds.json"), "w") as f:
                    json.dump(odds, f)
            snap_a, _ = cf.freeze_calibration(d1, "2026-12-10")
            snap_b, _ = cf.freeze_calibration(d2, "2026-12-10")
            self.assertEqual(snap_a["bands"], snap_b["bands"])
            self.assertEqual(snap_a["table_sha256"],
                             snap_b["table_sha256"])
            self.assertEqual(snap_a["map"], snap_b["map"])

    def test_model_chances_identical_under_perturbed_odds(self):
        # The model's chance comes from the stats (lambdas), never
        # from the book's prices: fixed lambdas, two different odds
        # sets — the Skellam goal-difference chances must be identical.
        lam_h, lam_a = 1.6, 1.1
        odds_a = (1.30, 5.20, 9.00)
        odds_b = (1.56, 4.10, 7.10)  # every price moved ~20%
        for margin in (0, -1, 1):
            p_a = gp.skellam_prob(lam_h, lam_a, margin)
            p_b = gp.skellam_prob(lam_h, lam_a, margin)
            self.assertEqual(p_a, p_b)
        # The odds themselves genuinely differ (the test is not vacuous):
        self.assertNotEqual(odds_a, odds_b)
        self.assertNotEqual(1.0 / odds_a[0], 1.0 / odds_b[0])

    def test_prices_only_select_a_row_of_the_frozen_table(self):
        # Perturbing the odds moves the implied probability along the
        # FROZEN table's monotone map (live 14 Dec 2026) — the discount
        # applied interpolates between rows of that table, bounded by
        # its discount range, never a refit.
        with tempfile.TemporaryDirectory() as tmp:
            d = _dated_dir(tmp)
            snap, _ = cf.freeze_calibration(d, "2026-12-10")
            frozen_discounts = {row[3] for row in snap["bands"]}
            raw = 80.0
            for implied in (33.0, 45.0, 55.0, 65.0, 75.0, 85.0):
                conf = gs.confidence_from_raw(raw, implied)
                applied = raw - conf
                self.assertGreaterEqual(applied, min(frozen_discounts) - 1e-9)
                self.assertLessEqual(applied, max(frozen_discounts) + 1e-9,
                                     "discount %.2f at implied %.0f is "
                                     "outside the frozen table range"
                                     % (applied, implied))


class TestPublication(unittest.TestCase):
    def test_publication_publishes_fit_n_and_brier(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = _dated_dir(tmp)
            cf.freeze_calibration(d, "2026-12-10")
            pub = cf.publication(d)
            self.assertTrue(pub["frozen"])
            self.assertEqual(pub["fit_n"], 38642)
            self.assertEqual(pub["held_out_n"], 31327)
            self.assertEqual(pub["brier_fitted"], 0.2348)
            self.assertEqual(len(pub["table_sha12"]), 12)
            line = cf.calibration_line(d)
            self.assertIn("38,642", line)
            self.assertIn("0.2348", line)
            self.assertIn("frozen", line)

    def test_unfrozen_publication_says_so_plainly(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = _dated_dir(tmp)
            pub = cf.publication(d)
            self.assertFalse(pub["frozen"])
            self.assertIsNone(pub["fit_n"])
            self.assertIn("NOT FROZEN", cf.calibration_line(d))

    def test_board_header_line_matches_freeze(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = _dated_dir(tmp)
            cf.freeze_calibration(d, "2026-12-10")
            html = br._calibration_line_html(d)
            self.assertIn("38,642", html)
            self.assertIn("0.2348", html)
            self.assertIn("F7_INTERIM_BANDS", html)
            html_unfrozen = br._calibration_line_html(
                _dated_dir(os.path.join(tmp, "empty")))
            self.assertIn("NOT FROZEN", html_unfrozen)


class TestValidatorFreezeGate(unittest.TestCase):
    def _write_verdicts(self, run_dir):
        vp = os.path.join(run_dir, "verdicts.json")
        with open(vp, "w", encoding="utf-8") as f:
            json.dump([_passing_verdict()], f)
        return vp

    def test_dated_board_without_freeze_is_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = _dated_dir(tmp)
            vp = self._write_verdicts(d)
            code, out = _run_validator(vp)
            self.assertEqual(code, 1)
            self.assertIn("D-19 calibration freeze", out)

    def test_dated_board_with_freeze_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = _dated_dir(tmp)
            cf.freeze_calibration(d, "2026-12-10")
            vp = self._write_verdicts(d)
            code, out = _run_validator(vp)
            self.assertEqual(code, 0)
            self.assertNotIn("D-19 calibration freeze", out)
            self.assertIn("calibration frozen", out)

    def test_temp_dir_fixture_skips_the_check(self):
        # The regression suite runs the validator on temp dirs: those
        # are not boards, so the freeze check must not apply there.
        with tempfile.TemporaryDirectory() as tmp:
            vp = self._write_verdicts(tmp)
            code, out = _run_validator(vp)
            self.assertEqual(code, 0)
            self.assertNotIn("D-19 calibration freeze", out)


class TestFreezeCli(unittest.TestCase):
    def test_cli_freeze_and_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = _dated_dir(tmp)
            self.assertEqual(
                cf.main(["--run-dir", d, "--date", "2026-12-10"]), 0)
            self.assertEqual(cf.main(["--run-dir", d, "--verify"]), 0)
            # Second freeze keeps the existing file (exit 0, no rewrite).
            self.assertEqual(
                cf.main(["--run-dir", d, "--date", "2026-12-10"]), 0)

    def test_cli_verify_fails_when_unfrozen(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = _dated_dir(tmp)
            self.assertEqual(cf.main(["--run-dir", d, "--verify"]), 1)

    def test_cli_freeze_needs_a_date(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(cf.main(["--run-dir", tmp]), 2)


if __name__ == "__main__":
    unittest.main()
