#!/usr/bin/env python3
"""Macro floors and closeout log freshness (24 Dec 2026, Peter).

Main boards only: core fill at least 70 percent, core empty at
most 30 percent, distinct fixtures per coded category at
least 0.80, 3 odds never empty, markets scored at least 95
percent. A breach opens a named fix item and prints as an alarm
on the soft checklist surface. It never changes a pick and
never withholds a board by itself; existing hard gates keep
their own verdicts. The closeout log must carry an entry at or
after the final merge head time, or it is named stale.
"""
import os
import sys
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import funnel_census as fc  # noqa: E402
import run_checklist as rc  # noqa: E402

CORE = (
    "three_odds", "lottery_ticket", "steady_2", "steady_5",
    "bold_10", "bold_20", "long_50", "long_100",
    "banker_treble", "single_pick", "singles_basket",
    "goal_rush", "corners_10",
)


def legs(start, count):
    return [{"eventId": "sr:match:%d" % i}
            for i in range(start, start + count)]


def board(filled, board_type="main", scored=(96, 100),
          repeat=False, codes=False):
    rows = []
    start = 0
    for name in CORE:
        if name in filled:
            row_legs = legs(0, 4) if repeat else legs(start, 4)
            start += 4
            row = {"category": name, "legs": row_legs,
                   "qualified": 16}
            if codes:
                row["code"] = "CODE-%s" % name
                row["code_verified"] = True
        else:
            row = {"category": name, "legs": [],
                   "empty_reason": "band unreachable today",
                   "qualified": 0}
        rows.append(row)
    out = {"board_type": board_type, "slips": rows,
           "cards": [{"eventId": "sr:match:%d" % i,
                      "verdict": "SELECTION",
                      "slip_eligible": True,
                      "market": "Over/Under",
                      "specifier": "total=1.5",
                      "outcome": "Over 1.5"}
                     for i in range(20)],
           "clean_qualified": 16}
    if scored is not None:
        out["scored_share"] = {"markets_scored": scored[0],
                               "markets_offered": scored[1]}
    return out


