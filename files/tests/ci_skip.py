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
"""

import os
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
    if os.path.isdir(path):
        try:
            return bool(os.listdir(path))
        except OSError:
            return False
    return False


def requires_fixture(*names):
    """Decorator: skip the test unless every named fixture exists."""
    missing = [n for n in names if not has_fixture(n)]
    return unittest.skipUnless(
        not missing,
        "VM-only fixture absent: %s" % ", ".join(missing))


def requires_path(*paths):
    """Decorator: skip the test unless every given path exists."""
    missing = [p for p in paths if not has_path(p)]
    return unittest.skipUnless(
        not missing,
        "VM-only fixture absent: %s" % ", ".join(missing))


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
