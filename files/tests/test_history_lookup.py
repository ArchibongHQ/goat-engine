#!/usr/bin/env python3
"""Tests for history_lookup.py (F4a). Unittest, stdlib only, standalone.

All DB tests run against a small synthetic SQLite database built in a
temp file — never the live goat_history.db. The live-DB behaviour
(corpus counts, shadow run) is proven by the shadow script in staging,
not by this file.
"""
import hashlib
import json
import os
import sqlite3
import tempfile
import unittest
from datetime import date

from history_lookup import (
    FORM_N, H2H_WINDOW_MONTHS, LAMBDA_ADJUSTMENT_CAP,
    HistoryLookup, canonical_team_key, is_first_team_competition,
    lambda_adjustment, parse_kickoff, parse_match_date,
)

EXT_SCHEMA = """CREATE TABLE external_matches (
    match_id TEXT NOT NULL, source TEXT NOT NULL, season TEXT,
    division TEXT, match_date TEXT, home TEXT, away TEXT,
    ft_home INTEGER, ft_away INTEGER, ht_home INTEGER, ht_away INTEGER,
    ftr TEXT, stats_json TEXT, odds_json TEXT, price_basis TEXT NOT NULL,
    licence TEXT, provenance TEXT, quarantined INTEGER NOT NULL DEFAULT 0,
    source_file TEXT, PRIMARY KEY (match_id, source));"""

FIX_SCHEMA = """CREATE TABLE fixtures (
    fixture_id TEXT NOT NULL, run_date TEXT NOT NULL, home TEXT,
    away TEXT, league TEXT, country TEXT, kickoff_wat TEXT,
    source TEXT NOT NULL DEFAULT 'bookie_ng', is_synthetic INTEGER NOT NULL DEFAULT 0,
    in_events_json INTEGER NOT NULL DEFAULT 0, board_version TEXT,
    early_pass INTEGER NOT NULL DEFAULT 0, source_file TEXT,
    source_sha256 TEXT, PRIMARY KEY (fixture_id, run_date));"""

RES_SCHEMA = """CREATE TABLE results (
    fixture_id TEXT NOT NULL, run_date TEXT NOT NULL, source TEXT,
    second_source TEXT, fetched_at TEXT, ft_home INTEGER, ft_away INTEGER,
    ht_home INTEGER, ht_away INTEGER, status TEXT NOT NULL DEFAULT 'resolved',
    missing_reason TEXT, stats_json TEXT, source_file TEXT,
    PRIMARY KEY (fixture_id, run_date));"""


def _ext(mid, src, div, mdate, home, away, fth, fta, stats=None,
         quarantined=0):
    return (mid, src, None, div, mdate, home, away, fth, fta, None, None,
            None, json.dumps(stats) if stats else None, None,
            "closing_avg", None, None, quarantined, None)


def build_db(path, ext_rows=(), fix_rows=(), res_rows=()):
    conn = sqlite3.connect(path)
    conn.executescript(EXT_SCHEMA + FIX_SCHEMA + RES_SCHEMA)
    for row in ext_rows:
        conn.execute(
            "INSERT INTO external_matches (match_id, source, season,"
            " division, match_date, home, away, ft_home, ft_away,"
            " ht_home, ht_away, ftr, stats_json, odds_json, price_basis,"
            " licence, provenance, quarantined, source_file)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", row)
    for row in fix_rows:
        conn.execute(
            "INSERT INTO fixtures (fixture_id, run_date, home, away,"
            " league, country, kickoff_wat, source, is_synthetic,"
            " in_events_json, board_version, early_pass, source_file,"
            " source_sha256) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", row)
    for row in res_rows:
        conn.execute(
            "INSERT INTO results (fixture_id, run_date, source,"
            " second_source, fetched_at, ft_home, ft_away, ht_home,"
            " ht_away, status, missing_reason, stats_json, source_file)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", row)
    conn.commit()
    conn.close()


