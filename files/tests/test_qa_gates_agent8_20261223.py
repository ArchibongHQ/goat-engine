#!/usr/bin/env python3
"""Agent 8 QA gate recurrence, 23 Dec 2026.

Today board: 86 fixtures, 82 selections, 80 slip eligible, slips
repeated about 22 unique booked fixtures and most categories
shipped empty, yet checklist passed with warnings. A board in
that shape must fail the gate, never ship as a warning.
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


def write_run(tmp, eligible=80, unique=22, empty=20, full=7):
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
    slips = []
    for i in range(full):
        slips.append({"name": "Full %d" % i, "legs": [
            {"eventId": "sr:match:%d" % (i * 3 + j)}
            for j in range(3)]})
    # Trim or pad unique coverage to the requested count.
    legs = [leg for s in slips for leg in s["legs"]]
    slips[0]["legs"] = legs[:unique]
    for s in slips[1:]:
        s["legs"] = [legs[0]]
    for i in range(empty):
        slips.append({"name": "Empty %d" % i, "legs": [],
                      "empty_reason": "0 qualified leg(s)"})
    for name, doc in (("fixtures.json", fixtures),
                      ("verdicts.json", {"verdicts": verdicts}),
                      ("slips.json", {"slips": slips})):
        with open(os.path.join(tmp, name), "w",
                  encoding="utf-8") as fh:
            json.dump(doc, fh)
    return slips


class TestQaGatesAgent8(unittest.TestCase):
    def test_today_shape_empty_majority_fails_checklist(self):
        with tempfile.TemporaryDirectory() as tmp:
            slips = write_run(tmp)
            status, evidence = run_checklist.empty_slip_check(
                {"slips": slips})
            self.assertEqual(status, "FAIL", evidence)
            self.assertIn("20 of 27", evidence)

    def test_today_shape_fails_completeness(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_run(tmp)
            record = completeness_coverage.check_completeness(tmp)
            self.assertTrue(record["problems"], record)
            self.assertEqual(
                completeness_coverage.main([tmp]), 1)

    def test_booked_collapse_after_booking_fails(self):
        # Pre-booking slips cover the floor, booking drops leave
        # booked unique fixtures below one quarter of eligible.
        with tempfile.TemporaryDirectory() as tmp:
            write_run(tmp, eligible=80, unique=28, empty=2, full=10)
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
                              empty=2, full=10)
            status, evidence = run_checklist.empty_slip_check(
                {"slips": slips})
            self.assertEqual(status, "PASS", evidence)
            record = completeness_coverage.check_completeness(tmp)
            self.assertEqual(record["problems"], [], record)

    def test_thin_day_not_judged(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_run(tmp, eligible=6, unique=3, empty=20, full=2)
            record = completeness_coverage.check_completeness(tmp)
            self.assertEqual(record["problems"], [], record)


if __name__ == "__main__":
    unittest.main()
