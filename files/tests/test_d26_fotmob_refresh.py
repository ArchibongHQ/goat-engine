#!/usr/bin/env python3
"""Regression tests for the D-26 FotMob live xG refresh
(files/fotmob_xg_refresh.py).

No live calls: the fetcher CLI and the search discovery are stubbed;
fixtures, manifest, rows and the team-URL map are synthetic temp
files. The refresh appends FotMob rows to the SAME rows file the
22:00 prep wrote and updates the SAME prep manifest — never a
parallel xG path.

Run (from files/):  python3 tests/test_d26_fotmob_refresh.py
or:  python3 -m unittest tests.test_d26_fotmob_refresh
"""
import json
import os
import sys
import tempfile
import unittest
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import xg_fetcher as xf
import fotmob_xg_refresh as fxr

RUN_DATE = "2026-12-10"


def _fixtures():
    return [
        {"eventId": "sr:match:1", "home": "Arsenal", "away": "Chelsea",
         "league": "Premier League"},
        {"eventId": "sr:match:2", "home": "Liverpool", "away": "Everton",
         "league": "Premier League"},
        {"eventId": "sr:match:3", "home": "Vipers SC",
         "away": "Kampala Capital City Authority FC",
         "league": "Uganda Premier League"},
    ]


def _prep_manifest():
    return {
        "date": RUN_DATE, "run_date": RUN_DATE, "status": "ok",
        "sources": ["footystats"], "recent_n": 5,
        "teams_requested": 4, "teams_with_rows": 2, "rows": 10,
        "stopped_early": None,
    }


def _rows_doc():
    # FootyStats rows for Arsenal + Chelsea only (the prep's coverage).
    rows = []
    for team in ("Arsenal", "Chelsea"):
        for i in range(5):
            rows.append({
                "source": "footystats", "team": team,
                "home": "Arsenal", "away": "Chelsea",
                "home_xg": 1.6, "away_xg": 1.1,
                "fixture_date": "2026-12-0%d" % (i + 1),
                "fetched_at": "2026-12-09T23:10:00+00:00",
                "url": "https://footystats.org/matches/x/%d" % i,
            })
    return {
        "mode": "teams", "sources": ["footystats"], "recent_n": 5,
        "run_date": RUN_DATE, "rows": rows, "merged": [], "dropped": [],
        "credit_before": {"remainingCredits": 719},
        "credit_after": {"remainingCredits": 441},
    }


def _fake_search(result_by_team):
    def search(query, objective=None, limit=5):
        for team, url in result_by_team.items():
            if team in query:
                return {"results": [{"url": url, "title": team}]}
        return {"results": []}
    return search


def _fake_cli_chunk(rows_per_team=2, returncode=0, output=None):
    """Stub xp._run_cli_chunk: read the chunk teams file, write a
    synthetic CLI output file, return (code, stdout, stderr, output).
    With output=None and returncode=2 the chunk is refused (no file).
    """
    def run_chunk(cli_path, teams_file, n, sources, out_path, cache_dir,
                  budget):
        if returncode == 2 and output is None:
            return 2, "", "over budget", None
        with open(teams_file) as f:
            teams = json.load(f)
        rows = []
        for t in teams:
            name = t["name"]
            for i in range(rows_per_team):
                rows.append({
                    "source": "fotmob", "team": name,
                    "home": name, "away": "Opponent %d" % i,
                    "home_xg": 1.5, "away_xg": 1.0,
                    "fixture_date": "2026-12-09",
                    "fetched_at": "2026-12-10T00:30:00+00:00",
                    "url": "https://www.fotmob.com/matches/%s/%d"
                           % (name.replace(" ", "-").lower(), i),
                })
        out = {
            "rows": rows, "merged": [], "dropped": [],
            "credit_before": {"remainingCredits": 441},
            "credit_after": {"remainingCredits": 429},
            "stopped_early": None,
        }
        with open(out_path, "w") as f:
            json.dump(out, f)
        return returncode, "", "", out
    return run_chunk


