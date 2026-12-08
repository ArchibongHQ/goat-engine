#!/usr/bin/env python3
"""Tests for load_football_data_prices (F4b) in load_goat_history.py.

Unittest, stdlib only. The loader is exercised against a small
synthetic SQLite database (real external_matches / external_prices /
ingest_log schemas) — never the live goat_history.db. The full-corpus
load is proven separately on a copy of the live DB in staging (see
LANDING-RECORD-F4.md); this file pins the mapping, the idempotency,
and the never-invent rules.

Run: python3 -m unittest tests.test_load_football_data_prices -v
"""
import importlib.util
import json
import os
import sqlite3
import tempfile
import unittest

FILES = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOADER = os.path.join(FILES, "karpathy-loop", "c-database",
                      "load_goat_history.py")


def load_module():
    spec = importlib.util.spec_from_file_location("load_goat_history",
                                                  LOADER)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


LGH = load_module()

EXT_SCHEMA = """CREATE TABLE external_matches (
    match_id TEXT NOT NULL, source TEXT NOT NULL, season TEXT,
    division TEXT, match_date TEXT, home TEXT, away TEXT,
    ft_home INTEGER, ft_away INTEGER, ht_home INTEGER, ht_away INTEGER,
    ftr TEXT, stats_json TEXT, odds_json TEXT, price_basis TEXT NOT NULL,
    licence TEXT, provenance TEXT, quarantined INTEGER NOT NULL DEFAULT 0,
    source_file TEXT, PRIMARY KEY (match_id, source));"""

PRICES_SCHEMA = """CREATE TABLE external_prices (
    match_id TEXT NOT NULL, source TEXT NOT NULL DEFAULT 'archangel',
    bookmaker TEXT, price_ts TEXT, market TEXT, line TEXT, odds REAL,
    settlement_label TEXT,
    PRIMARY KEY (match_id, source, bookmaker, price_ts, market, line));"""

LOG_SCHEMA = """CREATE TABLE ingest_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT, loaded_at TEXT NOT NULL,
    source TEXT NOT NULL, run_date TEXT, table_name TEXT,
    rows_loaded INTEGER NOT NULL DEFAULT 0,
    rows_dropped INTEGER NOT NULL DEFAULT 0, drop_reasons_json TEXT,
    source_file TEXT, source_sha256 TEXT, note TEXT);"""


def _ext(mid, source, mdate, odds):
    return (mid, source, None, "E0", mdate, "Arsenal", "Chelsea", 2, 0,
            None, None, "H", None,
            json.dumps(odds) if odds is not None else None,
            "closing_avg", None, None, 0, None)