class MacroFloors(unittest.TestCase):
    def test_healthy_main_board_passes_every_floor(self):
        result = fc.macro_floors(board(set(CORE[:10])))
        self.assertTrue(result["judged"])
        self.assertEqual(result["breaches"], [])
        self.assertEqual(result["core_total"], 13)
        self.assertEqual(result["core_filled"], 10)
        self.assertGreaterEqual(result["fill_share"], 0.70)
        self.assertLessEqual(result["empty_share"], 0.30)
        self.assertGreaterEqual(result["distinct_ratio"], 0.80)
        self.assertGreaterEqual(result["markets_scored_share"], 0.95)

    def test_breach_opens_fix_items_and_never_withholds_alone(self):
        bad = board(set(CORE[1:7]), scored=(80, 100), repeat=True)
        result = fc.macro_floors(bad)
        codes = {b["code"] for b in result["breaches"]}
        self.assertEqual(codes, {
            "macro_floor_core_fill", "macro_floor_core_empty",
            "macro_floor_three_odds_empty",
            "macro_floor_distinct_fixtures",
            "macro_floor_markets_scored"})
        for breach in result["breaches"]:
            self.assertTrue(breach["fix_item"])
            self.assertIn("fix", breach["fix_item"].lower())
        census = fc.build_funnel_census(bad)
        self.assertEqual(census["macro_floors"]["breaches"],
                         result["breaches"])
        alarm_codes = {a["code"] for a in census["alarms"]}
        self.assertFalse(
            any(c.startswith("macro_floor") for c in alarm_codes),
            "macro breach must not enter the withholding alarms")
        warning_codes = {w["code"] for w in census["warnings"]}
        self.assertIn("macro_floor_breach", warning_codes)
        self.assertTrue(census["passed"],
                        "macro breach alone must not fail the census")

    def test_remaining_fixtures_board_is_not_judged(self):
        result = fc.macro_floors(board(
            set(CORE[1:7]), board_type="remaining-fixtures",
            scored=(80, 100), repeat=True))
        self.assertFalse(result["judged"])
        self.assertEqual(result["breaches"], [])
        self.assertIn("main", result["reason"])

    def test_missing_markets_census_is_unproven_not_breach(self):
        result = fc.macro_floors(board(set(CORE[:10]), scored=None))
        self.assertEqual(result["breaches"], [])
        self.assertIsNone(result["markets_scored_share"])
        self.assertIn("markets_scored", result["unproven"])

    def test_exact_boundaries_pass(self):
        core10 = CORE[:10]
        rows = []
        start = 0
        for index, name in enumerate(core10):
            if index < 7:
                # 7 filled categories, 10 legs, 8 distinct.
                count = 2 if index < 3 else 1
                row_legs = legs(start, count)
                start += count
                if index >= 5:
                    row_legs = legs(0, 1)
                rows.append({"category": name, "legs": row_legs})
            else:
                rows.append({"category": name, "legs": [],
                             "empty_reason": "band unreachable"})
        result = fc.macro_floors(
            {"board_type": "main", "slips": rows,
             "scored_share": {"markets_scored": 95,
                              "markets_offered": 100}},
            core_categories=core10)
        self.assertEqual(result["fill_share"], 0.7)
        self.assertEqual(result["empty_share"], 0.3)
        self.assertGreaterEqual(result["distinct_ratio"], 0.8)
        self.assertEqual(result["breaches"], [])

    def test_distinct_boundary_is_per_coded_category(self):
        # Ten coded categories repeating eight distinct
        # fixtures is exactly 0.80 and passes. Nine games
        # across fourteen codes, the 23 Dec collapse, is 0.64.
        core10 = ("three_odds",) + tuple(
            "cat_%d" % i for i in range(9))
        rows = [{"category": name, "legs": legs(index % 8, 1)}
                for index, name in enumerate(core10)]
        result = fc.macro_floors(
            {"board_type": "main", "slips": rows,
             "scored_share": {"markets_scored": 95,
                              "markets_offered": 100}},
            core_categories=core10)
        self.assertEqual(result["distinct_fixtures"], 8)
        self.assertEqual(result["coded_categories"], 10)
        self.assertEqual(result["distinct_ratio"], 0.8)
        self.assertEqual(result["breaches"], [])

    def test_coded_basis_uses_verified_codes_only(self):
        coded = board(set(CORE[:10]), codes=True)
        # One filled category loses its verified code; its legs
        # leave the distinct denominator and the basis is named.
        coded["slips"][1]["code"] = None
        coded["slips"][1]["code_verified"] = False
        result = fc.macro_floors(coded)
        self.assertEqual(result["distinct_basis"], "verified_code")
        self.assertEqual(result["coded_categories"], 9)
        self.assertEqual(result["breaches"], [])

    def test_three_odds_filled_but_uncoded_breaches(self):
        coded = board(set(CORE[:10]), codes=True)
        coded["slips"][0]["code"] = None
        coded["slips"][0]["code_verified"] = False
        codes = {b["code"]
                 for b in fc.macro_floors(coded)["breaches"]}
        self.assertIn("macro_floor_three_odds_uncoded", codes)

    def test_slip_builder_census_carries_macro_floors(self):
        import slip_builder
        built = {}
        start = 0
        for name in CORE:
            if name in CORE[1:7]:
                built[name] = {"legs": legs(0, 4), "qualified": 16}
            else:
                built[name] = {"legs": [], "qualified": 0,
                               "empty_reason": "band unreachable"}
            start += 4
        census = slip_builder.funnel_census(
            [], [], built, cfg=None, board_type="main")
        self.assertTrue(census["macro_floors"]["judged"])
        self.assertTrue(census["macro_floors"]["breaches"])
        self.assertFalse(census["withholds"])
        self.assertTrue(any(
            "MACRO FLOOR ALARM" in alarm
            for alarm in census["alarms"]))
        remaining = slip_builder.funnel_census(
            [], [], built, cfg=None,
            board_type="remaining-fixtures")
        self.assertFalse(remaining["macro_floors"]["judged"])
        self.assertFalse(any(
            "MACRO FLOOR" in alarm
            for alarm in remaining["alarms"]))

    def test_unverified_code_never_counts_as_coded(self):
        coded = board(set(CORE[:10]), codes=True)
        for row in coded["slips"]:
            row.pop("code_verified", None)
        result = fc.macro_floors(coded)
        self.assertEqual(result["distinct_basis"],
                         "filled_active_prebooking")

    def test_booking_entries_judge_optional_coded_too(self):
        # Nine distinct fixtures across fourteen verified codes
        # is the 23 Dec collapse shape: ratio 0.64, breach.
        names = list(CORE) + ["value_picks"]
        entries = []
        for index, name in enumerate(names):
            entries.append({
                "category": name, "code": "C%d" % index,
                "verified": True,
                "legs": legs(index % 9, 1)})
        result = fc.macro_floors({
            "board_type": "main",
            "slips": board(set(CORE))["slips"],
            "booking_entries": entries,
            "scored_share": {"markets_scored": 96,
                             "markets_offered": 100}})
        self.assertEqual(result["distinct_basis"],
                         "verified_booking_code")
        self.assertEqual(result["coded_categories"], 14)
        self.assertEqual(result["distinct_fixtures"], 9)
        self.assertIn("macro_floor_distinct_fixtures",
                      {b["code"] for b in result["breaches"]})

    def test_part_rows_and_unavailable_census(self):
        variant = board(set(CORE[:10]))
        for row in variant["slips"]:
            if row["category"] == "lottery_ticket":
                row["category"] = "lottery_ticket_part1"
        variant["scored_share"] = {
            "unavailable": "no candidate files",
            "markets_scored": 96, "markets_offered": 100}
        result = fc.macro_floors(variant)
        self.assertEqual(result["core_filled"], 10)
        self.assertIsNone(result["markets_scored_share"])
        self.assertIn("markets_scored", result["unproven"])
        self.assertEqual(result["breaches"], [])

    def test_rounding_never_lifts_a_breach_over_the_floor(self):
        result = fc.macro_floors(board(
            set(CORE[:10]), scored=(94996, 100000)))
        self.assertIn("macro_floor_markets_scored",
                      {b["code"] for b in result["breaches"]})

    def test_checklist_evidence_names_breach_and_fix_item(self):
        census = {"macro_floors": fc.macro_floors(
            board(set(CORE[1:7]), scored=(80, 100), repeat=True))}
        lines = rc.macro_floor_evidence(census)
        text = " ".join(lines)
        self.assertIn("MACRO FLOOR ALARM", text)
        self.assertIn("fix item", text)
        self.assertIn("never withholds by itself", text)


