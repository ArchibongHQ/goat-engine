"""Run the whole GOAT AI gate/booking/report regression suite.

Usage:
    python3 tests/run_tests.py        # from the pipeline files dir
    python3 -m unittest discover -s tests -v

Exit code is non-zero on any failure. The pipeline cron's validation
step runs this before booking: a failure means the gate code changed
behaviour and the run must stop.
"""
import contextlib
import os
import shutil
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

# CI guardrails: the suite must actually run. unittest reports success
# with zero tests run and with every test skipped, so a systematic guard
# failure (or a broken discovery pattern) would turn CI green while
# running nothing. Bounds recalibrated 11 Dec 2026 from a CI-mimic run
# of combined main (clean tree, no VM fixtures, LFS fixture present:
# Ran 4203, skipped 219 once the item4 setUp-guard errors became proper
# skips) with slack for normal suite growth; revisit them when the
# suite grows. The ceiling still catches a guard going over-broad.
MIN_TESTS_RUN = 3000
MAX_SKIPPED = 245

# /tmp on the VM is a 512M tmpfs. Tests that copy source trees into a
# bare mkdtemp() without cleanup leaked ~8.7MB apiece and filled it
# (14 Dec 2026). The suite therefore runs with TMPDIR pointed at a
# scratch dir on workspace disk (tests/tmp/, gitignored), removed
# when the suite ends, so a leaking test can neither fill tmpfs nor
# leave its tree behind. GOAT_TEST_TMPDIR overrides the base dir.
_SCRATCH_PREFIX = "goat-tests-"
_STALE_SECONDS = 6 * 3600


def _sweep_stale(base):
    """Remove scratch dirs a killed suite left behind (best effort;
    young dirs may belong to a concurrent run and are left alone)."""
    cutoff = time.time() - _STALE_SECONDS
    try:
        names = os.listdir(base)
    except OSError:
        return
    for name in names:
        path = os.path.join(base, name)
        try:
            if (name.startswith(_SCRATCH_PREFIX)
                    and os.path.isdir(path)
                    and os.path.getmtime(path) < cutoff):
                shutil.rmtree(path, ignore_errors=True)
        except OSError:
            pass


@contextlib.contextmanager
def scratch_tmp():
    """Point TMPDIR/tempfile at a fresh workspace scratch dir for the
    duration of the block, then remove it (leaked test trees inside
    go with it) and restore the previous settings. Yields the scratch
    path, or None if the scratch base cannot be created -- the suite
    then runs on the system temp dir rather than not at all."""
    base = os.environ.get("GOAT_TEST_TMPDIR") or os.path.join(HERE, "tmp")
    try:
        os.makedirs(base, exist_ok=True)
        _sweep_stale(base)
        scratch = tempfile.mkdtemp(prefix=_SCRATCH_PREFIX, dir=base)
    except OSError as exc:
        print("WARN: no workspace scratch tmp (%s); using system temp"
              % exc)
        yield None
        return
    old_env = os.environ.get("TMPDIR")
    old_tempdir = tempfile.tempdir
    os.environ["TMPDIR"] = scratch
    tempfile.tempdir = scratch
    try:
        yield scratch
    finally:
        if old_env is None:
            os.environ.pop("TMPDIR", None)
        else:
            os.environ["TMPDIR"] = old_env
        tempfile.tempdir = old_tempdir
        shutil.rmtree(scratch, ignore_errors=True)


if __name__ == "__main__":
    with scratch_tmp():
        loader = unittest.TestLoader()
        suite = loader.discover(HERE, pattern="test_*.py")
        runner = unittest.TextTestRunner(verbosity=2)
        result = runner.run(suite)
    ok = result.wasSuccessful()
    if result.testsRun < MIN_TESTS_RUN:
        print("FAIL: only %d tests ran (floor %d) -- "
              "discovery or guards may have skipped the suite"
              % (result.testsRun, MIN_TESTS_RUN))
        ok = False
    if len(result.skipped) > MAX_SKIPPED:
        print("FAIL: %d tests skipped (ceiling %d) -- "
              "a guard may be over-broad"
              % (len(result.skipped), MAX_SKIPPED))
        ok = False
    sys.exit(0 if ok else 1)
