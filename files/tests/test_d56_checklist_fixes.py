#!/usr/bin/env python3
"""Regression tests for D-56 (10 Dec 2026): the 9 Dec checklist FAILs.

Three non-blocking FAILs on the 9 Dec board, each reproduced from the
run folder before the fix:

1. acq-xg-fresh — xg_join_2026-12-09.json status "failed": "manifest
   missing or unparseable: freshness unprovable, refusing to join".
   The 22:00 prep's xg_prep.py run was SIGTERM-killed after ~65 min
   (chunk 0 ate ~50 min with no CLI output) and the manifest is only
   written at the END of run(), so the kill left no manifest and no
   rows file at all. Fix (files/xg_prep.py): the manifest is written
   at start (status "started") and rewritten after every chunk; a
   SIGTERM/SIGINT during the chunk loop records the kill in the
   manifest before exiting; each CLI chunk is bounded by
   CHUNK_TIMEOUT_SECS (1500 s — the whole prep job times out at
   3600 s, so one hung chunk must never eat it) and a timeout is a
   recorded chunk error, not a dead run.

2. st-story-line — "report has 121 story lines but the board has 122
   verdicts". The missing card was sr:match:77507664 (Universitario
   v Alianza Lima, 00:00 kickoff): an early-pass fixture whose story
   verdict lived in the early pass's story_verdicts.json, which the
   main run overwrote before merging it (the merge_early_story_verdicts
   mechanism exists but reads <out>/early_story/story_verdicts.json,
   a path nothing ever writes). Fix (files/story_selector.py main()):
   stash the pre-existing story_verdicts.json before run_board
   overwrites it, then merge its early-only verdicts back in (main
   wins on overlap) via _merge_stashed_early_story.

3. st-story-rules V-N1 — 8 non-senior fixtures on senior slips
   (19 violations; the checklist shows the first 5). D-17's NONSENIOR
   slip routes them correctly, but the validator exempted only a slip
   literally named "non-senior" while the live slip is named
   "NONSENIOR" — so the first board with the slip would have failed
   its own checklist. Fix (files/story_validator.py): the exemption
   matches on any spelling of the name (hyphens/spaces/underscores
   ignored). Verified against the 9 Dec board with live code: 19
   legs moved to NONSENIOR, 0 V-N1 fails, 0 fails total.

Run (from files/):  python3 tests/test_d56_checklist_fixes.py
or:  python3 -m unittest tests.test_d56_checklist_fixes
"""
import copy
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest

# The modules under test live in files/, one level up from this file.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import story_selector as ss
import story_validator as sv
import xg_prep

RUN_DATE = "2026-12-09"


def fixtures(*rows):
    return [{"eventId": "sr:match:%d" % i, "home": h, "away": a,
             "league": lg, "ko": "2026-12-09T15:00:00Z"}
            for i, (h, a, lg) in enumerate(rows)]


FAKE_ROWS = [{
    "home": "Team00", "away": "Opponent 0", "fixture_date": "2026-12-01",
    "score_home": 2, "score_away": 1, "home_xg": 1.8, "away_xg": 0.9,
    "source": "footystats", "url": "https://footystats.org/x",
    "team": "Team00", "fetched_at": "2026-12-08T23:10:00+00:00",
}]


def _story_doc(verdicts, run_date=RUN_DATE):
    return {"generated_at": "2026-12-09T06:00:00+00:00",
            "selector_version": ss.SELECTOR_VERSION, "mode": "live",
            "run_date": run_date, "verdicts": verdicts,
            "summary": ss.summarise_board(verdicts)}


def _early_verdict(eid):
    """A minimal early-pass story verdict (no legs: the benchmark
    skips it, leg_to_pick tolerates it — same shape the merge sees
    for a no-bet early fixture)."""
    return {"eventId": eid, "home": "Universitario de Deportes",
            "away": "Alianza Lima", "league": "Liga 1",
            "kickoff_wat": "2026-12-09 00:00",
            "story": "GOALS", "no_bet": False,
            "selection": {"market": "Both Halves Under X.5",
                          "outcome": "No", "odds": 1.82}}


