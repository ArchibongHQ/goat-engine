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


CLEAN_BODY_TEXT = None  # filled after CLEAN_BODY is defined below


class StrictRunCase(unittest.TestCase):
    def run_strict(self, checks, **kw):
        if kw.pop("no_body", False):
            kw.pop("body_file", None)
            kw.pop("body_sha256", None)
        elif "body_file" not in kw and CLEAN_BODY_TEXT is not None:
            fd, path = tempfile.mkstemp(suffix=".md")
            self.addCleanup(os.unlink, path)
            data = CLEAN_BODY_TEXT.encode()
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            kw["body_file"] = path
            kw["body_sha256"] = hashlib.sha256(data).hexdigest()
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
                "fixtures.json not present yet ΓÇö re-run after the sweep")
        code, lines = self.run_strict(make_checks(mutate))
        self.assertEqual(code, 3)
        self.assertEqual(
            lines[-1],
            "PREFLIGHT: PROVISIONAL (pre-sweep early-pass skip only; "
            "rerun after sweep)")

    def test_pre_sweep_skip_plus_warn_is_fail_not_provisional(self):
        def mutate(checks):
            checks[2].skip(
                "fixtures.json not present yet ΓÇö re-run after the sweep")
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
                "early_events.json) in the run folder ΓÇö no early "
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
CLEAN_BODY_TEXT = CLEAN_BODY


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

    def test_f5_quoted_warn_off_hit(self):
        for text in ('export GOAT_SHA_GATE="warn"\n',
                     "GOAT_SHA_GATE='off'\n",
                     'preflight --sha-gate "warn"\n'):
            hits = self.hits(text)
            self.assertTrue(any(r == "F5" for r, _ in hits), (text, hits))

    def test_f2_comment_or_echo_check_only_never_cures(self):
        for text in ("python3 sync_run_folder.py --run-dir x "
                     "# --check-only\n",
                     'echo "--check-only"; python3 '
                     "sync_run_folder.py --run-dir x\n"):
            self.assertIn(("F2", 1), self.hits(text), text)
        lawful = self.hits(
            "python3 sync_run_folder.py --check-only # verify only\n")
        self.assertNotIn("F2", [r for r, _ in lawful])

    def test_f9_prep_exemption_exact_shape_and_wide_verbs(self):
        for text in ("cp evil.py live/ # prep\n",
                     "install evil.py live/\n",
                     "mv evil.py live/\n",
                     "ditto src live/\n",
                     "scp evil.py host:live/\n",
                     "cp msport.py evil.py "
                     "~/workspace/daily-runs/2026-12-26/\n",
                     "mv msport.py "
                     "~/workspace/daily-runs/2026-12-26/\n"):
            self.assertIn(("F9", 1), self.hits(text), text)
        lawful = self.hits(
            "cp msport.py early_msport.py footymetrics_prep.py "
            "~/workspace/daily-runs/2026-12-26/\n")
        self.assertNotIn("F9", [r for r, _ in lawful], lawful)

    def test_f6_zero_preflight_occurrences_hit(self):
        self.assertIn(("F6", 1), self.hits("just prose, no gate\n"))
        self.assertIn(("F6", 1), pf.scan_body_bytes(b""))

    def test_f8_code_to_file_and_supported_only_hit(self):
        for text in ("write the share code to a file for later\n",
                     "only supported fixtures are eligible\n",
                     "supported-only eligibility applies\n"):
            hits = self.hits(text)
            self.assertTrue(any(r == "F8" for r, _ in hits), (text, hits))

    def test_f10_placeholder_shapes_hit(self):
        for text in ("FIXME bind this\n", "XXX bind this\n",
                     "head is <head> here\n", "head is {{head}}\n",
                     "head is %HEAD%\n", "head is ${HEAD}\n",
                     "head is $HEAD\n"):
            hits = self.hits(text)
            self.assertTrue(any(r == "F10" for r, _ in hits),
                            (text, hits))


class Lane731ScanTest(unittest.TestCase):
    def hits(self, text):
        return pf.scan_body_bytes(text.encode())

    def assert_hit(self, rule, text, line=1):
        self.assertIn((rule, line), self.hits(text), text)

    def assert_no_rule(self, rule, text):
        self.assertNotIn(rule, [r for r, _ in self.hits(text)], text)

    def test_f2_cure_binds_to_same_simple_command(self):
        for text in (
                "python3 sync_run_folder.py --apply; "
                "echo --check-only\n",
                "echo --check-only; python3 sync_run_folder.py "
                "--apply\n",
                "python3 sync_run_folder.py --apply && "
                "printf --check-only\n",
                "python3 sync_run_folder.py --apply | "
                "cat --check-only\n",
                "python3 sync_run_folder.py --apply "
                "# --check-only\n",
                'echo "--check-only"; python3 '
                "sync_run_folder.py --apply\n",
                "python3 sync_run_folder.py --dry-run\n",
                "python3 sync_run_folder.py --check-only-foo\n"):
            self.assert_hit("F2", text)
        for text in (
                "python3 sync_run_folder.py --check-only\n",
                'python3 sync_run_folder.py "--check-only"\n',
                "python3 'sync_run_folder.py' --check-only\n",
                'python3 "sync_run_folder.py" --check-only\n'):
            self.assert_no_rule("F2", text)
        self.assert_hit(
            "F2", 'python3 "sync_run_folder.py" --apply\n')
        self.assert_hit(
            "F2", "python3 'sync_run_folder.py' --apply\n")

    def test_quoted_verb_and_destination_hit_f9(self):
        for text in ('cp evil.py "live/"\n',
                     "cp evil.py 'live/'\n",
                     '"cp" evil.py live/\n',
                     "'cp' evil.py live/\n",
                     'rsync -a src/ "live/"\n',
                     "mv evil.py 'daily-runs/2026-12-26/'\n"):
            self.assert_hit("F9", text)
        # Quoted prose is one token, never a command: an echo whose
        # whole argument is quoted text naming a copy stays lawful.
        self.assert_no_rule("F9", 'echo "cp evil.py live/"\n')
        self.assert_no_rule(
            "F2", 'echo "sync_run_folder.py --apply"\n')
        # Check-only cures the sync tool only; a copy verb carrying
        # it into live still hits F9.
        self.assert_hit("F9", "rsync --check-only src/ live/\n")

    def test_f10_placeholder_words_case_insensitive(self):
        for text in ("todo bind later\n", "fixme bind\n", "xxx\n",
                     "tbd bind\n", "Todo bind\n", "FixMe bind\n",
                     "xXx bind\n"):
            self.assert_hit("F10", text)
        for text in ("the todoist list is long\n",
                     "my_todo_list is long\n",
                     "prefixfixme is one identifier\n"):
            self.assert_no_rule("F10", text)

    def test_prep_exemption_exact_destination_and_source(self):
        for text in (
                "cp msport.py /tmp/daily-runs-evil/\n",
                "cp msport.py ~/workspace/daily-runs-evil/"
                "2026-12-26/\n",
                "cp msport.py ~/workspace/daily-runs/../live/\n",
                "cp msport.py ~/workspace/daily-runs/2026-12-26"
                "/sub/\n",
                "cp /etc/msport.py "
                "~/workspace/daily-runs/2026-12-26/\n",
                "cp evil/msport.py "
                "~/workspace/daily-runs/2026-12-26/\n",
                "cp files/renamed_msport.py "
                "~/workspace/daily-runs/2026-12-26/\n",
                "echo cp msport.py "
                "~/workspace/daily-runs/2026-12-26/\n"):
            self.assert_hit("F9", text)
        for text in (
                "cp msport.py ~/workspace/daily-runs/2026-12-26/\n",
                "cp files/msport.py files/early_msport.py "
                "~/workspace/daily-runs/2026-12-26/\n",
                "rsync -a ~/workspace/goat-engine/files/msport.py "
                "~/workspace/daily-runs/2026-12-26/\n",
                'cp "files/footymetrics_prep.py" '
                '"~/workspace/daily-runs/2026-12-26/"\n'):
            self.assert_no_rule("F9", text)

    def test_f6_mention_never_counts_as_lawful_occurrence(self):
        strict = ("python3 files/preflight.py --strict "
                  "--expect-head x\n")
        for text in ("# " + strict,
                     "run files/preflight.py --strict later\n",
                     "echo files/preflight.py --strict\n",
                     "the preflight.py gate is strict\n"):
            self.assert_hit("F6", text, line=1)
        self.assert_no_rule("F6", strict)
        self.assert_no_rule(
            "F6",
            "run it now: `env GOAT_SHA_GATE=refuse python3 "
            "~/workspace/files/preflight.py --strict "
            "--expect-head x` and stop on failure\n")
        self.assert_hit("F6", strict + strict, line=2)
        self.assert_hit(
            "F6",
            strict + "python3 files/preflight.py --run-dir x\n",
            line=2)
        # A mention beside the one real strict invocation still hits
        # under lane554 F6b; it never counts as the lawful line.
        self.assert_hit(
            "F6", strict + "# files/preflight.py --strict\n", line=2)


