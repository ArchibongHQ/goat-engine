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
        "identity": identity, "wave": wave, "landed_head": "a" * 40,
        "landed_tree": "b" * 40, "live_surface": "board",
        "artefact_path": "proof/board.json",
        "artefact_hash": "sha256:" + "c" * 64,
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


    def test_invented_evidence_kind_refused_by_name(self):
        row = make_row(verdict="closed", kind="hearsay")
        self.assertIn("PROD-001:unknown_evidence_kind_hearsay",
                      validate_row(row))
        row = make_row(verdict="open", kind="hearsay")
        self.assertIn("PROD-001:unknown_evidence_kind_hearsay",
                      validate_row(row))
        self.assertEqual(validate_row(make_row(verdict="closed")), [])

    def test_percentage_zero_denominator_and_boolean_counts_refused(self):
        for numerator, denominator in ((True, 10), (9, False)):
            row = make_row()
            row.update(percentage=90, numerator=numerator,
                       denominator=denominator)
            self.assertIn("PROD-001:percentage_count_not_number",
                          validate_row(row), (numerator, denominator))
        for numerator, denominator in ((9, 0), (0, 0)):
            row = make_row()
            row.update(percentage=0, numerator=numerator,
                       denominator=denominator)
            self.assertIn("PROD-001:percentage_denominator_not_positive",
                          validate_row(row), (numerator, denominator))

    def test_producer_evaluator_case_and_space_variants_refused(self):
        for evaluator in ("LANE-A", " lane-a ", "lane - a"):
            row = make_row()
            row["producer"] = "lane-a"
            row["evaluator"] = evaluator
            self.assertIn("PROD-001:producer_equals_evaluator",
                          validate_row(row), evaluator)

    def test_unparsed_proof_time_and_expiry_refused(self):
        for field, value in (
                ("proof_time_wat", "yesterday"),
                ("proof_time_wat", "2026-13-40 25:00 WAT"),
                ("expiry", "next week"),
                ("expiry", "2027-02-30")):
            row = make_row()
            row[field] = value
            refusals = validate_row(row)
            expected = ("PROD-001:proof_time_unparsed" if field == "proof_time_wat"
                        else "PROD-001:expiry_unparsed")
            self.assertIn(expected, refusals, value)
        row = make_row()
        row["proof_time_wat"] = "2026-12-26T23:00:00+01:00"
        self.assertEqual(validate_row(row), [])

    def test_head_and_hash_formats_checked(self):
        checks = (
            ("landed_head", "abc123", "PROD-001:landed_head_bad_format"),
            ("landed_head", "a" * 39, "PROD-001:landed_head_bad_format"),
            ("landed_tree", "B" * 40, "PROD-001:landed_tree_bad_format"),
            ("artefact_hash", "sha256:x", "PROD-001:artefact_hash_bad_format"),
            ("artefact_hash", "sha256:" + "c" * 63,
             "PROD-001:artefact_hash_bad_format"),
        )
        for field, value, expected in checks:
            row = make_row()
            row[field] = value
            self.assertIn(expected, validate_row(row), (field, value))

    def test_boolean_wave_refused(self):
        for wave in (True, False, 4, "1", 1.0):
            row = make_row(wave=wave)
            self.assertIn("PROD-001:wave_not_0_1_2_or_3",
                          validate_row(row), wave)

    def test_waiver_identity_must_be_standalone_token(self):
        row = make_row(identity="A-1", verdict="waived")
        row["waiver_exact_words"] = "I waive XA-10 for the spin."
        row["waiver_reason"] = "named reason"
        row["waiver_compensating_control"] = "none"
        self.assertIn("A-1:waiver_without_exact_words_naming_identity",
                      validate_row(row))
        row["waiver_exact_words"] = "I waive A-1 for the spin."
        self.assertEqual(validate_row(row), [])

    def test_expired_closed_row_refused_by_name(self):
        row = make_row(verdict="closed")
        row["expiry"] = "2026-12-27"
        self.assertIn("PROD-001:evidence_expired",
                      validate_row(row, now="2026-12-28 03:00 WAT"))
        self.assertEqual(
            validate_row(row, now="2026-12-27 23:59 WAT"), [])

    def test_expired_waived_row_refused_and_counts_open(self):
        row = make_row(verdict="waived")
        row["waiver_exact_words"] = "I waive PROD-001 for the spin."
        row["waiver_reason"] = "named reason"
        row["waiver_compensating_control"] = "none"
        row["expiry"] = "2026-12-27 12:00 WAT"
        self.assertIn("PROD-001:evidence_expired",
                      validate_row(row, now="2026-12-27 12:01 WAT"))
        self.assertEqual(
            subset_open_count([row], now="2026-12-27 12:01 WAT"), 1)
        self.assertEqual(
            subset_open_count([row], now="2026-12-27 11:59 WAT"), 0)

    def test_expired_closed_row_counts_open_again(self):
        row = make_row(verdict="closed")
        row["expiry"] = "2026-12-27"
        self.assertEqual(
            subset_open_count([row], now="2026-12-28 03:00 WAT"), 1)
        self.assertEqual(
            subset_open_count([row], now="2026-12-27 03:00 WAT"), 0)

    def test_expiry_before_proof_time_refused(self):
        row = make_row(verdict="closed")
        row["proof_time_wat"] = "2026-12-26 23:00 WAT"
        row["expiry"] = "2026-12-26 22:00 WAT"
        self.assertIn("PROD-001:expiry_before_proof_time",
                      validate_row(row, now="2026-12-26 21:00 WAT"))

    def test_percentage_out_of_bounds_refused(self):
        for percentage in (float("inf"), float("-inf"), float("nan"),
                           100.1, 101, -0.1, -1):
            row = make_row()
            row.update(percentage=percentage, numerator=9, denominator=10)
            self.assertIn("PROD-001:percentage_out_of_bounds",
                          validate_row(row), percentage)

    def test_percentage_not_a_number_refused(self):
        for percentage in (True, False, "90", None, [90]):
            row = make_row()
            row.update(percentage=percentage, numerator=9, denominator=10)
            self.assertIn("PROD-001:percentage_not_number",
                          validate_row(row), percentage)

    def test_percentage_boundary_values_pass(self):
        for percentage, numerator in ((0, 0), (100, 10), (90, 9),
                                      (90.0, 9)):
            row = make_row()
            row.update(percentage=percentage, numerator=numerator,
                       denominator=10)
            self.assertEqual(validate_row(row), [], percentage)

    def test_infinite_counts_refused(self):
        for numerator, denominator in ((float("inf"), 10),
                                       (9, float("inf")),
                                       (float("nan"), 10)):
            row = make_row()
            row.update(percentage=90, numerator=numerator,
                       denominator=denominator)
            self.assertIn("PROD-001:percentage_count_not_number",
                          validate_row(row), (numerator, denominator))

    def test_numerator_above_denominator_refused(self):
        row = make_row()
        row.update(percentage=100, numerator=11, denominator=10)
        self.assertIn("PROD-001:percentage_numerator_above_denominator",
                      validate_row(row))

    def test_unparsed_reference_time_fails_closed(self):
        row = make_row(verdict="closed")
        self.assertIn("PROD-001:reference_time_unparsed",
                      validate_row(row, now="whenever"))

    def test_percentage_must_match_its_counts(self):
        for percentage, numerator, denominator in (
                (100, 9, 10), (0, 9, 10), (50, 9, 10), (99, 62, 65)):
            row = make_row()
            row.update(percentage=percentage, numerator=numerator,
                       denominator=denominator)
            self.assertIn("PROD-001:percentage_mismatch_counts",
                          validate_row(row),
                          (percentage, numerator, denominator))
        for percentage, numerator, denominator in (
                (33, 1, 3), (95, 62, 65), (95.4, 62, 65)):
            row = make_row()
            row.update(percentage=percentage, numerator=numerator,
                       denominator=denominator)
            self.assertEqual(validate_row(row), [],
                             (percentage, numerator, denominator))

    def test_fractional_counts_refused(self):
        for numerator, denominator in ((9.5, 10), (9, 10.5)):
            row = make_row()
            row.update(percentage=90, numerator=numerator,
                       denominator=denominator)
            self.assertIn("PROD-001:percentage_count_not_whole",
                          validate_row(row), (numerator, denominator))

    def test_future_proof_time_refused_for_closed_and_waived(self):
        row = make_row(verdict="closed")
        row["proof_time_wat"] = "2026-12-28 03:00 WAT"
        self.assertIn(
            "PROD-001:proof_time_in_future",
            validate_row(row, now="2026-12-27 03:00 WAT"))
        row = make_row(verdict="waived")
        row["proof_time_wat"] = "2026-12-28 03:00 WAT"
        row["waiver_exact_words"] = "I waive PROD-001 for the spin."
        row["waiver_reason"] = "named reason"
        row["waiver_compensating_control"] = "none"
        self.assertIn(
            "PROD-001:proof_time_in_future",
            validate_row(row, now="2026-12-27 03:00 WAT"))

    def test_open_count_checks_generation_and_invalid_rows(self):
        row = make_row(verdict="closed")
        self.assertEqual(subset_open_count([row], "gen-2"), 1)
        self.assertEqual(subset_open_count([row], "gen-1"), 0)
        row = make_row(verdict="closed", wave=4)
        self.assertEqual(subset_open_count([row]), 1)
        self.assertEqual(subset_open_count(["not-a-row"]), 1)
        row = make_row(verdict="closed", wave=0)
        self.assertEqual(subset_open_count([row]), 0)

    def test_non_text_fields_refused_not_crash(self):
        row = make_row()
        row["verdict"] = ["closed"]
        self.assertIn("PROD-001:verdict_not_text", validate_row(row))
        row = make_row()
        row["evidence_kind"] = ["frozen_generation"]
        self.assertIn("PROD-001:evidence_kind_not_text",
                      validate_row(row))
        row = make_row()
        row["identity"] = 123
        self.assertIn("123:identity_not_text", validate_row(row))
        row = make_row()
        row["producer"] = 123
        self.assertIn("PROD-001:producer_not_text", validate_row(row))


if __name__ == "__main__":
    unittest.main()
