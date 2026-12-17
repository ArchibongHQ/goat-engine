"""Slice C checklist faults, 17 Dec 2026 early board (4 fixtures).

Root causes reproduced here:
1. an-checklist: the early driver shipped market_family=None with the
   selected flag only in evaluated_families and no best_line.
   board_gate.reconcile_reasons keyed on market_family, cleared every
   selected flag, and a later derivation stamped
   market_family=asian_handicap with no candidate line recorded.
2. acq-xg-fresh: xg_join only knew verdicts.json and the early chain
   never ran it, so no xg_join_<date>.json existed at all.
3. an-scored-share: the census was only written by build_report.py
   (main board) from main-board inputs; the early chain never ran it.
4. rep-fixtures: the all-fixtures builder/verifier only knew
   main-board input names and the early chain never ran them.

The fix wires one deterministic early-artifacts stage into
merge_early and teaches the three tools the early input names.
Nothing here weakens a gate: a refused xG prep still reports failed,
the scored share is computed from the priced candidates, and the
fixtures file must still pass the same 9 verifier checks.
"""
import json
import os
import sys
import tempfile
import unittest

FILES_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, FILES_DIR)

import board_gate  # noqa: E402
import market_coverage  # noqa: E402


def _ef(selected_family):
    fams = {}
    for fam in ("1x2", "asian_handicap", "clean_sheet", "totals"):
        fams[fam] = {"family": fam, "selected": fam == selected_family,
                     "reason": "Priced. Selected." if fam == selected_family
                     else "Priced. Not selected.",
                     "combined_score": 41.55 if fam == selected_family else 10.0}
    return fams


def _ah_verdict():
    # CD Mineros Potosi v Academia del Balompie Boliviano, 17 Dec early:
    # Handicap Home (-1.0) @3.8 shipped, market_family None, no best_line.
    return {
        "eventId": "sr:match:77887182", "home": "CD Mineros Potosi",
        "away": "Academia del Balompie Boliviano",
        "verdict": "SELECTION", "market": "Handicap",
        "market_family": None, "outcome": "Home (-1.0)",
        "specifier": "hcp=-1", "odds": 3.8, "confidence": 24.9,
        "raw_prob": 39.4, "combined_score": 41.55,
        "bookAs": {"market_name": "Handicap", "specifier": "hcp=-1",
                   "selection_desc": "Home (-1.0)", "market_id": "16"},
        "evaluated_families": _ef("asian_handicap"),
    }


class TestSelectedFamilyRecord(unittest.TestCase):
    def test_reconcile_stamps_family_and_best_line_from_shipped_pick(self):
        v = _ah_verdict()
        board_gate.reconcile_reasons(v)
        self.assertEqual(v["market_family"], "asian_handicap")
        entry = v["evaluated_families"]["asian_handicap"]
        self.assertTrue(entry["selected"])
        self.assertEqual(entry["best_line"]["market"], "Handicap")
        self.assertEqual(entry["best_line"]["outcome"], "Home (-1.0)")
        self.assertEqual(entry["best_line"]["specifier"], "hcp=-1")
        self.assertEqual(entry["best_line"]["odds"], 3.8)
        for fam, rec in v["evaluated_families"].items():
            if fam != "asian_handicap":
                self.assertFalse(rec["selected"], fam)

    def test_reconcile_clean_sheet_family_not_unknown(self):
        v = _ah_verdict()
        v.update({"market": "2nd Half - Home Clean Sheet",
                  "outcome": "Yes", "specifier": "", "odds": 1.73,
                  "evaluated_families": _ef("clean_sheet")})
        board_gate.reconcile_reasons(v)
        self.assertEqual(v["market_family"], "clean_sheet")
        self.assertTrue(v["evaluated_families"]["clean_sheet"]["selected"])
        self.assertEqual(
            v["evaluated_families"]["clean_sheet"]["best_line"]["market"],
            "2nd Half - Home Clean Sheet")

    def test_no_bet_still_clears_every_selected_flag(self):
        v = _ah_verdict()
        v["verdict"] = "NO_BET"
        board_gate.reconcile_reasons(v)
        self.assertFalse(any(r["selected"]
                             for r in v["evaluated_families"].values()))

    def test_coverage_ledger_accepts_reconciled_early_board(self):
        verdicts = []
        for fam, market, outcome in (
                ("asian_handicap", "Handicap", "Home (-1.0)"),
                ("clean_sheet", "2nd Half - Home Clean Sheet", "Yes")):
            v = _ah_verdict()
            v.update({"market": market, "outcome": outcome,
                      "evaluated_families": _ef(fam)})
            board_gate.reconcile_reasons(v)
            self.assertEqual(v["market_family"], fam)
            verdicts.append(v)
        fixtures = [{
            "markets_offered": ["Handicap", "2nd Half - Home Clean Sheet"],
            "evaluated_families": v["evaluated_families"],
            "selected_family": v["market_family"],
            "selected_market": v["market"],
        } for v in verdicts]
        status, evidence = market_coverage.checklist_coverage_check(fixtures)
        self.assertEqual(status, "PASS", evidence)


