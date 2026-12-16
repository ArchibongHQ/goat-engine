"""Slice C tests: xG join/checklist date resolution + honest empty
coverage. Regression for 15 Dec 2026 final-1710 board: acq-xg-fresh
FAILed looking for xg_join_final-1710.json while the real (failed,
disclosed) report xg_join_2026-12-15.json sat in the same folder,
and 0/105 verdicts carried xG because the credit balance was 0.

Run (from files/): python3 tests/test_xg_join_final_dir.py
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import run_checklist
import xg_join

FAILED_REPORT = {
    "date": "2026-12-15", "status": "failed",
    "freshness": {"failures": ["prep status 'refused' is not fresh data"]},
    "coverage": {},
}
OK_REPORT = {
    "date": "2026-12-15", "status": "ok",
    "freshness": {"failures": []},
    "coverage": {"verdicts": 105, "verdicts_with_xg": 40,
                 "selections": 60, "selections_with_xg": 25,
                 "teams_with_rows": 28, "teams_requested": 28,
                 "fotmob": {"verdicts_with_xg": 0}},
}


def write(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(doc, f)


class TestResolveXgJoin(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.day = os.path.join(self.tmp, "2026-12-15")
        self.final = os.path.join(self.day, "final-1710")
        os.makedirs(self.final)

    def status(self, run):
        xj, err, xg_date = run_checklist.resolve_xg_join(run)
        return run_checklist.xg_fresh_status(xj, err, xg_date)

    def test_final_subdir_finds_dated_report_in_same_folder(self):
        write(os.path.join(self.final, "xg_join_2026-12-15.json"),
              FAILED_REPORT)
        status, evidence = self.status(self.final)
        self.assertEqual(status, "WARN")  # disclosed, not wiring FAIL
        self.assertIn("refused", evidence)

    def test_final_subdir_falls_back_to_parent_day_folder(self):
        write(os.path.join(self.day, "xg_join_2026-12-15.json"), OK_REPORT)
        status, evidence = self.status(self.final)
        self.assertEqual(status, "PASS")
        self.assertIn("40/105", evidence)

    def test_day_folder_unchanged(self):
        write(os.path.join(self.day, "xg_join_2026-12-15.json"), OK_REPORT)
        self.assertEqual(self.status(self.day)[0], "PASS")

    def test_truly_missing_still_fails(self):
        status, evidence = self.status(self.final)
        self.assertEqual(status, "FAIL")
        self.assertIn("xg_join_2026-12-15.json missing", evidence)

    def test_stale_copied_report_date_mismatch_fails(self):
        stale = dict(OK_REPORT, date="2026-12-14")
        write(os.path.join(self.final, "xg_join_2026-12-15.json"), stale)
        status, evidence = self.status(self.final)
        self.assertEqual(status, "FAIL")
        self.assertIn("does not match", evidence)

    def test_ok_but_zero_coverage_still_fails(self):
        zero = json.loads(json.dumps(OK_REPORT))
        zero["coverage"]["verdicts_with_xg"] = 0
        write(os.path.join(self.final, "xg_join_2026-12-15.json"), zero)
        self.assertEqual(self.status(self.final)[0], "FAIL")


class TestResolveRunDate(unittest.TestCase):
    def test_final_subdir_uses_parent_date(self):
        self.assertEqual(
            xg_join.resolve_run_date("/x/daily-runs/2026-12-15/final-1710"),
            "2026-12-15")

    def test_day_folder_and_explicit(self):
        self.assertEqual(
            xg_join.resolve_run_date("/x/daily-runs/2026-12-15"),
            "2026-12-15")
        self.assertEqual(
            xg_join.resolve_run_date("/anywhere", "2026-12-15"),
            "2026-12-15")

    def test_no_date_anywhere_returns_none(self):
        self.assertIsNone(xg_join.resolve_run_date("/x/scratch/final-1710"))


class TestFailedJoinHonestCoverage(unittest.TestCase):
    def test_zero_balance_refusal_writes_labelled_empty_coverage(self):
        tmp = tempfile.mkdtemp()
        day = os.path.join(tmp, "2026-12-15")
        final = os.path.join(day, "final-1710")
        os.makedirs(final)
        verdicts = [{"eventId": str(i), "verdict": "SELECTION"}
                    for i in range(105)]
        write(os.path.join(final, "verdicts.json"), verdicts)
        write(os.path.join(final, "xg_prep_2026-12-15.json"),
              {"run_date": "2026-12-15", "status": "refused",
               "stopped_early": None, "teams_requested": 28,
               "teams_with_rows": 0})
        write(os.path.join(final, "apwin_xg_shadow.json"),
              {"coverage": {"fixtures": 107, "fixtures_both_teams": 35,
                            "fixtures_any_team": 51}})
        before = open(os.path.join(final, "verdicts.json")).read()
        code, report = xg_join.run(final, "2026-12-15")
        self.assertEqual(code, 1)
        self.assertEqual(report["status"], "failed")
        cov = report["coverage"]
        self.assertEqual(cov["verdicts"], 105)
        self.assertEqual(cov["verdicts_with_xg"], 0)
        self.assertEqual(cov["coverage_mode"], "unavailable_goals_only")
        self.assertTrue(cov["picks_unchanged"])
        self.assertEqual(cov["apwin_shadow"]["label"],
                         "shadow_only_unpromoted")
        self.assertEqual(cov["apwin_shadow"]["fixtures_both_teams"], 35)
        # verdicts untouched, no xG invented
        self.assertEqual(open(os.path.join(final, "verdicts.json")).read(),
                         before)
        self.assertTrue(os.path.exists(
            os.path.join(final, "xg_join_2026-12-15.json")))


if __name__ == "__main__":
    unittest.main()
