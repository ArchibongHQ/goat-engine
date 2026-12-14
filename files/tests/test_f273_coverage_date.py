#!/usr/bin/env python3
"""F-273 (10 Dec 2026): coverage_v2.json carried a hardcoded
"date": "2026-12-06" in both enrichers, so the gate's staleness check
(coverage date must equal the run date) failed every run after 6 Dec --
even a fully complete, fresh enrichment. The D-28 dry run proved it
twice: with --date 2026-12-10 the gate blocked on
`coverage date='2026-12-06', run date=2026-12-10 (stale file)`.

The fix derives the coverage date from the run folder (WORK basename),
never a literal -- so a repair re-run after midnight still writes the
run date (RUN_TS is "now" and could be the next day) -- and gives
early_enrich_v2.py the same GOAT_RUN_DIR override enrich_v2.py already
had, so its WORK is the run folder too.

The end-to-end test runs each enricher as a subprocess against a
minimal synthetic run folder built in-test: one target fixture (a
corner market + one played match, so the FIX2 target rule includes
it), empty-data gismo cache files so no network fetch is needed for
the stats/timeline/lastxextended docs. The sportlist fetch still runs
live and degrades gracefully when it fails, exactly as in production.

Run targeted only (the coordinator runs the full suite serialized):
    cd files && python3 -m unittest tests.test_f273_coverage_date -v
"""
import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENRICH = os.path.join(STAGE, "enrich_v2.py")
EARLY_ENRICH = os.path.join(STAGE, "early_enrich_v2.py")

DERIVED_DATE_LINE = '"date": os.path.basename(WORK.rstrip(os.sep)),'
HARDCODED_DATE = '"date": "2026-12-06"'
WORK_OVERRIDE = ('WORK = os.environ.get("GOAT_RUN_DIR", '
                 '"/home/hatch/workspace/daily-runs/2026-12-06")')


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _work_assign_node(source):
    """The `WORK = ...` assignment statement out of an enricher source
    (the enricher is a script: importing it would run the whole
    enrichment). Same pattern as tests.test_f225_f230_enrichment."""
    tree = ast.parse(source)
    return next(n for n in tree.body
                if isinstance(n, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == "WORK"
                        for t in n.targets))


def _coverage_date_node(source):
    """The value node of the coverage dict's "date" key, extracted
    from the source AST so the test exercises the file's own
    expression, not a copy of it."""
    tree = ast.parse(source)
    assign = next(n for n in tree.body
                  if isinstance(n, ast.Assign)
                  and any(isinstance(t, ast.Name) and t.id == "coverage"
                          for t in n.targets))
    for key, value in zip(assign.value.keys, assign.value.values):
        if isinstance(key, ast.Constant) and key.value == "date":
            return value
    raise AssertionError("coverage dict has no \"date\" key")


def _derived_date(source, run_dir):
    """Evaluate the file's coverage-date expression with WORK set to
    run_dir, the way the enricher computes it at runtime."""
    ns = {"os": os}
    ns["os"].environ["GOAT_RUN_DIR"] = run_dir
    try:
        exec(compile(ast.Module(body=[_work_assign_node(source)],
                                type_ignores=[]), "<work-assign>", "exec"),
             ns)
        work = ns["WORK"]
        return eval(compile(ast.Expression(_coverage_date_node(source)),
                            "<coverage-date>", "eval"),
                    {"os": os, "WORK": work})
    finally:
        ns["os"].environ.pop("GOAT_RUN_DIR", None)


