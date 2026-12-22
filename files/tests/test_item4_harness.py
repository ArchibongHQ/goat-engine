#!/usr/bin/env python3
"""Tests for backtest_harness.py and football_data_loader.py
(ORACLE import item 4, harness + wiring halves).

Standalone: python3 tests/test_item4_harness.py  (stdlib unittest only).
Synthetic results files are clearly labelled SYNTHETIC.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from ci_skip import load_json_file, requires_fixture

HERE = os.path.dirname(os.path.abspath(__file__))
ITEM4 = os.path.dirname(HERE)
RUN_1DEC = "/home/hatch/workspace/daily-runs/2026-12-01"
FD_DIR = os.path.join(RUN_1DEC, "football_data")

sys.path.insert(0, ITEM4)

from backtest_harness import replay_snapshot, football_data_method_validation
from football_data_loader import (
    build_packet_block, compute_team_both_halves, load_football_data,
    write_football_data_json, attach_to_events,
)


# Class-level guard: setUp copies the 1 Dec run files, and unittest
# runs setUp before any method-level guard wrapper, so a method guard
# errors in setUp on machines without the run folder (CI) instead of
# skipping. Every test in this class needs the fixture.
@requires_fixture("runs_2026_12_01")
class TestReplaySnapshot(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="goat_item4_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        # Symlink, never copy: events.json is ~169MB and /tmp is a
        # 512M tmpfs -- copying it per test (x4 tests, x parallel
        # agents) fills /tmp even though tearDown cleans up, and a
        # killed run leaks it outright (14 Dec 2026). replay_snapshot
        # only reads these two files; tests write results elsewhere
        # in self.tmp. Fall back to copy where symlinks are refused.
        for name in ("events.json", "verdicts_v6_corrected.json"):
            src = os.path.join(RUN_1DEC, name)
            dst = os.path.join(self.tmp, name)
            try:
                os.symlink(src, dst)
            except OSError:
                shutil.copy(src, dst)
        self.verdicts = json.load(open(
            os.path.join(self.tmp, "verdicts_v6_corrected.json")))
        self.selections = [v for v in self.verdicts
                           if v.get("verdict") == "SELECTION"]

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_unscored_replay_reproduces_ranking_no_roi(self):
        # One-day archive, no results file: ranking only, no ROI claimed.
        out = replay_snapshot(self.tmp)
        self.assertFalse(out["scored"])
        self.assertEqual(out["events"], 180)
        self.assertEqual(out["selections"], len(self.selections))
        self.assertEqual(len(out["top_40"]), 40)
        self.assertEqual(len(out["top_10"]), 10)
        self.assertNotIn("overall", out)
        self.assertIn("ONE-DAY ARCHIVE", out["archive_limit"])
        # top 40 by combined score, one leg per match, descending
        scores = [v["combined_score"] for v in self.selections]
        ranked = sorted(self.selections, key=lambda v: v["combined_score"],
                        reverse=True)
        self.assertEqual(out["top_40"][0], ranked[0]["eventId"])
        self.assertEqual(out["top_40"][-1], ranked[39]["eventId"])

    def test_scored_replay_reproduces_known_totals(self):
        # SYNTHETIC results: every selection WINS at its own odds.
        # Known totals: hit rate 1.0; ROI = mean(odds) - 1.
        rows = [{"eventId": v["eventId"], "outcome": "W",
                 "returned": v["odds"]} for v in self.selections]
        rp = os.path.join(self.tmp, "results_synthetic.json")
        with open(rp, "w") as f:
            json.dump(rows, f)
        out = replay_snapshot(self.tmp, results_path=rp)
        self.assertTrue(out["scored"])
        self.assertEqual(out["scored_rows"], len(self.selections))
        self.assertEqual(out["overall"]["hit_rate"], 1.0)
        expected_roi = sum(v["odds"] for v in self.selections) / len(self.selections) - 1.0
        self.assertAlmostEqual(out["overall"]["roi"], round(expected_roi, 4))
        self.assertEqual(out["results_unmatched"], 0)
        # band totals sum back to the overall
        band_n = sum(b["n"] for b in out["by_odds_band"].values())
        self.assertEqual(band_n, len(self.selections))

    def test_scored_replay_mixed_outcomes_and_pushes(self):
        rows = []
        for i, v in enumerate(self.selections):
            if i < 10:
                rows.append({"eventId": v["eventId"], "outcome": "W",
                             "returned": v["odds"]})
            elif i < 15:
                rows.append({"eventId": v["eventId"], "outcome": "P",
                             "returned": 1.0})
            else:
                rows.append({"eventId": v["eventId"], "outcome": "L",
                             "returned": 0.0})
        rows.append({"eventId": "sr:match:99999999", "outcome": "W",
                     "returned": 2.0})  # unmatched row
        rp = os.path.join(self.tmp, "results_synthetic.json")
        with open(rp, "w") as f:
            json.dump(rows, f)
        out = replay_snapshot(self.tmp, results_path=rp)
        self.assertEqual(out["overall"]["wins"], 10)
        self.assertEqual(out["overall"]["pushes"], 5)
        self.assertEqual(out["overall"]["n"], len(self.selections))
        self.assertEqual(out["results_unmatched"], 1)
        expected_roi = (sum(v["odds"] for v in self.selections[:10]) + 5 * 1.0
                        - len(self.selections)) / len(self.selections)
        self.assertAlmostEqual(out["overall"]["roi"], round(expected_roi, 4))

    def test_sharp_close_optional_passthrough(self):
        # SYNTHETIC results + an optional sharp-closing map: scored rows
        # carry it, the totals are unchanged, and without it sharp_rows=0.
        rows = [{"eventId": v["eventId"], "outcome": "W",
                 "returned": v["odds"]} for v in self.selections]
        rp = os.path.join(self.tmp, "results_synthetic.json")
        with open(rp, "w") as f:
            json.dump(rows, f)
        first = self.selections[0]["eventId"]
        sharp = {first: {"home": 1.9, "draw": 3.6, "away": 4.2}}
        out = replay_snapshot(self.tmp, results_path=rp, sharp_close=sharp)
        self.assertEqual(out["sharp_rows"], 1)
        self.assertEqual(out["overall"]["hit_rate"], 1.0)  # unchanged
        out_plain = replay_snapshot(self.tmp, results_path=rp)
        self.assertEqual(out_plain["sharp_rows"], 0)
        self.assertEqual(out_plain["overall"], out["overall"])


class TestFootballDataAdapter(unittest.TestCase):
    @requires_fixture("runs_2026_12_01")
    def test_adapter_runs_on_real_corpus_one_season(self):
        # Real parsed.json / raw CSVs, one season (2526) to keep the test
        # fast. Must return bands without crashing and label the corpus.
        out = football_data_method_validation(FD_DIR, seasons=("2526",))
        self.assertEqual(out["status"], "ok")
        self.assertIn("METHOD VALIDATION ONLY", out["label"])
        self.assertIn("NEVER validates GOAT AI's actual prices", out["label"])
        self.assertGreater(out["matches"], 5000)
        self.assertIn("fixture_pick", out)
        self.assertIn("roi_avg", out["fixture_pick"])
        self.assertTrue(out["calibration_bands"])  # bands present
        band = out["calibration_bands"].get("50-60%") or next(iter(out["calibration_bands"].values()))
        self.assertIn("mean_estimated", band)
        self.assertIn("actual_rate", band)
        self.assertIn("gap_pts", band)
        self.assertIn("roi_avg_closing", out["de_vig_comparison"])
        self.assertIn("roi_b365_closing", out["de_vig_comparison"])

    def test_adapter_missing_dir_is_not_available(self):
        out = football_data_method_validation("/tmp/does-not-exist-fd")
        self.assertEqual(out["status"], "not_available")
        self.assertIn("METHOD VALIDATION ONLY", out["label"])


class TestFootballDataLoader(unittest.TestCase):
    def test_missing_refresh_is_not_available_run_continues(self):
        tmp = tempfile.mkdtemp(prefix="goat_item4_loader_")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        try:
            # Pin a missing refresh script: since 14 Dec 2026 the
            # loader otherwise runs the live-synced
            # football_data_refresh.py beside it, so an empty
            # run-folder football_data/ is no longer "missing".
            result = load_football_data(
                "2026-12-01", tmp,
                fd_dir=os.path.join(tmp, "football_data"),
                refresh_py=os.path.join(tmp, "football_data", "refresh.py"))
            self.assertEqual(result["status"], "not_available")
            self.assertEqual(result["blocks"], {})
            self.assertIn("refresh script not found", result["reason"])
            # the run continues: writing the not_available payload works
            path = write_football_data_json(tmp, result)
            self.assertTrue(path and os.path.exists(path))
            payload = json.load(open(path))
            self.assertEqual(payload["status"], "not_available")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_refresh_failure_is_not_available(self):
        # A refresh.py that exits non-zero must not raise.
        tmp = tempfile.mkdtemp(prefix="goat_item4_loader_")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        try:
            fd = os.path.join(tmp, "football_data")
            os.makedirs(fd)
            with open(os.path.join(fd, "refresh.py"), "w") as f:
                f.write("import sys; sys.exit(3)\n")
            result = load_football_data(
                "2026-12-01", tmp, fd_dir=fd,
                refresh_py=os.path.join(fd, "refresh.py"))
            self.assertEqual(result["status"], "not_available")
            self.assertIn("exited 3", result["reason"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    @requires_fixture("runs_2026_12_01")
    def test_loader_reads_real_1dec_outputs(self):
        # Point the loader at the real 1 Dec module WITHOUT re-running
        # refresh (no download): simulate a completed refresh by
        # calling run_refresh with a stub refresh.py that just exits 0
        # — the loader then reads the real dryrun/coverage files.
        tmp = tempfile.mkdtemp(prefix="goat_item4_loader_")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        try:
            fd = os.path.join(tmp, "football_data")
            os.makedirs(fd)
            with open(os.path.join(fd, "refresh.py"), "w") as f:
                f.write("import sys; sys.exit(0)\n")
            shutil.copy(os.path.join(FD_DIR, "dryrun_2026-12-01.json"),
                        os.path.join(fd, "dryrun_2026-12-01.json"))
            shutil.copy(os.path.join(FD_DIR, "coverage.json"),
                        os.path.join(fd, "coverage.json"))
            shutil.copy(os.path.join(FD_DIR, "derived.json"),
                        os.path.join(fd, "derived.json"))
            # Test-change-reason: the archived 1 December run folder
            # keeps parsed.json gzipped in place. The loader reads
            # the plain file in its own folder, so the fixture
            # writes the archived bytes out plainly in the scratch
            # copy and the loader assertions are unchanged.
            with open(os.path.join(fd, "parsed.json"), "w") as fh:
                json.dump(load_json_file(
                    os.path.join(FD_DIR, "parsed.json")), fh)
            result = load_football_data(
                "2026-12-01", tmp, fd_dir=fd,
                refresh_py=os.path.join(fd, "refresh.py"))
            self.assertEqual(result["status"], "ok", result)
            self.assertEqual(len(result["blocks"]), 180)
            self.assertEqual(result["coverage"]["covered"], 26)
            self.assertAlmostEqual(result["coverage"]["coverage_pct"], 14.4444, places=3)
            covered = [b for b in result["blocks"].values() if b.get("covered")]
            self.assertEqual(len(covered), 26)
            self.assertIn("sr:match:72341442", result["blocks"])
            self.assertTrue(result["blocks"]["sr:match:72341442"]["covered"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


@requires_fixture("runs_2026_12_01")
class TestPacketBlockFourUses(unittest.TestCase):
    """The canonical packet block carries all four uses (Use 1-4)."""

    @classmethod
    def setUpClass(cls):
        dry = json.load(open(os.path.join(FD_DIR, "dryrun_2026-12-01.json")))
        cls.derived = json.load(open(os.path.join(FD_DIR, "derived.json")))
        cls.parsed = load_json_file(os.path.join(FD_DIR, "parsed.json"))
        cls.covered_raw = [b for b in dry["blocks"] if b.get("covered")][0]
        cls.uncovered_raw = [b for b in dry["blocks"]
                             if not b.get("covered")][0]
        cls.block = build_packet_block(cls.covered_raw, derived=cls.derived,
                                       parsed=cls.parsed, run_date="2026-12-01")

    def test_use1_real_base_rates(self):
        br = self.block["base_rates"]
        self.assertEqual(br["matches"], 191)  # E2 season-to-date matches
        self.assertAlmostEqual(br["home_win_pct"], 0.3979, places=3)
        self.assertAlmostEqual(br["draw_pct"], 0.2984, places=3)
        self.assertAlmostEqual(br["away_win_pct"], 0.3037, places=3)
        self.assertAlmostEqual(br["avg_goals_per_match"], 2.7958, places=3)
        self.assertAlmostEqual(br["avg_fouls_per_match"], 24.1832, places=3)
        self.assertIsNotNone(br["avg_home_xg"])

    def test_use2_measured_both_halves_league_and_per_team(self):
        bh = self.block["measured_both_halves"]
        self.assertAlmostEqual(bh["league_under_1_5_pct"], 0.3717, places=3)
        self.assertEqual(bh["matches_basis"], 191)
        self.assertIn("HTHG/HTAG", bh["measured_from"])
        home = bh["home_team"]
        away = bh["away_team"]
        self.assertIsNotNone(home)
        self.assertIsNotNone(away)
        self.assertGreater(home["matches"], 0)
        self.assertGreater(away["matches"], 0)
        self.assertGreaterEqual(home["under_1_5_pct"], 0.0)
        self.assertLessEqual(home["under_1_5_pct"], 1.0)
        # per-team rate is measured, not the league rate copied over
        self.assertNotEqual(home["under_1_5_pct"],
                            bh["league_under_1_5_pct"])

    def test_use2_team_both_halves_computed_from_parsed_rows(self):
        # Direct check: Notts County in E2, counted from parsed rows.
        got = compute_team_both_halves(self.parsed, "E2", "Notts County")
        self.assertIsNotNone(got)
        self.assertEqual(got["matches"], 14)
        n = hits = 0
        for r in self.parsed["divisions"]["E2"]["rows"]:
            if r["HomeTeam"] != "Notts County" and r["AwayTeam"] != "Notts County":
                continue
            if None in (r["HTHG"], r["HTAG"], r["FTHG"], r["FTAG"]):
                continue
            n += 1
            if r["HTHG"] + r["HTAG"] <= 1 and \
               (r["FTHG"] - r["HTHG"]) + (r["FTAG"] - r["HTAG"]) <= 1:
                hits += 1
        self.assertEqual(got["matches"], n)
        self.assertAlmostEqual(got["under_1_5_pct"], hits / n)
        self.assertIsNone(compute_team_both_halves(
            self.parsed, "E2", "No Such Team FC"))

    def test_use3_shrinkage_targets_include_fouls(self):
        st = self.block["shrinkage_targets"]
        # The raw dry-run block omits fouls + shots-on-target; the
        # loader fills them from derived.json (E2 true league means).
        self.assertAlmostEqual(st["league_avg_fouls_per_match"], 24.1832, places=3)
        self.assertAlmostEqual(st["league_avg_shots_on_target_per_match"],
                               8.6126, places=3)
        self.assertAlmostEqual(st["league_avg_corners_per_match"], 11.0628, places=3)
        self.assertAlmostEqual(st["league_avg_cards_per_match"], 3.8796, places=3)
        self.assertAlmostEqual(st["league_avg_goals_per_match"], 2.7958, places=3)

    def test_use4_xg_where_lacking(self):
        xg = self.block["xg"]
        self.assertIsNotNone(xg["home_season_xg_for"])
        self.assertIsNotNone(xg["away_season_xg_for"])
        self.assertAlmostEqual(xg["league_avg_home_xg"], 1.4778, places=3)
        self.assertEqual(xg["xg_populated"], 191)

    def test_stale_division_flagged_never_fresh(self):
        dry = json.load(open(os.path.join(FD_DIR, "dryrun_2026-12-01.json")))
        stale_raw = [b for b in dry["blocks"]
                     if b.get("covered") and b.get("stale")]
        self.assertTrue(stale_raw, "1 Dec has covered stale fixtures (SC1)")
        block = build_packet_block(stale_raw[0], derived=self.derived,
                                   parsed=self.parsed, run_date="2026-12-01")
        self.assertTrue(block["stale"])
        self.assertIn("stale_warning", block)
        self.assertIn("NOT fresh", block["stale_warning"])
        self.assertGreaterEqual(block["days_old"], 4)

    def test_uncovered_block_never_invents_rates(self):
        block = build_packet_block(self.uncovered_raw, derived=self.derived,
                                   parsed=self.parsed, run_date="2026-12-01")
        self.assertFalse(block["covered"])
        self.assertNotIn("base_rates", block)
        self.assertNotIn("shrinkage_targets", block)
        self.assertNotIn("22 divisions", block.get("reason", ""))
        self.assertIn("21 divisions", block.get("reason", ""))

    def test_attach_to_events_puts_block_in_packet(self):
        # H1 (build review, 1 Dec 2026): this test used to copy the 176 MB
        # live events.json into /tmp and rewrite it there (~352 MB on a
        # 512 MB tmpfs). A full /tmp failed the suite, and a suite failure
        # stops booking — a false gate failure on a live morning. The
        # attach logic only needs eventIds, so use a small synthetic
        # events file (3 events: one covered, two uncovered).
        tmp = tempfile.mkdtemp(prefix="goat_item4_attach_")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        try:
            events = [
                {"eventId": "sr:match:72341442", "home": "Leyton Orient",
                 "away": "Peterborough United"},
                {"eventId": "sr:match:99999901", "home": "Arnett Gardens",
                 "away": "Harbour View"},
                {"eventId": "sr:match:99999902", "home": "Team A",
                 "away": "Team B"},
            ]
            with open(os.path.join(tmp, "events.json"), "w") as f:
                json.dump(events, f)
            result = {"status": "ok", "run_date": "2026-12-01",
                      "blocks": {"sr:match:72341442": self.block},
                      "coverage": {"covered": 1, "fixtures": 3}}
            attached, covered = attach_to_events(tmp, result)
            self.assertEqual(attached, 3)
            self.assertEqual(covered, 1)
            events = json.load(open(os.path.join(tmp, "events.json")))
            target = [e for e in events
                      if e["eventId"] == "sr:match:72341442"][0]
            self.assertIn("football_data", target)
            self.assertIn("base_rates", target["football_data"])
            self.assertIn("measured_both_halves", target["football_data"])
            other = [e for e in events
                     if e["eventId"] != "sr:match:72341442"][0]
            self.assertFalse(other["football_data"]["covered"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
