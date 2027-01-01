"""Sixth send-back (1306) booking authority regressions.

Failing-first at e6e12456. The judge present-class gate must not
trust a non-empty passing census without exact recompute from the
fixture records it travels with, present class names are a closed
vocabulary, the classes map is required for a passing census, and
malformed shapes default deny without raising. Absent, null and
non-dictionary fresh census must withhold promotion and refuse the
booking boundary by named reason. Forged and absent replays mint
zero codes; three distinct decided with exact recompute passes and
two blocks.
"""
import contextlib
import copy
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
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import arbiter_core as core
import arbiter_judge as judge
import arbiter_producer as producer
import book_slips_api
import release_gate_composition as comp
from gate_composition_fixture import write_passing_gate_composition
from judge_authority_fixture import (
    census_slips, fresh_census_doc, passing_fixtures,
    passing_judge_census,
    passing_records)

HEAD = "d" * 40
LEG = {"eventId": "sr:match:1", "home": "Home FC",
       "away": "Away FC", "kickoff_wat": "2026-12-31T18:00",
       "market": "Over/Under", "specifier": "total=2.5",
       "outcome": "Over 2.5", "market_id": "18",
       "bookAs": {"market_name": "Over/Under",
                  "specifier": "total=2.5",
                  "selection_desc": "Over 2.5"},
       "odds": 1.9}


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


def result_for(census, fixtures="valid"):
    if fixtures == "valid":
        fixtures = passing_fixtures()
    result = {
        "booking_allowed": True, "withheld": False,
        "summary": {"producer_faults": 0,
                    "judge_present_class_census": census},
        "judge_contract": {"judge_present_class_census": census},
        "board_verification": {"ok": True, "booking_allowed": True,
                               "withheld": False, "failures": []},
        "generation_id": "fixture-board-gen-20261225-1",
        "arbiter_fresh_census": fresh_census_doc(),
        "repository_slips": census_slips(),
        "applied_verdicts": [],
        "final_picks": [{"event_id": "sr:match:1"}],
    }
    if fixtures is not None:
        result["fixtures"] = fixtures
    return result


def fresh_result(census, fixtures="valid"):
    result = result_for(census, fixtures)
    result["slips_built"] = True
    return result


def _write_passing_run(base_dir):
    run = os.path.join(base_dir, "2026-12-31")
    os.makedirs(run)
    with open(os.path.join(run, "slips.json"), "w",
              encoding="utf-8") as fh:
        json.dump({"slips": [{"category": "three_odds",
                              "name": "3.15 odds",
                              "legs": [dict(LEG)]}]}, fh)
    write_passing_gate_composition(run)
    return run


def _load_record(run):
    with open(os.path.join(run, "arbiter_record.json"),
              encoding="utf-8") as fh:
        return json.load(fh)


def _write_record(run, record):
    with open(os.path.join(run, "arbiter_record.json"), "w",
              encoding="utf-8") as fh:
        json.dump(record, fh)


def _set_census(record, census):
    record["summary"]["judge_present_class_census"] = census
    record.setdefault("judge_contract", {})[
        "judge_present_class_census"] = census


def _refuse(run):
    out = io.StringIO()
    with mock.patch.object(
            book_slips_api.safety_gates,
            "authoritative_withheld_block", return_value=None):
        with contextlib.redirect_stdout(out):
            try:
                book_slips_api.refuse_if_withheld(
                    run, expected_head=HEAD)
            except SystemExit as exc:
                return exc.code, out.getvalue()
    return None, out.getvalue()


def _assert_refused(testcase, run, reason):
    code, out = _refuse(run)
    testcase.assertEqual(code, 2, out)
    testcase.assertIn(reason, out)
    testcase.assertFalse(
        os.path.exists(os.path.join(run, "codes.json")))
    testcase.assertEqual(
        os.listdir(run).count("codes.json"), 0)


