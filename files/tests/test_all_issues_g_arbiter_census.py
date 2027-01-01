"""Failing-first regressions for G fresh Arbiter census recount.

Fresh census over hashed artefacts for one generation with per-final
rows, booking_allowed and canonical_promoted booleans, five separate
zero-count checks, closed-list exceptions only, and a second-reader
recount. Either boolean false withholds the board.
"""
import copy
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
if FILES not in sys.path:
    sys.path.insert(0, FILES)

import arbiter_census_recount as acr


def row(event, **over):
    base = {
        "event_id": event,
        "market": "Over/Under",
        "specifier": "total=1.5",
        "outcome": "Over 1.5",
        "claiming_categories": ["steady_5"],
        "exact_claim_count": 1,
        "variant_identities": [],
        "covered": True,
        "exact_covered": True,
        "unstamped": False,
        "mismatched": False,
        "synthetic_only": False,
        "no_lawful_home": False,
    }
    base.update(over)
    return base


HASHES = {"verdicts": "sha256:" + "a" * 64,
          "slips": "sha256:" + "b" * 64,
          "signed_finals": "sha256:" + "c" * 64}


class LawfulCensusTests(unittest.TestCase):
    def test_lawful_census_has_all_zero_classes_and_recounts(self):
        doc = acr.fresh_census(
            [row("sr:1"), row("sr:2"), row("sr:3")],
            "gen-fresh-35", HASHES, booking_allowed=True,
            canonical_promoted=True, now=1_800_000_000)
        self.assertEqual(doc["schema"], acr.SCHEMA)
        for key in ("uncovered", "unstamped", "mismatched",
                    "synthetic_only", "no_lawful_home"):
            self.assertEqual(doc["counts"][key], 0, key)
        self.assertEqual(doc["counts"]["finals"], 3)
        self.assertEqual(doc["counts"]["covered"], 3)
        self.assertEqual(doc["faults"], [])
        self.assertFalse(doc["withheld"])
        check = acr.recount_census(doc)
        self.assertTrue(check["ok"], check["mismatches"])
        self.assertEqual(check["counts"], doc["counts"])
        self.assertEqual(acr.withholding_reasons(doc), [])

    def test_each_class_counted_separately(self):
        doc = acr.fresh_census(
            [row("sr:1", covered=False, exact_covered=False,
                 claiming_categories=[], exact_claim_count=0),
             row("sr:2", unstamped=True),
             row("sr:3", mismatched=True),
             row("sr:4", synthetic_only=True, exact_covered=False,
                 claiming_categories=[], exact_claim_count=0),
             row("sr:5", no_lawful_home=True)],
            "gen-1", HASHES, booking_allowed=True,
            canonical_promoted=True)
        self.assertEqual(doc["counts"]["uncovered"], 1)
        self.assertEqual(doc["counts"]["unstamped"], 1)
        self.assertEqual(doc["counts"]["mismatched"], 1)
        self.assertEqual(doc["counts"]["synthetic_only"], 1)
        self.assertEqual(doc["counts"]["no_lawful_home"], 1)
        self.assertTrue(doc["withheld"])
        self.assertEqual(len(doc["faults"]), 5)
        for fault in ("uncovered=1", "unstamped=1", "mismatched=1",
                      "synthetic_only=1", "no_lawful_home=1"):
            self.assertIn(fault, doc["faults"])
        self.assertEqual(len(acr.withholding_reasons(doc)), 5)


class WithholdingTests(unittest.TestCase):
    def test_booking_allowed_false_withholds(self):
        doc = acr.fresh_census([row("sr:1")], "g", HASHES,
                               booking_allowed=False,
                               canonical_promoted=True)
        self.assertTrue(doc["withheld"])
        self.assertIn("booking_allowed_false", acr.withholding_reasons(doc))

    def test_canonical_promoted_false_withholds(self):
        doc = acr.fresh_census([row("sr:1")], "g", HASHES,
                               booking_allowed=True,
                               canonical_promoted=False)
        self.assertTrue(doc["withheld"])
        self.assertIn("canonical_promoted_false",
                      acr.withholding_reasons(doc))

    def test_non_boolean_flags_become_false(self):
        doc = acr.fresh_census([row("sr:1")], "g", HASHES,
                               booking_allowed="yes",
                               canonical_promoted=1)
        self.assertIs(doc["booking_allowed"], False)
        self.assertIs(doc["canonical_promoted"], False)
        self.assertTrue(doc["withheld"])


