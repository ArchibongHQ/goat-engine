"""Held judge census consumer tests, lane 1131.

Synthetic census records only. No model call, credential, purchase,
board, booking, or delivery. A census stamp is shape, not proof that
a model ran.
"""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_producer as producer

CONFLICT = "conflicting_or_unverifiable_evidence"
PRESENT = ["disagreement", "low_margin", "no_bet_vs_pick",
           CONFLICT, "odds_anomaly"]


def frozen_census():
    classes = {
        "disagreement": {"present": 19, "decided": 0,
                         "decided_event_ids": [], "uncovered": True},
        "low_margin": {"present": 8, "decided": 0,
                       "decided_event_ids": [], "uncovered": True},
        "no_bet_vs_pick": {"present": 10, "decided": 0,
                           "decided_event_ids": [], "uncovered": True},
        CONFLICT: {"present": 29, "decided": 0,
                   "decided_event_ids": [], "uncovered": True},
        "odds_anomaly": {"present": 1, "decided": 0,
                         "decided_event_ids": [], "uncovered": True},
        "agreement_audit_sample": {
            "present": 0, "decided": 0,
            "decided_event_ids": [], "uncovered": False},
    }
    return {
        "schema": "arbiter-judge-present-class-census-v2",
        "records": 62, "routed": 29, "model_decided": 0,
        "degraded": 29, "unknown": 0, "producer_fault": 0,
        "audit_due": 0, "audit_denominator": 0, "audit_rate": None,
        "classes": classes, "present_classes": list(PRESENT),
        "absent_classes": ["agreement_audit_sample"],
        "uncovered_present_classes": list(PRESENT),
        "uncovered_names": list(PRESENT) + [
            "minimum_three_distinct_decided"],
        "distinct_decided_fixtures": 0, "minimum_three_met": False,
        "non_audit_present_class_proof_met": False,
        "audit_present": False, "audit_covered": False,
        "audit_proof_state": "absent", "gap_class": "wider_uncovered",
        "ruling_coverable": False,
        "degraded_wording": (
            "Degraded deterministic fallback is not judge approval."),
        "stamp_shape_only": True,
    }


def result_with(census):
    return {
        "summary": {
            "model_fact_checks_ran": 0,
            "deterministic_fallbacks": census.get("degraded", 0),
            "judge_fallback_causes": {"unavailable": 29},
            "judge_present_class_census": census},
        "judge_contract": {"checker_injected": False}}


class HeldJudgeCensusConsumerTests(unittest.TestCase):
    def test_frozen_shape_prints_degraded_and_uncovered(self):
        held = producer.held_judge_census_consumer(
            result_with(frozen_census()))
        self.assertEqual(held["routed"], 29)
        self.assertEqual(held["model_decided"], 0)
        self.assertEqual(held["degraded"], 29)
        self.assertEqual(held["unknown"], 0)
        self.assertEqual(held["audit_due"], 0)
        self.assertEqual(held["uncovered_present_classes"], PRESENT)
        self.assertFalse(held["non_audit_present_class_proof_met"])
        self.assertFalse(held["judge_approval"])
        self.assertFalse(held["degraded_is_judge_approval"])
        self.assertEqual(held["coverage_claim"], "unproven")
        self.assertIn("not judge approval", held["judge_line"])
        self.assertIn("unknown 0", held["judge_line"])
        self.assertIn("odds_anomaly", held["judge_line"])

    def test_unknown_above_zero_refuses_by_name(self):
        census = frozen_census()
        census["unknown"] = 1
        with self.assertRaises(ValueError) as caught:
            producer.held_judge_census_consumer(result_with(census))
        self.assertIn("unknown_rows_present", str(caught.exception))
        with self.assertRaises(ValueError):
            producer.held_envelope(result_with(census))

    def test_stated_uncovered_must_recompute(self):
        census = frozen_census()
        census["uncovered_present_classes"] = []
        with self.assertRaises(ValueError) as caught:
            producer.held_judge_census_consumer(result_with(census))
        self.assertIn("uncovered_present_classes",
                      str(caught.exception))

    def test_proof_claim_must_recompute(self):
        census = frozen_census()
        census["non_audit_present_class_proof_met"] = True
        with self.assertRaises(ValueError) as caught:
            producer.held_judge_census_consumer(result_with(census))
        self.assertIn("non_audit_present_class_proof_met",
                      str(caught.exception))

    def test_audit_absence_stays_separate_from_non_audit_proof(self):
        census = frozen_census()
        for name in PRESENT:
            census["classes"][name].update(
                decided=1, decided_event_ids=["sr:a"],
                uncovered=False)
        census.update(
            model_decided=3, degraded=0, uncovered_present_classes=[],
            uncovered_names=[], distinct_decided_fixtures=3,
            minimum_three_met=True,
            non_audit_present_class_proof_met=True,
            gap_class="audit_absence_only", ruling_coverable=True)
        held = producer.held_judge_census_consumer(result_with(census))
        self.assertTrue(held["non_audit_present_class_proof_met"])
        self.assertEqual(held["coverage_claim"],
                         "non_audit_present_classes_only")
        self.assertEqual(held["audit_proof_state"], "absent")
        self.assertFalse(held["audit_ruling_recorded"])
        self.assertIn("audit absent", held["judge_line"])

    def test_absent_census_claims_no_coverage(self):
        result = {"summary": {"model_fact_checks_ran": 0,
                              "deterministic_fallbacks": 2},
                  "judge_contract": {"checker_injected": False}}
        envelope = producer.held_envelope(result)
        self.assertEqual(envelope["judge_census_held"]["state"],
                         "absent")
        self.assertEqual(
            envelope["judge_census_held"]["coverage_claim"], "unproven")
        self.assertIn("census absent", envelope["judge_line"])
        self.assertIn("not judge approval", envelope["judge_line"])
        self.assertEqual(envelope["codes"], [])
        self.assertFalse(envelope["booking_allowed"])

    def test_census_beside_records_must_recompute_from_records(self):
        result = result_with(frozen_census())
        result["fixtures"] = [{"record": {}}]
        with self.assertRaises(ValueError) as caught:
            producer.held_judge_census_consumer(result)
        self.assertIn("does not recompute from fixture records",
                      str(caught.exception))

    def test_bool_count_and_summary_contract_mismatch_refuse(self):
        census = frozen_census()
        census["unknown"] = False
        with self.assertRaises(ValueError):
            producer.held_judge_census_consumer(result_with(census))
        result = result_with(frozen_census())
        other = copy.deepcopy(frozen_census())
        other["routed"] = 28
        result["judge_contract"]["judge_present_class_census"] = other
        with self.assertRaises(ValueError) as caught:
            producer.held_judge_census_consumer(result)
        self.assertIn("judge_present_class_census",
                      str(caught.exception))


if __name__ == "__main__":
    unittest.main()