def _write(run, name, obj):
    with open(os.path.join(run, name), "w", encoding="utf-8") as f:
        json.dump(obj, f)


def _early_run(run):
    """One-fixture early run folder in the 17 Dec shape."""
    event = {
        "eventId": "sr:match:77887182", "home": "CD Mineros Potosi",
        "away": "Academia del Balompie Boliviano", "league": "Bolivia",
        "kickoff_wat": "2026-12-17 01:00:00+01:00",
        "odds": {"markets": [
            {"id": "16", "name": "Handicap", "specifier": "hcp=-1",
             "status": 0,
             "outcomes": {"Home (-1.0)": 3.8, "Away (+1.0)": 1.23}},
            {"id": "18", "name": "Over/Under", "specifier": "total=2.5",
             "status": 0,
             "outcomes": {"Over 2.5": 1.9, "Under 2.5": 1.9}},
        ]},
    }
    _write(run, "early_events.json", [event])
    _write(run, "early_verdicts.json",
           {"date": "2026-12-17", "verdicts": [_ah_verdict()]})
    _write(run, "early_enrichment_v2.json", {})
    _write(run, "early_msport_comparison.json", {})
    _write(run, "early_football_data.json", {})
    _write(run, "early_candidates.json", {
        "sr:match:77887182": {
            "label": "AH Home -1.0", "market": "Handicap",
            "outcome": "Home (-1.0)",
            "candidates": [{"label": "AH Home -1.0"},
                           {"label": "Over 2.5"}],
        }})
    # The 17 Dec prep was refused: 40 requested, 0 rows. The join must
    # report that failure loudly, never reuse stale rows.
    _write(run, "xg_prep_2026-12-17.json", {
        "run_date": "2026-12-17", "status": "refused",
        "stopped_early": None, "teams_requested": 40,
        "teams_with_rows": 0})


class TestEarlyArtifactsStage(unittest.TestCase):
    def test_stage_writes_all_three_artifacts_honestly(self):
        import early_artifacts
        with tempfile.TemporaryDirectory() as run:
            _early_run(run)
            result = early_artifacts.run_early_artifacts(run, "2026-12-17")
            # xG: report exists and names the refused prep (disclosed
            # failure, goals-only), early verdicts untouched by join.
            with open(os.path.join(run, "xg_join_2026-12-17.json")) as f:
                join = json.load(f)
            self.assertEqual(join["status"], "failed")
            self.assertEqual(result["xg_join"]["status"], "failed")
            # Scored share: census computed from the priced early
            # candidates (Handicap + Over/Under both priced).
            with open(os.path.join(run, "scored_share.json")) as f:
                census = json.load(f)
            self.assertIsNone(census["unavailable"], census)
            self.assertEqual(census["markets_offered"], 2)
            self.assertEqual(census["markets_scored"], 2)
            self.assertEqual(census["scored_share"], 1.0)
            # All-fixtures: built from early inputs and verified 9/9.
            self.assertTrue(os.path.isfile(
                os.path.join(run, "all_fixtures_2026-12-17.html")))
            self.assertEqual(result["all_fixtures"]["status"], "ok",
                             result["all_fixtures"])
            self.assertIn("9/9", result["all_fixtures"]["evidence"])

    def test_stage_never_leaves_a_stale_fixtures_file_on_failure(self):
        import early_artifacts
        with tempfile.TemporaryDirectory() as run:
            _early_run(run)
            with open(os.path.join(run, "all_fixtures_2026-12-17.html"),
                      "w") as f:
                f.write("<html>stale main-board file</html>")
            os.unlink(os.path.join(run, "early_events.json"))
            result = early_artifacts.run_early_artifacts(run, "2026-12-17")
            self.assertEqual(result["all_fixtures"]["status"], "withheld")
            self.assertFalse(os.path.exists(
                os.path.join(run, "all_fixtures_2026-12-17.html")))
            self.assertTrue(os.path.isfile(os.path.join(
                run, "all_fixtures_withheld_2026-12-17.txt")))


class TestMergeEarlyWiring(unittest.TestCase):
    def test_merge_early_runs_the_stage_and_never_dies_on_it(self):
        import merge_early
        calls = []

        class _Stub:
            @staticmethod
            def run_early_artifacts(run_dir, date):
                calls.append((run_dir, date))
                raise RuntimeError("boom")

        orig = sys.modules.get("early_artifacts")
        sys.modules["early_artifacts"] = _Stub
        try:
            result = merge_early._run_early_artifacts_or_report(
                "/tmp/run-x", "2026-12-17")
        finally:
            if orig is None:
                sys.modules.pop("early_artifacts", None)
            else:
                sys.modules["early_artifacts"] = orig
        self.assertEqual(calls, [("/tmp/run-x", "2026-12-17")])
        self.assertIn("boom", result["error"])


if __name__ == "__main__":
    unittest.main()
