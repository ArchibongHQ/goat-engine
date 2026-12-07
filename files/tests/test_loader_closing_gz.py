#!/usr/bin/env python3
"""Regression tests for the 5 Dec 2026 closing-prices wipe (closeout).

Root cause: load_day_closing read closing_odds/<day>.jsonl,
closing_prices.json and sharp_closing.json with plain open() only, while
the storage job had compressed the 5 Dec files in place (.gz-only).
The loader found nothing, stored 0 rows — after first DELETEing the
day's 77,255 loaded rows. Fix: resolve each closing input through
_resolve_json_path (plain preferred, .gz fallback), as the rest of the
loader already does.

These tests load a synthetic gzipped closing fixture set into an
in-memory DB via the real schema.sql; they never touch the live DB.
"""
import gzip
import json
import os
import sqlite3
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "karpathy-loop", "c-database"))

import load_goat_history as loader

DAY = "2026-12-05"
EID = "sr:match:1"
EID2 = "sr:match:2"


def _jsonl_row(eid, outcome, odds, seen_at, market="1X2", mid="1"):
    return {"eventId": eid, "market": market, "market_family": "1x2",
            "market_id": mid, "specifier": "", "outcome": outcome,
            "odds_closing": odds, "odds_taken": odds,
            "usable": True, "usable_why": "test",
            "seen_at": seen_at, "kickoff_utc": "2026-12-05T12:00:00Z"}


def _cp_row(outcome, odds, retrieved_at, market="1X2", mid="1"):
    return {"market": market, "market_family": "1x2", "market_id": mid,
            "specifier": "", "outcome": outcome, "odds": odds,
            "odds_taken": odds, "retrieved_at": retrieved_at,
            "kickoff_utc": "2026-12-05T12:00:00Z"}


class TestClosingGz(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.runs = os.path.join(self.tmp.name, "daily-runs")
        self.day_dir = os.path.join(self.runs, DAY)
        os.makedirs(os.path.join(self.day_dir, "closing_odds"))
        self._orig_runs = loader.RUNS
        loader.RUNS = self.runs
        self.con = sqlite3.connect(":memory:")
        with open(loader.SCHEMA_PATH, encoding="utf-8") as f:
            self.con.executescript(f.read())
        self.cur = self.con.cursor()

    def tearDown(self):
        self.con.close()
        loader.RUNS = self._orig_runs
        self.tmp.cleanup()

    def _write(self, rel, obj, gz=False, raw=None):
        path = os.path.join(self.day_dir, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if gz:
            path = path + ".gz"
            with gzip.open(path, "wt", encoding="utf-8") as f:
                f.write(raw if raw is not None else json.dumps(obj))
        else:
            with open(path, "w", encoding="utf-8") as f:
                f.write(raw if raw is not None else json.dumps(obj))
        return path

    def _rows(self):
        return self.cur.execute(
            "SELECT fixture_id, market, outcome, close_odds, source_file"
            " FROM closing_prices WHERE run_date=? ORDER BY fixture_id, outcome",
            (DAY,)).fetchall()

    def test_gzipped_closing_set_loads(self):
        """The 5 Dec shape: gz jsonl + gz closing_prices + plain sharp {}."""
        jl_raw = "\n".join(json.dumps(r) for r in [
            _jsonl_row(EID, "Home", 1.80, "2026-12-05T10:00:00Z"),
            _jsonl_row(EID, "Draw", 3.60, "2026-12-05T10:00:00Z"),
        ]) + "\n"
        self._write(os.path.join("closing_odds", "%s.jsonl" % DAY),
                    None, gz=True, raw=jl_raw)
        self._write("closing_prices.json",
                    {"prices": {EID2: [_cp_row("Home", 2.10, "2026-12-05T11:00:00Z")]}},
                    gz=True)
        self._write("sharp_closing.json", {}, gz=False)
        n = loader.load_day_closing(self.cur, DAY)
        self.assertEqual(n, 3)
        rows = self._rows()
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(r[4].endswith(".gz") for r in rows),
                        "source_file should record the .gz file actually read: %r" % (rows,))
        self.assertEqual({(r[0], r[2]) for r in rows},
                         {(EID, "Home"), (EID, "Draw"), (EID2, "Home")})

    def test_gzipped_sharp_closing_loads(self):
        self._write("sharp_closing.json",
                    {EID: {"odds": {"Home": 1.90, "Away": 4.20},
                           "created_at": {"Home": "2026-12-05T11:30:00Z",
                                          "Away": "2026-12-05T11:30:00Z"}}},
                    gz=True)
        n = loader.load_day_closing(self.cur, DAY)
        self.assertEqual(n, 2)
        rows = self._rows()
        self.assertEqual({(r[0], r[2], r[3]) for r in rows},
                         {(EID, "Home", 1.90), (EID, "Away", 4.20)})
        self.assertTrue(all(r[4].endswith(".gz") for r in rows))

    def test_plain_files_still_load(self):
        """No regression on the normal (uncompressed) path."""
        jl_raw = json.dumps(_jsonl_row(EID, "Home", 1.80, "2026-12-05T10:00:00Z")) + "\n"
        self._write(os.path.join("closing_odds", "%s.jsonl" % DAY),
                    None, gz=False, raw=jl_raw)
        self._write("closing_prices.json",
                    {"prices": {EID2: [_cp_row("Away", 2.50, "2026-12-05T11:00:00Z")]}},
                    gz=False)
        n = loader.load_day_closing(self.cur, DAY)
        self.assertEqual(n, 2)
        rows = self._rows()
        self.assertTrue(all(not r[4].endswith(".gz") for r in rows))

    def test_plain_preferred_over_gz(self):
        """When both exist, the plain file wins (matches _resolve_json_path)."""
        self._write("closing_prices.json",
                    {"prices": {EID: [_cp_row("Home", 2.00, "2026-12-05T11:00:00Z")]}},
                    gz=False)
        self._write("closing_prices.json",
                    {"prices": {EID: [_cp_row("Home", 9.99, "2026-12-05T11:00:00Z")]}},
                    gz=True)
        loader.load_day_closing(self.cur, DAY)
        rows = self._rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][3], 2.00)
        self.assertFalse(rows[0][4].endswith(".gz"))

    def test_latest_wins_across_gz_sources(self):
        """Dedup: same key in gz jsonl and gz cp — later snapshot wins."""
        jl_raw = json.dumps(_jsonl_row(EID, "Home", 1.80, "2026-12-05T10:00:00Z")) + "\n"
        self._write(os.path.join("closing_odds", "%s.jsonl" % DAY),
                    None, gz=True, raw=jl_raw)
        self._write("closing_prices.json",
                    {"prices": {EID: [_cp_row("Home", 1.75, "2026-12-05T11:00:00Z")]}},
                    gz=True)
        n = loader.load_day_closing(self.cur, DAY)
        self.assertEqual(n, 1)
        self.assertEqual(self._rows()[0][3], 1.75)

    def test_missing_closing_files_is_zero_not_crash(self):
        n = loader.load_day_closing(self.cur, DAY)
        self.assertEqual(n, 0)
        self.assertEqual(self._rows(), [])


if __name__ == "__main__":
    unittest.main()
