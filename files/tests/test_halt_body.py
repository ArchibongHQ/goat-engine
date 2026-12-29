"""Tests for the halt body design: disabled by default, rehearsal codes zero.

Peter approved the checker contract on 29 Dec 2026: Peter-only lift
authority, rehearsal first refusing codes zero, enforce only after a
clean rehearsal and board proof. The guard must never allow a shipping
job in this slice. Disabled is the default and refuses. Rehearsal
reports what the landed checker would do and still refuses, codes
zero. Enforce and every unknown mode refuse and name what is still
missing: clean rehearsal, board proof, and Peter exact lift words.
No cron body carries the prefix yet.
"""
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import halt_body  # noqa: E402
import halt_gate  # noqa: E402

NOW = datetime(2026, 12, 29, 5, 0, tzinfo=timezone(timedelta(hours=1)))
ENV = {"GOAT_SHA_GATE": "refuse"}
JOB = "daily-oracle-pipeline"


def valid_record_path(test):
    """Write a valid lift scope record for JOB to a temp file, return its path."""
    record = {
        "job": JOB,
        "board_date": "2026-12-29",
        "generation_id": "2026-12-29-main-abc",
        "frozen_head": "a" * 40,
        "actions": list(halt_gate.JOB_ACTIONS[JOB]),
        "expires_at": "2026-12-29T23:59:59+01:00",
    }
    record["lift_scope_hash"] = halt_gate.scope_hash(record)
    tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
    json.dump(record, tmp)
    tmp.close()
    test.addCleanup(os.unlink, tmp.name)
    return tmp.name