class TestSelectUncovered(unittest.TestCase):
    def test_covered_teams_are_skipped_and_cap_applies(self):
        covered = {xf.norm_name("Arsenal"), xf.norm_name("Chelsea")}
        selected, covered_count = fxr.select_uncovered_teams(
            _fixtures(), covered, max_teams=10)
        self.assertEqual(selected, ["Liverpool", "Everton", "Vipers SC",
                                    "Kampala Capital City Authority FC"])
        self.assertEqual(covered_count, 2)
        selected, _ = fxr.select_uncovered_teams(
            _fixtures(), covered, max_teams=2)
        self.assertEqual(selected, ["Liverpool", "Everton"])

    def test_first_seen_order_and_dedup(self):
        fixtures = [
            {"home": "Arsenal", "away": "Chelsea"},
            {"home": "Chelsea", "away": "Arsenal"},
            {"home": "Liverpool", "away": "Arsenal"},
        ]
        selected, _ = fxr.select_uncovered_teams(fixtures, set())
        self.assertEqual(selected, ["Arsenal", "Chelsea", "Liverpool"])


class TestDiscoverFotmobUrl(unittest.TestCase):
    def test_finds_fotmob_teams_url_and_nothing_else(self):
        result = {"results": [
            {"url": "https://www.fotmob.com/teams/9825/arsenal",
             "title": "Arsenal"}]}
        self.assertEqual(
            fxr.extract_fotmob_team_url(result),
            "https://www.fotmob.com/teams/9825/arsenal")

    def test_returns_none_when_no_team_url(self):
        self.assertIsNone(fxr.extract_fotmob_team_url(
            {"results": [{"url": "https://www.fotmob.com/matches/x",
                          "title": "a match"}]}))
        self.assertIsNone(fxr.extract_fotmob_team_url({}))

    def test_discovery_never_guesses(self):
        url = fxr.discover_fotmob_team_url(
            "Nowhere Rovers", search_fn=_fake_search({}))
        self.assertIsNone(url)

    def test_finds_team_id_inside_league_stats_url(self):
        # The 10 Dec 2026 probe root cause: search results surface
        # /team/<id>/ inside league-stats URLs, with no /teams/ URL.
        result = {"results": [
            {"url": "https://www.fotmob.com/leagues/47/stats/season/"
                    "36781/players/total_high_claim/team/9825/"
                    "arsenal-loanplayers-players",
             "title": "Arsenal"}]}
        self.assertEqual(
            fxr.extract_fotmob_team_url(result),
            "https://www.fotmob.com/teams/9825")

    def test_teams_url_preferred_over_team_id_fragment(self):
        result = {"results": [
            {"url": "https://www.fotmob.com/leagues/47/stats/season/1/"
                    "players/x/team/9825/arsenal-players",
             "title": "stats"},
            {"url": "https://www.fotmob.com/teams/9825/arsenal",
             "title": "Arsenal"}]}
        self.assertEqual(
            fxr.extract_fotmob_team_url(result),
            "https://www.fotmob.com/teams/9825/arsenal")

    def test_extract_team_ids_distinct_first_seen_order(self):
        result = {"results": [
            {"url": "https://www.fotmob.com/teams/9825/arsenal"},
            {"url": "https://www.fotmob.com/leagues/47/stats/season/1/"
                    "players/x/team/8456/manchester-city-players"},
            {"url": "https://www.fotmob.com/teams/9825/arsenal"}]}
        self.assertEqual(fxr.extract_fotmob_team_ids(result),
                         ["9825", "8456"])

    def test_verify_accepts_matching_slug(self):
        opener = _fake_opener_308("/teams/9825/overview/arsenal")
        self.assertEqual(
            fxr.verify_fotmob_team_id("9825", "Arsenal", opener=opener),
            (9825, "arsenal"))

    def test_verify_rejects_wrong_slug(self):
        opener = _fake_opener_308("/teams/9825/overview/arsenal")
        self.assertIsNone(
            fxr.verify_fotmob_team_id("9825", "Chelsea", opener=opener))

    def test_verify_rejects_200_no_redirect(self):
        class Opener:  # 200: a bogus id serves the shell, no redirect
            def open(self, req, timeout=None):
                return None

        self.assertIsNone(
            fxr.verify_fotmob_team_id("9825", "Arsenal", opener=Opener()))

    def test_team_slug_from_308_redirect(self):
        opener = _fake_opener_308("/teams/8564/overview/milan")
        self.assertEqual(fxr.fotmob_team_slug("8564", opener=opener),
                         "milan")
        # The redirect names a different id than the one requested.
        self.assertIsNone(fxr.fotmob_team_slug("99999999", opener=opener))

    def test_discovery_returns_nothing_when_verification_fails(self):
        search = _fake_search({
            "Everton": "https://www.fotmob.com/teams/8667/everton"})
        url = fxr.discover_fotmob_team_url(
            "Everton", search_fn=search,
            verify_fn=lambda team_id, team_name: None)
        self.assertIsNone(url)

    def test_discovery_returns_verified_url(self):
        search = _fake_search({
            "Everton": "https://www.fotmob.com/teams/8667/everton"})
        url = fxr.discover_fotmob_team_url(
            "Everton", search_fn=search,
            verify_fn=lambda team_id, team_name: (int(team_id), "everton"))
        self.assertEqual(url, "https://www.fotmob.com/teams/8667/everton")