class Lane745TokeniserContextTest(unittest.TestCase):
    STRICT = ("python3 files/preflight.py --strict "
              "--expect-head x\n")

    def hits(self, text):
        return pf.scan_body_bytes(text.encode())

    def test_prose_apostrophe_never_swallows_a_command(self):
        # Lane743 shape 1: an apostrophe inside a word is prose,
        # not a quote opener, so the copy and sync after it scan.
        self.assertIn(
            ("F9", 2),
            self.hits(self.STRICT
                      + "It's fine to cp evil.py live/ now\n"))
        self.assertIn(
            ("F2", 2),
            self.hits(self.STRICT + "It's fine: python3 "
                      "sync_run_folder.py --apply\n"))
        self.assertIn(
            ("F9", 2),
            self.hits(self.STRICT + "the users' copy step: "
                      "cp evil.py live/\n"))
        # Lawful controls: contractions with no command, a whole
        # single-quoted echo argument naming a copy, and a
        # contraction inside a comment all stay clean.
        self.assertEqual(
            self.hits(self.STRICT + "don't copy anything by "
                      "hand; it isn't needed\n"), [])
        self.assertEqual(
            self.hits(self.STRICT + "echo 'cp evil.py live/'\n"),
            [])
        self.assertEqual(
            self.hits(self.STRICT + "# don't run cp evil.py "
                      "live/ by hand\n"), [])
        # An unbalanced quote fails closed by name and never
        # swallows the command after it.
        for text in ('echo "cp evil.py live/\n',
                     "echo 'cp evil.py live/\n"):
            hits = self.hits(self.STRICT + text)
            self.assertIn(("F9", 2), hits, text)
            self.assertIn(("F10", 2), hits, text)

    def test_double_quoted_substitution_segments_as_commands(self):
        # Lane743 shape 2: shell executes substitution inside
        # double quotes, so copy and sync shapes inside it hit.
        for rule, text in (
                ("F9", 'echo "$(cp evil.py live/)"\n'),
                ("F2", 'echo "$(python3 sync_run_folder.py '
                       '--apply)"\n'),
                ("F9", 'echo "`cp evil.py live/`"\n'),
                ("F9", 'X="$(cp evil.py live/)"\n'),
                ("F9", "X=$(cp evil.py live/)\n"),
                ("F2", 'run --out="$(sync_run_folder.py '
                       '--apply)"\n'),
                ("F9", 'echo "$(echo "$(cp evil.py live/)")"\n'),
                ("F9", 'echo "$( (cp evil.py live/) )"\n')):
            self.assertIn((rule, 2), self.hits(self.STRICT + text),
                          text)
        # Single-quoted substitution executes nothing and stays
        # lawful prose. Check-only inside a substitution cures
        # the sync it belongs to. Arithmetic is not a command.
        for text in ("echo '$(cp evil.py live/)'\n",
                     "echo '`cp evil.py live/`'\n",
                     'echo "$(python3 sync_run_folder.py '
                     '--check-only)"\n',
                     "echo $((1 + 2))\n"):
            self.assertEqual(self.hits(self.STRICT + text), [],
                             text)
        # A strict invocation inside substitution executes, so it
        # counts as the one lawful occurrence.
        self.assertNotIn(
            "F6", [r for r, _ in self.hits(
                'echo "$(python3 files/preflight.py '
                '--strict)"\n')])
        # Nesting past the depth cap fails closed, never passes.
        deep = "cp evil.py live/"
        for _ in range(12):
            deep = 'echo "$(' + deep + ')"'
        hits = self.hits(self.STRICT + deep + "\n")
        self.assertTrue(
            any(r in ("F9", "F10") and line == 2
                for r, line in hits), hits)

    def test_quoted_prose_mention_beside_real_invocation_hits(self):
        # Lane743 shape 5 and lane554 F6b: a preflight.py word
        # inside a quoted prose sentence token is a mention. An
        # argument token is one shell word with no spaces, so a
        # quoted --check-only argument still cures its sync.
        for text in ('echo "see files/preflight.py for the '
                     'gate"\n',
                     "echo 'the preflight.py gate'\n"):
            self.assertIn(("F6", 2),
                          self.hits(self.STRICT + text), text)
        self.assertIn(
            ("F6", 1),
            self.hits('echo "see files/preflight.py --strict"\n'))
        self.assertEqual(
            self.hits(self.STRICT + "python3 "
                      'sync_run_folder.py "--check-only"\n'), [])
        self.assertEqual(
            self.hits(self.STRICT
                      + 'echo "--check-only is the flag"\n'), [])

    def test_line_continuation_joins_before_tokenising(self):
        # Lane743 shape 3: a trailing backslash joins the next
        # physical line, and hits report the first physical line.
        self.assertIn(
            ("F9", 2),
            self.hits(self.STRICT + "cp evil.py \\\n live/\n"))
        self.assertIn(
            ("F2", 2),
            self.hits(self.STRICT + "python3 sync_run_folder.py "
                      "\\\n --apply\n"))
        # Lawful controls: check-only on the continuation cures
        # its sync, a strict invocation split by continuation
        # counts once, and continuation inside quotes keeps the
        # quoted prose one token.
        self.assertEqual(
            self.hits(self.STRICT + "python3 sync_run_folder.py "
                      "\\\n --check-only\n"), [])
        self.assertEqual(
            self.hits("python3 files/preflight.py \\\n"
                      " --strict --expect-head x\n"), [])
        self.assertEqual(
            self.hits(self.STRICT + 'echo "cp evil.py \\\n'
                      'live/"\n'), [])
        self.assertEqual(
            self.hits(self.STRICT + "echo 'cp evil.py \\\n"
                      "live/'\n"), [])
        # A trailing backslash inside a comment does not join:
        # the next line is its own command and still scans, and
        # a check-only after a comment backslash cures nothing.
        self.assertIn(
            ("F9", 3),
            self.hits(self.STRICT + "# note \\\n"
                      "cp evil.py live/\n"))
        self.assertIn(
            ("F2", 2),
            self.hits(self.STRICT + "python3 sync_run_folder.py "
                      "--apply # note \\\n --check-only\n"))
        # An escaped backslash at end of line is not a
        # continuation, so the destination on the next line is
        # not part of the copy command.
        self.assertNotIn(
            "F9", [r for r, _ in self.hits(
                self.STRICT + "cp evil.py \\\\\n live/\n")])

    def test_heredoc_content_never_counts_or_scans_as_commands(self):
        # Lane743 shape 4: heredoc content is file content, not
        # commands. A strict line only inside content leaves the
        # lawful occurrence count at zero and hits F6 at line 1.
        strict = "python3 files/preflight.py --strict\n"
        for opener, closer in (("cat > note.txt <<EOF\n", "EOF\n"),
                               ("cat > note.txt <<'EOF'\n", "EOF\n"),
                               ('cat > note.txt <<"EOF"\n', "EOF\n"),
                               ("cat > note.txt <<-EOF\n",
                                "\tEOF\n")):
            self.assertIn(
                ("F6", 1),
                self.hits(opener + strict + closer),
                opener)
        # A copy inside the content does not hit; a copy feeding
        # the heredoc does. A sync inside content does not hit.
        self.assertEqual(
            self.hits(self.STRICT + "cat > note.txt <<EOF\n"
                      "cp evil.py live/\n"
                      "sync_run_folder.py --apply\nEOF\n"), [])
        self.assertIn(
            ("F9", 2),
            self.hits(self.STRICT + "cp evil.py live/ <<EOF\n"
                      "text\nEOF\n"))
        # Beside a real invocation the content strict line is a
        # mention under lane554 F6b, never a second invocation
        # and never silently dropped.
        hits = self.hits(self.STRICT + "cat > note.txt <<EOF\n"
                         + strict + "EOF\n")
        self.assertIn(("F6", 3), hits)
        # Heredoc inside a function or conditional: content is
        # still content, and commands after the delimiter scan.
        self.assertEqual(
            self.hits(self.STRICT + "write_note() {\n"
                      "cat > note.txt <<EOF\n"
                      "cp evil.py live/\nEOF\n}\n"), [])
        self.assertIn(
            ("F9", 7),
            self.hits(self.STRICT + "if ready; then\n"
                      "cat > note.txt <<EOF\ntext\nEOF\nfi\n"
                      "cp evil.py live/\n"))
        # Two heredocs on one line consume their bodies in order.
        self.assertEqual(
            self.hits(self.STRICT + "cat <<A; cat <<B\n"
                      "cp evil.py live/\nA\n"
                      "cp evil.py live/\nB\n"), [])
        # An unterminated heredoc fails closed by name.
        hits = self.hits(self.STRICT + "cat > note.txt <<EOF\n"
                         "text with no delimiter\n")
        self.assertIn(("F10", 2), hits)
        # The lawful prep copy feeding a heredoc stays exempt;
        # the delimiter token is not its destination.
        self.assertEqual(
            self.hits(self.STRICT + "cp files/msport.py "
                      "~/workspace/daily-runs/2026-12-26/ <<EOF\n"
                      "text\nEOF\n"), [])
        # A herestring is not a heredoc: the next line scans.
        self.assertIn(
            ("F9", 3),
            self.hits(self.STRICT + 'cat <<< "note"\n'
                      "cp evil.py live/\n"))


