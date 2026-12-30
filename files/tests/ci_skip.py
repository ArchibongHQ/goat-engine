"""Shared skip helpers for VM-coupled tests (the CI portable subset).

Why this file exists
--------------------
Some tests read fixtures that only exist on the dev VM: the live pipeline
files dir, daily run folders, scratch boards and the run backup. A GitHub
runner has none of those, so those tests fail there with FileNotFoundError
even though the code under test is fine.

Tests that need a VM-only fixture must skip gracefully when the fixture
is absent (``unittest.skipUnless`` / ``raise unittest.SkipTest`` at import
time), so the suite stays green on CI while still running fully on the
VM. A skip is NOT a pass: the CI log shows exactly which tests skipped
and why, and the full suite still runs locally with fixtures present.

Rules for using these helpers:
  * Guard at the narrowest level that covers the fixture use: a single
    test method, a class, or (only when every test in the file needs the
    fixture) the whole module via ``require_fixture_or_skip`` at import.
  * Never guard a test that can run without the fixture, and never use a
    skip to hide a real failure. If a test fails for a reason other than
    a missing fixture, fix the test or the code -- do not skip it.
  * A guard checks the fixture the test actually reads, by path.
  * If setUp reads the fixture, guard the CLASS, not the methods:
    unittest runs setUp before a method-level runtime guard, so a
    method guard errors in setUp where the fixture is absent
    instead of skipping (test_item4_harness, 11 Dec 2026).
"""

import functools
import gzip
import inspect
import json
import os
import shutil
import unittest

# The VM fixtures live under ~/workspace on the dev VM. Tests use both
# "$HOME/workspace/..." (expanduser) and the absolute "/home/hatch/..."
# spellings; check both so the guard matches whatever the test reads.
_CANDIDATES = {
    "live_files": (
        "~/workspace/goals/daily-oracle-report-pipeline/files",
        "/home/hatch/workspace/goals/daily-oracle-report-pipeline/files",
    ),
    "runs_2026_12_01": (
        "~/workspace/daily-runs/2026-12-01",
        "/home/hatch/workspace/daily-runs/2026-12-01",
    ),
    "runs_2026_12_02": (
        "~/workspace/daily-runs/2026-12-02",
        "/home/hatch/workspace/daily-runs/2026-12-02",
    ),
    "runs_2026_12_03": (
        "~/workspace/daily-runs/2026-12-03",
        "/home/hatch/workspace/daily-runs/2026-12-03",
    ),
    "runs_2026_12_04": (
        "~/workspace/daily-runs/2026-12-04",
        "/home/hatch/workspace/daily-runs/2026-12-04",
    ),
    "runs_2026_12_05": (
        "~/workspace/daily-runs/2026-12-05",
        "/home/hatch/workspace/daily-runs/2026-12-05",
    ),
    "runs_2026_12_07": (
        "~/workspace/daily-runs/2026-12-07",
        "/home/hatch/workspace/daily-runs/2026-12-07",
    ),
    "daily_runs": (
        "~/workspace/daily-runs",
        "/home/hatch/workspace/daily-runs",
    ),
    "scratch_neural_engine": (
        "~/workspace/scratch/neural-engine",
        "/home/hatch/workspace/scratch/neural-engine",
    ),
    "scratch_integration": (
        "~/workspace/scratch/integration",
        "/home/hatch/workspace/scratch/integration",
    ),
    "scratch_research_engine": (
        "~/workspace/scratch/research-engine-2026-12-05",
        "/home/hatch/workspace/scratch/research-engine-2026-12-05",
    ),
    "backups_goat_run_2026_12_02": (
        "~/workspace/backups/goat-run-2026-12-02",
        "/home/hatch/workspace/backups/goat-run-2026-12-02",
    ),
}


def has_fixture(name):
    """True when the named VM fixture exists on this machine.

    A directory counts only when it is non-empty: the CI mimic hides a
    fixture root by bind-mounting an empty directory over it, so a bare
    exists() check would wrongly report a hidden root as present.
    An unknown name is a bug in the guard, not a missing fixture: raise
    ValueError naming the valid fixtures, so the typo is visible instead
    of erroring the whole module with a bare KeyError.
    """
    if name not in _CANDIDATES:
        raise ValueError(
            "unknown VM fixture %r (valid: %s)"
            % (name, ", ".join(sorted(_CANDIDATES))))
    for p in _CANDIDATES[name]:
        path = os.path.expanduser(p)
        if not os.path.isdir(path):
            continue
        try:
            if os.listdir(path):
                return True
        except OSError:
            continue
    return False


def has_path(path):
    """True when the given path ("~" is expanded) exists.

    Same rule as has_fixture: a directory counts only when it is
    non-empty, so an empty-but-present directory never passes a guard
    and lets the guarded test fail reading from it instead of skipping.
    """
    path = os.path.expanduser(path)
    if os.path.isfile(path):
        return True
    if path.endswith(".json") and os.path.isfile(path + ".gz"):
        # Archived run folders gzip delivered JSON in place.
        return True
    if os.path.isdir(path):
        try:
            return bool(os.listdir(path))
        except OSError:
            return False
    return False


