"""Sparse checkout must refuse the suite as an environment fault.

28 Dec 2026: the board suite ran in a checkout where only files/
was materialised. Tracked crons and docs were absent, so 81 of
112 named red rows were missing-file errors that read as code
failure. The runner must name the sparse state before discovery
and refuse, never skip the cron and docs tests to go green.
"""
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import run_tests  # noqa: E402


def _repo(tmp):
    os.makedirs(os.path.join(tmp, ".git"))
    return tmp


class SparseCheckoutTest(unittest.TestCase):
    def test_sparse_refuses_with_areas_and_remedy(self):
        with tempfile.TemporaryDirectory() as tmp:
            listing = ("H files/tests/run_tests.py\n"
                       "S crons/daily.md\n"
                       "S crons/early.md\n"
                       "S docs/PLAN.md\n")
            with mock.patch.object(
                    run_tests.subprocess, "check_output",
                    return_value=listing):
                error = run_tests._sparse_checkout_error(_repo(tmp))
            self.assertIn("sparse checkout", error)
            self.assertIn("environment fault", error)
            self.assertIn("3 tracked files", error)
            self.assertIn("crons (2)", error)
            self.assertIn("docs (1)", error)
            self.assertIn("full checkout at the exact head", error)

    def test_full_checkout_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(
                    run_tests.subprocess, "check_output",
                    return_value="H crons/daily.md\nH docs/PLAN.md\n"):
                self.assertIsNone(
                    run_tests._sparse_checkout_error(_repo(tmp)))

    def test_no_git_dir_is_not_judged_here(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(
                    run_tests.subprocess, "check_output") as git:
                self.assertIsNone(run_tests._sparse_checkout_error(tmp))
            git.assert_not_called()

    def test_unreadable_git_state_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(
                    run_tests.subprocess, "check_output",
                    side_effect=subprocess.CalledProcessError(128, "git")):
                error = run_tests._sparse_checkout_error(_repo(tmp))
            self.assertIn("cannot prove a full checkout", error)

    def test_main_refuses_before_discovery(self):
        with mock.patch.object(
                run_tests, "_sparse_checkout_error",
                return_value="sparse checkout environment fault"):
            self.assertEqual(run_tests.main(), 1)


if __name__ == "__main__":
    unittest.main()
