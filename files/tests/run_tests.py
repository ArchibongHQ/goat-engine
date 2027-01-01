"""Run the whole GOAT AI gate/booking/report regression suite.

Usage:
    python3 tests/run_tests.py        # from the pipeline files dir
    python3 -m unittest discover -s tests -v

Exit code is non-zero on any failure. The pipeline cron's validation
step runs this before booking: a failure means the gate code changed
behaviour and the run must stop.

Hosted sharding (30 Dec 2026): GOAT_SUITE_SHARD=index/total runs
one duration-balanced shard of the exact suite per hosted runner,
so parallel matrix jobs together run every module exactly once.
Parallelism (26 Dec 2026, owner approved sharding): shards are
balanced by measured module duration from a local cache, falling
back to test-count weight, across up to 8 workers. The exact-head
full suite gate is unchanged: every module runs exactly once and
aggregate guards apply. GOAT_SUITE_JOBS sets workers (1 is
sequential), GOAT_EXPECTED_HEAD binds the run to one commit,
GOAT_SUITE_LOAD_CEILING refuses to start above a load average,
and modules registered slow in slow_tests.json, each row
naming an owner and reason, are scheduled first in their shard.
Parallelism (14 Dec 2026 suite-gate triage): the suite grew to
~4,200 tests / 289 modules; run sequentially it no longer fits the
pipeline's 1,200s gate budget (14 Dec main run: killed at exit 124
having reached only modules a-g, 2,197 ok). Modules are therefore
sharded across worker subprocesses as described above
(GOAT_SUITE_JOBS=1 restores the sequential run, values above 8
clamp to 8). One full suite at a time: suite_lock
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
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import unittest

from suite_shard import plan_shards, validate_slow_registry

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


def _load_json(path, default):
    """Read the JSON duration cache; corrupt data falls back.

    The duration cache is an optimisation only, so a bad file
    must never break the gate or change which tests run.
    """
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _durations():
    """Measured module seconds from the local duration cache."""
    path = os.environ.get("GOAT_SUITE_DURATIONS") or os.path.join(
        HERE, "tmp", "suite_durations.json")
    data = _load_json(path, {})
    return data if isinstance(data, dict) else {}


def _slow_modules():
    """Registered slow modules, each with owner and reason.

    The registry is a recorded decision, not a cache, so a
    corrupt or non-list file refuses the run instead of silently
    dropping the owner rule.
    """
    path = os.path.join(HERE, "slow_tests.json")
    try:
        with open(path, encoding="utf-8") as f:
            rows = json.load(f)
    except (OSError, ValueError) as exc:
        raise ValueError("slow registry unreadable: %s" % exc)
    if not isinstance(rows, list):
        raise ValueError("slow registry is not a list")
    return validate_slow_registry(rows)


def shard_modules(modules, jobs):
    """Duration-balanced shards reconciling with the module list."""
    fallback = {m: _module_weight(m) for m in modules}
    return plan_shards(modules, jobs, _durations(), fallback,
                       slow=_slow_modules())


def select_shard(modules, spec):
    """Return shard index/total of the balanced partition.

    Purpose: hosted continuous integration runs the exact suite as
    parallel matrix jobs, one shard per standard runner. Inputs are
    the full module list and a spec such as "2/4". Output is this
    shard's modules from the same duration-balanced planner the
    local workers use, so the shards together cover every module
    exactly once and nothing is selected away. Failure behaviour:
    a malformed spec, an out-of-range index, or more shards than
    modules raises ValueError and the run refuses to start, rather
    than silently running an empty or partial suite.
    """
    try:
        index, total = (int(part) for part in spec.split("/", 1))
    except ValueError:
        raise ValueError("bad shard spec %r" % spec)
    modules = sorted(set(modules))
    if total < 1 or not 0 <= index < total or total > len(modules):
        raise ValueError("bad shard spec %r" % spec)
    return shard_modules(modules, total)[index]


def _worker(modules, result_path):
    """Run one shard module by module, timing each module.

    Per-module timing feeds the duration cache that balances
    the next plan. Aggregate counts are identical to running
    the shard as one suite: every test still runs exactly once.
    A module that fails to import surfaces as one error test,
    never killing the worker and losing the shard result.
    """
    loader = unittest.TestLoader()
    totals = {"testsRun": 0, "failures": [], "errors": [],
              "skipped": 0, "unexpectedSuccesses": [], "durations": {},
              "details": []}
    for mod in modules:
        suite = unittest.TestSuite()
        try:
            suite.addTests(loader.loadTestsFromName(mod))
        except Exception as exc:
            traceback.print_exc()
            # Exactly one error test naming the module. The empty
            # _FailedTest suite used before recorded zero tests and
            # zero errors, so an import-broken module was swallowed
            # and the aggregate could stay green. Re-raising the
            # captured exception carries the original traceback into
            # totals details for the aggregate log.
            def _reraise(exc=exc):
                raise exc
            # The method name names the module in the error list
            # and is set as a real attribute, because TestCase.run
            # resolves it with getattr before running.
            method_name = "import_error_%s" % mod
            _reraise.__name__ = method_name
            case = unittest.FunctionTestCase(_reraise)
            setattr(case, method_name, _reraise)
            case._testMethodName = method_name
            suite.addTest(case)
        started = time.time()
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        totals["durations"][mod] = time.time() - started
        totals["testsRun"] += result.testsRun
        totals["failures"] += [str(t) for t, _ in result.failures]
        totals["errors"] += [str(t) for t, _ in result.errors]
        # Hosted CI keeps only the aggregate log, so tracebacks must
        # travel with the result or a failure is a name with no cause.
        totals["details"] += [tb for _, tb in
                              result.failures + result.errors]
        totals["skipped"] += len(result.skipped)
        totals["unexpectedSuccesses"] += [
            str(t) for t in result.unexpectedSuccesses]
    payload = dict(totals)
    payload["wasSuccessful"] = (not totals["failures"]
                                and not totals["errors"]
                                and not totals["unexpectedSuccesses"])
    with open(result_path, "w", encoding="utf-8") as f:
        json.dump(payload, f)
    return 0 if payload["wasSuccessful"] else 1


MAX_JOBS = 8  # owner approved parallel sharding, 26 Dec 2026


def _jobs():
    try:
        return min(MAX_JOBS,
                   max(1, int(os.environ.get("GOAT_SUITE_JOBS", ""))))
    except ValueError:
        return min(MAX_JOBS, 4, os.cpu_count() or 1)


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


def _check_bindings():
    """Refuse a run bound to the wrong head or starting overloaded.

    Returns an error string, or None when the run may start.
    Both checks are opt-in by environment so ordinary local runs
    are unchanged; slot runs set both.
    """
    expected = os.environ.get("GOAT_EXPECTED_HEAD", "").strip()
    if expected:
        try:
            head = subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=HERE,
                text=True).strip()
        except (OSError, subprocess.CalledProcessError) as exc:
            return "exact head check failed: %s" % exc
        if head != expected:
            return "exact head mismatch: %s != %s" % (head, expected)
    ceiling = os.environ.get("GOAT_SUITE_LOAD_CEILING", "").strip()
    if ceiling:
        try:
            limit = float(ceiling)
            if not math.isfinite(limit) or limit <= 0:
                return "load ceiling is not a positive finite number"
            load = os.getloadavg()[0]
        except (ValueError, OSError, AttributeError):
            return "load guard could not read load average"
        if load > limit:
            return "load %.2f above ceiling %.2f" % (load, limit)
    return None


def main():
    binding_error = _check_bindings()
    if binding_error:
        print("FAIL: %s" % binding_error)
        return 1
    modules = sorted(os.path.splitext(os.path.basename(p))[0]
                     for p in glob.glob(os.path.join(HERE, "test_*.py")))
    # Hosted matrix sharding (30 Dec 2026): GOAT_SUITE_SHARD=index/total
    # runs one balanced shard per runner. Unset runs the whole suite
    # exactly as before. The partition covers every module once.
    shard_spec = os.environ.get("GOAT_SUITE_SHARD", "").strip()
    if shard_spec:
        try:
            modules = select_shard(modules, shard_spec)
        except ValueError:
            print("FAIL: bad GOAT_SUITE_SHARD %r" % shard_spec)
            return 1
        print("suite shard %s: %d modules" % (shard_spec, len(modules)),
              flush=True)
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
                  "unexpectedSuccesses": [
                      str(t) for t in result.unexpectedSuccesses],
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
        totals = {"testsRun": 0, "failures": [], "errors": [],
                  "unexpectedSuccesses": [], "skipped": 0}
        measured = {}
        for proc, log, result_path, log_path in procs:
            while proc.poll() is None:
                print("suite heartbeat: %d workers running, load %.2f"
                      % (sum(1 for q, *_ in procs if q.poll() is None),
                         os.getloadavg()[0]), flush=True)
                try:
                    proc.wait(timeout=60)
                except subprocess.TimeoutExpired:
                    pass
            log.close()
            if not os.path.exists(result_path):
                print("ERROR: suite worker died without a result; see %s"
                      % log_path)
                # Hosted runners discard worker logs, so the tail
                # travels into the aggregate log or the death has
                # no visible cause.
                try:
                    with open(log_path, encoding="utf-8",
                              errors="replace") as f:
                        tail = f.read().splitlines()[-40:]
                except OSError:
                    tail = []
                for line in tail:
                    print("detail: worker log: %s" % line)
                totals["errors"].append("worker died: %s" % log_path)
                continue
            with open(result_path, encoding="utf-8") as f:
                payload = json.load(f)
            totals["testsRun"] += payload["testsRun"]
            totals["failures"] += payload["failures"]
            totals["errors"] += payload["errors"]
            totals["skipped"] += payload["skipped"]
            totals["unexpectedSuccesses"] += payload.get(
                "unexpectedSuccesses") or []
            # Cache measured per-module elapsed seconds for the
            # next plan. Safe cache only: timings, never results, and
            # a corrupt cache falls back to test-count weight.
            for mod, seconds in (payload.get("durations") or {}).items():
                if isinstance(seconds, (int, float)) and seconds > 0:
                    measured[mod] = seconds
            # Surface failure headers for CI grep, then the full
            # tracebacks: hosted CI discards worker logs, so the
            # aggregate log is the only place a cause can be read.
            # Headers come from the payload, never a worker-log scan:
            # a nested probe failure inside a passing test prints an
            # ERROR header in its worker log and must not count.
            for name in payload["failures"]:
                print("FAIL: " + name)
            for name in payload["errors"]:
                print("ERROR: " + name)
            for detail in payload.get("details") or []:
                for line in detail.splitlines():
                    print("detail: " + line)
        elapsed = time.time() - started
        if measured:
            cache_path = os.environ.get("GOAT_SUITE_DURATIONS") or \
                os.path.join(HERE, "tmp", "suite_durations.json")
            try:
                os.makedirs(os.path.dirname(cache_path), exist_ok=True)
                tmp_path = cache_path + ".tmp"
                with open(tmp_path, "w", encoding="utf-8") as f:
                    json.dump(measured, f, sort_keys=True)
                os.replace(tmp_path, cache_path)
            except OSError as exc:
                print("WARN: duration cache not written (%s)" % exc)
        print("suite workers: %d shards, logs in %s" % (len(procs), log_dir))

    ok = (not totals["failures"] and not totals["errors"]
          and not totals["unexpectedSuccesses"])
    # The tests-run floor is an aggregate guard over the whole suite,
    # so it applies only to an unsharded run. A sharded hosted run
    # proves coverage through the partition contract test, which
    # shows the shards cover every module exactly once, and each
    # shard log prints its own tests-run count. The skipped ceiling
    # below still applies inside every shard.
    if not shard_spec and totals["testsRun"] < MIN_TESTS_RUN:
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
