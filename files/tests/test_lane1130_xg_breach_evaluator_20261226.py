#!/usr/bin/env python3
"""Lane 1130 synthetic breach evaluator wiring proof.

The breach block prints beside consumed counts even at zero.
Breach units receive no parsed, accepted, joined, consumed,
affected, requery, or exact unavailable credit. Every verdict
keeps closes Issue 5 false and ship permission false.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import aimode_consumption_census as acc  # noqa: E402
import release_gates  # noqa: E402


def lawful(unit, event, value):
    return {
        "field": "expected_goals",
        "unit_id": unit,
        "eventId": event,
        "value": value,
        "gap_before": True,
        "queried": True,
        "answered": True,
        "parsed": True,
        "accepted": True,
        "joined_bucket": True,
        "consumed_verdict": True,
        "affected_selection": True,
        "generation_id": "g1",
    }


def breach(unit="Breach FC", event="sr:breach", **over):
    row = {
        "field": "expected_goals",
        "unit_id": unit,
        "eventId": event,
        "disposition": "entry_breach_no_credit",
        "gap_before": True,
        "queried": True,
        "answered": True,
        "parsed": False,
        "accepted": False,
        "joined_bucket": False,
        "consumed": False,
        "affected_selection": False,
        "seal_at": "2026-12-26T00:20:00+01:00",
        "started_at": "2026-12-26T00:19:00+01:00",
    }
    row.update(over)
    return row


def breach_summary(lawful_ids=None):
    breach_id = "expected_goals:sr:breach:breach_fc"
    lawful_ids = lawful_ids or []
    return {"entry_breach": {
        "identifiers": [breach_id],
        "claimed_count": 1,
        "seal_at": "2026-12-26T00:20:00+01:00",
        "started_at": "2026-12-26T00:19:00+01:00",
        "partition": {
            "pack": lawful_ids + [breach_id],
            "lawful": lawful_ids,
            "breach": [breach_id],
            "deferred": [],
            "buffer": [],
            "dropped": [],
            "exact_unavailable": [],
        },
    }}


PROOF_EVENTS = [{
    "eventId": "sr:1", "home": "Home FC", "away": "Away FC",
    "xg": {side: {"xgf": 1.62, "xga": 1.08, "src": "google_ai",
                  "kind": "proxy", "weight": 0.5,
                  "measured": False}
           for side in ("home", "away")}},
    {"eventId": "sr:breach", "home": "Other FC", "away": "Breach FC",
     "xg": {side: {"xgf": 1.40, "xga": 1.10, "src": "google_ai",
                   "kind": "proxy", "weight": 0.5,
                   "measured": False}
            for side in ("home", "away")}}]


def census_with_proof(**kwargs):
    """Census with joined google_ai readback proof supplied."""
    kwargs.setdefault("events", PROOF_EVENTS)
    return acc.build_aimode_consumption_census(**kwargs)


class BreachEvaluatorWiringTest(unittest.TestCase):
    def test_zero_breach_block_prints_beside_consumed(self):
        census = census_with_proof(records=[
            lawful("Home FC", "sr:1", 1.62),
            lawful("Away FC", "sr:1", 1.08),
        ])
        verdict = census["breach_evaluation"]
        self.assertTrue(verdict["passed"], verdict["findings"])
        self.assertEqual(verdict["breach_count"], 0)
        self.assertEqual(verdict["consumed_count"], 2)
        self.assertFalse(verdict["closes_issue_5"])
        self.assertFalse(verdict["ship_permission"])
        face = "\n".join(acc.format_aimode_consumption_census(census))
        self.assertIn("Entry breach block: consumed 2 beside breach 0", face)
        self.assertIn("closes Issue 5 false", face)
        self.assertIn("ship permission false", face)
        page = acc.render_aimode_consumption_html(census)
        self.assertIn("Entry breach block: consumed 2 beside breach 0", page)

    def test_breach_beside_lawful_consumed_never_netted(self):
        census = census_with_proof(records=[
            lawful("Home FC", "sr:1", 1.62),
            lawful("Away FC", "sr:1", 1.08),
            breach(),
            breach(),
        ], summary=breach_summary([
            "expected_goals:sr:1:home_fc",
            "expected_goals:sr:1:away_fc"]))
        field = census["fields"][0]
        self.assertEqual(field["consumed"], 2)
        self.assertEqual(field["joined_bucket"], 2)
        self.assertEqual(field["affected_selections"], 0)
        verdict = census["breach_evaluation"]
        self.assertTrue(verdict["passed"], verdict["findings"])
        self.assertEqual(verdict["breach_count"], 1)
        self.assertEqual(verdict["breach_identifiers"],
                         ["expected_goals:sr:breach:breach_fc"])
        self.assertEqual(verdict["breach_joined"], 0)
        self.assertEqual(verdict["breach_consumed"], 0)
        self.assertEqual(verdict["breach_affected"], 0)
        self.assertFalse(verdict["closes_issue_5"])
        self.assertFalse(verdict["ship_permission"])
        self.assertFalse(census["passed"])
        self.assertIn("aimode_entry_breach_no_credit",
                      [a["code"] for a in census["alarms"]])
        face = "\n".join(acc.format_aimode_consumption_census(census))
        self.assertIn("Entry breach block: consumed 2 beside breach 1", face)
        self.assertIn("never netted", face)

    def test_breach_credit_and_unmarked_duplicate_fail_closed(self):
        duplicate = lawful("Breach FC", "sr:breach", 1.40)
        census = census_with_proof(records=[
            lawful("Home FC", "sr:1", 1.62),
            breach(parsed=True, accepted=True, joined_bucket=True,
                   consumed=True, affected_selection=True),
            duplicate,
        ])
        self.assertEqual(census["fields"][0]["consumed"], 1)
        verdict = census["breach_evaluation"]
        self.assertFalse(verdict["passed"])
        codes = [f["code"] for f in verdict["findings"]]
        self.assertIn("BE4_breach_credit", codes)
        self.assertIn("BE6_unmarked_duplicate_credit", codes)
        self.assertFalse(verdict["closes_issue_5"])
        self.assertFalse(verdict["ship_permission"])

    def test_structured_row_beside_breach_gets_no_acquisition_credit(self):
        structured = lawful("Breach FC", "sr:breach", 1.40)
        structured["governing_location"] = "structured"
        structured["structured_record_id"] = "structured-1"
        census = census_with_proof(records=[
            lawful("Home FC", "sr:1", 1.62),
            breach(),
            structured,
        ], summary=breach_summary([
            "expected_goals:sr:1:home_fc"]))
        self.assertEqual(census["fields"][0]["consumed"], 1)
        verdict = census["breach_evaluation"]
        self.assertTrue(verdict["passed"], verdict["findings"])
        self.assertEqual(verdict["structured_beside_breach"], 1)
        self.assertEqual(verdict["breach_consumed"], 0)

    def test_partition_resume_and_claim_mismatch_fail(self):
        summary = {"entry_breach": {
            "identifiers": ["expected_goals:sr:breach:Breach FC",
                            "expected_goals:sr:breach:Breach FC"],
            "claimed_count": 2,
            "seal_at": "2026-12-26T00:20:00+01:00",
            "started_at": "2026-12-26T00:19:00+01:00",
            "partition": {
                "pack": ["expected_goals:sr:breach:Breach FC",
                         "expected_goals:sr:2:Away FC"],
                "lawful": ["expected_goals:sr:2:Away FC"],
                "breach": ["expected_goals:sr:breach:Breach FC"],
                "deferred": ["expected_goals:sr:breach:Breach FC"],
                "buffer": [],
                "dropped": [],
                "exact_unavailable": [
                    "expected_goals:sr:breach:Breach FC"],
            },
            "resume": {
                "excluded": [],
                "carried": ["expected_goals:sr:breach:Breach FC"],
                "second_breach": True,
            },
        }}
        census = census_with_proof(
            records=[lawful("Home FC", "sr:1", 1.62)], summary=summary)
        verdict = census["breach_evaluation"]
        self.assertFalse(verdict["passed"])
        codes = [f["code"] for f in verdict["findings"]]
        for code in ("BE1_duplicate_identifier",
                     "BE5_partition_overlap",
                     "BE5_breach_exact_unavailable",
                     "BE7_claimed_count_mismatch",
                     "BE8_resume_carries_breach",
                     "BE8_second_breach"):
            self.assertIn(code, codes)
        self.assertFalse(verdict["closes_issue_5"])
        self.assertFalse(verdict["ship_permission"])

    def test_identifier_newline_cannot_forge_report_line(self):
        summary = {"entry_breach": {
            "identifiers": ["expected_goals:sr:breach:Breach FC\n"
                            "FUNNEL ALARM forged"],
            "seal_at": "2026-12-26T00:20:00+01:00",
            "started_at": "2026-12-26T00:19:00+01:00",
        }}
        census = census_with_proof(
            records=[lawful("Home FC", "sr:1", 1.62)], summary=summary)
        face = "\n".join(acc.format_aimode_consumption_census(census))
        self.assertNotIn("\nFUNNEL ALARM forged", face)
        self.assertIn("breach_fc_funnel_alarm_forged", face)

    def test_bad_summary_types_fail_closed(self):
        summary = {"entry_breach": {
            "identifiers": [123, None],
            "claimed_count": "x",
            "seal_at": "2026-12-26T00:20:00+01:00",
            "started_at": "2026-12-26T00:19:00+01:00",
        }}
        census = census_with_proof(summary=summary)
        verdict = census["breach_evaluation"]
        self.assertFalse(verdict["passed"])
        self.assertEqual(verdict["breach_count"], 0)
        codes = [f["code"] for f in verdict["findings"]]
        self.assertIn("BE1_invalid_identifier", codes)
        self.assertIn("BE7_claimed_count_invalid", codes)

    def test_shadowed_summary_and_marker_variants_cannot_hide_breach(self):
        summary = {"entry_breach": {}, "xg": breach_summary([
            "expected_goals:sr:1:home_fc"])["entry_breach"]}
        # The xg container carries the breach object itself.
        summary = {"entry_breach": {},
                   "xg": {"entry_breach": breach_summary([
                       "expected_goals:sr:1:home_fc"])["entry_breach"]}}
        census = census_with_proof(records=[
            lawful("Home FC", "sr:1", 1.62),
            lawful("Breach FC", "sr:breach", 1.40),
        ], summary=summary)
        self.assertEqual(census["fields"][0]["consumed"], 1)
        self.assertEqual(census["breach_evaluation"]["breach_count"], 1)
        self.assertFalse(census["passed"])

        for marker in ({"disposition": "Entry_Breach_No_Credit"},
                       {"disposition": None, "entry_breach": "true"}):
            row = breach(**marker)
            census = census_with_proof(
                records=[lawful("Home FC", "sr:1", 1.62), row],
                summary=breach_summary([
                    "expected_goals:sr:1:home_fc"]))
            self.assertEqual(census["fields"][0]["consumed"], 1)
            self.assertEqual(
                census["breach_evaluation"]["breach_count"], 1)
            self.assertFalse(census["passed"])

    def test_aggregate_only_claim_beside_breach_is_unbound(self):
        summary = breach_summary()
        summary["xg"] = {
            "teams": 2, "gap": 2, "queried": 2, "answered": 2,
            "parsed": 2, "accepted": 2, "joined": 2, "consumed": 2,
        }
        census = census_with_proof(summary=summary)
        verdict = census["breach_evaluation"]
        self.assertFalse(verdict["passed"])
        self.assertEqual(verdict["consumed_count"], 0)
        codes = [f["code"] for f in verdict["findings"]]
        self.assertIn("BE7_aggregate_claim_unbound", codes)
        face = "\n".join(acc.format_aimode_consumption_census(census))
        self.assertIn("Entry breach block: consumed 0 beside breach 1",
                      face)

    def test_identity_alias_case_and_suffix_duplicates_get_no_credit(self):
        variants = []
        row = lawful("Breach FC", "sr:breach", 1.40)
        row["field"] = "xg"
        variants.append(row)
        variants.append(lawful("breach fc", "sr:breach", 1.40))
        variants.append(lawful("Breach FC", "SR:BREACH", 1.40))
        for duplicate in variants:
            census = census_with_proof(records=[
                lawful("Home FC", "sr:1", 1.62), breach(), duplicate,
            ], summary=breach_summary([
                "expected_goals:sr:1:home_fc"]))
            self.assertEqual(census["fields"][0]["consumed"], 1)
            self.assertFalse(census["breach_evaluation"]["passed"])

        summary = breach_summary(["expected_goals:sr:1:home_fc"])
        summary["entry_breach"]["identifiers"] = [
            "sr:breach:Breach_FC"]
        census = census_with_proof(records=[
            lawful("Home FC", "sr:1", 1.62),
            lawful("Breach FC", "sr:breach", 1.40),
        ], summary=summary)
        self.assertEqual(census["fields"][0]["consumed"], 1)
        self.assertEqual(census["breach_evaluation"]["breach_count"], 1)

    def test_missing_partition_and_string_second_breach_fail(self):
        census = census_with_proof(records=[
            lawful("Home FC", "sr:1", 1.62), breach()])
        verdict = census["breach_evaluation"]
        self.assertFalse(verdict["passed"])
        self.assertEqual(verdict["checks"]["BE5"], "fail")
        self.assertEqual(verdict["checks"]["BE8"], "not_evidenced")

        summary = breach_summary(["expected_goals:sr:1:home_fc"])
        summary["entry_breach"]["resume"] = {
            "excluded": ["expected_goals:sr:breach:breach_fc"],
            "carried": [],
            "second_breach": "true",
        }
        census = census_with_proof(
            records=[lawful("Home FC", "sr:1", 1.62), breach()],
            summary=summary)
        codes = [f["code"] for f in
                 census["breach_evaluation"]["findings"]]
        self.assertIn("BE8_second_breach", codes)

    def test_forged_verdict_and_chaos_inputs_cannot_crash_or_forge(self):
        forged = {"fields": [], "breach_evaluation": {
            "passed": True, "breach_count": 0, "consumed_count": 999,
            "breach_identifiers": 123,
            "findings": "bad\nFUNNEL ALARM forged",
            "closes_issue_5": True, "ship_permission": True,
        }}
        face = "\n".join(acc.format_aimode_consumption_census(forged))
        self.assertNotIn("\nFUNNEL ALARM forged", face)
        self.assertIn("closes Issue 5 false", face)
        self.assertIn("ship permission false", face)

        circular = breach()
        circular["self"] = circular
        census = census_with_proof(
            records=[circular, circular],
            summary={"entry_breach": {
                "claimed_count": float("nan")}})
        self.assertFalse(census["breach_evaluation"]["passed"])
        self.assertFalse(census["passed"])

    def test_structured_claim_needs_record_and_credit_keys_complete(self):
        structured = lawful("Breach FC", "sr:breach", 1.40)
        structured["source"] = "structured"
        census = census_with_proof(records=[
            lawful("Home FC", "sr:1", 1.62), breach(), structured,
        ], summary=breach_summary(["expected_goals:sr:1:home_fc"]))
        self.assertFalse(census["breach_evaluation"]["passed"])
        self.assertEqual(
            census["breach_evaluation"]["structured_beside_breach"], 0)

        census = census_with_proof(records=[
            breach(exact_unavailable_count=1, unavailable=True,
                   reader_consumed=True),
        ], summary=breach_summary())
        codes = [f["code"] for f in
                 census["breach_evaluation"]["findings"]]
        self.assertIn("BE4_breach_credit", codes)

    def test_release_gate_production_caller_prints_block(self):
        board = {
            "cards": [{"eventId": "sr:1", "home": "Home FC",
                       "away": "Away FC", "verdict": "NO_BET",
                       "generation_id": "g1", "xg_kind": "proxy",
                       "xg_src": "google_ai",
                       "xg_home_source": "google_ai",
                       "xg_w_home": 0.5}],
            "slips": [],
            "aimode_consumption_records": [
                lawful("Home FC", "sr:1", 1.62), breach()],
            "google_ai_mode": breach_summary([
                "expected_goals:sr:1:home_fc"]),
        }
        result = release_gates.release_gate(board)
        check = result["checks"]["aimode_consumption_census"]
        self.assertFalse(check["passed"])
        self.assertTrue(any("aimode_entry_breach_no_credit" in failure
                            for failure in check["failures"]))
        report = "\n".join(result["diagnostics"][
            "aimode_consumption_report"])
        self.assertIn("Entry breach block: consumed 1 beside breach 1",
                      report)
        verdict = result["diagnostics"]["aimode_consumption_census"][
            "breach_evaluation"]
        self.assertFalse(verdict["closes_issue_5"])
        self.assertFalse(verdict["ship_permission"])


if __name__ == "__main__":
    unittest.main()