def _packet_event(i):
    """Minimal event run_board accepts (shape from test_story_live)."""
    return {
        "eventId": "sr:match:1000000%d" % i,
        "home": "Highfield United", "away": "Lowtown Rovers",
        "league": "Premier League", "kickoff_wat": "2026-12-02 20:00",
        "odds": {"markets": [
            {"id": "1", "name": "1X2", "status": 0, "outcomes": {
                "Home": 1.85, "Draw": 3.80, "Away": 4.50}},
            {"id": "18", "name": "Over/Under", "status": 0, "outcomes": {
                "Over 1.5": 1.22, "Under 1.5": 4.20}},
            {"id": "18", "name": "Over/Under", "status": 0, "outcomes": {
                "Over 2.5": 2.00, "Under 2.5": 1.85}},
            {"id": "19", "name": "BTTS", "status": 0, "outcomes": {
                "Yes": 1.90, "No": 1.90}},
            {"id": "20", "name": "Corners - Over/Under", "status": 0,
             "outcomes": {"Over 9.5": 2.10, "Under 9.5": 1.75}},
        ]},
        "stats": {"form": [{"type": "W"}]},
        "external": {"fotmob": {"xg_home": {"xg": 8.0, "xg_conceded": 5.0,
                                             "played": 5},
                                "xg_away": {"xg": 6.0, "xg_conceded": 7.0,
                                            "played": 5}},
                     "elo": {"home": {"elo": 1800, "n": 10},
                             "away": {"elo": 1700, "n": 10}}},
        "statscoverage": {"xg_present": True},
    }


