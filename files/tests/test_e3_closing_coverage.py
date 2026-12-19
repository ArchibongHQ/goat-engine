#!/usr/bin/env python3
"""E1+E3 (11 Dec 2026 out-of-scope sweep): pipeline stage-result health
check and closing-odds consolidation support.

E1: stage results (acquire/analyse/gates/book/deliver), alert on 2
consecutive pipeline failures or no board by 06:00 WAT, dead-man's
switch on absence of output, success resets the counter, fail-open.
E3: closing coverage % + missed-fixture list printed, closing source
tier (sharp/soft/SportyBet) per pick, tiers never pooled in headline
CLV, shipped selections fetched first, paced requests.
"""

import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
FILES_DIR = os.path.dirname(HERE)
sys.path.insert(0, FILES_DIR)

_PREV = {n: sys.modules.get(n) for n in (
    "pipeline_health", "closing_sweep_summary", "closing_odds",
    "closing_snapshot_driver", "clv")}


def _load(name):
    path = os.path.join(FILES_DIR, name + ".py")
    sys.modules.pop(name, None)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


health = _load("pipeline_health")
summ = _load("closing_sweep_summary")
co = _load("closing_odds")
drv = _load("closing_snapshot_driver")
clv = _load("clv")

for _n, _m in _PREV.items():
    if _m is None:
        sys.modules.pop(_n, None)
    else:
        sys.modules[_n] = _m

WAT = timezone(timedelta(hours=1))