class ExceptionAndRowTests(unittest.TestCase):
    def test_closed_list_exception_is_lawful(self):
        doc = acr.fresh_census(
            [row("sr:1", covered=False, exact_covered=False,
                 claiming_categories=[], exact_claim_count=0,
                 exception={
                "exception_code": "signed_final_lottery_fence_exception",
                "event_id": "sr:1",
                "exact_identity": {"event_id": "sr:1",
                                   "market": "Over/Under",
                                   "specifier": "total=1.5",
                                   "outcome": "Over 1.5"},
                "reasons": ["lottery_odds_out_of_band"]})],
            "g", HASHES, True, True)
        self.assertEqual(doc["counts"]["exceptions"], 1)
        self.assertEqual(doc["exceptions"],
                         ["signed_final_lottery_fence_exception"])
        self.assertFalse(doc["withheld"])

    def test_unknown_exception_is_mismatched(self):
        doc = acr.fresh_census(
            [row("sr:1", exception={
                "exception_code": "made_up_exception",
                "event_id": "sr:1"})],
            "g", HASHES, True, True)
        self.assertEqual(doc["counts"]["exceptions"], 0)
        self.assertEqual(doc["counts"]["mismatched"], 1)
        self.assertTrue(doc["withheld"])

    def test_exception_bound_to_other_fixture_is_mismatched(self):
        doc = acr.fresh_census(
            [row("sr:1", exception={
                "exception_code": "signed_final_lottery_fence_exception",
                "event_id": "sr:999"})],
            "g", HASHES, True, True)
        self.assertEqual(doc["counts"]["mismatched"], 1)

    def test_duplicate_and_missing_event_ids_fault_named(self):
        # Exact identity, 1 Jan 2027: duplicates stay in the
        # denominator and fault by name, never silently skipped.
        doc = acr.fresh_census(
            [row("sr:1"), row("sr:1")], "g", HASHES, True, True)
        self.assertEqual(doc["counts"]["finals"], 2)
        self.assertEqual(doc["counts"]["duplicate_finals"], 1)
        self.assertTrue(doc["withheld"])
        self.assertIn("duplicate_signed_final:sr:1x2",
                      acr.withholding_reasons(doc))


class RecountTests(unittest.TestCase):
    def test_counts_tamper_detected(self):
        doc = acr.fresh_census([row("sr:1")], "g", HASHES, True, True)
        tampered = copy.deepcopy(doc)
        tampered["counts"]["uncovered"] = 3
        check = acr.recount_census(tampered)
        self.assertFalse(check["ok"])
        self.assertIn("uncovered", check["mismatches"])
        self.assertTrue(any(r.startswith("census_recount_mismatch:")
                            for r in acr.withholding_reasons(tampered)))

    def test_row_tamper_breaks_census_hash(self):
        doc = acr.fresh_census([row("sr:1")], "g", HASHES, True, True)
        tampered = copy.deepcopy(doc)
        tampered["rows"][0]["covered"] = False
        check = acr.recount_census(tampered)
        self.assertFalse(check["ok"])
        self.assertIn("census_hash", check["mismatches"])

    def test_empty_artefact_hashes_fail_closed(self):
        doc = acr.fresh_census([row("sr:1")], "g", {}, True, True)
        check = acr.recount_census(doc)
        self.assertFalse(check["ok"])
        self.assertIn("artefact_hashes", check["mismatches"])

    def test_malformed_document_blocks_not_raises(self):
        check = acr.recount_census("bad")
        self.assertFalse(check["ok"])
        reasons = acr.withholding_reasons("bad")
        self.assertTrue(any(r.startswith("census_recount_mismatch:")
                            for r in reasons))


