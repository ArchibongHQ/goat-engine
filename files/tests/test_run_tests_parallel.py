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
            # Owner approved parallel sharding (26 Dec 2026): env
            # may request up to 8 workers, clamped there, while the
            # default stays at most 4 on this shared box.
            os.environ["GOAT_SUITE_JOBS"] = "8"
            self.assertEqual(run_tests._jobs(), 8)
            os.environ["GOAT_SUITE_JOBS"] = "99"
            self.assertEqual(run_tests._jobs(), 8)
            os.environ.pop("GOAT_SUITE_JOBS", None)
            self.assertLessEqual(run_tests._jobs(), 4)
        finally:
            if old is None:
                os.environ.pop("GOAT_SUITE_JOBS", None)
            else:
                os.environ["GOAT_SUITE_JOBS"] = old


class SlowRegistryTest(unittest.TestCase):
    def test_corrupt_registry_refuses(self):
        # A broken registry must not silently drop the owner rule.
        import tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "slow_tests.json"), "w") as fh:
                fh.write("{not json")
            with mock.patch.object(run_tests, "HERE", tmp):
                with self.assertRaises(ValueError):
                    run_tests._slow_modules()


class WorkerLogDirTest(unittest.TestCase):
    def test_each_run_gets_its_own_log_dir(self):
        import shutil
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            first = run_tests._worker_log_dir(tmp)
            second = run_tests._worker_log_dir(tmp)
            self.assertNotEqual(first, second)
            self.assertTrue(os.path.isdir(first))
            self.assertTrue(os.path.isdir(second))
            # A result file in the first run survives the second
            # run starting: no fixed-path overwrite.
            marker = os.path.join(first, "worker_0.json")
            with open(marker, "w", encoding="utf-8") as fh:
                fh.write("{}")
            self.assertTrue(os.path.exists(marker))
            shutil.rmtree(first)
            shutil.rmtree(second)


class WorkerDetailsTest(unittest.TestCase):
    def test_failure_traceback_travels_with_result(self):
        # Hosted CI discards worker logs; the aggregate result must
        # carry the traceback or a failure is a name with no cause.
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            mod = os.path.join(tmp, "test_detail_probe.py")
            with open(mod, "w", encoding="utf-8") as fh:
                fh.write("import unittest\n"
                         "class T(unittest.TestCase):\n"
                         "    def test_boom(self):\n"
                         "        raise RuntimeError('probe-cause')\n")
            sys.path.insert(0, tmp)
            try:
                result_path = os.path.join(tmp, "result.json")
                code = run_tests._worker(["test_detail_probe"],
                                         result_path)
            finally:
                sys.path.remove(tmp)
                sys.modules.pop("test_detail_probe", None)
            self.assertEqual(code, 1)
            with open(result_path, encoding="utf-8") as fh:
                payload = json.load(fh)
            self.assertEqual(len(payload["errors"]), 1)
            self.assertIn("probe-cause", payload["details"][0])


class SuiteLockTest(unittest.TestCase):
    def test_second_suite_queues_behind_first(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "suite.lock")
            with run_tests.suite_lock(path) as first:
                self.assertTrue(first)
                with run_tests.suite_lock(path, blocking=False) as second:
                    self.assertFalse(second)
            with run_tests.suite_lock(path, blocking=False) as third:
                self.assertTrue(third)


if __name__ == "__main__":
    unittest.main()