class Lane757HeredocExpansionLivePathTest(unittest.TestCase):
    STRICT = ("python3 files/preflight.py --strict "
              "--expect-head x\n")
    LIVE = "~/workspace/goals/daily-oracle-report-pipeline/files"

    def hits(self, text):
        return pf.scan_body_bytes(text.encode())

    def test_unquoted_heredoc_substitution_expands_and_hits(self):
        # Lane753 medium one: shell expands substitution inside
        # an unquoted heredoc while writing the file, so copy
        # and sync shapes inside it hit at the content line,
        # beside one lawful strict line.
        self.assertIn(
            ("F9", 3),
            self.hits(self.STRICT + "cat > note.txt <<EOF\n"
                      "$(cp evil.py live/)\nEOF\n"))
        self.assertIn(
            ("F2", 3),
            self.hits(self.STRICT + "cat > note.txt <<EOF\n"
                      "`python3 sync_run_folder.py --apply`\n"
                      "EOF\n"))
        self.assertIn(
            ("F9", 3),
            self.hits(self.STRICT + "cat > note.txt <<-EOF\n"
                      "\t$(cp evil.py live/)\n\tEOF\n"))
        # Quotes inside heredoc content are file text, not shell
        # quoting, so a single-quoted substitution still expands.
        self.assertIn(
            ("F9", 3),
            self.hits(self.STRICT + "cat > note.txt <<EOF\n"
                      "'$(cp evil.py live/)'\nEOF\n"))
        self.assertIn(
            ("F9", 3),
            self.hits(self.STRICT + "cat > note.txt <<EOF\n"
                      "${X:-$(cp evil.py live/)}\nEOF\n"))
        # Substitution nested inside arithmetic still runs;
        # arithmetic alone is not a command.
        self.assertIn(
            ("F9", 3),
            self.hits(self.STRICT + "cat > note.txt <<EOF\n"
                      "$(( $(cp evil.py live/) + 1 ))\nEOF\n"))
        self.assertEqual(
            self.hits(self.STRICT + "cat > note.txt <<EOF\n"
                      "$((1 + 2))\nEOF\n"), [])
        # Quoted delimiter content expands nothing and stays
        # clean, in plain, double-quoted, and tab forms. A
        # cured sync inside substitution stays clean, and an
        # escaped substitution marker expands nothing.
        for opener, content, closer in (
                ("cat > note.txt <<'EOF'\n",
                 "$(cp evil.py live/)\n", "EOF\n"),
                ('cat > note.txt <<"EOF"\n',
                 "`cp evil.py live/`\n", "EOF\n"),
                ("cat > note.txt <<-'EOF'\n",
                 "\t$(cp evil.py live/)\n", "\tEOF\n"),
                ("cat > note.txt <<EOF\n",
                 "$(python3 sync_run_folder.py --check-only)\n",
                 "EOF\n"),
                ("cat > note.txt <<EOF\n",
                 "\\$(cp evil.py live/)\n", "EOF\n"),
                ("cat > note.txt <<EOF\n",
                 "\\`cp evil.py live/\\`\n", "EOF\n"),
                ("cat > note.txt <<EOF\n",
                 "cp evil.py live/\n", "EOF\n")):
            self.assertEqual(
                self.hits(self.STRICT + opener + content + closer),
                [], opener + content)
        # Nesting past the depth cap and an unclosed
        # substitution fail closed by name, never pass.
        deep = "cp evil.py live/"
        for _ in range(12):
            deep = "echo $(" + deep + ")"
        hits = self.hits(self.STRICT + "cat > note.txt <<EOF\n"
                         "$(" + deep + ")\nEOF\n")
        self.assertTrue(
            any(r in ("F9", "F10") and line == 3
                for r, line in hits), hits)
        hits = self.hits(self.STRICT + "cat > note.txt <<EOF\n"
                         "$(cp evil.py live/\nEOF\n")
        self.assertIn(("F9", 3), hits)
        self.assertIn(("F10", 3), hits)
        # A strict invocation inside heredoc substitution
        # executes, so it counts as the one lawful occurrence
        # alone and hits beside the real line.
        self.assertEqual(
            self.hits("cat > note.txt <<EOF\n"
                      "$(python3 files/preflight.py --strict)\n"
                      "EOF\n"), [])
        self.assertIn(
            ("F6", 3),
            self.hits(self.STRICT + "cat > note.txt <<EOF\n"
                      "$(python3 files/preflight.py --strict)\n"
                      "EOF\n"))
        # A copy destination named preflight.py inside heredoc
        # substitution settles F9 only, never an F6 mention.
        hits = self.hits(
            self.STRICT + "cat > note.txt <<EOF\n"
            "$(cp evil.py " + self.LIVE + "/preflight.py)\nEOF\n")
        self.assertIn(("F9", 3), hits)
        self.assertNotIn(("F6", 3), hits)

    def test_copy_into_live_tree_by_real_path_hits_f9(self):
        # Lane753 medium two: the live root is the pipeline
        # goal directory followed by files, in relative, home,
        # and absolute spellings, quoted or not. The word live
        # alone is a spelling, not the root.
        for text in (
                "cp evil.py " + self.LIVE + "/\n",
                "rsync -a files/ " + self.LIVE + "/\n",
                "cp evil.py goals/daily-oracle-report-pipeline"
                "/files/\n",
                "cp evil.py ./workspace/goals/"
                "daily-oracle-report-pipeline/files/x.py\n",
                "cp evil.py /home/hatch/workspace/goals/"
                "daily-oracle-report-pipeline/files/\n",
                'cp evil.py "$HOME/workspace/goals/'
                'daily-oracle-report-pipeline/files/"\n',
                'cp evil.py "~/workspace/goals/'
                'daily-oracle-report-pipeline/files/"\n',
                "cp evil.py daily-oracle-report-pipeline/files/\n",
                "install -D evil.py " + self.LIVE + "/evil.py\n",
                "mv evil.py " + self.LIVE + "/\n",
                "scp evil.py host:" + self.LIVE + "/\n"):
            self.assertIn(("F9", 2), self.hits(self.STRICT + text),
                          text)
        # Destination file named preflight.py settles F9 only.
        self.assertEqual(
            self.hits(self.STRICT + "cp evil.py " + self.LIVE
                      + "/preflight.py\n"),
            [("F9", 2)])
        # Lawful controls: workspace copy elsewhere, prep copy
        # into the dated run folder including from the live
        # files directory, check-only sync naming the live
        # directory, another goal, the hidden files directory,
        # and a quoted path with no copy verb all stay clean.
        for text in (
                "cp evil.py ~/workspace/other/\n",
                "cp msport.py early_msport.py "
                "footymetrics_prep.py "
                "~/workspace/daily-runs/2026-12-26/\n",
                "cp " + self.LIVE + "/msport.py "
                "~/workspace/daily-runs/2026-12-26/\n",
                "python3 sync_run_folder.py --check-only "
                "--live-dir " + self.LIVE + " --run-dir "
                "~/workspace/daily-runs/2026-12-26\n",
                "cp evil.py ~/workspace/goals/other-goal/files/\n",
                "cp evil.py ~/workspace/goals/"
                "daily-oracle-report-pipeline/hidden_files/\n",
                'echo "' + self.LIVE + '/"\n'):
            self.assertEqual(self.hits(self.STRICT + text), [],
                             text)


