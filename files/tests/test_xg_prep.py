#!/usr/bin/env python3
"""Unit tests for the 22:00 xG prep driver (files/xg_prep.py).

No live calls: the fetcher CLI and the search discovery are stubbed;
fixtures and the team-URL map are synthetic temp files.

Run (from files/):  python3 tests/test_xg_prep.py
or:  python3 -m unittest tests.test_xg_prep
"""
import json
import os
import sys
import tempfile
import unittest

# xg_prep.py lives in files/, one level up from this test file.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import xg_prep

RUN_DATE = "2026-12-09"


def fixtures(*rows):
    return [{"eventId": "sr:match:%d" % i, "home": h, "away": a,
             "league": lg, "ko": "2026-12-09T15:00:00Z"}
            for i, (h, a, lg) in enumerate(rows)]


FAKE_ROWS = [{
    "home": "Arsenal", "away": "Opponent 0", "fixture_date": "2026-12-01",
    "score_home": 2, "score_away": 1, "home_xg": 1.8, "away_xg": 0.9,
    "source": "footystats", "url": "https://footystats.org/x",
    "team": "Arsenal", "fetched_at": "2026-12-08T23:10:00+00:00",
}]


class TestSelectTeams(unittest.TestCase):
    def test_top_leagues_only_and_deduped(self):
        fx = fixtures(("Arsenal", "Chelsea", "Premier League"),
                      ("Arsenal", "Fulham", "Premier League"),
                      ("Boca Juniors", "River Plate", "Liga Profesional"))
        selected, skipped = xg_prep.select_teams(fx)
        self.assertEqual(selected, ["Arsenal", "Chelsea", "Fulham"])
        self.assertEqual([s["team"] for s in skipped],
                         ["Boca Juniors", "River Plate"])
        self.assertTrue(all(s["reason"] == "non_top_league"
                            for s in skipped))

    def test_team_cap(self):
        fx = fixtures(*[("Team %02d" % i, "Team %02d" % (i + 1),
                         "Premier League")
                        for i in range(0, 60, 2)])
        selected, skipped = xg_prep.select_teams(fx, max_teams=40)
        self.assertEqual(len(selected), 40)
        self.assertTrue(all(s["reason"] == "over_team_cap" for s in skipped))

    def test_cup_first_team_still_selected(self):
        # F12 review finding: a top-league team whose first fixture is
        # a non-top-league cup tie must still be selected when its
        # league fixture appears later — and must not keep the stale
        # non_top_league skip record.
        fx = fixtures(("Arsenal", "Liverpool", "FA Cup"),
                      ("Arsenal", "Chelsea", "Premier League"))
        selected, skipped = xg_prep.select_teams(fx)
        self.assertIn("Arsenal", selected)
        self.assertNotIn("Arsenal", [s["team"] for s in skipped])
        self.assertEqual([s["team"] for s in skipped], ["Liverpool"])

    def test_empty_fixtures(self):
        selected, skipped = xg_prep.select_teams([])
        self.assertEqual((selected, skipped), ([], []))

    def test_league_override(self):
        fx = fixtures(("Boca Juniors", "River Plate", "Liga Profesional"))
        selected, _ = xg_prep.select_teams(
            fx, leagues=("Liga Profesional",))
        self.assertEqual(selected, ["Boca Juniors", "River Plate"])


class TestClubUrlExtraction(unittest.TestCase):
    def test_finds_club_url_in_nested_result(self):
        result = {"content": [{"type": "text", "text":
                               "see https://footystats.org/clubs/arsenal-18 "
                               "for stats"}]}
        self.assertEqual(
            xg_prep.extract_club_url(result),
            "https://footystats.org/clubs/arsenal-18")

    def test_no_url_returns_none(self):
        self.assertIsNone(xg_prep.extract_club_url({"content": []}))
        self.assertIsNone(xg_prep.extract_club_url(
            {"content": [{"text": "https://example.com/arsenal"}]}))

    def test_h2h_url_is_not_a_club_url(self):
        self.assertIsNone(xg_prep.extract_club_url(
            {"text": "https://footystats.org/england/arsenal-vs-chelsea-"
                     "h2h-stats"}))


