"""Tests for duration-balanced suite shard planning.

The planner must never drop or duplicate a module: the full suite
gate is only honest if shard membership reconciles exactly with
the unsharded module list.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from suite_shard import plan_shards, validate_slow_registry
import run_tests


class PlanShardsTests(unittest.TestCase):
    def test_every_module_exactly_once(self):
        modules = ["test_a", "test_b", "test_c", "test_d"]
        shards = plan_shards(modules, 2, {"test_a": 10.0})
        flat = sorted(m for shard in shards for m in shard)
        self.assertEqual(flat, sorted(modules))

    def test_duration_balance_beats_count_balance(self):
        durations = {"test_slow": 100.0, "test_b": 1.0,
                     "test_c": 1.0, "test_d": 1.0}
        shards = plan_shards(list(durations), 2, durations)
        loads = sorted(sum(durations[m] for m in s) for s in shards)
        self.assertEqual(loads, [3.0, 100.0])

    def test_deterministic_for_same_input(self):
        modules = ["test_%02d" % i for i in range(20)]
        durations = {m: float(i % 5 + 1) for i, m in enumerate(modules)}
        self.assertEqual(plan_shards(modules, 4, durations),
                         plan_shards(list(reversed(modules)), 4, durations))

    def test_missing_duration_uses_fallback_weight(self):
        shards = plan_shards(["test_a", "test_b"], 2, {},
                             fallback={"test_a": 5, "test_b": 1})
        self.assertEqual(sorted(len(s) for s in shards), [1, 1])

    def test_invalid_durations_are_ignored_not_trusted(self):
        shards = plan_shards(["test_a", "test_b"], 2,
                             {"test_a": -5, "test_b": "junk"})
        self.assertEqual(sorted(m for s in shards for m in s),
                         ["test_a", "test_b"])

    def test_slow_modules_start_first_in_their_shards(self):
        durations = {"test_slow": 50.0, "test_a": 1.0, "test_b": 1.0}
        shards = plan_shards(list(durations), 2, durations,
                             slow=["test_slow"])
        owner = [s for s in shards if "test_slow" in s][0]
        self.assertEqual(owner[0], "test_slow")


class SlowRegistryTests(unittest.TestCase):
    def test_entry_without_owner_or_reason_refused(self):
        with self.assertRaises(ValueError):
            validate_slow_registry([{"module": "test_x"}])

    def test_named_owner_and_reason_accepted(self):
        rows = [{"module": "test_x", "owner": "suite lane",
                 "reason": "rebuilds a report fixture"}]
        self.assertEqual(validate_slow_registry(rows), ["test_x"])


class BindingGuardTests(unittest.TestCase):
    def test_non_finite_load_ceiling_refused(self):
        for value in ("nan", "inf", "-1", "junk"):
            os.environ["GOAT_SUITE_LOAD_CEILING"] = value
            try:
                self.assertIsNotNone(run_tests._check_bindings(), value)
            finally:
                os.environ.pop("GOAT_SUITE_LOAD_CEILING", None)

    def test_wrong_expected_head_refused(self):
        os.environ["GOAT_EXPECTED_HEAD"] = "0" * 40
        try:
            self.assertIn("mismatch", run_tests._check_bindings())
        finally:
            os.environ.pop("GOAT_EXPECTED_HEAD", None)


if __name__ == "__main__":
    unittest.main()
