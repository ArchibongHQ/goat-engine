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

HASHES = {"verdicts": "sha256:" + "a" * 64,
          "slips": "sha256:" + "b" * 64,
          "signed_finals": "sha256:" + "c" * 64}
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


class ReviewBlockTests(unittest.TestCase):
    """Fresh and security review blocks at head 3fd948f7."""

    def test_nonfinite_specifier_never_claims_exact(self):
        final = dict(FINAL, specifier="")
        leg = dict(LEG, specifier="total=nan")
        rows = acr.derive_rows([final],
                               {"steady_5": {"legs": [leg]}})
        self.assertFalse(rows[0]["exact_covered"])
        self.assertNotEqual(acr.identity_hash(final),
                            acr.identity_hash(leg))

    def test_disagreeing_slip_leg_never_claims(self):
        leg = dict(LEG, event_id="sr:match:other")
        rows = acr.derive_rows([dict(FINAL)],
                               {"steady_5": {"legs": [leg]}})
        self.assertFalse(rows[0]["exact_covered"])
        result = producer_result()
        result["repository_slips"]["categories"]["steady_5"][
            "legs"] = [leg]
        census = producer.fresh_census_from_result(
            result, applied=copy.deepcopy(APPLIED))
        self.assertTrue(any(
            r.startswith("event_identity_disagreement:")
            for r in census["withholding_reasons"]),
            census["withholding_reasons"])

    def test_blob_artefact_hashes_refuse_recount(self):
        doc = acr.fresh_census([census_row()], "gen-1",
                               {"blob": "sha256:" + "d" * 64},
                               True, True)
        self.assertFalse(acr.recount_census(doc)["ok"])
        doc = acr.fresh_census([census_row()], "gen-1",
                               {"verdicts": "not-a-hash",
                                "slips": "sha256:" + "b" * 64,
                                "signed_finals": "sha256:" + "c" * 64},
                               True, True)
        self.assertFalse(acr.recount_census(doc)["ok"])

    def test_blank_specifier_falls_through_to_book_as(self):
        row = dict(FINAL, specifier="",
                   bookAs={"market": "Over/Under",
                           "specifier": "total=1.5",
                           "outcome": "Over 1.5"})
        record = acr.identity_record(row)
        self.assertEqual(record["specifier"], "total=1.5")
        self.assertEqual(record["identity_hash"],
                         acr.identity_hash(FINAL))

    def test_variant_only_synthetic_flip_refuses(self):
        doc = acr.fresh_census(
            [census_row(exact_covered=False, claiming_categories=[],
                        exact_claim_count=0, synthetic_only=False,
                        variant_identities=[dict(VARIANT)])],
            "gen-1", HASHES, True, True)
        self.assertTrue(doc["withheld"])
        self.assertTrue(acr.withholding_reasons(doc))

    def test_exception_string_alone_refuses_recount(self):
        doc = acr.fresh_census([census_row()], "gen-1", HASHES,
                               True, True)
        forged = copy.deepcopy(doc)
        forged["rows"][0].update({
            "covered": False, "exact_covered": False,
            "claiming_categories": [], "exact_claim_count": 0,
            "exception": "signed_final_lottery_fence_exception"})
        forged["counts"].update({"covered": 0, "exact_covered": 0,
                                 "exceptions": 1})
        forged["exceptions"] = [
            "signed_final_lottery_fence_exception"]
        forged["census_hash"] = acr.census_hash(forged)
        self.assertFalse(acr.recount_census(forged)["ok"])

    def test_empty_census_refuses(self):
        doc = acr.fresh_census([], "gen-1", HASHES, True, True)
        self.assertTrue(doc["withheld"])
        self.assertTrue(acr.withholding_reasons(doc))

    def test_exclusion_lists_bound_by_hash(self):
        census = producer.fresh_census_from_result(
            producer_result(buffer_excluded_event_ids=[]),
            applied=copy.deepcopy(APPLIED))
        forged = copy.deepcopy(census)
        forged["skipped_buffer_event_ids"] = ["sr:match:hidden"]
        forged["skipped_buffer_finals"] = 1
        self.assertFalse(acr.recount_census(forged)["ok"])

    def test_gate_rederives_against_record_artefacts(self):
        result = producer_result()
        census = producer.fresh_census_from_result(
            result, applied=copy.deepcopy(APPLIED))
        result["arbiter_fresh_census"] = census
        result["generation_id"] = "2027-01-01-main-test"
        self.assertEqual(
            acr.fresh_census_result_reasons(result), [])
        forged = copy.deepcopy(result)
        forged["repository_slips"]["categories"]["steady_5"][
            "legs"] = [dict(VARIANT)]
        reasons = acr.fresh_census_result_reasons(forged)
        self.assertTrue(reasons, reasons)

    def test_variant_identity_tamper_refuses(self):
        doc = acr.fresh_census(
            [census_row(variant_identities=[
                dict(VARIANT, identity_hash="sha256:" + "e" * 64)])],
            "gen-1", HASHES, True, True)
        self.assertEqual(doc["counts"]["mismatched"], 1)
        self.assertTrue(doc["withheld"])
        self.assertTrue(acr.withholding_reasons(doc))

    def test_gate_skipped_forgery_and_source_missing_refuse(self):
        result = producer_result()
        census = producer.fresh_census_from_result(
            result, applied=copy.deepcopy(APPLIED))
        result["arbiter_fresh_census"] = census
        result["generation_id"] = "2027-01-01-main-test"
        # Lawful persisted shape: generation stamped after census.
        result["repository_slips"]["generation_id"] = \
            "2027-01-01-main-test"
        self.assertEqual(
            acr.fresh_census_result_reasons(result), [])
        forged = copy.deepcopy(result)
        forged["arbiter_fresh_census"]["skipped_buffer_event_ids"] = [EVENT]
        forged["arbiter_fresh_census"]["skipped_buffer_finals"] = 1
        forged["arbiter_fresh_census"]["census_hash"] = \
            acr.census_hash(forged["arbiter_fresh_census"])
        self.assertTrue(acr.fresh_census_result_reasons(forged))
        bare = {"generation_id": "2027-01-01-main-test",
                "arbiter_fresh_census": census}
        self.assertIn("census_source_missing",
                      acr.fresh_census_result_reasons(bare))

    def test_gate_exception_record_must_recompute(self):
        result = producer_result()
        census = producer.fresh_census_from_result(
            result, applied=copy.deepcopy(APPLIED))
        forged = copy.deepcopy(census)
        row = forged["rows"][0]
        row.update({
            "covered": False, "exact_covered": False,
            "claiming_categories": [], "exact_claim_count": 0,
            "exception": "signed_final_lottery_fence_exception",
            "exception_record": {
                "exception_code":
                    "signed_final_lottery_fence_exception",
                "event_id": EVENT,
                "exact_identity": dict(FINAL),
                "reasons": ["lottery_odds_out_of_band"]}})
        forged["counts"].update({"covered": 0, "exact_covered": 0,
                                 "exceptions": 1})
        forged["exceptions"] = [
            "signed_final_lottery_fence_exception"]
        forged["census_hash"] = acr.census_hash(forged)
        result["arbiter_fresh_census"] = forged
        result["generation_id"] = "2027-01-01-main-test"
        reasons = acr.fresh_census_result_reasons(result)
        self.assertTrue(any(r.startswith("exception_unproven")
                            for r in reasons), reasons)

    def test_gate_no_bet_self_proof_forgery_refuses(self):
        result = producer_result()
        census = producer.fresh_census_from_result(
            result, applied=copy.deepcopy(APPLIED))
        forged = copy.deepcopy(census)
        forged["rows"] = []
        forged["counts"] = {key: 0 for key in forged["counts"]}
        forged["skipped_no_bet_event_ids"] = [EVENT]
        forged["skipped_no_bet_finals"] = 1
        forged["skipped_no_bet_proof"] = [
            {"event_id": EVENT, "verdict": "NO_BET"}]
        forged["artefact_hashes"]["verdicts"] = \
            "sha256:" + "0" * 64
        forged["artefact_hashes"]["signed_finals"] = \
            acr.artefact_hash([])
        forged["census_hash"] = acr.census_hash(forged)
        result["arbiter_fresh_census"] = forged
        result["generation_id"] = "2027-01-01-main-test"
        reasons = acr.fresh_census_result_reasons(result)
        self.assertTrue(reasons)
        self.assertTrue(any(
            "skipped_exclusion_unproven" in r
            or "artefact_hashes:verdicts" in r for r in reasons),
            reasons)

    def test_gate_push_market_lawful_d37_exception_passes(self):
        final = {"event_id": EVENT, "market": "Draw No Bet",
                 "specifier": "", "outcome": "Home",
                 "odds": 3.0, "probability": 0.60,
                 "lower_bound_ev": -0.40, "lb_basis": "legacy",
                 "p_push": 0.10, "chosen_engine": "goat"}
        row = census_row(
            market="Draw No Bet", specifier="", outcome="Home",
            covered=False, exact_covered=False,
            claiming_categories=[], exact_claim_count=0,
            exception={
                "exception_code":
                    "signed_final_lottery_fence_exception",
                "event_id": EVENT,
                "exact_identity": {
                    "event_id": EVENT, "market": "Draw No Bet",
                    "specifier": "", "outcome": "Home"},
                "reasons": ["lottery_odds_out_of_band"]})
        slips = {"categories": {}}
        hashes = {
            "verdicts": acr.artefact_hash([]),
            "slips": acr.slips_artefact_hash(slips),
            "signed_finals": acr.artefact_hash([final])}
        census = acr.fresh_census(
            [row], "2027-01-01-main-test", hashes, True, True)
        result = {
            "generation_id": "2027-01-01-main-test",
            "fixtures": [{"event_id": EVENT,
                          "final_pick": final}],
            "repository_slips": slips,
            "applied_verdicts": [],
            "arbiter_fresh_census": census}
        self.assertEqual(
            acr.fresh_census_result_reasons(result), [])

    def test_non_string_alias_and_malformed_verdict_refuse(self):
        self.assertTrue(acr.alias_disagreement(
            {"eventId": 999, "event_id": EVENT}))
        result = producer_result()
        census = producer.fresh_census_from_result(
            result, applied=copy.deepcopy(APPLIED))
        result["arbiter_fresh_census"] = census
        result["generation_id"] = "2027-01-01-main-test"
        result["fixtures"][0]["final_pick"]["eventId"] = 999
        result["repository_slips"]["categories"]["steady_5"][
            "legs"][0]["eventId"] = 999
        self.assertTrue(acr.fresh_census_result_reasons(result))
        # Malformed selection spelling never proves a No bet skip.
        result = producer_result()
        census = producer.fresh_census_from_result(
            result, applied=[{"eventId": EVENT,
                              "verdict": "selection "}])
        result["arbiter_fresh_census"] = census
        result["generation_id"] = "2027-01-01-main-test"
        reasons = acr.fresh_census_result_reasons(result)
        self.assertTrue(any(
            "skipped_exclusion_unproven" in r for r in reasons),
            reasons)


if __name__ == "__main__":
    unittest.main()
