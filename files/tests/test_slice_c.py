#!/usr/bin/env python3
"""Slice C tests (weekly-review fixes 10 + 11, 6 Dec 2026).

Runs against the repo copies in files/ (never the live files).
Usage: python3 tests/test_slice_c.py
Exit 0 = all pass. Stdlib unittest only (no pytest on this box).
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES_DIR = os.path.dirname(HERE)
sys.path.insert(0, FILES_DIR)

import booking_checks  # noqa: E402
import delivery_gate  # noqa: E402
import scoring  # noqa: E402
import scoring_rerun_guard as guard  # noqa: E402
import book_main_slips  # noqa: E402  (wiring import check only)


def _leg(event="sr:match:1"):
    return {"eventId": event, "match": "A v B", "bound_market": "Over/Under",
            "bound_outcome": "Over 2.5", "bound_odds": 1.5}


def _entry(code, booked, legs=None, error=None):
    return {"code": code, "requested": max(booked, 1), "booked": booked,
            "totalOdds": 2.0 if code else None,
            "booked_legs": legs if legs is not None else
            ([_leg()] * booked if booked else []),
            "unmatched": [], "error": error}


def _checklist(items, validator_exit=0, validator_complete=True):
    d = {"validator_exit": validator_exit, "items": items}
    if validator_complete is not None:
        d["validator_complete"] = validator_complete
    return d


def _item(iid, status, blocking=True, evidence=""):
    return {"id": iid, "title": iid, "rule": "", "blocking": blocking,
            "status": status, "evidence": evidence}


class TestDeliveryGate(unittest.TestCase):
    def _decide(self, checklist):
        with tempfile.TemporaryDirectory() as td:
            if checklist is not None:
                with open(os.path.join(td, "checklist.json"), "w") as f:
                    json.dump(checklist, f)
            return delivery_gate.decide(td)

    def test_clean_board_ships(self):
        d, r = self._decide(_checklist(
            [_item("an-no-under", "PASS"), _item("slip-validate", "PASS")]))
        self.assertEqual(d, "SHIP")
        self.assertEqual(r, [])

    def test_validator_exit_minus9_withheld(self):
        # 5 Dec replay shape: exit -9 (OOM), no RESULT line.
        d, r = self._decide(_checklist(
            [_item("an-no-under", "FAIL", True,
                   "validate_board.py did not complete (no RESULT line)"),
             _item("slip-validate", "FAIL", True,
                   "validate_board.py exit -9; not run")],
            validator_exit=-9, validator_complete=False))
        self.assertEqual(d, "WITHHELD")
        self.assertTrue(any("-9" in x for x in r))
        self.assertTrue(any("did not complete" in x for x in r))

    def test_validator_exit_1_withheld(self):
        # 6 Dec shape: exit 1, 582 FAILs (validator ran, failed).
        d, r = self._decide(_checklist(
            [_item("an-score", "FAIL", True, "R22 mismatch")],
            validator_exit=1, validator_complete=True))
        self.assertEqual(d, "WITHHELD")

    def test_validator_complete_false_withheld_even_on_exit_0(self):
        d, r = self._decide(_checklist(
            [_item("an-no-under", "FAIL", True,
                   "validate_board.py did not complete (no RESULT line)")],
            validator_exit=0, validator_complete=False))
        self.assertEqual(d, "WITHHELD")

    def test_missing_checklist_withheld(self):
        d, r = self._decide(None)
        self.assertEqual(d, "WITHHELD")
        self.assertTrue(any("no checklist" in x for x in r))

    def test_null_validator_exit_withheld(self):
        d, r = self._decide(_checklist(
            [_item("an-no-under", "PASS")],
            validator_exit=None, validator_complete=None))
        # validator_complete=None omits the field; null exit is the gap.
        self.assertEqual(d, "WITHHELD")
        self.assertTrue(any("null" in x for x in r))

    def test_old_checklist_without_field_falls_back_to_evidence(self):
        # 5/6 Dec checklists predate validator_complete: the gate must
        # still catch them from the exit code + FAIL evidence.
        d, r = self._decide(_checklist(
            [_item("an-no-under", "FAIL", True,
                   "validate_board.py did not complete (no RESULT line)")],
            validator_exit=-9, validator_complete=None))
        self.assertEqual(d, "WITHHELD")

    def test_blocking_fail_withheld_even_when_validator_clean(self):
        d, r = self._decide(_checklist(
            [_item("book-verify", "FAIL", True, "three_odds: no code")]))
        self.assertEqual(d, "WITHHELD")

    def test_rep_deliver_pending_alone_ships(self):
        d, r = self._decide(_checklist(
            [_item("rep-deliver", "PENDING", True, "confirmed on delivery")]))
        self.assertEqual(d, "SHIP")

    def test_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "checklist.json"), "w") as f:
                json.dump(_checklist([_item("an-no-under", "PASS")]), f)
            rc = subprocess.run(
                [sys.executable, os.path.join(FILES_DIR, "delivery_gate.py"),
                 td], capture_output=True, text=True).returncode
            self.assertEqual(rc, 0)
            with open(os.path.join(td, "checklist.json"), "w") as f:
                json.dump(_checklist(
                    [_item("an-no-under", "FAIL", True, "x")],
                    validator_exit=-9, validator_complete=False), f)
            rc = subprocess.run(
                [sys.executable, os.path.join(FILES_DIR, "delivery_gate.py"),
                 td], capture_output=True, text=True).returncode
            self.assertEqual(rc, 3)


class TestBookingChecks(unittest.TestCase):
    def test_duplicate_code_second_slip_rejected(self):
        # 5 Dec shape: identical bound legs -> identical code.
        log = {
            "hundred_odds": _entry("Y1W4XM", 5, [_leg()] * 5),
            "lottery_ticket": _entry("Y1W4XM", 5, [_leg()] * 5),
            "thousand_odds": _entry("NTCF2Q", 6, [_leg()] * 6),
        }
        cleaned, rej, _ = booking_checks.validate_booking_log(log)
        self.assertEqual(cleaned["hundred_odds"]["code"], "Y1W4XM")
        self.assertIsNone(cleaned["lottery_ticket"]["code"])
        self.assertEqual(len(rej), 1)
        self.assertEqual(rej[0]["slip"], "lottery_ticket")
        self.assertEqual(rej[0]["code"], "Y1W4XM")

    def test_second_duplicate_pair_rejected(self):
        log = {
            "twenty_thousand_odds": _entry("YZ36X0", 2, [_leg()] * 2),
            "defensible_10": _entry("YZ36X0", 2, [_leg()] * 2),
        }
        cleaned, rej, _ = booking_checks.validate_booking_log(log)
        self.assertEqual(cleaned["twenty_thousand_odds"]["code"], "YZ36X0")
        self.assertIsNone(cleaned["defensible_10"]["code"])
        self.assertEqual(len(rej), 1)

    def test_zero_leg_code_rejected(self):
        log = {"match_result_10": _entry("ABCD12", 0, [])}
        cleaned, rej, _ = booking_checks.validate_booking_log(log)
        self.assertIsNone(cleaned["match_result_10"]["code"])
        self.assertEqual(len(rej), 1)
        self.assertEqual(rej[0]["reason"], "0 legs bound")

    def test_codeless_slip_is_not_a_rejection(self):
        log = {"match_result_10": _entry(None, 0, []),
               "halves_10": _entry(None, 0, [])}
        _, rej, _ = booking_checks.validate_booking_log(log)
        self.assertEqual(rej, [])

    def test_never_rebook_without_evidence_rejected(self):
        # 5 Dec Overnight as the main run logged it: code, booked 4,
        # booked_legs [] — the run bound 0 legs itself.
        log = {"overnight": _entry("JGH1NP", 4, [])}
        cleaned, rej, _ = booking_checks.validate_booking_log(
            log, never_rebook=("overnight",))
        self.assertIsNone(cleaned["overnight"]["code"])
        self.assertEqual(len(rej), 1)

    def test_never_rebook_with_early_evidence_kept(self):
        log = {"overnight": _entry("JGH1NP", 4, [])}
        cleaned, rej, _ = booking_checks.validate_booking_log(
            log, early_booked_legs={"overnight": [_leg()] * 4},
            never_rebook=("overnight",))
        self.assertEqual(cleaned["overnight"]["code"], "JGH1NP")
        self.assertEqual(cleaned["overnight"]["booked"], 4)
        self.assertEqual(len(cleaned["overnight"]["booked_legs"]), 4)
        self.assertEqual(rej, [])

    def test_clean_log_untouched(self):
        log = {"hundred_odds": _entry("AAAAAA", 5, [_leg()] * 5),
               "thousand_odds": _entry("BBBBBB", 6, [_leg()] * 6)}
        cleaned, rej, _ = booking_checks.validate_booking_log(log)
        self.assertEqual(rej, [])
        self.assertEqual(cleaned, log)

    def test_check_duplicate_codes_on_5dec_map(self):
        codes = {"100 odds": "Y1W4XM", "1000 odds": "NTCF2Q",
                 "Lottery ticket": "Y1W4XM", "20,000 odds": "YZ36X0",
                 "Defensible 10": "YZ36X0", "Corners 10": "QLHUPY",
                 "Overnight": "JGH1NP"}
        dups = booking_checks.check_duplicate_codes(codes)
        self.assertEqual(sorted(dups), ["Y1W4XM", "YZ36X0"])
        self.assertEqual(sorted(dups["Y1W4XM"]),
                         ["100 odds", "Lottery ticket"])

    def test_clean_codes_doc_drops_rejected_and_zero_leg(self):
        doc = {"codes": {"100 odds": "Y1W4XM", "Lottery ticket": "Y1W4XM",
                         "Match result 10": ""},
               "slips": [{"category": "100 odds", "code": "Y1W4XM",
                          "status": "booked", "legs": 5},
                         {"category": "Lottery ticket", "code": "Y1W4XM",
                          "status": "booked", "legs": 5},
                         {"category": "Corners 10", "code": "QLHUPY",
                          "status": "booked", "legs": 0}]}
        log = {"hundred_odds": _entry("Y1W4XM", 5, [_leg()] * 5),
               "lottery_ticket": _entry(None, 5, [_leg()] * 5)}
        display = {"hundred_odds": "100 odds",
                   "lottery_ticket": "Lottery ticket"}
        out, dropped = booking_checks.clean_codes_doc(
            doc, log, display=display)
        self.assertEqual(out["codes"]["Lottery ticket"], "")
        self.assertEqual(out["codes"]["100 odds"], "Y1W4XM")
        self.assertEqual([s["category"] for s in out["slips"]], ["100 odds"])
        self.assertTrue(any(d["category"] == "Lottery ticket"
                            for d in dropped))
        self.assertTrue(any(d["category"] == "Corners 10"
                            for d in dropped))


class TestScoringStatus(unittest.TestCase):
    def test_first_pass_5dec_rerun_required(self):
        s = scoring.scoring_status(
            {"coverage": {"outcomes_coverage": 0.5333}},
            run_date="2026-12-05")
        self.assertFalse(s["complete"])
        self.assertTrue(s["rerun_required"])
        self.assertEqual(s["rerun_due"], "2026-12-06 06:00 WAT")

    def test_complete_5dec_no_rerun(self):
        s = scoring.scoring_status(
            {"coverage": {"outcomes_coverage": 0.8878}},
            run_date="2026-12-05")
        self.assertTrue(s["complete"])
        self.assertFalse(s["rerun_required"])
        self.assertIsNone(s["rerun_due"])

    def test_boundary_80_percent_is_complete(self):
        s = scoring.scoring_status(
            {"coverage": {"outcomes_coverage": 0.80}}, run_date="2026-12-05")
        self.assertTrue(s["complete"])

    def test_missing_coverage_is_incomplete(self):
        s = scoring.scoring_status({"coverage": {}}, run_date="2026-12-05")
        self.assertFalse(s["complete"])
        self.assertEqual(s["outcomes_coverage"], 0.0)

    def test_marker_written_and_cleared(self):
        with tempfile.TemporaryDirectory() as td:
            partial = scoring.scoring_status(
                {"coverage": {"outcomes_coverage": 0.5}},
                run_date="2026-12-05")
            marker = scoring.write_rerun_marker(td, "2026-12-05", partial)
            self.assertTrue(marker and os.path.exists(marker))
            with open(marker) as f:
                self.assertEqual(json.load(f)["rerun_due"],
                                 "2026-12-06 06:00 WAT")
            complete = scoring.scoring_status(
                {"coverage": {"outcomes_coverage": 0.9}},
                run_date="2026-12-05")
            self.assertIsNone(scoring.write_rerun_marker(
                td, "2026-12-05", complete))
            self.assertFalse(os.path.exists(marker))


class TestRerunGuard(unittest.TestCase):
    def _scores_dir(self, coverage):
        td = tempfile.mkdtemp()
        scores = {"summary": {"coverage": {"outcomes_coverage": coverage}}}
        with open(os.path.join(td, "scores.json"), "w") as f:
            json.dump(scores, f)
        return td

    def test_partial_scores_due(self):
        due, reason = guard.rerun_due(self._scores_dir(0.5333))
        self.assertTrue(due)

    def test_complete_scores_not_due(self):
        due, _ = guard.rerun_due(self._scores_dir(0.8878))
        self.assertFalse(due)

    def test_marker_present_due(self):
        # Marker + NO scores.json: the marker is the only verdict -> due.
        td = tempfile.mkdtemp()
        with open(os.path.join(td, "scoring_rerun_needed.json"), "w") as f:
            json.dump({"outcomes_coverage": 0.5,
                       "rerun_due": "2026-12-06 06:00 WAT"}, f)
        due, _ = guard.rerun_due(td)
        self.assertTrue(due)

    def test_stale_marker_loses_to_fresh_complete_scores(self):
        # Fix-round M8: a fresh, complete scores.json beats a stale
        # marker left by an old-code re-score — no perpetual re-runs.
        td = self._scores_dir(0.9)
        with open(os.path.join(td, "scoring_rerun_needed.json"), "w") as f:
            json.dump({"outcomes_coverage": 0.5,
                       "rerun_due": "2026-12-06 06:00 WAT"}, f)
        due, _ = guard.rerun_due(td)
        self.assertFalse(due)

    def test_missing_scores_is_error_not_silent_skip(self):
        td = tempfile.mkdtemp()
        due, _ = guard.rerun_due(td)
        self.assertIsNone(due)


class TestRunChecklistValidatorField(unittest.TestCase):
    def test_checklist_records_validator_complete(self):
        # Tiny valid board: 1 selection, 1 slip leg matching its triple.
        bd = {"edge": 80, "confidence": 80, "data": 80, "lowvar": 80,
              "news": 80}
        verdict = {"eventId": "sr:match:12345678", "home": "A", "away": "B",
                   "league": "Test League", "verdict": "SELECTION",
                   "market": "Over/Under", "outcome": "Over 2.5",
                   "market_family": "totals", "odds": 1.5,
                   "market_id": "18", "specifier": "total=2.5",
                   "raw_prob": 0.8, "combined_score": 80.0,
                   "score_breakdown": bd}
        leg = {"eventId": "sr:match:12345678", "market_id": "18",
               "specifier": "total=2.5", "outcome": "Over 2.5",
               "raw_prob": 0.8}
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "verdicts.json"), "w") as f:
                json.dump([verdict], f)
            with open(os.path.join(td, "slips.json"), "w") as f:
                json.dump({"date": "2026-12-05",
                           "slips": [{"name": "100 odds", "legs": [leg]}]}, f)
            with open(os.path.join(td, "events.json"), "w") as f:
                json.dump([], f)
            r = subprocess.run(
                [sys.executable, os.path.join(FILES_DIR, "run_checklist.py"),
                 td, "--verdicts", "verdicts.json", "--slips", "slips.json"],
                capture_output=True, text=True, timeout=300, cwd=FILES_DIR)
            out = json.load(open(os.path.join(td, "checklist.json")))
            self.assertIn("validator_complete", out)
            self.assertTrue(out["validator_complete"])
            self.assertEqual(out["validator_exit"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
