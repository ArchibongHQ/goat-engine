"""Suite stop rule for early booking (23 Dec 2026).

That night the regression suite ran in the stale live tree and
finished red (7,899 tests, 27 failures, 73 errors), yet nothing in
code consumed the result: the stop lived only in cron prose and the
operator's judgement. These tests pin the mechanical rule now in
book_early_slips.py: a fresh green record from the repo checkout
proceeds; red, missing, corrupt, stale, wrong-date, stale-tree and
later-red-log states all stop booking before any code is minted.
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

import book_early_slips as booker  # noqa: E402
import suite_gate  # noqa: E402

NOW = datetime(2026, 12, 23, 22, 30, tzinfo=timezone.utc)
REPO_SUITE = FILES
STALE_SUITE = ("/home/hatch/workspace/goals/"
               "daily-oracle-report-pipeline/files")


def green_record(**over):
    rec = {"status": "PASS", "exit_code": 0, "run_date": "2026-12-24",
           "suite_dir": REPO_SUITE, "log": "early_suite.log",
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
        log_path = os.path.join(self.run, "early_suite.log")
        if True:  # bound suite log: green re-run overwrites
            with open(log_path, "w", encoding="utf-8") as f:
                f.write("Ran 10 tests in 1s\nOK (skipped=35)\n")
            completed = rec.get("log_completed_at_utc")
            try:
                stamp = datetime.fromisoformat(
                    str(completed).replace(
                        "Z", "+00:00")).timestamp()
            except (TypeError, ValueError):
                stamp = NOW.timestamp()
            os.utime(log_path, (stamp, stamp))

    def write_log(self, text, mtime=None):
        path = os.path.join(self.run, "early_suite.log")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        stamp = NOW.timestamp() if mtime is None else mtime
        os.utime(path, (stamp, stamp))
        return path

    def gate(self):
        return booker.evaluate_suite_gate(self.run, now=NOW)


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
        self.write_log("Ran 7899 tests\n"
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
        allowed, _ = self.gate()
        self.assertFalse(allowed)

    def test_stale_record_stops(self):
        old = (NOW - timedelta(hours=13)).isoformat()
        self.write_record(green_record(recorded_at_utc=old))
        allowed, reasons = self.gate()
        self.assertFalse(allowed)
        self.assertIn("stale", " ".join(reasons))

    def test_future_record_stops(self):
        future = (NOW + timedelta(hours=1)).isoformat()
        self.write_record(green_record(recorded_at_utc=future))
        allowed, _ = self.gate()
        self.assertFalse(allowed)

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

    def test_later_red_log_overrides_green_record(self):
        self.write_record(green_record())
        self.write_log("FAILED (failures=1)\n",
                       mtime=NOW.timestamp() + 600)
        allowed, reasons = self.gate()
        self.assertFalse(allowed)
        self.assertIn("later red result", " ".join(reasons))

    def test_older_red_log_then_fresh_green_proceeds(self):
        # Restart proof: red run, fix, green re-run recorded after
        # the red log. The fresh green record is the later truth.
        self.write_log("FAILED (failures=27, errors=73)\n",
                       mtime=NOW.timestamp() - 3600)
        self.write_record(green_record())
        allowed, reasons = self.gate()
        self.assertTrue(allowed, reasons)


class TestRecordFromLog(SuiteGateCase):
    def test_red_log_records_fail(self):
        log = self.write_log(
            "Ran 7899 tests in 834s\n"
            "FAILED (failures=27, errors=73, skipped=35)\n")
        rec = booker.record_suite_result(
            self.run, log, 1, REPO_SUITE, now=NOW)
        self.assertEqual(rec["status"], "FAIL")
        self.assertFalse(self.gate()[0])

    def test_green_log_records_pass_and_proceeds(self):
        log = self.write_log("Ran 7899 tests in 800s\n"
                             "OK (skipped=35)\n")
        rec = booker.record_suite_result(
            self.run, log, 0, REPO_SUITE, now=NOW)
        self.assertEqual(rec["status"], "PASS")
        self.assertTrue(self.gate()[0])

    def test_ok_line_with_nonzero_exit_never_records_green(self):
        log = self.write_log("Ran 10 tests\nOK\n")
        rec = booker.record_suite_result(
            self.run, log, 124, REPO_SUITE, now=NOW)
        self.assertEqual(rec["status"], "FAIL")

    def test_missing_log_records_fail(self):
        rec = booker.record_suite_result(
            self.run, os.path.join(self.run, "nope.log"), 0,
            REPO_SUITE, now=NOW)
        self.assertEqual(rec["status"], "FAIL")


class TestBookingPath(SuiteGateCase):
    """The real booker CLI in a temp run folder; no network is
    reached because the gate stops first, and the green case has
    no slips to bind."""

    def run_booker(self, *argv):
        env = dict(os.environ, GOAT_RUN_DIR=self.run)
        return subprocess.run(
            [sys.executable,
             os.path.join(FILES, "book_early_slips.py"), *argv],
            capture_output=True, text=True, env=env, timeout=60)

    def write_slips(self, slips):
        with open(os.path.join(self.run, "early_slips.json"),
                  "w", encoding="utf-8") as f:
            json.dump({"slips": slips}, f)

    def test_red_suite_stops_booking_and_mints_nothing(self):
        self.write_slips([{"name": "Overnight", "combined_odds": 2.0,
                           "legs": [{"eventId": "sr:match:1"}]}])
        self.write_record(green_record(
            status="FAIL", exit_code=1,
            recorded_at_utc=datetime.now(timezone.utc).isoformat(),
            result_line="FAILED (failures=27, errors=73)"))
        proc = self.run_booker("--book")
        self.assertEqual(proc.returncode, 2, proc.stdout)
        self.assertIn("suite gate: STOP", proc.stdout)
        self.assertFalse(os.path.exists(
            os.path.join(self.run, "early_codes.json")))
        self.assertFalse(os.path.exists(
            os.path.join(self.run, "early_booking_journal.json")))

    def test_missing_suite_record_stops_booking(self):
        self.write_slips([])
        proc = self.run_booker("--book", "--force")
        self.assertEqual(proc.returncode, 2, proc.stdout)
        self.assertIn("never recorded", proc.stdout)

    def test_fresh_green_suite_lets_booking_proceed(self):
        # Lane 112: a green suite alone no longer books. The
        # early governing set must agree on one generation and
        # one board fingerprint before the booker proceeds.
        # The slip carries no legs, so nothing binds or mints.
        import board_generation
        generation = "early-suite-gate-gen"
        leg = {"eventId": "sr:match:1", "home": "Home FC",
               "away": "Away FC",
               "kickoff_wat": "2026-12-24T02:00",
               "market": "Over/Under", "specifier": "total=2.5",
               "outcome": "Over 2.5", "market_id": "18",
               "bookAs": {"market_name": "Over/Under",
                          "specifier": "total=2.5",
                          "selection_desc": "Over 2.5"},
               "odds": 1.9}
        verdicts = {"generation_id": generation,
                    "verdicts": [dict(leg, verdict="SELECTION")]}
        # The fingerprint needs a real leg, carried as a
        # single the early booker does not bind, so the gate
        # proof runs with no live binding and nothing mints.
        slips = {"generation_id": generation,
                 "slips": [{"category": "overnight",
                            "name": "Overnight", "legs": [],
                            "singles": [{
                                "category": "single",
                                "legs": [leg]}]}]}
        for name, doc in (("early_verdicts.json", verdicts),
                          ("early_slips.json", slips)):
            with open(os.path.join(self.run, name), "w",
                      encoding="utf-8") as f:
                json.dump(doc, f)
        fingerprint = board_generation.board_content_fingerprint(
            verdicts, slips)

        def sha(name):
            with open(os.path.join(self.run, name), "rb") as f:
                return hashlib.sha256(f.read()).hexdigest()

        pending = {"book-buffer", "book-live", "book-verify",
                   "postbook-quality", "rep-deliver",
                   "wa-deliver"}
        with open(os.path.join(FILES, "run_checklist.json"),
                  encoding="utf-8") as f:
            template = json.load(f)
        checklist_items = [{
            "id": item["id"], "blocking": item["blocking"],
            "status": ("PENDING" if item["id"] in pending
                       else "PASS"),
            "evidence": "fixture evidence",
        } for item in template["items"]]
        checklist_summary = {"PASS": 0, "FAIL": 0, "WARN": 0,
                             "N/A": 0, "PENDING": 0}
        for item in checklist_items:
            checklist_summary[item["status"]] += 1
        with open(os.path.join(
                self.run, "early_checklist_prebooking.json"),
                "w", encoding="utf-8") as f:
            json.dump({
                "generation_id": generation,
                "board_content_fingerprint": fingerprint,
                "checklist_pass": "pre-booking",
                "validator_exit": 0, "verifier_exit": 0,
                "verifier_result": "PASS",
                "final_gate": {"final": True,
                               "pass": "pre-booking",
                               "blocked": False,
                               "nonblocking_fails": [],
                               "ship_with_fail_reason": None},
                "summary": checklist_summary,
                "board_fingerprint": {
                    "verdicts": {
                        "file": "early_verdicts.json",
                        "sha256": sha("early_verdicts.json")},
                    "slips": {
                        "file": "early_slips.json",
                        "sha256": sha("early_slips.json")}},
                "items": checklist_items}, f)
        with open(os.path.join(
                self.run, "early_arbiter_record.json"),
                "w", encoding="utf-8") as f:
            json.dump({
                "generation_id": generation, "withheld": False,
                "booking_allowed": True,
                "board_content_fingerprint": fingerprint,
                "summary": {"judge_present_class_census": {
                    "schema": "arbiter-judge-present-class-census-v2",
                    "present_classes": ["disagreement"],
                    "distinct_decided_fixtures": 3, "model_decided": 3,
                    "minimum_three_met": True, "degraded": 0,
                    "uncovered_names": [],
                    "gap_class": "audit_absence_only",
                    "ruling_coverable": True,
                    "non_audit_present_class_proof_met": True}},
                "board_verification": {
                    "ok": True, "withheld": False,
                    "booking_allowed": True,
                    "failures": []}}, f)
        fresh = datetime.now(timezone.utc).isoformat()
        self.write_record(green_record(
            generation_id=generation,
            board_content_fingerprint=fingerprint,
            log_completed_at_utc=fresh,
            recorded_at_utc=fresh))
        # Executing head binding: run folder copy of the
        # release record, digest bound to executing files.
        prov = suite_gate.suite_provenance(REPO_SUITE)
        with open(os.path.join(self.run, "release_sha.json"),
                  "w", encoding="utf-8") as f:
            json.dump({"sha": prov["repo_head"],
                       "manifest_digest": prov["manifest_digest"],
                       "recorded_at": fresh}, f)
        proc = self.run_booker("--book")
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("suite gate: PASS", proc.stdout)
        self.assertTrue(os.path.exists(
            os.path.join(self.run, "early_codes.json")))

    def test_suite_gate_cli_and_record_cli(self):
        fresh = datetime.now(timezone.utc).timestamp()
        self.write_log("Ran 7899 tests\n"
                       "FAILED (failures=27, errors=73)\n",
                       mtime=fresh)
        proc = self.run_booker(
            "--record-suite-log", "early_suite.log",
            "--suite-exit-code", "1", "--suite-dir", REPO_SUITE)
        self.assertEqual(proc.returncode, 2, proc.stdout)
        proc = self.run_booker("--suite-gate")
        self.assertEqual(proc.returncode, 2, proc.stdout)
        self.write_log("Ran 7899 tests\nOK (skipped=35)\n",
                       mtime=datetime.now(
                           timezone.utc).timestamp())
        proc = self.run_booker(
            "--record-suite-log", "early_suite.log",
            "--suite-exit-code", "0", "--suite-dir", REPO_SUITE)
        self.assertEqual(proc.returncode, 0, proc.stdout)


if __name__ == "__main__":
    unittest.main()
