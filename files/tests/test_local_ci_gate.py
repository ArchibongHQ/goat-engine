"""Local-only CI gate (16 Dec 2026): GitHub Actions quota exhausted.

Hosted workflows must be manual-only so they burn no minutes, and a
local gate script must run weaken-scan, writing-scan and the suites,
recording proof bound to the exact head commit.
"""
import os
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

    def test_docs_name_local_gate_as_merge_road(self):
        self.assertIn("local-ci-gate", read("AGENT-QA.md"))
        self.assertIn("local-ci-gate", read("docs/local-ci-gate.md"))


if __name__ == "__main__":
    unittest.main()
