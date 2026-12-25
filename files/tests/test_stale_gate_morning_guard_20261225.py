#!/usr/bin/env python3
"""Stale gate morning guard, 25 December 2026.

A passed release_gate.json and a validator log saying the board may
be booked are diagnostic records from one generation. They must
never mint, deliver or score a board that stands withheld under an
authoritative withheld event or an explicit hard blockers record,
and Feeling Lucky and morning scoring must refuse a board with no
delivered codes. Fake files in temporary folders only.
"""
import hashlib
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

import safety_gates as gates  # noqa: E402

DATE = "2026-12-25"


def write(folder, name, obj):
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8") as fh:
        if isinstance(obj, str):
            fh.write(obj)
        else:
            json.dump(obj, fh)
    return path


class AuthoritativeBlockTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_open_withheld_event_blocks_beside_stale_pass(self):
        write(self.dir, "release_gate.json",
              {"passed": True, "withheld": False})
        write(self.dir, "withheld_%s.json" % DATE,
              {"run_date": DATE, "status": "withheld", "fixed": False,
               "failing_checks": [{"id": "peter-gate-rulings-pending"}]})
        detail = gates.authoritative_withheld_block(self.dir, DATE)
        self.assertIsNotNone(detail)
        self.assertIn("withheld", detail)

    def test_hard_blockers_record_blocks_without_event(self):
        write(self.dir, "hard_blockers.json", {"blockers": [
            {"id": "peter-gate-rulings-pending",
             "title": "Peter gate rulings pending",
             "evidence": "repetition and Double Chance rulings open"}]})
        detail = gates.authoritative_withheld_block(self.dir, DATE)
        self.assertIsNotNone(detail)
        self.assertIn("peter-gate-rulings-pending", detail)

    def test_corrupt_hard_blockers_record_blocks(self):
        write(self.dir, "hard_blockers.json", "{not json")
        self.assertIsNotNone(
            gates.authoritative_withheld_block(self.dir, DATE))

    def test_empty_hard_blockers_and_fixed_event_clear(self):
        write(self.dir, "hard_blockers.json", {"blockers": []})
        write(self.dir, "withheld_%s.json" % DATE,
              {"run_date": DATE, "status": "fixed", "fixed": True})
        self.assertIsNone(
            gates.authoritative_withheld_block(self.dir, DATE))

    def test_delivered_board_block_needs_codes_and_reports(self):
        write(self.dir, "report.html", "<html>board</html>")
        write(self.dir, "all_fixtures_%s.html" % DATE, "<html>x</html>")
        detail = gates.delivered_board_block(self.dir, DATE)
        self.assertIsNotNone(detail)
        self.assertIn("codes.json", detail)
        write(self.dir, "codes.json",
              {"date": DATE, "codes": {"3 odds": "ABC123"}})
        self.assertIsNone(gates.delivered_board_block(self.dir, DATE))

    def test_delivered_board_block_withheld_event_wins(self):
        write(self.dir, "report.html", "<html>board</html>")
        write(self.dir, "all_fixtures_%s.html" % DATE, "<html>x</html>")
        write(self.dir, "codes.json",
              {"date": DATE, "codes": {"3 odds": "ABC123"}})
        write(self.dir, "withheld_%s.json" % DATE,
              {"run_date": DATE, "status": "withheld", "fixed": False})
        self.assertIsNotNone(gates.delivered_board_block(self.dir, DATE))


class BookerRefusalTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = os.path.join(self.tmp.name, DATE)
        os.makedirs(self.dir)

    def tearDown(self):
        self.tmp.cleanup()

    def test_api_booker_refuses_stale_pass_beside_withheld_event(self):
        import book_slips_api
        write(self.dir, "release_gate.json",
              {"passed": True, "withheld": False})
        write(self.dir, "withheld_%s.json" % DATE,
              {"run_date": DATE, "status": "withheld", "fixed": False})
        with self.assertRaises(SystemExit) as caught:
            book_slips_api.refuse_if_withheld(
                self.dir, expected_head=None)
        self.assertEqual(caught.exception.code, 2)

    def test_api_booker_refuses_passed_true_withheld_true(self):
        import book_slips_api
        write(self.dir, "release_gate.json",
              {"passed": True, "withheld": True})
        with self.assertRaises(SystemExit) as caught:
            book_slips_api.refuse_if_withheld(
                self.dir, expected_head=None)
        self.assertEqual(caught.exception.code, 2)

    def test_api_booker_allows_only_full_composition_clean_pass(self):
        import book_slips_api
        from tests.test_release_gate_composition_20261225 import (
            HEAD, NOW, _passing_records)
        write(self.dir, "release_gate.json",
              {"passed": True, "withheld": False})
        with self.assertRaises(SystemExit) as caught:
            book_slips_api.refuse_if_withheld(
                self.dir, expected_head=HEAD, now=NOW)
        self.assertEqual(caught.exception.code, 2)
        _passing_records(self.dir)
        self.assertIsNone(book_slips_api.refuse_if_withheld(
            self.dir, expected_head=HEAD, now=NOW))


