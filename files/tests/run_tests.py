"""Run the whole GOAT AI gate/booking/report regression suite.

Usage:
    python3 tests/run_tests.py        # from the pipeline files dir
    python3 -m unittest discover -s tests -v

Exit code is non-zero on any failure. The pipeline cron's validation
step runs this before booking: a failure means the gate code changed
behaviour and the run must stop.

Parallelism (14 Dec 2026 suite-gate triage): the suite grew to
~4,200 tests / 289 modules; run sequentially it no longer fits the
pipeline's 1,200s gate budget (14 Dec main run: killed at exit 124
having reached only modules a-g, 2,197 ok). Modules are therefore
sharded round-robin across worker subprocesses, capped at 2 workers
(owner cap, 17 Dec 2026; GOAT_SUITE_JOBS=1 restores the sequential
run, values above 2 clamp to 2). One full suite at a time: suite_lock
queues later runs behind the running one, so parallel agents cannot
stack suites on the box or race the worker logs.
Every module still runs exactly once, the MIN_TESTS_RUN /
MAX_SKIPPED guards apply to the aggregate, and the final
"Ran N tests in Xs" + OK/FAILED lines keep the shape
acceptance.parse_suite_result and CI grep for. Worker logs are
kept under a fresh tests/tmp/suite_workers/run-*/ dir per run
for failure detail, so a second flag mode (or a concurrent
suite in the same tree) cannot overwrite the first run's
worker logs and result files (20 Dec 2026 nightly: mode 1
failure detail was lost when mode 2 reused the fixed paths).

Hermetic flags (14 Dec 2026): the canonical suite configuration is
the rollout flags UNSET (pipeline cron rule) — flag-OFF tests
assert legacy behaviour and flag-ON tests pin their flag internally
(mock.patch.dict). Exported rollout flags in the caller's shell
therefore must not contaminate the run: the runner strips them
before discovery/workers, so the suite result is identical whether
the caller exported them or not. No test is skipped or weakened;
flag-ON behaviour stays covered by the tests that pin it.
"""
import contextlib
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import unittest

ROLLOUT_FLAGS = ("GOAT_PHASE1_NEW_FAMILIES", "GOAT_PHASE2_STORY_FIRST",
                 "GOAT_PHASE3_EDGE_GATE",
                 "GOAT_PHASE4_PRICE_BLIND_RANKING",
                 "GOAT_PHASE5_VERIFIER_FOLDIN",
                 "GOAT_PHASE6_ADVISOR",
                 "GOAT_D42_NON_SENIOR_EXCLUSION", "GOAT_PHASE7_OBJECTIVE",
                 # Corners too (20 Dec 2026): qa.toml flag-on mode
                 # exports GOAT_BATCHC_CORNERS_NB=1 while flag-off
                 # leaves it unset. Unset and 1 both mean corners
                 # on in production code, but a test reading the
                 # raw environ saw two different suites. Strip it
                 # so both modes run the canonical unset state;
                 # tests that pin corners on or off set it
                 # internally and are unaffected.
                 "GOAT_BATCHC_CORNERS_NB")
for _flag in ROLLOUT_FLAGS:
    os.environ.pop(_flag, None)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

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
# leave its tree behind. Worker subprocesses inherit TMPDIR.
# GOAT_TEST_TMPDIR overrides the base dir.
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


def _module_weight(mod):
    """Test-method count in the module file, min 1. Balancing shards
    by weight instead of module count stops one shard carrying most
    of the slow modules while the other idles (18 Dec 2026: suite
    1739s against the 900s acceptance cap)."""
    path = os.path.join(HERE, mod.rsplit(".", 1)[-1] + ".py")
    try:
        with open(path, encoding="utf-8") as f:
            return max(1, f.read().count("def test_"))
    except OSError:
        return 1


def shard_modules(modules, jobs):
    """Greedy weight-balanced partition: every module in exactly
    one shard, heaviest module to the lightest shard first."""
    shards = [[] for _ in range(max(1, jobs))]
    loads = [0] * len(shards)
    for mod in sorted(modules, key=lambda m: (-_module_weight(m), m)):
        i = loads.index(min(loads))
        shards[i].append(mod)
        loads[i] += _module_weight(mod)
    return [sorted(s) for s in shards if s]


def _worker(modules, result_path):
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    for mod in modules:
        try:
            suite.addTests(loader.loadTestsFromName(mod))
        except Exception:
            traceback.print_exc()
            # A module that fails to import (CI: missing optional
            # dependency/fixture) must surface as one error test,
            # like unittest discover's _FailedTest, never kill the
            # worker and lose the whole shard's result.
            suite.addTests(loader.loadTestsFromName(
                "unittest.loader._FailedTest"))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    payload = {
        "testsRun": result.testsRun,
        "failures": [str(t) for t, _ in result.failures],
        "errors": [str(t) for t, _ in result.errors],
        "skipped": len(result.skipped),
        "wasSuccessful": result.wasSuccessful(),
    }
    with open(result_path, "w", encoding="utf-8") as f:
        json.dump(payload, f)
    return 0 if result.wasSuccessful() else 1


MAX_JOBS = 2  # owner cap, 17 Dec 2026: suites at most 2 workers


def _jobs():
    try:
        return min(MAX_JOBS,
                   max(1, int(os.environ.get("GOAT_SUITE_JOBS", ""))))
    except ValueError:
        return min(MAX_JOBS, os.cpu_count() or 1)


