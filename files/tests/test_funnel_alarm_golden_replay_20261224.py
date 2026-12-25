#!/usr/bin/env python3
"""Funnel alarm and Oracle golden replay (24 Dec 2026).

The uploaded Oracle board covered 47 of 47 headlined fixtures
while GOAT covered 34 of 48 selections, and release gate passed
every check. These tests pin the census alarm that would have
caught that before booking, and replay the golden counts so a
future fence that empties a category fails here first.
"""
import json
import os
import sys
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import funnel_census as fc  # noqa: E402
import release_gates as rg  # noqa: E402
import run_checklist as rc  # noqa: E402

FIXTURE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "fixtures",
    "oracle_golden_2026-12-24.json")


def cards(count, selections, eligible):
    rows = []
    for i in range(count):
        rows.append({
            "eventId": "sr:match:9600%04d" % i,
            "verdict": "SELECTION" if i < selections else "NO_BET",
            "slip_eligible": i < eligible,
            "market": "Over/Under", "specifier": "total=1.5",
            "outcome": "Over 1.5", "odds": 1.30,
            "xg_kind": "real" if i % 2 else "model",
            "attack_rating": 0.8 + i / 100.0,
            "combined_xg": 1.8 + i / 50.0,
        })
    return rows


def legs(start, count):
    return [{"eventId": "sr:match:9600%04d" % i}
            for i in range(start, start + count)]


def healthy_board():
    return {
        "cards": cards(20, 18, 18),
        "clean_qualified": 16,
        "oracle_card": {"families": {"goals": 5, "halves": 4}},
        "slips": [
            {"category": "three_odds", "legs": legs(0, 3),
             "qualified": 16},
            {"category": "halves_10", "legs": legs(3, 6),
             "qualified": 14,
             "note": "family pool: 14 candidate(s), "
                     "14 positive-edge best line(s)"},
            {"category": "overnight", "legs": [],
             "empty_reason": "no early selection on the "
                             "main board"},
        ],
    }


def golden():
    with open(FIXTURE, encoding="utf-8") as handle:
        return json.load(handle)


class GoldenReplayTests(unittest.TestCase):
    def test_reconciliation_54_against_56(self):
        data = golden()
        oracle, goat = data["oracle"], data["goat"]
        self.assertEqual(oracle["fixtures"], 54)
        self.assertEqual(goat["fixtures"], 56)
        self.assertEqual(
            goat["fixtures"] - oracle["fixtures"],
            len(goat["extra_early_fixtures"]))
        self.assertEqual(
            oracle["main_selections"]
            + oracle["nonsenior_selections"],
            oracle["headlined"])
        self.assertEqual(
            oracle["headlined"] + oracle["no_selection"],
            oracle["fixtures"])

    def test_coverage_floor_and_agreement(self):
        data = golden()
        oracle, goat = data["oracle"], data["goat"]
        self.assertEqual(oracle["covered_headlined"],
                         oracle["headlined"])
        self.assertLess(
            goat["covered_selected"] / goat["selections"],
            oracle["covered_headlined"] / oracle["headlined"])
        self.assertEqual(data["agreement"]["family_agree"], 15)
        self.assertEqual(data["agreement"]["both_selected"], 42)

    def test_oracle_fields_non_constant_goat_fields_dead(self):
        data = golden()
        for rec in data["oracle"]["consumed_fields"].values():
            self.assertEqual(rec["present"], rec["total"])
            self.assertGreater(rec["unique"], 1)
        goat_fields = data["goat"]["consumed_fields"]
        self.assertEqual(goat_fields["xg_kind"]["present"], 0)
        self.assertEqual(goat_fields["attack_rating"]["unique"], 1)
        self.assertEqual(goat_fields["combined_xg"]["unique"], 1)