class TestNormalisation(unittest.TestCase):
    def test_canonical_keys(self):
        self.assertEqual(canonical_team_key("Man Utd"), "manchester united")
        self.assertEqual(canonical_team_key("Manchester United FC"),
                         "manchester united")
        self.assertEqual(canonical_team_key("M'gladbach"),
                         "borussia monchengladbach")
        self.assertEqual(canonical_team_key("Ein Frankfurt"),
                         "eintracht frankfurt")
        self.assertEqual(canonical_team_key("Spurs"), "tottenham hotspur")
        self.assertEqual(canonical_team_key("Wolves"),
                         "wolverhampton wanderers")
        self.assertEqual(canonical_team_key("PSG"), "paris saint germain")
        self.assertEqual(canonical_team_key(""), "")
        self.assertEqual(canonical_team_key(None), "")

    def test_first_team_filter(self):
        self.assertTrue(is_first_team_competition("Premier League"))
        self.assertTrue(is_first_team_competition("Copa del Rey"))
        self.assertTrue(is_first_team_competition("Champions League"))
        self.assertTrue(is_first_team_competition(None))
        self.assertFalse(is_first_team_competition(
            "U19 Division de Honor Juvenil"))
        self.assertFalse(is_first_team_competition("Premier League U21"))
        self.assertFalse(is_first_team_competition("Reserve League"))
        self.assertFalse(is_first_team_competition("Women Super League"))

    def test_date_parsing(self):
        self.assertEqual(parse_match_date("23/07/2021"), date(2021, 7, 23))
        self.assertEqual(parse_match_date("2023-09-15"), date(2023, 9, 15))
        self.assertEqual(parse_match_date("garbage"), None)
        self.assertEqual(parse_match_date(None), None)
        self.assertEqual(parse_kickoff("2026-12-01 02:00:00+01:00"),
                         date(2026, 12, 1))
        self.assertEqual(parse_kickoff("2026-12-07T16:30:00+00:00"),
                         date(2026, 12, 7))


