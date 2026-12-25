"""Suite stop rule for main booking (23 Dec 2026).

The early booker gained a mechanical suite stop in commit
42ca09e9 after the 23 Dec suite ran red in the stale live tree
and only operator judgement stopped booking. The main booker had
no such check, so the 01:00 pipeline could still book on a red
suite. These tests pin the same rule on book_main_slips.py, using
the one shared check in suite_gate.py: a fresh green record from
the repo checkout proceeds; red, missing, corrupt, stale over
twelve hours, future-dated, wrong run date, stale-tree,
unprovenanced and later-red-log states all stop booking before
any code is minted, and --force and --fallback never override.
Dry-run stays ungated, exactly as in the early booker, because it
mints nothing.
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import book_early_slips  # noqa: E402
import book_main_slips as booker  # noqa: E402
import suite_gate  # noqa: E402

NOW = datetime(2026, 12, 24, 0, 30, tzinfo=timezone.utc)
REPO_SUITE = FILES
STALE_SUITE = ("/home/hatch/workspace/goals/"
               "daily-oracle-report-pipeline/files")


def green_record(**over):
    rec = {"status": "PASS", "exit_code": 0, "run_date": "2026-12-24",
           "suite_dir": REPO_SUITE, "log": "main_suite.log",
           "ran_line": "Ran 7899 tests in 800s",
           "result_line": "OK (skipped=35)",
           "log_completed_at_utc": NOW.isoformat(),
           "recorded_at_utc": NOW.isoformat()}
    rec.update(suite_gate.suite_provenance(REPO_SUITE))
    rec["suite_log_sha256"] = hashlib.sha256(
        b"Ran 10 tests in 1s\nOK (skipped=35)\n").hexdigest()
    rec.update(over)
    return rec


class SuiteGateCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run = os.path.join(self.tmp.name, "2026-12-24")
        os.makedirs(self.run)

    def tearDown(self):
        self.tmp.cleanup()

    def write_record(self, rec):
        with open(os.path.join(self.run, "suite_result.json"),
                  "w", encoding="utf-8") as f:
            json.dump(rec, f)
        log_path = os.path.join(self.run, "main_suite.log")
        if True:  # bound suite log: green re-run overwrites
            with open(log_path, "w", encoding="utf-8") as f:
                f.write("Ran 10 tests in 1s\nOK (skipped=35)\n")
            completed = rec.get("log_completed_at_utc")
            try:
                stamp = datetime.fromisoformat(
                    completed).timestamp()
            except (TypeError, ValueError):
                stamp = NOW.timestamp()
            os.utime(log_path, (stamp, stamp))

    def write_log(self, name, text, mtime=None):
        path = os.path.join(self.run, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        if mtime is not None:
            os.utime(path, (mtime, mtime))
        return path

    def gate(self):
        return booker.evaluate_suite_gate(self.run, now=NOW)

    def run_booker(self, *argv):
        return subprocess.run(
            [sys.executable,
             os.path.join(FILES, "book_main_slips.py"),
             "--run-dir", self.run, *argv],
            capture_output=True, text=True, timeout=120)


class TestSharedCheck(SuiteGateCase):
    def test_both_bookers_use_the_one_shared_check(self):
        # One implementation, so the two passes cannot drift into
        # different stop rules.
        self.assertIs(booker.evaluate_suite_gate,
                      suite_gate.evaluate_suite_gate)
        self.assertIs(book_early_slips.evaluate_suite_gate,
                      suite_gate.evaluate_suite_gate)
        self.assertIs(booker.suite_gate_or_stop,
                      suite_gate.suite_gate_or_stop)

    def test_shared_module_is_in_the_gate_manifest(self):
        with open(os.path.join(FILES, "gate_modules_manifest.json"),
                  encoding="utf-8") as f:
            manifest = json.load(f)
        names = manifest["modules"] + manifest["import_closure"]
        self.assertEqual(names.count("suite_gate.py"), 1)


class TestGateVerdicts(SuiteGateCase):
    def test_fresh_green_record_proceeds(self):
        self.write_record(green_record())
        allowed, reasons = self.gate()
        self.assertTrue(allowed, reasons)

    def test_red_record_stops(self):
        self.write_record(green_record(
            status="FAIL", exit_code=1,
            result_line="FAILED (failures=27, errors=73, skipped=35)"))
        allowed, reasons = self.gate()
        self.assertFalse(allowed)
        self.assertIn("red suite stops booking", " ".join(reasons))

    def test_missing_record_stops_and_names_red_log(self):
        self.write_log("main_suite.log",
                       "Ran 7899 tests\n"
                       "FAILED (failures=27, errors=73, skipped=35)\n")
        allowed, reasons = self.gate()
        self.assertFalse(allowed)
        joined = " ".join(reasons)
        self.assertIn("never recorded", joined)
        self.assertIn("FAILED (failures=27", joined)

    def test_corrupt_record_stops(self):
        with open(os.path.join(self.run, "suite_result.json"),
                  "w", encoding="utf-8") as f:
            f.write("{not json")
        allowed, reasons = self.gate()
        self.assertFalse(allowed)
        self.assertIn("unreadable", " ".join(reasons))

    def test_non_object_record_stops(self):
        with open(os.path.join(self.run, "suite_result.json"),
                  "w", encoding="utf-8") as f:
            f.write('["PASS"]')
        allowed, _ = self.gate()
        self.assertFalse(allowed)

    def test_stale_over_twelve_hours_record_stops(self):
        old = (NOW - timedelta(hours=12, minutes=1)).isoformat()
        self.write_record(green_record(recorded_at_utc=old))
        allowed, reasons = self.gate()
        self.assertFalse(allowed)
        self.assertIn("stale", " ".join(reasons))

    def test_future_record_stops(self):
        future = (NOW + timedelta(hours=1)).isoformat()
        self.write_record(green_record(recorded_at_utc=future))
        allowed, reasons = self.gate()
        self.assertFalse(allowed)
        self.assertIn("future", " ".join(reasons))

    def test_wrong_run_date_record_stops(self):
        self.write_record(green_record(run_date="2026-12-23"))
        allowed, reasons = self.gate()
        self.assertFalse(allowed)
        self.assertIn("leftover", " ".join(reasons))

    def test_stale_live_tree_record_stops_even_when_green(self):
        self.write_record(green_record(suite_dir=STALE_SUITE))
        allowed, reasons = self.gate()
        self.assertFalse(allowed)
        self.assertIn("stale live tree", " ".join(reasons))

    def test_record_without_suite_provenance_stops(self):
        rec = green_record()
        del rec["suite_dir"]
        self.write_record(rec)
        allowed, reasons = self.gate()
        self.assertFalse(allowed)
        self.assertIn("cannot be proven", " ".join(reasons))

    def test_later_red_main_log_overrides_green_record(self):
        self.write_record(green_record())
        self.write_log("main_suite.log", "FAILED (failures=1)\n",
                       mtime=NOW.timestamp() + 600)
        allowed, reasons = self.gate()
        self.assertFalse(allowed)
        self.assertIn("later red result", " ".join(reasons))

    def test_later_red_early_log_overrides_green_record(self):
        # Both passes share the dated run folder, so a red log
        # from either pass after the green record stops booking.
        self.write_record(green_record())
        self.write_log("early_suite.log", "FAILED (failures=1)\n",
                       mtime=NOW.timestamp() + 600)
        allowed, reasons = self.gate()
        self.assertFalse(allowed)
        self.assertIn("later red result", " ".join(reasons))

    def test_older_red_log_then_fresh_green_proceeds(self):
        self.write_log("main_suite.log",
                       "FAILED (failures=27, errors=73)\n",
                       mtime=NOW.timestamp() - 3600)
        self.write_record(green_record())
        allowed, reasons = self.gate()
        self.assertTrue(allowed, reasons)


class TestBookingPath(SuiteGateCase):
    """The real main booker command line in a synthetic run folder.

    No network is reached: the gate stops before any board work,
    binding or minting, and the green case stops at the board
    stage because the synthetic folder holds no slips.json.
    """

    def assert_nothing_minted(self):
        for name in ("codes.json", "booking_2026-12-24.json",
                     "booking_2026-12-24_journal.json"):
            self.assertFalse(
                os.path.exists(os.path.join(self.run, name)), name)

    def test_red_suite_stops_booking_and_mints_nothing(self):
        self.write_record(green_record(
            status="FAIL", exit_code=1,
            log_completed_at_utc=datetime.now(
                timezone.utc).isoformat(),
            recorded_at_utc=datetime.now(timezone.utc).isoformat(),
            result_line="FAILED (failures=27, errors=73)"))
        proc = self.run_booker("--book", "--fallback")
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertIn("suite gate: STOP", proc.stdout)
        self.assertIn("red suite stops booking", proc.stdout)
        self.assert_nothing_minted()

    def test_missing_suite_record_stops_even_with_force(self):
        proc = self.run_booker("--book", "--fallback", "--force")
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertIn("never recorded", proc.stdout)
        self.assert_nothing_minted()

    def test_fresh_green_suite_passes_then_composition_refuses(self):
        self.write_record(green_record(
            log_completed_at_utc=datetime.now(
                timezone.utc).isoformat(),
            recorded_at_utc=datetime.now(timezone.utc).isoformat()))
        proc = self.run_booker("--book", "--fallback")
        # The suite gate passes on the fresh green record. The
        # release gate composition then refuses by name,
        # because this synthetic folder carries no governing
        # release, checklist or Arbiter record on one
        # generation, and a suite pass alone must never book.
        self.assertIn("suite gate: PASS", proc.stdout)
        self.assertEqual(proc.returncode, 2,
                         proc.stdout + proc.stderr)
        self.assertIn("release gate composition", proc.stdout)
        self.assertIn("release_gate.json is missing", proc.stdout)
        self.assert_nothing_minted()

    def test_dry_run_is_not_gated(self):
        # Mirror the early booker: dry-run mints nothing, so a red
        # suite record does not stop it. The synthetic folder has
        # no slips.json, so the board stage fails after the point
        # where the gate would have printed its stop.
        self.write_record(green_record(
            status="FAIL", exit_code=1,
            log_completed_at_utc=datetime.now(
                timezone.utc).isoformat(),
            recorded_at_utc=datetime.now(timezone.utc).isoformat(),
            result_line="FAILED (failures=27, errors=73)"))
        proc = self.run_booker("--dry-run")
        self.assertNotIn("suite gate: STOP", proc.stdout)
        self.assert_nothing_minted()

    def test_suite_gate_cli_and_record_cli(self):
        self.write_log("main_suite.log",
                       "Ran 7899 tests\n"
                       "FAILED (failures=27, errors=73)\n")
        proc = self.run_booker(
            "--record-suite-log", "main_suite.log",
            "--suite-exit-code", "1", "--suite-dir", REPO_SUITE)
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        proc = self.run_booker("--suite-gate")
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.write_log("main_suite.log",
                       "Ran 7899 tests\nOK (skipped=35)\n")
        proc = self.run_booker(
            "--record-suite-log", "main_suite.log",
            "--suite-exit-code", "0", "--suite-dir", REPO_SUITE)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("suite gate: PASS", proc.stdout)
        proc = self.run_booker("--suite-gate")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_suite_gate_module_cli(self):
        # The main pipeline cron runs this command immediately
        # before its booking step, so its exit code is the stop.
        proc = subprocess.run(
            [sys.executable, os.path.join(FILES, "suite_gate.py"),
             "--run-dir", self.run, "--suite-gate"],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.write_record(green_record(
            log_completed_at_utc=datetime.now(
                timezone.utc).isoformat(),
            recorded_at_utc=datetime.now(timezone.utc).isoformat()))
        proc = subprocess.run(
            [sys.executable, os.path.join(FILES, "suite_gate.py"),
             "--run-dir", self.run, "--suite-gate"],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