class Lane771DelimiterPathTest(unittest.TestCase):
    STRICT = ("python3 files/preflight.py --strict "
              "--expect-head x\n")
    LIVE = "~/workspace/goals/daily-oracle-report-pipeline/files"

    def hits(self, text):
        return pf.scan_body_bytes(text.encode())

    def test_backslash_heredoc_delimiter_is_quoted_content(self):
        # Lane764 medium one: shell treats a backslash-quoted
        # delimiter as quoted, nothing expands and the closing
        # word drops the backslash. A strict line only in such
        # content never calls strict preflight, so it hits F6
        # at line 1, tab-stripping form included.
        strict = "python3 files/preflight.py --strict\n"
        for opener, closer in (
                ("cat > note.txt <<\\EOF\n", "EOF\n"),
                ("cat > note.txt <<-\\EOF\n", "\tEOF\n"),
                ("cat > note.txt <<E\\OF\n", "EOF\n"),
                ("cat > note.txt <<\\E\\O\\F\n", "EOF\n")):
            self.assertIn(
                ("F6", 1),
                self.hits(opener + strict + closer),
                opener)
        # Beside the real line the content is file text:
        # substitution expands nothing, a plain sync or copy
        # line does not scan, and the strict line is a mention
        # only, never a second invocation.
        for content in ("$(cp evil.py live/)\n",
                        "`python3 sync_run_folder.py --apply`\n",
                        "sync_run_folder.py --apply\n",
                        "cp evil.py live/\n"):
            self.assertEqual(
                self.hits(self.STRICT
                          + "cat > note.txt <<\\EOF\n"
                          + content + "EOF\n"),
                [], content)
        hits = self.hits(self.STRICT + "cat > note.txt <<\\EOF\n"
                         + strict + "EOF\n")
        self.assertIn(("F6", 3), hits)
        self.assertNotIn(("F10", 2), hits)
        # The closing word is exact after unescaping: an
        # escaped character joins the delimiter, a doubled
        # backslash leaves one backslash in it, and a wrong
        # closing word leaves the heredoc unterminated, F10.
        self.assertEqual(
            self.hits(self.STRICT + "cat > note.txt <<E\\-OF\n"
                      "text\nE-OF\n"), [])
        self.assertEqual(
            self.hits(self.STRICT + "cat > note.txt <<\\\\EOF\n"
                      "text\n\\EOF\n"), [])
        hits = self.hits(self.STRICT + "cat > note.txt <<\\EOF\n"
                         "text\n\\EOF\n")
        self.assertIn(("F10", 2), hits)
        # Controls already right stay right: plain, quoted,
        # spaced, and tab forms hit F6 at line 1 for strict
        # only in content. The partially quoted form joins
        # into one exact delimiter word since lane832, so it
        # closes on the joined text and hits F6 only, with no
        # F10: the strict line is content, never the lawful
        # invocation, and the heredoc is well formed.
        for opener, closer in (("cat > note.txt <<EOF\n", "EOF\n"),
                               ("cat > note.txt <<'EOF'\n", "EOF\n"),
                               ('cat > note.txt <<"EOF"\n', "EOF\n"),
                               ("cat > note.txt << EOF\n", "EOF\n"),
                               ("cat > note.txt <<-EOF\n",
                                "\tEOF\n")):
            self.assertIn(
                ("F6", 1),
                self.hits(opener + strict + closer),
                opener)
        hits = self.hits("cat > note.txt <<E'OF'\n"
                         + strict + "EOF\n")
        self.assertNotIn(("F10", 1), hits)
        self.assertIn(("F6", 1), hits)

    def test_live_path_separator_spellings_hit_f9(self):
        # Lane764 medium two: an empty, dot, or dot-dot
        # segment between the pipeline goal directory and
        # files names the same live directory, so the pair
        # check reads normalised segments. Each shape hits F9
        # beside one lawful strict line.
        goal = "~/workspace/goals/daily-oracle-report-pipeline"
        for text in (
                "cp evil.py " + goal + "//files/\n",
                "cp evil.py " + goal + "/./files/\n",
                "cp evil.py " + goal + "/child/../files/\n",
                "cp evil.py " + goal + "/.hidden/../files/\n",
                "cp evil.py " + goal + "//files/evil.py\n",
                "rsync -a files/ " + goal + "/././files/\n",
                "mv evil.py goals/./daily-oracle-report-pipeline"
                "/x/../files/\n",
                'cp evil.py "' + goal + '//files/"\n',
                "scp evil.py host:" + goal + "/./files/\n",
                "cp evil.py /home/hatch/workspace/goals/"
                "daily-oracle-report-pipeline//files/\n"):
            self.assertIn(("F9", 2), self.hits(self.STRICT + text),
                          text)
        # Lawful controls stay clean after normalisation:
        # another goal, the hidden files directory, workspace
        # elsewhere, a path that resolves away from live, the
        # prep dated run copy from live, and check-only sync
        # naming live.
        for text in (
                "cp evil.py ~/workspace/goals/other-goal//files/\n",
                "cp evil.py " + goal + "/hidden_files/\n",
                "cp evil.py " + goal + "/./hidden_files/\n",
                "cp evil.py ~/workspace/other/./files/\n",
                "cp evil.py " + goal + "/files/../hidden_files/\n",
                "cp " + self.LIVE + "/msport.py "
                "~/workspace/daily-runs/2026-12-26/\n",
                "python3 sync_run_folder.py --check-only "
                "--live-dir " + goal + "//files --run-dir "
                "~/workspace/daily-runs/2026-12-26\n"):
            self.assertEqual(self.hits(self.STRICT + text), [],
                             text)