class FunnelAlarmTests(unittest.TestCase):
    def test_healthy_board_no_alarm(self):
        census = fc.build_funnel_census(healthy_board())
        self.assertEqual(census["alarms"], [])
        self.assertTrue(census["passed"])
        self.assertEqual(census["seams"]["clean_qualified"], 16)
        self.assertIn("no alarm",
                      fc.format_funnel_census(census)[-1])

    def test_today_shaped_board_alarms_every_class(self):
        data = golden()
        board = {
            "cards": cards(56, 48, 46),
            "clean_qualified": data["goat"]["clean_qualified"],
            "oracle_card": {"families": data["oracle"]["families"]},
            "consumed_fields": data["goat"]["consumed_fields"],
            "ship_with_fail_reason": "Data gaps only, named.",
            "slips": [
                {"category": "three_odds", "legs": [],
                 "qualified": 6,
                 "empty_reason": "band unreachable: no clean "
                                 "combination reaches 3.00"},
                {"category": "corners_10", "legs": [],
                 "qualified": 0,
                 "empty_reason": "0 candidate leg(s): no "
                                 "market was offered on the "
                                 "acquired payload"},
                {"category": "xg_10", "legs": [],
                 "empty_reason": "0 of 56 fixtures with xG "
                                 "values"},
                {"category": "mystery", "legs": [],
                 "empty_reason": "builder felt like it"},
                {"category": "halves_10", "legs": legs(0, 8),
                 "qualified": 19,
                 "note": "family pool: 8 candidate(s) against "
                         "22 positive-edge best line(s)"},
            ],
        }
        # Cards carry live xg stamps in the helper. The explicit
        # consumed_fields input is the judged record, matching
        # the golden day where the feed was dead.
        census = fc.build_funnel_census(board)
        codes = {entry["code"] for entry in census["alarms"]}
        self.assertIn("clean_survival_below_half", codes)
        self.assertIn("oracle_fills_goat_empty", codes)
        self.assertIn("defect_empty_category", codes)
        self.assertIn("empty_without_lawful_reason", codes)
        self.assertIn("pool_blind_to_priced_legs", codes)
        self.assertIn("defining_field_zero", codes)
        self.assertIn("defining_field_constant", codes)
        self.assertFalse(census["passed"])
        gate = rg.release_gate(board)
        self.assertFalse(gate["checks"]["funnel_census"]["passed"])
        self.assertFalse(gate["passed"])
        self.assertEqual(
            gate["diagnostics"]["funnel_census"]["seams"]
            ["fixtures"], 56)

    def test_suspended_dead_feed_is_warning_not_alarm(self):
        board = healthy_board()
        board["consumed_fields"] = {
            "xg_kind": {"present": 0, "total": 20, "unique": 0}}
        board["slips"].append({
            "category": "xg_10", "legs": [], "suspended": True,
            "empty_reason": "suspended: xG feed failure, "
                            "zero of twenty fixtures covered"})
        census = fc.build_funnel_census(board)
        self.assertEqual(census["alarms"], [])
        self.assertTrue(any(
            entry["code"] == "defining_field_zero"
            for entry in census["warnings"]))

    def test_oracle_card_derived_from_arbiter_stamps(self):
        board = healthy_board()
        del board["oracle_card"]
        board["cards"][0]["arbiter"] = {"oracle_pick": {
            "market_name": "Over/Under", "outcome": "Over 2.5"}}
        board["slips"][0] = {
            "category": "three_odds", "legs": [], "qualified": 4,
            "empty_reason": "band unreachable"}
        census = fc.build_funnel_census(board)
        self.assertEqual(census["oracle_families"].get("goals"), 1)
        self.assertTrue(any(
            entry["code"] == "oracle_fills_goat_empty"
            for entry in census["alarms"]))

    def test_identical_duplicate_and_suspended_xg_do_not_alarm(self):
        # Regression 24 Dec 2026 release gate: Enhanced empty as
        # an identical leg set already booked as Three Odds is a
        # duplicate, not a collapse. An xG category suspended
        # with its feed failure printed is a named gap warning.
        board = healthy_board()
        board["slips"][0] = {
            "category": "three_odds_enhanced", "legs": [],
            "qualified": 13,
            "empty_reason": "13 qualified leg(s) but 0 shipped: "
                            "identical leg set to three_odds, not "
                            "booked separately"}
        board["slips"].append({
            "category": "xg_10", "legs": [], "qualified": 0,
            "empty_reason": "0/56 fixtures with xG values; "
                            "category suspended with feed failure "
                            "printed, expected goals unavailable "
                            "named gap"})
        census = fc.build_funnel_census(board)
        codes = [entry["code"] for entry in census["alarms"]]
        self.assertNotIn("oracle_fills_goat_empty", codes)
        self.assertNotIn("defect_empty_category", codes)

    def test_nonsenior_stale_odds_reason_is_named_defect(self):
        # Lane 185 replay: nonsenior had two qualified legs,
        # both excluded because their odds were stale with no
        # reprice. That is a true named defect reason. It must
        # keep alarming, and it must not be misreported as an
        # empty category with no reason at all.
        board = healthy_board()
        board["slips"].append({
            "category": "nonsenior", "legs": [],
            "qualified": 2,
            "empty_reason": "2 qualified leg(s) but 0 shipped: "
                            "exclusions: "
                            "odds_stale_no_reprice=2; ships "
                            "empty, never padded"})
        census = fc.build_funnel_census(board)
        nonsenior = [entry for entry in census["alarms"]
                     if entry.get("category") == "nonsenior"]
        self.assertEqual(
            [entry["code"] for entry in nonsenior],
            ["defect_empty_category"])
        self.assertIn("odds_stale_no_reprice",
                      nonsenior[0]["message"])
        category = [row for row in census["categories"]
                    if row["category"] == "nonsenior"][0]
        self.assertIn("odds_stale_no_reprice",
                      category["empty_reason"])

    def test_empty_reason_propagates_from_exclusions(self):
        board = healthy_board()
        board["slips"].append({
            "category": "nonsenior", "legs": [],
            "qualified": 2,
            "empty_reason": "2 qualified leg(s) but 0 shipped",
            "exclusions": [
                {"eventId": "sr:match:1",
                 "reason": "odds_stale_no_reprice"},
                {"eventId": "sr:match:2",
                 "reason": "odds_stale_no_reprice"}]})
        census = fc.build_funnel_census(board)
        category = [row for row in census["categories"]
                    if row["category"] == "nonsenior"][0]
        self.assertIn("odds_stale_no_reprice=2",
                      category["empty_reason"])
        self.assertTrue(any(
            entry.get("category") == "nonsenior"
            and entry["code"] == "defect_empty_category"
            for entry in census["alarms"]))

    def test_malformed_exclusion_counts_never_false_alarm(self):
        # Lane 187, lane 186 finding 6: zero, negative,
        # boolean and non-integer exclusion counts are not
        # evidence that a leg was excluded. They are named as
        # malformed on the category record and never render
        # into the empty reason as a defect.
        board = healthy_board()
        board["slips"].append({
            "category": "nonsenior", "legs": [],
            "qualified": 0,
            "empty_reason": "no nonsenior selection qualified "
                            "on the main board",
            "exclusions": {
                "odds_stale_no_reprice": 0,
                "negative_exclusion": -2,
                "boolean_exclusion": True,
                "fraction_exclusion": 1.5,
                "string_exclusion": "2"},
            "exclusion_counts": {"odds_stale_no_reprice": 0}})
        census = fc.build_funnel_census(board)
        category = [row for row in census["categories"]
                    if row["category"] == "nonsenior"][0]
        self.assertEqual(category["exclusion_counts"], {})
        self.assertNotIn("odds_stale_no_reprice",
                         category["empty_reason"])
        self.assertEqual(
            category["malformed_exclusion_counts"],
            ["boolean_exclusion", "fraction_exclusion",
             "negative_exclusion", "odds_stale_no_reprice",
             "string_exclusion"])
        self.assertFalse(any(
            entry.get("category") == "nonsenior"
            and entry["code"] == "defect_empty_category"
            for entry in census["alarms"]), census["alarms"])

    def test_small_board_measured_not_alarmed(self):
        board = {"cards": cards(4, 2, 2), "clean_qualified": 0,
                 "slips": [{"category": "three_odds", "legs": []}]}
        census = fc.build_funnel_census(board)
        self.assertEqual(census["alarms"], [])
        self.assertTrue(census["warnings"])


class ShipWithFailWaiverTests(unittest.TestCase):
    def test_data_gap_reason_cannot_waive_funnel_fail(self):
        items = [
            {"id": "funnel-census", "status": "FAIL",
             "blocking": False},
            {"id": "acq-fd-proof", "status": "FAIL",
             "blocking": False},
        ]
        blocked, _ = rc.final_gate(
            items, final=True,
            ship_with_fail_reason="Data gaps only, named.")
        self.assertTrue(blocked)

    def test_data_gap_reason_still_waives_data_gap(self):
        items = [{"id": "acq-fd-proof", "status": "FAIL",
                  "blocking": False}]
        blocked, _ = rc.final_gate(
            items, final=True,
            ship_with_fail_reason="Data gaps only, named.")
        self.assertFalse(blocked)


if __name__ == "__main__":
    unittest.main()
