"""Failing-first regressions for E3 addendum: judge gate contradiction.

Fresh3 shape: verifier passed, booking_allowed true, judge census
present classes uncovered with minimum_three_met false. The mechanical
Peter rule 31 Dec 2026: deterministic Arbiter alone can book
labelled degraded, minimum three is a warning, no judge claim.
Absent, malformed or forged census still denies.
"""
import copy
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_FILES = os.path.dirname(HERE)
if REPO_FILES not in sys.path:
    sys.path.insert(0, REPO_FILES)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import arbiter_core
import arbiter_judge as judge
import arbiter_producer as producer
import release_gate_composition as comp
from judge_authority_fixture import (
    passing_fixtures, passing_records)


def passing_census(**over):
    doc = arbiter_core.present_class_census(passing_records())
    doc.update(over)
    return doc


def degraded_record(event_id, triggers=("disagreement",)):
    return {
        "event_id": event_id,
        "decision_cohort": "deterministic_fallback_degraded",
        "judge_route": "deterministic_fallback",
        "judge_route_attempted": "gemini_testing",
        "judge_provider": "gemini_testing",
        "judge_model": "deterministic-evidence-checker-v1",
        "judge_degraded": True,
        "judge_error_kind": "timeout",
        "judge_fallback_cause": "timeout",
        "judge_triggers": list(triggers),
        "model_fact_check_ran": False,
        "judge_model_attempted": True,
        "judge_model_response_received": False,
        "judge_model_decided": False,
        "judge_verdict": "abstain",
        "goat_pick": {"market": "1X2", "outcome": "1"},
        "oracle_pick": {"market": "1X2", "outcome": "2"},
    }


def fresh3_records():
    triggers = ("disagreement", "low_margin", "no_bet_vs_pick",
                "odds_anomaly")
    return [degraded_record("sr:degraded:%d" % i, triggers)
            for i in range(2)]


def fresh3_census():
    return arbiter_core.present_class_census(fresh3_records())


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


def result_with(census, fixtures=None, **over):
    res = {
        "booking_allowed": True, "withheld": False,
        "summary": {"producer_faults": 0,
                    "judge_present_class_census": census},
        "judge_contract": {"judge_present_class_census": census},
        "board_verification": {"ok": True, "booking_allowed": True,
                               "withheld": False, "failures": []},
    }
    if fixtures is not None:
        res["fixtures"] = fixtures
    res.update(over)
    return res


class Fresh3ReplayTest(unittest.TestCase):
    def test_fresh3_shape_books_degraded_labelled(self):
        result = result_with(
            fresh3_census(),
            fixtures=[{"record": r} for r in fresh3_records()])
        forced = judge.enforce_booking_authority(
            result, production_checker())
        self.assertFalse(forced)
        self.assertIs(result["booking_allowed"], True)
        self.assertIs(result["withheld"], False)
        self.assertIn("minimum_three_distinct_decided",
                      result.get("judge_gate", {}).get("warnings", []))
        self.assertTrue(result["judge_gate"]["degraded"])
        self.assertFalse(result["judge_gate"]["judge_claim_allowed"])
        # Promotion still needs fresh census; judge warning alone
        # is not a promotion blocker.
        contract = producer.promotion_contract(result, slips_built=True)
        self.assertNotIn("minimum_three_distinct_decided",
                         contract["promotion_blocked_reasons"])

    def test_promotion_contract_degraded_valid_census_promotes(self):
        # Valid degraded census promotes labelled; forged census
        # cases below still deny.
        result = result_with(
            fresh3_census(),
            fixtures=[{"record": r} for r in fresh3_records()])
        contract = producer.promotion_contract(result, slips_built=True)
        self.assertNotIn("minimum_three_distinct_decided",
                         contract["promotion_blocked_reasons"])