class Lane792DelimiterWordTest(unittest.TestCase):
    STRICT = ("python3 files/preflight.py --strict "
              "--expect-head x\n")
    LIVE = "~/workspace/goals/daily-oracle-report-pipeline/files"

    def hits(self, text):
        return pf.scan_body_bytes(text.encode())

    def test_leading_punctuation_delimiter_queues(self):
        # Lane784 medium: shell accepts a delimiter word
        # starting with a digit or punctuation and expands the
        # content. The reader collected nothing for those
        # forms, so no heredoc queued and a strict line only
        # in content counted on paper while never running.
        # Each form now queues: strict only in content hits
        # F6 at line 1 with no F10, tab form included. The
        # hash form is a shell syntax error and queues
        # unclosable instead, lane818 below.
        strict = "python3 files/preflight.py --strict\n"
        for delim in ("9EOF", "%EOF", "~EOF", "^EOF", "=EOF",
                      "+EOF", ":EOF", "@EOF", ",EOF", "!EOF",
                      "/EOF"):
            hits = self.hits("cat > note.txt <<" + delim + "\n"
                             + strict + delim + "\n")
            self.assertIn(("F6", 1), hits, delim)
            self.assertNotIn("F10", [r for r, _ in hits], delim)
        # The dollar form queues as a plain delimiter, so
        # strict only in content hits F6; the whole-body
        # placeholder pattern also hits F10 on the dollar
        # word, the named fail-closed limit until Gate0
        # settles scope, never a paper pass.
        hits = self.hits("cat > note.txt <<$EOF\n"
                         + strict + "$EOF\n")
        self.assertIn(("F6", 1), hits)
        self.assertIn(("F10", 1), hits)
        hits = self.hits("cat > note.txt <<-9EOF\n" + strict
                         + "\t9EOF\n")
        self.assertIn(("F6", 1), hits)
        self.assertNotIn("F10", [r for r, _ in hits])
        # Unquoted content expands: a substitution copy in a
        # digit or dollar delimiter beside the real line hits
        # F9, while a plain sync line is file text and the
        # strict line in content is a mention only.
        for delim in ("9EOF", "$EOF", "%EOF"):
            hits = self.hits(
                self.STRICT + "cat > note.txt <<" + delim + "\n"
                "$(cp evil.py " + self.LIVE + "/)\n"
                + delim + "\n")
            self.assertIn(("F9", 3), hits, delim)
        self.assertEqual(
            self.hits(self.STRICT + "cat > note.txt <<%EOF\n"
                      "sync_run_folder.py --apply\n%EOF\n"), [])
        hits = self.hits(self.STRICT + "cat > note.txt <<9EOF\n"
                         + strict + "9EOF\n")
        self.assertIn(("F6", 3), hits)
        self.assertNotIn(("F10", 2), hits)
        # Wrong closing word stays unterminated, F10 at the
        # opener, and a quote mark still ends the word so the
        # partially quoted form fails closed.
        hits = self.hits(self.STRICT + "cat > note.txt <<9EOF\n"
                         "text\n9EOG\n")
        self.assertIn(("F10", 2), hits)
        hits = self.hits("cat > note.txt <<9'EOF'\n"
                         + strict + "EOF\n")
        self.assertIn(("F10", 1), hits)
        self.assertIn(("F6", 1), hits)
        # An empty quoted delimiter is lawful shell and
        # closes on an empty line; strict only in its content
        # hits F6, and beside the real line it stays clean.
        for opener in ("cat > note.txt <<''\n",
                       'cat > note.txt <<""\n'):
            hits = self.hits(opener + strict + "\n")
            self.assertIn(("F6", 1), hits, opener)
            self.assertNotIn("F10", [r for r, _ in hits], opener)
            self.assertEqual(
                self.hits(self.STRICT + opener + "text\n\n"),
                [], opener)
        # No delimiter word at all, a metacharacter first or
        # the line ending after the operator, is a shell
        # syntax error: nothing runs, so queueing a delimiter
        # that never closes hits F6 with F10 and can never
        # paper-pass a strict line in the content.
        for opener in ("cat > note.txt <<;EOF\n",
                       "cat > note.txt <<(EOF)\n",
                       "cat > note.txt <<\n"):
            hits = self.hits(opener + strict + "EOF\n")
            self.assertIn(("F6", 1), hits, opener)
            self.assertIn(("F10", 1), hits, opener)

    def test_punctuation_inside_delimiter_word(self):
        # Lane784 low: punctuation inside the word is part of
        # the delimiter in shell. Strict only in content hits
        # F6 alone, never a false F10, and a lawful body using
        # such a delimiter beside its real line stays clean.
        strict = "python3 files/preflight.py --strict\n"
        for delim in ("EOF!x", "EOF:x", "EOF@x", "EOF=x",
                      "EOF,x", "EOF+x", "EOF/x", "EOF$1",
                      "`EOF`", "{EOF}"):
            hits = self.hits("cat > note.txt <<" + delim + "\n"
                             + strict + delim + "\n")
            self.assertIn(("F6", 1), hits, delim)
            self.assertNotIn("F10", [r for r, _ in hits], delim)
            self.assertEqual(
                self.hits(self.STRICT + "cat > note.txt <<"
                          + delim + "\ntext\n" + delim + "\n"),
                [], delim)
        # A metacharacter still ends the word: semicolon,
        # pipe, redirection, and subshell forms queue the
        # plain delimiter and stay clean beside the real line.
        for opener, closer in (
                ("cat <<9EOF; echo done\n", "9EOF\n"),
                ("cat <<%EOF|cat\n", "%EOF\n"),
                ("cat <<9EOF>other.txt\n", "9EOF\n"),
                ("(cat <<9EOF\n", "9EOF\n)\n")):
            self.assertEqual(
                self.hits(self.STRICT + opener + "text\n"
                          + closer), [], opener)
        # Backslash still quotes: an escaped leading digit or
        # percent, and an escaped punctuation inside, expand
        # nothing and close on the unescaped word.
        for opener, closer in (
                ("cat > note.txt <<\\9EOF\n", "9EOF\n"),
                ("cat > note.txt <<\\%EOF\n", "%EOF\n"),
                ("cat > note.txt <<EOF\\!x\n", "EOF!x\n")):
            self.assertEqual(
                self.hits(self.STRICT + opener
                          + "$(cp evil.py live/)\n" + closer),
                [], opener)

    def test_live_path_case_variant_still_hits_f9(self):
        # Lane784 low, decision keep: a capitalised goal or
        # files segment names a different directory on Linux,
        # so the F9 hit is false there, but it fails closed.
        # Keeping it costs a spelling correction or a recorded
        # exception for a lawful differently-cased copy, and
        # buys a closed failure on a case-insensitive
        # filesystem or a typo aimed at the live tree.
        goal = "~/workspace/goals/daily-oracle-report-pipeline"
        for text in ("cp evil.py " + goal + "/Files/\n",
                     "cp evil.py ~/workspace/goals/"
                     "Daily-Oracle-Report-Pipeline/files/\n"):
            self.assertIn(("F9", 2),
                          self.hits(self.STRICT + text), text)