class EmitExplicitBlockerTest(unittest.TestCase):
    def test_hard_blockers_emit_on_nonempty_clean_checklist(self):
        import emit_withheld
        with tempfile.TemporaryDirectory() as folder:
            run_dir = os.path.join(folder, DATE)
            os.makedirs(run_dir)
            items = [
                {"id": "book-live", "title": "Book live",
                 "blocking": True, "status": "PENDING",
                 "evidence": "no booking file yet"},
                {"id": "slip-validate", "title": "Validate",
                 "blocking": True, "status": "PASS",
                 "evidence": "validator exit 0"}]
            slips_body = json.dumps({"slips": [
                {"name": "3 odds",
                 "legs": [{"eventId": "sr:match:1"}]}]})
            write(run_dir, "verdicts.json", "[]")
            write(run_dir, "slips.json", slips_body)
            fingerprint = {
                "verdicts": {"file": "verdicts.json", "sha256":
                             hashlib.sha256(b"[]").hexdigest()},
                "slips": {"file": "slips.json", "sha256":
                          hashlib.sha256(
                              slips_body.encode()).hexdigest()}}
            write(run_dir, "checklist.json",
                  {"summary": {"PASS": 1, "FAIL": 0, "PENDING": 1},
                   "validator_exit": 0,
                   "board_fingerprint": fingerprint,
                   "items": items})
            write(run_dir, "hard_blockers.json", {"blockers": [
                {"id": "peter-gate-rulings-pending",
                 "title": "Peter gate rulings pending",
                 "evidence": "stale release gate superseded"}]})
            ledger = os.path.join(folder, "ledger.json")
            code = emit_withheld.cmd_emit(
                run_dir, DATE, "report.html", "fix underway",
                ledger_path=ledger)
            self.assertEqual(code, 0)
            with open(os.path.join(
                    run_dir, "withheld_%s.json" % DATE)) as fh:
                event = json.load(fh)
            ids = [c["id"] for c in event["failing_checks"]]
            self.assertIn("peter-gate-rulings-pending", ids)
            self.assertNotIn("book-live", ids)

    def _wrapper_folder(self, folder):
        run_dir = os.path.join(folder, DATE)
        os.makedirs(run_dir)
        write(run_dir, "checklist.json", "{not json")
        write(run_dir, "hard_blockers.json", {"blockers": [
            {"id": "exact-head-suite",
             "title": "Exact head suite green",
             "evidence": "suite record missing"}]})
        return run_dir

    def test_wrapper_fixed_status_reemits_and_preserves_history(self):
        import emit_withheld
        with tempfile.TemporaryDirectory() as folder:
            run_dir = self._wrapper_folder(folder)
            page = b"<html>old withheld page</html>"
            with open(os.path.join(run_dir, "withheld.html"),
                      "wb") as fh:
                fh.write(page)
            write(run_dir, "withheld_%s.json" % DATE, {
                "run_date": DATE, "status": "fixed",
                "fixed": False, "artifact": "report.html",
                "page_sha256": hashlib.sha256(page).hexdigest(),
                "generation_id": None,
                "generation_conflict": None,
                "failing_checks": [{
                    "id": "exact-head-suite",
                    "title": "Exact head suite green",
                    "rule": "blocking: this hard blocker withholds "
                            "the board; no booking or delivery "
                            "from it",
                    "blocking": True, "status": "FAIL",
                    "evidence": "suite record missing"}],
                "fix_attempts": [{"note": "earlier fix"}]})
            code = emit_withheld.cmd_emit(
                run_dir, DATE, "report.html", "fix underway",
                ledger_path=os.path.join(folder, "ledger.json"))
            self.assertEqual(code, 0)
            with open(os.path.join(
                    run_dir, "withheld_%s.json" % DATE)) as fh:
                event = json.load(fh)
            self.assertEqual(event["status"], "withheld")
            self.assertFalse(event["fixed"])
            self.assertEqual(event["fix_attempts"][0],
                             {"note": "earlier fix"})
            self.assertIn("re-issued",
                          event["fix_attempts"][-1]["note"])

    def test_wrapper_render_error_returns_one_without_raising(self):
        import emit_withheld
        with tempfile.TemporaryDirectory() as folder:
            run_dir = self._wrapper_folder(folder)
            original = emit_withheld.build_withheld_html

            def broken(**kwargs):
                raise OSError("render storage unavailable")

            emit_withheld.build_withheld_html = broken
            try:
                code = emit_withheld.cmd_emit(
                    run_dir, DATE, "report.html", "fix underway",
                    ledger_path=os.path.join(folder, "ledger.json"))
            finally:
                emit_withheld.build_withheld_html = original
            self.assertEqual(code, 1)