class HaltBodyTests(unittest.TestCase):
    """Every mode refuses shipping; rehearsal only reports the checker verdict."""

    def test_disabled_by_default_refuses_even_with_valid_record(self):
        with self.assertRaises(halt_body.HaltBodyRefusal) as ctx:
            halt_body.guard(JOB, record_path=valid_record_path(self),
                            now=NOW, env=ENV)
        self.assertIn("disabled", str(ctx.exception))
        self.assertIn("codes=0", str(ctx.exception))

    def test_env_cannot_enable(self):
        for value in ("enforce", "on", "1", "true", "rehearsal"):
            env = dict(ENV, GOAT_HALT_BODY=value)
            with self.assertRaises(halt_body.HaltBodyRefusal):
                halt_body.guard(JOB, record_path=valid_record_path(self),
                                now=NOW, env=env)

    def test_rehearsal_valid_record_reports_would_allow_and_refuses(self):
        with self.assertRaises(halt_body.HaltBodyRefusal) as ctx:
            halt_body.guard(JOB, mode="rehearsal",
                            record_path=valid_record_path(self),
                            now=NOW, env=ENV)
        text = str(ctx.exception)
        self.assertIn("rehearsal", text)
        self.assertIn("would allow", text)
        self.assertIn("codes=0", text)

    def test_rehearsal_missing_record_reports_would_refuse(self):
        with self.assertRaises(halt_body.HaltBodyRefusal) as ctx:
            halt_body.guard(JOB, mode="rehearsal",
                            record_path="/nonexistent/halt_lift_scope.json",
                            now=NOW, env=ENV)
        self.assertIn("would refuse", str(ctx.exception))
        self.assertIn("codes=0", str(ctx.exception))

    def test_approved_contract_values_are_filled_except_lift_words(self):
        contract = halt_body.APPROVED_CONTRACT
        self.assertEqual(contract["approved_by"], "Peter Archibong")
        self.assertEqual(contract["approved_at_wat"],
                         "2026-12-29 10:44 Africa/Lagos")
        self.assertEqual(contract["approval_words"],
                         "Approve all recommended Peter gates")
        self.assertEqual(contract["checker_contract"], "approved")
        self.assertEqual(contract["lift_authority"], "Peter only")
        self.assertTrue(contract["exact_lift_words_required"])
        # Approval lifts nothing, so no lift words exist yet. The
        # approval words above must never stand in for lift words.
        self.assertIsNone(contract["exact_lift_words"])
        self.assertTrue(contract["rehearsal_first"])
        self.assertEqual(contract["enforce_requires"],
                         ("clean rehearsal", "board proof",
                          "exact lift words from Peter"))

    def test_enforce_and_unknown_modes_name_missing_prerequisites(self):
        for mode in ("enforce", "lift", "on", "", None, 1, True):
            with self.assertRaises(halt_body.HaltBodyRefusal) as ctx:
                halt_body.guard(JOB, mode=mode,
                                record_path=valid_record_path(self),
                                now=NOW, env=ENV)
            text = str(ctx.exception)
            for missing in ("clean rehearsal", "board proof",
                            "exact lift words from Peter"):
                self.assertIn(missing, text)
            self.assertIn("codes=0", text)

    def test_unknown_job_refuses_in_every_mode(self):
        for mode in ("disabled", "rehearsal"):
            with self.assertRaises(halt_body.HaltBodyRefusal):
                halt_body.guard("some-other-job", mode=mode, now=NOW, env=ENV)
        with self.assertRaises(halt_body.HaltBodyRefusal):
            halt_body.render_body_prefix("some-other-job")

    def test_prefix_command_path_is_absolute(self):
        # Stage two proof body: the evening watcher. A cron agent working
        # directory is not guaranteed to be the repo root, so the rendered
        # command must name the guard by absolute path, pinned exactly.
        job = "goat-withheld-watcher-evening"
        script = os.path.abspath(halt_body.__file__)
        self.assertTrue(os.path.isabs(script))
        self.assertEqual(
            halt_body.render_body_prefix(job),
            "Halt guard, first step, before anything else: run "
            f"`python3 {shlex.quote(script)} --job {job} --mode rehearsal`. "
            "It refuses with codes=0 in rehearsal, before any lift. "
            "On that refusal, stop this job at once and report the "
            "HALT_BODY line. Do not continue past it.")

    def test_prefix_command_path_is_shell_quoted(self):
        # A live synced copy under a path with spaces must still render
        # one runnable command, not a broken unquoted path.
        job = "goat-withheld-watcher-evening"
        spaced = "/tmp/live sync/halt_body.py"
        original = halt_body.__file__
        halt_body.__file__ = spaced
        try:
            prefix = halt_body.render_body_prefix(job)
        finally:
            halt_body.__file__ = original
        self.assertIn(
            f"`python3 {shlex.quote(spaced)} --job {job} "
            "--mode rehearsal`", prefix)
        self.assertNotIn(f"python3 {spaced} --job", prefix)

    def test_prefix_is_first_step_and_codes_zero(self):
        prefix = halt_body.render_body_prefix(JOB)
        self.assertIn("halt_body.py", prefix)
        self.assertNotIn("python3 files/halt_body.py", prefix)
        self.assertIn(f"--job {JOB}", prefix)
        self.assertIn("--mode rehearsal", prefix)
        self.assertIn("codes=0", prefix)
        self.assertIn("stop", prefix.lower())
        for word in ("book", "deliver", "send"):
            self.assertNotIn(word, prefix.lower())

    def test_no_cron_body_carries_prefix_yet(self):
        crons = os.path.join(os.path.dirname(__file__), "..", "..", "crons")
        hits = []
        for root, _dirs, names in os.walk(crons):
            for name in names:
                with open(os.path.join(root, name), encoding="utf-8",
                          errors="replace") as handle:
                    if "halt_body" in handle.read():
                        hits.append(os.path.join(root, name))
        self.assertEqual(hits, [])

    def test_cli_default_and_rehearsal_exit_2_codes_zero(self):
        script = os.path.join(os.path.dirname(__file__), "..", "halt_body.py")
        for args in (["--job", JOB],
                     ["--job", JOB, "--mode", "rehearsal"],
                     ["--job", JOB, "--mode", "enforce"]):
            result = subprocess.run(
                [sys.executable, script] + args,
                capture_output=True, text=True, timeout=60,
                env=dict(os.environ, GOAT_SHA_GATE="refuse"))
            self.assertEqual(result.returncode, 2, result.stdout)
            self.assertIn("HALT_BODY: REFUSE", result.stdout)
            self.assertIn("codes=0", result.stdout)


if __name__ == "__main__":
    unittest.main()
