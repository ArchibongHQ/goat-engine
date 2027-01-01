"""Failing-first exact census identity regressions, 1 Jan 2027.

Each census row carries market, specifier, outcome, identity
hash, claiming categories, exact claim count and variant
identities. Duplicates and alias disagreement fault by name.
Forged exact_covered cannot recount clean. Artefact hashes are
separate named hashes. Exclusions list event identities.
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
import arbiter_producer as producer

HASHES = {"verdicts": "sha256:aaa", "slips": "sha256:bbb",
          "signed_finals": "sha256:ccc"}
EVENT = "sr:match:1"
FINAL = {"event_id": EVENT, "market": "Over/Under",
         "specifier": "total=1.5", "outcome": "Over 1.5"}
LEG = {"eventId": EVENT, "market": "Over/Under",
       "specifier": "total=1.5", "outcome": "Over 1.5"}
VARIANT = {"eventId": EVENT, "market": "Both Teams To Score",
           "specifier": "", "outcome": "Yes"}


def census_row(**over):
    base = dict(FINAL)
    base.update({
        "covered": True, "exact_covered": True,
        "unstamped": False, "mismatched": False,
        "synthetic_only": False, "no_lawful_home": False,
        "claiming_categories": ["steady_5"],
        "exact_claim_count": 1, "variant_identities": []})
    base.update(over)
    return base


class RowIdentityTests(unittest.TestCase):
    def test_row_carries_identity_fields_and_hash(self):
        doc = acr.fresh_census([census_row()], "gen-1", HASHES,
                               True, True)
        row = doc["rows"][0]
        self.assertEqual(row["market"], "Over/Under")
        self.assertEqual(row["specifier"], "total=1.5")
        self.assertEqual(row["outcome"], "Over 1.5")
        self.assertEqual(row["identity_hash"],
                         acr.identity_hash(FINAL))
        self.assertEqual(row["claiming_categories"], ["steady_5"])
        self.assertEqual(row["exact_claim_count"], 1)
        self.assertEqual(row["variant_identities"], [])
        self.assertTrue(acr.recount_census(doc)["ok"])
        self.assertEqual(acr.withholding_reasons(doc), [])

    def test_identity_hash_ignores_odds_and_decimal_spelling(self):
        other = dict(FINAL, specifier="total=1.50", odds=9.99)
        self.assertEqual(acr.identity_hash(FINAL),
                         acr.identity_hash(other))
        changed = dict(FINAL, outcome="Under 1.5")
        self.assertNotEqual(acr.identity_hash(FINAL),
                            acr.identity_hash(changed))

    def test_duplicate_signed_finals_fault_and_stay_counted(self):
        doc = acr.fresh_census(
            [census_row(), census_row()], "gen-1", HASHES,
            True, True)
        self.assertEqual(doc["counts"]["finals"], 2)
        self.assertEqual(doc["counts"]["duplicate_finals"], 1)
        self.assertTrue(doc["withheld"])
        self.assertTrue(any(
            r.startswith("duplicate_signed_final:%s" % EVENT)
            for r in acr.withholding_reasons(doc)),
            acr.withholding_reasons(doc))

    def test_forged_exact_covered_flag_refuses_recount(self):
        doc = acr.fresh_census(
            [census_row(covered=True, exact_covered=False,
                        claiming_categories=[],
                        exact_claim_count=0,
                        variant_identities=[dict(VARIANT)])],
            "gen-1", HASHES, True, True)
        forged = copy.deepcopy(doc)
        forged["rows"][0]["exact_covered"] = True
        forged["counts"]["exact_covered"] = 1
        forged["census_hash"] = acr.census_hash(forged)
        check = acr.recount_census(forged)
        self.assertFalse(check["ok"], check)
        self.assertTrue(any("exact_covered" in m
                            for m in check["mismatches"]))

    def test_forged_consistent_claim_refuses_against_sources(self):
        doc = acr.fresh_census([census_row()], "gen-1", HASHES,
                               True, True)
        slips = {"steady_5": {"legs": [dict(VARIANT)]}}
        check = acr.recount_census(
            doc, signed_finals=[dict(FINAL)], slips=slips)
        self.assertFalse(check["ok"], check)
        self.assertTrue(any("exact_covered" in m
                            for m in check["mismatches"]))

    def test_derive_rows_claims_and_variants(self):
        slips = {"steady_5": {"legs": [dict(LEG), dict(VARIANT)]},
                 "goal_rush": {"legs": [dict(LEG)]}}
        rows = acr.derive_rows([dict(FINAL)], slips)
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertTrue(row["covered"])
        self.assertTrue(row["exact_covered"])
        self.assertEqual(row["claiming_categories"],
                         ["goal_rush", "steady_5"])
        self.assertEqual(row["exact_claim_count"], 2)
        self.assertEqual(len(row["variant_identities"]), 1)
        self.assertEqual(
            row["variant_identities"][0]["market"],
            "Both Teams To Score")


def producer_result(**over):
    result = {
        "fixtures": [{"event_id": EVENT, "final_pick": {
            "event_id": EVENT, "market": "Over/Under",
            "specifier": "total=1.5", "outcome": "Over 1.5",
            "odds": 1.40, "chosen_engine": "goat"}}],
        "reconciliation": {"category_population": {
            "fixture_covered_event_ids": [EVENT],
            "exact_covered_event_ids": [EVENT],
            "synthetic_only_event_ids": [],
            "exact_named_exceptions": []}},
        "repository_slips": {"categories": {
            "steady_5": {"legs": [dict(LEG)]}}},
        "_canonical_slips_document": {
            "generation_id": "2027-01-01-main-test"},
        "booking_allowed": True, "withheld": False}
    result.update(over)
    return result


APPLIED = [{"eventId": EVENT, "verdict": "SELECTION",
            "market": "Over/Under", "specifier": "total=1.5",
            "outcome": "Over 1.5"}]


class ProducerIdentityTests(unittest.TestCase):
    def test_producer_row_identity_and_named_hashes(self):
        census = producer.fresh_census_from_result(
            producer_result(), applied=copy.deepcopy(APPLIED))
        row = census["rows"][0]
        self.assertEqual(row["market"], "Over/Under")
        self.assertEqual(row["outcome"], "Over 1.5")
        self.assertTrue(row["identity_hash"].startswith("sha256:"))
        self.assertEqual(row["claiming_categories"], ["steady_5"])
        self.assertEqual(row["exact_claim_count"], 1)
        self.assertEqual(set(census["artefact_hashes"]),
                         {"verdicts", "slips", "signed_finals"})
        self.assertEqual(census["withholding_reasons"], [],
                         census["withholding_reasons"])
        self.assertTrue(census["recount"]["ok"],
                        census["recount"]["mismatches"])

    def test_duplicate_applied_rows_fault_by_name(self):
        census = producer.fresh_census_from_result(
            producer_result(),
            applied=copy.deepcopy(APPLIED) * 2)
        self.assertTrue(any(
            r.startswith("duplicate_applied_row:%s" % EVENT)
            for r in census["withholding_reasons"]),
            census["withholding_reasons"])
        self.assertFalse(census["booking_allowed"])
        self.assertTrue(census["withheld"])

    def test_event_alias_disagreement_faults_by_name(self):
        applied = copy.deepcopy(APPLIED)
        applied[0]["event_id"] = "sr:match:other"
        census = producer.fresh_census_from_result(
            producer_result(), applied=applied)
        self.assertTrue(any(
            r.startswith("event_identity_disagreement:")
            for r in census["withholding_reasons"]),
            census["withholding_reasons"])
        self.assertFalse(census["booking_allowed"])

    def test_exclusions_list_event_identities(self):
        result = producer_result(
            buffer_excluded_event_ids=["sr:match:buffer"])
        result["fixtures"].append({
            "event_id": "sr:match:buffer",
            "final_pick": {"event_id": "sr:match:buffer",
                           "market": "Over/Under",
                           "specifier": "", "outcome": "Over 1.5",
                           "odds": 1.4, "chosen_engine": "goat"}})
        result["fixtures"].append({
            "event_id": "sr:match:nobet",
            "final_pick": {"event_id": "sr:match:nobet",
                           "market": "Over/Under",
                           "specifier": "", "outcome": "Over 1.5",
                           "odds": 1.4, "chosen_engine": "goat"}})
        applied = copy.deepcopy(APPLIED) + [{
            "eventId": "sr:match:nobet", "verdict": "NO_BET"}]
        census = producer.fresh_census_from_result(
            result, applied=applied)
        self.assertEqual(census["skipped_buffer_event_ids"],
                         ["sr:match:buffer"])
        self.assertEqual(census["skipped_no_bet_event_ids"],
                         ["sr:match:nobet"])
        self.assertEqual(census["skipped_buffer_finals"], 1)
        self.assertEqual(census["skipped_no_bet_finals"], 1)

    def test_population_flag_alone_cannot_claim_exact(self):
        result = producer_result()
        result["repository_slips"] = {"categories": {
            "steady_5": {"legs": [dict(VARIANT)]}}}
        census = producer.fresh_census_from_result(
            result, applied=copy.deepcopy(APPLIED))
        row = census["rows"][0]
        self.assertFalse(row["exact_covered"])
        self.assertEqual(row["exact_claim_count"], 0)
        self.assertEqual(row["claiming_categories"], [])
        self.assertEqual(len(row["variant_identities"]), 1)
        self.assertTrue(census["withheld"])


if __name__ == "__main__":
    unittest.main()
