#!/usr/bin/env python3
"""Coverage alarm must measure only fixtures whose window closed.

23 Dec 2026: state first initialised at 08:50 WAT for a board whose
two early fixtures kicked off at 02:00 and 03:00 WAT, with the rest
still ahead. Coverage counted all 86 fixtures, so the alarm fired
at 0 percent all morning even though 84 fixtures were not yet due.
A price the T-20 sweep captured at 20 minutes to kickoff also never
entered state, because the state window is 25 to 35 minutes, so a
captured fixture was then named missed. No price is invented here:
an early fixture with no captured price stays missed and counts.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
FILES_DIR = os.path.dirname(HERE)
sys.path.insert(0, FILES_DIR)

from closing_sweep_state import ClosingSweep  # noqa: E402

WAT = timezone(timedelta(hours=1))
NOW = datetime(2026, 12, 23, 8, 50, tzinfo=WAT)


def fixture(fid, minutes):
    return {"fixture_id": fid, "kickoff": NOW + timedelta(minutes=minutes)}


class TestCoverageAlarmDueOnly(unittest.TestCase):
    def test_future_fixtures_do_not_trip_alarm(self):
        fixtures = [fixture("early", -411)] + [
            fixture("later%d" % i, 120 + i) for i in range(20)]
        with tempfile.TemporaryDirectory() as root:
            sweep = ClosingSweep(os.path.join(root, "state.json"))
            sweep.tick(fixtures, NOW, lambda f: None)
            cov = sweep.coverage(fixtures, now=NOW)
        self.assertEqual(cov["total"], 1)
        self.assertEqual(cov["captured"], 0)
        self.assertTrue(cov["alarm"])
        self.assertIn("state initialized", cov["missed"]["early"])

    def test_no_alarm_before_any_window_closes(self):
        fixtures = [fixture("a", 180), fixture("b", 240)]
        with tempfile.TemporaryDirectory() as root:
            sweep = ClosingSweep(os.path.join(root, "state.json"))
            sweep.tick(fixtures, NOW, lambda f: None)
            cov = sweep.coverage(fixtures, now=NOW)
        self.assertEqual(cov["total"], 0)
        self.assertFalse(cov["alarm"])

    def test_price_captured_outside_state_window_is_absorbed(self):
        # T-20 capture: 20 minutes to kickoff, inside the sweep
        # window but outside the 25 to 35 minute state window.
        fixtures = [fixture("a", 20), fixture("b", 180)]
        with tempfile.TemporaryDirectory() as root:
            sweep = ClosingSweep(os.path.join(root, "state.json"))
            sweep.tick(fixtures, NOW, lambda f: None,
                       captured_prices={"a": 1.90})
            cov = sweep.coverage(fixtures, now=NOW)
        self.assertEqual(cov["captured"], 1)
        self.assertEqual(cov["total"], 1)
        self.assertFalse(cov["alarm"])
        self.assertNotIn("a", cov["missed"])

    def test_cli_early_fixture_with_captured_price_no_alarm(self):
        with tempfile.TemporaryDirectory() as root:
            fixtures_path = os.path.join(root, "fixtures.json")
            captured_path = os.path.join(root, "captured.json")
            with open(fixtures_path, "w") as fh:
                json.dump([
                    {"fixture_id": "early",
                     "kickoff": "2026-12-23T02:00:00+01:00"},
                    {"fixture_id": "later",
                     "kickoff": "2026-12-23T20:00:00+01:00"}], fh)
            with open(captured_path, "w") as fh:
                json.dump({"early": 1.90}, fh)
            out = subprocess.run(
                [sys.executable,
                 os.path.join(FILES_DIR, "closing_sweep_state.py"),
                 "--fixtures", fixtures_path,
                 "--captured", captured_path,
                 "--state", os.path.join(root, "state.json"),
                 "--now", "2026-12-23T08:50:00+01:00"],
                capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        doc = json.loads(out.stdout)
        self.assertEqual(doc["coverage"]["captured"], 1)
        self.assertEqual(doc["coverage"]["total"], 1)
        self.assertFalse(doc["coverage"]["alarm"])

    def test_no_price_in_window_is_pending_retry_not_missed(self):
        # sr:match:77499746: no price at 35 and 30 minutes to
        # kickoff, book back before kickoff. A miss is only named
        # once the window closes uncaptured.
        fixtures = [fixture("a", 35)]
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, "state.json")
            sweep = ClosingSweep(path)
            sweep.tick(fixtures, NOW, lambda f: None)
            cov = sweep.coverage(fixtures, now=NOW)
            self.assertNotIn("a", cov["missed"])
            self.assertEqual(sweep.due_after_restart(fixtures, NOW),
                             ["a"])
            later = NOW + timedelta(minutes=5)
            sweep.tick(fixtures, later, lambda f: 1.90)
            cov = sweep.coverage(fixtures, now=later)
        self.assertEqual(cov["captured"], 1)
        self.assertNotIn("a", cov["missed"])

    def test_no_price_after_kickoff_is_named_missed(self):
        fixtures = [fixture("a", 35)]
        with tempfile.TemporaryDirectory() as root:
            sweep = ClosingSweep(os.path.join(root, "state.json"))
            sweep.tick(fixtures, NOW, lambda f: None)
            later = NOW + timedelta(minutes=36)
            sweep.tick(fixtures, later, lambda f: None)
            cov = sweep.coverage(fixtures, now=later)
        self.assertEqual(cov["missed"]["a"],
                         "no price returned in window")

    def test_no_price_before_kickoff_stays_pending_retry(self):
        # 23 Dec 2026 13:37 WAT alarm: twelve 14:00 WAT fixtures
        # were named missed at 23 minutes to kickoff, although the
        # T-20 sweep and the T-10 retry had not run yet. Ten of
        # them already had prices in the closing artifacts.
        fixtures = [fixture("a", 35)]
        with tempfile.TemporaryDirectory() as root:
            sweep = ClosingSweep(os.path.join(root, "state.json"))
            sweep.tick(fixtures, NOW, lambda f: None)
            for minutes in (12, 16, 26, 31, 34):
                later = NOW + timedelta(minutes=minutes)
                sweep.tick(fixtures, later, lambda f: None)
                cov = sweep.coverage(fixtures, now=later)
                self.assertNotIn("a", cov["missed"])
                self.assertEqual(cov["total"], 0)
                self.assertFalse(cov["alarm"])

    def test_cli_run_dir_absorbs_cumulative_captured(self):
        # The caller passed only one tick of captured ids, so ten
        # fixtures with prices on disk were named missed. With
        # --run-dir the state program reads the cumulative
        # captured set from the closing artifacts itself, and it
        # accepts the real fixtures.json shape (eventId and ko).
        with tempfile.TemporaryDirectory() as root:
            with open(os.path.join(root, "fixtures.json"), "w") as fh:
                json.dump([
                    {"eventId": "a",
                     "ko": "2026-12-23 14:00:00+01:00"},
                    {"eventId": "b",
                     "ko": "2026-12-23 14:00:00+01:00"}], fh)
            with open(os.path.join(root, "closing_prices.json"),
                      "w") as fh:
                json.dump({"prices": {"a": [{"odds": 1.90}]}}, fh)
            with open(os.path.join(
                    root, "closing_sweep_ticks.jsonl"), "w") as fh:
                fh.write(json.dumps(
                    {"captured_event_ids": ["b"]}) + "\n")
            out = subprocess.run(
                [sys.executable,
                 os.path.join(FILES_DIR, "closing_sweep_state.py"),
                 "--fixtures", os.path.join(root, "fixtures.json"),
                 "--run-dir", root,
                 "--state", os.path.join(root, "state.json"),
                 "--now", "2026-12-23T13:37:00+01:00"],
                capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        doc = json.loads(out.stdout)
        self.assertEqual(doc["coverage"]["captured"], 2)
        self.assertEqual(doc["coverage"]["missed"], {})


if __name__ == "__main__":
    unittest.main()


class TestClosingCoverageGuardWiring(unittest.TestCase):
    def test_gate_and_cron_cannot_silently_drop_the_fix(self):
        # Derived guard: this suite must stay in the pull request
        # gate, and the live cron body must keep the exact
        # --run-dir command, or the 23 Dec 2026 alarm can return
        # through wiring drift alone.
        root = os.path.dirname(FILES_DIR)
        with open(os.path.join(root, "scripts",
                               "local-ci-gate.sh")) as fh:
            gate = fh.read()
        self.assertIn(
            "files.tests.test_closing_sweep_coverage_alarm", gate)
        cron_path = os.path.join(
            root, "crons", "minutely",
            "goat-closing-sweep-t20__interval@5m.md")
        with open(cron_path) as fh:
            cron = fh.read()
        self.assertIn("--run-dir <run-dir>", cron)
        self.assertIn("--fixtures <run-dir>/fixtures.json", cron)
