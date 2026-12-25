"""Suite stop rule for the pipeline booker (23 Dec 2026).

The early booker gained a mechanical suite stop in commit
42ca09e9 and the legacy main booker gained the same shared check
in commit e9361ca5, but book_slips_api.py is the booker the
01:00 pipeline actually runs, and it had no check at all. A red
suite could therefore still mint codes on the main board. These
tests pin the one shared check from suite_gate.py on the
pipeline booker: a fresh green record from the repo checkout
proceeds, and red, missing, corrupt, non-object, stale over
twelve hours, future-dated, wrong run date, stale-tree and
unprovenanced records, or a newer red early or main suite log,
all refuse with exit 2 before any live binding, share-code
request, journal write or minting. The force flag never
overrides. Dry-run, verify-codes and the lock-hold test mode
mint nothing, so they stay ungated, exactly as the early and
main bookers leave their dry runs ungated.
"""
import io
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import book_slips_api as booker  # noqa: E402
import suite_gate  # noqa: E402

REPO_SUITE = FILES
STALE_SUITE = ("/home/hatch/workspace/goals/"
               "daily-oracle-report-pipeline/files")


def green_record(**over):
    rec = {"status": "PASS", "exit_code": 0, "run_date": "2026-12-24",
           "suite_dir": REPO_SUITE, "log": "main_suite.log",
           "ran_line": "Ran 7899 tests in 800s",
           "result_line": "OK (skipped=35)",
           "recorded_at_utc":
               datetime.now(timezone.utc).isoformat()}
    rec.update(suite_gate.suite_provenance(REPO_SUITE))
    rec["suite_log_sha256"] = hashlib.sha256(
        b"Ran 10 tests in 1s\nOK (skipped=35)\n").hexdigest()
    rec.update(over)
    return rec


def red_record(**over):
    over.setdefault("status", "FAIL")
    over.setdefault("exit_code", 1)
    over.setdefault("result_line",
                    "FAILED (failures=27, errors=73, skipped=35)")
    return green_record(**over)


class PipelineSuiteGateCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.run = os.path.join(self.tmp.name, "2026-12-24")
        os.makedirs(self.run)
        self.out = os.path.join(self.tmp.name, "out")
        self._argv = sys.argv
        self.addCleanup(setattr, sys, "argv", self._argv)

    def write_record(self, rec):
        with open(os.path.join(self.run, "suite_result.json"),
                  "w", encoding="utf-8") as f:
            json.dump(rec, f)
        log_path = os.path.join(self.run, "main_suite.log")
        if True:  # bound suite log: green re-run overwrites
            with open(log_path, "w", encoding="utf-8") as f:
                f.write("Ran 10 tests in 1s\nOK (skipped=35)\n")
            stamp = datetime.now(timezone.utc).timestamp() - 60
            os.utime(log_path, (stamp, stamp))

    def write_raw_record(self, text):
        with open(os.path.join(self.run, "suite_result.json"),
                  "w", encoding="utf-8") as f:
            f.write(text)

    def write_log(self, name, text, mtime=None):
        path = os.path.join(self.run, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        if mtime is not None:
            os.utime(path, (mtime, mtime))
        return path

    def write_release_gate(self):
        with open(os.path.join(self.run, "release_gate.json"),
                  "w", encoding="utf-8") as f:
            json.dump({"passed": True}, f)

    def run_main(self, *argv):
        sys.argv = ["book_slips_api.py", "--run-dir", self.run,
                    "--out-dir", self.out, *argv]
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = booker.main()
        return rc, buf.getvalue()

    def run_cli(self, *argv):
        return subprocess.run(
            [sys.executable, os.path.join(FILES, "book_slips_api.py"),
             "--run-dir", self.run, "--out-dir", self.out, *argv],
            capture_output=True, text=True, timeout=120)

    def assert_nothing_written_or_minted(self):
        # A stopped run writes nothing: no output folder, no lock,
        # no journal, no booking file and no codes file. The
        # refusal reason is printed, mirroring the early and main
        # bookers, which also write no journal entry on a stop.
        self.assertFalse(os.path.exists(self.out), self.out)
        for name in ("booking.lock", "codes.json",
                     "booking_2026-12-24.json",
                     "booking_2026-12-24_journal.json"):
            self.assertFalse(
                os.path.exists(os.path.join(self.run, name)), name)

    def assert_book_refused(self, *argv):
        rc, out = self.run_main("--book", *argv)
        self.assertEqual(rc, 2, out)
        self.assertIn("suite gate: STOP", out)
        self.assert_nothing_written_or_minted()
        return out


class TestSharedCheck(PipelineSuiteGateCase):
    def test_pipeline_booker_uses_the_one_shared_check(self):
        # One implementation across all three bookers, so the
        # passes cannot drift into different stop rules.
        self.assertIs(booker.evaluate_suite_gate,
                      suite_gate.evaluate_suite_gate)
        self.assertIs(booker.suite_gate_or_stop,
                      suite_gate.suite_gate_or_stop)
        self.assertIs(booker.record_suite_result,
                      suite_gate.record_suite_result)

    def test_shared_module_is_in_the_gate_manifest_once(self):
        # book_slips_api.py is a manifest module, so its import
        # closure must carry suite_gate.py into live and into
        # every run folder, exactly once. The derived closure
        # itself is pinned by the withheld drift test file.
        with open(os.path.join(FILES, "gate_modules_manifest.json"),
                  encoding="utf-8") as f:
            manifest = json.load(f)
        self.assertIn("book_slips_api.py", manifest["modules"])
        names = manifest["modules"] + manifest["import_closure"]
        self.assertEqual(names.count("suite_gate.py"), 1)


class TestBookingRefusals(PipelineSuiteGateCase):
    """Every bad suite state refuses the real booking entry.

    No network is reached in any case: the gate sits before the
    output folder, the booking lock, the journal, the fixture
    listing and every share-code request.
    """

    def test_red_record_refuses_even_with_force(self):
        self.write_record(red_record())
        out = self.assert_book_refused("--force")
        self.assertIn("red suite stops booking", out)

    def test_missing_record_refuses_even_with_force(self):
        out = self.assert_book_refused("--force")
        self.assertIn("never recorded", out)

    def test_corrupt_record_refuses(self):
        self.write_raw_record("{not json")
        out = self.assert_book_refused()
        self.assertIn("unreadable", out)

    def test_non_object_record_refuses(self):
        self.write_raw_record('["PASS"]')
        out = self.assert_book_refused()
        self.assertIn("not a JSON object", out)

    def test_stale_over_twelve_hours_record_refuses(self):
        old = (datetime.now(timezone.utc)
               - timedelta(hours=12, minutes=1)).isoformat()
        self.write_record(green_record(recorded_at_utc=old))
        out = self.assert_book_refused()
        self.assertIn("stale", out)

    def test_future_record_refuses(self):
        future = (datetime.now(timezone.utc)
                  + timedelta(hours=1)).isoformat()
        self.write_record(green_record(recorded_at_utc=future))
        out = self.assert_book_refused()
        self.assertIn("future", out)

    def test_wrong_run_date_record_refuses(self):
        self.write_record(green_record(run_date="2026-12-23"))
        out = self.assert_book_refused()
        self.assertIn("leftover", out)

    def test_stale_live_tree_record_refuses_even_when_green(self):
        self.write_record(green_record(suite_dir=STALE_SUITE))
        out = self.assert_book_refused()
        self.assertIn("stale live tree", out)

    def test_record_without_suite_provenance_refuses(self):
        rec = green_record()
        del rec["suite_dir"]
        self.write_record(rec)
        out = self.assert_book_refused()
        self.assertIn("cannot be proven", out)

    def test_newer_red_suite_log_refuses(self):
        # Both passes share the dated run folder, so a red log
        # from either pass, written after the green record, is
        # the later truth and stops the pipeline booker too.
        for name in ("early_suite.log", "main_suite.log"):
            with self.subTest(log=name):
                recorded = (datetime.now(timezone.utc)
                            - timedelta(minutes=2))
                self.write_record(green_record(
                    recorded_at_utc=recorded.isoformat()))
                self.write_log(name, "FAILED (failures=1)\n",
                               mtime=datetime.now(
                                   timezone.utc).timestamp())
                out = self.assert_book_refused()
                self.assertIn("later red result", out)
                os.unlink(os.path.join(self.run, name))


class TestBookingProceedsAndUngatedModes(PipelineSuiteGateCase):
    def test_fresh_green_record_proceeds_past_gate(self):
        # The suite gate passes and booking moves to the next
        # stage. Since 25 Dec 2026 that next stage is the
        # release gate composition: a green suite record and a
        # passing release_gate.json alone never authorise
        # booking, so the synthetic folder, which holds no
        # checklist, Arbiter or generation records, stops there
        # with exit 2 before any listing fetch, binding or
        # minting. The suite gate itself must read PASS, never
        # STOP, proving the suite record opened its own gate.
        self.write_record(green_record())
        self.write_release_gate()
        sys.argv = ["book_slips_api.py", "--run-dir", self.run,
                    "--out-dir", self.out, "--book"]
        buf = io.StringIO()
        with redirect_stdout(buf):
            with self.assertRaises(SystemExit) as ctx:
                booker.main()
        self.assertEqual(ctx.exception.code, 2)
        self.assertIn("suite gate: PASS", buf.getvalue())
        self.assertIn("release gate composition", buf.getvalue())
        self.assertFalse(os.path.exists(
            os.path.join(self.run, "codes.json")))

    def test_dry_run_is_not_gated(self):
        # Dry-run mints nothing, so a red suite record does not
        # stop it. The synthetic folder holds no slips.json, so
        # the board stage raises after the point where the gate
        # would have printed its stop.
        self.write_record(red_record())
        sys.argv = ["book_slips_api.py", "--run-dir", self.run,
                    "--out-dir", self.out, "--dry-run"]
        buf = io.StringIO()
        with redirect_stdout(buf):
            with self.assertRaises(FileNotFoundError):
                booker.main()
        self.assertNotIn("suite gate: STOP", buf.getvalue())

    def test_verify_codes_is_not_gated(self):
        # Verify-codes only reads back codes already minted, so
        # a red suite record does not stop it. The synthetic
        # folder holds no codes.json, which is its own result.
        self.write_record(red_record())
        rc, out = self.run_main("--verify-codes")
        self.assertEqual(rc, 1, out)
        self.assertIn("no codes.json", out)
        self.assertNotIn("suite gate: STOP", out)

    def test_lock_hold_test_mode_is_not_gated(self):
        # The lock-hold test mode mints nothing and exits, so a
        # red suite record does not stop it either.
        self.write_record(red_record())
        rc, out = self.run_main("--book", "--lock-hold-secs", "1")
        self.assertEqual(rc, 0, out)
        self.assertIn("exiting without minting", out)
        self.assertNotIn("suite gate: STOP", out)


class TestCommandLine(PipelineSuiteGateCase):
    """The real command line, as the 01:00 pipeline runs it."""

    def test_red_suite_cli_refuses_exit_two_with_force(self):
        self.write_record(red_record())
        proc = self.run_cli("--book", "--force")
        self.assertEqual(proc.returncode, 2,
                         proc.stdout + proc.stderr)
        self.assertIn("suite gate: STOP", proc.stdout)
        self.assert_nothing_written_or_minted()

    def test_missing_suite_cli_refuses_exit_two_with_force(self):
        proc = self.run_cli("--book", "--force")
        self.assertEqual(proc.returncode, 2,
                         proc.stdout + proc.stderr)
        self.assertIn("never recorded", proc.stdout)
        self.assert_nothing_written_or_minted()

    def test_fresh_green_cli_proceeds_past_gate(self):
        self.write_record(green_record())
        self.write_release_gate()
        proc = self.run_cli("--book")
        # Past the suite gate, the release gate composition
        # stops booking: green suite plus release pass alone
        # never authorise minting (25 Dec 2026). Exit 2 here is
        # the composition stop, named in the output, while the
        # suite gate itself reads PASS.
        self.assertIn("suite gate: PASS", proc.stdout)
        self.assertIn("release gate composition", proc.stdout)
        self.assertEqual(proc.returncode, 2,
                            proc.stdout + proc.stderr)
        self.assertFalse(os.path.exists(
            os.path.join(self.run, "codes.json")))

    def test_suite_gate_and_record_cli_mirror_main_booker(self):
        self.write_log("main_suite.log",
                       "Ran 7899 tests\n"
                       "FAILED (failures=27, errors=73)\n")
        proc = self.run_cli(
            "--record-suite-log", "main_suite.log",
            "--suite-exit-code", "1", "--suite-dir", REPO_SUITE)
        self.assertEqual(proc.returncode, 2,
                         proc.stdout + proc.stderr)
        proc = self.run_cli("--suite-gate")
        self.assertEqual(proc.returncode, 2,
                         proc.stdout + proc.stderr)
        self.write_log("main_suite.log",
                       "Ran 7899 tests\nOK (skipped=35)\n")
        proc = self.run_cli(
            "--record-suite-log", "main_suite.log",
            "--suite-exit-code", "0", "--suite-dir", REPO_SUITE)
        self.assertEqual(proc.returncode, 0,
                         proc.stdout + proc.stderr)
        self.assertIn("suite gate: PASS", proc.stdout)
        proc = self.run_cli("--suite-gate")
        self.assertEqual(proc.returncode, 0,
                         proc.stdout + proc.stderr)


class TestExecutingHeadHelper(unittest.TestCase):
    """Lane702 c3: executing head from the release record only.

    The helper reads release_sha.json beside the executing
    suite_gate.py (here a disposable directory standing in for
    it) and accepts the sha only when the manifest digest
    recomputed over that exact directory equals the record
    digest. Suite record head, environment and command line are
    never sources. No caller uses the helper in c3.
    """

    SHA = "c" * 40

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = self.tmp.name
        with open(os.path.join(self.dir, "gate_modules_manifest.json"),
                  "w", encoding="utf-8") as f:
            json.dump({"modules": ["a.py"], "import_closure": []}, f)
        with open(os.path.join(self.dir, "a.py"), "w",
                  encoding="utf-8") as f:
            f.write("VALUE = 1\n")

    def digest(self):
        # Independent recompute of the manifest digest shape:
        # canonically ordered names plus per-file sha256.
        h = hashlib.sha256()
        with open(os.path.join(self.dir, "a.py"), "rb") as f:
            file_hash = hashlib.sha256(f.read()).hexdigest()
        h.update(b"a.py\0")
        h.update(file_hash.encode() + b"\n")
        return h.hexdigest()

    def write_record(self, doc):
        with open(os.path.join(self.dir, "release_sha.json"),
                  "w", encoding="utf-8") as f:
            if isinstance(doc, str):
                f.write(doc)
            else:
                json.dump(doc, f)

    def test_executing_head_accepts_bound_record(self):
        self.write_record({"sha": self.SHA,
                           "manifest_digest": self.digest()})
        head, detail = suite_gate.executing_head(self.dir)
        self.assertEqual(head, self.SHA)
        self.assertIn("release record", detail)
        self.assertIn(self.SHA[:12], detail)

    def test_executing_head_missing_record(self):
        head, detail = suite_gate.executing_head(self.dir)
        self.assertIsNone(head)
        self.assertIn("release record missing", detail)
        self.assertIn("release_sha.json", detail)

    def test_executing_head_corrupt_and_malformed(self):
        self.write_record("{broken")
        head, detail = suite_gate.executing_head(self.dir)
        self.assertIsNone(head)
        self.assertIn("corrupt", detail)
        self.write_record({"sha": "not-a-head",
                           "manifest_digest": self.digest()})
        head, detail = suite_gate.executing_head(self.dir)
        self.assertIsNone(head)
        self.assertIn("malformed sha", detail)
        self.assertNotIn("not-a-head", detail)
        self.write_record({"sha": self.SHA,
                           "manifest_digest": "short"})
        head, detail = suite_gate.executing_head(self.dir)
        self.assertIsNone(head)
        self.assertIn("malformed manifest_digest", detail)

    def test_executing_head_digest_mismatch_refuses(self):
        recorded = self.digest()
        self.write_record({"sha": self.SHA,
                           "manifest_digest": recorded})
        with open(os.path.join(self.dir, "a.py"), "w",
                  encoding="utf-8") as f:
            f.write("VALUE = 2  # drifted executing file\n")
        current = self.digest()
        head, detail = suite_gate.executing_head(self.dir)
        self.assertIsNone(head)
        self.assertIn("digest mismatch", detail)
        self.assertIn(recorded[:12], detail)
        self.assertIn(current[:12], detail)
        self.assertNotIn(self.SHA, detail)



if __name__ == "__main__":
    unittest.main()
