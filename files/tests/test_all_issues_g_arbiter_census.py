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


if __name__ == "__main__":
    unittest.main()
