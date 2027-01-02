"""Arbiter promotion regressions from the 2 Jan 2027 board.

The judge gate already promoted the deterministic Arbiter in
degraded form with no judge claim, as Peter ordered on
31 Dec 2026. The board still withheld because every Best 40
leg was excluded as audit_missing, one lawful early carryover
row poisoned the fresh census generation binding, and the
census recount judged the Lottery fence exception from a
clean synthetic probe instead of the applied verdict row the
producer and verifier judged. These tests pin the plumbing
fixes. No gate is weakened and no leg borrows another leg
audit.
"""
import copy
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
if FILES not in sys.path:
    sys.path.insert(0, FILES)

import arbiter_board_verifier as verifier  # noqa: E402
import arbiter_census_recount as acr  # noqa: E402
import arbiter_live  # noqa: E402
import arbiter_producer as producer  # noqa: E402
import best40_builder  # noqa: E402
import release_gates  # noqa: E402
import slip_builder  # noqa: E402

EVENT = "sr:match:1"
EARLY_EVENT = "sr:match:72897492"
MAIN_GEN = "2027-01-02-main-051339-6eb873e4"
EARLY_GEN = "2027-01-02-early-221151-c22053b3"


def fixture():
    return {
        "event_id": EVENT, "home": "Home FC", "away": "Away FC",
        "kickoff": "2027-01-02T18:00:00+01:00",
        "raw_markets": [{
            "market_name": "Over/Under", "specifier": "total=1.5",
            "id": "mkt-18",
            "outcomes": [{"outcome": "Over 1.5", "odds": 1.5},
                         {"outcome": "Under 1.5", "odds": 2.5}]}]}


def clean_card():
    return {"engine": "goat", "event_id": EVENT,
            "decision": "pick",
            "leg": {"market_name": "Over/Under",
                    "specifier": "total=1.5",
                    "outcome": "Over 1.5"},
            "odds": 1.5, "probability": 0.80}


def core(status="SUPPORTED", faults=None):
    return {
        "fair_probability": 0.75, "lower_bound_ev": -0.05,
        "lb_basis": "push_included_v2", "p_push": 0.0,
        "odds_age_s": 3600.0,
        "audit": {
            "status": status, "faults": faults or [],
            "leg": {"market": "Over/Under",
                    "market_name": "Over/Under",
                    "specifier": "total=1.5",
                    "outcome": "Over 1.5"},
            "odds": 1.5, "ts": 1798860000.0,
            "evidence_ids": ["ev-1"],
            "method": "rederived_from_bucket_evidence"}}


def persisted(**core_kw):
    legs = arbiter_live.engine_legs(
        clean_card(), core(**core_kw), None, {}, fixture(), {})
    return legs["goat"]


class Best40AuditCarryTest(unittest.TestCase):
    def test_supported_audit_and_odds_age_carry_to_contract(self):
        leg = persisted()
        audit = leg["goal_verifier"]["evidence_audit"]
        self.assertEqual(audit["verdict"], "SUPPORTED")
        self.assertEqual(audit["audited_eventId"], EVENT)
        self.assertEqual(audit["audited_market"], "Over/Under")
        self.assertEqual(audit["audited_specifier"], "total=1.5")
        self.assertEqual(audit["audited_outcome"], "Over 1.5")
        self.assertEqual(audit["audited_odds"], 1.5)
        self.assertEqual(leg["odds_age_hours"], 1.0)
        cleaned = best40_builder._clean_leg(
            leg, "goat",
            {"unknown_origin": 0, "identity_fault": 0,
             "malformed": 0})
        self.assertIsNotNone(cleaned)
        generic = slip_builder._best40_generic_leg(cleaned, {})
        self.assertEqual(
            generic["goal_verifier"]["evidence_audit"]["verdict"],
            "SUPPORTED")
        self.assertEqual(generic["odds_age_hours"], 1.0)
        violations = release_gates.slip_leg_violations(
            "goat_best_40", generic)
        self.assertNotIn("audit_missing", violations)
        self.assertNotIn("odds_age_missing", violations)
        self.assertNotIn("audit_stale", violations)

    def test_failed_audit_stays_excluded_under_its_fault(self):
        leg = persisted(status="MISMATCH",
                        faults=["evidence_missing"])
        audit = leg["goal_verifier"]["evidence_audit"]
        self.assertEqual(audit["verdict"], "NOT_SUPPORTED")
        self.assertEqual(audit["faults"], ["evidence_missing"])
        cleaned = best40_builder._clean_leg(
            leg, "goat",
            {"unknown_origin": 0, "identity_fault": 0,
             "malformed": 0})
        generic = slip_builder._best40_generic_leg(cleaned, {})
        violations = release_gates.slip_leg_violations(
            "goat_best_40", generic)
        self.assertIn("audit_not_supported", violations)

    def test_missing_audit_never_borrows_signed_final(self):
        leg = persisted()
        del leg["goal_verifier"]
        cleaned = best40_builder._clean_leg(
            leg, "goat",
            {"unknown_origin": 0, "identity_fault": 0,
             "malformed": 0})
        verdict = {"eventId": EVENT, "market": "Over/Under",
                   "specifier": "total=1.5",
                   "outcome": "Over 1.5", "odds": 1.5,
                   "evidence_verdict": "SUPPORTED",
                   "odds_age_hours": 0.5}
        generic = slip_builder._best40_generic_leg(
            cleaned, {EVENT: verdict})
        self.assertNotIn("goal_verifier", generic)
        violations = release_gates.slip_leg_violations(
            "goat_best_40", generic)
        self.assertIn("audit_missing", violations)


