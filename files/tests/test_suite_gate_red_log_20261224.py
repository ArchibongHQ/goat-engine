"""Suite gate red log naming gap (24 Dec 2026).

The gate read only early_suite.log and main_suite.log, so a newer
red main_regression_suite.log beside a green record was invisible
and could not stop booking. These tests pin the wider rule: any
suite log in the top of the run folder, written after the green
record, stops booking when it is red or corrupt, and never stops
booking when it is green, older than the record, a backup or
preserved copy, or nested in a subfolder.
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import suite_gate  # noqa: E402

NOW = datetime(2026, 12, 24, 1, 0, tzinfo=timezone.utc)
REPO_SUITE = FILES
RED = "Ran 7899 tests in 800s\nFAILED (failures=3, errors=1)\n"
GREEN = "Ran 7899 tests in 800s\nOK (skipped=35)\n"


def green_record(**over):
    rec = {"status": "PASS", "exit_code": 0, "run_date": "2026-12-24",
           "suite_dir": REPO_SUITE, "log": "main_suite.log",
           "ran_line": "Ran 7899 tests in 800s",
           "result_line": "OK (skipped=35)",
           "log_completed_at_utc": NOW.isoformat(),
           "recorded_at_utc": NOW.isoformat()}
    rec.update(suite_gate.suite_provenance(REPO_SUITE))
    rec["suite_log_sha256"] = hashlib.sha256(GREEN.encode()).hexdigest()
    rec.update(over)
    return rec


class RedLogCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run = os.path.join(self.tmp.name, "2026-12-24")
        os.makedirs(self.run)
        with open(os.path.join(self.run, "suite_result.json"),
                  "w", encoding="utf-8") as f:
            json.dump(green_record(), f)
        log_path = os.path.join(self.run, "main_suite.log")
        with open(log_path, "w", encoding="utf-8") as f:
            f.write(GREEN)
        stamp = NOW.timestamp()
        os.utime(log_path, (stamp, stamp))

    def tearDown(self):
        self.tmp.cleanup()

    def write_log(self, name, text, offset=600):
        path = os.path.join(self.run, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        mtime = NOW.timestamp() + offset
        os.utime(path, (mtime, mtime))
        return path

    def gate(self):
        return suite_gate.evaluate_suite_gate(self.run, now=NOW)


class TestNewerLogsAfterGreenRecord(RedLogCase):
    def test_red_main_regression_log_after_green_stops_and_is_named(self):
        self.write_log("main_regression_suite.log", RED)
        allowed, reasons = self.gate()
        self.assertFalse(allowed)
        joined = " ".join(reasons)
        self.assertIn("main_regression_suite.log", joined)
        self.assertIn("FAILED (failures=3", joined)
        self.assertIn("later red result", joined)

    def test_red_generic_suite_log_after_green_stops(self):
        self.write_log("closing_regression_suite.log", RED)
        allowed, reasons = self.gate()
        self.assertFalse(allowed)
        self.assertIn("closing_regression_suite.log",
                      " ".join(reasons))

    def test_red_numbered_suite_log_after_green_stops(self):
        self.write_log("full_suite2.log", RED)
        allowed, reasons = self.gate()
        self.assertFalse(allowed)
        self.assertIn("full_suite2.log", " ".join(reasons))

    def test_red_plain_suite_log_after_green_stops(self):
        self.write_log("suite.log", RED)
        allowed, reasons = self.gate()
        self.assertFalse(allowed)
        self.assertIn("suite.log", " ".join(reasons))

    def test_existing_two_names_still_stop(self):
        for name in ("early_suite.log", "main_suite.log"):
            with self.subTest(name=name):
                path = self.write_log(name, RED)
                allowed, reasons = self.gate()
                self.assertFalse(allowed)
                self.assertIn(name, " ".join(reasons))
                os.remove(path)

    def test_green_regression_log_after_green_does_not_stop(self):
        self.write_log("main_regression_suite.log", GREEN)
        allowed, reasons = self.gate()
        self.assertTrue(allowed, reasons)

    def test_old_red_regression_log_before_green_does_not_stop(self):
        self.write_log("main_regression_suite.log", RED, offset=-3600)
        allowed, reasons = self.gate()
        self.assertTrue(allowed, reasons)

    def test_corrupt_newer_regression_log_fails_closed_and_is_named(self):
        # A truncated log has a Ran line but no result line, so
        # nobody can prove that run finished green.
        self.write_log("main_regression_suite.log",
                       "Ran 7899 tests in 12s\n")
        allowed, reasons = self.gate()
        self.assertFalse(allowed)
        joined = " ".join(reasons)
        self.assertIn("main_regression_suite.log", joined)
        self.assertIn("corrupt", joined)

    def test_empty_newer_suite_log_fails_closed(self):
        self.write_log("main_regression_suite.log", "")
        allowed, reasons = self.gate()
        self.assertFalse(allowed)
        self.assertIn("main_regression_suite.log",
                      " ".join(reasons))

    def test_old_corrupt_log_before_green_does_not_stop(self):
        self.write_log("main_regression_suite.log", "garbage\n",
                       offset=-3600)
        allowed, reasons = self.gate()
        self.assertTrue(allowed, reasons)

    def test_uppercase_suite_log_name_red_after_green_stops(self):
        self.write_log("MAIN_REGRESSION_SUITE.LOG", RED)
        allowed, reasons = self.gate()
        self.assertFalse(allowed)
        self.assertIn("MAIN_REGRESSION_SUITE.LOG",
                      " ".join(reasons))

    def test_symlink_inside_run_folder_to_red_log_stops(self):
        target = self.write_log("target.log", RED)
        link = os.path.join(self.run, "main_regression_suite.log")
        try:
            os.symlink(target, link)
        except (OSError, NotImplementedError):
            self.skipTest("symbolic links are not available here")
        allowed, reasons = self.gate()
        self.assertFalse(allowed)
        self.assertIn("main_regression_suite.log",
                      " ".join(reasons))


class TestAppendedAndLookalikeResults(RedLogCase):
    def test_green_then_unfinished_second_run_stops_and_is_named(self):
        # A re-run appended to the same log file: the first run
        # finished green, the second run started and never wrote
        # a result, so the earlier green must not hide it.
        self.write_log("main_regression_suite.log",
                       GREEN + "Ran 7899 tests in 12s\n")
        allowed, reasons = self.gate()
        self.assertFalse(allowed)
        joined = " ".join(reasons)
        self.assertIn("main_regression_suite.log", joined)
        self.assertIn("corrupt", joined)

    def test_oklahoma_after_ran_is_not_green_and_stops(self):
        # A line that merely starts with the letters OK is not a
        # unittest result line.
        self.write_log("main_regression_suite.log",
                       "Ran 7899 tests in 12s\nOKLAHOMA\n")
        allowed, reasons = self.gate()
        self.assertFalse(allowed)
        joined = " ".join(reasons)
        self.assertIn("main_regression_suite.log", joined)
        self.assertIn("corrupt", joined)

    def test_green_then_finished_green_second_run_does_not_stop(self):
        self.write_log("main_regression_suite.log", GREEN + GREEN)
        allowed, reasons = self.gate()
        self.assertTrue(allowed, reasons)

    def test_plain_ok_without_skipped_count_does_not_stop(self):
        self.write_log("main_regression_suite.log",
                       "Ran 10 tests in 1s\nOK\n")
        allowed, reasons = self.gate()
        self.assertTrue(allowed, reasons)

    def test_recorder_refuses_appended_truncated_log(self):
        path = self.write_log(
            "main_regression_suite.log",
            GREEN + "Ran 7899 tests in 12s\n", offset=-600)
        rec = suite_gate.record_suite_result(
            self.run, path, 0, REPO_SUITE, now=NOW)
        self.assertEqual(rec["status"], "FAIL")
        self.assertIsNone(rec["result_line"])

    def test_recorder_refuses_oklahoma(self):
        path = self.write_log(
            "main_regression_suite.log",
            "Ran 7899 tests in 12s\nOKLAHOMA\n", offset=-600)
        rec = suite_gate.record_suite_result(
            self.run, path, 0, REPO_SUITE, now=NOW)
        self.assertEqual(rec["status"], "FAIL")
        self.assertIsNone(rec["result_line"])


class TestIgnoredCopies(RedLogCase):
    def test_backup_suffix_red_log_does_not_stop(self):
        self.write_log("main_regression_suite.log.bak", RED)
        self.write_log("main_suite.log.preserved", RED)
        allowed, reasons = self.gate()
        self.assertTrue(allowed, reasons)

    def test_preserved_and_backup_named_copies_do_not_stop(self):
        self.write_log("preserved_main_regression_suite.log", RED)
        self.write_log("main_regression_backup_suite.log", RED)
        allowed, reasons = self.gate()
        self.assertTrue(allowed, reasons)

    def test_nested_red_log_does_not_stop(self):
        self.write_log(os.path.join("nested",
                                    "main_regression_suite.log"),
                       RED)
        allowed, reasons = self.gate()
        self.assertTrue(allowed, reasons)

    def test_non_suite_log_red_does_not_stop(self):
        self.write_log("pipeline.log", RED)
        self.write_log("main_regression.log", RED)
        allowed, reasons = self.gate()
        self.assertTrue(allowed, reasons)

    def test_symlink_to_outside_red_log_fails_closed_and_is_named(self):
        outside = os.path.join(self.tmp.name, "outside.log")
        with open(outside, "w", encoding="utf-8") as f:
            f.write(RED)
        link = os.path.join(self.run, "main_regression_suite.log")
        try:
            os.symlink(outside, link)
        except (OSError, NotImplementedError):
            self.skipTest("symbolic links are not available here")
        mtime = NOW.timestamp() + 600
        os.utime(link, (mtime, mtime), follow_symlinks=False)
        allowed, reasons = self.gate()
        self.assertFalse(allowed)
        joined = " ".join(reasons)
        self.assertIn("main_regression_suite.log", joined)
        self.assertIn("outside the run folder", joined)

    def test_broken_symlink_suite_log_fails_closed(self):
        link = os.path.join(self.run, "main_regression_suite.log")
        try:
            os.symlink(os.path.join(self.run, "missing.log"), link)
        except (OSError, NotImplementedError):
            self.skipTest("symbolic links are not available here")
        mtime = NOW.timestamp() + 600
        os.utime(link, (mtime, mtime), follow_symlinks=False)
        allowed, reasons = self.gate()
        self.assertFalse(allowed)
        self.assertIn("main_regression_suite.log",
                      " ".join(reasons))




class TestCanonicalLogCommandLine(RedLogCase):
    def test_record_then_gate_then_newer_red_stops(self):
        # The canonical regression log name records and gates
        # through the command line the pipeline cron runs.
        log = os.path.join(self.run, "main_regression_suite.log")
        with open(log, "w", encoding="utf-8") as f:
            # Distinct bytes from the set-up record: recording
            # the same log bytes twice now refuses by design,
            # because it would launder freshness and identity.
            f.write(GREEN.replace("800s", "801s"))
        proc = subprocess.run(
            [sys.executable, os.path.join(FILES, "suite_gate.py"),
             "--run-dir", self.run,
             "--record-suite-log", "main_regression_suite.log",
             "--suite-exit-code", "0", "--suite-dir", REPO_SUITE],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0,
                         proc.stdout + proc.stderr)
        self.assertIn("suite gate: PASS", proc.stdout)
        with open(log, "w", encoding="utf-8") as f:
            f.write(RED)
        newer = os.path.getmtime(
            os.path.join(self.run, "suite_result.json")) + 600
        os.utime(log, (newer, newer))
        proc = subprocess.run(
            [sys.executable, os.path.join(FILES, "suite_gate.py"),
             "--run-dir", self.run, "--suite-gate"],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 2,
                         proc.stdout + proc.stderr)
        self.assertIn("main_regression_suite.log", proc.stdout)


class TestRealUnittestResultGrammar(RedLogCase):
    # The unittest runner appends skipped, expected failures and
    # unexpected successes counts, in that order, to either word.
    # Every form it can really print must read green or red as
    # printed, never corrupt.
    def record(self, text):
        path = self.write_log("main_regression_suite.log", text,
                              offset=-600)
        return suite_gate.record_suite_result(
            self.run, path, 0, REPO_SUITE, now=NOW)

    def test_ok_expected_failures_forms_record_pass(self):
        for result in ("OK (expected failures=1)",
                       "OK (skipped=1, expected failures=1)"):
            with self.subTest(result=result):
                rec = self.record(
                    f"Ran 5 tests in 1.000s\n{result}\n")
                self.assertEqual(rec["status"], "PASS")
                self.assertEqual(rec["result_line"], result)

    def test_failed_real_forms_read_red_and_stop(self):
        for result in (
                "FAILED (errors=2, skipped=3, expected failures=1)",
                "FAILED (failures=1, errors=2, skipped=3, "
                "expected failures=1, unexpected successes=1)",
                "FAILED (unexpected successes=1)",
                "FAILED (skipped=1, unexpected successes=1)"):
            with self.subTest(result=result):
                self.write_log("main_regression_suite.log",
                               f"Ran 5 tests in 1.000s\n{result}\n")
                allowed, reasons = self.gate()
                self.assertFalse(allowed)
                joined = " ".join(reasons)
                self.assertIn("main_regression_suite.log", joined)
                self.assertIn(result, joined)
                self.assertIn("later red result", joined)

    def test_failed_without_a_failure_count_is_corrupt(self):
        # The runner never prints FAILED carrying only skipped or
        # expected failure counts, so those forms prove nothing.
        for result in ("FAILED (skipped=1)",
                       "FAILED (expected failures=1)",
                       "FAILED (expected failures=1, skipped=1)"):
            with self.subTest(result=result):
                self.write_log("main_regression_suite.log",
                               f"Ran 5 tests in 1.000s\n{result}\n")
                allowed, reasons = self.gate()
                self.assertFalse(allowed)
                self.assertIn("corrupt", " ".join(reasons))

    def test_no_tests_ran_stays_corrupt_and_records_fail(self):
        # An empty suite proves nothing, on purpose.
        text = "Ran 0 tests in 0.000s\nNO TESTS RAN\n"
        self.write_log("main_regression_suite.log", text)
        allowed, reasons = self.gate()
        self.assertFalse(allowed)
        self.assertIn("corrupt", " ".join(reasons))
        rec = self.record(text)
        self.assertEqual(rec["status"], "FAIL")


class TestResultNeedsRealRanLine(RedLogCase):
    def record(self, text):
        path = self.write_log("main_regression_suite.log", text,
                              offset=-600)
        return suite_gate.record_suite_result(
            self.run, path, 0, REPO_SUITE, now=NOW)

    def test_ok_alone_is_corrupt_and_records_fail(self):
        self.write_log("main_regression_suite.log", "OK\n")
        allowed, reasons = self.gate()
        self.assertFalse(allowed)
        joined = " ".join(reasons)
        self.assertIn("main_regression_suite.log", joined)
        self.assertIn("corrupt", joined)
        rec = self.record("OK\n")
        self.assertEqual(rec["status"], "FAIL")
        self.assertIsNone(rec["result_line"])

    def test_ran_away_then_ok_is_corrupt_and_records_fail(self):
        text = "Ran away\nOK\n"
        self.write_log("main_regression_suite.log", text)
        allowed, reasons = self.gate()
        self.assertFalse(allowed)
        self.assertIn("corrupt", " ".join(reasons))
        rec = self.record(text)
        self.assertEqual(rec["status"], "FAIL")
        self.assertIsNone(rec["result_line"])

    def test_result_before_first_ran_line_never_counts(self):
        text = "OK\nRan 5 tests in 1.000s\n"
        self.write_log("main_regression_suite.log", text)
        allowed, reasons = self.gate()
        self.assertFalse(allowed)
        self.assertIn("corrupt", " ".join(reasons))
        rec = self.record(text)
        self.assertEqual(rec["status"], "FAIL")
        self.assertIsNone(rec["result_line"])

    def test_ran_zero_tests_then_ok_is_corrupt(self):
        # The runner prints NO TESTS RAN for an empty run, never
        # OK, so this pairing is not a real green result.
        self.write_log("main_regression_suite.log",
                       "Ran 0 tests in 0.000s\nOK\n")
        allowed, reasons = self.gate()
        self.assertFalse(allowed)
        self.assertIn("corrupt", " ".join(reasons))

    def test_failed_alone_still_reads_red_and_stops(self):
        # Red needs no proven run: reading it as red can only
        # stop booking, never open it.
        self.write_log("main_regression_suite.log",
                       "FAILED (failures=1)\n")
        allowed, reasons = self.gate()
        self.assertFalse(allowed)
        joined = " ".join(reasons)
        self.assertIn("main_regression_suite.log", joined)
        self.assertIn("later red result", joined)

    def test_single_test_ran_line_then_ok_records_pass(self):
        rec = self.record("Ran 1 test in 0.001s\nOK\n")
        self.assertEqual(rec["status"], "PASS")
        self.assertEqual(rec["ran_line"], "Ran 1 test in 0.001s")


class TestMissingRecordNamesDiscoveredLog(RedLogCase):
    def test_missing_record_names_red_regression_log(self):
        os.remove(os.path.join(self.run, "suite_result.json"))
        self.write_log("main_regression_suite.log", RED)
        allowed, reasons = self.gate()
        self.assertFalse(allowed)
        joined = " ".join(reasons)
        self.assertIn("never recorded", joined)
        self.assertIn("main_regression_suite.log", joined)
        self.assertIn("FAILED (failures=3", joined)


if __name__ == "__main__":
    unittest.main()
