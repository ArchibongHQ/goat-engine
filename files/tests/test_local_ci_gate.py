"""Local-only CI gate (16 Dec 2026): GitHub Actions quota exhausted.

Hosted workflows must be manual-only so they burn no minutes, and a
local gate script must run weaken-scan, writing-scan and the suites,
recording proof bound to the exact head commit.
"""
import glob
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
        for name in ("qa.yml", "ci.yml", "app-ci.yml", "qa-nightly.yml"):
            text = read(os.path.join(".github", "workflows", name))
            self.assertIn("workflow_dispatch", text, name)
            self.assertNotIn("\n  push:", text, name)
            self.assertNotIn("\n  pull_request:", text, name)
            self.assertNotIn("schedule:", text, name)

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


if __name__ == "__main__":
    unittest.main()
