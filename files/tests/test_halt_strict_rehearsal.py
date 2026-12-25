"""Synthetic halt and strict rehearsal.

This file touches no saved job, board, booking, delivery, provider, or
secret. It rehearses refusal order with synthetic environment values,
synthetic strict checks, a disposable body file, and a fake job
controller that only records the steps it is asked to simulate.
"""
import hashlib
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import halt_gate as halt  # noqa: E402
import preflight as strict  # noqa: E402

HEAD = "a" * 40
DIGEST = "b" * 64
JOB = "daily-oracle-pipeline"
CLEAN_ENV = {"GOAT_SHA_GATE": "refuse"}
CHECK_NAMES = [
    "(a) template config", "(b) live and repo drift",
    "(c) early-pass flag consistency", "(d) gate-module imports",
    "(e) share-code literals", "(h) immutable-release SHA gate",
    "(i) determinism probe", "(g) hypothesis registry",
    "(j) booking-gate manifest", "(k) run-folder manifest",
    "(l) temp space guard",
]
CLEAN_BODY = (
    "unset GOAT_SHA_GATE_OVERRIDE GOAT_SHA_GATE_OVERRIDE_LOG "
    "GOAT_RELEASE_SHA GOAT_RELEASE_DIGEST\n"
    "export GOAT_SHA_GATE=refuse\n"
    "python3 files/preflight.py --strict --expect-head " + HEAD + "\n"
)


def strict_refusals(env=None, job=JOB):
    return strict.strict_config_refusals(
        dict(CLEAN_ENV) if env is None else env,
        expect_head=HEAD,
        job=job,
        override_reason=None,
        sha_gate_flag=None,
        attestation=None,
        lift_scope_sha=None,
        body_file=None,
        body_sha256=None,
    )


class EnvironmentRehearsalTest(unittest.TestCase):
    def halt_refusal(self, env, job=JOB):
        with mock.patch.dict(os.environ, env, clear=True):
            with self.assertRaises(halt.HaltRefusal) as caught:
                halt.require_job_allowed(job)
        return " ".join(caught.exception.reasons)

    def test_blank_override_is_present_not_unset_and_refuses(self):
        for name in halt.FORBIDDEN_ENV:
            env = dict(CLEAN_ENV, **{name: ""})
            self.assertIn(name, self.halt_refusal(env))
            self.assertTrue(
                any(name in refusal
                    for refusal in strict_refusals(env)),
                name,
            )

    def test_nonempty_override_refuses_without_echoing_value(self):
        marker = "synthetic-override-marker"
        for name in halt.FORBIDDEN_ENV:
            env = dict(CLEAN_ENV, **{name: marker})
            self.assertNotIn(marker, self.halt_refusal(env))
            self.assertNotIn(marker, " ".join(strict_refusals(env)))

    def test_sha_gate_must_equal_refuse_exactly(self):
        for value in (None, "", "warn", "off", "REFUSE", " refuse",
                      "refuse "):
            env = {} if value is None else {"GOAT_SHA_GATE": value}
            self.assertIn("GOAT_SHA_GATE=refuse",
                          self.halt_refusal(env))
            self.assertTrue(
                any("GOAT_SHA_GATE=refuse" in refusal
                    for refusal in strict_refusals(env)),
                repr(value),
            )

    def test_unknown_feeling_and_midday_jobs_refuse_without_scope(self):
        for job in ("unknown-job", "goat-feeling-lucky",
                    "daily-oracle-midday-refresh"):
            self.assertIn("unknown shipping job",
                          self.halt_refusal(dict(CLEAN_ENV), job=job))
            self.assertTrue(
                any("unknown jobs refuse" in refusal
                    for refusal in strict_refusals(job=job)),
                job,
            )


class StrictVerdictRehearsalTest(unittest.TestCase):
    def run_strict(self, mutate):
        checks = [strict.Check(name) for name in CHECK_NAMES]
        mutate(checks)
        body = CLEAN_BODY.encode()
        fd, path = tempfile.mkstemp(suffix=".md")
        self.addCleanup(os.unlink, path)
        with os.fdopen(fd, "wb") as handle:
            handle.write(body)
        release = strict.Check("(h) immutable-release SHA gate")
        with mock.patch.object(strict, "run_all",
                               return_value=checks), \
                mock.patch.object(
                    strict, "check_release_strict",
                    return_value=(release, DIGEST)):
            return strict.run_strict(
                run_dir="/synthetic-run",
                live_dir="/synthetic-live",
                repo_dir="/synthetic-repo",
                expect_head=HEAD,
                job=JOB,
                env=dict(CLEAN_ENV),
                body_file=path,
                body_sha256=hashlib.sha256(body).hexdigest(),
                halt_check=lambda job: [],
            )

    def test_warn_refuses_a_strict_pass(self):
        code, lines = self.run_strict(
            lambda checks: checks[10].warn("synthetic warning"))
        self.assertEqual(code, 1)
        self.assertIn("PREFLIGHT: FAIL", lines[-1])
        self.assertIn("(l) temp space guard", lines[-1])

    def test_skip_refuses_a_strict_pass(self):
        code, lines = self.run_strict(
            lambda checks: checks[7].skip("synthetic skip"))
        self.assertEqual(code, 1)
        self.assertIn("PREFLIGHT: FAIL", lines[-1])
        self.assertIn("(g) hypothesis registry", lines[-1])


class FakeJobController:
    """Records simulated rollback steps and changes no real job."""

    def __init__(self):
        self.calls = []

    def apply(self, step):
        self.calls.append(step)


class RollbackRehearsalTest(unittest.TestCase):
    def test_rollback_disables_every_restored_job_first(self):
        restored = [
            "daily-oracle-prep",
            "daily-oracle-pipeline",
            "goat-feeling-lucky",
            "daily-oracle-midday-refresh",
        ]
        steps = halt.rollback_rehearsal_steps(restored)
        controller = FakeJobController()
        for step in steps:
            controller.apply(step)

        self.assertEqual(
            controller.calls[:len(restored)],
            [("disable", job) for job in restored],
        )
        self.assertEqual(
            controller.calls[len(restored):2 * len(restored)],
            [("readback_disabled", job) for job in restored],
        )
        self.assertEqual(
            controller.calls[2 * len(restored):],
            [("stop_sends", None),
             ("preserve_evidence", None),
             ("prove_refusal", None)],
        )
        self.assertFalse(
            any(action in {"enable", "book", "deliver", "send"}
                for action, _ in controller.calls))

    def test_rollback_refuses_empty_duplicate_or_unknown_jobs(self):
        for restored in (
                [],
                ["daily-oracle-prep", "daily-oracle-prep"],
                ["unknown-job"],
                [None],
        ):
            with self.assertRaises(halt.HaltRefusal):
                halt.rollback_rehearsal_steps(restored)


if __name__ == "__main__":
    unittest.main()