class TestLoadFootballDataPrices(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        self.conn = sqlite3.connect(self.tmp.name)
        self.conn.executescript(EXT_SCHEMA + PRICES_SCHEMA + LOG_SCHEMA)
        self.cur = self.conn.cursor()

    def tearDown(self):
        self.conn.close()
        os.unlink(self.tmp.name)

    def _prices(self):
        return self.cur.execute(
            "SELECT match_id, bookmaker, market, line, odds,"
            " settlement_label FROM external_prices"
            " ORDER BY match_id, bookmaker, market, line").fetchall()

    def test_mapping_1x2_and_totals(self):
        odds = {"B365H": 2.5, "B365D": 3.4, "B365A": 2.9,
                "AvgH": 2.45, "AvgD": 3.3, "AvgA": 2.85,
                "B365>2.5": 1.9, "B365<2.5": 2.0,
                "MaxCH": 2.6, "AvgC>2.5": 1.95}
        self.cur.execute(
            "INSERT INTO external_matches (match_id, source, season,"
            " division, match_date, home, away, ft_home, ft_away,"
            " ht_home, ht_away, ftr, stats_json, odds_json, price_basis,"
            " licence, provenance, quarantined, source_file)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            _ext("m1", "football-data", "15/08/2026", odds))
        self.conn.commit()
        n = LGH.load_football_data_prices(self.cur)
        self.assertEqual(n, 10)
        rows = self._prices()
        self.assertEqual(len(rows), 10)
        by_key = {(r[1], r[2], r[3]): r[4] for r in rows}
        self.assertAlmostEqual(by_key[("bet365", "1x2", "H")], 2.5)
        self.assertAlmostEqual(by_key[("avg", "1x2", "H")], 2.45)
        self.assertAlmostEqual(
            by_key[("bet365", "totals", "2.5 over")], 1.9)
        self.assertAlmostEqual(
            by_key[("bet365", "totals", "2.5 under")], 2.0)
        self.assertAlmostEqual(by_key[("max_close", "1x2", "H")], 2.6)
        self.assertAlmostEqual(
            by_key[("avg_close", "totals", "2.5 over")], 1.95)
        # Every row carries the corpus price basis + match date.
        for r in rows:
            self.assertEqual(r[0], "m1")
            self.assertEqual(r[5], "closing_avg")

    def test_only_football_data_source_loads(self):
        self.cur.execute(
            "INSERT INTO external_matches (match_id, source, season,"
            " division, match_date, home, away, ft_home, ft_away,"
            " ht_home, ht_away, ftr, stats_json, odds_json, price_basis,"
            " licence, provenance, quarantined, source_file)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            _ext("a1", "adamgbor", "12/08/2026",
                 {"B365H": 2.5, "B365D": 3.4, "B365A": 2.9}))
        self.cur.execute(
            "INSERT INTO external_matches (match_id, source, season,"
            " division, match_date, home, away, ft_home, ft_away,"
            " ht_home, ht_away, ftr, stats_json, odds_json, price_basis,"
            " licence, provenance, quarantined, source_file)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            _ext("f1", "football-data", "15/08/2026", {"B365H": 2.5}))
        self.conn.commit()
        n = LGH.load_football_data_prices(self.cur)
        self.assertEqual(n, 1)
        self.assertEqual(self.cur.execute(
            "SELECT COUNT(*) FROM external_prices").fetchone()[0], 1)

    def test_no_odds_rows_contribute_nothing(self):
        for mid, odds in (("m1", None), ("m2", {}),
                          ("m3", {"AHh": -0.5, "AHCh": -0.5})):
            self.cur.execute(
                "INSERT INTO external_matches (match_id, source, season,"
                " division, match_date, home, away, ft_home, ft_away,"
                " ht_home, ht_away, ftr, stats_json, odds_json,"
                " price_basis, licence, provenance, quarantined,"
                " source_file) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                _ext(mid, "football-data", "15/08/2026", odds))
        self.conn.commit()
        # m3 carries AH LINES only (no AH odds in the corpus) — zero rows.
        self.assertEqual(LGH.load_football_data_prices(self.cur), 0)

    def test_invalid_prices_skipped_never_invented(self):
        odds = {"B365H": 1.0, "B365D": 0.5, "B365A": "nonsense",
                "AvgH": 2.5}
        self.cur.execute(
            "INSERT INTO external_matches (match_id, source, season,"
            " division, match_date, home, away, ft_home, ft_away,"
            " ht_home, ht_away, ftr, stats_json, odds_json, price_basis,"
            " licence, provenance, quarantined, source_file)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            _ext("m1", "football-data", "15/08/2026", odds))
        self.conn.commit()
        n = LGH.load_football_data_prices(self.cur)
        self.assertEqual(n, 1)
        self.assertEqual(self._prices()[0][1], "avg")

    def test_multi_match_load(self):
        # Regression: inserting on the SELECT cursor while iterating
        # it resets the iteration (sqlite3) and loads only the first
        # match. Two matches must both land.
        for mid in ("m1", "m2"):
            self.cur.execute(
                "INSERT INTO external_matches (match_id, source, season,"
                " division, match_date, home, away, ft_home, ft_away,"
                " ht_home, ht_away, ftr, stats_json, odds_json,"
                " price_basis, licence, provenance, quarantined,"
                " source_file) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                _ext(mid, "football-data", "15/08/2026",
                     {"B365H": 2.5, "B365D": 3.4, "B365A": 2.9}))
        self.conn.commit()
        self.assertEqual(LGH.load_football_data_prices(self.cur), 6)
        self.assertEqual(
            self.cur.execute(
                "SELECT COUNT(DISTINCT match_id) FROM external_prices")
            .fetchone()[0], 2)

    def test_idempotent_and_replaces_only_football_data(self):
        self.cur.execute(
            "INSERT INTO external_prices (match_id, source, bookmaker,"
            " price_ts, market, line, odds, settlement_label)"
            " VALUES ('arch1', 'archangel', 'pinnacle', '2026-01-01',"
            " '1x2', NULL, 2.0, 'closing')")
        self.cur.execute(
            "INSERT INTO external_matches (match_id, source, season,"
            " division, match_date, home, away, ft_home, ft_away,"
            " ht_home, ht_away, ftr, stats_json, odds_json, price_basis,"
            " licence, provenance, quarantined, source_file)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            _ext("m1", "football-data", "15/08/2026", {"B365H": 2.5}))
        self.conn.commit()
        self.assertEqual(LGH.load_football_data_prices(self.cur), 1)
        self.assertEqual(LGH.load_football_data_prices(self.cur), 1)
        rows = self._prices()
        self.assertEqual(len(rows), 2)
        self.assertIn("archangel", [r[0] for r in
                                    self.cur.execute(
                                        "SELECT source FROM external_prices")
                                    .fetchall()])

    def test_ingest_logged(self):
        self.cur.execute(
            "INSERT INTO external_matches (match_id, source, season,"
            " division, match_date, home, away, ft_home, ft_away,"
            " ht_home, ht_away, ftr, stats_json, odds_json, price_basis,"
            " licence, provenance, quarantined, source_file)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            _ext("m1", "football-data", "15/08/2026", {"B365H": 2.5}))
        self.conn.commit()
        LGH.load_football_data_prices(self.cur)
        log = self.cur.execute(
            "SELECT table_name, rows_loaded, note FROM ingest_log"
            " ORDER BY id DESC LIMIT 1").fetchone()
        self.assertEqual(log[0], "external_prices")
        self.assertEqual(log[1], 1)
        self.assertIn("football-data closing prices", log[2])


if __name__ == "__main__":
    unittest.main()
