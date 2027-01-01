"""Local CI gate (16 Dec 2026) plus hosted sharded suite (30 Dec 2026).

The exact suite runs on hosted standard runners as four matrix
shards on every pull request and on every push to main, so a merged
head carries its own hosted proof instead of an empty status. The
other hosted workflows stay manual-only. The local gate script
still runs weaken-scan, writing-scan and the suites, recording
proof bound to the exact head commit.
"""
import glob
import hashlib
import os
import re
import subprocess
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


class LocalCiGateTests(unittest.TestCase):
    def test_gate_script_exists_with_modes_and_proof(self):
        script = read("scripts/local-ci-gate.sh")
        for token in ("weaken-scan", "writing-scan", "nightly",
                      "local-gate-proof", "rev-parse HEAD"):
            self.assertIn(token, script)

    def test_hosted_workflows_are_manual_only(self):
        # ci.yml is the hosted exact-suite exception since 30 Dec
        # 2026, and since 1 Jan 2027 it also runs on push to main
        # so every merged head gets its own hosted run. ci-gates.yml
        # runs the cheap gates on pull requests and on push to main.
        # Every other hosted workflow stays manual-only, no other
        # workflow triggers on push, and none triggers on schedule.
        for name in ("qa.yml", "ci.yml", "app-ci.yml", "qa-nightly.yml"):
            text = read(os.path.join(".github", "workflows", name))
            self.assertIn("workflow_dispatch", text, name)
            self.assertNotIn("schedule:", text, name)
            if name == "ci.yml":
                self.assertIn("\n  pull_request:", text, name)
                self.assertIn("\n  push:\n    branches: [main]", text, name)
                self.assertIn("shard: [0, 1, 2, 3]", text, name)
            else:
                self.assertNotIn("\n  push:", text, name)
                self.assertNotIn("\n  pull_request:", text, name)

    def test_push_to_main_hosted_proof_shape(self):
        # A merged head is proven only by a hosted run at that exact
        # sha, so push runs group by sha and never cancel each
        # other, while pull request runs keep cancelling superseded
        # branch heads. Q100 reads the pull request body, so it runs
        # on pull_request events only and stays full strength there.
        ci = read(os.path.join(".github", "workflows", "ci.yml"))
        gates = read(os.path.join(".github", "workflows", "ci-gates.yml"))
        for text in (ci, gates):
            self.assertIn("\n  push:\n    branches: [main]", text)
            self.assertIn("github.event_name == 'push'", text)
            self.assertIn("github.sha", text)
            self.assertIn(
                "cancel-in-progress: ${{ github.event_name != 'push' }}",
                text)
        self.assertIn("ci-push-", ci)
        self.assertIn("ci-gates-push-", gates)
        self.assertIn(
            "- name: Q100 Definition of Done checklist in PR body\n"
            "        if: github.event_name == 'pull_request'",
            gates)
        # No other workflow gains a push trigger in this change.
        for path in sorted(glob.glob(
                os.path.join(ROOT, ".github", "workflows", "*.yml"))):
            if os.path.basename(path) in ("ci.yml", "ci-gates.yml"):
                continue
            with open(path, encoding="utf-8") as fh:
                self.assertNotIn("\n  push:", fh.read(), path)

    def test_workflow_run_scalars_are_valid_yaml(self):
        # Regression (B45): an unquoted run scalar holding ": " made
        # app-ci.yml invalid YAML, so GitHub rejected the workflow in
        # 0s with no steps run. PyYAML is not a repo dependency, so
        # guard the exact failure shape with the standard library:
        # a plain (unquoted, non-block) run value must not contain
        # a colon followed by a space. Use a block scalar instead.
        workflows = sorted(glob.glob(
            os.path.join(ROOT, ".github", "workflows", "*.yml")))
        self.assertTrue(workflows)
        for path in workflows:
            with open(path, encoding="utf-8") as fh:
                for lineno, line in enumerate(fh, 1):
                    match = re.match(r"^\s*(?:-\s+)?run:\s+(\S.*)$", line)
                    if not match:
                        continue
                    value = match.group(1).strip()
                    if value[0] in "|>'\"":
                        continue
                    self.assertNotIn(
                        ": ", value,
                        "%s:%d plain run scalar breaks YAML; "
                        "use a block scalar" % (path, lineno))

    def test_docs_name_local_gate_as_merge_road(self):
        self.assertIn("local-ci-gate", read("AGENT-QA.md"))
        self.assertIn("local-ci-gate", read("docs/local-ci-gate.md"))

    # rule-map: D36 effect=gate lines=10
    def test_pr_mode_runs_ci_gates_security_and_baseline(self):
        script = read("scripts/local-ci-gate.sh")
        pr_case = script.split("  pr)")[1].split("  nightly|full)")[0]
        for token in ("ci-gates.mjs q57", "ci-gates.mjs q58",
                      "ci-gates.mjs q71", "ci-gates.mjs q100",
                      "ci-gates.mjs q104", "security-scan.mjs",
                      "--sbom-out", "run baseline-gate",
                      "ci-gates-u5.test.mjs"):
            self.assertIn(token, pr_case)
        self.assertIn("baseline_gate.py", script)


