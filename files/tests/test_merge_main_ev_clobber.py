#!/usr/bin/env python3
"""Regression: merge_main `_ev` clobber (14 Dec 2026).

The events map loaded for apply_story_at_merge was bound to `_ev`,
and the D-67 early-pass gap loop later rebound `_ev` to each verdict
(`for _ev in verdicts`) whenever GOAT_PHASE2_STORY_FIRST was on.
p0_live then received the last verdict dict instead of the events
map, so `events_by_id.get(eid)` missed for every fixture and the
live devig records silently vanished (devig_repriced=0, empty
devig_live.jsonl, merge still exit 0).

End-to-end on a mini run dir, flag ON and OFF: p0_live must receive
the events map either way and write its devig record.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
STAGE = os.path.dirname(HERE)


def _write(obj, path):
    with open(path, "w") as f:
        json.dump(obj, f)


RUN_DATE = (datetime.now(timezone.utc)
            + timedelta(days=2)).strftime("%Y-%m-%d")


def _verdict():
    return {"eventId": "sr:match:1", "home": "Alpha", "away": "Beta",
            "league": "Test League",
            "kickoff_wat": RUN_DATE + "T15:00",
            "verdict": "SELECTION", "market": "1X2", "market_id": "1",
            "specifier": "", "outcome": "Home", "odds": 2.00,
            "confidence": 55.0, "implied_prob": 48.3, "value_edge": 6.7,
            "raw_edge": 6.7, "raw_prob": 55.0, "edge_basis": "implied",
            "rationale": "Model H 55% vs implied 48.3%.",
            "bookAs": {}, "flag_for_oddsportal": False,
            "evaluated_families": {
                "1x2": {"selected": True, "reason": "top",
                        "combined_score": 70.0},
                "totals": {"selected": False, "reason": "lower",
                           "combined_score": 60.0}},
            "score_breakdown": {"edge": 50, "confidence": 55, "data": 60,
                                "lowvar": 50, "news": 50},
            "combined_score": 53.0, "p_win": 0.55, "p_draw": 0.25,
            "pivoted": False, "thin_data": False, "previews_found": 3,
            "level": "Senior", "market_family": "1x2",
            "story_data_100": 55, "news_rows_verified": 1,
            "story_pick": {"market": "1X2", "outcome": "Home"},
            "story_disagrees": False}


def _event():
    return {"eventId": "sr:match:1", "odds": {
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "markets": [
            {"id": "1", "name": "1X2", "specifier": "",
             "outcomes": {"Home": 2.00, "Draw": 3.50, "Away": 4.00}},
            {"id": "18", "name": "Over/Under", "specifier": "total=2.5",
             "outcomes": {"Over 2.5": 2.10, "Under 2.5": 1.75}},
        ]}}


def _candidates():
    return {"sr:match:1": {"model": {"ph": .55, "pd": .25, "pa": .20},
                           "cands": [
                               {"market_name": "1X2", "outcome": "Home",
                                "family": "1x2", "specifier": "",
                                "odds": 2.0, "raw_pct": 55.0,
                                "imp_pct": 48.3, "value_edge": 6.7,
                                "raw_edge": 6.7, "conf": 55.0,
                                "combined_score": 53.0, "market_id": "1"}]}}


class TestMergeMainEvClobber(unittest.TestCase):
    def _run_merge(self, story_first):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        run_dir = os.path.join(tmp, RUN_DATE)
        os.makedirs(os.path.join(run_dir, "analysis_batches"))
        os.makedirs(os.path.join(run_dir, "analysis_results"))
        _write({"batch": 1, "eventIds": ["sr:match:1"]},
               os.path.join(run_dir, "analysis_batches", "batch_1.json"))
        for i in range(2, 7):
            _write({"batch": i, "eventIds": []},
                   os.path.join(run_dir, "analysis_batches",
                                "batch_%d.json" % i))
            _write({"batch": i, "verdicts": []},
                   os.path.join(run_dir, "analysis_results",
                                "batch_%d.json" % i))
        _write({"batch": 1, "verdicts": [_verdict()]},
               os.path.join(run_dir, "analysis_results", "batch_1.json"))
        _write(_candidates(),
               os.path.join(run_dir, "analysis_results",
                            "batch_1_candidates.json"))
        _write({"verdicts": []},
               os.path.join(run_dir, "early_verdicts.json"))
        _write([_event()], os.path.join(run_dir, "events.json"))
        _write({}, os.path.join(run_dir, "enrichment_v2.json"))
        env = dict(os.environ, GOAT_RUN_DIR=run_dir)
        for var in ("GOAT_PHASE2_STORY_FIRST", "GOAT_P0_LIVE",
                    "GOAT_D42_NON_SENIOR_EXCLUSION", "GOAT_PHASE6_LLM_CHECK"):
            env.pop(var, None)
        if story_first:
            env["GOAT_PHASE2_STORY_FIRST"] = "1"
        proc = subprocess.run(
            [sys.executable, os.path.join(STAGE, "merge_main.py")],
            capture_output=True, text=True, env=env, cwd=run_dir)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        with open(os.path.join(run_dir, "p0_live_report.json")) as f:
            report = json.load(f)
        with open(os.path.join(run_dir, "devig_live.jsonl")) as f:
            devig = [json.loads(line) for line in f if line.strip()]
        with open(os.path.join(run_dir, "verdicts.json")) as f:
            verdicts = json.load(f)["verdicts"]
        return report, devig, verdicts

    def _assert_devig_written(self, story_first):
        report, devig, verdicts = self._run_merge(story_first)
        self.assertTrue(report["live"])
        self.assertEqual(report["devig_repriced"], 1,
                         "p0_live did not receive the events map "
                         "(story_first=%s)" % story_first)
        self.assertEqual(report["devig_unpriced"], 0)
        self.assertEqual(len(devig), 1)
        self.assertEqual(devig[0]["fixture_id"], "sr:match:1")
        self.assertTrue(devig[0]["decides"])
        self.assertIn("p_fair_live", verdicts[0])

    def test_devig_written_story_first_off(self):
        self._assert_devig_written(story_first=False)

    def test_devig_written_story_first_on(self):
        # The clobber: flag ON rebound `_ev` to the last verdict, so
        # this used to produce devig_repriced=0 and an empty file.
        self._assert_devig_written(story_first=True)


if __name__ == "__main__":
    unittest.main()