class TestPrepRun(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run = os.path.join(self.tmp.name, RUN_DATE)
        os.makedirs(self.run)
        self.map_path = os.path.join(self.tmp.name, "xg_team_urls.json")
        self.cache_dir = os.path.join(self.tmp.name, "cache")
        self._orig_chunk = xg_prep._run_cli_chunk
        self._orig_discover = xg_prep.discover_team_url

    def tearDown(self):
        xg_prep._run_cli_chunk = self._orig_chunk
        xg_prep.discover_team_url = self._orig_discover
        self.tmp.cleanup()

    def _write_fixtures(self, fx):
        with open(os.path.join(self.run, "fixtures.json"), "w") as f:
            json.dump(fx, f)

    def _write_map(self, mapping):
        with open(self.map_path, "w") as f:
            json.dump({"teams": mapping}, f)

    def _stub_cli_ok(self, rows=None):
        def fake(cli_path, teams_file, n, sources, out_path, cache_dir,
                 budget):
            with open(teams_file) as f:
                teams = json.load(f)
            out = {"mode": "teams", "sources": list(sources), "recent_n": n,
                   "credit_before": {"remainingCredits": 900},
                   "credit_after": {"remainingCredits": 890},
                   "stopped_early": None,
                   "rows": rows if rows is not None else FAKE_ROWS,
                   "merged": [], "dropped": []}
            with open(out_path, "w") as f:
                json.dump(out, f)
            return 0, "ok", "", out
        xg_prep._run_cli_chunk = fake

    def test_ok_run_writes_rows_and_manifest(self):
        self._write_fixtures(fixtures(("Arsenal", "Chelsea",
                                       "Premier League")))
        self._write_map({"arsenal": {"footystats_team_url":
                                     "https://footystats.org/clubs/arsenal-18"},
                         "chelsea": {"footystats_team_url":
                                     "https://footystats.org/clubs/chelsea-21"}})
        xg_prep.discover_team_url = lambda name: None  # map covers all
        self._stub_cli_ok()
        code, manifest = xg_prep.run(
            self.run, RUN_DATE, team_urls_path=self.map_path,
            cache_dir=self.cache_dir, discover=False)
        self.assertEqual(code, 0)
        self.assertEqual(manifest["status"], "ok")
        self.assertEqual(manifest["teams_requested"], 2)
        self.assertEqual(manifest["teams_with_rows"], 1)  # stub rows: Arsenal
        rows = json.load(open(os.path.join(
            self.run, f"xg_rows_{RUN_DATE}.json")))
        self.assertEqual(rows["run_date"], RUN_DATE)
        self.assertEqual(len(rows["rows"]), 1)
        self.assertIsNone(rows["stopped_early"])

    def test_discovery_fills_missing_url_and_persists_map(self):
        self._write_fixtures(fixtures(("Arsenal", "Chelsea",
                                       "Premier League")))
        self._write_map({"arsenal": {"footystats_team_url":
                                     "https://footystats.org/clubs/arsenal-18"}})
        xg_prep.discover_team_url = (
            lambda name: "https://footystats.org/clubs/chelsea-21"
            if name == "Chelsea" else None)
        self._stub_cli_ok()
        code, manifest = xg_prep.run(
            self.run, RUN_DATE, team_urls_path=self.map_path,
            cache_dir=self.cache_dir)
        self.assertEqual(code, 0)
        self.assertEqual(manifest["discovered_urls"], ["Chelsea"])
        saved = json.load(open(self.map_path))["teams"]
        self.assertEqual(saved["chelsea"]["footystats_team_url"],
                         "https://footystats.org/clubs/chelsea-21")

    def test_missing_fixtures_fails_without_rows(self):
        code, manifest = xg_prep.run(
            self.run, RUN_DATE, team_urls_path=self.map_path,
            cache_dir=self.cache_dir)
        self.assertEqual(code, 1)
        self.assertEqual(manifest["status"], "failed")
        self.assertFalse(os.path.exists(os.path.join(
            self.run, f"xg_rows_{RUN_DATE}.json")))

    def test_all_chunks_refused_writes_no_rows_file(self):
        self._write_fixtures(fixtures(("Arsenal", "Chelsea",
                                       "Premier League")))
        self._write_map({})
        xg_prep.discover_team_url = lambda name: None

        def refused(cli_path, teams_file, n, sources, out_path, cache_dir,
                    budget):
            return 2, "", "REFUSED: over budget", None
        xg_prep._run_cli_chunk = refused
        code, manifest = xg_prep.run(
            self.run, RUN_DATE, team_urls_path=self.map_path,
            cache_dir=self.cache_dir)
        self.assertEqual(code, 2)
        self.assertEqual(manifest["status"], "refused")
        self.assertFalse(os.path.exists(os.path.join(
            self.run, f"xg_rows_{RUN_DATE}.json")))

    def test_chunking_keeps_each_chunk_inside_budget(self):
        # 40 teams cold at 11 credits each = 440 > 300 budget: must split.
        self.assertEqual(xg_prep._chunk_size(("footystats",), 5, 300), 27)
        self.assertEqual(xg_prep._chunk_size(("footystats", "fotmob"), 5, 300),
                         300 // (11 + 8))


if __name__ == "__main__":
    unittest.main()
