"""Shell runner CI contract: runner switch, shards, draft and cancel.

These tests pin the workflow wiring that the self-hosted Linux runner
relies on. They do not claim a hosted Actions run: they prove the
configuration and shard partition locally.
"""
import os
import sys
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import affected_tests
import run_tests

ROOT = Path(HERE).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"


def read_workflow(name):
    return (WORKFLOWS / name).read_text(encoding="utf-8")


class RunnerSwitchTests(unittest.TestCase):
    def test_every_workflow_uses_runner_variable_with_hosted_fallback(self):
        for path in sorted(WORKFLOWS.glob("*.yml")):
            text = path.read_text(encoding="utf-8")
            self.assertIn("runs-on: ${{ vars.CI_RUNNER || 'ubuntu-latest' }}",
                          text, path.name)
            self.assertNotIn("runs-on: ubuntu-latest", text, path.name)

    def test_cancel_in_progress_on_runner_workflows(self):
        for name in ("ci.yml", "ci-gates.yml", "app-ci.yml", "qa.yml"):
            self.assertIn("cancel-in-progress: true", read_workflow(name),
                          name)


class ShardWiringTests(unittest.TestCase):
    def test_ready_runs_four_shards_with_two_workers(self):
        text = read_workflow("ci.yml")
        self.assertIn("shard: [0, 1, 2, 3]", text)
        self.assertIn("GOAT_SUITE_SHARD: ${{ matrix.shard }}/4", text)
        self.assertIn('GOAT_SUITE_JOBS: "2"', text)
        self.assertIn("merge_group:", text)
        self.assertIn("ready_for_review", text)

    def test_draft_runs_affected_selector_from_base_sha(self):
        text = read_workflow("ci.yml")
        self.assertIn("github.event.pull_request.draft == true", text)
        self.assertIn("BASE_SHA: ${{ github.event.pull_request.base.sha }}",
                      text)
        self.assertIn("files/tests/affected_tests.py", text)
        self.assertIn('paths-ignore: ["**.md", "docs/**"]', text)

    def test_four_shards_cover_every_module_exactly_once(self):
        modules = affected_tests.all_modules()
        shards = [run_tests.select_shard(modules, "%d/4" % i)
                  for i in range(4)]
        flat = [m for shard in shards for m in shard]
        self.assertEqual(len(flat), len(set(flat)))
        self.assertEqual(sorted(flat), sorted(modules))

    def test_bad_shard_specs_are_refused(self):
        for spec in ("4/4", "-1/4", "0/0", "x/4", "1", ""):
            with self.assertRaises(ValueError, msg=spec):
                run_tests.select_shard(["a", "b"], spec)


class NoDeployTests(unittest.TestCase):
    def test_ci_workflow_has_no_deploy_command(self):
        text = read_workflow("ci.yml").lower()
        for needle in ("wrangler deploy", "npm publish", "kubectl apply",
                       "git push", "ssh "):
            self.assertNotIn(needle, text)


if __name__ == "__main__":
    unittest.main()