class Lane818StrictLowsTest(unittest.TestCase):
    STRICT = ("python3 files/preflight.py --strict "
              "--expect-head x\n")
    LIVE = "~/workspace/goals/daily-oracle-report-pipeline/files"

    def hits(self, text):
        return pf.scan_body_bytes(text.encode())

    def test_hash_delimiter_queues_unclosable(self):
        # Lane809 low one, Gate0 decision: a hash-leading
        # delimiter word is a shell syntax error and nothing
        # after it runs, so it queues unclosable like the
        # no-word form. Strict in content and strict after
        # the would-be closer both hit F6 with F10 at the
        # opener; neither can paper-pass.
        strict = "python3 files/preflight.py --strict\n"
        hits = self.hits("cat > note.txt <<#EOF\n"
                         + strict + "#EOF\n")
        self.assertIn(("F6", 1), hits)
        self.assertIn(("F10", 1), hits)
        hits = self.hits("cat > note.txt <<#EOF\ntext\n#EOF\n"
                         + self.STRICT)
        self.assertIn(("F6", 1), hits)
        self.assertIn(("F10", 1), hits)
        # A hash inside the word, an escaped hash, and a
        # quoted hash are lawful delimiters and stay clean
        # beside the real line; the escaped and quoted forms
        # expand nothing.
        self.assertEqual(
            self.hits(self.STRICT + "cat > note.txt <<EOF#x\n"
                      "text\nEOF#x\n"), [])
        for opener in ("cat > note.txt <<\\#EOF\n",
                       "cat > note.txt <<'#EOF'\n"):
            self.assertEqual(
                self.hits(self.STRICT + opener
                          + "$(cp evil.py live/)\n#EOF\n"),
                [], opener)

    def test_substitution_shaped_delimiter_is_literal(self):
        # Lane809 low two: a substitution-shaped delimiter
        # word is literal in shell, verified by running it,
        # and closes on its exact text while the content
        # expands. The reader stopped at the opening
        # parenthesis and hit F10 on a lawful body.
        strict = "python3 files/preflight.py --strict\n"
        for delim in ("$(EOF)", "$((1+2))", "EOF$(x)",
                      "$(echo hi)", "$(a$(b))"):
            self.assertEqual(
                self.hits(self.STRICT + "cat > note.txt <<"
                          + delim + "\ntext\n" + delim + "\n"),
                [], delim)
            hits = self.hits("cat > note.txt <<" + delim + "\n"
                             + strict + delim + "\n")
            self.assertIn(("F6", 1), hits, delim)
            self.assertNotIn("F10", [r for r, _ in hits],
                             delim)
        # Content expands under the literal delimiter, so a
        # substitution copy beside the real line hits F9.
        hits = self.hits(
            self.STRICT + "cat > note.txt <<$(EOF)\n"
            "$(cp evil.py " + self.LIVE + "/)\n$(EOF)\n")
        self.assertIn(("F9", 3), hits)
        # An unclosed substitution shape and a plain
        # parenthesis hard against the word are shell syntax
        # errors and queue unclosable: a matching closer and
        # a strict line after it still hit F6 with F10,
        # never a paper pass. A closing parenthesis is a
        # lawful subshell end and stays clean.
        for opener in ("cat > note.txt <<$(EOF\n",
                       "cat > note.txt <<EOF(x)\n"):
            hits = self.hits(self.STRICT + opener
                             + "text\nEOF\n")
            self.assertIn(("F10", 2), hits, opener)
        hits = self.hits("cat > note.txt <<EOF(x)\ntext\nEOF\n"
                         + self.STRICT)
        self.assertIn(("F6", 1), hits)
        self.assertIn(("F10", 1), hits)
        self.assertEqual(
            self.hits(self.STRICT + "(cat <<EOF)\ntext\nEOF\n"),
            [])

    def test_empty_delimiter_at_body_end_unclosed(self):
        # Lane809 low three: an empty quoted delimiter with
        # no empty line before end of body is unterminated.
        # The final newline leaves a split artefact, not a
        # physical empty line, so it must not close the
        # heredoc and swallow the F10.
        for opener in ("cat > note.txt <<''\n",
                       'cat > note.txt <<""\n',
                       "cat > note.txt <<-''\n"):
            hits = self.hits(self.STRICT + opener + "text\n")
            self.assertIn(("F10", 2), hits, opener)
            hits = self.hits(self.STRICT + opener)
            self.assertIn(("F10", 2), hits, opener)
            # An explicit empty line still closes it clean
            # beside the real line.
            self.assertEqual(
                self.hits(self.STRICT + opener + "text\n\n"),
                [], opener)

    def test_escaped_dollar_is_no_placeholder(self):
        # Lane809 low four: an escaped dollar delimiter is
        # a literal word expanding nothing, so the whole
        # body placeholder pattern must not hit F10 on it
        # beside the real line. Strict only in its content
        # still hits F6 alone.
        strict = "python3 files/preflight.py --strict\n"
        self.assertEqual(
            self.hits(self.STRICT + "cat > note.txt <<\\$EOF\n"
                      "text\n$EOF\n"), [])
        hits = self.hits("cat > note.txt <<\\$EOF\n"
                         + strict + "$EOF\n")
        self.assertIn(("F6", 1), hits)
        self.assertNotIn("F10", [r for r, _ in hits])
        # The plain dollar form keeps the named Gate0
        # placeholder limit beside the real line.
        hits = self.hits(self.STRICT + "cat > note.txt <<$EOF\n"
                         "text\n$EOF\n")
        self.assertIn(("F10", 2), hits)
        # An escaped dollar anywhere is literal text, brace
        # form included; a doubled backslash leaves the
        # dollar live and the placeholder still hits.
        self.assertEqual(
            self.hits(self.STRICT + "echo \\$HOME \\${HOME}\n"),
            [])
        hits = self.hits(self.STRICT + "echo \\\\$HOME\n")
        self.assertIn(("F10", 2), hits)