class BoundaryTest(unittest.TestCase):
    def test_exactly_three_distinct_covered_passes(self):
        result = result_with(passing_census(),
                             fixtures=passing_fixtures())
        self.assertFalse(judge.enforce_booking_authority(
            result, production_checker()))
        self.assertIs(result["booking_allowed"], True)
        self.assertIs(result["withheld"], False)

    def test_two_distinct_warns_and_books_degraded(self):
        records = passing_records(2)
        census = arbiter_core.present_class_census(records)
        result = result_with(
            census, fixtures=passing_fixtures(records))
        self.assertFalse(judge.enforce_booking_authority(
            result, production_checker()))
        self.assertIs(result["booking_allowed"], True)
        self.assertIn("minimum_three_distinct_decided",
                      result["judge_gate"]["warnings"])

    def test_degraded_and_abstain_rows_never_count_as_decided(self):
        records = [degraded_record("sr:match:%d" % i)
                   for i in range(3)]
        census = arbiter_core.present_class_census(records)
        self.assertEqual(census["distinct_decided_fixtures"], 0)
        self.assertFalse(census["minimum_three_met"])
        self.assertIn("disagreement", census["present_classes"])
        result = result_with(
            census, fixtures=[{"record": r} for r in records])
        self.assertFalse(judge.enforce_booking_authority(
            result, production_checker()))
        self.assertIs(result["booking_allowed"], True)
        self.assertTrue(result["judge_gate"]["degraded"])

    def test_uncovered_present_class_warns_by_class_name(self):
        records = passing_records() + [
            degraded_record("sr:low-margin", ("low_margin",))]
        census = arbiter_core.present_class_census(records)
        self.assertIn("low_margin", census["uncovered_names"])
        result = result_with(
            census, fixtures=[{"record": r} for r in records])
        self.assertFalse(judge.enforce_booking_authority(
            result, production_checker()))
        self.assertIs(result["booking_allowed"], True)
        self.assertIn("low_margin", result["judge_gate"]["warnings"])


class MalformedCensusTest(unittest.TestCase):
    def test_missing_census_denies(self):
        result = {"booking_allowed": True, "withheld": False,
                  "summary": {"producer_faults": 0},
                  "board_verification": {
                      "ok": True, "booking_allowed": True,
                      "withheld": False}}
        self.assertTrue(judge.enforce_booking_authority(
            result, production_checker()))
        self.assertIs(result["booking_allowed"], False)
        self.assertIs(result["withheld"], True)

    def test_wrong_types_and_non_recomputing_minimum_deny(self):
        bad_cases = [
            passing_census(minimum_three_met="true"),
            passing_census(distinct_decided_fixtures="3"),
            passing_census(present_classes="disagreement"),
            passing_census(uncovered_names="none"),
            passing_census(distinct_decided_fixtures=2,
                           minimum_three_met=True),
            passing_census(distinct_decided_fixtures=3,
                           minimum_three_met=False),
            passing_census(model_decided=0,
                           distinct_decided_fixtures=3,
                           minimum_three_met=True),
            passing_census(gap_class=7),
            passing_census(ruling_coverable="yes"),
            "not-a-census",
        ]
        for census in bad_cases:
            result = result_with(census)
            self.assertTrue(judge.enforce_booking_authority(
                result, production_checker()), repr(census))
            self.assertIs(result["booking_allowed"], False,
                          repr(census))
            self.assertIs(result["withheld"], True, repr(census))

    def test_malformed_summary_contract_census_denies(self):
        result = result_with(passing_census())
        result["judge_contract"]["judge_present_class_census"] = \
            fresh3_census()
        self.assertTrue(judge.enforce_booking_authority(
            result, production_checker()))
        self.assertIs(result["booking_allowed"], False)


class BookingBoundaryTest(unittest.TestCase):
    def test_degraded_census_record_passes_judge_boundary(self):
        import contextlib
        import io
        import book_slips_api
        with tempfile.TemporaryDirectory() as run:
            with open(os.path.join(run, "release_gate.json"), "w",
                      encoding="utf-8") as fh:
                json.dump({"passed": True, "withheld": False}, fh)
            with open(os.path.join(run, "arbiter_record.json"), "w",
                      encoding="utf-8") as fh:
                json.dump(result_with(
                    fresh3_census(),
                    fixtures=[{"record": r}
                              for r in fresh3_records()]), fh)
            out = io.StringIO()
            with mock.patch.object(
                    book_slips_api.safety_gates,
                    "authoritative_withheld_block", return_value=None):
                with contextlib.redirect_stdout(out):
                    try:
                        book_slips_api.refuse_if_withheld(
                            run, expected_head="abc123")
                    except SystemExit as caught:
                        self.assertNotIn("minimum_three_distinct_decided",
                                         out.getvalue())

    def test_composition_check_arbiter_names_judge_reason(self):
        failures = []
        comp._check_arbiter(result_with(
            fresh3_census(),
            fixtures=[{"record": r} for r in fresh3_records()]), failures)
        self.assertFalse(any("minimum_three_distinct_decided" in f
                             for f in failures), failures)


if __name__ == "__main__":
    unittest.main()
