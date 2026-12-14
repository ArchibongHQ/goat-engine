#!/usr/bin/env python3
"""Zero-target crash (10 Dec 2026, found while probing F-273): a run
with zero target fixtures crashed the main enricher (files/enrich_v2.py)
in the per-fixture assembly with `NameError: name 'add' is not defined`.
The binding `add = distill_additions(ev)` sat inside the
`if ev["eventId"] in per_fixture_last:` block, but `add["pitch_size"]`
was used unconditionally later in the same loop body (match_context),
and the re-bind `add = rec["distill_additions"]` came after that use.
A zero-target slate is real: an acquisition that returns nothing, or
a slate where no fixture has a played match before kickoff.

The fix binds `add` right after `rec["distill_additions"] =
distill_additions(ev)` (which already runs for every fixture), so the
name is bound before any unconditional use -- and on a mixed slate a
non-target fixture no longer silently reuses the previous fixture's
`add` for its pitch size / travel distance.

The end-to-end test runs the enricher as a subprocess against a
minimal synthetic run folder built in-test: two fixtures, neither with
a played match, so target = 0. The sportlist fetch still runs live
and degrades gracefully when it fails, exactly as in production.

Pre-fix the run died in assembly:
    File ".../enrich_v2.py", line 2533, in <module>
        "pitch_dimensions": val(add["pitch_size"], ...
    NameError: name 'add' is not defined

Run targeted only (the coordinator runs the full suite serialized):
    cd files && python3 -m unittest tests.test_enrich_v2_zero_target -v
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENRICH = os.path.join(STAGE, "enrich_v2.py")

# The fix: `add` is bound from the already-computed distill_additions
# record before the first unconditional use (match_context).
BIND_LINE = 'add = rec["distill_additions"]'
FIRST_UNGUARDED_USE = '"pitch_dimensions": val(add["pitch_size"]'


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _uts(uid, avg):
    return {"uniqueteam": {"_id": uid},
            "goals_scored": {"average": avg, "total": 21, "matches": 15},
            "goals_conceded": {"average": 1.1, "total": 17, "matches": 15}}


def _fixture(event_id, home, away, home_uid, away_uid, run_date):
    return {
        "eventId": event_id, "home": home, "away": away,
        "league": "Test League",
        "kickoff_wat": "%s 15:00:00+01:00" % run_date,
        "odds": {"markets": []},
        "stats": {
            "ids": {"home_uid": home_uid, "away_uid": away_uid},
            # NO played matches: empty season-fixture list, so the
            # FIX2 target rule excludes this fixture.
            "stats_season_fixtures": [{"data": {"matches": []}}],
            # Season goals data, so the F-230 slate-wide gate passes
            # once the crash is fixed and the run can exit 0.
            "stats_season_uniqueteamstats": [{"data": {"stats": {
                "uniqueteams": {
                    "k_home": _uts(home_uid, 1.4),
                    "k_away": _uts(away_uid, 1.2),
                }}}}],
        },
    }


def _build_zero_target_folder(root, run_date):
    """Two-fixture run folder, target = 0: neither fixture has a
    played match in its cached season fixtures before kickoff."""
    run_dir = os.path.join(root, run_date)
    os.makedirs(os.path.join(run_dir, "raw"), exist_ok=True)
    events = [
        _fixture("sr:match:90000001", "Test Home A", "Test Away A",
                 111, 222, run_date),
        _fixture("sr:match:90000002", "Test Home B", "Test Away B",
                 333, 444, run_date),
    ]
    with open(os.path.join(run_dir, "events.json"), "w") as fh:
        json.dump(events, fh)
    return run_dir


class TestAddBoundBeforeFirstUse(unittest.TestCase):
    """Structural guard: the binding cannot silently move back below
    the first unconditional use of `add`."""

    def test_bind_precedes_pitch_dimensions(self):
        source = _read(ENRICH)
        self.assertLess(source.index(BIND_LINE),
                        source.index(FIRST_UNGUARDED_USE),
                        "`add` must be bound before match_context reads "
                        "add[\"pitch_size\"]")


class TestZeroTargetSlate(unittest.TestCase):
    """End to end: a zero-target slate completes cleanly with a
    valid, well-formed (empty-of-rates) result, not a crash."""

    def _run_enricher(self, run_dir, tmpdir):
        env = dict(os.environ)
        env["GOAT_RUN_DIR"] = run_dir
        env["TMPDIR"] = tmpdir  # never /tmp: 512 MB tmpfs, fills fast
        proc = subprocess.run(
            [sys.executable, ENRICH], cwd=STAGE, env=env,
            capture_output=True, text=True, timeout=300)
        self.assertEqual(proc.returncode, 0,
                         "enricher failed:\n%s" % proc.stderr[-2000:])
        self.assertIn("DONE enrich_v2", proc.stdout)

    def test_zero_target_completes_with_well_formed_output(self):
        run_date = "2026-12-11"
        root = tempfile.mkdtemp(prefix="zero-target-")
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        try:
            run_dir = _build_zero_target_folder(root, run_date)
            self._run_enricher(run_dir, root)
            with open(os.path.join(run_dir,
                                   "enrichment_v2.json")) as fh:
                enrichment = json.load(fh)
            with open(os.path.join(run_dir,
                                   "coverage_v2.json")) as fh:
                coverage = json.load(fh)
            self.assertEqual(coverage["events_total"], 2)
            self.assertEqual(coverage["target_fixtures_non_goal_market"],
                             0)
            self.assertEqual(coverage["date"], run_date)
            self.assertEqual(set(enrichment),
                             {"sr:match:90000001", "sr:match:90000002"})
            for event_id, rec in enrichment.items():
                with self.subTest(event_id=event_id):
                    # No played matches: rates honestly "Not acquired".
                    self.assertTrue(
                        (rec.get("non_goal_rates") or {}).get(
                            "status", "").startswith("Not acquired"))
                    # distill_additions present for every fixture.
                    self.assertIn("distill_additions", rec)
                    # Pitch/travel distilled from this fixture's own
                    # (absent) match_info: None + NPA, never another
                    # fixture's values and never a crash.
                    ctx = rec["enrichment"]["match_context"]
                    self.assertIsNone(ctx["pitch_dimensions"]["value"])
                    self.assertEqual(ctx["pitch_dimensions"]["status"],
                                     "Not publicly available")
                    self.assertIsNone(ctx["travel_distance"]["value"])
                    self.assertEqual(ctx["travel_distance"]["status"],
                                     "Not publicly available")
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
