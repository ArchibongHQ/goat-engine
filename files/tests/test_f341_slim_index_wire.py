"""F-341: slim index wired into the daily producer/checklist path.

acquire.py writes events.json.slim.json after the final events.json;
run_checklist.py consumes it and refreshes on a miss; validate_board.py
consumes it. Every consumer is fallback-safe: a missing, corrupt or
stale (hash-mismatched) index stream-parses exactly as before F-341,
so the wiring can never serve stale rows or fail a gate streaming
would have passed. acquire.py is asserted from source only -- it is a
top-level run script and importing it would execute acquisition.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import fixture_stream  # noqa: E402


def _event(n):
    return {"eventId": "sr:match:%d" % n, "home": "Home %d" % n,
            "away": "Away %d" % n, "league": "Test League",
            "kickoff_wat": "2026-12-12 15:00",
            "markets": [{"id": "18", "name": "Over/Under",
                         "outcomes": [{"desc": "Over 2.5", "odds": "1.90"}]}]}


class _TmpDir(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def write_json(self, name, payload):
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f)
        return path

    def write(self, name, text):
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path


class CachedLoadTest(_TmpDir):
    def test_index_hit(self):
        events = self.write_json("events.json", [_event(1), _event(2)])
        fixture_stream.write_slim_index(events)
        rows, source = fixture_stream.load_gate_events_cached(events)
        self.assertEqual(source, "slim_index")
        self.assertEqual(rows, fixture_stream.load_gate_events(events))

    def test_miss_streams_and_refresh_writes_index(self):
        events = self.write_json("events.json", [_event(1)])
        rows, source = fixture_stream.load_gate_events_cached(events)
        self.assertEqual((len(rows), source), (1, "stream"))
        self.assertFalse(os.path.exists(events + ".slim.json"))
        rows, source = fixture_stream.load_gate_events_cached(
            events, refresh_index=True)
        self.assertEqual((len(rows), source), (1, "stream"))
        self.assertTrue(os.path.exists(events + ".slim.json"))
        rows, source = fixture_stream.load_gate_events_cached(events)
        self.assertEqual((len(rows), source), (1, "slim_index"))

    def test_stale_index_falls_back_and_refresh_rebinds(self):
        events = self.write_json("events.json", [_event(1)])
        fixture_stream.write_slim_index(events)
        # Later stage rewrites events.json: hash mismatch, no stale rows.
        self.write_json("events.json", [_event(1), _event(2), _event(3)])
        rows, source = fixture_stream.load_gate_events_cached(
            events, refresh_index=True)
        self.assertEqual((len(rows), source), (3, "stream"))
        rows, source = fixture_stream.load_gate_events_cached(events)
        self.assertEqual((len(rows), source), (3, "slim_index"))

    def test_corrupt_index_and_missing_source_fall_back(self):
        events = self.write_json("events.json", [_event(1)])
        self.write("events.json.slim.json", "{not json")
        rows, source = fixture_stream.load_gate_events_cached(events)
        self.assertEqual((len(rows), source), (1, "stream"))
        rows, source = fixture_stream.load_gate_events_cached(
            os.path.join(self.dir, "nope.json"), refresh_index=True)
        self.assertEqual((rows, source), ([], "stream"))

    def test_ensure_never_raises(self):
        self.assertIsNone(fixture_stream.ensure_slim_index(
            os.path.join(self.dir, "nope.json")))
        bad = self.write("events.json", '[{"eventId": "sr:match:1"}, {')
        self.assertIsNone(fixture_stream.ensure_slim_index(bad))
        self.assertFalse(os.path.exists(bad + ".slim.json"))


class ProducerCliTest(_TmpDir):
    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, os.path.join(FILES, "fixture_stream.py"),
             *args], capture_output=True, text=True, timeout=60)

    def test_slim_index_then_check(self):
        events = self.write_json("events.json", [_event(1), _event(2)])
        r = self.run_cli("check", events)
        self.assertEqual(r.returncode, 1)
        r = self.run_cli("slim-index", events)
        self.assertEqual(r.returncode, 0, r.stderr)
        manifest = json.loads(r.stdout)
        self.assertEqual(manifest["rows"], 2)
        self.assertTrue(os.path.exists(events + ".slim.json"))
        r = self.run_cli("check", events)
        self.assertEqual(r.returncode, 0, r.stderr)
        # Source moves on: check fails, consumers stream-parse.
        self.write_json("events.json", [_event(1)])
        r = self.run_cli("check", events)
        self.assertEqual(r.returncode, 1)

    def test_slim_index_missing_source_exit2(self):
        r = self.run_cli("slim-index", os.path.join(self.dir, "nope.json"))
        self.assertEqual(r.returncode, 2)
        self.assertIn("stream-parse", r.stderr)


class DailyWiringTest(unittest.TestCase):
    def read(self, name):
        with open(os.path.join(FILES, name), encoding="utf-8") as f:
            return f.read()

    def test_checklist_consumes_and_refreshes(self):
        src = self.read("run_checklist.py")
        self.assertIn("load_gate_events_cached(", src)
        self.assertIn("refresh_index=True", src)

    def test_validator_consumes_without_refresh(self):
        src = self.read("validate_board.py")
        self.assertIn("load_gate_events_cached(events_path)", src)
        # Fail-closed on supplied-but-unreadable events is preserved.
        self.assertIn("cannot read events file", src)

    def test_acquire_produces_best_effort(self):
        src = self.read("acquire.py")
        self.assertIn("ensure_slim_index(os.path.join(WORK, "
                      "\"events.json\"))", src)
        self.assertIn("slim index: NOT written", src)

    def test_cron_mirror_paragraph(self):
        cron = os.path.join(
            os.path.dirname(FILES), "crons", "daily",
            "daily-oracle-pipeline__daily@01:00:00.md")
        with open(cron, encoding="utf-8") as f:
            body = f.read()
        self.assertIn("SLIM INDEX (F-341", body)
        self.assertIn("fixture_stream.py slim-index", body)
        self.assertIn("stream-parse", body)


if __name__ == "__main__":
    unittest.main()
