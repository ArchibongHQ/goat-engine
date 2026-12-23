"""Tests for the merge-early-pass-into-main-run fix (7 Dec 2026).

Covers merge_early_pass.readd_early_fixtures (the sweep half: the
live listing missing early fixtures, 7 Dec 2026: 9 of 11 missing)
and story_selector.merge_early_story_verdicts (the story half: 9
early story verdicts missing from story_verdicts.json, 2 overlaps
never duplicated). No network, no live files: all fixtures are
synthetic, written to a tmp dir.

Run: python3 -m unittest discover -s tests -v
(or: python3 tests/run_tests.py)
"""

import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timezone

FILES_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FILES_DIR)

import merge_early_pass as mep  # noqa: E402
import story_selector as ss  # noqa: E402

RUN_DATE = "2026-12-07"


def _early_rec(event_id, home="Home FC", away="Away FC",
               league="Test League", ko="2026-12-07 00:30:00+01:00",
               markets=1734):
    return {"eventId": event_id, "home": home, "away": away,
            "league": league, "kickoff_wat": ko,
            "marketCount_listing": markets}


def _kept_rec(event_id, home="Home FC", away="Away FC",
              league="Test League", ko="2026-12-07 00:30:00+01:00"):
    return {"ko": ko, "league": league, "home": home, "away": away,
            "eventId": event_id, "markets": 1734,
            "early_pass_window": True, "early_pass_done": False}


def _story_verdict(event_id, story="favourite_home", no_bet=False,
                   p_fair=0.62):
    v = {"eventId": event_id, "home": "Home FC", "away": "Away FC",
         "story": story, "no_bet": no_bet, "thin_data": False,
         "fallback": False, "pivoted": False}
    if no_bet:
        v["no_bet_reason_code"] = "no_markets"
    else:
        v["selection"] = {"market": "BTTS", "outcome": "Yes",
                          "odds": 1.80, "final_p": 0.60,
                          "story": story, "score": {}}
        v["legs"] = [{"market": "BTTS", "story": story, "odds": 1.80,
                      "p_fair": p_fair, "final_p": 0.60,
                      "eligible": True}]
    return v


class TestRunDateWindows(unittest.TestCase):
    def test_7_dec_matches_the_hardcoded_bounds(self):
        # The 7 Dec run-folder sweep.py carried these bounds literally;
        # the derived windows must reproduce them exactly.
        w = mep.run_date_windows("2026-12-07")
        to_ms = lambda dt: int(dt.timestamp() * 1000)
        self.assertEqual(
            w["win_start_ms"],
            to_ms(datetime(2026, 12, 6, 23, 0, 0, tzinfo=timezone.utc)))
        self.assertEqual(
            w["win_end_ms"],
            to_ms(datetime(2026, 12, 7, 22, 59, 59,
                           tzinfo=timezone.utc)))
        self.assertEqual(w["early_start_ms"], w["win_start_ms"])
        self.assertEqual(
            w["early_end_ms"],
            to_ms(datetime(2026, 12, 7, 4, 59, 59,
                           tzinfo=timezone.utc)))

    def test_6_dec_windows(self):
        w = mep.run_date_windows("2026-12-06")
        to_ms = lambda dt: int(dt.timestamp() * 1000)
        self.assertEqual(
            w["win_start_ms"],
            to_ms(datetime(2026, 12, 5, 23, 0, 0, tzinfo=timezone.utc)))
        self.assertEqual(
            w["early_end_ms"],
            to_ms(datetime(2026, 12, 6, 4, 59, 59,
                           tzinfo=timezone.utc)))

    def test_bad_dates_fail_loudly(self):
        for bad in ("2026-13-07", "2026/12/07", "tomorrow", "", None, 20261207):
            with self.assertRaises(ValueError, msg=repr(bad)):
                mep.parse_run_date(bad)