def _write(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(doc, f)


class TestClosingCoveragePrint(unittest.TestCase):
    def _run_dir(self, root):
        run = os.path.join(root, "2026-12-12")
        os.makedirs(os.path.join(run, "closing_odds"))
        verdicts = [
            {"eventId": "sr:match:1", "verdict": "SELECTION",
             "kickoff_wat": "2026-12-12T12:00:00+01:00",
             "home": "Alpha", "away": "Beta",
             "market": "1X2", "outcome": "Home"},
            {"eventId": "sr:match:2", "verdict": "SELECTION",
             "kickoff_wat": "2026-12-12T12:00:00+01:00",
             "home": "Gamma", "away": "Delta",
             "market": "1X2", "outcome": "Away"},
        ]
        _write(os.path.join(run, "verdicts.json"), verdicts)
        _write(os.path.join(run, "events.json"), verdicts)
        with open(os.path.join(run, "closing_odds", "2026-12-12.jsonl"),
                  "w") as f:
            f.write(json.dumps({
                "eventId": "sr:match:1",
                "seen_at": "2026-12-12T10:40:00Z"}) + "\n")
        return run

    def test_summary_coverage_pct_and_missed_list(self):
        with tempfile.TemporaryDirectory() as root:
            run = self._run_dir(root)
            now = datetime(2026, 12, 12, 13, 0, tzinfo=WAT)
            s = summ.compute_summary(run, now=now)
            self.assertEqual(s["scored_due"], 2)
            self.assertEqual(s["coverage_pct"], 50.0)
            self.assertEqual(
                [m["eventId"] for m in s["scored_missing_events"]],
                ["sr:match:2"])
            self.assertEqual(s["scored_missing_events"][0]["home"], "Gamma")

    def test_main_prints_coverage_and_missed_fixtures(self):
        with tempfile.TemporaryDirectory() as root:
            run = self._run_dir(root)
            out = io.StringIO()
            with redirect_stdout(out):
                rc = summ.main(["--run-dir", run,
                                "--now", "2026-12-12T12:00:00Z"])
            self.assertEqual(rc, 0)
            text = out.getvalue()
            self.assertIn("50.0%", text)
            self.assertIn("sr:match:2", text)
            self.assertIn("Gamma", text)


class TestClosingSourceTier(unittest.TestCase):
    def test_tier_classification(self):
        self.assertEqual(clv.closing_source_tier(
            {"reference": "sharp_pinnacle", "source": "pinnacle"}), "sharp")
        self.assertEqual(clv.closing_source_tier(
            {"reference": "football_data_consensus",
             "source": "football-data:closing_consensus:E0"}), "soft")
        self.assertEqual(clv.closing_source_tier(
            {"reference": "bookie_close", "source": "bookie:close"}),
            "sportybet")
        self.assertEqual(clv.closing_source_tier({}), "sportybet")
        self.assertEqual(clv.closing_source_tier(
            {"reference": "mystery", "source": "mystery"}), "unknown")

    def test_pick_rows_carry_tier(self):
        pick = {"eventId": "sr:match:1", "odds": 2.0, "outcome": "Home"}
        row = clv.clv_for_pick(pick, {"odds": 1.9, "reference": "bookie_close",
                                      "source": "bookie:close"})
        self.assertEqual(row["closing_source_tier"], "sportybet")
        row = clv.clv_for_pick(pick, {
            "odds": 1.9, "reference": "football_data_consensus",
            "source": "football-data:closing_consensus:E0"})
        self.assertEqual(row["closing_source_tier"], "soft")

    def test_headline_clv_never_pools_tiers(self):
        rows = [
            {"clv": "available", "usable": True, "clv_log": 0.10,
             "clv_pp": 1.0, "reference": "bookie_close",
             "closing_source_tier": "sportybet"},
            {"clv": "available", "usable": True, "clv_log": -0.30,
             "clv_pp": -3.0, "reference": "football_data_consensus",
             "closing_source_tier": "soft"},
        ]
        m = clv.mean_clv(rows)
        # Headline is the SportyBet tier only; soft is reported apart.
        self.assertEqual(m["mean_clv_log"], 0.10)
        self.assertEqual(m["headline_tier"], "sportybet")
        self.assertEqual(m["headline_n"], 1)
        self.assertEqual(m["by_source_tier"]["soft"]["n"], 1)
        self.assertEqual(m["by_source_tier"]["soft"]["mean_clv_log"], -0.30)
        self.assertEqual(m["n_with_closing_price"], 2)

    def test_headline_none_when_only_soft_tier(self):
        rows = [{"clv": "available", "usable": True, "clv_log": 0.05,
                 "clv_pp": 0.5, "reference": "football_data_consensus",
                 "closing_source_tier": "soft"}]
        m = clv.mean_clv(rows)
        self.assertIsNone(m["mean_clv_log"])
        self.assertEqual(m["by_source_tier"]["soft"]["mean_clv_log"], 0.05)


class TestSweepPriorityAndPacing(unittest.TestCase):
    NOW = datetime(2026, 12, 12, 11, 40, tzinfo=timezone.utc)

    def _fixture(self, eid, mins):
        ko = self.NOW + timedelta(minutes=mins)
        return {"eventId": eid,
                "kickoff_utc": ko.isoformat().replace("+00:00", "Z")}

    def test_capture_due_shipped_selections_first_and_paced(self):
        fixtures = [self._fixture("sr:match:plain", 5),
                    self._fixture("sr:match:shipped", 15)]
        verdicts = [{"eventId": "sr:match:shipped", "verdict": "SELECTION",
                     "kickoff_utc": fixtures[1]["kickoff_utc"],
                     "market_id": "1", "specifier": "", "outcome": "Home",
                     "odds": 2.0}]
        order, sleeps = [], []
        co.capture_due(verdicts, self.NOW, window_min=20,
                       fetch=lambda eid: order.append(eid) or None,
                       fixtures=fixtures, pace_seconds=0.25,
                       sleep=sleeps.append)
        self.assertEqual(order, ["sr:match:shipped", "sr:match:plain"])
        self.assertEqual(sleeps, [0.25])  # between fetches, not before first

    def test_capture_due_uncaptured_before_refresh(self):
        # 19 Dec 13:16 WAT: 36 due, deadline hit after 21 attempts,
        # 13 never attempted, while later ticks re-fetched events
        # already captured. A first capture must outrank a refresh
        # of an existing close; refresh still happens after.
        fixtures = [self._fixture("sr:match:captured", 5),
                    self._fixture("sr:match:fresh", 15)]
        verdicts = [{"eventId": "sr:match:captured",
                     "verdict": "SELECTION",
                     "kickoff_utc": fixtures[0]["kickoff_utc"],
                     "market_id": "1", "specifier": "",
                     "outcome": "Home", "odds": 2.0}]
        order = []
        co.capture_due(verdicts, self.NOW, window_min=20,
                       fetch=lambda eid: order.append(eid) or None,
                       fixtures=fixtures,
                       captured_ids={"sr:match:captured"})
        self.assertEqual(order,
                         ["sr:match:fresh", "sr:match:captured"])

    def test_snapshot_driver_shipped_selections_first_and_paced(self):
        with tempfile.TemporaryDirectory() as root:
            run = os.path.join(root, "2026-12-12")
            os.makedirs(run)
            fixtures = [self._fixture("sr:match:plain", 28),
                        self._fixture("sr:match:shipped", 32)]
            _write(os.path.join(run, "events.json"), fixtures)
            verdicts = [{"eventId": "sr:match:shipped",
                         "verdict": "SELECTION",
                         "kickoff_utc": fixtures[1]["kickoff_utc"],
                         "market_id": "1", "specifier": "",
                         "outcome": "Home", "odds": 2.0}]
            _write(os.path.join(run, "verdicts.json"), verdicts)
            order, sleeps = [], []
            drv.run(run, os.path.join(run, "verdicts.json"), [], self.NOW,
                    25, 35,
                    fetch=lambda eid: order.append(eid) or None,
                    fixtures_paths=[os.path.join(run, "events.json")],
                    pace_seconds=0.25, sleep=sleeps.append)
            self.assertEqual(order, ["sr:match:shipped", "sr:match:plain"])
            self.assertEqual(sleeps, [0.25])


if __name__ == "__main__":
    unittest.main()