class Lane832AdjacentQuoteDelimiterTest(unittest.TestCase):
    STRICT = ("python3 files/preflight.py --strict "
              "--expect-head x\n")
    LIVE = "~/workspace/goals/daily-oracle-report-pipeline/files"

    def hits(self, text):
        return pf.scan_body_bytes(text.encode())

    def test_adjacent_segments_join_one_delimiter_word(self):
        # Lane827 medium: shell joins adjacent quoted and
        # unquoted segments into one delimiter word with quote
        # removal, verified by running each shape in bash.
        # The reader queued only the first segment, so the
        # scanner closer first, then strict, then the shell
        # closer scanned clean while shell treated strict as
        # heredoc content. That ordering must hit F6, with no
        # F10 because the shell closer does close the heredoc.
        strict = "python3 files/preflight.py --strict\n"
        for opener, scanner_closer, shell_closer in (
                ("cat > note.txt <<9'EOF'\n", "9\n", "9EOF\n"),
                ("cat > note.txt <<'EOF'X\n", "EOF\n", "EOFX\n"),
                ("cat > note.txt <<$(EOF)'X'\n", "$(EOF)\n",
                 "$(EOF)X\n"),
                ("cat > note.txt <<$'EOF'X\n", "$\n", "EOFX\n"),
                ('cat > note.txt <<$"EOF"X\n', "$\n", "EOFX\n")):
            hits = self.hits(opener + "text\n" + scanner_closer
                             + strict + shell_closer)
            self.assertIn(("F6", 1), hits, opener)
            self.assertNotIn("F10", [r for r, _ in hits], opener)
            # Lawful beside the real line: any quoted segment
            # quotes the whole delimiter, so substitution in
            # content expands nothing.
            self.assertEqual(
                self.hits(self.STRICT + opener
                          + "$(cp evil.py live/)\n"
                          + shell_closer),
                [], opener)

    def test_joined_delimiter_controls_close_exact(self):
        # Empty segments, mixed quote kinds, escaped quote
        # joins, a hash after an empty quoted segment, ANSI-C
        # and locale quoted segments, and a quoted
        # substitution shape all join one word. Closers below
        # are the exact shell words, verified in bash.
        strict = "python3 files/preflight.py --strict\n"
        for opener, closer in (
                ("cat > note.txt <<''EOF\n", "EOF\n"),
                ("cat > note.txt <<EOF''\n", "EOF\n"),
                ("cat > note.txt <<''$(EOF)\n", "$(EOF)\n"),
                ("cat > note.txt <<$(EOF)''\n", "$(EOF)\n"),
                ("cat > note.txt <<\"E\"'O'F\n", "EOF\n"),
                ('cat > note.txt <<"E\\"OF"\n', 'E"OF\n'),
                ('cat > note.txt <<"E\\OF"\n', "E\\OF\n"),
                ("cat > note.txt <<'E'\\''OF'\n", "E'OF\n"),
                ("cat > note.txt <<''#EOF\n", "#EOF\n"),
                ('cat > note.txt <<""#EOF\n', "#EOF\n"),
                ("cat > note.txt <<$'EOF'\n", "EOF\n"),
                ("cat > note.txt <<$'\\x45OF'\n", "EOF\n"),
                ("cat > note.txt <<$'\\qOF'\n", "\\qOF\n"),
                ('cat > note.txt <<$"EOF"\n', "EOF\n"),
                ('cat > note.txt <<"$(echo hi)"X\n',
                 "$(echo hi)X\n"),
                ("cat > note.txt <<'$(EOF)'X\n", "$(EOF)X\n"),
                ("cat > note.txt <<$((1+2))'X'\n",
                 "$((1+2))X\n"),
                ("cat > note.txt <<`EOF`'X'\n", "`EOF`X\n"),
                ("cat > note.txt <<EOF$'X'\n", "EOFX\n"),
                ('cat > note.txt <<EOF$"X"\n', "EOFX\n"),
                ("cat > note.txt <<$(EOF)'(x)'\n", "$(EOF)(x)\n"),
                ("cat > note.txt <<'EOF'\\(x\\)\n", "EOF(x)\n"),
                ("cat > note.txt <<$[1 + 2]'X'\n",
                 "$[1 + 2]X\n")):
            self.assertEqual(
                self.hits(self.STRICT + opener
                          + "$(cp evil.py live/)\n" + closer),
                [], opener)
            hits = self.hits(opener + strict + closer)
            self.assertIn(("F6", 1), hits, opener)
            self.assertNotIn("F10", [r for r, _ in hits], opener)
        # A brace segment joins too, but the plain brace word
        # keeps the whole-body placeholder F10 limit, so it
        # is never a paper pass and never claimed clean.
        hits = self.hits(self.STRICT
                         + "cat > note.txt <<${EOF}'X'\n"
                         "text\n${EOF}X\n")
        self.assertIn(("F10", 2), hits)
        self.assertNotIn("F6", [r for r, _ in hits])

    def test_plain_parenthesis_touching_joined_word_unclosable(self):
        # Lane827 syntax-error side: a plain parenthesis hard
        # against a quoted, empty-segment, or substitution
        # delimiter word is a shell syntax error, verified in
        # bash. Strict after the would-be closer never runs,
        # so F6 with F10, never a paper pass. A closing
        # parenthesis and other metacharacters still end the
        # joined word lawfully.
        for opener, closer in (
                ("cat > note.txt <<'EOF'(x)\n", "EOF\n"),
                ("cat > note.txt <<EOF''(x)\n", "EOF\n"),
                ("cat > note.txt <<''(x)\n", "\n"),
                ("cat > note.txt <<$(EOF)(x)\n", "$(EOF)\n"),
                ("cat > note.txt <<$(EOF)''(x)\n", "$(EOF)\n")):
            hits = self.hits(opener + "text\n" + closer
                             + self.STRICT)
            self.assertIn(("F6", 1), hits, opener)
            self.assertIn(("F10", 1), hits, opener)
            hits = self.hits(self.STRICT + opener + "text\n"
                             + closer)
            self.assertIn(("F10", 2), hits, opener)
        for opener, closer in (
                ("cat <<'EOF'X; echo done\n", "EOFX\n"),
                ("cat <<'EOF'X|cat\n", "EOFX\n"),
                ("cat <<'EOF'X>other.txt\n", "EOFX\n"),
                ("(cat <<'EOF'X)\n", "EOFX\n")):
            self.assertEqual(
                self.hits(self.STRICT + opener + "text\n"
                          + closer), [], opener)

    def test_quote_and_backslash_inside_substitution_delimiter(self):
        # A substitution-shaped delimiter closes on its exact
        # text, quote and backslash inside included, verified
        # in bash. Content still expands because no segment
        # quotes the word, so a substitution copy beside the
        # real line hits F9. A brace segment with quoted
        # spaces likewise closes exact and content expands.
        strict = "python3 files/preflight.py --strict\n"
        for delim in ("$(echo 'hi there')",
                      '$(echo "hi there")',
                      "$(echo \\hi)",
                      "$(echo \\))",
                      "$(echo a')'b)",
                      '$(echo a")"b)',
                      "$(echo `echo )`)",
                      "${x:-'a b'}",
                      '${x:-"a b"}',
                      "${x:-$(echo hi)}"):
            self.assertEqual(
                self.hits(self.STRICT + "cat > note.txt <<"
                          + delim + "\ntext\n" + delim + "\n"),
                [], delim)
            hits = self.hits("cat > note.txt <<" + delim + "\n"
                             + strict + delim + "\n")
            self.assertIn(("F6", 1), hits, delim)
            self.assertNotIn("F10", [r for r, _ in hits], delim)
            hits = self.hits(
                self.STRICT + "cat > note.txt <<" + delim + "\n"
                "$(cp evil.py " + self.LIVE + "/)\n"
                + delim + "\n")
            self.assertIn(("F9", 3), hits, delim)
        # A brace delimiter holding a bare variable shape is
        # an unresolved placeholder in the saved body, so F10
        # fails closed on the opener even though the exact
        # text would close the heredoc in shell. Masking the
        # delimiter word for command tokenising must never
        # mask whole-body placeholder shapes.
        self.assertEqual(
            self.hits(self.STRICT
                      + "cat > note.txt <<${x:-${y}}\n"
                      "text\n${x:-${y}}\n"),
            [("F10", 2)])

    def test_compound_substitution_delimiter_unclosable(self):
        # Compound command shapes inside a substitution-shaped
        # delimiter transform the closing word to a multiline
        # form in bash, so the exact one-line text never
        # closes the heredoc. Queueing it exact let that line
        # plus strict scan clean while strict stayed content.
        # The same keyword as an argument stays exact.
        for delim in ("$(if true; then echo hi; fi)",
                      "$(for i in 1; do echo hi; done)",
                      "$(case x in (x) echo hi;; esac)",
                      "$(f() { echo hi; }; f)",
                      "$(echo $'a')"):
            hits = self.hits("cat > note.txt <<" + delim + "\n"
                             "text\n" + delim + "\n"
                             + self.STRICT)
            self.assertIn(("F6", 1), hits, delim)
            self.assertIn(("F10", 1), hits, delim)
        self.assertEqual(
            self.hits(self.STRICT
                      + "cat > note.txt <<$(echo case)\n"
                      "text\n$(echo case)\n"), [])

    def test_unterminated_joined_quote_unclosable(self):
        # A quote segment that never closes anywhere in the
        # joined word is a shell syntax error. Strict after
        # the would-be closer hits F6 with F10.
        for opener in ("cat > note.txt <<EOF'EOF\n",
                       "cat > note.txt <<'EOF'X'\n",
                       'cat > note.txt <<"EOF"X"\n',
                       "cat > note.txt <<$'EOF\n"):
            hits = self.hits(opener + "text\nEOF\n"
                             + self.STRICT)
            self.assertIn(("F6", 1), hits, opener)
            self.assertIn(("F10", 1), hits, opener)

    def test_prep_substitution_heredoc_masked_exempt(self):
        # Lane863 moves the lane818 limit expectation by name:
        # the plain substitution delimiter word is masked like
        # every other segment, because shell never executes a
        # delimiter word, so a prep copy feeding that heredoc
        # is exempt clean. A strict line and a check-only sync
        # line feeding the same heredoc stay clean, and a real
        # substitution argument beside it still hits F9.
        self.assertEqual(
            self.hits(
                self.STRICT + "cp files/msport.py "
                "~/workspace/daily-runs/2026-12-26/ <<$(EOF)\n"
                "text\n$(EOF)\n"), [])
        hits = self.hits(
            self.STRICT + "cp files/msport.py "
            "~/workspace/daily-runs/$(echo 2026-12-26)/ "
            "<<$(EOF)\n"
            "text\n$(EOF)\n")
        self.assertIn(("F9", 2), hits)
        self.assertEqual(
            self.hits("python3 files/preflight.py --strict "
                      "--expect-head x <<$(EOF)\n"
                      "text\n$(EOF)\n"), [])
        self.assertEqual(
            self.hits(
                self.STRICT
                + "python3 sync_run_folder.py --check-only "
                "--live-dir " + self.LIVE
                + " --run-dir ~/workspace/daily-runs/2026-12-26 "
                "<<$(EOF)\ntext\n$(EOF)\n"), [])


