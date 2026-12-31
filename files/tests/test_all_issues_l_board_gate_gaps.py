#!/usr/bin/env python3
"""All-issues package L: pull request 798 landed board gate gaps.

Purpose: failing-first regression tests for the four board gate gaps:
stale booked signal cleared, bound specifier honoured, missing market
or outcome never matching on fixture identity alone, and the final
relabel never writing probability truth into the exempt list.

Inputs: temporary run folders and in-memory verdict fixtures only.
Exit: pytest/unittest status.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import board_gate as bg  # noqa: E402


def verdict(**kw):
    v = {"eventId": "sr:match:72149978", "home": "JEF United Chiba",
         "away": "Cerezo Osaka", "league": "League", "level": "Senior",
         "verdict": "SELECTION", "market": "Handicap",
         "market_family": "asian_handicap", "outcome": "Home (-1.0)",
         "odds": 4.0, "specifier": "-1.0", "confidence": 29.5,
         "c_hat": 29.5, "confidence_calibrated": 29.5,
         "ev_value": 16.5, "value_edge": 16.4453, "raw_edge": 12.7,
         "implied_prob": 25.0, "early_pass_done": True,
         "story_data_100": 75, "odds_check": {"book_odds": 4.0},
         "odds_retrieved_at": datetime.now(timezone.utc).isoformat(),
         "rationale": "Model lambda H 1.60 / A 1.00.",
         "score_breakdown": {"data": 80},
         "evaluated_families": {
             "asian_handicap": {
                 "selected": True,
                 "reason": "Priced. Selected: Handicap Home (-1.0)."}}}
    v.update(kw)
    return v


class StampEarlyBookedGapTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def _write(self, doc):
        with open(os.path.join(self.dir, "early_booking.json"), "w",
                  encoding="utf-8") as f:
            json.dump(doc, f)

    def test_stale_booked_signal_cleared_when_journal_no_longer_booked(self):
        v = verdict(early_booked=True, early_booking_code="STALE45")
        self._write({"slips": {"s1": {
            "status": "pending", "booked_legs": [{
                "eventId": v["eventId"], "bound_market": "Handicap",
                "bound_outcome": "Home (-1.0)",
                "bound_specifier": "-1.0"}]}}})
        stamped = bg.stamp_early_booked([v], self.dir)
        self.assertEqual(stamped, 0)
        self.assertFalse(v.get("early_booked"))
        self.assertFalse(v.get("early_booking_code"))

    def test_absent_journal_clears_prior_booked_signal(self):
        v = verdict(booked_early=True, early_booked=True,
                    early_booking_code="OLD99")
        bg.stamp_early_booked([v], self.dir)
        self.assertFalse(v.get("early_booked"))
        self.assertFalse(v.get("booked_early"))
        self.assertFalse(v.get("early_booking_code"))

    def test_bound_specifier_mismatch_never_stamps(self):
        v = verdict(specifier="-1.0")
        self._write({"slips": {"s1": {
            "status": "booked", "code": "ABC123",
            "booked_legs": [{
                "eventId": v["eventId"], "bound_market": "Handicap",
                "bound_outcome": "Home (-1.0)",
                "bound_specifier": "-0.5"}]}}})
        self.assertEqual(bg.stamp_early_booked([v], self.dir), 0)
        self.assertFalse(v.get("early_booked"))

    def test_bound_specifier_match_stamps_positive_control(self):
        v = verdict(specifier="-1.0")
        self._write({"slips": {"s1": {
            "status": "booked", "code": "ABC123",
            "booked_legs": [{
                "eventId": v["eventId"], "bound_market": "Handicap",
                "bound_outcome": "Home (-1.0)",
                "bound_specifier": "-1.0"}]}}})
        self.assertEqual(bg.stamp_early_booked([v], self.dir), 1)
        self.assertTrue(v.get("early_booked"))
        self.assertEqual(v.get("early_booking_code"), "ABC123")

    def test_missing_market_or_outcome_never_stamps_on_event_identity(self):
        v = verdict()
        self._write({"slips": {"s1": {
            "status": "booked", "code": "ABC123",
            "booked_legs": [{"eventId": v["eventId"]}]}}})
        self.assertEqual(bg.stamp_early_booked([v], self.dir), 0)
        self.assertFalse(v.get("early_booked"))
        self._write({"slips": {"s1": {
            "status": "booked", "code": "ABC123",
            "booked_legs": [{"eventId": v["eventId"],
                             "bound_market": "Handicap"}]}}})
        self.assertEqual(bg.stamp_early_booked([v], self.dir), 0)
        self.assertFalse(v.get("early_booked"))


class FinalRelabelExemptTests(unittest.TestCase):
    def test_final_relabel_never_writes_probability_truth_into_exempt(self):
        booked = verdict(confidence=17.0, c_hat=17.0,
                         confidence_calibrated=17.0, odds=6.25,
                         ev_value=6.25, value_edge=1.0, raw_edge=1.0,
                         implied_prob=16.0, early_booked=True)
        real_stamp = bg.stamp_two_picks

        def mutate_after_labelling(row):
            if isinstance(row, dict) and row.get("eventId"):
                row["c_hat"] = 0
            return real_stamp(row)
        bg.stamp_two_picks = mutate_after_labelling
        try:
            bg.apply_board_gate([booked])
        finally:
            bg.stamp_two_picks = real_stamp
        exempt = booked.get("board_gate_early_exempt") or []
        self.assertNotIn("c_hat_zero_shipped", exempt)
        self.assertFalse(
            set(exempt) & set(bg._prob_truth_names(exempt)), exempt)


if __name__ == "__main__":
    unittest.main()
