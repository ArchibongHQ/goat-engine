#!/usr/bin/env python3
"""Allocation starvation recurrence, fresh board 23 Dec 2026.

The fresh board shipped thirteen of twenty seven categories
empty. Halves, Value, Clean Sheet and EV+ Six
each had qualified legs, yet every leg was removed by the
overlap cap because earlier generic categories and the small
slip reserves spent all three appearances of their fixtures
first. Booking then collapsed fifteen unique slip fixtures to
nine booked fixtures, and the checklist only warned.

No fence changes: the overlap cap stays three, no slip is
padded, and a category with no qualified leg still ships
empty with its named reason.
"""
import os
import sys
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import run_checklist  # noqa: E402
import slip_builder  # noqa: E402


def leg(event_id):
    return {"eventId": "sr:match:%d" % event_id,
            "market": "Over/Under", "outcome": "Over 1.5",
            "odds": 1.5}


def cat(name, minimum):
    return {"name": name,
            "build": {"kind": "top_n", "n": minimum,
                      "min_legs": minimum, "pool": "eligible"}}


class AllocationStarvationTest(unittest.TestCase):
    def test_specialised_categories_do_not_starve(self):
        # Fresh board shape: one admitted pool of eleven
        # fixtures feeds every category. Specialised pools are
        # subsets of it, so generic extras must not spend the
        # whole overlap budget before they allocate.
        cfg = {"global": {"overlap_cap": {"cap": 3}},
               "categories": [
                   cat("long_100", 18), cat("bold_20", 10),
                   cat("halves_10", 10), cat("value_picks", 5),
                   cat("clean_sheet", 5), cat("steady_5", 5),
                   cat("ev_plus_six", 6), cat("steady_2", 2),
                   cat("banker_treble", 3), cat("single_pick", 1)]}
        built = {
            "long_100": {"legs": [leg(i) for i in range(1, 12)]},
            "bold_20": {"legs": [leg(i) for i in range(1, 12)]},
            "halves_10": {"legs": [leg(i) for i in range(1, 8)]},
            "value_picks": {"legs": [leg(1), leg(2)]},
            "clean_sheet": {"legs": [leg(1)]},
            "steady_5": {"legs": [leg(i) for i in range(1, 6)]},
            "ev_plus_six": {"legs": [leg(1)]},
            "steady_2": {"legs": [leg(1), leg(2)]},
            "banker_treble": {"legs": [leg(i)
                                       for i in range(1, 4)]},
            "single_pick": {"legs": [leg(1)]},
        }
        slip_builder.apply_overlap_cap(built, cfg)
        # Test-change-reason: Peter retired six categories and
        # exempted optional categories from the overlap cap on
        # 23 Dec 2026. Optional specialised slips keep legs and
        # do not spend core appearances.
        for name in ("halves_10", "value_picks", "clean_sheet",
                     "ev_plus_six"):
            self.assertTrue(built[name]["legs"],
                            "%s starved empty" % name)
        counts = {}
        for name, info in built.items():
            if name in ("halves_10", "value_picks", "clean_sheet",
                        "ev_plus_six"):
                continue
            for item in info["legs"]:
                counts[item["eventId"]] = \
                    counts.get(item["eventId"], 0) + 1
        # Test-change-reason: Peter 24 Dec 2026 discard
        # authorisation. Overlap is report only, so appearances
        # above three are counted and printed, never removed.
        # No specialised category starves because nothing is
        # taken away from any slip.
        self.assertGreater(max(counts.values()), 3)
        self.assertEqual(
            built["steady_5"]["overlap_report"]["removals"], 0)

    def test_overlap_emptied_qualified_category_fails_checklist(self):
        slips = [{"category": "halves_10", "legs": [],
                  "pool_counts": {"qualified": 7},
                  "empty_reason": "7 qualified leg(s) but 0 "
                  "shipped: overlap cap 3 removed every leg; "
                  "pool cannot refill under the guardrails"},
                 {"category": "steady_5",
                  "legs": [leg(i) for i in range(1, 6)]}]
        status, evidence = run_checklist.empty_slip_check(
            {"slips": slips})
        self.assertEqual(status, "FAIL", evidence)
        self.assertIn("halves_10", evidence)
        fails, _warns, proven = run_checklist.empty_slip_gate(
            slips)
        self.assertTrue(any("halves_10" in f for f in fails),
                        fails)
        self.assertEqual(proven, [])

    def test_honest_empty_category_still_passes(self):
        # Full twenty-one category board. One honest empty core
        # category and empty optional categories do not withhold.
        core = ["three_odds", "lottery_ticket", "steady_2",
                "steady_5", "bold_10", "bold_20", "long_50",
                "long_100", "banker_treble", "single_pick",
                "singles_basket", "goal_rush", "corners_10"]
        optional = ["three_odds_enhanced", "halves_10",
                    "value_picks", "clean_sheet", "ev_plus_six",
                    "xg_10", "nonsenior", "overnight"]
        slips = []
        for name in core + optional:
            if name == "corners_10":
                slips.append({
                    "category": name, "legs": [],
                    "pool_counts": {"qualified": 0},
                    "empty_reason": "0 candidate leg(s): no "
                    "positive-edge corners best line"})
            elif name in optional:
                slips.append({
                    "category": name, "legs": [],
                    "pool_counts": {"qualified": 0},
                    "empty_reason": "no lawful leg today"})
            elif name == "singles_basket":
                slips.append({
                    "category": name, "legs": [],
                    "singles": [{"legs": [leg(1)]}]})
            else:
                slips.append({
                    "category": name, "legs": [leg(1)],
                    "combined_odds": 100.0})
        status, evidence = run_checklist.empty_slip_check(
            {"slips": slips})
        self.assertEqual(status, "PASS", evidence)

    def _verdicts(self, count):
        return [{"eventId": "sr:match:%d" % i,
                 "verdict": "SELECTION", "slip_eligible": True,
                 "kickoff_wat": "2026-12-23 20:00:00+01:00"}
                for i in range(count)]

    def _booking(self, unique):
        return {"booked_at_utc": "2026-12-23T12:51:49+00:00",
                "slips": {"Bold 20": {
                    "code": "ABC123",
                    "booked_legs": [leg(i)
                                    for i in range(unique)]}}}

    def test_booked_collapse_below_floor_fails(self):
        # Fresh board: forty seven bookable eligible selections
        # set a floor of twelve unique fixtures, booking drops
        # left nine, and delivery proceeded on a warning.
        status, evidence = run_checklist.booked_coverage_check(
            self._verdicts(47), self._booking(9))
        self.assertEqual(status, "FAIL", evidence)
        self.assertIn("9", evidence)
        self.assertIn("12", evidence)

    def test_booked_coverage_at_floor_passes(self):
        status, evidence = run_checklist.booked_coverage_check(
            self._verdicts(47), self._booking(15))
        self.assertEqual(status, "PASS", evidence)

    def test_thin_day_booked_coverage_not_judged(self):
        status, evidence = run_checklist.booked_coverage_check(
            self._verdicts(6), self._booking(2))
        self.assertIn(status, ("PASS", "N/A"), evidence)

    def test_provisional_overlap_empty_warns_headline_still_fails(self):
        # Revised remaining-fixtures board, 23 Dec 2026: six clean
        # fixtures cannot give eighteen categories a leg under
        # cap three. Provisional duplicates empty after headline
        # allocation and warn; a headline slip emptying the same
        # way still fails.
        reason = ("6 qualified leg(s) but 0 shipped: overlap cap "
                  "3 removed every leg; pool cannot refill under "
                  "the guardrails")
        slips = [{"category": "top_5_slip_score", "legs": [],
                  "pool_counts": {"qualified": 6},
                  "empty_reason": reason},
                 {"category": "steady_5",
                  "legs": [leg(i) for i in range(1, 6)]}]
        fails, warns, _proven = run_checklist.empty_slip_gate(slips)
        self.assertEqual(fails, [])
        self.assertTrue(any("top_5_slip_score" in w for w in warns),
                        warns)
        slips[0]["category"] = "banker_treble"
        fails, _warns, _proven = run_checklist.empty_slip_gate(slips)
        self.assertTrue(any("banker_treble" in f for f in fails),
                        fails)

    def test_below_half_named_slip_empty_is_proven(self):
        slips = [{"category": "bold_10", "legs": [],
                  "pool_counts": {"qualified": 6},
                  "empty_reason": (
                      "6 qualified leg(s) but 0 shipped: no code "
                      "today, short: achieved 1.89 odds with 3 "
                      "leg(s), below half its 10 odds target on "
                      "the thin remaining pool; suppressed rather "
                      "than mint a misleading code, never padded")},
                 {"category": "steady_5",
                  "legs": [leg(i) for i in range(1, 6)]}]
        fails, _warns, proven = run_checklist.empty_slip_gate(slips)
        self.assertEqual(fails, [])
        self.assertTrue(any("bold_10" in p for p in proven), proven)


if __name__ == "__main__":
    unittest.main()