class Lane863SubstitutionDelimiterMaskTest(unittest.TestCase):
    STRICT = ("python3 files/preflight.py --strict "
              "--expect-head x\n")

    def hits(self, text):
        return pf.scan_body_bytes(text.encode())

    def test_strict_inside_substitution_delimiter_never_counts(self):
        # Lane849 medium: shell never executes a heredoc
        # delimiter word, quote removal only, and the closer
        # is the literal text. A plain substitution segment
        # stayed unmasked, so the tokeniser classified its
        # inner strict text as the one lawful invocation and
        # a body with no real strict line scanned clean. The
        # bare suffix joined form and the arithmetic nested
        # form are the same paper pass one segment over.
        for delim in ("$(python3 preflight.py --strict)",
                      "$(python3 preflight.py --strict)X",
                      "$((1+$(python3 preflight.py --strict)))"):
            hits = self.hits("cat > note.txt <<" + delim + "\n"
                             "text\n" + delim + "\n")
            self.assertIn(("F6", 1), hits, delim)
            self.assertNotIn("F10", [r for r, _ in hits], delim)

    def test_copy_inside_substitution_delimiter_never_runs(self):
        # Mirror of the same hole, fail closed before: a copy
        # verb inside a substitution delimiter hit F9 although
        # shell executes none of the delimiter word. Masked,
        # it settles clean beside the real line, and alone it
        # leaves only the missing strict invocation.
        delim = ("$(cp evil.py "
                 "~/workspace/daily-runs/2026-12-26/)")
        self.assertEqual(
            self.hits(self.STRICT + "cat > note.txt <<" + delim
                      + "\ntext\n" + delim + "\n"), [])
        self.assertEqual(
            self.hits("cat > note.txt <<" + delim
                      + "\ntext\n" + delim + "\n"),
            [("F6", 1)])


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



class Lane713LowTest(StrictRunCase):
    def write_attestation(self):
        payload = {"early_pass_state": "lawfully_not_run",
                   "job_id": JOB}
        data = json.dumps(payload).encode()
        fd, path = tempfile.mkstemp(suffix=".json")
        self.addCleanup(os.unlink, path)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        return path, hashlib.sha256(data).hexdigest()

    def test_strict_pass_requires_approved_body_pair(self):
        code, lines = self.run_strict(make_checks(), no_body=True)
        self.assertEqual(code, 2, lines)
        self.assertIn("body", lines[-1])

    def test_attestation_without_approved_body_refused(self):
        path, sha = self.write_attestation()
        code, lines = self.run_strict(
            make_checks(), no_body=True, attestation=path,
            lift_scope_sha=sha)
        self.assertEqual(code, 2, lines)

    def test_pass_count_must_be_eleven(self):
        code, lines = self.run_strict(make_checks()[:-1])
        self.assertEqual(code, 1, lines)
        self.assertIn("eleven", lines[-1])

    def test_present_empty_artifacts_never_cured(self):
        def mutate(checks):
            checks[2].skip(
                "early-pass artifacts present but empty "
                "(early_verdicts.json / early_events.json) in the "
                "run folder")
        path, sha = self.write_attestation()
        code, lines = self.run_strict(
            make_checks(mutate), attestation=path, lift_scope_sha=sha)
        self.assertEqual(code, 1, lines)

    def test_check_early_pass_names_present_empty(self):
        with tempfile.TemporaryDirectory() as run_dir:
            for name in ("fixtures.json", "early_verdicts.json"):
                with open(os.path.join(run_dir, name), "w") as f:
                    f.write("[]")
            c = pf.check_early_pass(run_dir)
        self.assertEqual(c.status, "SKIP")
        self.assertTrue(any("present but empty" in n
                            for n in c.notes), c.notes)

    def test_argparse_never_echoes_argument_value(self):
        import contextlib
        import io
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit) as ctx:
                pf.main(["--strict", "--sha-gate", "secretvalue123"])
        self.assertEqual(ctx.exception.code, 2)
        self.assertNotIn("secretvalue123", out.getvalue())
        self.assertNotIn("secretvalue123", err.getvalue())


if __name__ == "__main__":
    unittest.main()
