"""Hosted sharded suite contract (30 Dec 2026).

Purpose: prove the four hosted matrix shards run the exact suite
with nothing selected away. Inputs are the real test module list
and the real workflow file. Outputs are assertions only; these
tests run inside every shard like any other module. Failure
behaviour: any partition gap, duplicate, bad shard spec being
accepted, or workflow drift away from standard hosted runners
fails the suite before merge.
"""
import glob
import os
import sys
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import run_tests

ROOT = Path(HERE).resolve().parents[1]
CI_YML = ROOT / ".github" / "workflows" / "ci.yml"


def all_modules():
    """Every discoverable test module, as the suite runner sees it."""
    return sorted(os.path.splitext(os.path.basename(p))[0]
                  for p in glob.glob(os.path.join(HERE, "test_*.py")))


class ShardPartitionTests(unittest.TestCase):
    def test_four_shards_cover_every_module_exactly_once(self):
        modules = all_modules()
        shards = [run_tests.select_shard(modules, "%d/4" % index)
                  for index in range(4)]
        flat = [module for shard in shards for module in shard]
        self.assertEqual(len(flat), len(set(flat)),
                         "a module appears in more than one shard")
        self.assertEqual(sorted(flat), modules,
                         "the shards do not cover the whole suite")
        for shard in shards:
            self.assertTrue(shard, "an empty shard would run nothing")

    def test_shard_selection_is_deterministic(self):
        modules = all_modules()
        self.assertEqual(run_tests.select_shard(modules, "2/4"),
                         run_tests.select_shard(modules, "2/4"))

    def test_bad_shard_specs_are_refused(self):
        modules = all_modules()
        for spec in ("4/4", "-1/4", "0/0", "x/4", "1", "",
                     "0/%d" % (len(modules) + 1)):
            with self.assertRaises(ValueError, msg=spec):
                run_tests.select_shard(modules, spec)


class WorkflowWiringTests(unittest.TestCase):
    def test_ci_runs_four_shards_on_standard_hosted_runners(self):
        text = CI_YML.read_text(encoding="utf-8")
        self.assertIn("shard: [0, 1, 2, 3]", text)
        self.assertIn("fail-fast: false", text)
        self.assertIn("runs-on: ubuntu-latest", text)
        self.assertNotIn("self-hosted", text.replace(
            "never self-hosted", ""))
        self.assertIn("GOAT_SUITE_SHARD: ${{ matrix.shard }}/4", text)
        self.assertIn('GOAT_SUITE_JOBS: "2"', text)
        self.assertIn(
            "GOAT_EXPECTED_HEAD: ${{ github.event.pull_request.head.sha "
            "|| github.sha }}", text)
        self.assertIn(
            "ref: ${{ github.event.pull_request.head.sha || github.sha }}",
            text)
        self.assertEqual(
            text.count(
                "ref: ${{ github.event.pull_request.head.sha "
                "|| github.sha }}"),
            2,
            "both suite jobs must check out the exact head",
        )

    def test_ci_is_the_one_canonical_python_and_node_route(self):
        text = CI_YML.read_text(encoding="utf-8")
        self.assertIn("\n  app:\n", text)
        self.assertIn("node scripts/scan-fixture-codes.mjs", text)
        self.assertIn("npm test", text)
        self.assertIn("\n  canonical-gate:\n", text)
        self.assertIn("needs: [test, app]", text)
        self.assertIn("needs.test.result", text)
        self.assertIn("needs.app.result", text)
        self.assertIn(
            "github.event.pull_request.head.repo.full_name == "
            "github.repository", text)
        self.assertEqual(
            text.count(
                "github.event.pull_request.head.repo.full_name == "
                "github.repository"),
            2,
            "both expensive jobs must carry the fork guard",
        )
        self.assertIn("if: ${{ always() && !cancelled() }}", text)
        for step in (
            "node scripts/scan-fixture-codes.mjs",
            "npm test",
            "npm test && npm run scan",
            "npm run check:openapi",
            "npm run scan:bundle",
            "npm run test:liveproof",
            "npm run lint",
            "npm run typecheck",
            "npm audit --audit-level=high",
        ):
            self.assertIn(step, text)
        self.assertIn("permissions:\n  contents: read", text)
        self.assertNotIn("secrets.", text)
        root = CI_YML.parent
        for manual in ("app-ci.yml", "qa.yml"):
            manual_text = (root / manual).read_text(encoding="utf-8")
            self.assertNotIn("merge_group:", manual_text)
            self.assertNotIn("pull_request:", manual_text)

    def test_ci_triggers_on_pull_requests_without_selection(self):
        text = CI_YML.read_text(encoding="utf-8")
        self.assertIn("pull_request:", text)
        self.assertIn("merge_group:", text)
        self.assertIn("workflow_dispatch:", text)
        self.assertNotIn("paths-ignore", text)
        self.assertNotIn("draft ==", text)


if __name__ == "__main__":
    unittest.main()