def _fake_opener_308(location):
    """An opener whose open() raises the 308 a real FotMob team id
    answers with, redirecting to ``location``."""
    class Opener:
        def open(self, req, timeout=None):
            raise urllib.error.HTTPError(
                req.full_url, 308, "Permanent Redirect",
                {"Location": location}, None)

    return Opener()


class TestMergeRows(unittest.TestCase):
    def test_appends_new_and_skips_duplicates(self):
        existing = [{"source": "footystats", "team": "Arsenal",
                     "url": "https://example.com/1"}]
        new = [
            {"source": "footystats", "team": "Arsenal",
             "url": "https://example.com/1"},  # exact duplicate: skipped
            {"source": "fotmob", "team": "Arsenal",
             "url": "https://example.com/1"},  # other source: kept
            {"source": "footystats", "team": "Chelsea",
             "url": "https://example.com/1"},  # same match, other team: kept
            {"source": "fotmob", "team": "Liverpool",
             "url": "https://example.com/2"},
        ]
        merged, added = fxr.merge_rows(existing, new)
        self.assertEqual(added, 3)
        self.assertEqual(len(merged), 4)
        self.assertEqual(existing, [existing[0]])  # input untouched


class TestRefreshRun(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run_dir = self.tmp.name
        self.map_path = os.path.join(self.run_dir, "xg_team_urls.json")
        self.cache_dir = os.path.join(self.run_dir, "cache")
        os.makedirs(self.cache_dir, exist_ok=True)
        with open(os.path.join(self.run_dir, "fixtures.json"), "w") as f:
            json.dump(_fixtures(), f)
        with open(os.path.join(self.run_dir,
                               "xg_prep_%s.json" % RUN_DATE), "w") as f:
            json.dump(_prep_manifest(), f)
        with open(os.path.join(self.run_dir,
                               "xg_rows_%s.json" % RUN_DATE), "w") as f:
            json.dump(_rows_doc(), f)
        # The map knows Liverpool's FotMob URL; Everton must be
        # discovered; Vipers SC cannot be discovered.
        with open(self.map_path, "w") as f:
            json.dump({"teams": {
                xf.norm_name("Liverpool"): {
                    "fotmob_team_url":
                        "https://www.fotmob.com/teams/8650/liverpool",
                    "fotmob_discovered": "2026-12-09",
                    "fotmob_via": "search"},
            }}, f)

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self, search_fn=None, cli=None):
        import xg_prep as xp
        old_chunk = xp._run_cli_chunk
        xp._run_cli_chunk = cli or _fake_cli_chunk()
        try:
            return fxr.run(
                self.run_dir, RUN_DATE, team_urls_path=self.map_path,
                cache_dir=self.cache_dir, search_fn=search_fn,
                verify_fn=lambda team_id, team_name: (int(team_id), "x"))
        finally:
            xp._run_cli_chunk = old_chunk

    def _load(self, name):
        with open(os.path.join(self.run_dir, name)) as f:
            return json.load(f)

    def test_refresh_appends_fotmob_rows_and_updates_manifest(self):
        search = _fake_search({
            "Everton": "https://www.fotmob.com/teams/8667/everton"})
        code, heartbeat = self._run(search_fn=search)
        self.assertEqual(code, 0)
        self.assertEqual(heartbeat["status"], "ok")
        self.assertEqual(heartbeat["rows_added"], 4)  # 2 teams x 2 rows
        rows_doc = self._load("xg_rows_%s.json" % RUN_DATE)
        self.assertEqual(len(rows_doc["rows"]), 10 + 4)
        self.assertIn("fotmob", rows_doc["sources"])
        self.assertEqual(
            {r["source"] for r in rows_doc["rows"]},
            {"footystats", "fotmob"})
        # The manifest is updated — counts and the refresh block only.
        manifest = self._load("xg_prep_%s.json" % RUN_DATE)
        self.assertEqual(manifest["status"], "ok")
        self.assertIsNone(manifest["stopped_early"])
        self.assertIn("fotmob", manifest["sources"])
        self.assertEqual(manifest["rows"], 14)
        self.assertEqual(manifest["teams_with_rows"], 4)
        self.assertIn("fotmob_refresh", manifest)
        self.assertIsNone(manifest["fotmob_refresh"]["stopped_early"])
        # The discovered URL persists in the durable map.
        url_map = self._load("xg_team_urls.json")["teams"]
        self.assertEqual(
            url_map[xf.norm_name("Everton")]["fotmob_team_url"],
            "https://www.fotmob.com/teams/8667/everton")
        self.assertNotIn(xf.norm_name("Vipers SC"), url_map)
        # The heartbeat file exists on disk.
        self.assertEqual(
            self._load("fotmob_xg_refresh_%s.json" % RUN_DATE)["status"],
            "ok")

    def test_refresh_never_poisons_the_manifest_on_stopped_early(self):
        # A CLI chunk that stops early records stopped_early ONLY in
        # the refresh block — the join's freshness gate must never
        # see it on the manifest top level.
        def chunk_with_stop(*args, **kwargs):
            code, out, err, output = _fake_cli_chunk()(*args, **kwargs)
            output["stopped_early"] = "402 OutOfCredits"
            with open(args[4], "w") as f:
                json.dump(output, f)
            return code, out, err, output

        search = _fake_search({
            "Everton": "https://www.fotmob.com/teams/8667/everton"})
        code, _ = self._run(search_fn=search, cli=chunk_with_stop)
        self.assertEqual(code, 0)
        manifest = self._load("xg_prep_%s.json" % RUN_DATE)
        self.assertIsNone(manifest["stopped_early"])
        self.assertEqual(manifest["fotmob_refresh"]["stopped_early"],
                         "402 OutOfCredits")

    def test_refused_refresh_leaves_prep_files_untouched(self):
        search = _fake_search({
            "Everton": "https://www.fotmob.com/teams/8667/everton"})
        code, heartbeat = self._run(
            search_fn=search,
            cli=_fake_cli_chunk(returncode=2, output=None))
        self.assertEqual(code, 2)
        self.assertEqual(heartbeat["status"], "refused")
        rows_doc = self._load("xg_rows_%s.json" % RUN_DATE)
        self.assertEqual(len(rows_doc["rows"]), 10)
        self.assertNotIn("fotmob", rows_doc["sources"])
        manifest = self._load("xg_prep_%s.json" % RUN_DATE)
        self.assertNotIn("fotmob_refresh", manifest)
        self.assertEqual(manifest["sources"], ["footystats"])

    def test_missing_manifest_fails_without_touching_rows(self):
        os.remove(os.path.join(self.run_dir,
                               "xg_prep_%s.json" % RUN_DATE))
        code, heartbeat = self._run(search_fn=_fake_search({}))
        self.assertEqual(code, 1)
        self.assertIn("manifest", heartbeat["failure"])
        self.assertEqual(len(self._load("xg_rows_%s.json" % RUN_DATE)["rows"]),
                         10)

    def test_stale_manifest_fails(self):
        manifest = self._load("xg_prep_%s.json" % RUN_DATE)
        manifest["run_date"] = "2026-12-09"
        with open(os.path.join(self.run_dir,
                               "xg_prep_%s.json" % RUN_DATE), "w") as f:
            json.dump(manifest, f)
        code, heartbeat = self._run(search_fn=_fake_search({}))
        self.assertEqual(code, 1)
        self.assertIn("stale", heartbeat["failure"])

    def test_nothing_to_do_is_ok_not_a_failure(self):
        # Every fixture team already has rows: nothing to fetch.
        rows_doc = self._load("xg_rows_%s.json" % RUN_DATE)
        for team in ("Liverpool", "Everton", "Vipers SC",
                     "Kampala Capital City Authority FC"):
            rows_doc["rows"].append({
                "source": "footystats", "team": team,
                "home": team, "away": team, "home_xg": 1.0, "away_xg": 1.0,
                "fixture_date": "2026-12-09",
                "fetched_at": "2026-12-09T23:10:00+00:00",
                "url": "https://example.com/%s" % team,
            })
        with open(os.path.join(self.run_dir,
                               "xg_rows_%s.json" % RUN_DATE), "w") as f:
            json.dump(rows_doc, f)
        code, heartbeat = self._run(search_fn=_fake_search({}))
        self.assertEqual(code, 0)
        self.assertEqual(heartbeat["status"], "ok")
        self.assertEqual(heartbeat["rows_added"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
