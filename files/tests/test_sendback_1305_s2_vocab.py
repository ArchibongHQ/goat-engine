"""Send-back 1305 S2: closed schema and gap_class vocabularies.

Failing-first regressions against head e19c4eff. Schema None and unknown
gap classes were accepted when proof fields were true. Unknown values must
deny by named reason and malformed census default deny without raising.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
if FILES not in sys.path:
    sys.path.insert(0, FILES)

import arbiter_judge as judge


def passing_census(**over):
    doc = {
        "schema": "arbiter-judge-present-class-census-v2",
        "records": 3, "routed": 3, "model_decided": 3,
        "distinct_decided_fixtures": 3, "minimum_three_met": True,
        "degraded": 0, "unknown": 0, "producer_fault": 0,
        "duplicate_event_rows": 0, "invalid_event_id_rows": 0,
        "present_classes": ["disagreement"],
        "uncovered_present_classes": [], "uncovered_names": [],
        "gap_class": "audit_absence_only", "ruling_coverable": True,
        "non_audit_present_class_proof_met": True,
    }
    doc.update(over)
    return doc


def result_with(census):
    return {
        "booking_allowed": True, "withheld": False,
        "summary": {"producer_faults": 0,
                    "judge_present_class_census": census},
        "judge_contract": {"judge_present_class_census": census},
    }


class ClosedVocabularyTests(unittest.TestCase):
    def test_schema_none_denies_by_name(self):
        decision = judge.judge_gate_decision(
            result_with(passing_census(schema=None)))
        self.assertFalse(decision["ok"])
        self.assertIn("judge_census_schema_unknown", decision["reasons"])

    def test_unknown_schema_denies_by_name(self):
        for bad in ("arbiter-judge-present-class-census-v1", "", "other"):
            decision = judge.judge_gate_decision(
                result_with(passing_census(schema=bad)))
            self.assertFalse(decision["ok"], bad)
            self.assertIn("judge_census_schema_unknown",
                          decision["reasons"], bad)

    def test_unknown_gap_class_denies_by_name_even_when_proof_true(self):
        for bad in ("made_up_gap", "anything", "wider"):
            decision = judge.judge_gate_decision(
                result_with(passing_census(gap_class=bad)))
            self.assertFalse(decision["ok"], bad)
            self.assertIn("judge_census_gap_class_unknown",
                          decision["reasons"], bad)

    def test_malformed_census_defaults_deny_without_raising(self):
        for bad in (None, "bad", 7, [], {}):
            decision = judge.judge_gate_decision(bad)
            self.assertFalse(decision["ok"], repr(bad))
            self.assertTrue(decision["reasons"], repr(bad))
        decision = judge.judge_gate_decision(
            result_with(passing_census(gap_class=7)))
        self.assertFalse(decision["ok"])
        self.assertIn("judge_census_malformed", decision["reasons"])

    def test_lawful_schema_and_gap_values_are_recognised(self):
        self.assertEqual(judge.CENSUS_SCHEMA,
                         "arbiter-judge-present-class-census-v2")
        self.assertEqual(set(judge.LAWFUL_GAP_CLASSES), {
            "none_audit_covered", "audit_absence_only",
            "no_present_classes", "wider_uncovered"})
        decision = judge.judge_gate_decision(
            result_with(passing_census()))
        self.assertTrue(decision["ok"], decision)
        decision = judge.judge_gate_decision(
            result_with(passing_census(
                gap_class="none_audit_covered", audit_present=True,
                audit_covered=True, audit_proof_state="present_covered")))
        self.assertTrue(decision["ok"], decision)
        decision = judge.judge_gate_decision(
            result_with(passing_census(
                gap_class="wider_uncovered", ruling_coverable=False,
                non_audit_present_class_proof_met=False)))
        self.assertFalse(decision["ok"])
        self.assertNotIn("judge_census_gap_class_unknown",
                         decision["reasons"])
        decision = judge.judge_gate_decision(
            result_with(passing_census(
                present_classes=[], distinct_decided_fixtures=0,
                model_decided=0, minimum_three_met=False,
                uncovered_names=[], gap_class="no_present_classes",
                ruling_coverable=False,
                non_audit_present_class_proof_met=False)))
        self.assertFalse(decision["ok"])
        self.assertNotIn("judge_census_gap_class_unknown",
                         decision["reasons"])


if __name__ == "__main__":
    unittest.main()