@contextlib.contextmanager
def suite_lock(path=None, blocking=True, on_wait=None, poll_s=0.2):
    """One full suite at a time on this box; later suites queue.

    Yields True when the lock is held. With blocking=False it yields
    False at once instead of queueing. Worker subprocesses never take
    it, and GOAT_SUITE_LOCK_HELD=1 (set while held) stops a nested
    suite run deadlocking on its parent.

    on_wait fires once when this run has to queue, so a caller with a
    timeout (acceptance.py) can tell queue wait from suite execution
    instead of charging both to one clock (17 Dec 2026).
    """
    try:
        import fcntl
    except ImportError:  # non-POSIX: no lock, cap still applies
        yield True
        return
    if path is None:
        path = os.path.join(HERE, "tmp", "suite.lock")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    handle = open(path, "a+")
    try:
        waited = False
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if not blocking:
                    yield False
                    return
                if not waited:
                    waited = True
                    if on_wait is not None:
                        on_wait()
                time.sleep(poll_s)
        os.environ["GOAT_SUITE_LOCK_HELD"] = "1"
        try:
            yield True
        finally:
            os.environ.pop("GOAT_SUITE_LOCK_HELD", None)
            fcntl.flock(handle, fcntl.LOCK_UN)
    finally:
        handle.close()


def _worker_log_dir(base=None):
    """A fresh worker log/result dir for one suite run.

    Fixed worker_0.log / worker_0.json paths meant the second
    flag mode overwrote the first mode's failure detail, and a
    concurrent suite in the same tree could truncate or replace
    a running suite's logs and results. Each run gets its own
    directory; the path is printed with the worker summary.
    """
    if base is None:
        base = os.path.join(HERE, "tmp", "suite_workers")
    os.makedirs(base, exist_ok=True)
    return tempfile.mkdtemp(prefix="run-", dir=base)


def main():
    modules = [os.path.splitext(os.path.basename(p))[0]
               for p in glob.glob(os.path.join(HERE, "test_*.py"))]
    jobs = _jobs()
    # Execution-start marker: acceptance.py starts its 900s clock here,
    # not while this run is still queued behind the suite lock.
    print("suite started: %d workers, %d modules" % (jobs, len(modules)),
          flush=True)
    if jobs == 1:
        loader = unittest.TestLoader()
        suite = loader.discover(HERE, pattern="test_*.py")
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        totals = {"testsRun": result.testsRun,
                  "failures": [str(t) for t, _ in result.failures],
                  "errors": [str(t) for t, _ in result.errors],
                  "skipped": len(result.skipped)}
        elapsed = 0.0
    else:
        log_dir = _worker_log_dir()
        procs = []
        started = time.time()
        for i, shard in enumerate(shard_modules(modules, jobs)):
            result_path = os.path.join(log_dir, "worker_%d.json" % i)
            log_path = os.path.join(log_dir, "worker_%d.log" % i)
            log = open(log_path, "w", encoding="utf-8")
            proc = subprocess.Popen(
                [sys.executable, os.path.abspath(__file__), "--worker",
                 result_path] + shard,
                stdout=log, stderr=subprocess.STDOUT)
            procs.append((proc, log, result_path, log_path))
        totals = {"testsRun": 0, "failures": [], "errors": [], "skipped": 0}
        for proc, log, result_path, log_path in procs:
            proc.wait()
            log.close()
            if not os.path.exists(result_path):
                print("ERROR: suite worker died without a result; see %s"
                      % log_path)
                totals["errors"].append("worker died: %s" % log_path)
                continue
            with open(result_path, encoding="utf-8") as f:
                payload = json.load(f)
            totals["testsRun"] += payload["testsRun"]
            totals["failures"] += payload["failures"]
            totals["errors"] += payload["errors"]
            totals["skipped"] += payload["skipped"]
            # Surface failure headers for CI grep; full detail in logs.
            with open(log_path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    if line.startswith(("FAIL: ", "ERROR: ")):
                        print(line, end="")
        elapsed = time.time() - started
        print("suite workers: %d shards, logs in %s" % (len(procs), log_dir))

    ok = not totals["failures"] and not totals["errors"]
    if totals["testsRun"] < MIN_TESTS_RUN:
        print("FAIL: only %d tests ran (floor %d) -- "
              "discovery or guards may have skipped the suite"
              % (totals["testsRun"], MIN_TESTS_RUN))
        ok = False
    if totals["skipped"] > MAX_SKIPPED:
        print("FAIL: %d tests skipped (ceiling %d) -- "
              "a guard may be over-broad"
              % (totals["skipped"], MAX_SKIPPED))
        ok = False
    if jobs > 1:
        print("Ran %d tests in %.3fs" % (totals["testsRun"], elapsed))
        if ok:
            print("OK (skipped=%d)" % totals["skipped"]
                  if totals["skipped"] else "OK")
        else:
            print("FAILED (failures=%d, errors=%d, skipped=%d)"
                  % (len(totals["failures"]), len(totals["errors"]),
                     totals["skipped"]))
    return 0 if ok else 1


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--worker":
        sys.exit(_worker(sys.argv[3:], sys.argv[2]))
    if os.environ.get("GOAT_SUITE_LOCK_HELD") == "1":
        with scratch_tmp():
            sys.exit(main())
    def _queued():
        print("suite queued: waiting for suite lock", flush=True)

    with scratch_tmp(), suite_lock(on_wait=_queued):
        sys.exit(main())
