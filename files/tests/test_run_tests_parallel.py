"""Suite-gate parallelism: sharding must cover every module once."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import run_tests  # noqa: E402


class ShardModulesTest(unittest.TestCase):
    def test_every_module_exactly_once(self):
        modules = ["test_%03d" % i for i in range(289)]
        for jobs in (1, 2, 4, 7):
            shards = run_tests.shard_modules(modules, jobs)
            flat = [m for shard in shards for m in shard]
            self.assertEqual(sorted(flat), modules)
            self.assertEqual(len(flat), len(set(flat)))

    def test_jobs_env_override(self):
        old = os.environ.get("GOAT_SUITE_JOBS")
        try:
            os.environ["GOAT_SUITE_JOBS"] = "1"
            self.assertEqual(run_tests._jobs(), 1)
            os.environ["GOAT_SUITE_JOBS"] = "bogus"
            self.assertGreaterEqual(run_tests._jobs(), 1)
        finally:
            if old is None:
                os.environ.pop("GOAT_SUITE_JOBS", None)
            else:
                os.environ["GOAT_SUITE_JOBS"] = old


if __name__ == "__main__":
    unittest.main()