class ProducerWiringTests(unittest.TestCase):
    """Production path: arbiter_producer.build calls the fresh census."""

    def _run_build(self, verdicts):
        import json
        import tempfile
        from datetime import datetime, timedelta, timezone
        from unittest import mock
        import arbiter_producer as producer
        import arbiter_producers
        import oracle_adapter
        wat = timezone(timedelta(hours=1))
        kickoff = (datetime.now(wat) + timedelta(hours=3)).isoformat()
        rows = []
        for event, verdict in verdicts:
            row = {
                "eventId": event, "home": "Home FC", "away": "Away FC",
                "kickoff_wat": kickoff, "verdict": verdict,
                "market": None, "outcome": None, "odds": None,
                "confidence": None, "data_score_published": 65,
                "gate_labels": [],
                "story_pick": {"family": "totals",
                               "market": "Over/Under",
                               "outcome": "Over 1.5", "odds": 1.40,
                               "confidence": 72.0, "story": "GOALS"},
                "evaluated_families": {
                    "totals": {"best_line": {
                        "market": "Over/Under",
                        "specifier": "total=1.5",
                        "outcome": "Over 1.5", "odds": 1.40,
                        "confidence": 72.0, "combined_score": 50,
                        "implied_prob": 68.0}},
                    "btts": {"best_line": {
                        "market": "Both Teams To Score",
                        "specifier": "", "outcome": "Yes",
                        "odds": 1.85, "confidence": 58.0,
                        "combined_score": 45,
                        "implied_prob": 52.0}},
                    "under": {"best_line": {
                        "market": "Over/Under",
                        "specifier": "total=2.5",
                        "outcome": "Under 2.5", "odds": 1.70,
                        "confidence": 60.0, "combined_score": 99,
                        "implied_prob": 56.0}},
                },
            }
            if verdict == "SELECTION":
                row.update({
                    "market": "Over/Under", "specifier": "total=1.5",
                    "outcome": "Over 1.5", "odds": 1.40,
                    "odds_retrieved_at": datetime.now(wat).isoformat(),
                    "confidence": 72.0, "slip_eligible": True,
                    "gate_labels": ["clean"], "thin_data": False,
                    "implied_prob": 64.0, "ev_value": -2.0})
            rows.append(row)
        oracle_no_pick = [{
            "status": "no_bet", "chosen": None,
            "no_bet_reason": "insufficient stats",
            "reason": "insufficient stats",
            "story_scores": {}, "story_unscored": {}, "coverage": {},
            "stats_src": None, "fixture_class": "senior",
            "priced_market_keys": [], "missing_features": [],
            "warnings": [],
            "oracle_version": oracle_adapter.ORACLE_VERSION}
            for _ in rows]
        with tempfile.TemporaryDirectory() as run:
            with open(os.path.join(run, "verdicts.json"), "w",
                      encoding="utf-8") as fh:
                json.dump({"verdicts": rows}, fh)
            with mock.patch.object(
                    arbiter_producers.oracle_adapter,
                    "run_oracle_many", return_value=oracle_no_pick):
                return producer.build(run)

    def test_producer_build_attaches_fresh_census_with_recount(self):
        import arbiter_producer as producer
        result, _rows, _selected = self._run_build([
            ("sr:sel1", "SELECTION"), ("sr:nobet1", "NO_BET")])
        census = result.get("arbiter_fresh_census")
        self.assertIsInstance(census, dict)
        self.assertEqual(census.get("schema"), acr.SCHEMA)
        self.assertTrue(census.get("artefact_hashes"))
        self.assertTrue(census["recount"]["ok"],
                        census["recount"]["mismatches"])
        self.assertEqual(census["counts"]["finals"], 1)
        self.assertEqual(census["skipped_no_bet_finals"], 1)
        self.assertIn("uncovered", census["counts"])
        for key in ("uncovered", "unstamped", "mismatched",
                    "synthetic_only", "no_lawful_home"):
            self.assertIn(key, census["counts"])

    def test_forged_uncovered_census_withholds_promotion(self):
        import arbiter_producer as producer
        result, _rows, _selected = self._run_build([
            ("sr:sel1", "SELECTION")])
        bad = acr.fresh_census(
            [row("sr:sel1", covered=False, exact_covered=False,
                 claiming_categories=[], exact_claim_count=0)],
            "gen-1", HASHES, True, True)
        result["arbiter_fresh_census"] = bad
        result["booking_allowed"] = True
        result["withheld"] = False
        self.assertFalse(producer.promotion_allowed(result, True))
        contract = producer.promotion_contract(result, True)
        self.assertIs(contract["canonical_promoted"], False)
        self.assertTrue(any(str(r).startswith("uncovered=")
                            for r in contract["promotion_blocked_reasons"]))


