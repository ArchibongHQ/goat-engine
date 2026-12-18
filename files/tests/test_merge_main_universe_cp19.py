#!/usr/bin/env python3
"""CP-19: the daily merge writes the fixture universe it was given.

board-feed.mjs audits every-fixture coverage against
fixture_universe_event_ids in verdicts.json. Until this write existed
the audit always reported universe-not-supplied on a real board, so
coverage could never be proven. The universe is the batch assignment
eventIds plus the early overnight verdicts, deduplicated in order.
A fixture with no verdict stays in the universe, so the audit names
it missing instead of the board looking complete.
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
RUN_DATE = (datetime.now(timezone.utc)
            + timedelta(days=2)).strftime("%Y-%m-%d")


def _write(obj, path):
    with open(path, "w") as f:
        json.dump(obj, f)


def _verdict(eid):
    return {"eventId": eid, "home": "Alpha", "away": "Beta",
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


class TestMergeMainUniverseCp19(unittest.TestCase):
    def test_universe_written_with_missing_and_early_fixtures(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        run_dir = os.path.join(tmp, RUN_DATE)
        os.makedirs(os.path.join(run_dir, "analysis_batches"))
        os.makedirs(os.path.join(run_dir, "analysis_results"))
        # Batch 1 wants fixtures 1 and 2, batch 2 repeats 1. Only
        # fixture 1 gets a verdict, so 2 must stay named in the
        # universe as missing. Fixture 3 arrives as an early verdict.
        _write({"batch": 1, "eventIds": ["sr:match:1", "sr:match:2"]},
               os.path.join(run_dir, "analysis_batches", "batch_1.json"))
        _write({"batch": 2, "eventIds": ["sr:match:1"]},
               os.path.join(run_dir, "analysis_batches", "batch_2.json"))
        for i in range(3, 7):
            _write({"batch": i, "eventIds": []},
                   os.path.join(run_dir, "analysis_batches",
                                "batch_%d.json" % i))
        _write({"batch": 1, "verdicts": [_verdict("sr:match:1")]},
               os.path.join(run_dir, "analysis_results", "batch_1.json"))
        for i in range(2, 7):
            _write({"batch": i, "verdicts": []},
                   os.path.join(run_dir, "analysis_results",
                                "batch_%d.json" % i))
        _write({"verdicts": [_verdict("sr:match:3")]},
               os.path.join(run_dir, "early_verdicts.json"))
        _write([{"eventId": "sr:match:1", "odds": {
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "markets": [{"id": "1", "name": "1X2", "specifier": "",
                         "outcomes": {"Home": 2.00, "Draw": 3.50,
                                      "Away": 4.00}}]}}],
            os.path.join(run_dir, "events.json"))
        _write({}, os.path.join(run_dir, "enrichment_v2.json"))
        env = dict(os.environ, GOAT_RUN_DIR=run_dir)
        for var in ("GOAT_PHASE2_STORY_FIRST", "GOAT_P0_LIVE",
                    "GOAT_D42_NON_SENIOR_EXCLUSION",
                    "GOAT_PHASE6_LLM_CHECK"):
            env.pop(var, None)
        proc = subprocess.run(
            [sys.executable, os.path.join(STAGE, "merge_main.py")],
            capture_output=True, text=True, env=env, cwd=run_dir)
        # The missing fixture is a merge problem, so a nonzero exit is
        # expected. The verdicts file must still carry the universe.
        self.assertIn("missing fixtures: 1", proc.stdout, proc.stderr)
        with open(os.path.join(run_dir, "verdicts.json")) as f:
            doc = json.load(f)
        self.assertEqual(doc.get("fixture_universe_event_ids"),
                         ["sr:match:1", "sr:match:2", "sr:match:3"])
        self.assertEqual(
            sorted(v["eventId"] for v in doc["verdicts"]),
            ["sr:match:1", "sr:match:3"])


if __name__ == "__main__":
    unittest.main()
