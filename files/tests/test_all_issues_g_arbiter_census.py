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
        "covered": True,
        "exact_covered": True,
        "unstamped": False,
        "mismatched": False,
        "synthetic_only": False,
        "no_lawful_home": False,
    }
    base.update(over)
    return base


HASHES = {"verdicts_arbiter.json": "sha256:aaa",
          "slips_arbiter.json": "sha256:bbb",
          "arbiter_record.json": "sha256:ccc"}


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
            [row("sr:1", covered=False, exact_covered=False),
             row("sr:2", unstamped=True),
             row("sr:3", mismatched=True),
             row("sr:4", synthetic_only=True),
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
            [row("sr:1", exception={
                "exception_code": "signed_final_lottery_fence_exception",
                "event_id": "sr:1"})],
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

    def test_duplicate_and_missing_event_ids_skipped(self):
        doc = acr.fresh_census(
            [row("sr:1"), row("sr:1"), row(""), row(None), "bad"],
            "g", HASHES, True, True)
        self.assertEqual(doc["counts"]["finals"], 1)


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
            [row("sr:sel1", covered=False, exact_covered=False)],
            "gen-1", HASHES, True, True)
        result["arbiter_fresh_census"] = bad
        result["booking_allowed"] = True
        result["withheld"] = False
        self.assertFalse(producer.promotion_allowed(result, True))
        contract = producer.promotion_contract(result, True)
        self.assertIs(contract["canonical_promoted"], False)
        self.assertTrue(any(str(r).startswith("uncovered=")
                            for r in contract["promotion_blocked_reasons"]))


if __name__ == "__main__":
    unittest.main()