class TestLookupSynthetic(unittest.TestCase):
    """Synthetic corpus: Arsenal/Chelsea/Spurs in E0 (football-data
    codes), kickoff 2026-12-07. One H2H meeting sits outside the
    18-month window and must be discarded."""

    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        rows = [
            # H2H, inside window: Arsenal 2-0 Chelsea (home), 1-1 (away)
            _ext("m1", "football-data", "E0", "15/08/2026",
                 "Arsenal", "Chelsea", 2, 0,
                 {"HxG": "1.8", "AxG": "0.7"}),
            _ext("m2", "football-data", "E0", "20/09/2026",
                 "Chelsea", "Arsenal", 1, 1,
                 {"HxG": "1.1", "AxG": "1.4"}),
            # H2H, OUTSIDE the 18-month window (Jun 2025) — discarded
            _ext("m3", "football-data", "E0", "01/06/2025",
                 "Arsenal", "Chelsea", 5, 0),
            # Arsenal home form (venue-split): 2 more home wins
            _ext("m4", "football-data", "E0", "03/10/2026",
                 "Arsenal", "Spurs", 3, 1),
            _ext("m5", "football-data", "E0", "24/10/2026",
                 "Arsenal", "Chelsea", 1, 0),
            # Chelsea away form: 1 away win, 1 away loss
            _ext("m6", "football-data", "E0", "04/10/2026",
                 "Spurs", "Chelsea", 0, 2),
            _ext("m7", "football-data", "E0", "25/10/2026",
                 "Arsenal", "Chelsea", 2, 1),
            # Quarantined row: must never count
            _ext("m8", "football-data", "E0", "10/10/2026",
                 "Arsenal", "Chelsea", 9, 0, quarantined=1),
            # Self-match (normalisation collision): skipped, counted
            _ext("m9", "football-data", "E0", "11/10/2026",
                 "Rio Branco AC ES", "Rio Branco FC ES", 1, 1),
            # No-score row (football-charts shape): skipped
            _ext("m10", "football-charts", "E0", "12/10/2026",
                 "Arsenal", "Chelsea", None, None),
            # ON the kickoff date: point-in-time excludes it
            _ext("m11", "football-data", "E0", "07/12/2026",
                 "Arsenal", "Chelsea", 4, 0),
        ]
        build_db(self.tmp.name, ext_rows=rows)
        self.lk = HistoryLookup(self.tmp.name)

    def tearDown(self):
        os.unlink(self.tmp.name)

    def test_corpus_stats(self):
        stats = self.lk.load_corpus()
        # m1-m7 + m11 load (m3 loads — the 18-month window filters it
        # at query time, not load time; m11 loads — the kickoff-day
        # exclusion is point-in-time, also query time).
        self.assertEqual(stats["rows_loaded"], 8)
        self.assertEqual(stats["rows_skipped_no_score"], 1)
        self.assertEqual(stats["rows_skipped_self_match"], 1)
        # m8 quarantined never reaches the loader (WHERE clause).
        self.assertEqual(stats["rows_deduped"], 0)

    def test_h2h_18_month_cap(self):
        f = self.lk.features_for_fixture(
            "Arsenal", "Chelsea", "Premier League", "2026-12-07")
        h2h = f["h2h"]
        # m1, m2, m5, m7 inside the window (m3 discarded, m8
        # quarantined, m11 on kickoff day excluded, m9 self-match).
        self.assertEqual(h2h["n"], 4)
        self.assertEqual(h2h["window_months"], H2H_WINDOW_MONTHS)
        self.assertEqual(h2h["window_start"], "2025-06-07")
        self.assertEqual((h2h["wins_home"], h2h["draws"],
                         h2h["wins_away"]), (3, 1, 0))
        self.assertEqual((h2h["gf_home"], h2h["ga_home"]), (6, 2))
        self.assertAlmostEqual(h2h["gd_per_match"], 1.0)
        self.assertTrue(h2h["competition_matched"])

    def test_form_is_venue_split(self):
        f = self.lk.features_for_fixture(
            "Arsenal", "Chelsea", "Premier League", "2026-12-07")
        home = f["form_home"]
        # Arsenal HOME matches only: m1 (2-0), m3 (5-0, Jun 2025 — form
        # is last-N, not windowed, so it counts), m4 (3-1), m5 (1-0),
        # m7 (2-1). m2 was away.
        self.assertEqual(home["venue"], "home")
        self.assertEqual(home["n"], 5)
        self.assertEqual((home["wins"], home["draws"], home["losses"]),
                         (5, 0, 0))
        self.assertEqual((home["gf"], home["ga"]), (13, 2))
        self.assertAlmostEqual(home["gd_per_match"], 2.2)
        away = f["form_away"]
        # Chelsea AWAY matches only: m1 (0-2), m3 (0-5), m5 (0-1),
        # m6 (2-0), m7 (1-2). m2 was home.
        self.assertEqual(away["venue"], "away")
        self.assertEqual(away["n"], 5)
        self.assertEqual((away["wins"], away["draws"], away["losses"]),
                         (1, 0, 4))
        self.assertEqual((away["gf"], away["ga"]), (3, 10))

    def test_rest_days(self):
        f = self.lk.features_for_fixture(
            "Arsenal", "Chelsea", "Premier League", "2026-12-07")
        rest = f["rest"]
        # Arsenal last match 24/10/2026 (m5) — wait, m7 25/10 is later.
        self.assertEqual(rest["home_last_match"], "2026-10-25")
        self.assertEqual(rest["home_rest_days"], 43)
        self.assertEqual(rest["away_last_match"], "2026-10-25")
        self.assertEqual(rest["away_rest_days"], 43)
        self.assertEqual(rest["rest_diff"], 0)

    def test_rest_none_when_no_history(self):
        f = self.lk.features_for_fixture(
            "Unknown FC", "Also Unknown", "Premier League", "2026-12-07")
        self.assertIsNone(f["rest"]["home_rest_days"])
        self.assertIsNone(f["rest"]["rest_diff"])
        self.assertTrue(f["home_unmapped"])
        self.assertTrue(f["away_unmapped"])

    def test_pi_point_in_time(self):
        f = self.lk.features_for_fixture(
            "Arsenal", "Chelsea", "Premier League", "2026-12-07")
        pi = f["pi"]
        self.assertEqual(pi["as_of"], "2026-12-07")
        # Arsenal won more in the corpus: home rating above away's.
        self.assertGreater(pi["pi_diff"], 0)
        # Thin: Arsenal has only 5 home matches in this synthetic
        # corpus, below the 10-match prior.
        self.assertTrue(pi["thin_data"])
        # A team with no history sits at the league mean, flagged thin.
        g = self.lk.features_for_fixture(
            "Unknown FC", "Chelsea", "Premier League", "2026-12-07")
        self.assertEqual(g["pi"]["pi_home"], 0.0)
        self.assertTrue(g["pi"]["thin_data"])

    def test_xg_degrades_gracefully(self):
        f = self.lk.features_for_fixture(
            "Arsenal", "Chelsea", "Premier League", "2026-12-07")
        xg = f["xg"]
        self.assertFalse(xg["npxg_available"])
        # Arsenal home form is 5 matches; only m1 carries xG.
        self.assertEqual(xg["home"]["n_matches"], 5)
        self.assertEqual(xg["home"]["n_with_xg"], 1)
        self.assertAlmostEqual(xg["home"]["xg_for_per_match"], 1.8)
        self.assertAlmostEqual(xg["home"]["xg_against_per_match"], 0.7)
        self.assertEqual(xg["basis"], "xg")
        # A pair with no matches at all degrades to goals-only.
        g = self.lk.features_for_fixture(
            "Unknown FC", "Also Unknown", "Premier League", "2026-12-07")
        self.assertEqual(g["xg"]["basis"], "goals-only")
        self.assertEqual(g["xg"]["home"]["n_with_xg"], 0)

    def test_travel_never_invented(self):
        f = self.lk.features_for_fixture(
            "Arsenal", "Chelsea", "Premier League", "2026-12-07")
        self.assertIsNone(f["travel"]["travel_km"])
        self.assertIn("no venue", f["travel"]["reason"])

    def test_elo_passthrough(self):
        f = self.lk.features_for_fixture(
            "Arsenal", "Chelsea", "Premier League", "2026-12-07",
            elo={"home": 1850, "away": 1800})
        self.assertEqual(f["elo"]["elo_home"], 1850)
        self.assertEqual(f["elo"]["elo_diff"], 50)
        self.assertTrue(f["elo"]["available"])
        g = self.lk.features_for_fixture(
            "Arsenal", "Chelsea", "Premier League", "2026-12-07")
        self.assertFalse(g["elo"]["available"])
        self.assertIsNone(g["elo"]["elo_home"])

    def test_youth_fixture_gets_no_features(self):
        f = self.lk.features_for_fixture(
            "Arsenal", "Chelsea", "U19 Division de Honor Juvenil",
            "2026-12-07")
        self.assertFalse(f["first_team_competition"])
        self.assertIsNone(f["h2h"])
        self.assertIsNone(f["form_home"])
        self.assertIsNone(f["pi"])

    def test_lambda_adjustment_default_zero(self):
        f = self.lk.features_for_fixture(
            "Arsenal", "Chelsea", "Premier League", "2026-12-07")
        adj = lambda_adjustment(f)
        self.assertEqual(adj["adjustment_goals"], 0.0)
        self.assertFalse(adj["capped"])

    def test_lambda_adjustment_cap(self):
        f = self.lk.features_for_fixture(
            "Arsenal", "Chelsea", "Premier League", "2026-12-07")
        adj = lambda_adjustment(f, weights={
            "pi_diff": 100.0, "h2h_gd_per_match": 100.0,
            "form_gd_diff": 100.0, "rest_diff": 100.0})
        self.assertEqual(adj["adjustment_goals"], LAMBDA_ADJUSTMENT_CAP)
        self.assertTrue(adj["capped"])
        # A small weight set passes through uncapped.
        adj2 = lambda_adjustment(f, weights={"pi_diff": 0.1})
        self.assertAlmostEqual(adj2["adjustment_goals"],
                               0.1 * f["pi"]["pi_diff"] / 2.0, places=4)
        self.assertFalse(adj2["capped"])

    def test_read_only_db_untouched(self):
        with open(self.tmp.name, "rb") as fh:
            before = hashlib.sha256(fh.read()).hexdigest()
        self.lk.features_for_fixture("Arsenal", "Chelsea",
                                     "Premier League", "2026-12-07")
        self.lk.features_for_fixture("Spurs", "Chelsea",
                                     "Premier League", "2026-12-07")
        with open(self.tmp.name, "rb") as fh:
            after = hashlib.sha256(fh.read()).hexdigest()
        self.assertEqual(before, after)
        self.assertFalse(os.path.exists(self.tmp.name + "-wal"))
        self.assertFalse(os.path.exists(self.tmp.name + "-journal"))

    def test_dedupe_and_fixtures_join(self):
        # Same match in both the corpus and the daily boards loads once.
        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        tmp.close()
        try:
            ext = [_ext("m1", "football-data", "E0", "15/08/2026",
                        "Arsenal", "Chelsea", 2, 0)]
            fix = [("sr:match:1", "2026-08-15", "Arsenal", "Chelsea",
                    "Premier League", None, "2026-08-15 16:30:00+01:00",
                    "bookie_ng", 0, 0, "main", 0, None, None)]
            res = [("sr:match:1", "2026-08-15", None, None, None, 2, 0,
                    None, None, "resolved", None, None, None)]
            build_db(tmp.name, ext_rows=ext, fix_rows=fix, res_rows=res)
            lk = HistoryLookup(tmp.name)
            stats = lk.load_corpus()
            self.assertEqual(stats["rows_loaded"], 1)
            self.assertEqual(stats["rows_deduped"], 1)
        finally:
            os.unlink(tmp.name)


if __name__ == "__main__":
    unittest.main()
