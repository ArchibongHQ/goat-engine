#!/usr/bin/env python3
"""Lane 213 Arbiter reconciliation, 25 December 2026.

Generation 2026-12-25-main-134957-470e9ec4 counted 18 GOAT
choices plus 11 Oracle choices equals 29 Arbiter choices, but
only 27 selections. Stade Tunisien and CA Bizertin kicked off
at 14:00 Nigerian time and Arbiter signed them at 13:50,
inside the thirty minute bookable buffer, so downstream code
converted both to No bet. Two further signed finals, Manama
Club and USM Blida, reached no slip leg because the audit
NOT_SUPPORTED label fenced them out of every category,
although the eligibility contract says that label ranks and
never excludes, and Peter's standing rule is that downstream
code must not watchlist, split or erase an Arbiter final.

These tests pin the repaired behaviour. Arbiter never signs a
fixture inside the buffer, the named buffer exclusions ride
the record so choices reconcile to selections, and a signed
final carrying the audit label stays slip eligible with the
label printed and penalty ranked.
"""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import arbiter_producer  # noqa: E402
import leg_parity  # noqa: E402
import release_gates  # noqa: E402
import slip_builder  # noqa: E402

CONFIG = os.path.join(STAGE, "slips_config.json")
WAT = timezone(timedelta(hours=1))


def final_row(**kw):
    row = {
        "eventId": "sr:match:76937396",
        "home": "Manama Club", "away": "Al-Najma Manama",
        "league": "Premier League", "level": "Senior",
        "kickoff_wat": "2026-12-25 16:00:00+01:00",
        "verdict": "SELECTION",
        "market": "2nd Half - Home Team Total",
        "specifier": "total=0.5", "outcome": "Over 0.5",
        "odds": 1.58, "confidence": 62.0, "combined_score": 55.0,
        "thin_data": False, "arbiter_final": True,
        "arbiter": {"mode": "live", "chosen_engine": "goat"},
        "evidence_verdict": "NOT_SUPPORTED",
        "gate_labels": ["audit_not_supported"],
        "lb_ev": -0.05, "lb_chance": 0.60, "ev_value": -5.0,
        "goal_verifier": {
            "action": "KEEP", "trigger": "NONE",
            "evidence_audit": {"verdict": "NOT_SUPPORTED"}},
    }
    row.update(kw)
    return row


class TestSignedFinalReachesSlips(unittest.TestCase):
    def setUp(self):
        self.cfg = slip_builder.load_config(CONFIG)

    def test_audit_label_never_fences_signed_final(self):
        ok, reason = slip_builder.eligibility(final_row(), self.cfg)
        self.assertTrue(ok, reason)

    def test_audit_label_never_fences_signed_final_admission(self):
        for category in ("lottery_ticket", "steady_5", "single_pick"):
            ok, reasons = slip_builder.slip_admission(
                final_row(), self.cfg, category)
            self.assertNotIn("audit_not_supported", reasons, category)
            self.assertTrue(ok, (category, reasons))

    def test_audit_label_still_fences_unsigned_row(self):
        row = final_row(arbiter_final=False, arbiter=None)
        ok, reason = slip_builder.eligibility(row, self.cfg)
        self.assertFalse(ok)
        self.assertEqual(reason, "audit_not_supported")

    def test_thin_signed_final_reaches_lottery(self):
        ok, reasons = slip_builder.slip_admission(
            final_row(thin_data=True, evidence_verdict="SUPPORTED",
                      goal_verifier={"action": "KEEP",
                                     "evidence_audit": {
                                         "verdict": "SUPPORTED"}}),
            self.cfg, "lottery_ticket")
        self.assertNotIn("thin_data", reasons)
        self.assertTrue(ok, reasons)


class TestBookingAndGateNeverEraseFinal(unittest.TestCase):
    def test_booking_parity_admits_signed_final(self):
        leg = final_row(implied_prob=63.3)
        self.assertEqual(leg_parity.audit_block_reasons(leg), [])
        self.assertNotIn("audit_not_supported",
                         leg_parity.admission_reasons(
                             "lottery_ticket", leg))

    def test_release_gate_labels_signed_final_not_hard_block(self):
        disp = release_gates.audit_disposition(final_row())
        self.assertEqual(disp["status"], "ok")
        self.assertEqual(disp["reasons"], ["audit_not_supported"])

    def test_release_gate_still_hard_blocks_unsigned(self):
        disp = release_gates.audit_disposition(
            final_row(arbiter_final=False, arbiter=None))
        self.assertEqual(disp["status"], "hard_block")


class TestCategoryPopulationCensus(unittest.TestCase):
    def test_census_reconciles_finals_to_legs_per_category(self):
        categories = {
            "lottery_ticket": {"legs": [
                {"event_id": "sr:match:1"},
                {"event_id": "sr:match:2"}],
                "empty_reason": None},
            "three_odds": {"legs": [],
                           "empty_reason": "band unreachable"},
        }
        census = arbiter_producer.category_population_census(
            categories,
            ["sr:match:1", "sr:match:2", "sr:match:3"])
        self.assertEqual(census["category_count"], 2)
        self.assertEqual(census["filled_categories"], 1)
        self.assertEqual(census["empty_categories"], 1)
        self.assertEqual(census["total_legs"], 2)
        self.assertEqual(census["signed_finals"], 3)
        self.assertEqual(census["finals_covered_by_slip_legs"], 2)
        self.assertEqual(census["finals_uncovered_event_ids"],
                         ["sr:match:3"])
        self.assertFalse(
            census["oracle_native_categories_live_proven"])


class TestBufferFixturesNeverSigned(unittest.TestCase):
    def test_bookable_cutoff_excludes_buffer_and_boundary(self):
        now = datetime(2026, 12, 25, 13, 50, tzinfo=WAT)
        rows = [
            {"eventId": "sr:match:77733606",
             "home": "Stade Tunisien", "away": "JS Omrane",
             "kickoff_wat": "2026-12-25T14:00:00+01:00"},
            {"eventId": "sr:match:boundary",
             "home": "Boundary Home", "away": "Boundary Away",
             "kickoff_wat": "2026-12-25T14:20:00+01:00"},
            {"eventId": "sr:match:bookable",
             "home": "Bookable Home", "away": "Bookable Away",
             "kickoff_wat": "2026-12-25T14:30:00+01:00"},
        ]
        kept, excluded = arbiter_producer.bookable_rows(rows, now)
        self.assertEqual([r["eventId"] for r in kept],
                         ["sr:match:bookable"])
        self.assertEqual([e["event_id"] for e in excluded],
                         ["sr:match:77733606", "sr:match:boundary"])
        for entry in excluded:
            self.assertIn("buffer", entry["reason"])
            self.assertIn("Nigerian time", entry["reason"])


if __name__ == "__main__":
    unittest.main()