class Best40AltProofTest(unittest.TestCase):
    def test_non_chosen_engine_leg_carries_alt_proof(self):
        leg = persisted()
        cleaned = best40_builder._clean_leg(
            leg, "goat",
            {"unknown_origin": 0, "identity_fault": 0,
             "malformed": 0})
        verdict = {"eventId": EVENT, "home": "Home FC",
                   "away": "Away FC", "verdict": "SELECTION",
                   "market": "Both Teams To Score",
                   "specifier": "", "outcome": "Yes",
                   "odds": 1.9, "slip_eligible": True,
                   "arbiter": {"mode": "live"}}
        generic = slip_builder._best40_generic_leg(
            cleaned, {EVENT: verdict})
        self.assertTrue(generic["is_alt"])
        self.assertEqual(generic["board_pick"]["market"],
                         "Both Teams To Score")
        self.assertEqual(generic["slip_leg"]["market"],
                         "Over/Under")
        self.assertEqual(generic["slip_leg"]["odds"], 1.5)
        self.assertIn("Best 40", generic["alt_reason"])
        record = {"final_picks": [{
            "event_id": EVENT, "market": "Both Teams To Score",
            "specifier": "", "outcome": "Yes", "odds": 1.9}]}
        slips = {"categories": {"goat_best_40": {
            "legs": [generic]}}}
        result = verifier.verify_board(
            [verdict], arbiter_record=record, slips=slips)
        codes = [f["code"] for f in result["failures"]]
        self.assertNotIn("booked_leg_alt_proof_missing", codes)


def producer_result(run_dir):
    return {
        "fixtures": [{"event_id": EVENT, "final_pick": {
            "event_id": EVENT, "market": "Over/Under",
            "specifier": "total=1.5", "outcome": "Over 1.5",
            "odds": 1.40, "chosen_engine": "goat"}}],
        "reconciliation": {"category_population": {
            "fixture_covered_event_ids": [EVENT],
            "exact_covered_event_ids": [EVENT],
            "synthetic_only_event_ids": [],
            "exact_named_exceptions": []}},
        "repository_slips": {"categories": {"steady_5": {
            "legs": [{"eventId": EVENT, "market": "Over/Under",
                      "specifier": "total=1.5",
                      "outcome": "Over 1.5"}]}}},
        "_canonical_slips_document": {"generation_id": MAIN_GEN},
        "generation_id": MAIN_GEN,
        "run_dir": run_dir,
        "booking_allowed": True, "withheld": False}


def write_manifest(run_dir, name, generation, pass_name):
    with open(os.path.join(run_dir, name), "w",
              encoding="utf-8") as fh:
        json.dump({"schema": "board-generation-v1",
                   "generation_id": generation,
                   "pass": pass_name}, fh)