class TestXgPrepManifestAlwaysWritten(unittest.TestCase):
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
        xg_prep._restore_kill_handlers()
        self.tmp.cleanup()

    def _write_fixtures(self, fx):
        with open(os.path.join(self.run, "fixtures.json"), "w") as f:
            json.dump(fx, f)

    def _write_map(self, mapping):
        with open(self.map_path, "w") as f:
            json.dump({"teams": mapping}, f)

    def _manifest(self):
        with open(os.path.join(self.run, f"xg_prep_{RUN_DATE}.json")) as f:
            return json.load(f)

    def _stub_cli_ok(self, rows=None):
        def fake(cli_path, teams_file, n, sources, out_path, cache_dir,
                 budget):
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

    def test_chunk_timeout_is_bounded(self):
        # The whole prep job times out at 3600 s; one chunk must never
        # be allowed to eat it (9 Dec: chunk 0 ate ~50 min, job died).
        self.assertEqual(xg_prep.CHUNK_TIMEOUT_SECS, 1500)
        self.assertLess(xg_prep.CHUNK_TIMEOUT_SECS, 3600)

    def test_manifest_written_before_chunks_run(self):
        # 9 Dec: the kill left NO manifest. The manifest must exist
        # (status "started") before the first chunk runs.
        self._write_fixtures(fixtures(("Team00", "Team01",
                                        "Premier League")))
        self._write_map({"team00": {"footystats_team_url":
                                    "https://footystats.org/clubs/team00-1"},
                         "team01": {"footystats_team_url":
                                    "https://footystats.org/clubs/team01-2"}})
        xg_prep.discover_team_url = lambda name: None

        def slow(cli_path, teams_file, n, sources, out_path, cache_dir,
                 budget):
            time.sleep(2.0)
            out = {"mode": "teams", "sources": list(sources), "recent_n": n,
                   "credit_before": None, "credit_after": None,
                   "stopped_early": None, "rows": FAKE_ROWS,
                   "merged": [], "dropped": []}
            with open(out_path, "w") as f:
                json.dump(out, f)
            return 0, "ok", "", out
        xg_prep._run_cli_chunk = slow
        result = {}

        def target():
            result["ret"] = xg_prep.run(
                self.run, RUN_DATE, team_urls_path=self.map_path,
                cache_dir=self.cache_dir, discover=False)
        t = threading.Thread(target=target)
        t.start()
        try:
            deadline = time.time() + 1.5
            seen = None
            while time.time() < deadline:
                path = os.path.join(self.run, f"xg_prep_{RUN_DATE}.json")
                if os.path.exists(path):
                    seen = json.load(open(path))
                    break
                time.sleep(0.05)
            self.assertIsNotNone(seen, "no manifest mid-run")
            self.assertEqual(seen["status"], "started")
            self.assertEqual(seen["teams_requested"], 2)
        finally:
            t.join(timeout=10)
        self.assertEqual(result["ret"][0], 0)
        self.assertEqual(self._manifest()["status"], "ok")

    def test_hung_chunk_times_out_and_next_chunk_still_runs(self):
        # 40 teams -> chunks of 27 + 13 (300 budget, 11 credits/team).
        # Chunk 0 hangs (TimeoutExpired); chunk 1 still runs, the
        # manifest records the timeout and the run is partial, not dead.
        teams = [("Team%02d" % i, "Team%02d" % (i + 1), "Premier League")
                 for i in range(0, 40, 2)]
        self._write_fixtures(fixtures(*teams))
        mapping = {"team%02d" % i: {"footystats_team_url":
                                    "https://footystats.org/clubs/team%02d-%d"
                                    % (i, i)}
                   for i in range(40)}
        self._write_map(mapping)
        xg_prep.discover_team_url = lambda name: None
        calls = {"n": 0}

        def flaky(cli_path, teams_file, n, sources, out_path, cache_dir,
                  budget):
            calls["n"] += 1
            if calls["n"] == 1:
                raise subprocess.TimeoutExpired(cmd=["xg_fetcher_cli.py"],
                                              timeout=1500)
            out = {"mode": "teams", "sources": list(sources), "recent_n": n,
                   "credit_before": None, "credit_after": None,
                   "stopped_early": None, "rows": FAKE_ROWS,
                   "merged": [], "dropped": []}
            with open(out_path, "w") as f:
                json.dump(out, f)
            return 0, "ok", "", out
        xg_prep._run_cli_chunk = flaky
        code, manifest = xg_prep.run(
            self.run, RUN_DATE, team_urls_path=self.map_path,
            cache_dir=self.cache_dir, discover=False)
        self.assertEqual(calls["n"], 2)
        self.assertEqual(code, 0)
        self.assertEqual(manifest["status"], "partial")
        self.assertEqual(len(manifest.get("chunk_errors", [])), 1)
        self.assertIn("timed out", manifest["chunk_errors"][0])
        self.assertIn("chunk 0", manifest["chunk_errors"][0])
        rows = json.load(open(os.path.join(
            self.run, f"xg_rows_{RUN_DATE}.json")))
        self.assertEqual(len(rows["rows"]), 1)  # chunk 1's rows landed

    def test_all_chunks_timeout_writes_refused_manifest(self):
        self._write_fixtures(fixtures(("Team00", "Team01",
                                        "Premier League")))
        self._write_map({"team00": {"footystats_team_url":
                                    "https://footystats.org/clubs/team00-1"},
                         "team01": {"footystats_team_url":
                                    "https://footystats.org/clubs/team01-2"}})
        xg_prep.discover_team_url = lambda name: None

        def hung(cli_path, teams_file, n, sources, out_path, cache_dir,
                 budget):
            raise subprocess.TimeoutExpired(cmd=["xg_fetcher_cli.py"],
                                          timeout=1500)
        xg_prep._run_cli_chunk = hung
        code, manifest = xg_prep.run(
            self.run, RUN_DATE, team_urls_path=self.map_path,
            cache_dir=self.cache_dir, discover=False)
        self.assertEqual(code, 2)
        self.assertEqual(manifest["status"], "refused")
        self.assertTrue(os.path.exists(os.path.join(
            self.run, f"xg_prep_{RUN_DATE}.json")))
        self.assertFalse(os.path.exists(os.path.join(
            self.run, f"xg_rows_{RUN_DATE}.json")))

    def test_sigterm_handler_writes_failed_manifest(self):
        # The 9 Dec kill left nothing; the handler must name the kill.
        manifest = {"run_date": RUN_DATE, "status": "started",
                    "teams_requested": 2}
        path = os.path.join(self.run, f"xg_prep_{RUN_DATE}.json")
        xg_prep._install_kill_handlers(path, manifest)
        # Progress is recorded after install (install resets it).
        xg_prep._KILL_STATE.update({"chunks_done": 1, "rows": 5})
        try:
            with self.assertRaises(SystemExit) as ctx:
                xg_prep._handle_kill(signal.SIGTERM, None)
            self.assertEqual(ctx.exception.code, 1)
        finally:
            xg_prep._restore_kill_handlers()
        saved = json.load(open(path))
        self.assertEqual(saved["status"], "failed")
        self.assertIn("SIGTERM", saved["failure"])
        self.assertIn("1 chunk", saved["failure"])



