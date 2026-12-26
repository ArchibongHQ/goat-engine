"""Tests for the launch proof evidence row ledger.

Purpose: prove the validator refuses loose evidence by name, so no
finding can read closed on blank, carried, synthetic, branch, or
cheap gate evidence. A complete synthetic ledger validates shape
only and closes zero rows.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from evidence_ledger import subset_open_count, validate_ledger, validate_row


def make_row(identity="PROD-001", wave=1, verdict="open", kind="frozen_generation"):
    """Build one complete row; tests mutate single fields from here."""
    return {
        "identity": identity, "wave": wave, "landed_head": "abc123",
        "landed_tree": "def456", "live_surface": "board",
        "artefact_path": "proof/board.json", "artefact_hash": "sha256:x",
        "generation_identity": "gen-1", "proof_time_wat": "2026-12-26 23:00 WAT",
        "producer": "lane-a", "evaluator": "lane-b", "method": "recount",
        "expiry": "2027-01-23", "verdict": verdict, "evidence_kind": kind,
    }


class EvidenceLedgerTests(unittest.TestCase):
    """Refusal behaviour for single rows and whole ledgers."""

    def test_complete_open_row_validates_shape(self):
        self.assertEqual(validate_row(make_row(), "gen-1"), [])

    def test_blank_field_refused_by_name(self):
        row = make_row()
        row["artefact_hash"] = " "
        self.assertIn("PROD-001:blank_artefact_hash", validate_row(row))

    def test_synthetic_closed_refused(self):
        row = make_row(verdict="closed", kind="synthetic")
        self.assertIn("PROD-001:non_closing_evidence_kind_synthetic", validate_row(row))

    def test_branch_and_carried_closed_refused(self):
        for kind in ("branch", "carried", "cheap_gate", "blank"):
            row = make_row(verdict="closed", kind=kind)
            self.assertTrue(any("non_closing" in r for r in validate_row(row)), kind)

    def test_producer_equals_evaluator_refused(self):
        row = make_row()
        row["evaluator"] = row["producer"]
        self.assertIn("PROD-001:producer_equals_evaluator", validate_row(row))

    def test_percentage_without_counts_refused(self):
        row = make_row()
        row["percentage"] = 90
        self.assertIn("PROD-001:percentage_without_counts", validate_row(row))
        row["numerator"] = 9
        row["denominator"] = 10
        self.assertEqual(validate_row(row), [])

    def test_generation_mismatch_refused(self):
        self.assertIn("PROD-001:generation_mismatch", validate_row(make_row(), "gen-2"))

    def test_waiver_needs_exact_words_naming_identity(self):
        row = make_row(verdict="waived")
        self.assertTrue(any("waiver_without" in r for r in validate_row(row)))
        row["waiver_exact_words"] = "I waive PROD-001 for the spin."
        row["waiver_reason"] = "named reason"
        row["waiver_compensating_control"] = "none"
        self.assertEqual(validate_row(row), [])

    def test_missing_duplicate_unexpected_fail_whole(self):
        rows = [make_row("A-1"), make_row("A-1"), make_row("B-2")]
        refusals = validate_ledger(rows, ["A-1", "C-3"])
        self.assertIn("A-1:duplicate_row", refusals)
        self.assertIn("C-3:missing_row", refusals)
        self.assertIn("B-2:unexpected_row", refusals)

    def test_full_register_wave_arithmetic(self):
        rows, expected = [], []
        plan = [(1, 10), (2, 30), (3, 25), (0, 68)]
        number = 0
        for wave, size in plan:
            for _ in range(size):
                number += 1
                identity = f"F-{number:03d}"
                expected.append(identity)
                rows.append(make_row(identity, wave))
        self.assertEqual(validate_ledger(rows, expected, "gen-1"), [])
        self.assertEqual(subset_open_count(rows), 65)
        rows[0]["wave"] = 2
        self.assertTrue(any(r.startswith("wave1:count_9") for r in validate_ledger(rows, expected)))


if __name__ == "__main__":
    unittest.main()
