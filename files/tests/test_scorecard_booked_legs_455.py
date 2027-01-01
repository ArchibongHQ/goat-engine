#!/usr/bin/env python3
"""Issue 455: scorecard grades booked ticket legs, not pre-booking legs.

15 Dec Defensible 10: pre-booking legs graded 8W 0L 2 pending; booked
ticket N15K8L (5 dropped at booking, 5 backfill added) graded by hand
9W 0L 1 pending. The booked series must grade exactly the booked set
at bound odds, named as its own series; pre-booking stays separate.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scoring


def _booked(eid, outcome="Home", odds=2.0, market="1X2"):
    return {"eventId": eid, "match": "A v B", "bound_market": market,
            "bound_market_id": "1", "bound_specifier": "",
            "bound_outcome": outcome, "bound_odds": odds,
            "analysed_odds": 9.9}


RESULTS = {
    "sr:match:1": {"home_score": 2, "away_score": 0,
                   "ht_home": 1, "ht_away": 0},
    "sr:match:2": {"home_score": 0, "away_score": 1,
                   "ht_home": 0, "ht_away": 1},
    "sr:match:3": {"home_score": 3, "away_score": 1,
                   "ht_home": 2, "ht_away": 0},
}


class TestBookedLegs455(unittest.TestCase):
    def test_booked_set_exact_dropped_absent_backfill_present(self):
        booking = {"slips": {"Defensible 10": {
            "code": "N15K8L", "category": "defensible_10",
            "booked_legs": [_booked("sr:match:1"),
                            _booked("sr:match:3")]}}}
        out = scoring.score_booked_slips(booking, RESULTS)
        slip = out["Defensible 10"]
        self.assertEqual(slip["series"], "booked_ticket_legs")
        self.assertEqual(slip["code"], "N15K8L")
        self.assertEqual([l["eventId"] for l in slip["legs"]],
                         ["sr:match:1", "sr:match:3"])
        self.assertEqual([l["grade"]["outcome"] for l in slip["legs"]],
                         ["W", "W"])
        # Bound odds used, never analysed odds.
        self.assertEqual([l["odds"] for l in slip["legs"]], [2.0, 2.0])

    def test_pending_and_loser_on_booked_set(self):
        booking = {"slips": {"S": {"code": "TEST01", "booked_legs": [
            _booked("sr:match:1"), _booked("sr:match:9")]}}}
        out = scoring.score_booked_slips(booking, RESULTS)
        self.assertEqual(out["S"]["stats"]["slip_verdict"], "pending")
        self.assertEqual(out["S"]["stats"]["n_unsettled"], 1)

    def test_no_code_no_booked_legs_not_invented(self):
        booking = {"slips": {"S": {"code": None, "booked_legs": []},
                             "T": {"code": "XYZ"}}}
        out = scoring.score_booked_slips(booking, RESULTS)
        self.assertEqual(out, {})

    def test_backfill_record_carries_ev_and_lb(self):
        import book_slips_api as bsa
        rec = bsa.backfill_leg_record(
            {"eventId": "e", "ev_value": 3.2, "lb_ev": -0.1,
             "p_push": 0.2})
        self.assertEqual(rec["ev_value"], 3.2)
        self.assertEqual(rec["lb_ev"], -0.1)


class TestReviewerBookedLegs455(unittest.TestCase):
    """Separate reviewer checks from the issue acceptance text."""

    def test_series_labels_distinguish_prebooking(self):
        labels = scoring.SERIES_LABELS
        self.assertIn("booked", labels["booked_ticket_legs"].lower())
        self.assertIn("pre-booking",
                      labels["pre_booking_slip_legs"].lower())

    def test_booked_leg_market_family_kept_for_grading(self):
        booking = {"slips": {"S": {"code": "TEST01", "booked_legs": [
            dict(_booked("sr:match:1", outcome="Over 1.5", odds=1.5,
                         market="Over/Under"),
                 bound_specifier="total=1.5")]}}}
        out = scoring.score_booked_slips(booking, RESULTS)
        self.assertEqual(out["S"]["legs"][0]["grade"]["outcome"], "W")


class TestBookedSeriesErrorLoud(unittest.TestCase):
    """Reviewer blocker: a corrupt booking file must never silently
    empty the booked series (issue 455 exists to prevent silent loss)."""

    def test_corrupt_booking_file_records_error(self):
        import json
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "booking_2026-12-16.json")
            with open(path, "w") as fh:
                fh.write("{not json")
            out, err = scoring.load_booked_series(path, RESULTS)
            self.assertEqual(out, {})
            self.assertTrue(err)
            self.assertIn("booking", err.lower())


if __name__ == "__main__":
    unittest.main()