class ScoringRefusalTest(unittest.TestCase):
    def _folder(self, folder):
        run_dir = os.path.join(folder, DATE)
        os.makedirs(run_dir)
        write(run_dir, "manifest.json", {"run_date": DATE})
        write(run_dir, "verdicts.json", {"verdicts": []})
        return run_dir

    def test_scoring_refuses_withheld_board(self):
        import scoring_caller
        with tempfile.TemporaryDirectory() as folder:
            run_dir = self._folder(folder)
            write(run_dir, "codes.json",
                  {"date": DATE, "codes": {"3 odds": "ABC123"}})
            write(run_dir, "withheld_%s.json" % DATE,
                  {"run_date": DATE, "status": "withheld",
                   "fixed": False})
            with self.assertRaises(scoring_caller.ScoringFault):
                scoring_caller.run_scoring(
                    DATE, run_dir, runner=lambda argv: 0)

    def test_scoring_refuses_codeless_board(self):
        import scoring_caller
        with tempfile.TemporaryDirectory() as folder:
            run_dir = self._folder(folder)
            with self.assertRaises(scoring_caller.ScoringFault):
                scoring_caller.run_scoring(
                    DATE, run_dir, runner=lambda argv: 0)

    def test_scoring_allows_coded_board(self):
        import scoring_caller
        with tempfile.TemporaryDirectory() as folder:
            run_dir = self._folder(folder)
            write(run_dir, "codes.json",
                  {"date": DATE, "codes": {"3 odds": "ABC123"}})
            artifact = scoring_caller.run_scoring(
                DATE, run_dir, runner=lambda argv: 0)
            self.assertEqual(artifact["date"], DATE)


if __name__ == "__main__":
    unittest.main()


class ReviewBlockerTest(unittest.TestCase):
    """Second review blockers, 25 December 2026."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = os.path.join(self.tmp.name, DATE)
        os.makedirs(self.dir)
        write(self.dir, "report.html", "<html>board</html>")
        write(self.dir, "all_fixtures_%s.html" % DATE, "<html>x</html>")

    def tearDown(self):
        self.tmp.cleanup()

    def test_cancelled_and_unbooked_codes_do_not_prove_delivery(self):
        write(self.dir, "codes.json", {"date": DATE, "codes": {
            "3 odds": {"code": "ABC123", "status": "cancelled"},
            "Steady 5": {"status": "unbooked"}},
            "slips": [{"category": "Bold 10", "code": "XYZ789",
                       "status": "superseded"}]})
        self.assertIsNotNone(gates.delivered_board_block(self.dir, DATE))

    def test_stale_dated_codes_do_not_prove_delivery(self):
        write(self.dir, "codes.json",
              {"date": "2026-12-24", "codes": {"3 odds": "ABC123"}})
        self.assertIsNotNone(gates.delivered_board_block(self.dir, DATE))

    def test_bare_list_codes_prove_delivery(self):
        write(self.dir, "codes.json",
              [{"category": "3 odds", "code": "ABC123",
                "status": "booked"}])
        self.assertIsNone(gates.delivered_board_block(self.dir, DATE))

    def test_corrupt_main_codes_fall_through_to_early(self):
        write(self.dir, "codes.json", "{not json")
        write(self.dir, "early_codes.json",
              {"date": DATE, "slips": [
                  {"category": "Overnight", "code": "EARLY1",
                   "status": "booked"}]})
        self.assertIsNone(gates.delivered_board_block(self.dir, DATE))

    def test_morning_scoring_direct_refuses_withheld_board(self):
        import morning_scoring
        write(self.dir, "verdicts.json", {"verdicts": []})
        write(self.dir, "codes.json",
              {"date": DATE, "codes": {"3 odds": "ABC123"}})
        write(self.dir, "withheld_%s.json" % DATE,
              {"run_date": DATE, "status": "withheld", "fixed": False})
        code = morning_scoring.main(
            ["--date", DATE, "--run-dir", self.dir, "--no-fetch"])
        self.assertEqual(code, 2)
        self.assertFalse(os.path.exists(
            os.path.join(self.dir, "scores.json")))

    def test_emit_explicit_blockers_on_corrupt_checklist(self):
        import emit_withheld
        write(self.dir, "checklist.json", "{not json")
        write(self.dir, "hard_blockers.json", {"blockers": [
            {"id": "peter-gate-rulings-pending",
             "title": "Peter gate rulings pending",
             "evidence": "stale release gate superseded"}]})
        ledger = os.path.join(self.tmp.name, "ledger.json")
        code = emit_withheld.cmd_emit(
            self.dir, DATE, "report.html", "fix underway",
            ledger_path=ledger)
        self.assertEqual(code, 0)
        with open(os.path.join(
                self.dir, "withheld_%s.json" % DATE)) as fh:
            event = json.load(fh)
        ids = [c["id"] for c in event["failing_checks"]]
        self.assertEqual(ids, ["peter-gate-rulings-pending"])
        self.assertTrue(os.path.isfile(
            os.path.join(self.dir, "withheld.html")))