class EarlyCarryoverGenerationTest(unittest.TestCase):
    def _census(self, applied):
        with tempfile.TemporaryDirectory() as run_dir:
            write_manifest(run_dir, "board_generation.json",
                           MAIN_GEN, "main")
            write_manifest(run_dir,
                           "early_board_generation.json",
                           EARLY_GEN, "early")
            return producer.fresh_census_from_result(
                producer_result(run_dir), applied=applied)

    def _applied(self, early_row):
        return [
            {"eventId": EVENT, "verdict": "SELECTION",
             "market": "Over/Under", "specifier": "total=1.5",
             "outcome": "Over 1.5", "generation_id": MAIN_GEN},
            early_row]

    def test_lawful_early_carryover_does_not_poison_main(self):
        census = self._census(self._applied({
            "eventId": EARLY_EVENT, "verdict": "SELECTION",
            "early_pass_done": True, "arbiter_final": False,
            "generation_id": EARLY_GEN}))
        self.assertEqual(census["generation_id"], MAIN_GEN)
        self.assertEqual(census["withholding_reasons"], [],
                         census["withholding_reasons"])

    def test_wrong_early_generation_still_mismatches(self):
        census = self._census(self._applied({
            "eventId": EARLY_EVENT, "verdict": "SELECTION",
            "early_pass_done": True, "arbiter_final": False,
            "generation_id": "2027-01-02-early-999999-deadbeef"}))
        self.assertTrue(any(
            r.startswith("generation_mismatch:")
            for r in census["withholding_reasons"]),
            census["withholding_reasons"])

    def test_early_flagged_main_fixture_still_mismatches(self):
        census = self._census([
            {"eventId": EVENT, "verdict": "SELECTION",
             "market": "Over/Under", "specifier": "total=1.5",
             "outcome": "Over 1.5", "early_pass_done": True,
             "generation_id": EARLY_GEN}])
        self.assertTrue(any(
            r.startswith("generation_mismatch:")
            for r in census["withholding_reasons"]),
            census["withholding_reasons"])

    def test_stale_non_early_row_still_mismatches(self):
        census = self._census(self._applied({
            "eventId": EARLY_EVENT, "verdict": "SELECTION",
            "generation_id": EARLY_GEN}))
        self.assertTrue(any(
            r.startswith("generation_mismatch:")
            for r in census["withholding_reasons"]),
            census["withholding_reasons"])


class ExceptionProbeMirrorTest(unittest.TestCase):
    """The 77277838 shape from 2 Jan 2027, numbers as recorded."""

    EVENT_ID = "sr:match:77277838"
    REASONS = ["lottery_odds_out_of_band",
               "lottery_confidence_below_50",
               "lottery_lb_ev_below_floor"]

    def _result(self, reasons):
        final = {"event_id": self.EVENT_ID,
                 "market": "2nd Half Away Clean Sheet",
                 "specifier": "", "outcome": "Yes",
                 "odds": 2.8, "probability": 0.355,
                 "lower_bound_ev": -0.3381,
                 "chosen_engine": "goat"}
        applied = [{
            "eventId": self.EVENT_ID, "verdict": "SELECTION",
            "market": "2nd Half Away Clean Sheet",
            "specifier": "", "outcome": "Yes", "odds": 2.8,
            "confidence": 35.5, "c_hat": 63.4,
            "lower_bound_ev": 0.1818, "lb_ev": 0.1818,
            "implied_prob": 29.4, "xg_bucket": "xg_fallback",
            "arbiter_final": True,
            "arbiter": {"final_pick": dict(final)}}]
        result = {
            "fixtures": [{"event_id": self.EVENT_ID,
                          "final_pick": dict(final)}],
            "reconciliation": {"category_population": {
                "fixture_covered_event_ids": [],
                "exact_covered_event_ids": [],
                "synthetic_only_event_ids": [],
                "exact_named_exceptions": [{
                    "event_id": self.EVENT_ID,
                    "exception_code":
                        "signed_final_lottery_fence_exception",
                    "exact_identity": {
                        "event_id": self.EVENT_ID,
                        "market": "2nd Half Away Clean Sheet",
                        "specifier": "", "outcome": "Yes"},
                    "reasons": list(reasons)}]}},
            "repository_slips": {"categories": {}},
            "_canonical_slips_document": {
                "generation_id": MAIN_GEN},
            "generation_id": MAIN_GEN,
            "booking_allowed": True, "withheld": False}
        census = producer.fresh_census_from_result(
            result, applied=copy.deepcopy(applied))
        result["arbiter_fresh_census"] = census
        result["applied_verdicts"] = applied
        return result

    def test_recorded_exception_recomputes_at_gate(self):
        result = self._result(self.REASONS)
        reasons = acr.fresh_census_result_reasons(result)
        self.assertNotIn(
            "exception_unproven:%s" % self.EVENT_ID, reasons)

    def test_forged_exception_still_refuses_at_gate(self):
        result = self._result(["lottery_odds_out_of_band"])
        reasons = acr.fresh_census_result_reasons(result)
        self.assertIn(
            "exception_unproven:%s" % self.EVENT_ID, reasons)


if __name__ == "__main__":
    unittest.main()