LOG = """# Implementation log

## Update at 02:23 West Africa Time on 24 December 2026, suite red

Body.
"""


class LogFreshness(unittest.TestCase):
    def test_log_older_than_final_head_is_named_stale(self):
        result = rc.closeout_log_freshness(
            LOG, "2026-12-24T14:12:00+01:00")
        self.assertFalse(result["fresh"])
        self.assertTrue(result["stale"])
        self.assertIn("stale", result["evidence"])
        self.assertIn("02:23", result["evidence"])
        self.assertIn("14:12", result["evidence"])

    def test_log_at_or_after_final_head_is_fresh(self):
        self.assertTrue(rc.closeout_log_freshness(
            LOG, "2026-12-24T02:23:00+01:00")["fresh"])
        self.assertTrue(rc.closeout_log_freshness(
            LOG, "2026-12-24T01:00:00Z")["fresh"])

    def test_missing_entry_time_is_unproven_and_stale(self):
        result = rc.closeout_log_freshness(
            "# Log\n\nNo dated entry.\n",
            "2026-12-24T14:12:00+01:00")
        self.assertFalse(result["fresh"])
        self.assertIn("no dated entry", result["evidence"])

    def test_wat_heading_variant_and_separate_code_rows(self):
        log = "## Update at 14:30 WAT on 24 December 2026, done\n"
        self.assertTrue(rc.closeout_log_freshness(
            log, "2026-12-24T14:12:00+01:00")["fresh"])
        variant = board(set(CORE[:10]))
        for row in variant["slips"]:
            if row["category"] == "singles_basket":
                row["category"] = "singles_basket_separate_codes_01"
            if row["category"] == "three_odds":
                row["category"] = "3 odds"
        result = fc.macro_floors(variant)
        self.assertEqual(result["core_filled"], 10)
        self.assertEqual(result["breaches"], [])

    def test_fenced_or_out_of_order_heading_never_freshens(self):
        log = (
            "## Update at 02:23 West Africa Time on "
            "24 December 2026, suite red\n\n"
            "```\n## Update at 23:59 West Africa Time on "
            "24 December 2026, quoted example\n```\n")
        result = rc.closeout_log_freshness(
            log, "2026-12-24T14:12:00+01:00")
        self.assertFalse(result["fresh"])
        self.assertIn("02:23", result["evidence"])
        naive = rc.closeout_log_freshness(
            LOG, "2026-12-24T01:00:00")
        self.assertFalse(naive["fresh"])
        self.assertIn("timezone", naive["evidence"])

    def test_closeout_caller_exit_codes(self):
        import tempfile
        import closeout_log_check
        with tempfile.NamedTemporaryFile(
                "w", suffix=".md", delete=False) as handle:
            handle.write(LOG)
            path = handle.name
        try:
            self.assertEqual(closeout_log_check.main(
                [path, "2026-12-24T14:12:00+01:00"]), 1)
            self.assertEqual(closeout_log_check.main(
                [path, "2026-12-24T02:00:00+01:00"]), 0)
            self.assertEqual(closeout_log_check.main(
                [path + ".missing",
                 "2026-12-24T02:00:00+01:00"]), 1)
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
