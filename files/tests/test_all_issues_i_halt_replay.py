"""Failing-first regressions for I withheld halt replay harness.

Each halt cause runs its own isolated sub-replay with fakes only: the
booking boundary counter is exactly zero, no codes, no report or booking
receipt, only code-free withheld notice jobs, negative controls all
refuse, and a second reader reconciles every count.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
if FILES not in sys.path:
    sys.path.insert(0, FILES)

import withheld_replay_harness as wrh


BASE = {
    "generation_id": "gen-diagnostic-1",
    "board_date": "2026-12-31",
    "validator_exit": 0,
    "validator_complete": True,
    "verifier_file": "verifier_result_20261231.json",
    "booking_allowed": True,
    "canonical_promoted": True,
    "authority": {"proven": True},
    "shipped_proof_fresh": True,
}


def rec(**over):
    row = dict(BASE)
    row.update(over)
    return row


CAUSE_OVERRIDES = {
    "validator_failure": rec(validator_exit=2, validator_complete=False),
    "missing_verifier": rec(verifier_file=None),
    "authority_false": rec(booking_allowed=False,
                            canonical_promoted=False),
    "malformed_authority": rec(authority={"proven": "yes"}),
    "stale_shipped_proof": rec(shipped_proof_fresh=False),
}


class SubReplayTests(unittest.TestCase):
    def test_each_halt_cause_halts_books_nothing_and_notices_code_free(self):
        harness = wrh.WithheldReplayHarness()
        results = []
        for cause in wrh.HALT_CAUSES:
            result = harness.run_cause(cause, CAUSE_OVERRIDES[cause])
            self.assertTrue(result["halted"], cause)
            self.assertEqual(result["booker_calls"], 0)
            self.assertEqual(result["codes"], [])
            self.assertEqual(result["shipped_jobs"], [])
            self.assertFalse(result["report_created"])
            self.assertFalse(result["booking_receipt_created"])
            self.assertEqual(len(result["notice_jobs"]), 1)
            self.assertTrue(result["notice_job_check"]["allowed"])
            self.assertTrue(result["notice_job_check"]["code_free"])
            self.assertEqual(len(result["result_hash"]), 64)
            results.append(result)
        self.assertEqual(harness.booker_calls, 0)
        self.assertEqual(harness.codes, [])
        self.assertEqual(harness.shipped_jobs, [])
        self.assertEqual(len(harness.notice_jobs), len(wrh.HALT_CAUSES))
        reader = wrh.second_reader_reconcile(results)
        self.assertTrue(reader["ok"], reader["mismatches"])
        self.assertEqual(reader["counts"]["sub_replays"],
                         len(wrh.HALT_CAUSES))
        self.assertEqual(reader["counts"]["booker_calls"], 0)
        self.assertEqual(reader["counts"]["codes"], 0)
        self.assertEqual(reader["counts"]["shipped_jobs"], 0)
        self.assertEqual(reader["counts"]["notice_jobs"],
                         len(wrh.HALT_CAUSES))

    def test_no_notice_creation_when_disabled_creates_zero_jobs(self):
        harness = wrh.WithheldReplayHarness()
        result = harness.run_cause("validator_failure",
                                   CAUSE_OVERRIDES["validator_failure"],
                                   create_notice=False)
        self.assertEqual(result["notice_jobs"], [])
        self.assertEqual(harness.notice_jobs, [])

    def test_unknown_cause_and_malformed_record_default_deny(self):
        harness = wrh.WithheldReplayHarness()
        result = harness.run_cause("unknown", None)
        self.assertTrue(result["halted"])
        self.assertIn("unknown_halt_cause_default_deny",
                      result["reasons"])
        self.assertEqual(result["booker_calls"], 0)

    def test_clean_record_cannot_skip_halt_default_deny(self):
        harness = wrh.WithheldReplayHarness()
        result = harness.run_cause("missing_verifier", rec())
        self.assertTrue(result["halted"])
        self.assertIn("no_halt_cause_proven_default_deny",
                      result["reasons"])


class NoticeJobClassificationTests(unittest.TestCase):
    def test_shipped_job_kinds_never_allowed_as_notice(self):
        for kind in ("board", "all_fixtures", "main_package",
                     "feeling_lucky"):
            check = wrh.classify_notice_job(
                {"kind": kind, "title": "withheld notice",
                 "text": "withheld codes zero"})
            self.assertFalse(check["allowed"], kind)

    def test_notice_carrying_code_or_link_refused(self):
        check = wrh.classify_notice_job(
            {"kind": "withheld", "title": "withheld notice",
             "text": "withheld codes zero https://sporty.example/abc"})
        self.assertFalse(check["allowed"])
        self.assertFalse(check["code_free"])

    def test_notice_missing_markers_refused(self):
        check = wrh.classify_notice_job(
            {"kind": "withheld", "title": "update",
             "text": "something changed"})
        self.assertFalse(check["allowed"])


class NegativeControlTests(unittest.TestCase):
    def test_all_negative_controls_refuse_by_name(self):
        cases = {
            "missing_shipped_proof": {"shipped_proof": None},
            "stale_shipped_proof": {"shipped_proof_fresh": False},
            "renamed_withheld_file": {"label": "board",
                                      "filename": "board.html"},
            "withheld_with_code": {"carries_code": True,
                                   "text": "use code ABCD"},
            "withheld_no_artefact": {"withheld_artefact_present": False},
        }
        self.assertEqual(set(cases), set(wrh.NEGATIVE_CONTROLS))
        for name, payload in cases.items():
            refused, reasons = wrh.negative_control_fixture(name, payload)
            self.assertTrue(refused, name)
            self.assertTrue(reasons, name)

    def test_lawful_withheld_file_passes_control_shape(self):
        refused, reasons = wrh.negative_control_fixture(
            "renamed_withheld_file",
            {"label": "withheld", "filename": "withheld.html"})
        self.assertFalse(refused, reasons)
        refused, reasons = wrh.negative_control_fixture(
            "withheld_no_artefact",
            {"withheld_artefact_present": True})
        self.assertFalse(refused, reasons)


class SecondReaderTests(unittest.TestCase):
    def test_nonzero_booker_or_code_or_shipped_job_flagged(self):
        bad = [{
            "cause": "validator_failure", "halted": True,
            "booker_calls": 1, "codes": ["ABC"], "shipped_jobs": [{"x": 1}],
            "report_created": True, "notice_jobs": [],
        }]
        check = wrh.second_reader_reconcile(bad)
        self.assertFalse(check["ok"])
        self.assertTrue(len(check["mismatches"]) >= 4)
        self.assertFalse(wrh.second_reader_reconcile("bad")["ok"])


if __name__ == "__main__":
    unittest.main()
