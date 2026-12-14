#!/usr/bin/env python3
"""Tests for the B1 promotion step (review, 2 Dec 2026):
promote_swapped_board + the --promote CLI flag on goal_verifier.py.

The Goal Verifier writes only side files (swapped_verdicts_<date>.json
etc.) and never writes back to verdicts.json, while the report and both
bookers read verdicts.json — so without promotion the swaps and all
goal_verifier blocks never reach the delivered board. Promotion is the
explicit, fail-closed step that copies the swapped board over
verdicts.json / slips.json (backed up first), after a PASSING run only.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

from engine import goal_verifier as gv  # noqa: E402

DATE = "2026-12-02"
PARAMS = os.path.join(STAGE, "verifier_params.json")


def _write(path, obj):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh)


class PromoteCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="ne15-promote-")
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        # The real shapes: verdicts.json is an envelope dict (meta keys
        # + "verdicts" + the merge's board-list keys); slips.json is an
        # envelope dict; swapped_verdicts is a BARE LIST; swapped_slips
        # is an envelope dict.
        _write(os.path.join(self.dir, "verdicts.json"),
               {"date": DATE, "run": "test",
                "generated_at_utc": "2026-12-02T03:15:00+00:00",
                "verdicts": [{"eventId": "x", "market": "OLD"}],
                "strongest_5": ["sr:match:old"],
                "value_acca_10": ["sr:match:old"]})
        _write(os.path.join(self.dir, "slips.json"),
               {"date": DATE, "generated_at": DATE,
                "note": "Leg lists for booking.",
                "slips": [{"name": "old"}]})

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _stage_swapped(self, verdict_word, exit_code=0):
        _write(os.path.join(self.dir, "verifier_result_%s.json" % DATE),
               {"verdict": verdict_word, "exit_code": exit_code})
        _write(os.path.join(self.dir, "swapped_verdicts_%s.json" % DATE),
               [{"eventId": "x", "market": "NEW"}])
        _write(os.path.join(self.dir, "swapped_slips_%s.json" % DATE),
               {"date": DATE, "generated_at": DATE,
                "note": "Leg lists for booking.",
                "slips": [{"name": "new"}]})

    def _load(self, name):
        with open(os.path.join(self.dir, name), encoding="utf-8") as fh:
            return json.load(fh)

    def test_pass_promotes_and_backs_up(self):
        self._stage_swapped("PASS_LABELLED")
        out = gv.promote_swapped_board(self.dir, DATE)
        promoted = self._load("verdicts.json")
        # The promoted file keeps the ENVELOPE shape (a bare list would
        # break write_pool_lists / build_report / the booker): meta
        # keys kept, verdicts replaced, stale board lists dropped.
        self.assertIsInstance(promoted, dict)
        self.assertEqual(promoted["date"], DATE)
        self.assertEqual(promoted["run"], "test")
        self.assertEqual(promoted["verdicts"][0]["market"], "NEW")
        self.assertNotIn("strongest_5", promoted)
        self.assertNotIn("value_acca_10", promoted)
        self.assertEqual(
            self._load("slips.json")["slips"][0]["name"], "new")
        backup = self._load("verdicts.json.pre-verifier-%s.bak" % DATE)
        self.assertEqual(backup["verdicts"][0]["market"], "OLD")
        self.assertEqual(backup["strongest_5"], ["sr:match:old"])
        self.assertEqual(
            self._load("slips.json.pre-verifier-%s.bak" % DATE)
            ["slips"][0]["name"], "old")
        self.assertEqual(out["backed_up"], ["verdicts.json", "slips.json"])
        self.assertEqual(out["verdicts"],
                         os.path.join(self.dir, "verdicts.json"))
        self.assertEqual(out["slips"], os.path.join(self.dir, "slips.json"))

    def test_promote_recaptures_empty_pick_specifier(self):
        # F-233: a swapped board whose pick specifier is "" but whose
        # own-family best_line carries it must promote with the
        # specifier filled in, top-level and bookAs. Shape is the 7 Dec
        # 2026 sr:match:72735958 both-halves leg.
        verdict = {
            "eventId": "sr:match:72735958", "home": "Esenler Erokspor",
            "away": "Pendikspor", "market": "Both Halves Under X.5",
            "market_id": "59", "market_family": "both_halves",
            "specifier": "", "outcome": "No", "odds": 1.34,
            "bookAs": {"market_id": "59",
                       "market_name": "Both Halves Under X.5",
                       "selection_desc": "No", "specifier": ""},
            "evaluated_families": {
                "both_halves": {
                    "selected": False, "combined_score": 56.09,
                    "best_line": {
                        "market": "Both Halves Under X.5",
                        "market_id": "59", "outcome": "No", "odds": 1.34,
                        "specifier": "total=1.5",
                        "combined_score": 56.09}}}}
        _write(os.path.join(self.dir, "verifier_result_%s.json" % DATE),
               {"verdict": "PASS_LABELLED", "exit_code": 0})
        _write(os.path.join(self.dir, "swapped_verdicts_%s.json" % DATE),
               [verdict])
        _write(os.path.join(self.dir, "swapped_slips_%s.json" % DATE),
               {"date": DATE, "generated_at": DATE,
                "note": "Leg lists for booking.",
                "slips": [{"name": "new"}]})
        gv.promote_swapped_board(self.dir, DATE)
        promoted = self._load("verdicts.json")["verdicts"][0]
        self.assertEqual(promoted["specifier"], "total=1.5")
        self.assertEqual(promoted["bookAs"]["specifier"], "total=1.5")

    def test_pass_family_variants_promote(self):
        for verdict_word in ("PASS", "PASS_WITH_SWAPS", "PASS_LABELLED"):
            self._stage_swapped(verdict_word)
            gv.promote_swapped_board(self.dir, DATE)
            self.assertEqual(
                self._load("verdicts.json")["verdicts"][0]["market"], "NEW",
                verdict_word)
            # Reset for the next variant (backups must keep the ORIGINAL).
            _write(os.path.join(self.dir, "verdicts.json"),
                   {"verdicts": [{"eventId": "x", "market": "OLD"}]})

    def test_second_promote_keeps_original_backup(self):
        self._stage_swapped("PASS_LABELLED")
        gv.promote_swapped_board(self.dir, DATE)
        out = gv.promote_swapped_board(self.dir, DATE)
        self.assertEqual(out["backed_up"], [])
        self.assertEqual(
            self._load("verdicts.json.pre-verifier-%s.bak" % DATE)
            ["verdicts"][0]["market"], "OLD")

    def test_withheld_refuses_with_no_copy(self):
        self._stage_swapped("WITHHELD", exit_code=1)
        with self.assertRaises(RuntimeError):
            gv.promote_swapped_board(self.dir, DATE)
        self.assertEqual(
            self._load("verdicts.json")["verdicts"][0]["market"], "OLD")
        self.assertEqual(
            self._load("slips.json")["slips"][0]["name"], "old")
        self.assertFalse(os.path.exists(os.path.join(
            self.dir, "verdicts.json.pre-verifier-%s.bak" % DATE)))
        self.assertFalse(os.path.exists(os.path.join(
            self.dir, "slips.json.pre-verifier-%s.bak" % DATE)))

    def test_pass_without_swapped_files_refuses(self):
        _write(os.path.join(self.dir, "verifier_result_%s.json" % DATE),
               {"verdict": "PASS", "exit_code": 0})
        with self.assertRaises(RuntimeError):
            gv.promote_swapped_board(self.dir, DATE)
        self.assertEqual(
            self._load("verdicts.json")["verdicts"][0]["market"], "OLD")

    def test_missing_result_file_refuses(self):
        with self.assertRaises(RuntimeError):
            gv.promote_swapped_board(self.dir, DATE)
        self.assertEqual(
            self._load("verdicts.json")["verdicts"][0]["market"], "OLD")

    def test_cli_promote_after_passing_run(self):
        # --promote on a passing run promotes; the mock stands in for
        # run_goal_verifier and writes what it would write.
        def fake_pass(args, params, timestamp):
            self._stage_swapped("PASS_WITH_SWAPS")
            return 0

        argv = ["--date", DATE, "--run-dir", self.dir,
                "--verdicts", os.path.join(self.dir, "verdicts.json"),
                "--slips", os.path.join(self.dir, "slips.json"),
                "--events", os.path.join(self.dir, "events.json"),
                "--enrichment", os.path.join(self.dir, "enrichment.json"),
                "--out-dir", self.dir, "--promote",
                "--verifier-params", PARAMS]
        with mock.patch.object(gv, "run_goal_verifier",
                              side_effect=fake_pass):
            rc = gv.main(argv)
        self.assertEqual(rc, 0)
        self.assertEqual(
            self._load("verdicts.json")["verdicts"][0]["market"], "NEW")

    def test_cli_promote_refuses_after_withheld_run(self):
        def fake_withheld(args, params, timestamp):
            self._stage_swapped("WITHHELD", exit_code=1)
            return 1

        argv = ["--date", DATE, "--run-dir", self.dir,
                "--verdicts", os.path.join(self.dir, "verdicts.json"),
                "--slips", os.path.join(self.dir, "slips.json"),
                "--events", os.path.join(self.dir, "events.json"),
                "--enrichment", os.path.join(self.dir, "enrichment.json"),
                "--out-dir", self.dir, "--promote",
                "--verifier-params", PARAMS]
        with mock.patch.object(gv, "run_goal_verifier",
                              side_effect=fake_withheld):
            rc = gv.main(argv)
        self.assertEqual(rc, 1)
        self.assertEqual(
            self._load("verdicts.json")["verdicts"][0]["market"], "OLD")
        self.assertFalse(os.path.exists(os.path.join(
            self.dir, "verdicts.json.pre-verifier-%s.bak" % DATE)))

    def test_cli_without_promote_leaves_board_untouched(self):
        # Without --promote the swapped board stays in its side files
        # even after a passing run — that is the pre-B1 behaviour, kept.
        def fake_pass(args, params, timestamp):
            self._stage_swapped("PASS")
            return 0

        argv = ["--date", DATE, "--run-dir", self.dir,
                "--verdicts", os.path.join(self.dir, "verdicts.json"),
                "--slips", os.path.join(self.dir, "slips.json"),
                "--events", os.path.join(self.dir, "events.json"),
                "--enrichment", os.path.join(self.dir, "enrichment.json"),
                "--out-dir", self.dir,
                "--verifier-params", PARAMS]
        with mock.patch.object(gv, "run_goal_verifier",
                              side_effect=fake_pass):
            rc = gv.main(argv)
        self.assertEqual(rc, 0)
        self.assertEqual(
            self._load("verdicts.json")["verdicts"][0]["market"], "OLD")


if __name__ == "__main__":
    unittest.main()
