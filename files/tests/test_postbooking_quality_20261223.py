"""Fresh board user-eye failure, 23 Dec 2026.

Pre-booking gates saw 27 categories, 13 empty and 15 unique slip
fixtures from 47 eligible selections, so empty-majority and the
one-quarter coverage floor both passed. Booking drops then left
only 9 unique booked fixtures. Long 50 booked one leg at 1.31,
Bold 20 booked at 7.47 under a stale achieved 3.26 name, the
three odds slips stayed empty, and the report printed internal
config notes as long visible text. No gate judged that booked,
rendered result before delivery.
"""
import os
import sys
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

from postbooking_quality import assess_postbooking  # noqa: E402
import build_report  # noqa: E402


def _leg(i):
    return {"eventId": "sr:match:%d" % i}


def _fresh_shape():
    categories = [
        "three_odds", "three_odds_enhanced", "steady_2", "steady_5",
        "bold_10", "bold_20", "long_50", "long_100", "goal_rush",
        "corners_10", "halves_10", "value_picks", "banker_treble",
        "clean_sheet", "single_pick", "top_3_slip_score",
        "top_5_slip_score", "top_8_slip_score", "non_under_three",
        "singles_basket", "ev_plus_six", "verified_three",
        "plus_line_away_five", "lottery_ticket", "xg_10",
        "nonsenior", "overnight",
    ]
    empty = {
        "three_odds", "three_odds_enhanced", "corners_10",
        "halves_10", "value_picks", "clean_sheet",
        "top_5_slip_score", "top_8_slip_score", "ev_plus_six",
        "plus_line_away_five", "xg_10", "nonsenior", "overnight",
    }
    slips = {"slips": [
        {"category": c, "name": c,
         "legs": [] if c in empty else [_leg(1), _leg(2)],
         "empty_reason": "named reason" if c in empty else None}
        for c in categories]}
    booked = {}
    # Fourteen filled categories, but every booked leg comes from
    # only nine fixtures after booking drops and backfill.
    for i, c in enumerate(c for c in categories if c not in empty):
        legs = [_leg((i % 9) + 1), _leg(((i + 1) % 9) + 1)]
        booked[c] = {"category": c, "code": "CODE%02d" % i,
                     "totalOdds": 2.0, "booked_legs": legs}
    booked["long_50"] = {
        "category": "long_50", "code": "LONG50", "totalOdds": 1.31,
        "booked_legs": [_leg(1)],
        "display_name": "Long 50 (achieved 1.31 odds)"}
    booked["bold_20"] = {
        "category": "bold_20", "code": "BOLD20", "totalOdds": 7.47,
        "booked_legs": [_leg(1), _leg(2)],
        "display_name": "Bold 20 (achieved 3.26 odds)"}
    # Singles Basket expands to separate booking entries. That
    # expansion must not dilute the empty-category share.
    singles = booked.pop("singles_basket")
    for i in range(10):
        booked["Singles Basket (separate codes) %02d" % (i + 1)] = dict(
            singles, category="singles_basket",
            code="SINGLE%02d" % i,
            booked_legs=[_leg((i % 9) + 1)] if i != 8 else [])
    verdicts = [
        {"eventId": "sr:match:%d" % i, "verdict": "SELECTION",
         "slip_eligible": True}
        for i in range(1, 48)]
    report = ("<html><body><article class='slip'><h3>Bold 20 "
              "(achieved 3.26 odds)</h3><h3>Long 50 "
              "(achieved 1.31 odds)</h3><div class='meta'>"
              + ("Strategy slips Option C. clean-slip lb_ev gate: "
                 "internal pool detail. " * 30)
              + "</div></article></body></html>")
    return slips, {"slips": booked}, verdicts, report


