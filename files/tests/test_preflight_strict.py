"""Strict preflight tests (lane694, lane519 design).

Strict mode is the shipping gate: PASS only with zero WARN and zero
SKIP, one named pre-sweep provisional at exit 3, override and release
environment refused by name with values never echoed, GOAT_SHA_GATE
refuse exact, halt gate first by literal job, release head and digest
equal across repo, live, and run folder with the record live only,
and a body hash plus forbidden-pattern scan over saved bytes.
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import preflight as pf  # noqa: E402

HEAD = "a" * 40
DIGEST = "b" * 64
JOB = "daily-oracle-pipeline"
CLEAN_ENV = {"GOAT_SHA_GATE": "refuse"}

CHECK_NAMES = [
    "(a) template config", "(b) live<->repo drift (manifest set)",
    "(c) early-pass flag consistency", "(d) gate-module imports",
    "(e) share-code literals", "(h) immutable-release SHA gate",
    "(i) determinism probe (manifest digest x2)",
    "(g) hypothesis registry",
    "(j) booking-gate manifest (slip_gate present)",
    "(k) run-folder manifest completeness", "(l) temp space guard",
]


def make_checks(mutate=None):
    checks = [pf.Check(name) for name in CHECK_NAMES]
    if mutate:
        mutate(checks)
    return checks


def halt_ok(job):
    return []


class HaltRefused(Exception):
    def __init__(self, reasons):
        super().__init__("; ".join(reasons))
        self.reasons = reasons


class StrictRunCase(unittest.TestCase):
    def run_strict(self, checks, **kw):
        release = pf.Check("(h) immutable-release SHA gate")
        with mock.patch.object(pf, "run_all", return_value=checks), \
                mock.patch.object(pf, "check_release_strict",
                                  return_value=(release, DIGEST)):
            return pf.run_strict(
                run_dir="/run", live_dir="/live", repo_dir="/repo",
                expect_head=HEAD, job=JOB, env=dict(CLEAN_ENV),
                halt_check=halt_ok, **kw)


class VerdictTest(StrictRunCase):
    def test_all_pass_exit0_exact_line(self):
        code, lines = self.run_strict(make_checks())
        self.assertEqual(code, 0)
        self.assertEqual(
            lines[-1],
            f"PREFLIGHT: PASS (11 checks; strict; head {HEAD}; "
            f"digest {DIGEST})")

    def test_warn_fails_exit1_naming_check(self):
        def mutate(checks):
            checks[10].warn("system temp filling")
        code, lines = self.run_strict(make_checks(mutate))
        self.assertEqual(code, 1)
        self.assertIn("PREFLIGHT: FAIL", lines[-1])
        self.assertIn("(l) temp space guard", lines[-1])

    def test_skip_fails_exit1(self):
        def mutate(checks):
            checks[7].skip("registry absent")
        code, lines = self.run_strict(make_checks(mutate))
        self.assertEqual(code, 1)
        self.assertIn("(g) hypothesis registry", lines[-1])

    def test_pre_sweep_skip_provisional_exit3(self):
        def mutate(checks):
            checks[2].skip(
                "fixtures.json not present yet — re-run after the sweep")
        code, lines = self.run_strict(make_checks(mutate))
        self.assertEqual(code, 3)
        self.assertEqual(
            lines[-1],
            "PREFLIGHT: PROVISIONAL (pre-sweep early-pass skip only; "
            "rerun after sweep)")

    def test_pre_sweep_skip_plus_warn_is_fail_not_provisional(self):
        def mutate(checks):
            checks[2].skip(
                "fixtures.json not present yet — re-run after the sweep")
            checks[10].warn("temp filling")
        code, lines = self.run_strict(make_checks(mutate))
        self.assertEqual(code, 1)

    def test_no_run_folder_skip_is_fail_not_provisional(self):
        def mutate(checks):
            checks[2].skip("no run folder yet (re-run after the sweep)")
        code, lines = self.run_strict(make_checks(mutate))
        self.assertEqual(code, 1)


class ConfigRefusalTest(unittest.TestCase):
    def refusals(self, env=None, **kw):
        args = dict(expect_head=HEAD, job=JOB, override_reason=None,
                    sha_gate_flag=None, attestation=None,
                    lift_scope_sha=None, body_file=None,
                    body_sha256=None)
        args.update(kw)
        return pf.strict_config_refusals(
            dict(CLEAN_ENV) if env is None else env, **args)

    def test_clean_config_no_refusals(self):
        self.assertEqual(self.refusals(), [])

    def test_each_forbidden_env_refused_name_only(self):
        for name in ("GOAT_SHA_GATE_OVERRIDE",
                     "GOAT_SHA_GATE_OVERRIDE_LOG",
                     "GOAT_RELEASE_SHA", "GOAT_RELEASE_DIGEST"):
            env = dict(CLEAN_ENV, **{name: "secret-value-xyz"})
            out = self.refusals(env=env)
            self.assertTrue(any(name in r for r in out), name)
            self.assertNotIn("secret-value-xyz", " ".join(out))

    def test_gate_must_be_refuse_exact(self):
        for value in (None, "", "warn", "off", "REFUSE", " refuse",
                      "refuse "):
            env = {} if value is None else {"GOAT_SHA_GATE": value}
            self.assertTrue(self.refusals(env=env), repr(value))

    def test_short_or_missing_head_refused(self):
        for head in (None, "", "abc123", "A" * 40, "g" * 40):
            self.assertTrue(self.refusals(expect_head=head), repr(head))

    def test_unknown_job_refused(self):
        self.assertTrue(self.refusals(job="goat-feeling-lucky"))
        self.assertTrue(self.refusals(job=None))

    def test_override_reason_and_warn_flag_refused(self):
        self.assertTrue(self.refusals(override_reason="because"))
        self.assertTrue(self.refusals(sha_gate_flag="warn"))
        self.assertTrue(self.refusals(sha_gate_flag="off"))
        self.assertEqual(self.refusals(sha_gate_flag="refuse"), [])

    def test_half_pairs_refused(self):
        self.assertTrue(self.refusals(attestation="/tmp/a.json"))
        self.assertTrue(self.refusals(lift_scope_sha="c" * 64))
        self.assertTrue(self.refusals(body_file="/tmp/body.md"))
        self.assertTrue(self.refusals(body_sha256="c" * 64))


class HaltFirstTest(unittest.TestCase):
    def test_halt_refusal_before_any_check_runs(self):
        def halt_refuses(job):
            raise HaltRefused(["halt active, shipping refused"])

        def explode(*a, **kw):
            raise AssertionError("checks ran before halt gate")

        with mock.patch.object(pf, "run_all", side_effect=explode):
            code, lines = pf.run_strict(
                run_dir="/run", live_dir="/live", repo_dir="/repo",
                expect_head=HEAD, job=JOB, env=dict(CLEAN_ENV),
                halt_check=halt_refuses)
        self.assertEqual(code, 2)
        self.assertIn("PREFLIGHT: REFUSED", lines[-1])
        self.assertIn("halt", lines[-1])

    def test_config_refusal_before_halt(self):
        def explode(job):
            raise AssertionError("halt ran before config refusal")

        code, lines = pf.run_strict(
            run_dir="/run", live_dir="/live", repo_dir="/repo",
            expect_head="short", job=JOB, env=dict(CLEAN_ENV),
            halt_check=explode)
        self.assertEqual(code, 2)
        self.assertIn("PREFLIGHT: REFUSED", lines[-1])


class ReleaseStrictTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="goat-strict-release-")
        self.addCleanup(__import__("shutil").rmtree, self.tmp,
                        ignore_errors=True)
        self.dirs = {}
        for label in ("repo", "live", "run"):
            path = os.path.join(self.tmp, label)
            os.makedirs(path)
            self.dirs[label] = path
            with open(os.path.join(path, "a.py"), "w") as f:
                f.write("x = 1\n")
        with open(os.path.join(self.dirs["repo"],
                               "gate_modules_manifest.json"), "w") as f:
            json.dump({"modules": ["a.py"], "import_closure": []}, f)
        self.digest = pf.manifest_digest(self.dirs["live"],
                                         self.dirs["repo"])

    def record(self, where="live", sha=HEAD, digest=None):
        with open(os.path.join(self.dirs[where],
                               "release_sha.json"), "w") as f:
            json.dump({"sha": sha,
                       "manifest_digest": digest or self.digest}, f)

    def check(self):
        with mock.patch.object(pf, "_repo_head", return_value=HEAD):
            return pf.check_release_strict(
                self.dirs["repo"], self.dirs["live"], self.dirs["run"],
                HEAD)

    def test_equal_everywhere_passes_with_digest(self):
        self.record()
        check, digest = self.check()
        self.assertEqual(check.status, "PASS", check.notes)
        self.assertEqual(digest, self.digest)

    def test_missing_live_record_fails_even_if_repo_has_one(self):
        self.record(where="repo")
        check, digest = self.check()
        self.assertEqual(check.status, "FAIL")
        self.assertIsNone(digest)

    def test_stale_sha_fails(self):
        self.record(sha="d" * 40)
        check, _ = self.check()
        self.assertEqual(check.status, "FAIL")

    def test_run_folder_digest_mismatch_fails_naming_run(self):
        self.record()
        with open(os.path.join(self.dirs["run"], "a.py"), "w") as f:
            f.write("x = 2\n")
        check, _ = self.check()
        self.assertEqual(check.status, "FAIL")
        self.assertTrue(any("run" in n for n in check.notes),
                        check.notes)

    def test_unreadable_head_fails(self):
        self.record()
        with mock.patch.object(pf, "_repo_head", return_value=None):
            check, _ = pf.check_release_strict(
                self.dirs["repo"], self.dirs["live"], self.dirs["run"],
                HEAD)
        self.assertEqual(check.status, "FAIL")

    def test_corrupt_record_fails_no_traceback(self):
        with open(os.path.join(self.dirs["live"],
                               "release_sha.json"), "w") as f:
            f.write("{not json")
        check, _ = self.check()
        self.assertEqual(check.status, "FAIL")


class AttestationTest(StrictRunCase):
    def write_attestation(self, payload):
        fd, path = tempfile.mkstemp(suffix=".json")
        self.addCleanup(os.unlink, path)
        data = json.dumps(payload).encode()
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        return path, hashlib.sha256(data).hexdigest()

    def test_valid_attestation_cures_no_artifacts_skip(self):
        path, sha = self.write_attestation(
            {"early_pass_state": "lawfully_not_run", "job_id": JOB})

        def mutate(checks):
            checks[2].skip(
                "no early-pass artifacts (early_verdicts.json / "
                "early_events.json) in the run folder — no early "
                "pass ran")
        code, lines = self.run_strict(
            make_checks(mutate), attestation=path, lift_scope_sha=sha)
        self.assertEqual(code, 0, lines)
        self.assertTrue(any("attestation" in line for line in lines))

    def test_attestation_beside_present_artifacts_fails(self):
        path, sha = self.write_attestation(
            {"early_pass_state": "lawfully_not_run", "job_id": JOB})
        code, lines = self.run_strict(
            make_checks(), attestation=path, lift_scope_sha=sha)
        self.assertEqual(code, 1)
        self.assertIn("(c) early-pass flag consistency", lines[-1])

    def test_attestation_hash_mismatch_refused(self):
        path, _ = self.write_attestation(
            {"early_pass_state": "lawfully_not_run", "job_id": JOB})
        code, lines = self.run_strict(
            make_checks(), attestation=path,
            lift_scope_sha="c" * 64)
        self.assertEqual(code, 2)
        self.assertIn("PREFLIGHT: REFUSED", lines[-1])


CLEAN_BODY = (
    "First run halt_gate.py --job daily-oracle-pipeline with "
    "GOAT_SHA_GATE=refuse set out loud.\n"
    "unset GOAT_SHA_GATE_OVERRIDE GOAT_SHA_GATE_OVERRIDE_LOG "
    "GOAT_RELEASE_SHA GOAT_RELEASE_DIGEST\n"
    "export GOAT_SHA_GATE=refuse\n"
    "python3 files/preflight.py --strict --expect-head " + HEAD + "\n"
    "python3 files/sync_run_folder.py --check-only\n"
    "Exit 3 is provisional sweep only. Rerun after the sweep and "
    "require exit 0. Every other outcome withholds naming the "
    "checks.\n"
)


class BodyScanTest(unittest.TestCase):
    def hits(self, text):
        return pf.scan_body_bytes(text.encode())

    def test_clean_body_no_hits(self):
        self.assertEqual(self.hits(CLEAN_BODY), [])

    def test_each_forbidden_shape_hits_by_rule_and_line(self):
        cases = [
            ("F1", "run sync_live_from_repo.py now\n"),
            ("F1", "# sync_live_from_repo in a comment still hits\n"),
            ("F2", "python3 sync_run_folder.py --run-dir x\n"),
            ("F3", "GOAT_RELEASE_SHA=" + HEAD + "\n"),
            ("F3", "export GOAT_SHA_GATE_OVERRIDE=reason\n"),
            ("F4", "preflight --override-reason because\n"),
            ("F5", "export GOAT_SHA_GATE=warn\n"),
            ("F5", "unset GOAT_SHA_GATE\n"),
            ("F6", "python3 files/preflight.py --run-dir x\n"),
            ("F7", "A SKIP is not a PASS; name it and continue.\n"),
            ("F7", "Only FAIL stops the run.\n"),
            ("F10", "bind FINAL_MERGED_HEAD here\n"),
            ("F10", "TODO fill this in\n"),
        ]
        for rule, text in cases:
            hits = self.hits(text)
            self.assertTrue(
                any(r == rule and line == 1 for r, line in hits),
                (rule, text, hits))

    def test_check_only_on_next_line_does_not_cure_f2(self):
        hits = self.hits("sync_run_folder.py\n--check-only\n")
        self.assertIn(("F2", 1), hits)

    def test_second_strict_line_hits_f6(self):
        line = "python3 files/preflight.py --strict --expect-head x\n"
        hits = self.hits(line + line)
        self.assertIn(("F6", 2), hits)

    def test_long_line_hits_and_hit_never_echoes_text(self):
        hits = self.hits("x" * 3000 + " sync_live_from_repo\n")
        self.assertTrue(hits)
        for rule, line in hits:
            self.assertIsInstance(line, int)

    def test_malformed_bytes_no_traceback(self):
        hits = pf.scan_body_bytes(b"\xff\xfe sync_live_from_repo \x80\n")
        self.assertIn(("F1", 1), hits)


class BodyBindingTest(StrictRunCase):
    def write_body(self, text):
        fd, path = tempfile.mkstemp(suffix=".md")
        self.addCleanup(os.unlink, path)
        data = text.encode()
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        return path, hashlib.sha256(data).hexdigest()

    def test_body_hash_mismatch_fails(self):
        path, _ = self.write_body(CLEAN_BODY)
        code, lines = self.run_strict(
            make_checks(), body_file=path, body_sha256="c" * 64)
        self.assertEqual(code, 1)
        self.assertIn("body hash", lines[-1])

    def test_forbidden_body_fails_naming_rule_line_not_text(self):
        path, sha = self.write_body(
            CLEAN_BODY + "then sync_live_from_repo.py secretly\n")
        code, lines = self.run_strict(
            make_checks(), body_file=path, body_sha256=sha)
        self.assertEqual(code, 1)
        joined = "\n".join(lines)
        self.assertIn("F1", joined)
        self.assertNotIn("secretly", joined)

    def test_clean_bound_body_passes(self):
        path, sha = self.write_body(CLEAN_BODY)
        code, lines = self.run_strict(
            make_checks(), body_file=path, body_sha256=sha)
        self.assertEqual(code, 0, lines)


class CliTest(unittest.TestCase):
    def test_strict_missing_head_refused_exit2_no_traceback(self):
        with mock.patch.dict(os.environ, CLEAN_ENV, clear=True):
            code = pf.main(["--strict", "--job", JOB])
        self.assertEqual(code, 2)

    def test_strict_override_reason_refused_exit2(self):
        with mock.patch.dict(os.environ, CLEAN_ENV, clear=True):
            code = pf.main(["--strict", "--job", JOB,
                            "--expect-head", HEAD,
                            "--override-reason", "because"])
        self.assertEqual(code, 2)

    def test_strict_record_release_refused_exit2(self):
        with mock.patch.dict(os.environ, CLEAN_ENV, clear=True):
            code = pf.main(["--strict", "--job", JOB,
                            "--expect-head", HEAD,
                            "--record-release-sha"])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