class JudgeCensusTrustBoundaryTests(unittest.TestCase):
    def test_forged_census_without_fixture_records_denies_gate(self):
        census = passing_judge_census()
        result = result_for(census, fixtures=None)
        decision = judge.judge_gate_decision(result)
        self.assertFalse(decision["ok"], decision)
        self.assertIn("judge_census_fixtures_missing",
                      decision["reasons"])

    def test_forged_census_without_fixture_records_blocks_enforcement(
            self):
        census = passing_judge_census()
        result = result_for(census, fixtures=None)
        forced = judge.enforce_booking_authority(
            result, production_checker())
        self.assertTrue(forced)
        self.assertIs(result["booking_allowed"], False)
        self.assertIs(result["withheld"], True)
        self.assertIn("judge_census_fixtures_missing",
                      result["judge_gate"]["reasons"])
        self.assertFalse(producer.promotion_allowed(
            result, slips_built=True))
        contract = producer.promotion_contract(
            result, slips_built=True)
        self.assertIs(contract["canonical_promoted"], False)
        self.assertIn("judge_census_fixtures_missing",
                      contract["promotion_blocked_reasons"])

    def test_unknown_present_class_denies_by_name(self):
        census = copy.deepcopy(passing_judge_census())
        census["present_classes"] = list(
            census["present_classes"]) + ["forged_class"]
        census["classes"]["forged_class"] = {
            "present": 1, "decided": 1,
            "decided_event_ids": ["sr:judge:0"],
            "uncovered": False}
        result = result_for(census, fixtures=None)
        decision = judge.judge_gate_decision(result)
        self.assertFalse(decision["ok"], decision)
        self.assertIn("judge_census_present_class_unknown",
                      decision["reasons"])
        self.assertFalse(producer.promotion_allowed(
            result, slips_built=True))
        contract = producer.promotion_contract(
            result, slips_built=True)
        self.assertIn("judge_census_present_class_unknown",
                      contract["promotion_blocked_reasons"])

    def test_classes_map_missing_denies_by_name(self):
        census = copy.deepcopy(passing_judge_census())
        del census["classes"]
        result = result_for(census, fixtures=None)
        decision = judge.judge_gate_decision(result)
        self.assertFalse(decision["ok"], decision)
        self.assertIn("judge_census_classes_missing",
                      decision["reasons"])

    def test_census_count_mismatch_against_fixtures_denies_by_name(self):
        census = passing_judge_census()
        result = result_for(census, fixtures=passing_fixtures(
            passing_records(2)))
        decision = judge.judge_gate_decision(result)
        self.assertFalse(decision["ok"], decision)
        self.assertIn("judge_census_mismatch", decision["reasons"])
        forged = copy.deepcopy(passing_judge_census())
        forged["records"] = 99
        forged["routed"] = 0
        forged["degraded"] = 99
        no_fixtures = result_for(forged, fixtures=None)
        self.assertFalse(
            judge.judge_gate_decision(no_fixtures)["ok"])

    def test_malformed_fixtures_default_deny_without_raising(self):
        census = passing_judge_census()
        for fixtures in ({}, "bad", [None], [{"record": None}]):
            result = result_for(census, fixtures=fixtures)
            decision = judge.judge_gate_decision(result)
            self.assertFalse(decision["ok"], repr(fixtures))
            self.assertTrue(decision["reasons"], repr(fixtures))

    def test_exact_recompute_three_distinct_passes(self):
        census = passing_judge_census()
        result = result_for(census)
        decision = judge.judge_gate_decision(result)
        self.assertTrue(decision["ok"], decision)

    def test_exact_recompute_two_distinct_warns(self):
        records = passing_records(2)
        census = core.present_class_census(records)
        result = result_for(census, fixtures=passing_fixtures(records))
        decision = judge.judge_gate_decision(result)
        self.assertTrue(decision["ok"], decision)
        self.assertIn("minimum_three_distinct_decided",
                      decision["warnings"])

    def test_release_composition_denies_forged_census_by_name(self):
        failures = []
        comp._check_arbiter(
            result_for(passing_judge_census(), fixtures=None),
            failures)
        self.assertTrue(
            any("judge_census_fixtures_missing" in f
                for f in failures), failures)

    def test_booking_boundary_replay_forged_shape_mints_zero_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _write_passing_run(tmp)
            record = _load_record(run)
            del record["fixtures"]
            _write_record(run, record)
            _assert_refused(self, run, "judge_census_fixtures_missing")

    def test_booking_boundary_replay_unknown_class_mints_zero_codes(
            self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _write_passing_run(tmp)
            record = _load_record(run)
            del record["fixtures"]
            census = copy.deepcopy(
                record["summary"]["judge_present_class_census"])
            census["present_classes"] = list(
                census["present_classes"]) + ["forged_class"]
            census["classes"]["forged_class"] = {
                "present": 1, "decided": 1,
                "decided_event_ids": ["sr:judge:0"],
                "uncovered": False}
            _set_census(record, census)
            _write_record(run, record)
            _assert_refused(
                self, run, "judge_census_present_class_unknown")

    def test_booking_boundary_replay_missing_classes_mints_zero_codes(
            self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _write_passing_run(tmp)
            record = _load_record(run)
            del record["fixtures"]
            census = copy.deepcopy(
                record["summary"]["judge_present_class_census"])
            del census["classes"]
            _set_census(record, census)
            _write_record(run, record)
            _assert_refused(self, run, "judge_census_classes_missing")

    def test_booking_boundary_replay_count_mismatch_mints_zero_codes(
            self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _write_passing_run(tmp)
            record = _load_record(run)
            record["fixtures"] = passing_fixtures(
                passing_records(2))
            _write_record(run, record)
            _assert_refused(self, run, "judge_census_mismatch")

    def test_booking_boundary_control_three_distinct_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _write_passing_run(tmp)
            code, out = _refuse(run)
            self.assertIsNone(code, out)

    def test_booking_boundary_control_two_distinct_degraded_passes(
            self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _write_passing_run(tmp)
            record = _load_record(run)
            records = passing_records(2)
            census = core.present_class_census(records)
            _set_census(record, census)
            record["fixtures"] = passing_fixtures(records)
            _write_record(run, record)
            code, out = _refuse(run)
            self.assertIsNone(code, out)


class AbsentCensusWithholdingTests(unittest.TestCase):
    def _promotion_result(self, census_marker):
        result = result_for(passing_judge_census())
        if census_marker == "absent":
            del result["arbiter_fresh_census"]
        elif census_marker == "null":
            result["arbiter_fresh_census"] = None
        else:
            result["arbiter_fresh_census"] = "not-a-dict"
        return result

    def test_promotion_denies_absent_census_with_named_reason(self):
        result = self._promotion_result("absent")
        self.assertFalse(
            producer.promotion_allowed(result, slips_built=True))
        contract = producer.promotion_contract(result, slips_built=True)
        self.assertIs(contract["canonical_promoted"], False)
        self.assertIn("arbiter_fresh_census_missing",
                      contract["promotion_blocked_reasons"])

    def test_promotion_denies_null_census_with_named_reason(self):
        result = self._promotion_result("null")
        self.assertFalse(
            producer.promotion_allowed(result, slips_built=True))
        contract = producer.promotion_contract(result, slips_built=True)
        self.assertIs(contract["canonical_promoted"], False)
        self.assertIn("arbiter_fresh_census_null",
                      contract["promotion_blocked_reasons"])

    def test_promotion_denies_wrong_type_census_with_named_reason(self):
        result = self._promotion_result("wrong_type")
        self.assertFalse(
            producer.promotion_allowed(result, slips_built=True))
        contract = producer.promotion_contract(result, slips_built=True)
        self.assertIs(contract["canonical_promoted"], False)
        self.assertIn("arbiter_fresh_census_invalid_type",
                      contract["promotion_blocked_reasons"])

    def test_release_composition_denies_absent_census_by_name(self):
        for marker, reason in (
                ("absent", "arbiter_fresh_census_missing"),
                ("null", "arbiter_fresh_census_null"),
                ("wrong_type", "arbiter_fresh_census_invalid_type")):
            failures = []
            comp._check_arbiter(
                self._promotion_result(marker), failures)
            self.assertTrue(
                any(reason in f for f in failures),
                (marker, failures))

    def test_booking_boundary_replay_absent_census_mints_zero_codes(
            self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _write_passing_run(tmp)
            record = _load_record(run)
            del record["arbiter_fresh_census"]
            _write_record(run, record)
            _assert_refused(self, run, "arbiter_fresh_census_missing")

    def test_booking_boundary_replay_null_census_mints_zero_codes(
            self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _write_passing_run(tmp)
            record = _load_record(run)
            record["arbiter_fresh_census"] = None
            _write_record(run, record)
            _assert_refused(self, run, "arbiter_fresh_census_null")

    def test_booking_boundary_replay_wrong_type_census_mints_zero_codes(
            self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _write_passing_run(tmp)
            record = _load_record(run)
            record["arbiter_fresh_census"] = ["not", "a", "dict"]
            _write_record(run, record)
            _assert_refused(
                self, run, "arbiter_fresh_census_invalid_type")

    def test_valid_census_control_still_promotes(self):
        result = self._promotion_result("absent")
        result["arbiter_fresh_census"] = fresh_census_doc()
        self.assertTrue(
            producer.promotion_allowed(result, slips_built=True))
        contract = producer.promotion_contract(result, slips_built=True)
        self.assertIs(contract["canonical_promoted"], True)
        self.assertEqual(contract["promotion_blocked_reasons"], [])

    def test_booking_boundary_valid_census_control_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = _write_passing_run(tmp)
            code, out = _refuse(run)
            self.assertIsNone(code, out)


if __name__ == "__main__":
    unittest.main()
