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
        # Test-change-reason: a suite run may set the scratch
        # base override to workspace disk. This test pins the
        # default base under tests/tmp, so it clears the
        # override for its own run and restores it after. The
        # override behaviour itself is pinned by the next test.
        old_override = os.environ.pop("GOAT_TEST_TMPDIR", None)
        try:
            self._scratch_tmp_redirects_and_removes(run_tests)
        finally:
            if old_override is not None:
                os.environ["GOAT_TEST_TMPDIR"] = old_override
        self.assertEqual(os.environ.get("TMPDIR"), old_env)
        self.assertEqual(tempfile.tempdir, old_tempdir)

    def _scratch_tmp_redirects_and_removes(self, run_tests):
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


# Bare-mkdtemp leakers swept 14 Dec 2026 (batch 1, 43 sites in the
# six largest files; batch 3, every remaining file with >=2 sites,
# 31 sites in 13 files; batch 4, the single-site files, 46 files):
# every mkdtemp() in these files must register an addCleanup(rmtree)
# (addClassCleanup for setUpClass) so a targeted unittest run (which
# bypasses run_tests.py's scratch sweep) cannot leak run dirs into
# tests/tmp/, a workspace scratch tree, or /tmp. Files that already
# removed their dirs in tearDown/finally/close are pinned to the same
# rule so a setUp failure (or a future site) cannot silently leak;
# helpers with no self use TemporaryDirectory instead of mkdtemp, so
# a swept file may have zero mkdtemp sites left. Batch 2 (eight
# 3-site files) is in flight separately and joins this list when it
# lands; run_tests.py is excluded (its scratch_tmp context manager
# removes its own dir, pinned behaviourally above).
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
    # Batch 4: single-site files (1 site each unless noted).
    "test_a8_ratification.py",  # TemporaryDirectory helper, no self
    "test_book_scripts.py",
    "test_book_slips_api.py",
    "test_call_counter.py",
    "test_checklist_fresh_fails.py",
    "test_closing_odds_c1.py",
    "test_corners_coverage.py",
    "test_create_whatsapp_jobs.py",
    "test_d21_booker_keying.py",
    "test_d71_f233_specifier.py",  # TemporaryDirectory helper, was finally only
    "test_d77_booking_fix.py",
    "test_delta_process_verifier.py",  # TemporaryDirectory helper, no self
    "test_e2_real_shape.py",  # test.addCleanup in _FakeHelper
    "test_enrich_v2_zero_target.py",
    "test_f260_overnight_carry.py",
    "test_f273_coverage_date.py",
    "test_f317_delivery_completeness.py",
    "test_f320_wa_main_ledger.py",
    "test_f333_batch_e.py",
    "test_f340_stream_refresh.py",  # was lambda __import__ cleanup
    "test_f5a_sharp_harden.py",  # test.addCleanup in _FakeHelper
    "test_fix2_f8.py",  # addClassCleanup, setUpClass
    "test_fix3_c7.py",
    "test_generate_checklist_template.py",
    "test_goal_verifier_promote.py",
    "test_goat_verify.py",
    "test_item2_manifest.py",
    "test_item3_acceptance.py",
    "test_merge_main_ev_clobber.py",
    "test_ne13_family_scores.py",
    "test_ne18_checklist_regen.py",
    "test_ne9_run_logging.py",  # 1 site, cleanup at both call sites
    "test_oddspapi_counting_boundary.py",  # test.addCleanup in _FakeHelper
    "test_p0_live_board_rendering.py",
    "test_p0_live_doctrine_validator.py",  # TemporaryDirectory helper, no self
    "test_p0_live_integration.py",
    "test_phase2_d67_fixes.py",  # addClassCleanup, setUpClass
    "test_phase2_story_first.py",
    "test_phase5_verifier_foldin.py",
    "test_reader.py",
    "test_scored_share.py",
    "test_sidecar_archive.py",
    "test_sync_run_folder.py",
    "test_venn_abers_bins.py",
    "test_verifier_agent.py",
    "test_wa_deliver.py",
    "test_preflight.py",  # already clean, pinned here too
)


class SweptFilesCleanupTest(unittest.TestCase):
    def test_every_mkdtemp_registers_rmtree_cleanup(self):
        for name in _SWEPT_FILES:
            with open(os.path.join(HERE, name)) as f:
                tree = ast.parse(f.read(), name)
            mkdtemps = cleanups = tempdirs = 0
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                if isinstance(func, ast.Attribute) and func.attr == "mkdtemp":
                    mkdtemps += 1
                elif (isinstance(func, ast.Attribute)
                      and func.attr == "TemporaryDirectory"):
                    tempdirs += 1
                elif (isinstance(func, ast.Attribute)
                      and func.attr in ("addCleanup", "addClassCleanup")
                      and node.args
                      and isinstance(node.args[0], ast.Attribute)
                      and node.args[0].attr == "rmtree"):
                    cleanups += 1
            self.assertGreater(mkdtemps + tempdirs, 0, name)
            self.assertGreaterEqual(
                cleanups, mkdtemps,
                f"{name}: {mkdtemps} mkdtemp() but only {cleanups} "
                "addCleanup(rmtree) registrations")


if __name__ == "__main__":
    unittest.main()