class D37SyntheticOnlyTests(unittest.TestCase):
    """Peter D37 named exception must agree across all classifiers."""

    EVENT = "sr:match:72340268"
    IDENTITY = {"eventId": EVENT, "market": "Multiscores",
                "specifier": "", "outcome": "0:1, 0:2 or 0:3",
                "odds": 4.91, "probability": 0.16631,
                "lb_ev": -0.6166, "arbiter_final": True}
    EXCEPTION = {
        "exception_code": "signed_final_lottery_fence_exception",
        "event_id": EVENT,
        "exact_identity": {"event_id": EVENT, "market": "Multiscores",
                           "specifier": "",
                           "outcome": "0:1, 0:2 or 0:3"},
        "reasons": ["lottery_odds_out_of_band",
                    "lottery_confidence_below_50",
                    "lottery_lb_ev_below_floor"],
        "arbiter_record_preserved": True,
        "board_ships_if_other_gates_pass": True}

    def _population(self, exception):
        import arbiter_producer as producer
        return producer.category_population_census(
            {"clean_sheet": {"legs": [{
                "eventId": self.EVENT,
                "market": "Home Or Any Clean Sheet",
                "specifier": "", "outcome": "Yes"}]}},
            [self.EVENT], signed_final_identities=[dict(self.IDENTITY)],
            exact_coverage={"exact_uncovered": [],
                            "exact_named_exceptions": [exception]})

    def _result(self, population):
        return {
            "fixtures": [{"event_id": self.EVENT, "final_pick": {
                "event_id": self.EVENT, "market": "Multiscores",
                "specifier": "", "outcome": "0:1, 0:2 or 0:3",
                "odds": 4.91, "chosen_engine": "oracle",
                "probability": 0.16631, "lb_ev": -0.6166}}],
            "reconciliation": {"category_population": population},
            "_canonical_slips_document": {
                "generation_id": "2027-01-01-main-test"},
            "booking_allowed": True, "withheld": False}

    def test_valid_d37_exception_is_not_synthetic_only(self):
        import arbiter_producer as producer
        population = self._population(copy.deepcopy(self.EXCEPTION))
        self.assertEqual(population["synthetic_only_finals"], 0)
        self.assertEqual(population["exact_named_exception_event_ids"],
                         [self.EVENT])
        self.assertEqual(population["exact_uncovered_finals"], 0)
        census = producer.fresh_census_from_result(
            self._result(population), applied=[{
                "eventId": self.EVENT, "verdict": "SELECTION"}])
        self.assertEqual(census["counts"]["synthetic_only"], 0)
        self.assertEqual(census["counts"]["exceptions"], 1)
        self.assertEqual(census["rows"][0]["exception"],
                         "signed_final_lottery_fence_exception")
        self.assertFalse(census["rows"][0]["synthetic_only"])
        self.assertEqual(census["withholding_reasons"], [])
        self.assertEqual(census["generation_id"],
                         "2027-01-01-main-test")
        self.assertTrue(census["booking_allowed"])
        self.assertTrue(census["canonical_promoted"])
        self.assertFalse(census["withheld"])
        self.assertTrue(census["recount"]["ok"])

    def test_forged_exception_identity_still_faults(self):
        import arbiter_producer as producer
        forged = copy.deepcopy(self.EXCEPTION)
        forged["exact_identity"]["outcome"] = "1:0"
        population = self._population(forged)
        self.assertEqual(population["synthetic_only_finals"], 1)
        self.assertEqual(population["exact_named_exceptions"], [])
        census = producer.fresh_census_from_result(
            self._result(population), applied=[{
                "eventId": self.EVENT, "verdict": "SELECTION"}])
        self.assertEqual(census["counts"]["synthetic_only"], 1)
        self.assertEqual(census["counts"]["exceptions"], 0)
        self.assertIn("synthetic_only=1",
                      census["withholding_reasons"])
        self.assertFalse(census["booking_allowed"])
        self.assertFalse(census["canonical_promoted"])
        self.assertTrue(census["withheld"])

    def test_synthetic_without_exception_still_withholds(self):
        import arbiter_producer as producer
        population = self._population({
            "exception_code": "made_up_exception",
            "event_id": self.EVENT, "reasons": ["x"],
            "exact_identity": {"event_id": self.EVENT}})
        census = producer.fresh_census_from_result(
            self._result(population), applied=[{
                "eventId": self.EVENT, "verdict": "SELECTION"}])
        self.assertEqual(census["counts"]["synthetic_only"], 1)
        self.assertTrue(census["withheld"])

    def test_generation_mismatch_refuses_by_name(self):
        import arbiter_producer as producer
        population = self._population(copy.deepcopy(self.EXCEPTION))
        result = self._result(population)
        result["generation_id"] = "2027-01-01-main-other"
        census = producer.fresh_census_from_result(
            result, applied=[{"eventId": self.EVENT,
                              "verdict": "SELECTION"}])
        self.assertTrue(any(
            str(r).startswith("generation_mismatch")
            for r in census["withholding_reasons"]))
        self.assertFalse(census["booking_allowed"])
        self.assertTrue(census["withheld"])


    def test_forged_fixture_exception_does_not_excuse_uncovered(self):
        import arbiter_producer as producer
        population = {"fixture_covered_event_ids": [],
                      "exact_covered_event_ids": [],
                      "synthetic_only_event_ids": [],
                      "exact_named_exceptions": []}
        result = self._result(population)
        result["fixtures"][0]["exception"] = {
            "exception_code": "signed_final_lottery_fence_exception",
            "event_id": self.EVENT}
        census = producer.fresh_census_from_result(
            result, applied=[{"eventId": self.EVENT,
                              "verdict": "SELECTION"}])
        self.assertEqual(census["counts"]["exceptions"], 0)
        self.assertTrue(census["withheld"])
        self.assertFalse(census["booking_allowed"])

    def test_blank_identity_exception_fails_closed(self):
        import arbiter_producer as producer
        blank = copy.deepcopy(self.EXCEPTION)
        blank["exact_identity"] = {"event_id": self.EVENT,
                                   "market": "", "specifier": "",
                                   "outcome": ""}
        population = producer.category_population_census(
            {"clean_sheet": {"legs": [{
                "eventId": self.EVENT, "market": "Clean Sheet",
                "specifier": "", "outcome": "Yes"}]}},
            [self.EVENT],
            signed_final_identities=[{"eventId": "sr:other",
                                      "market": "X", "outcome": "Y"}],
            exact_coverage={"exact_uncovered": [],
                            "exact_named_exceptions": [blank]})
        self.assertEqual(population["synthetic_only_finals"], 1)
        self.assertEqual(population["exact_named_exceptions"], [])

    def test_recount_rejects_made_up_exception_and_tamper(self):
        doc = acr.fresh_census(
            [row("sr:1", covered=False, exact_covered=False,
                 claiming_categories=[], exact_claim_count=0,
                 exception={"exception_code": "made_up",
                            "event_id": "sr:1"})],
            "g", HASHES, True, True)
        self.assertEqual(doc["counts"]["uncovered"], 1)
        self.assertTrue(doc["withheld"])
        tampered = copy.deepcopy(doc)
        tampered["rows"][0]["exception"] = "totally_made_up"
        tampered["counts"]["uncovered"] = 0
        self.assertFalse(acr.recount_census(tampered)["ok"])
        self.assertTrue(acr.withholding_reasons(tampered))

    def test_generation_absence_and_stale_census_refuse(self):
        import arbiter_producer as producer
        population = self._population(copy.deepcopy(self.EXCEPTION))
        result = self._result(population)
        result["_canonical_slips_document"] = {}
        census = producer.fresh_census_from_result(
            result, applied=[{"eventId": self.EVENT,
                              "verdict": "SELECTION"}])
        self.assertTrue(any(
            str(r).startswith("generation_missing")
            for r in census["withholding_reasons"]))
        self.assertFalse(census["booking_allowed"])
        stale = {"generation_id": "gen-new",
                 "arbiter_fresh_census": census}
        census["generation_id"] = "gen-old"
        reasons = acr.fresh_census_result_reasons(stale)
        self.assertTrue(any(
            str(r).startswith("generation_mismatch")
            for r in reasons))


    def test_census_generation_absence_withholds(self):
        doc = acr.fresh_census(
            [row("sr:1", covered=True, exact_covered=True)],
            None, HASHES, True, True)
        self.assertTrue(doc["withheld"])
        self.assertIn("generation_missing",
                      doc["withholding_reasons"])
        self.assertIn("generation_missing",
                      acr.withholding_reasons(doc))

    def test_unhashable_forged_reasons_fail_closed(self):
        import arbiter_producer as producer
        exc = copy.deepcopy(self.EXCEPTION)
        exc["reasons"] = [{"x": 1}]
        self.assertFalse(producer._d37_exception_valid(
            exc, {"eventId": self.EVENT, "market": "Multiscores",
                  "outcome": "0:1, 0:2 or 0:3", "odds": 4.91,
                  "confidence": 16.631, "lb_ev": -0.6166}))


    def test_hybrid_stale_confidence_exception_all_surfaces(self):
        import arbiter_producer as producer
        import leg_parity
        verdict = {
            "eventId": self.EVENT, "market": "Multiscores",
            "specifier": "", "outcome": "0:1, 0:2 or 0:3",
            "confidence": 64.2, "odds": 4.57, "lb_ev": -0.6166,
            "lower_bound_ev": -0.6166, "arbiter_final": True,
            "arbiter": {"final_pick": {
                "event_id": self.EVENT, "market": "Multiscores",
                "specifier": "", "outcome": "0:1, 0:2 or 0:3",
                "probability": 0.174, "odds": 4.57,
                "lower_bound_ev": -0.6166}}}
        leg = leg_parity.exact_final_leg(verdict)
        exc = leg_parity.signed_final_lottery_fence_exception(
            leg, verdict)
        self.assertIsNotNone(exc)
        self.assertTrue(producer._d37_exception_valid(exc, verdict))
        population = producer.category_population_census(
            {"clean_sheet": {"legs": [{
                "eventId": self.EVENT, "market": "Clean Sheet",
                "specifier": "", "outcome": "Yes"}]}},
            [self.EVENT], signed_final_identities=[verdict],
            exact_coverage={"exact_uncovered": [],
                            "exact_named_exceptions": [exc]})
        self.assertEqual(population["synthetic_only_finals"], 0)

    def test_missing_manifest_is_not_a_generation(self):
        import tempfile
        import arbiter_producer as producer
        population = self._population(copy.deepcopy(self.EXCEPTION))
        result = self._result(population)
        result["_canonical_slips_document"] = {}
        with tempfile.TemporaryDirectory() as run_dir:
            result["run_dir"] = run_dir
            census = producer.fresh_census_from_result(
                result, applied=[{"eventId": self.EVENT,
                                  "verdict": "SELECTION"}])
        self.assertIsNone(census["generation_id"])
        self.assertTrue(census["withheld"])
        self.assertFalse(census["booking_allowed"])


    def test_stamp_final_disagreement_faults(self):
        import arbiter_producer as producer
        verdict = {
            "eventId": self.EVENT, "market": "Multiscores",
            "specifier": "", "outcome": "0:1, 0:2 or 0:3",
            "confidence": 60.0, "odds": 1.8, "lb_ev": -0.30,
            "arbiter_final": True,
            "arbiter": {"final_pick": {
                "event_id": self.EVENT, "market": "Multiscores",
                "specifier": "", "outcome": "0:1, 0:2 or 0:3",
                "probability": 0.60, "odds": 1.8,
                "lower_bound_ev": -0.30}}}
        final = {"event_id": self.EVENT, "market": "Multiscores",
                 "specifier": "", "outcome": "0:1, 0:2 or 0:3",
                 "probability": 0.174, "odds": 4.57,
                 "lower_bound_ev": -0.6166}
        self.assertFalse(producer._d37_exception_valid(
            copy.deepcopy(self.EXCEPTION), verdict, final))

    def test_verifier_malformed_identity_fails_closed(self):
        import arbiter_board_verifier as verifier
        record = copy.deepcopy(self.EXCEPTION)
        record["exact_identity"] = ["not", "a", "dict"]
        final = {"event_id": self.EVENT, "market": "Multiscores",
                 "specifier": "", "outcome": "0:1, 0:2 or 0:3",
                 "probability": 0.174, "odds": 4.57}
        self.assertFalse(verifier._valid_lottery_fence_exception(
            record, final, {"eventId": self.EVENT}))


if __name__ == "__main__":
    unittest.main()
