"""Release and census truth regressions, 24 Dec 2026.

Four defects withheld a board whose data had landed: the census
could not read the verdict expected-goals reader stamps, the
summary stage totals double-counted duplicate unit records, the
funnel census alarmed on categorical provenance being constant,
and the release gate called an audit stale when a fresh bound
swap-target audit judged the exact shipped leg.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import aimode_consumption_census as census
import funnel_census
import google_ai_mode
import release_gates
import slip_builder


class XgReaderStampTest(unittest.TestCase):
    def test_side_weight_stamp_proves_consumption(self):
        records = [{
            "field": "expected_goals", "eventId": "e1",
            "unit_id": "Home FC", "team": "Home FC",
            "denominator": 2, "gap_before": 1, "queried": 1,
            "answered": 1, "parsed": 1, "accepted": 1,
            "joined_bucket": 1, "consumed": 0, "value": 1.74,
            "still_missing_reason": "joined_reader_proof_missing",
        }, {
            "field": "expected_goals", "eventId": "e1",
            "unit_id": "Away FC", "team": "Away FC",
            "denominator": 2, "gap_before": 1, "queried": 1,
            "answered": 1, "parsed": 1, "accepted": 1,
            "joined_bucket": 1, "consumed": 0, "value": 1.40,
            "still_missing_reason": "joined_reader_proof_missing",
        }]
        verdicts = [{
            "eventId": "e1", "home": "Home FC", "away": "Away FC",
            "verdict": "SELECTION", "xg_kind": "real",
            "xg_src": "backfill_xg", "xg_source": "backfill_xg",
            "xg_pair_complete": True, "xg_w_home": 1.0,
            "xg_w_away": 0.0,
        }]
        out = census.build_aimode_consumption_census(
            records=records, verdicts=verdicts, events=[],
            slips=[], summary=None)
        field = [f for f in out["fields"]
                 if f["field"] == "expected_goals"][0]
        # Home side weight proves the home record consumed. The
        # away record has weight zero, so it stays defect missing.
        self.assertEqual(field["consumed"], 1)
        self.assertEqual(field["consumed_verdict"], 1)

    def test_summary_consumed_below_reader_proof_reconciles(self):
        records = [{
            "field": "expected_goals", "eventId": "e1",
            "unit_id": "Home FC", "team": "Home FC",
            "denominator": 2, "gap_before": 1, "queried": 1,
            "answered": 1, "parsed": 1, "accepted": 1,
            "joined_bucket": 1, "consumed": 0, "value": 1.74,
        }]
        verdicts = [{
            "eventId": "e1", "home": "Home FC", "away": "Away FC",
            "verdict": "SELECTION", "xg_kind": "real",
            "xg_src": "backfill_xg", "xg_w_home": 1.0,
            "xg_w_away": 0.0,
        }]
        summary = {"xg": {"census_counts": {
            "denominator": 2, "gap_before": 1, "queried": 1,
            "answered": 1, "parsed": 1, "accepted": 1,
            "joined_bucket": 1, "consumed": 0}}}
        out = census.build_aimode_consumption_census(
            records=records, verdicts=verdicts, events=[],
            slips=[], summary=summary)
        self.assertEqual(out["alarms"], [])

    def test_unmatched_fixture_referee_is_lawful(self):
        records = [{
            "field": "referee", "eventId": "gone",
            "unit_id": "gone", "denominator": 29,
            "gap_before": 1, "queried": 1, "answered": 1,
            "parsed": 1, "accepted": 0, "still_missing": 1,
            "still_missing_reason":
                "fixture_not_matched_to_acquired_list",
        }]
        out = census.build_aimode_consumption_census(
            records=records, verdicts=[], events=[], slips=[],
            summary=None)
        self.assertEqual(out["alarms"], [])


class StageTotalsDedupeTest(unittest.TestCase):
    def test_duplicate_unit_records_count_once(self):
        records = [
            {"field": "expected_goals", "eventId": "e1",
             "unit_id": "Home FC", "denominator": 58,
             "gap_before": 1, "queried": 1, "answered": 1,
             "parsed": 1, "accepted": 1, "joined_bucket": 1,
             "consumed": 0},
            {"field": "expected_goals", "eventId": "e1",
             "unit_id": "Home FC", "denominator": 58,
             "gap_before": 1, "queried": 1, "answered": 0,
             "parsed": 0, "accepted": 0, "joined_bucket": 0,
             "consumed": 0},
        ]
        totals = google_ai_mode._record_stage_totals(
            records, "expected_goals")
        self.assertEqual(totals["gap_before"], 1)
        self.assertEqual(totals["queried"], 1)
        self.assertEqual(totals["accepted"], 1)
        self.assertEqual(totals["denominator"], 58)


class FunnelConstantTest(unittest.TestCase):
    def test_categorical_provenance_constant_is_not_alarm(self):
        cards = []
        for i in range(12):
            cards.append({
                "eventId": "e%d" % i, "verdict": "SELECTION",
                "slip_eligible": True, "xg_kind": "real",
                "xg_source": "backfill_xg",
                "attack_rating": 1.0 + i * 0.1,
                "combined_xg": 2.0 + i * 0.1,
                "corner_lambda": 8.0 + i * 0.1,
            })
        out = funnel_census.build_funnel_census(
            {"cards": cards, "slips": []})
        codes = [a["code"] for a in out["alarms"]]
        self.assertNotIn("defining_field_constant", codes)

    def test_numeric_constant_still_alarms(self):
        cards = []
        for i in range(12):
            cards.append({
                "eventId": "e%d" % i, "verdict": "SELECTION",
                "slip_eligible": True, "xg_kind": "real",
                "xg_source": "backfill_xg",
                "attack_rating": 1.0,
                "combined_xg": 2.6,
                "corner_lambda": 9.5,
            })
        out = funnel_census.build_funnel_census(
            {"cards": cards, "slips": []})
        fields = [a.get("field") for a in out["alarms"]
                  if a["code"] == "defining_field_constant"]
        self.assertIn("attack_rating", fields)
        self.assertNotIn("xg_kind", fields)


class AuditStaleBoundTest(unittest.TestCase):
    def test_fresh_bound_swap_target_audit_is_not_stale(self):
        card = {
            "eventId": "e1", "market": "Double Chance",
            "specifier": "", "outcome": "Draw or Away",
            "odds": 1.01, "verdict": "SELECTION",
            "evidence_audit_stale": False,
            "goal_verifier": {
                "evidence_audit": {
                    "verdict": "UNVERIFIABLE",
                    "audited_market": "Double Chance",
                    "audited_specifier": "",
                    "audited_outcome": "Draw or Away",
                    "audited_odds": 1.02,
                    "evidence_stale": True,
                },
                "swap_target_audit": {
                    "verdict": "WEAKLY_SUPPORTED",
                    "audited_market": "Double Chance",
                    "audited_specifier": "",
                    "audited_outcome": "Draw or Away",
                    "audited_odds": 1.01,
                    "evidence_stale": False,
                },
            },
        }
        self.assertFalse(release_gates._audit_stale(card))

    def test_only_stale_audit_stays_stale(self):
        card = {
            "eventId": "e1", "market": "Double Chance",
            "specifier": "", "outcome": "Draw or Away",
            "odds": 1.01, "verdict": "SELECTION",
            "goal_verifier": {"evidence_audit": {
                "verdict": "WEAKLY_SUPPORTED",
                "audited_market": "Double Chance",
                "audited_specifier": "",
                "audited_outcome": "Draw or Away",
                "audited_odds": 1.02,
                "evidence_stale": True,
            }},
        }
        self.assertTrue(release_gates._audit_stale(card))


class SharedAuditMutationTest(unittest.TestCase):
    def test_alt_leg_normalise_never_corrupts_verdict_audits(self):
        verdict = {
            "eventId": "e1", "home": "Qalali Club",
            "away": "AL Budaiya", "market": "Double Chance",
            "specifier": "", "outcome": "Draw or Away",
            "odds": 1.01, "odds_age_hours": 1.0,
            "goal_verifier": {
                "evidence_audit": {
                    "verdict": "UNVERIFIABLE",
                    "verdict_before_downgrade": "SUPPORTED",
                    "audited_market": "Double Chance",
                    "audited_specifier": "",
                    "audited_outcome": "Draw or Away",
                    "audited_odds": 1.02,
                    "evidence_stale": True,
                },
                "swap_target_audit": {
                    "verdict": "WEAKLY_SUPPORTED",
                    "audited_market": "Double Chance",
                    "audited_specifier": "",
                    "audited_outcome": "Draw or Away",
                    "audited_odds": 1.01,
                    "evidence_stale": False,
                },
            },
        }
        leg = {
            "eventId": "e1", "home": "Qalali Club",
            "away": "AL Budaiya", "market": "Double Chance",
            "specifier": "", "outcome": "Draw or Away",
            "odds": 1.02, "raw_prob": 99.0,
            "implied_prob": 98.0,
        }
        slip_builder._leg_truth(leg, verdict)
        swap = verdict["goal_verifier"]["swap_target_audit"]
        self.assertEqual(swap["verdict"], "WEAKLY_SUPPORTED")
        self.assertFalse(swap["evidence_stale"])
        self.assertFalse(release_gates._audit_stale(verdict))


if __name__ == "__main__":
    unittest.main()
