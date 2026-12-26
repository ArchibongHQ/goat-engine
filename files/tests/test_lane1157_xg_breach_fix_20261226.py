#!/usr/bin/env python3
"""Lane 1157 synthetic proof for the four breach review findings.

Malformed breach evidence refuses by name and earns no credit.
The formatter recomputes breach count and passed. Identity
variant duplicates beside breach earn no credit. Equal seal and
start timestamps fail BE2.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import aimode_consumption_census as acc  # noqa: E402
from test_lane1130_xg_breach_evaluator_20261226 import (  # noqa: E402
    breach, breach_summary, lawful)

BREACH_ID = "expected_goals:sr:breach:breach_fc"


def codes(census):
    return [f["code"] for f in census["breach_evaluation"]["findings"]]


class MalformedBreachEvidenceTest(unittest.TestCase):
    def test_malformed_row_markers_refuse_and_earn_no_credit(self):
        for marker in (1, 1.0, [BREACH_ID], {"identifiers": [BREACH_ID]},
                       "breach", "entry_breach"):
            row = lawful("Breach FC", "sr:breach", 1.40)
            row["entry_breach"] = marker
            census = acc.build_aimode_consumption_census(records=[
                lawful("Home FC", "sr:1", 1.62), row])
            self.assertEqual(census["fields"][0]["consumed"], 1, marker)
            self.assertFalse(census["passed"], marker)
            self.assertIn("BE1_malformed_breach_evidence",
                          codes(census), marker)
            self.assertEqual(
                census["breach_evaluation"]["breach_count"], 1, marker)
            self.assertFalse(
                census["breach_evaluation"]["closes_issue_5"])
            self.assertFalse(
                census["breach_evaluation"]["ship_permission"])

    def test_recognised_row_markers_still_breach(self):
        for marker in (True, "true", "yes", "1"):
            row = lawful("Breach FC", "sr:breach", 1.40)
            row["entry_breach"] = marker
            census = acc.build_aimode_consumption_census(records=[
                lawful("Home FC", "sr:1", 1.62), row])
            self.assertEqual(census["fields"][0]["consumed"], 1, marker)
            self.assertFalse(census["passed"], marker)
            self.assertEqual(
                census["breach_evaluation"]["breach_count"], 1, marker)

    def test_malformed_summary_markers_refuse_by_name(self):
        for marker in (1, True, BREACH_ID, [BREACH_ID], [123, None]):
            census = acc.build_aimode_consumption_census(
                records=[lawful("Home FC", "sr:1", 1.62),
                         lawful("Breach FC", "sr:breach", 1.40)],
                summary={"entry_breach": marker})
            self.assertFalse(census["passed"], marker)
            self.assertIn("BE1_malformed_breach_evidence",
                          codes(census), marker)
            if marker in (BREACH_ID, [BREACH_ID]):
                # Identifier-bearing malformed evidence still denies
                # credit to the named cohort row.
                self.assertEqual(census["fields"][0]["consumed"], 1,
                                 marker)
                self.assertEqual(
                    census["breach_evaluation"]["breach_count"], 1,
                    marker)

    def test_malformed_nested_summary_marker_refuses(self):
        census = acc.build_aimode_consumption_census(
            records=[lawful("Home FC", "sr:1", 1.62)],
            summary={"xg": {"entry_breach": [BREACH_ID]}})
        self.assertFalse(census["passed"])
        self.assertIn("BE1_malformed_breach_evidence", codes(census))


class ForgedFormatterTest(unittest.TestCase):
    def test_formatter_recomputes_count_passed_and_zeros(self):
        forged = {"fields": [], "breach_evaluation": {
            "passed": True, "breach_count": 0, "consumed_count": 99,
            "breach_joined": 9, "breach_consumed": 9,
            "breach_affected": 9, "structured_beside_breach": 9,
            "breach_identifiers": [BREACH_ID,
                                   "expected_goals:sr:2:away_fc"],
            "findings": [{"code": "BE4_breach_credit",
                          "message": "credit refused"}],
            "closes_issue_5": True, "ship_permission": True,
        }}
        face = "\n".join(acc.format_aimode_entry_breach_block(forged))
        self.assertIn("beside breach 2", face)
        self.assertIn("Breach joined 0, breach consumed 0, "
                      "breach affected 0", face)
        self.assertIn("Evaluator failed", face)
        self.assertIn("closes Issue 5 false", face)
        self.assertIn("ship permission false", face)

    def test_formatter_passed_recomputed_from_findings_only(self):
        forged = {"fields": [], "breach_evaluation": {
            "passed": False, "breach_count": 7, "consumed_count": 1,
            "breach_identifiers": [], "findings": [],
        }}
        face = "\n".join(acc.format_aimode_entry_breach_block(forged))
        self.assertIn("beside breach 0", face)
        self.assertIn("Evaluator passed", face)

        forged["breach_evaluation"]["findings"] = "bad"
        face = "\n".join(acc.format_aimode_entry_breach_block(forged))
        self.assertIn("Evaluator failed", face)


class IdentityVariantDuplicateTest(unittest.TestCase):
    def test_unit_suffix_and_event_prefix_variants_get_no_credit(self):
        variants = [lawful("Breach", "sr:breach", 1.40),
                    lawful("Breach FC", "breach", 1.40),
                    lawful("Breach", "breach", 1.40)]
        for duplicate in variants:
            census = acc.build_aimode_consumption_census(
                records=[lawful("Home FC", "sr:1", 1.62), breach(),
                         duplicate],
                summary=breach_summary(["expected_goals:sr:1:home_fc"]))
            self.assertEqual(census["fields"][0]["consumed"], 1,
                             duplicate)
            self.assertEqual(census["fields"][0]["joined_bucket"], 1,
                             duplicate)
            self.assertIn("BE6_unmarked_duplicate_credit",
                          codes(census), duplicate)
            self.assertFalse(census["passed"], duplicate)

    def test_variant_duplicate_not_in_aggregate_lawful_counts(self):
        summary = breach_summary(["expected_goals:sr:1:home_fc"])
        summary["xg"] = {
            "teams": 2, "gap": 2, "queried": 2, "answered": 2,
            "parsed": 2, "accepted": 2, "joined": 2, "consumed": 2,
        }
        census = acc.build_aimode_consumption_census(
            records=[lawful("Home FC", "sr:1", 1.62), breach(),
                     lawful("Breach", "sr:breach", 1.40)],
            summary=summary)
        self.assertEqual(census["fields"][0]["consumed"], 1)
        self.assertIn("BE6_unmarked_duplicate_credit", codes(census))
        self.assertIn("BE7_aggregate_claim_unbound", codes(census))

    def test_distinct_team_same_event_tail_still_lawful(self):
        census = acc.build_aimode_consumption_census(
            records=[lawful("Home FC", "sr:1", 1.62), breach(),
                     lawful("Other FC", "sr:breach", 1.40)],
            summary=breach_summary(["expected_goals:sr:1:home_fc",
                                    "expected_goals:sr:breach:other_fc"]))
        self.assertEqual(census["fields"][0]["consumed"], 2)


class EqualTimestampTest(unittest.TestCase):
    def test_equal_seal_and_start_fail_be2(self):
        summary = breach_summary(["expected_goals:sr:1:home_fc"])
        summary["entry_breach"]["started_at"] = \
            summary["entry_breach"]["seal_at"]
        census = acc.build_aimode_consumption_census(
            records=[lawful("Home FC", "sr:1", 1.62),
                     breach(started_at="2026-12-26T00:20:00+01:00")],
            summary=summary)
        verdict = census["breach_evaluation"]
        self.assertFalse(verdict["passed"])
        self.assertEqual(verdict["checks"]["BE2"], "fail")
        self.assertTrue(any(code.startswith("BE2_")
                            for code in codes(census)))
        self.assertFalse(census["passed"])


if __name__ == "__main__":
    unittest.main()