def _build_minimal_folder(root, run_date):
    """One-target-fixture run folder: a corner market (so the fixture
    is a target under the FIX2 rule) plus one played match, with
    empty-data gismo cache files so the run completes offline."""
    run_dir = os.path.join(root, run_date)
    os.makedirs(os.path.join(run_dir, "raw", "gismo"), exist_ok=True)
    played = {
        "_id": 9001, "_seasonid": 1,
        "periods": {"p1": {"home": 1, "away": 0},
                    "ft": {"home": 2, "away": 1}},
        "result": {"home": 2, "away": 1},
        "teams": {"home": {"uid": 111}, "away": {"uid": 222}},
        "time": {"uts": 1765400000},  # 10 Dec 2026, before kickoff
    }
    fixture = {
        "eventId": "sr:match:90000001", "home": "Test Home",
        "away": "Test Away", "league": "Test League",
        "kickoff_wat": "%s 15:00:00+01:00" % run_date,
        "odds": {"markets": [{"name": "Home Team Total Corners",
                              "outcomes": []}]},
        "stats": {
            "ids": {"home_uid": 111, "away_uid": 222},
            "stats_season_fixtures": [{"data": {"matches": [played]}}],
        },
    }
    with open(os.path.join(run_dir, "events.json"), "w") as fh:
        json.dump([fixture], fh)
    with open(os.path.join(run_dir, "early_events_enriched.json"), "w") as fh:
        json.dump([fixture], fh)
    with open(os.path.join(run_dir, "early_msport_comparison.json"), "w") as fh:
        json.dump({}, fh)
    for name in ("match_statistics_9001", "timeline_9001",
                 "lastxextended_111", "lastxextended_222"):
        with open(os.path.join(run_dir, "raw", "gismo",
                               name + ".json"), "w") as fh:
            json.dump({"queryUrl": "synthetic",
                       "doc": [{"_doc": name.split("_")[0], "data": {}}]},
                      fh)
    return run_dir


class TestCoverageDateNotHardcoded(unittest.TestCase):
    """Structural guards: the literal cannot silently come back."""

    def test_no_hardcoded_coverage_date(self):
        for path in (ENRICH, EARLY_ENRICH):
            with self.subTest(path=os.path.basename(path)):
                self.assertNotIn(HARDCODED_DATE, _read(path))

    def test_coverage_date_derives_from_work(self):
        for path in (ENRICH, EARLY_ENRICH):
            with self.subTest(path=os.path.basename(path)):
                self.assertIn(DERIVED_DATE_LINE, _read(path))

    def test_early_work_honours_goat_run_dir(self):
        # Without this, the early enricher's WORK stays the hardcoded
        # 2026-12-06 folder and the derived date would still be wrong
        # on a direct (unstaged) run.
        self.assertIn(WORK_OVERRIDE, _read(EARLY_ENRICH))
        self.assertIn(WORK_OVERRIDE, _read(ENRICH))


class TestDerivedDateMatchesRunFolder(unittest.TestCase):
    """The file's own expression yields the run date, on two dates."""

    def test_two_run_dates(self):
        for path in (ENRICH, EARLY_ENRICH):
            source = _read(path)
            for run_date in ("2026-12-11", "2026-12-12"):
                with self.subTest(path=os.path.basename(path),
                                  run_date=run_date):
                    run_dir = os.path.join("/home/hatch/workspace",
                                           "daily-runs", run_date)
                    self.assertEqual(_derived_date(source, run_dir),
                                     run_date)


class TestEndToEndCoverageDate(unittest.TestCase):
    """Each enricher writes the run date into its coverage file."""

    def _run_enricher(self, script, run_dir, tmpdir):
        env = dict(os.environ)
        env["GOAT_RUN_DIR"] = run_dir
        env["TMPDIR"] = tmpdir  # never /tmp: 512 MB tmpfs, fills fast
        proc = subprocess.run(
            [sys.executable, script], cwd=STAGE, env=env,
            capture_output=True, text=True, timeout=300)
        self.assertEqual(proc.returncode, 0,
                         "enricher failed:\n%s" % proc.stderr[-2000:])

    def test_both_enrichers_write_run_date(self):
        for run_date in ("2026-12-11", "2026-12-12"):
            with self.subTest(run_date=run_date):
                root = tempfile.mkdtemp(prefix="f273-")
                self.addCleanup(shutil.rmtree, root, ignore_errors=True)
                try:
                    run_dir = _build_minimal_folder(root, run_date)
                    self._run_enricher(ENRICH, run_dir, root)
                    with open(os.path.join(run_dir,
                                           "coverage_v2.json")) as fh:
                        self.assertEqual(json.load(fh)["date"], run_date)
                    self._run_enricher(EARLY_ENRICH, run_dir, root)
                    with open(os.path.join(
                            run_dir, "early_coverage_v2.json")) as fh:
                        self.assertEqual(json.load(fh)["date"], run_date)
                finally:
                    shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