class LocalCiGateFailClosedTests(unittest.TestCase):
    def test_no_silent_diff_fallback_or_unlocked_run(self):
        script = read("scripts/local-ci-gate.sh")
        # Invalid BASE must not fall back to an empty diff that
        # weaken-scan then passes.
        self.assertNotIn('|| git diff HEAD', script)
        self.assertIn('rev-parse --verify', script)
        # Missing flock must stop the gate, not run unlocked.
        self.assertNotIn('if command -v flock', script)
        # Unknown mode is rejected before any scan runs.
        self.assertLess(script.index('unknown mode'),
                        script.index('run weaken-scan'))
        # A failed proof write must fail the gate.
        self.assertIn('proof write failed', script)

    def test_invalid_base_and_mode_exit_nonzero_fast(self):
        for env, args in (({"BASE": "no-such-ref-xyz"}, ["pr"]),
                          ({}, ["bogus-mode"])):
            run_env = dict(os.environ, **env)
            proc = subprocess.run(
                ["sh", "scripts/local-ci-gate.sh", *args],
                cwd=ROOT, env=run_env, capture_output=True,
                text=True, timeout=60)
            self.assertNotEqual(proc.returncode, 0, proc.stdout)
            self.assertNotIn("status=pass", proc.stdout)


class OrphanRuleAuditCallerTests(unittest.TestCase):
    """S4 caller seam: the merge gate runs the orphan rule audit
    against the pinned S1 registry, beside weaken-scan, with neither
    census allow flag on the caller line. The registry lands in the
    S1 serial slot before S4, so an absent registry or a pin
    mismatch fails the gate closed by name, never passes silently.
    """

    PIN = ("352713c5f98a9dfdf1a04be9c9fd1a00a00b9fd791d88df30a45a96681e"
           "b24fd")

    def caller_lines(self):
        # rule-map: D23 effect=gate
        script = read("scripts/local-ci-gate.sh")
        lines = script.splitlines()
        start = None
        for index, line in enumerate(lines):
            if "run orphan-rule-audit" in line:
                start = index
                break
        # rule-map: D23 effect=gate
        self.assertIsNotNone(
            start, "gate script has no orphan-rule-audit step")
        block = [lines[start]]
        while block[-1].rstrip().endswith("\\"):
            start += 1
            block.append(lines[start])
        return script, "\n".join(block)

    def test_caller_beside_weaken_scan_with_pinned_registry(self):
        script, block = self.caller_lines()
        self.assertLess(script.index("run weaken-scan"),
                        script.index("run orphan-rule-audit"))
        self.assertIn("files/orphan_rule_audit.py", block)
        self.assertIn("--registry docs/directive-registry.json",
                      block)
        self.assertIn("--registry-sha256 " + self.PIN, block)
        self.assertIn('--base "$BASE"', block)
        self.assertIn("--head HEAD", block)

    def test_pin_matches_registry_file_in_tree(self):
        with open(os.path.join(ROOT, "docs", "directive-registry.json"),
                  "rb") as fh:
            digest = hashlib.sha256(fh.read()).hexdigest()
        self.assertEqual(self.PIN, digest)

    def test_caller_line_carries_neither_allow_flag(self):
        _, block = self.caller_lines()
        self.assertNotIn("--allow-warn", block)
        self.assertNotIn("--allow-empty-diff", block)
        self.assertNotIn("--census", block)


if __name__ == "__main__":
    unittest.main()


class SkipRegisterTruthCallerTests(unittest.TestCase):
    """QA-015 caller seam: the merge gate runs the strict skip
    register truth checker as a named step, in both modes (the step
    sits before the mode case), with no allow flag that could soften
    a violation into a pass. The checker exits nonzero on any
    violation, so the gate fails closed by name. This caller lands
    only in the register serial slot, after the register itself.
    """

    def test_gate_runs_skip_register_truth_fail_closed(self):
        script = read("scripts/local-ci-gate.sh")
        caller = ("run skip-register-truth python3 "
                  "files/skip_register_truth.py --root .")
        self.assertIn(caller, script)
        # Both modes: the step is before the pr/nightly case split.
        self.assertLess(script.index(caller),
                        script.index('case "$MODE" in\n  pr)'))
        # No softening flag on the caller line.
        line = [item for item in script.splitlines()
                if "skip-register-truth" in item][0]
        for flag in ("--allow", "--warn", "--strict=false", "|| true"):
            self.assertNotIn(flag, line)
        self.assertIn("skip-register-truth",
                      read("docs/local-ci-gate.md"))
