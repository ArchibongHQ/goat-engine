#!/usr/bin/env python3
"""P0 pipeline-health preflight (20 Dec 2026): the story stage OOM-killed
with rc 137 and no message. preflight_story_events names a missing slim
file (events_story_missing) and an oversized one above the 400 MB gate
(events_story_too_large) so the stage fails loudly before the kernel kills
it. Also pins record_problem (xg_enrichment_failed) as append-only and
never disturbing stage outcomes."""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import pipeline_health as health  # noqa: E402


class TestStoryPreflight(unittest.TestCase):
    def test_constants(self):
        self.assertEqual(health.EVENTS_STORY_FILENAME, "events_story.json")
        self.assertEqual(health.EVENTS_STORY_MAX_BYTES, 400_000_000)

    def test_missing_file_fails_named(self):
        with tempfile.TemporaryDirectory() as d:
            res = health.preflight_story_events(d)
            self.assertFalse(res["ok"])
            self.assertEqual(res["code"], "events_story_missing")
            self.assertIn("events_story_missing", res["message"])
            self.assertIn("slim_events.py", res["message"])
            self.assertIsNone(res["size_bytes"])

    def test_oversize_file_fails_named_before_story_runs(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "events_story.json")
            with open(p, "w") as f:
                f.write("x" * 64)
            res = health.preflight_story_events(d, max_bytes=32)
            self.assertFalse(res["ok"])
            self.assertEqual(res["code"], "events_story_too_large")
            self.assertEqual(res["size_bytes"], 64)
            self.assertIn("events_story_too_large", res["message"])
            self.assertIn("split into shards", res["message"])

    def test_under_limit_passes(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "events_story.json")
            with open(p, "w") as f:
                f.write("{}")
            res = health.preflight_story_events(d, max_bytes=32)
            self.assertTrue(res["ok"])
            self.assertIsNone(res["code"])
            self.assertEqual(res["size_bytes"], 2)
            self.assertEqual(res["limit_bytes"], 32)

    def test_custom_filename(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "custom.json"), "w") as f:
                f.write("[]")
            self.assertTrue(health.preflight_story_events(
                d, "custom.json", max_bytes=10)["ok"])
            self.assertFalse(health.preflight_story_events(
                d, "other.json", max_bytes=10)["ok"])

    def test_cli_exit_2_prints_named_message_on_stderr(self):
        with tempfile.TemporaryDirectory() as d:
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                rc = health.main(["preflight-story", "--run-dir", d])
            self.assertEqual(rc, 2)
            self.assertIn("events_story_missing", err.getvalue())
            self.assertEqual(json.loads(out.getvalue())["code"],
                             "events_story_missing")

    def test_cli_exit_2_on_oversize(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "events_story.json"), "w") as f:
                f.write("x" * 100)
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                rc = health.main(["preflight-story", "--run-dir", d,
                                  "--max-bytes", "10"])
            self.assertEqual(rc, 2)
            self.assertIn("events_story_too_large", err.getvalue())

    def test_cli_exit_0_when_ok(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "events_story.json"), "w") as f:
                f.write("[]")
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                rc = health.main(["preflight-story", "--run-dir", d,
                                  "--max-bytes", "10"])
            self.assertEqual(rc, 0)
            self.assertIn("story preflight ok", out.getvalue())


class TestRecordProblem(unittest.TestCase):
    def test_appends_problem_and_keeps_stage_results(self):
        with tempfile.TemporaryDirectory() as root:
            run = os.path.join(root, "2026-12-20")
            os.makedirs(run)
            health.record_stage(run, "acquire", "ok")
            self.assertTrue(health.record_problem(
                run, "xg_enrichment_failed", "0 rows for 526 fixtures"))
            doc = health.load_stage_results(run)
            self.assertEqual(len(doc["problems"]), 1)
            self.assertEqual(doc["problems"][0]["code"],
                             "xg_enrichment_failed")
            self.assertIn("detail", doc["problems"][0])
            self.assertIn("recorded_at_wat", doc["problems"][0])
            # stage outcomes untouched
            self.assertEqual(doc["stages"]["acquire"]["status"], "ok")

    def test_fail_open_on_missing_dir(self):
        self.assertFalse(health.record_problem(
            "/nonexistent-dir-xyz/run", "xg_enrichment_failed", "x"))


if __name__ == "__main__":
    unittest.main()
