"""Regression tests for the /tmp leak (14 Dec 2026): /tmp is a 512M
tmpfs and PreflightCase.setUp copied the gate-module tree three times
(repo/live/run, ~8.7MB) into a bare mkdtemp() with no cleanup, so
every test run leaked ~87MB and repeated runs filled /tmp.

Two defences, both pinned here:
1. PreflightCase registers addCleanup(rmtree) so even a targeted
   unittest run (which bypasses run_tests.py) removes its tree.
2. run_tests.scratch_tmp() points TMPDIR/tempfile at a scratch dir
   under tests/tmp/ (workspace disk, gitignored) for the whole suite
   and removes it afterwards, so any other test that leaks a bare
   mkdtemp() lands on workspace disk and is swept, not on tmpfs.
"""
import importlib.util
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

import test_preflight  # noqa: E402


def _load_run_tests():
    spec = importlib.util.spec_from_file_location(
        "goat_run_tests", os.path.join(HERE, "run_tests.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class PreflightCleanupTest(unittest.TestCase):
    def test_preflight_tmp_removed_by_cleanups(self):
        case = test_preflight.PreflightCase("test_clean_tree_passes")
        case.setUp()
        tmp = case.tmp
        try:
            self.assertTrue(os.path.isdir(os.path.join(tmp, "repo")))
            case.doCleanups()
            self.assertFalse(os.path.exists(tmp),
                             "PreflightCase leaked its temp tree: " + tmp)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class ScratchTmpTest(unittest.TestCase):
    def test_scratch_tmp_redirects_and_removes(self):
        run_tests = _load_run_tests()
        old_env = os.environ.get("TMPDIR")
        old_tempdir = tempfile.tempdir
        with run_tests.scratch_tmp() as scratch:
            self.assertIsNotNone(scratch)
            # On workspace disk under tests/tmp/, never the system tmp.
            self.assertTrue(
                os.path.abspath(scratch).startswith(
                    os.path.join(HERE, "tmp") + os.sep), scratch)
            self.assertEqual(os.environ.get("TMPDIR"), scratch)
            self.assertEqual(tempfile.tempdir, scratch)
            leaked = tempfile.mkdtemp()  # a leaking test's bare mkdtemp
            self.assertTrue(leaked.startswith(scratch + os.sep), leaked)
        self.assertFalse(os.path.exists(scratch),
                         "scratch dir not removed: " + scratch)
        self.assertEqual(os.environ.get("TMPDIR"), old_env)
        self.assertEqual(tempfile.tempdir, old_tempdir)

    def test_scratch_tmp_env_override(self):
        run_tests = _load_run_tests()
        base = tempfile.mkdtemp(prefix="goat-tmp-override-")
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        old = os.environ.get("GOAT_TEST_TMPDIR")
        os.environ["GOAT_TEST_TMPDIR"] = base
        try:
            with run_tests.scratch_tmp() as scratch:
                self.assertTrue(scratch.startswith(base + os.sep), scratch)
            self.assertFalse(os.path.exists(scratch))
        finally:
            if old is None:
                os.environ.pop("GOAT_TEST_TMPDIR", None)
            else:
                os.environ["GOAT_TEST_TMPDIR"] = old


if __name__ == "__main__":
    unittest.main()
