"""Audit 18 Dec 2026, owner D: checklist, football-data use6, previews, xG.

Run from staging root: python3 -m pytest tests/test_audit_d_checklist.py -q
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import preview_search as ps
import run_checklist as rc
import verify_football_data_uses as fd
import xg_join as xj


def write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(obj, f)


def backtest_corpus(fd_dir):
    write_json(os.path.join(fd_dir, "backtest_results.json"), {
        "matches_loaded": 36064,
        "seasons": ["2122", "2223", "2324", "2425", "2526"],
        "runs": {"all_rules_on": {
            "band_calib": {str(i): {} for i in range(8)},
            "fixture_pick": {"picks": 10}}}})
    with open(os.path.join(fd_dir, "backtest_report.md"), "w") as f:
        f.write("report\n")


class TestUse6(unittest.TestCase):
    def test_missing_in_run_but_present_in_prior_day_is_named(self):
        # 18 Dec root cause: the offline corpus was not copied into the
        # day folder, though the 17 Dec folder carries a valid one.
        with tempfile.TemporaryDirectory() as td:
            backtest_corpus(os.path.join(td, "2026-12-17", "football_data"))
            run = os.path.join(td, "2026-12-18")
            os.makedirs(os.path.join(run, "football_data"))
            status, msg, detail = fd.check_use6(
                os.path.join(run, "football_data"),
                run_dir=run, run_date="2026-12-18")
            self.assertEqual(status, "PASS", msg)
            self.assertIn("2026-12-17", msg)
            self.assertIn("not copied", msg)
            self.assertEqual(detail["corpus_run_date"], "2026-12-17")

    def test_absent_everywhere_still_fails(self):
        with tempfile.TemporaryDirectory() as td:
            run = os.path.join(td, "2026-12-18")
            os.makedirs(os.path.join(run, "football_data"))
            status, msg, _ = fd.check_use6(
                os.path.join(run, "football_data"),
                run_dir=run, run_date="2026-12-18")
            self.assertEqual(status, "FAIL")
            self.assertIn("absent", msg)

    def test_future_corpus_is_never_used(self):
        with tempfile.TemporaryDirectory() as td:
            backtest_corpus(os.path.join(td, "2026-12-19", "football_data"))
            run = os.path.join(td, "2026-12-18")
            os.makedirs(os.path.join(run, "football_data"))
            status, _, _ = fd.check_use6(
                os.path.join(run, "football_data"),
                run_dir=run, run_date="2026-12-18")
            self.assertEqual(status, "FAIL")


class TestFinalGate(unittest.TestCase):
    ITEMS = [
        {"id": "a", "blocking": True, "status": "PASS"},
        {"id": "acq-fd-proof", "blocking": False, "status": "FAIL"},
    ]

    def test_nonblocking_fail_blocks_final_by_default(self):
        blocked, fails = rc.final_gate(self.ITEMS, final=True)
        self.assertTrue(blocked)
        self.assertEqual(fails, ["acq-fd-proof"])

    def test_disclosed_ship_reason_overrides_nonblocking_only(self):
        blocked, fails = rc.final_gate(
            self.ITEMS, final=True,
            ship_with_fail_reason="offline corpus, board unaffected")
        self.assertFalse(blocked)
        self.assertEqual(fails, ["acq-fd-proof"])

    def test_blocking_fail_never_overridden(self):
        items = [{"id": "b", "blocking": True, "status": "FAIL"}]
        blocked, _ = rc.final_gate(
            items, final=True, ship_with_fail_reason="please")
        self.assertTrue(blocked)

    def test_rep_fixtures_fail_ships_only_with_disclosure(self):
        # House rule: the fixtures file never blocks the board, but
        # its FAIL is still named in the gate record and banner.
        items = [{"id": "rep-fixtures", "blocking": False,
                  "status": "FAIL"}]
        blocked, fails = rc.final_gate(items, final=True)
        self.assertFalse(blocked)
        self.assertEqual(fails, ["rep-fixtures"])

    def test_nonfinal_keeps_old_semantics(self):
        blocked, _ = rc.final_gate(self.ITEMS, final=False)
        self.assertFalse(blocked)


class TestScoredShare(unittest.TestCase):
    CENSUS = {"markets_scored": 8161, "markets_offered": 23915,
              "markets_logged_only": 15754,
              "scored_share": 8161 / 23915, "floor": 0.95,
              "fixtures_analysed": 158, "residue": []}

    def test_evidence_names_denominator(self):
        status, ev = rc.scored_share_status(self.CENSUS, board_fixtures=158)
        self.assertEqual(status, "WARN")
        self.assertIn("8161 of 23915 markets scored", ev)
        self.assertIn("markets scored / markets offered", ev)
        self.assertIn("34.1%", ev)

    def test_stale_early_census_fails(self):
        # The 5-of-10 early-pass census quoted against a 158 board.
        stale = dict(self.CENSUS, markets_scored=5, markets_offered=10,
                     markets_logged_only=5, scored_share=0.5,
                     fixtures_analysed=1)
        status, ev = rc.scored_share_status(stale, board_fixtures=158)
        self.assertEqual(status, "FAIL")
        self.assertIn("stale", ev)

    def test_inconsistent_share_fails(self):
        bad = dict(self.CENSUS, scored_share=0.5)
        status, ev = rc.scored_share_status(bad, board_fixtures=158)
        self.assertEqual(status, "FAIL")
        self.assertIn("inconsistent", ev)


class TestPreviews(unittest.TestCase):
    def test_retry_count_is_single_source_with_breakdown(self):
        vs = [
            {"eventId": "1", "verdict": "SELECTION", "combined_score": 90,
             "raw_edge": 1.0, "previews_found": 5,
             "preview_status": "searched"},
            {"eventId": "2", "verdict": "SELECTION", "combined_score": 80,
             "raw_edge": 9.0, "previews_found": 0,
             "preview_status": None},
            {"eventId": "3", "verdict": "NO_BET", "combined_score": 0,
             "raw_edge": 0, "previews_found": 5,
             "preview_status": "searched"},
        ]
        owed, note = rc.preview_retry_note(vs)
        self.assertEqual(owed, len(ps.retry_queue(vs)))
        self.assertIn("retry owed on %d fixture(s)" % owed, note)
        self.assertIn("below the 10-source treatment", note)
        self.assertIn("max recorded 5", note)


class TestXgRefused(unittest.TestCase):
    def test_failed_join_discloses_goals_only_and_denominator_gap(self):
        report = {"status": "failed",
                  "freshness": {"failures": [
                      "prep status 'refused' is not fresh data "
                      "(expected ok/partial)"]},
                  "coverage": {"verdicts": 159,
                               "verdicts_with_real_xg": 0}}
        status, ev = rc.xg_fresh_status(
            report, None, "2026-12-18", board_fixtures=158)
        self.assertEqual(status, "WARN")
        self.assertIn("refused", ev)
        self.assertIn("goals-only", ev)
        self.assertIn("0/159", ev)
        self.assertIn("board has 158 fixtures", ev)

    def test_failed_coverage_counts_selections_honestly(self):
        with tempfile.TemporaryDirectory() as td:
            write_json(os.path.join(td, "verdicts.json"), [
                {"verdict": "SELECTION"}, {"verdict": "NO_BET"}])
            cov = xj._failed_coverage(td, os.path.join(td, "verdicts.json"))
            self.assertEqual(cov["selections"], 1)
            self.assertEqual(cov["selections_with_xg_rate"], 0.0)
            self.assertEqual(cov["coverage_mode"],
                             "unavailable_goals_only")
            self.assertIn("refused", cov["disclosure"])


class TestNoBetBreakdown(unittest.TestCase):
    def test_youth_and_pre_delivery_counts_named(self):
        vs = [
            {"verdict": "NO_BET", "no_bet_reason_code": "nonsenior_thin",
             "level": "U21", "home": "A U21", "away": "B U21",
             "kickoff_wat": "2026-12-18 15:00:00+01:00"},
            {"verdict": "NO_BET", "no_bet_reason_code": "kicked_off",
             "level": "Senior", "home": "C", "away": "D",
             "kickoff_wat": "2026-12-18 02:00:00+01:00"},
            {"verdict": "SELECTION", "level": "Senior",
             "kickoff_wat": "2026-12-18 20:00:00+01:00"},
        ]
        note = rc.no_bet_breakdown(vs)
        self.assertIn("nonsenior_thin 1", note)
        self.assertIn("youth/reserve no-bets 1", note)
        self.assertIn("kicked off before 06:00 WAT: 1", note)


if __name__ == "__main__":
    unittest.main()
