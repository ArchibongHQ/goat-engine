"""Exact-head suite proof (24 Dec 2026).

A green suite record with no commit identifier proved nothing about
which head ran: main moved twice inside the twelve-hour freshness
window and the gate still opened booking. The record must carry repo
HEAD, the gate manifest digest over the suite tree, and the suite log
hash, and the gate must stop on a missing, drifted or replaced proof.
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import suite_gate  # noqa: E402

NOW = datetime(2026, 12, 24, 7, 36, tzinfo=timezone.utc)
LOG_TEXT = "Ran 8298 tests in 485.558s\nOK (skipped=34)\n"


class ExactHeadSuiteBinding(unittest.TestCase):
    def _run(self, td):
        run = os.path.join(td, "2026-12-24")
        os.makedirs(run)
        log_path = os.path.join(run, "main_suite.log")
        with open(log_path, "w", encoding="utf-8") as fh:
            fh.write(LOG_TEXT)
        stamp = NOW.timestamp()
        os.utime(log_path, (stamp, stamp))
        return run

    def _record(self, run, **over):
        rec = {"status": "PASS", "exit_code": 0,
               "run_date": "2026-12-24", "suite_dir": FILES,
               "log": "main_suite.log",
               "ran_line": "Ran 8298 tests in 485.558s",
               "result_line": "OK (skipped=34)",
               "log_completed_at_utc": NOW.isoformat(),
               "recorded_at_utc": NOW.isoformat()}
        rec.update(suite_gate.suite_provenance(FILES))
        rec["suite_log_sha256"] = hashlib.sha256(
            LOG_TEXT.encode()).hexdigest()
        rec.update(over)
        with open(os.path.join(run, "suite_result.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(rec, fh)
        return rec

    def test_recorder_carries_head_manifest_and_log_hash(self):
        with tempfile.TemporaryDirectory() as td:
            run = self._run(td)
            rec = suite_gate.record_suite_result(
                run, os.path.join(run, "main_suite.log"), 0, FILES,
                now=NOW)
            self.assertRegex(rec["repo_head"], r"^[0-9a-f]{40}$")
            self.assertRegex(rec["manifest_digest"], r"^[0-9a-f]{64}$")
            self.assertEqual(
                rec["suite_log_sha256"],
                hashlib.sha256(LOG_TEXT.encode()).hexdigest())
            allowed, reasons = suite_gate.evaluate_suite_gate(
                run, now=NOW)
            self.assertTrue(allowed, reasons)

    def test_unbound_green_record_stops(self):
        # The exact 08:36 WAT shape: PASS, fresh, repo suite_dir,
        # and no commit identifier at all.
        with tempfile.TemporaryDirectory() as td:
            run = self._run(td)
            rec = {"status": "PASS", "exit_code": 0,
                   "run_date": "2026-12-24", "suite_dir": FILES,
                   "log": "main_suite.log",
                   "ran_line": "Ran 8298 tests in 485.558s",
                   "result_line": "OK (skipped=34)",
                   "recorded_at_utc": NOW.isoformat()}
            with open(os.path.join(run, "suite_result.json"), "w",
                      encoding="utf-8") as fh:
                json.dump(rec, fh)
            allowed, reasons = suite_gate.evaluate_suite_gate(
                run, now=NOW)
            self.assertFalse(allowed)
            self.assertIn("exact-head provenance", " ".join(reasons))

    def test_head_and_manifest_drift_stop(self):
        with tempfile.TemporaryDirectory() as td:
            run = self._run(td)
            self._record(run, repo_head="0" * 40)
            allowed, reasons = suite_gate.evaluate_suite_gate(
                run, now=NOW)
            self.assertFalse(allowed)
            self.assertIn("repo HEAD", " ".join(reasons))
            self._record(run, manifest_digest="0" * 64)
            allowed, reasons = suite_gate.evaluate_suite_gate(
                run, now=NOW)
            self.assertFalse(allowed)
            self.assertIn("manifest digest", " ".join(reasons))

    def test_replaced_log_stops(self):
        with tempfile.TemporaryDirectory() as td:
            run = self._run(td)
            self._record(run)
            log_path = os.path.join(run, "main_suite.log")
            with open(log_path, "w", encoding="utf-8") as fh:
                fh.write("Ran 1 test in 1s\nOK\n")
            stamp = NOW.timestamp()
            os.utime(log_path, (stamp, stamp))
            allowed, reasons = suite_gate.evaluate_suite_gate(
                run, now=NOW)
            self.assertFalse(allowed)
            self.assertIn("suite log hash", " ".join(reasons))


if __name__ == "__main__":
    unittest.main()