def _runtime_guard(check, items):
    """Decorator factory: re-check fixture presence when the test RUNS.

    The old skipUnless form evaluated presence at import/collection
    time. Archival can gzip a run folder mid-suite (9 Dec 2026
    verdicts.json -> .gz at 09:57 during a run), so a guard that was
    true at collection must not send the test at a vanished plain
    path, and a fixture removed mid-suite must skip with a clear
    reason instead of erroring. Method-level use gets a wrapper that
    checks at call time; class-level use keeps skipUnless (a wrapper
    function would replace the class and break discovery).
    """
    def decorate(obj):
        if inspect.isclass(obj):
            missing = [i for i in items if not check(i)]
            return unittest.skipUnless(
                not missing,
                "VM-only fixture absent: %s" % ", ".join(missing))(obj)

        @functools.wraps(obj)
        def wrapper(*args, **kwargs):
            missing = [i for i in items if not check(i)]
            if missing:
                raise unittest.SkipTest(
                    "VM-only fixture absent: %s" % ", ".join(missing))
            return obj(*args, **kwargs)

        return wrapper

    return decorate


def requires_fixture(*names):
    """Decorator: skip the test unless every named fixture exists
    when the test runs."""
    return _runtime_guard(has_fixture, names)


def requires_path(*paths):
    """Decorator: skip the test unless every given path exists when
    the test runs. A ``.json`` path counts present when only its
    archived ``.json.gz`` sibling remains (see has_path)."""
    return _runtime_guard(has_path, paths)


def require_fixture_or_skip(*names):
    """Module-level guard: raise SkipTest unless every named fixture exists.

    Call at the top of a test module (after imports) whose tests all need
    the fixture. unittest reports the module as skipped, not failed.
    """
    missing = [n for n in names if not has_fixture(n)]
    if missing:
        raise unittest.SkipTest(
            "VM-only fixture absent: %s" % ", ".join(missing))


def require_path_or_skip(*paths):
    """Module-level guard: raise SkipTest unless every given path exists.

    Call at the top of a test module (after imports) whose tests all need
    the exact paths (e.g. a scratch proof dir). unittest reports the
    module as skipped, not failed.
    """
    missing = [p for p in paths if not has_path(p)]
    if missing:
        raise unittest.SkipTest(
            "VM-only fixture absent: %s" % ", ".join(missing))


def require_any_fixture_or_skip(*names):
    """Module-level guard: raise SkipTest unless some named fixture exists.

    For modules whose fixture lookup falls back between two copies of the
    same file (e.g. a run-dir copy and a live-files copy).
    """
    if not any(has_fixture(n) for n in names):
        raise unittest.SkipTest(
            "VM-only fixture absent: none of %s" % ", ".join(names))


def load_json_file(path):
    """json.load a fixture that may exist only as ``path + ".gz"``.

    Archived run folders gzip delivered JSON in place (9 Dec 2026
    verdicts/story/events exist only gzipped), so tests reading a
    recorded day must resolve the .gz sibling instead of erroring.
    """
    path = os.path.expanduser(path)
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    if os.path.isfile(path + ".gz"):
        with gzip.open(path + ".gz", "rt", encoding="utf-8") as f:
            return json.load(f)
    raise FileNotFoundError(
        "fixture absent in both plain and archived form: %s[.gz]" % path)


def copy_json_fixture(source, dest):
    """Copy a JSON fixture to ``dest``, decompressing ``source + ".gz"``
    when only the archived sibling remains.

    Plain-path consumers (a validator subprocess, a driver reading a
    stub run folder) cannot open the archived name. The copy lands in
    the caller's temp folder; the archived source folder is never
    given its plain file back. Missing in both forms refuses by name.
    """
    source = os.path.expanduser(source)
    if os.path.isfile(source):
        shutil.copyfile(source, dest)
        return dest
    if os.path.isfile(source + ".gz"):
        with gzip.open(source + ".gz", "rb") as fin, \
                open(dest, "wb") as fout:
            shutil.copyfileobj(fin, fout)
        return dest
    raise FileNotFoundError(
        "fixture absent in both plain and archived form: %s[.gz]" % source)


def materialize_json_file(path, dest_dir):
    """Return a plain copy of ``path`` inside ``dest_dir``.

    Same archived-sibling rule as copy_json_fixture, for callers that
    need a path to hand to plain-path code rather than loaded data.
    """
    os.makedirs(dest_dir, exist_ok=True)
    dest = os.path.join(dest_dir, os.path.basename(os.path.expanduser(path)))
    return copy_json_fixture(path, dest)


def materialize_archived_run(source, dest, names=None):
    """Make an archived run folder readable by plain-path code.

    Compression replaces large delivered files with ``.gz`` siblings.
    Guards already count those as present, but drivers and older tests
    open the plain name. Link every plain entry into ``dest`` and
    decompress each archived entry whose plain name is absent. The
    source folder is never changed.
    """
    source = os.path.expanduser(source)
    os.makedirs(dest, exist_ok=True)
    for name in (names if names is not None else os.listdir(source)):
        if names is not None and not os.path.exists(os.path.join(source, name)) and os.path.exists(os.path.join(source, name + ".gz")):
            name = name + ".gz"
        src = os.path.join(source, name)
        if name.endswith(".gz"):
            plain = name[:-3]
            dst = os.path.join(dest, plain)
            if os.path.exists(os.path.join(source, plain)):
                continue
            if os.path.lexists(dst):
                continue
            with gzip.open(src, "rb") as fin, open(dst, "wb") as fout:
                shutil.copyfileobj(fin, fout)
            continue
        dst = os.path.join(dest, name)
        if not os.path.lexists(dst):
            os.symlink(src, dst)
    return dest
