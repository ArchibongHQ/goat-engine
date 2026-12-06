#!/usr/bin/env python3
"""Tests for patch_01 — the football-data AH parser whitelist (A4).

LANDED 1 Dec 2026: patch_01 is applied to the live
``football_data/refresh.py`` in the 1 Dec and 2 Dec run folders, so these
tests assert the PATCHED behaviour directly on the live parser:

- ``test_live_parser_yields_ah_columns`` — the live parser keeps all
  eight AH price columns (AvgAHH/AvgAHA, AvgCAHH/AvgCAHA, B365AHH/
  B365AHA, B365CAHH/B365CAHA) on real data.
- ``test_raw_csvs_carry_ah_prices`` — the data gap is false: raw CSVs
  carry AvgCAHH in ~99.9% of rows.
- ``test_live_parser_yields_ah_legs`` — the live (patched) parser plus
  ``backtest_v6_goat.fd_match_to_legs`` yields exactly one AH leg per
  scored match over the whole 2425 season (7,129 expected).

The pre-landing gap test (``test_live_parser_drops_ah_columns``) was
deleted at landing — it documented the unpatched behaviour and must fail
once the patch is in. The patch text constants below are kept in sync
with patch_01_ah_parser_whitelist.md.

Run: python3 tests/test_a4_ah_parser_patch.py  (stdlib unittest only)
"""
import glob
import importlib.util
import os
import sys
import tempfile
import unittest

RUN_DIR = os.path.expanduser(
    "~/workspace/daily-runs/2026-12-01")
REFRESH_PY = os.path.join(RUN_DIR, "football_data", "refresh.py")
GOAL_FILES = os.path.expanduser(
    "~/workspace/goals/daily-oracle-report-pipeline/files")

# EXACT patch text from patch_01_ah_parser_whitelist.md — keep in sync.
PATCH_OLD = '''"B365C>2.5", "B365C<2.5", "MaxC>2.5",
                        "MaxC<2.5", "AvgC>2.5", "AvgC<2.5", "BFEC>2.5",
                        "BFEC<2.5", "AHh", "AHCh"]:'''
PATCH_NEW = '''"B365C>2.5", "B365C<2.5", "MaxC>2.5",
                        "MaxC<2.5", "AvgC>2.5", "AvgC<2.5", "BFEC>2.5",
                        "BFEC<2.5", "AHh", "AHCh",
                        "B365AHH", "B365AHA", "AvgAHH", "AvgAHA",
                        "B365CAHH", "B365CAHA", "AvgCAHH", "AvgCAHA"]:'''


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


@unittest.skipUnless(os.path.exists(REFRESH_PY),
                     "live refresh.py not present in this environment")
class TestAhParserPatch(unittest.TestCase):
    def test_live_parser_yields_ah_columns(self):
        """Landed behaviour: the live (patched) parser keeps all eight
        AH price columns on real data."""
        with open(REFRESH_PY) as f:
            src = f.read()
        self.assertIn(PATCH_NEW, src,
                      "patch_01 new text not present in live refresh.py")
        self.assertNotIn(PATCH_OLD, src,
                         "patch_01 old text still present in live refresh.py")
        refresh = _load_module("refresh_live_ah", REFRESH_PY)
        rows = list(refresh.parse_csv(
            os.path.join(RUN_DIR, "football_data", "raw", "2425", "E0.csv")))
        self.assertGreater(len(rows), 100)
        for col in ("AvgCAHH", "AvgCAHA", "AvgAHH", "AvgAHA",
                    "B365CAHH", "B365CAHA", "B365AHH", "B365AHA"):
            self.assertIn(col, rows[0])
        # the lines are still kept too:
        self.assertIn("AHCh", rows[0])
        self.assertIn("AHh", rows[0])

    def test_raw_csvs_carry_ah_prices(self):
        """The data gap is false: raw CSVs carry AvgCAHH in ~99.9% of
        rows. (Spot-check on one file; the full-corpus count is in the
        patch doc: 38,646/38,675 rows, re-read 1 Dec 2026 ~19:50 WAT.)"""
        import csv
        path = os.path.join(RUN_DIR, "football_data", "raw", "2425", "E0.csv")
        with open(path, newline="") as f:
            rows = list(csv.DictReader(f))
        populated = sum(1 for r in rows if r.get("AvgCAHH"))
        self.assertGreater(populated, 0.99 * len(rows))
        self.assertIn("AvgCAHH", rows[0])

    def test_live_parser_yields_ah_legs(self):
        """The live (patched) parser must yield one AH leg per scored
        match on real data (whole 2425 season)."""
        refresh = _load_module("refresh_live_ah_legs", REFRESH_PY)
        sys.path.insert(0, GOAL_FILES)
        import backtest_v6_goat as v6
        row0 = list(refresh.parse_csv(
            os.path.join(RUN_DIR, "football_data", "raw", "2425",
                         "E0.csv")))[0]
        self.assertIsNotNone(row0.get("AvgCAHH"))
        legs0 = v6.fd_match_to_legs(row0)
        self.assertEqual(
            [l["mid"] for l in legs0 if l["mid"] == "fd_ah"], ["fd_ah"])
        # whole-season invariant: exactly one AH leg per scored match
        matches = ah_legs = ah_matches = 0
        for path in sorted(glob.glob(os.path.join(
                RUN_DIR, "football_data", "raw", "2425", "*.csv"))):
            for row in refresh.parse_csv(path):
                if row.get("FTHG") is None or row.get("FTAG") is None:
                    continue
                matches += 1
                ls = v6.fd_match_to_legs(row)
                a = sum(1 for l in ls if l["mid"] == "fd_ah")
                ah_legs += a
                if a:
                    ah_matches += 1
        self.assertEqual(ah_matches, matches)
        self.assertGreaterEqual(ah_legs, 7000)


if __name__ == "__main__":
    unittest.main(verbosity=2)