class TestReaddEarlyFixtures(unittest.TestCase):
    def _workdir(self, early_events, cache_ids=()):
        tmp = tempfile.mkdtemp(prefix="goat-merge-early-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        with open(os.path.join(tmp, "early_events.json"), "w",
                  encoding="utf-8") as f:
            json.dump(early_events, f)
        raw = os.path.join(tmp, "raw")
        os.makedirs(raw, exist_ok=True)
        for eid in cache_ids:
            mno = eid.split(":")[-1]
            with open(os.path.join(raw, "early_odds_%s.json" % mno),
                      "w", encoding="utf-8") as f:
                json.dump({"bizCode": 10000, "data": {}}, f)
        return tmp

    def test_7_dec_shape_9_missing_2_overlapping(self):
        # Mirrors the 7 Dec board fix: 11 early events, 2 already in
        # the main sweep (Rosario Central / CD Guadalajara stand-ins),
        # 9 re-added.
        early = [_early_rec("sr:match:1000000%d" % i) for i in range(11)]
        kept = [_kept_rec("sr:match:10000000"),
                _kept_rec("sr:match:10000001")]
        work = self._workdir(
            early, cache_ids=[r["eventId"] for r in early])
        out, rep = mep.readd_early_fixtures(kept, work, RUN_DATE)
        self.assertEqual(rep["n_early_total"], 11)
        self.assertEqual(rep["n_early_already_present"], 2)
        self.assertEqual(rep["n_early_readded"], 9)
        self.assertEqual(len(out), 11)
        self.assertEqual(len({r["eventId"] for r in out}), 11)
        self.assertIsNone(rep["error"])
        readded = [r for r in out if r["eventId"] not in
                   ("sr:match:10000000", "sr:match:10000001")]
        for r in readded:
            self.assertTrue(r["early_pass_window"])
            self.assertTrue(r["early_pass_done"])  # cache exists
            self.assertEqual(r["ko"], "2026-12-07 00:30:00+01:00")
            self.assertEqual(r["markets"], 1734)

    def test_already_present_fixture_gets_early_flags(self):
        early = [_early_rec("sr:match:10000000")]
        kept = [_kept_rec("sr:match:10000000")]
        work = self._workdir(early, cache_ids=["sr:match:10000000"])
        out, rep = mep.readd_early_fixtures(kept, work, RUN_DATE)
        self.assertEqual(rep["n_early_already_present"], 1)
        self.assertEqual(rep["n_early_readded"], 0)
        self.assertTrue(out[0]["early_pass_window"])
        self.assertTrue(out[0]["early_pass_done"])

    def test_done_false_without_odds_cache(self):
        # No early_odds_<mno>.json on disk: the flag is False so
        # acquire.py live-fetches instead of stranding the fixture
        # with no odds.
        early = [_early_rec("sr:match:10000002")]
        work = self._workdir(early, cache_ids=())
        out, rep = mep.readd_early_fixtures([], work, RUN_DATE)
        self.assertEqual(rep["n_early_readded"], 1)
        self.assertEqual(rep["n_early_done_true"], 0)
        self.assertEqual(rep["n_early_done_false"], 1)
        self.assertFalse(out[0]["early_pass_done"])

    def test_guards_match_the_live_sweep(self):
        early = [
            _early_rec("sr:match:20000001", league="SRL League"),
            _early_rec("sr:match:20000002", home="Team Srl"),
            _early_rec("not-an-id"),
            _early_rec("sr:match:20000004", home=""),
            _early_rec("sr:match:20000005",
                       ko="2026-12-07 12:00:00+01:00"),
            _early_rec("sr:match:20000006",
                       ko="2026-12-06 00:30:00+01:00"),
            _early_rec("sr:match:20000007"),
            _early_rec("sr:match:20000007"),
            _early_rec("sr:match:20000008"),
        ]
        work = self._workdir(
            early, cache_ids=["sr:match:20000007", "sr:match:20000008"])
        out, rep = mep.readd_early_fixtures([], work, RUN_DATE)
        self.assertEqual(rep["n_early_readded"], 2)
        self.assertEqual(rep["dropped"]["srl_simulated"], 2)
        self.assertEqual(rep["dropped"]["bad_event_id"], 1)
        self.assertEqual(rep["dropped"]["missing_identity"], 1)
        self.assertEqual(rep["dropped"]["kickoff_outside_window"], 2)
        self.assertEqual(rep["dropped"]["duplicate_eventId"], 1)
        self.assertEqual({r["eventId"] for r in out},
                         {"sr:match:20000007", "sr:match:20000008"})

    def test_missing_early_file_is_a_clean_noop(self):
        tmp = tempfile.mkdtemp(prefix="goat-merge-early-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        kept = [_kept_rec("sr:match:10000000")]
        out, rep = mep.readd_early_fixtures(kept, tmp, RUN_DATE)
        self.assertEqual(out, kept)
        self.assertFalse(rep["early_events_found"])
        self.assertEqual(rep["n_early_readded"], 0)
        self.assertIsNone(rep["error"])

    def test_corrupt_early_file_leaves_kept_unchanged(self):
        tmp = tempfile.mkdtemp(prefix="goat-merge-early-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        with open(os.path.join(tmp, "early_events.json"), "w",
                  encoding="utf-8") as f:
            f.write("{not json")
        kept = [_kept_rec("sr:match:10000000")]
        out, rep = mep.readd_early_fixtures(kept, tmp, RUN_DATE)
        self.assertEqual(out, kept)
        self.assertIsNotNone(rep["error"])
        self.assertEqual(rep["n_early_readded"], 0)
        with open(os.path.join(tmp, "early_events.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"not": "a list"}, f)
        out, rep = mep.readd_early_fixtures(kept, tmp, RUN_DATE)
        self.assertEqual(out, kept)
        self.assertIsNotNone(rep["error"])


class TestMergeEarlyStoryVerdicts(unittest.TestCase):
    def _run_dir(self, main_verdicts, early_verdicts,
                 with_picks=True):
        tmp = tempfile.mkdtemp(prefix="goat-merge-story-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        ss.write_story_verdicts(
            os.path.join(tmp, "story_verdicts.json"), main_verdicts,
            run_date=RUN_DATE, mode="live",
            summary={"packet_adapter": True, "fd_rows": 3,
                     "last5_rows": 3,
                     "mode": "live", "benchmark_legs": 3,
                     "n_picks": 3, "n_no_bet": 0})
        picks = [ss.leg_to_pick(v["eventId"], v)
                 for v in main_verdicts]
        if with_picks:
            ss.write_story_picks(
                os.path.join(tmp, "story_picks_%s.json" % RUN_DATE),
                picks, run_date=RUN_DATE, mode="live",
                summary={"n_picks": 3})
        ss.write_story_benchmark(
            os.path.join(tmp, "story_benchmark.json"),
            ss.build_price_only_top40(main_verdicts),
            run_date=RUN_DATE)
        early_dir = os.path.join(tmp, "early_story")
        os.makedirs(early_dir, exist_ok=True)
        if early_verdicts is not None:
            ss.write_story_verdicts(
                os.path.join(early_dir, "story_verdicts.json"),
                early_verdicts, run_date=RUN_DATE, mode="live")
        return tmp

    def test_7_dec_shape_9_added_2_overlaps(self):
        main = [_story_verdict("sr:match:3000000%d" % i, p_fair=0.60)
                for i in range(3)]
        early = [_story_verdict("sr:match:30000000", p_fair=0.61),
                 _story_verdict("sr:match:30000001", p_fair=0.59),
                 _story_verdict("sr:match:30000009", p_fair=0.70),
                 _story_verdict("sr:match:30000010", p_fair=0.55,
                                no_bet=True)]
        run = self._run_dir(main, early)
        rep = ss.merge_early_story_verdicts(
            os.path.join(run, "story_verdicts.json"),
            os.path.join(run, "early_story", "story_verdicts.json"),
            out_dir=run, run_date=RUN_DATE)
        self.assertTrue(rep["merged"])
        self.assertEqual(rep["n_main"], 3)
        self.assertEqual(rep["n_early"], 4)
        self.assertEqual(rep["n_added"], 2)
        self.assertEqual(rep["n_overlap"], 2)
        self.assertEqual(rep["added_ids"],
                         ["sr:match:30000009", "sr:match:30000010"])
        with open(os.path.join(run, "story_verdicts.json"),
                  encoding="utf-8") as f:
            doc = json.load(f)
        self.assertEqual(len(doc["verdicts"]), 5)
        ids = [v["eventId"] for v in doc["verdicts"]]
        self.assertEqual(len(ids), len(set(ids)))  # no duplicates
        # Main verdicts keep their order and content; early-only
        # verdicts are appended.
        self.assertEqual(ids[:3],
                         ["sr:match:30000000", "sr:match:30000001",
                          "sr:match:30000002"])
        # Summary recomputed from the merged board; provenance kept.
        self.assertEqual(doc["summary"]["n_fixtures"], 5)
        self.assertEqual(doc["summary"]["n_picks"], 4)
        self.assertEqual(doc["summary"]["n_no_bet"], 1)
        self.assertTrue(doc["summary"]["packet_adapter"])
        self.assertEqual(doc["summary"]["early_merged"]["n"], 2)
        # Benchmark recomputed: the early 0.70 leg now tops it.
        with open(os.path.join(run, "story_benchmark.json"),
                  encoding="utf-8") as f:
            bench = json.load(f)
        self.assertEqual(bench["legs"][0]["eventId"],
                         "sr:match:30000009")
        self.assertEqual(rep["benchmark_legs"], len(bench["legs"]))
        # Picks regenerated from the merged verdicts.
        self.assertTrue(rep["picks_rewritten"])
        with open(os.path.join(run, "story_picks_%s.json" % RUN_DATE),
                  encoding="utf-8") as f:
            picks_doc = json.load(f)
        self.assertEqual(len(picks_doc["picks"]), 5)
        self.assertEqual(picks_doc["n_picks"], 4)
        self.assertEqual(picks_doc["n_no_bet"], 1)

    def test_noop_when_every_early_verdict_overlaps(self):
        main = [_story_verdict("sr:match:30000000"),
                _story_verdict("sr:match:30000001")]
        early = [_story_verdict("sr:match:30000000"),
                 _story_verdict("sr:match:30000001")]
        run = self._run_dir(main, early)
        rep = ss.merge_early_story_verdicts(
            os.path.join(run, "story_verdicts.json"),
            os.path.join(run, "early_story", "story_verdicts.json"),
            out_dir=run, run_date=RUN_DATE)
        self.assertTrue(rep["merged"])
        self.assertEqual(rep["n_added"], 0)
        self.assertEqual(rep["n_overlap"], 2)
        with open(os.path.join(run, "story_verdicts.json"),
                  encoding="utf-8") as f:
            doc = json.load(f)
        self.assertEqual(len(doc["verdicts"]), 2)
        self.assertEqual(doc["summary"]["n_fixtures"], 2)

    def test_phantom_without_market_is_named_exclusion(self):
        main = [_story_verdict("sr:match:30000000")]
        phantom = _story_verdict("sr:match:111111114476452",
                                 no_bet=True)
        phantom["market"] = None
        phantom["odds"] = None
        early = [_story_verdict("sr:match:30000000"), phantom]
        run = self._run_dir(main, early)
        rep = ss.merge_early_story_verdicts(
            os.path.join(run, "story_verdicts.json"),
            os.path.join(run, "early_story", "story_verdicts.json"),
            out_dir=run, run_date=RUN_DATE)
        self.assertEqual(rep["n_added"], 0)
        self.assertEqual(rep["excluded_ids"],
                         ["sr:match:111111114476452"])
        with open(os.path.join(run, "story_verdicts.json"),
                  encoding="utf-8") as f:
            doc = json.load(f)
        self.assertEqual(len(doc["verdicts"]), 1)
        self.assertEqual(
            doc["summary"]["early_merged"]["excluded_ids"],
            ["sr:match:111111114476452"])

    def test_missing_early_file_is_a_clean_noop(self):
        main = [_story_verdict("sr:match:30000000")]
        run = self._run_dir(main, None)
        rep = ss.merge_early_story_verdicts(
            os.path.join(run, "story_verdicts.json"),
            os.path.join(run, "early_story", "story_verdicts.json"),
            out_dir=run, run_date=RUN_DATE)
        self.assertFalse(rep["merged"])
        self.assertEqual(rep["reason"], "early story file missing")
        with open(os.path.join(run, "story_verdicts.json"),
                  encoding="utf-8") as f:
            doc = json.load(f)
        self.assertEqual(len(doc["verdicts"]), 1)

    def test_missing_main_file_raises(self):
        tmp = tempfile.mkdtemp(prefix="goat-merge-story-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        with self.assertRaises(FileNotFoundError):
            ss.merge_early_story_verdicts(
                os.path.join(tmp, "story_verdicts.json"),
                os.path.join(tmp, "early_story", "story_verdicts.json"),
                out_dir=tmp, run_date=RUN_DATE)

    def test_corrupt_early_file_raises(self):
        main = [_story_verdict("sr:match:30000000")]
        run = self._run_dir(main, None)
        early_path = os.path.join(run, "early_story",
                                  "story_verdicts.json")
        with open(early_path, "w", encoding="utf-8") as f:
            f.write("{not json")
        with self.assertRaises(ValueError):
            ss.merge_early_story_verdicts(
                os.path.join(run, "story_verdicts.json"), early_path,
                out_dir=run, run_date=RUN_DATE)
        # The main file is untouched after the failed merge.
        with open(os.path.join(run, "story_verdicts.json"),
                  encoding="utf-8") as f:
            doc = json.load(f)
        self.assertEqual(len(doc["verdicts"]), 1)

    def test_picks_not_invented_when_absent(self):
        main = [_story_verdict("sr:match:30000000")]
        early = [_story_verdict("sr:match:30000009")]
        run = self._run_dir(main, early, with_picks=False)
        rep = ss.merge_early_story_verdicts(
            os.path.join(run, "story_verdicts.json"),
            os.path.join(run, "early_story", "story_verdicts.json"),
            out_dir=run, run_date=RUN_DATE)
        self.assertFalse(rep["picks_rewritten"])
        self.assertFalse(os.path.exists(
            os.path.join(run, "story_picks_%s.json" % RUN_DATE)))


if __name__ == "__main__":
    unittest.main()