class TestPostbookingQuality(unittest.TestCase):
    def test_fresh_shape_fails_before_delivery(self):
        result = assess_postbooking(*_fresh_shape())
        self.assertFalse(result["passed"])
        joined = "\n".join(result["failures"])
        self.assertIn("9 unique booked fixture", joined)
        self.assertIn("47 eligible", joined)
        # Test-change-reason: Peter 24 Dec 2026 discard
        # authorisation. Long 50 coded below half under an
        # achieved name is lawful now and names no failure.
        # A target name with no achieved odds still fails.
        self.assertIn("bold_10 category name integrity", joined)
        self.assertNotIn("long_50 category name integrity", joined)
        self.assertIn("stale achieved odds", joined)
        self.assertIn("visible report text", joined)
        # Test-change-reason: Peter retired six categories on
        # 23 Dec 2026. Metrics count twenty-one active
        # categories. Seven feasible core and eight optional
        # categories are empty after booking in this shape.
        # Test-change-reason: twenty-six active since Peter
        # 28 Dec 2026 Best 40 five joined optional.
        self.assertEqual(result["metrics"]["categories"], 26)
        # Test-change-reason: Peter 24 Dec 2026 discard
        # authorisation. Five core slips coded below half
        # their target now count as filled under achieved
        # names, so ten categories are empty, not fifteen,
        # and two feasible core categories are empty. The
        # board still fails on coverage collapse, stale
        # achieved odds, name integrity and report text.
        # Test-change-reason: five Best 40 optional rows are
        # empty in this shape since Peter 28 Dec 2026, so
        # fifteen categories are empty, not ten.
        self.assertEqual(result["metrics"]["empty_categories"], 15)
        self.assertEqual(
            result["metrics"]["feasible_core_categories"], 13)
        self.assertEqual(result["metrics"]["empty_core_categories"], 2)
        self.assertEqual(
            result["metrics"]["historical_retired_rows"],
            ["non_under_three", "plus_line_away_five",
             "top_3_slip_score", "top_5_slip_score",
             "top_8_slip_score", "verified_three"])
        self.assertEqual(result["metrics"]["unique_booked"], 9)

    def test_empty_majority_counts_categories_not_singles_entries(self):
        # Test-change-reason: Peter 24 Dec 2026 discard
        # authorisation. Empty majority prints as a warning
        # with counts and withholds nothing by itself.
        slips, booking, verdicts, _report = _fresh_shape()
        # Empty one more core category: eight of thirteen
        # feasible core categories is a majority even though
        # booking carries expanded Singles Basket entries.
        booking["slips"]["goal_rush"] = {
            "category": "goal_rush", "code": None, "totalOdds": None,
            "booked_legs": []}
        result = assess_postbooking(slips, booking, verdicts, "")
        self.assertNotIn("empty majority",
                         "\n".join(result["failures"]))
        # The count still names categories, never expanded
        # Singles Basket entries, in the gate record.
        self.assertEqual(
            result["metrics"]["empty_core_categories"], 3)

    def test_long_internal_note_renders_closed_not_scattered(self):
        note = ("Clean legs only. " + "Strategy slips Option C "
                "clean-slip lb_ev gate pool detail. " * 40)
        rendered = build_report.slip_note_html(note)
        self.assertIn("<details>", rendered)
        result = assess_postbooking(
            {"slips": []}, {"slips": {}}, [],
            "<html><body>" + rendered + "</body></html>")
        self.assertNotIn("visible report text",
                         "\n".join(result["failures"]))

    def test_healthy_booked_board_passes(self):
        # Full twenty-one category board. Every core category
        # books a code at or above half its named target.
        # Optional categories are empty with plain reasons and
        # cannot withhold the board by count.
        core = ["three_odds", "lottery_ticket", "steady_2",
                "steady_5", "bold_10", "bold_20", "long_50",
                "long_100", "banker_treble", "single_pick",
                "singles_basket", "goal_rush", "corners_10"]
        optional = ["three_odds_enhanced", "halves_10",
                    "value_picks", "clean_sheet", "ev_plus_six",
                    "xg_10", "nonsenior", "overnight"]
        targets = {"three_odds": 3.0, "steady_2": 2.0,
                   "steady_5": 5.0, "bold_10": 10.0,
                   "bold_20": 20.0, "long_50": 50.0,
                   "long_100": 100.0}
        slips = {"slips": []}
        booking = {"slips": {}}
        for index, category in enumerate(core):
            legs = [_leg(index + 1), _leg(index + 14)]
            row = {"category": category, "name": category,
                   "legs": legs,
                   "combined_odds": targets.get(category, 2.0)}
            if category == "singles_basket":
                row["legs"] = []
                row["singles"] = [{"legs": [legs[0]]}]
            slips["slips"].append(row)
            booking["slips"][category] = {
                "category": category, "code": "CODE%02d" % index,
                "totalOdds": targets.get(category, 2.0),
                "booked_legs": legs}
        for category in optional:
            slips["slips"].append({
                "category": category, "name": category,
                "legs": [], "empty_reason": "no lawful leg today"})
            booking["slips"][category] = {
                "category": category, "code": None,
                "totalOdds": None, "booked_legs": []}
        verdicts = [
            {"eventId": "sr:match:%d" % i, "verdict": "SELECTION",
             "slip_eligible": True} for i in range(1, 27)]
        result = assess_postbooking(
            slips, booking, verdicts,
            "<html><body><p>Steady 5. Five legs.</p></body></html>")
        self.assertTrue(result["passed"], result["failures"])

if __name__ == "__main__":
    unittest.main()
