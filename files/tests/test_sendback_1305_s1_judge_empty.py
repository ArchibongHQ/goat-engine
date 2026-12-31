"""Send-back 1305 S1: empty present_classes must fail closed everywhere.

Failing-first regressions against head e19c4eff. A hand edited
arbiter_record with no fixtures list and empty present_classes passes
the judge gate today. It must deny by named reason at enforcement,
promotion, release composition and the booking boundary, and mint zero
codes. Three distinct decided fixtures pass and two block.
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
if FILES not in sys.path:
    sys.path.insert(0, FILES)

import arbiter_judge as judge
import arbiter_producer as producer
import book_slips_api
import release_gate_composition as comp


def passing_census(**over):
    doc = {
        "schema": "arbiter-judge-present-class-census-v2",
        "records": 3, "routed": 3, "model_decided": 3,
        "distinct_decided_fixtures": 3,
        "minimum_three_met": True, "degraded": 0, "unknown": 0,
        "producer_fault": 0, "duplicate_event_rows": 0,
        "invalid_event_id_rows": 0,
        "present_classes": ["disagreement"],
        "absent_classes": [],
        "uncovered_present_classes": [],
        "uncovered_names": [],
        "gap_class": "audit_absence_only",
        "ruling_coverable": True,
        "non_audit_present_class_proof_met": True,
        "non_audit_coverage_vacuous": False,
        "audit_present": False, "audit_covered": False,
        "audit_proof_state": "absent",
    }
    doc.update(over)
    return doc


def empty_census(**over):
    doc = passing_census(
        records=0, routed=0, model_decided=0,
        distinct_decided_fixtures=0, minimum_three_met=False,
        present_classes=[], gap_class="no_present_classes",
        ruling_coverable=False,
        non_audit_present_class_proof_met=False)
    doc.update(over)
    return doc


def production_checker():
    row = judge.ADAPTER_REGISTRY["gemini_testing"]
    class Checker(object):
        production_authority = True
        booking_allowed = True
        proof_spin_only = False
        gate_scope = judge.PRODUCTION_SCOPE
        judge_route = "gemini_testing"
        judge_provider = "gemini_testing"
        gate_fields = {
            "by": row["authority_fields"]["authorised_by"],
            "on": row["authority_fields"]["authorised_on"],
            "reference": row["authority_fields"]["approval_reference"],
        }
    return Checker()


def result_with(census, **over):
    res = {
        "booking_allowed": True, "withheld": False,
        "summary": {"producer_faults": 0,
                    "judge_present_class_census": census},
        "judge_contract": {"judge_present_class_census": census},
        "board_verification": {"ok": True, "booking_allowed": True,
                               "withheld": False, "failures": []},
    }
    res.update(over)
    return res


class EmptyPresentClassesDeniesTests(unittest.TestCase):
    REASON = "present_classes_empty_unrecomputed"

    def test_gate_denies_empty_present_without_fixture_records(self):
        decision = judge.judge_gate_decision(result_with(empty_census()))
        self.assertFalse(decision["ok"])
        self.assertIn(self.REASON, decision["reasons"])

    def test_enforcement_denies_and_forces_withheld(self):
        result = result_with(empty_census(), final_picks=[
            {"event_id": "sr:match:1"}])
        forced = judge.enforce_booking_authority(
            result, production_checker())
        self.assertTrue(forced)
        self.assertIs(result["booking_allowed"], False)
        self.assertIs(result["withheld"], True)
        self.assertIn(self.REASON, result["judge_gate"]["reasons"])

    def test_promotion_and_contract_deny_by_name(self):
        result = result_with(empty_census())
        self.assertFalse(producer.promotion_allowed(
            result, slips_built=True))
        contract = producer.promotion_contract(
            result, slips_built=True)
        self.assertIs(contract["canonical_promoted"], False)
        self.assertIn(self.REASON, contract["promotion_blocked_reasons"])

    def test_release_composition_denies_by_name(self):
        failures = []
        comp._check_arbiter(result_with(empty_census()), failures)
        self.assertTrue(any(self.REASON in f for f in failures), failures)

    def test_booking_boundary_denies_and_mints_zero_codes(self):
        with tempfile.TemporaryDirectory() as run:
            with open(os.path.join(run, "release_gate.json"), "w",
                      encoding="utf-8") as fh:
                json.dump({"passed": True, "withheld": False}, fh)
            record = result_with(empty_census(), final_picks=[
                {"event_id": "sr:match:1"}])
            with open(os.path.join(run, "arbiter_record.json"), "w",
                      encoding="utf-8") as fh:
                json.dump(record, fh)
            out = io.StringIO()
            with mock.patch.object(
                    book_slips_api.safety_gates,
                    "authoritative_withheld_block", return_value=None):
                with self.assertRaises(SystemExit) as caught:
                    with contextlib.redirect_stdout(out):
                        book_slips_api.refuse_if_withheld(
                            run, expected_head="abc123")
            self.assertEqual(caught.exception.code, 2)
            self.assertIn(self.REASON, out.getvalue())
            self.assertFalse(os.path.exists(
                os.path.join(run, "codes.json")))
            self.assertEqual(os.listdir(run).count("codes.json"), 0)


class BoundaryMinimumTests(unittest.TestCase):
    def test_three_distinct_decided_passes_every_boundary(self):
        result = result_with(passing_census())
        decision = judge.judge_gate_decision(result)
        self.assertTrue(decision["ok"], decision)
        forced = judge.enforce_booking_authority(
            result, production_checker())
        self.assertFalse(forced)
        self.assertIs(result["booking_allowed"], True)
        self.assertTrue(producer.promotion_allowed(
            result, slips_built=True))
        failures = []
        comp._check_arbiter(result, failures)
        self.assertEqual([f for f in failures if "judge gate" in f], [])

    def test_two_distinct_blocks_every_boundary(self):
        census = passing_census(
            model_decided=2, distinct_decided_fixtures=2,
            minimum_three_met=False,
            uncovered_names=["minimum_three_distinct_decided"],
            gap_class="wider_uncovered", ruling_coverable=False,
            non_audit_present_class_proof_met=False)
        result = result_with(census)
        decision = judge.judge_gate_decision(result)
        self.assertFalse(decision["ok"])
        self.assertIn("minimum_three_distinct_decided",
                      decision["reasons"])
        self.assertFalse(producer.promotion_allowed(
            result, slips_built=True))
        failures = []
        comp._check_arbiter(result, failures)
        self.assertTrue(any("minimum_three_distinct_decided" in f
                            for f in failures), failures)


if __name__ == "__main__":
    unittest.main()
