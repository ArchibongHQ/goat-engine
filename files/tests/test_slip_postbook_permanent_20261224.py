"""24 Dec 2026 slip, checklist, postbooking and report replay.

The built board filled Three Odds and Enhanced through the
Oracle odds3 bridge, then later rebuild passes replaced the
stamped leg copies and booking removed every leg as a slip
definition failure. The report writer also dropped the fixture
coverage census. Booking kept a Lottery code and total while
recording no booked legs after reload mismatch, so slip merge,
book verify and postbooking coverage judged an empty record.
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import board_gate  # noqa: E402
import book_slips_api as booker  # noqa: E402
import build_report  # noqa: E402
import empty_majority_gate  # noqa: E402
import postbooking_quality  # noqa: E402
import run_checklist  # noqa: E402
import slip_builder  # noqa: E402
import slip_gate  # noqa: E402

CFG = json.load(open(os.path.join(FILES, "slips_config.json")))


def bridge_leg(event_id="e1"):
    return {
        "eventId": event_id, "home": "Home", "away": "Away",
        "market": "Double Chance", "market_id": "10",
        "specifier": "", "outcome": "Draw or Away",
        "odds": 1.34, "confidence": 73.8,
        "sourced_from": "oracle_odds3_bridge",
    }


class BridgeStampSurvival(unittest.TestCase):
    def test_exact_bridge_leg_restamped_replacement_not_authorised(self):
        original = bridge_leg()
        rebuilt = dict(original)
        rebuilt.pop("sourced_from")
        replacement = bridge_leg("e2")
        replacement.pop("sourced_from")
        built = {"three_odds": {
            "oracle_bridge": True,
            "oracle_bridge_leg_keys": [
                slip_builder._oracle_bridge_leg_key(original)],
            "legs": [rebuilt, replacement],
        }}
        slip_builder._restamp_oracle_bridge_legs(built)
        self.assertEqual(rebuilt["sourced_from"],
                         "oracle_odds3_bridge")
        self.assertNotIn("sourced_from", replacement)
        self.assertTrue(slip_gate.leg_definition_ok(
            "three_odds", rebuilt, CFG))
        self.assertFalse(slip_gate.leg_definition_ok(
            "three_odds", replacement, CFG))

    def test_both_halves_under_no_is_over_direction_yes_banned(self):
        # No means it is false that both halves stay under 1.5,
        # so at least one half has two or more goals. That is
        # over direction. Yes is the banned Under direction.
        self.assertFalse(board_gate._is_under_market(
            "Both Halves Under X.5", "No"))
        self.assertTrue(board_gate._is_under_market(
            "Both Halves Under X.5", "Yes"))

    def test_slips_document_carries_bridge_and_census_fields(self):
        leg = bridge_leg()
        built = {
            "three_odds": {
                "legs": [leg], "combined_odds": 1.34,
                "qualified": 3, "oracle_bridge": True,
                "oracle_bridge_leg_keys": [
                    slip_builder._oracle_bridge_leg_key(leg)],
            },
            "lottery_ticket": {
                "legs": [leg], "combined_odds": 1.34,
                "qualified": 1,
                "fixture_coverage": {
                    "selected": 2, "covered": 1, "no_bet": 0,
                    "uncovered": [{
                        "eventId": "e2", "reason": "thin_data"}]},
            },
        }
        doc = slip_builder.slips_document(built)
        self.assertEqual(doc["fixture_coverage"]["selected"], 2)
        row = next(r for r in doc["slips"]
                   if r["category"] == "three_odds")
        self.assertTrue(row["oracle_bridge"])
        self.assertEqual(row["qualified"], 3)
        self.assertEqual(
            row["legs"][0]["sourced_from"],
            "oracle_odds3_bridge")


class ReportEnvelopeAndSupport(unittest.TestCase):
    def test_report_globals_carry_census_and_support_line(self):
        census = {"selected": 2, "covered": 1,
                  "uncovered": [{"eventId": "e2",
                                 "reason": "thin_data"}]}
        built = {"lottery_ticket": {
            "legs": [], "fixture_coverage": census}}
        build_report._remember_slip_board_records(built)
        self.assertEqual(
            build_report.LAST_FIXTURE_COVERAGE, census)
        slips = [{
            "category": "three_odds", "legs": [
                {"gate_labels": ["audit_weakly_supported"]},
                {"gate_labels": ["audit_unverifiable"]},
                {"gate_labels": []},
            ]}]
        line = build_report._support_composition_line(slips)
        self.assertIn("Support composition", line)
        self.assertIn("1 weakly supported", line)
        self.assertIn("1 unverifiable", line)
        self.assertIn("1 with no support warning", line)
        self.assertIn("not described as verifier-supported", line)


class BookingRecordCompleteness(unittest.TestCase):
    def test_booked_leg_record_keeps_identity_and_bridge_stamp(self):
        chunk = [{
            "eventId": "e1", "_match": "Home v Away",
            "_market": "Double Chance", "_market_id": "10",
            "specifier": "", "_outcome": "Draw or Away",
            "outcomeId": "12", "odds": 1.34,
            "_analysed_odds": 1.34, "_confidence": 73.8,
            "sourced_from": "oracle_odds3_bridge",
            "gate_labels": ["audit_weakly_supported"],
        }]
        rows = booker._booked_leg_records(chunk)
        self.assertEqual(rows[0]["eventId"], "e1")
        self.assertEqual(rows[0]["bound_market"],
                         "Double Chance")
        self.assertEqual(rows[0]["sourced_from"],
                         "oracle_odds3_bridge")
        self.assertEqual(rows[0]["gate_labels"],
                         ["audit_weakly_supported"])


class ChecklistAndPostbooking(unittest.TestCase):
    def test_missing_census_on_current_board_fails(self):
        doc = {
            "empty_majority_gate": {
                "config_version":
                    empty_majority_gate.CONFIG_VERSION},
            "slips": [{"category": category, "legs": []}
                      for category in
                      empty_majority_gate.ACTIVE_CATEGORIES],
        }
        status, evidence = run_checklist.fixture_coverage_check(doc)
        self.assertEqual(status, "FAIL", evidence)

    def test_bound_triple_uses_proven_market_alias(self):
        booked = {
            "bound_market": "Handicap 0:2",
            "bound_specifier": "hcp=0:2",
            "bound_outcome": "Away (0:2)",
        }
        slip = {
            "market": "Asian Handicap",
            "specifier": "hcp=0:2",
            "outcome": "Away (0:2)",
        }
        self.assertTrue(
            run_checklist.bound_triple_matches(booked, slip))

    def test_below_half_drop_reason_is_allowed(self):
        self.assertTrue(
            run_checklist.drop_reason_allowed("below_half_target"))

    def test_unverified_code_is_not_coded_or_covered(self):
        slips = {
            "empty_majority_gate": {
                "config_version":
                    empty_majority_gate.CONFIG_VERSION,
                "board_type": "main",
                "eligible_selection_count": 1,
                "lawful_pool": {}},
            "slips": [{
                "category": "lottery_ticket",
                "name": "Lottery ticket",
                "legs": [{"eventId": "e1"}],
                "combined_odds": 1.5,
            }],
        }
        booking = {"slips": {"Lottery ticket": {
            "category": "lottery_ticket", "code": "ABC123",
            "verified": False,
            "error": "reload mismatch after re-book",
            "totalOdds": 1.5,
            "booked_legs": [{"eventId": "e1",
                             "bound_odds": 1.5}],
        }}}
        result = postbooking_quality.assess_postbooking(
            slips, booking, {"verdicts": []}, "")
        self.assertFalse(result["passed"])
        self.assertTrue(any("unverified" in failure
                            for failure in result["failures"]),
                        result["failures"])
        self.assertEqual(result["metrics"]["unique_booked"], 0)
        coded = empty_majority_gate._booking_coded(booking)
        self.assertFalse(coded["lottery_ticket"])

    def test_display_name_categories_are_canonical(self):
        slips = {
            "empty_majority_gate": {
                "config_version":
                    empty_majority_gate.CONFIG_VERSION},
            "slips": [],
        }
        booking = {"slips": {
            "Singles Basket (separate codes) 01": {
                "code": None, "booked_legs": []},
            "Bold 10 (achieved 4.25 odds)": {
                "code": None, "booked_legs": []},
            "Long 100+ (achieved 8.51 odds)": {
                "code": None, "booked_legs": []},
        }}
        result = postbooking_quality.assess_postbooking(
            slips, booking, {"verdicts": []}, "")
        self.assertFalse(any("unknown category" in failure
                             for failure in result["failures"]),
                         result["failures"])


if __name__ == "__main__":
    unittest.main()
