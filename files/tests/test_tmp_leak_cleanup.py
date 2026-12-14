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
import ast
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


# Largest bare-mkdtemp leakers swept 14 Dec 2026 (batch 1, 43 sites;
# batch 3, every remaining file with >=2 sites, 31 sites in 13 files):
# every mkdtemp() in these files must register an addCleanup(rmtree)
# so a targeted unittest run (which bypasses run_tests.py's scratch
# sweep) cannot leak run dirs into tests/tmp/, a workspace scratch
# tree, or /tmp. Batch-3 files that already removed their dirs in
# tearDown/finally are pinned to the same rule so a setUp failure (or
# a future site) cannot silently leak; the two run_validator helpers
# have no self, so they use TemporaryDirectory instead of mkdtemp.
_SWEPT_FILES = (
    "test_closing_odds_h3.py",   # 12 sites, dir=TMPROOT (tests/tmp)
    "test_closing_odds_f1.py",   # 11 sites, dir=TMPROOT
    "test_run_checklist.py",     # 6 sites, bare /tmp
    "test_merge_early_pass.py",  # 5 sites, bare /tmp
    "test_goal_verifier_ne5.py", # 5 sites, dir=SCRATCH (workspace)
    "test_e3_score_path.py",     # 4 sites, dir=TMPROOT
    # Batch 3: remaining >=2-site files.
    "test_item4_harness.py",     # 5 sites, bare /tmp, was finally only
    "test_booking_driver.py",    # 4 sites, bare /tmp, was tearDown/finally
    "test_a3_ratification.py",   # 2 sites, dir=SCRATCH (tests/tmp)
    "test_d21_one_name_one_code.py",  # 2 sites, bare /tmp, no cleanup
    "test_f225_f230_early_skip.py",   # 2 sites, bare /tmp, was tearDown
    "test_f336_delivery_permanent.py",  # 2 sites, bare /tmp, no cleanup
    "test_f348_validator_selfcheck.py",  # 1 site + TemporaryDirectory helper
    "test_item5_sharp_closing.py",  # 2 sites, bare /tmp, was finally only
    "test_regen_e2e.py",         # 2 sites, dir=SCRATCH (workspace)
    "test_revised_board_labelling.py",  # 2 sites, bare /tmp, no cleanup
    "test_selfcheck_swap_gate.py",  # 2 sites, bare /tmp, no cleanup
    "test_t30m_snapshot_driver.py",  # 2 sites, dir=TMPROOT, no cleanup
    "test_validate_board.py",    # 1 site + TemporaryDirectory helper
)


class SweptFilesCleanupTest(unittest.TestCase):
    def test_every_mkdtemp_registers_rmtree_cleanup(self):
        for name in _SWEPT_FILES:
            with open(os.path.join(HERE, name)) as f:
                tree = ast.parse(f.read(), name)
            mkdtemps = cleanups = 0
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                if isinstance(func, ast.Attribute) and func.attr == "mkdtemp":
                    mkdtemps += 1
                elif (isinstance(func, ast.Attribute)
                      and func.attr == "addCleanup" and node.args
                      and isinstance(node.args[0], ast.Attribute)
                      and node.args[0].attr == "rmtree"):
                    cleanups += 1
            self.assertGreater(mkdtemps, 0, name)
            self.assertGreaterEqual(
                cleanups, mkdtemps,
                f"{name}: {mkdtemps} mkdtemp() but only {cleanups} "
                "addCleanup(rmtree) registrations")


if __name__ == "__main__":
    unittest.main()