def _write_ready_gate(out_dir):
    """Zero-fixture named empty-pack provenance gate record."""
    provenance = {
        "basis": "empty_pack_provenance_zero_acquired_fixtures",
        "proven_empty": True, "board_date": "2026-12-02",
        "generation_id": "gen1", "fixture_count": 0,
        "total_queries": 0, "task_count": 0}
    census = {
        "board_date": "2026-12-02", "generation_id": "gen1",
        "queried": 0, "consumed": 0, "unavailable": 0,
        "expired": 0, "pending": 0, "stop_reason": None,
        "structured_present": [],
        "acquired_fixture_count": 0,
        "acquired_fixture_coverage": dict(provenance),
        "empty_pack_provenance": dict(provenance)}
    with open(os.path.join(
            out_dir, "aimode_enrichment_census.json"), "w") as h:
        json.dump(census, h)
    with open(os.path.join(out_dir, "aimode_owner_job.json"),
              "w") as h:
        json.dump({"board_date": "2026-12-02",
                   "generation_id": "gen1", "tasks": []}, h)
    with open(os.path.join(out_dir, "aimode_owner_answers.json"),
              "w") as h:
        json.dump({}, h)


class TestStoryStashMerge(unittest.TestCase):
    def test_stash_merges_early_only_verdicts(self):
        with tempfile.TemporaryDirectory() as d:
            _write_ready_gate(d)
            events = [_packet_event(1), _packet_event(2), _packet_event(3)]
            ss.run_board(events, fd_by_id={}, last5_by_id={},
                         enrichment_by_id={}, out_dir=d,
                         run_date="2026-12-02", mode="live")
            main_doc = json.load(open(os.path.join(d, "story_verdicts.json")))
            self.assertEqual(len(main_doc["verdicts"]), 3)
            stash_doc = _story_doc(
                [copy.deepcopy(main_doc["verdicts"][0]),
                 _early_verdict("sr:match:77507664")],
                run_date="2026-12-02")
            stash_path = os.path.join(d, "stash.json")
            with open(stash_path, "w") as f:
                json.dump(stash_doc, f)
            report = ss._merge_stashed_early_story(d, "2026-12-02",
                                                   stash_path)
            self.assertTrue(report["merged"])
            self.assertEqual(report["n_added"], 1)
            self.assertEqual(report["added_ids"], ["sr:match:77507664"])
            merged = json.load(open(os.path.join(d, "story_verdicts.json")))
            self.assertEqual(len(merged["verdicts"]), 4)
            ids = {v["eventId"] for v in merged["verdicts"]}
            self.assertIn("sr:match:77507664", ids)
            # Main wins on overlap: the shared verdict is unchanged.
            self.assertEqual(
                [v for v in merged["verdicts"]
                 if v["eventId"] == "sr:match:10000001"][0],
                main_doc["verdicts"][0])

    def test_no_stash_is_noop(self):
        with tempfile.TemporaryDirectory() as d:
            _write_ready_gate(d)
            events = [_packet_event(1)]
            ss.run_board(events, fd_by_id={}, last5_by_id={},
                         enrichment_by_id={}, out_dir=d,
                         run_date="2026-12-02", mode="live")
            before = open(os.path.join(d, "story_verdicts.json")).read()
            self.assertIsNone(ss._merge_stashed_early_story(
                d, "2026-12-02", os.path.join(d, "no-such-file.json")))
            self.assertEqual(
                open(os.path.join(d, "story_verdicts.json")).read(), before)

    def test_stale_run_date_stash_not_merged(self):
        with tempfile.TemporaryDirectory() as d:
            _write_ready_gate(d)
            events = [_packet_event(1)]
            ss.run_board(events, fd_by_id={}, last5_by_id={},
                         enrichment_by_id={}, out_dir=d,
                         run_date="2026-12-02", mode="live")
            stash_doc = _story_doc([_early_verdict("sr:match:77507664")],
                                   run_date="2026-12-01")
            stash_path = os.path.join(d, "stash.json")
            with open(stash_path, "w") as f:
                json.dump(stash_doc, f)
            report = ss._merge_stashed_early_story(d, "2026-12-02",
                                                   stash_path)
            self.assertFalse(report["merged"])
            self.assertIn("run_date", report["reason"])
            merged = json.load(open(os.path.join(d, "story_verdicts.json")))
            self.assertEqual(len(merged["verdicts"]), 1)

    def test_main_preserves_early_verdict(self):
        # End to end: a pre-existing story_verdicts.json (the early
        # pass's output) survives the main run with its early-only
        # verdict intact — the 9 Dec off-by-one, replayed.
        with tempfile.TemporaryDirectory() as d:
            _write_ready_gate(d)
            events_path = os.path.join(d, "events.json")
            with open(events_path, "w") as f:
                json.dump([_packet_event(1), _packet_event(2)], f)
            early_doc = _story_doc(
                [_early_verdict("sr:match:77507664")],
                run_date="2026-12-02")
            with open(os.path.join(d, "story_verdicts.json"), "w") as f:
                json.dump(early_doc, f)
            code = ss.main([events_path, "--out", d, "--date", "2026-12-02",
                            "--live"])
            self.assertEqual(code, 0)
            merged = json.load(open(os.path.join(d, "story_verdicts.json")))
            ids = {v["eventId"] for v in merged["verdicts"]}
            self.assertIn("sr:match:77507664", ids)
            self.assertEqual(len(merged["verdicts"]), 3)


class TestValidatorNonseniorExemption(unittest.TestCase):
    def _verdict(self, eid="sr:match:1"):
        return {"eventId": eid, "routing": {"senior_eligible": False},
                "selection": {"market": "Over/Under 1.5", "odds": 1.30,
                              "final_p": 0.75},
                "thin_data": False, "data_100": 80}

    def test_nonsenior_name_variants_exempt(self):
        # D-17 ships the slip as "NONSENIOR"; the routing calls it
        # "Non-senior". Every spelling must be exempt from V-N1.
        for name in ("NONSENIOR", "Non-senior", "non-senior",
                     "nonsenior", "Non Senior"):
            fails, _ = sv.check_story_rules(
                [self._verdict()],
                slips={name: [{"eventId": "sr:match:1"}]})
            self.assertEqual([f for f in fails if f.startswith("V-N1")],
                             [], name)

    def test_senior_slip_still_fails(self):
        fails, _ = sv.check_story_rules(
            [self._verdict()],
            slips={"100 odds": [{"eventId": "sr:match:1"}]})
        self.assertTrue(any(f.startswith("V-N1") for f in fails))


if __name__ == "__main__":
    unittest.main()
