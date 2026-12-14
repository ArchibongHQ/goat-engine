#!/usr/bin/env python3
"""Status-keyed withheld readers: safety gate G3 + Telegram answers.

Regression: resolving a WITHHELD event flips status to "fixed" and
retains the file as append-only history, but the readers keyed on file
existence, so a resolved event still refused re-book and still
reported the board as withheld. Readers now key on
safety_gates.withheld_event_state: fixed/resolved clears, withheld
blocks, corrupt/unknown status fails closed, absent is non-blocking
(the checklist gate behind it still fails closed).

Fake files in temp dirs only; nothing live.
"""

import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

import safety_gates as gates  # noqa: E402
import telegram_agent as ta  # noqa: E402

DATE = "2026-12-14"


class WithheldReadersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def write_event(self, obj=None, raw=None, date=DATE):
        path = os.path.join(self.dir, "withheld_%s.json" % date)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(raw if raw is not None else json.dumps(obj))
        return path

    def write_checklist(self, book_live="PASS", book_verify="PASS"):
        doc = {"summary": {"PASS": 2, "FAIL": 0, "WARN": 0},
               "items": [{"id": "book-live", "status": book_live},
                         {"id": "book-verify", "status": book_verify},
                         {"id": "rep-deliver", "status": "PASS"}]}
        with open(os.path.join(self.dir, "checklist.json"), "w") as fh:
            json.dump(doc, fh)

    def state(self, date=DATE):
        return gates.withheld_event_state(self.dir, date)

    # --- cleared: fixed / resolved must not block, file retained ---
    def test_fixed_clears(self):
        self.write_event({"run_date": DATE, "status": "fixed",
                          "fixed": True,
                          "fixed_at_utc": "2026-12-14T09:00:00+00:00",
                          "superseded_by": "delivered board"})
        ws = self.state()
        self.assertEqual((ws.state, ws.blocking), ("cleared", False))

    def test_resolved_clears(self):
        self.write_event({"run_date": DATE, "status": "resolved",
                          "fixed": True})
        ws = self.state()
        self.assertEqual((ws.state, ws.blocking), ("cleared", False))

    def test_resolved_without_fixed_flag_clears(self):
        self.write_event({"run_date": DATE, "status": "resolved"})
        self.assertFalse(self.state().blocking)

    def test_status_case_and_space_normalised(self):
        self.write_event({"run_date": DATE, "status": " Fixed ",
                          "fixed": True})
        self.assertEqual(self.state().state, "cleared")

    def test_cleared_file_is_retained_not_deleted(self):
        path = self.write_event({"run_date": DATE, "status": "fixed",
                                 "fixed": True})
        self.state()
        self.assertTrue(os.path.exists(path))

    # --- withheld blocks ---
    def test_withheld_blocks(self):
        self.write_event({"run_date": DATE, "status": "withheld",
                          "fixed": False})
        ws = self.state()
        self.assertEqual((ws.state, ws.blocking), ("withheld", True))

    def test_withheld_without_fixed_flag_blocks(self):
        self.write_event({"run_date": DATE, "status": "withheld"})
        self.assertTrue(self.state().blocking)

    # --- absent: non-blocking; checklist gate stays fail-closed ---
    def test_absent_file_not_blocking(self):
        ws = self.state()
        self.assertEqual((ws.state, ws.blocking), ("absent", False))

    def test_absent_still_fails_closed_via_checklist(self):
        ok, detail = gates.check_verifier_verdict(self.dir, DATE)
        self.assertFalse(ok)
        self.assertIn("checklist.json missing", detail)

    # --- corrupt / missing status / inconsistent: fail-closed ---
    def test_corrupt_json_blocks(self):
        self.write_event(raw="{not json")
        ws = self.state()
        self.assertEqual((ws.state, ws.blocking), ("unverifiable", True))

    def test_empty_file_blocks(self):
        self.write_event(raw="")
        self.assertTrue(self.state().blocking)

    def test_non_object_json_blocks(self):
        for raw in ('["withheld"]', '"fixed"', "null", "42"):
            self.write_event(raw=raw)
            self.assertEqual(self.state().state, "unverifiable", raw)
            self.assertTrue(self.state().blocking, raw)

    def test_missing_status_blocks(self):
        self.write_event({"run_date": DATE, "fixed": True})
        ws = self.state()
        self.assertEqual((ws.state, ws.blocking), ("unverifiable", True))

    def test_null_and_numeric_status_block(self):
        for status in (None, 0, True, ""):
            self.write_event({"run_date": DATE, "status": status,
                              "fixed": True})
            self.assertTrue(self.state().blocking, repr(status))

    def test_unknown_status_blocks(self):
        self.write_event({"run_date": DATE, "status": "pending",
                          "fixed": True})
        self.assertTrue(self.state().blocking)

    def test_fixed_status_with_fixed_false_blocks(self):
        self.write_event({"run_date": DATE, "status": "fixed",
                          "fixed": False})
        self.assertEqual(self.state().state, "unverifiable")
        self.assertTrue(self.state().blocking)

    def test_withheld_status_with_fixed_true_blocks(self):
        self.write_event({"run_date": DATE, "status": "withheld",
                          "fixed": True})
        self.assertEqual(self.state().state, "unverifiable")
        self.assertTrue(self.state().blocking)

    def test_run_date_mismatch_blocks(self):
        self.write_event({"run_date": "2026-12-13", "status": "fixed",
                          "fixed": True})
        self.assertTrue(self.state().blocking)

    def test_directory_instead_of_file_blocks(self):
        os.mkdir(os.path.join(self.dir, "withheld_%s.json" % DATE))
        ws = self.state()
        self.assertEqual((ws.state, ws.blocking), ("unverifiable", True))

    def test_other_dates_file_ignored(self):
        self.write_event({"run_date": "2026-12-13",
                          "status": "withheld", "fixed": False},
                         date="2026-12-13")
        self.assertEqual(self.state().state, "absent")

    # --- real callers: the actual bug being fixed ---
    def test_gate_fixed_event_no_longer_refuses(self):
        self.write_checklist()
        self.write_event({"run_date": DATE, "status": "fixed",
                          "fixed": True})
        ok, detail = gates.check_verifier_verdict(self.dir, DATE)
        self.assertTrue(ok, detail)

    def test_gate_withheld_and_corrupt_refuse(self):
        self.write_checklist()
        self.write_event({"run_date": DATE, "status": "withheld",
                          "fixed": False})
        ok, detail = gates.check_verifier_verdict(self.dir, DATE)
        self.assertFalse(ok)
        self.assertIn("WITHHELD", detail)
        self.write_event(raw="garbage")
        self.assertFalse(gates.check_verifier_verdict(self.dir, DATE)[0])

    def test_gate_cleared_still_needs_checklist_pass(self):
        self.write_checklist(book_live="FAIL")
        self.write_event({"run_date": DATE, "status": "resolved",
                          "fixed": True})
        self.assertFalse(gates.check_verifier_verdict(self.dir, DATE)[0])

    def test_status_note_wording_by_state(self):
        self.write_checklist()
        self.assertNotIn("WITHHELD", ta.answer_status(self.dir, DATE))
        self.write_event({"run_date": DATE, "status": "fixed",
                          "fixed": True})
        self.assertIn("was resolved", ta.answer_status(self.dir, DATE))
        self.write_event({"run_date": DATE, "status": "withheld",
                          "fixed": False})
        self.assertIn("is open", ta.answer_status(self.dir, DATE))
        self.write_event(raw="garbage")
        self.assertIn("cannot be verified",
                      ta.answer_status(self.dir, DATE))

    def test_answer_withheld_cleared_reports_history(self):
        self.write_event({
            "run_date": DATE, "status": "fixed", "fixed": True,
            "fixed_at_utc": "2026-12-14T09:00:00+00:00",
            "superseded_by": "delivered board",
            "failing_checks": [{"id": "an-dnb"}]})
        out = ta.answer_withheld(self.dir, DATE)
        self.assertIn("was resolved", out)
        self.assertIn("superseded by delivered board", out)
        self.assertIn("an-dnb", out)
        self.assertNotIn("board was WITHHELD.", out)

    def test_answer_withheld_open_and_unverifiable(self):
        self.write_event({"run_date": DATE, "status": "withheld",
                          "fixed": False,
                          "failing_checks": ["an-dnb"]})
        out = ta.answer_withheld(self.dir, DATE)
        self.assertIn("board was WITHHELD", out)
        self.assertIn("an-dnb", out)
        # Status-less legacy record: unverifiable, still names checks.
        self.write_event({"failing_checks": ["an-dnb", "an-rule21"]})
        out = ta.answer_withheld(self.dir, DATE)
        self.assertIn("WITHHELD", out)
        self.assertIn("cannot be verified", out)
        self.assertIn("an-dnb", out)

    def test_answer_withheld_absent_unchanged(self):
        self.write_checklist()
        self.assertIn("was not withheld",
                      ta.answer_withheld(self.dir, DATE))


if __name__ == "__main__":
    unittest.main(verbosity=2)
