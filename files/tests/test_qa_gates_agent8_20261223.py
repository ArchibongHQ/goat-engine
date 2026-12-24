#!/usr/bin/env python3
"""Agent 8 QA gate recurrence, 23 Dec 2026.

Today board: 86 fixtures, 82 selections, 80 slip eligible, slips
repeated about 22 unique booked fixtures and most categories
shipped empty, yet checklist passed with warnings. A board in
that shape must fail the gate, never ship as a warning. Peter
23 Dec 2026: the denominator is feasible core categories, so
seven empty core of thirteen is the collapse shape and eight
honestly empty optional slips never change the verdict.
"""
import json
import os
import sys
import tempfile
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import completeness_coverage  # noqa: E402
import run_checklist  # noqa: E402


CORE = ["three_odds", "lottery_ticket", "steady_2", "steady_5",
        "bold_10", "bold_20", "long_50", "long_100",
        "banker_treble", "single_pick", "singles_basket",
        "goal_rush", "corners_10"]
OPTIONAL = ["three_odds_enhanced", "halves_10", "value_picks",
            "clean_sheet", "ev_plus_six", "xg_10", "nonsenior",
            "overnight"]


def write_run(tmp, eligible=80, unique=22, empty_core=7):
    # Peter 23 Dec 2026: twenty-one active categories, thirteen
    # core and eight optional. Empty majority judges feasible
    # core only, so the fixture uses real category names. Seven
    # empty core of thirteen is the collapse shape. Optional
    # slips ship honestly empty and never change the verdict.
    fixtures = [{"eventId": "sr:match:%d" % i}
                for i in range(eligible + 6)]
    verdicts = [{
        "eventId": "sr:match:%d" % i, "verdict": "SELECTION",
        "market": "1X2", "slip_eligible": True,
    } for i in range(eligible)]
    verdicts += [{
        "eventId": "sr:match:%d" % (eligible + i),
        "verdict": "NO_BET", "no_bet_reason": "thin",
    } for i in range(6)]
    filled = CORE[:len(CORE) - empty_core]
    empty = CORE[len(CORE) - empty_core:]
    slips = []
    for index, name in enumerate(filled):
        if index == 0:
            legs = [{"eventId": "sr:match:%d" % i, "odds": 1.10}
                    for i in range(unique)]
        else:
            legs = [{"eventId": "sr:match:%d" % i, "odds": 3.00}
                    for i in range(4)]
        row = {"name": name, "category": name, "legs": legs,
               "combined_odds": 81.0}
        if name == "singles_basket":
            row["singles"] = [{"legs": [legs[0]]}]
        slips.append(row)
    for name in empty + OPTIONAL:
        slips.append({"name": name, "category": name, "legs": [],
                      "empty_reason": "0 qualified leg(s)"})
    for name, doc in (("fixtures.json", fixtures),
                      ("verdicts.json", {"verdicts": verdicts}),
                      ("slips.json", {"slips": slips})):
        with open(os.path.join(tmp, name), "w",
                  encoding="utf-8") as fh:
            json.dump(doc, fh)
    return slips


class TestQaGatesAgent8(unittest.TestCase):
    def test_today_shape_empty_majority_is_informational(self):
        # Test-change-reason: Peter 24 Dec 2026 discard
        # authorisation. Empty majority no longer withholds.
        # The counts print as information and the funnel
        # census alarm is the replacement warning. Defect
        # empty and the fewer than four coded core floor
        # still block, and this shape has six coded core.
        with tempfile.TemporaryDirectory() as tmp:
            slips = write_run(tmp)
            status, evidence = run_checklist.empty_slip_check(
                {"slips": slips})
            self.assertEqual(status, "PASS", evidence)
            self.assertIn("The empty core count is 7", evidence)

    def test_today_shape_completeness_reports_counts(self):
        # Test-change-reason: Peter 24 Dec 2026 discard
        # authorisation, as above. Completeness records the
        # empty counts without turning empty majority into a
        # problem. Booked collapse still fails, below.
        with tempfile.TemporaryDirectory() as tmp:
            write_run(tmp)
            record = completeness_coverage.check_completeness(tmp)
            self.assertEqual(record["problems"], [], record)
            self.assertEqual(record["empty_core_category_count"], 7)
            self.assertEqual(
                completeness_coverage.main([tmp]), 0)

    def test_booked_collapse_after_booking_fails(self):
        # Pre-booking slips cover the floor, booking drops leave
        # booked unique fixtures below one quarter of eligible.
        with tempfile.TemporaryDirectory() as tmp:
            write_run(tmp, eligible=80, unique=28, empty_core=2)
            codes = {"booking_manifest": {"slips": [{
                "display_name": "Bold 20", "code": "ABC123",
                "legs": [{"eventId": "sr:match:%d" % i}
                         for i in range(10)]}]}}
            with open(os.path.join(tmp, "codes.json"), "w",
                      encoding="utf-8") as fh:
                json.dump(codes, fh)
            record = completeness_coverage.check_completeness(tmp)
            self.assertTrue(any("booked" in p
                                for p in record["problems"]),
                            record)

    def test_healthy_board_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            slips = write_run(tmp, eligible=40, unique=30,
                              empty_core=2)
            status, evidence = run_checklist.empty_slip_check(
                {"slips": slips})
            self.assertEqual(status, "PASS", evidence)
            record = completeness_coverage.check_completeness(tmp)
            self.assertEqual(record["problems"], [], record)

    def test_thin_day_not_judged(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_run(tmp, eligible=6, unique=3, empty_core=11)
            record = completeness_coverage.check_completeness(tmp)
            self.assertEqual(record["problems"], [], record)


if __name__ == "__main__":
    unittest.main()
