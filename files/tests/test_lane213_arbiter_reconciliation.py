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
import board_presentation  # noqa: E402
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


class TestPresentationNeverWatchlistsSignedFinal(unittest.TestCase):
    """Lane 229 review repair, 25 December 2026.

    The slip builder admitted the signed final while the card
    still called it watchlist and analysis only. One label must
    read the same way on every surface: ranking evidence on the
    exact signed leg, a fence on unsigned rows.
    """

    NOW = datetime(2026, 12, 25, 13, 50, tzinfo=WAT)

    def row(self, **kw):
        base = final_row(implied_prob=63.3, slip_eligible=True)
        base.update(kw)
        return base

    def test_gate_pass_and_watchlist_reason_admit_signed_final(self):
        row = self.row()
        self.assertFalse(board_presentation.audit_blocked(row))
        self.assertTrue(
            board_presentation.gate_pass(row, self.NOW))
        self.assertEqual(
            board_presentation.watchlist_reason(row, self.NOW), "")
        self.assertEqual(
            board_presentation.pick_label(row, self.NOW),
            "Slip-eligible")

    def test_card_text_prints_ranking_evidence_not_analysis_only(self):
        text = board_presentation.card_text(self.row(), self.NOW)
        self.assertIn("ranks it behind cleaner legs", text)
        self.assertNotIn("analysis only and not in slips", text)
        self.assertNotIn("cannot enter any slip", text)

    def test_signed_final_blocked_for_other_reason_names_no_audit_fence(self):
        row = self.row(slip_eligible=False)
        reason = board_presentation.watchlist_reason(row, self.NOW)
        self.assertIn("not allowed in slips", reason)
        self.assertNotIn("cannot enter any slip", reason)

    def test_unsigned_row_still_watchlisted_by_audit_label(self):
        row = self.row(arbiter_final=False, arbiter=None)
        self.assertTrue(board_presentation.audit_blocked(row))
        self.assertFalse(
            board_presentation.gate_pass(row, self.NOW))
        self.assertIn(
            "cannot enter any slip",
            board_presentation.watchlist_reason(row, self.NOW))

    def test_mode_live_alone_is_not_a_signed_final(self):
        # A No bet row carries the live Arbiter stamp for the
        # record with arbiter_final false. Mode alone must never
        # promote it, or a refused stamp reads as signed.
        row = self.row(arbiter_final=False,
                       arbiter={"mode": "live",
                                "chosen_engine": "goat"})
        self.assertFalse(leg_parity.arbiter_final(row))
        self.assertFalse(board_presentation.arbiter_final(row))
        self.assertTrue(board_presentation.audit_blocked(row))
        self.assertEqual(
            release_gates.audit_disposition(row)["status"],
            "hard_block")

    def test_explicit_stamps_are_the_signed_detection(self):
        self.assertTrue(leg_parity.arbiter_final(
            {"arbiter_final": True}))
        self.assertTrue(leg_parity.arbiter_final(
            {"source": "arbiter_final"}))
        # An explicit false stamp wins over a copied source
        # label: the producer refused or never applied that
        # final, and no reader may resurrect it.
        self.assertFalse(leg_parity.arbiter_final(
            {"arbiter_final": False, "source": "arbiter_final",
             "arbiter": {"mode": "live"}}))


class TestReconciliationCountsAppliedRows(unittest.TestCase):
    def build_record(self, future_only=True):
        result = {
            "summary": {"chosen": 2, "chosen_goat": 1,
                        "chosen_oracle": 1, "producer_faults": 1},
            "fixtures": [
                {"event_id": "sr:match:1",
                 "final_pick": {"chosen_engine": "goat"}},
                {"event_id": "sr:match:2",
                 "final_pick": {"chosen_engine": "oracle"}},
                {"event_id": "sr:match:3", "final_pick": None},
            ],
        }
        applied = [
            {"eventId": "sr:match:1", "verdict": "SELECTION",
             "arbiter_final": True},
            {"eventId": "sr:match:2", "verdict": "NO_BET",
             "arbiter_final": False,
             "no_bet_reason": "gate blocked"},
            {"eventId": "sr:match:3", "verdict": "NO_BET",
             "arbiter_final": False},
            {"eventId": "sr:match:4", "verdict": "NO_BET",
             "arbiter_final": False},
            {"eventId": "sr:match:5", "verdict": "NO_BET",
             "arbiter_final": False},
            {"eventId": "sr:match:6", "verdict": "NO_BET",
             "arbiter_final": False},
            {"eventId": "sr:match:7", "verdict": "NO_BET",
             "arbiter_final": False},
        ]
        universe = [{"eventId": "sr:match:%d" % n}
                    for n in range(1, 8)]
        selected = universe[:5]
        skipped = [
            {"event_id": "sr:match:4",
             "reason": "srl_simulated: Simulated fixture"},
            {"event_id": "sr:match:5",
             "reason": "no exact offered markets"},
        ]
        buffer_exclusions = [{
            "event_id": "sr:match:6",
            "reason": "No bet (buffer): inside the buffer"}]
        return arbiter_producer.reconciliation_record(
            result, applied, universe, selected, skipped,
            buffer_exclusions if future_only else [],
            future_only=future_only)

    def test_signed_selections_counted_from_applied_rows(self):
        rec = self.build_record()
        self.assertEqual(rec["universe_verdict_rows"], 7)
        self.assertEqual(rec["arbiter_choices"], 2)
        self.assertEqual(rec["signed_selections"], 1)
        self.assertEqual(rec["producer_faults"], 1)
        self.assertEqual(
            rec["choice_to_selection_exclusion_count"], 1)
        exclusion = rec["choice_to_selection_exclusions"][0]
        self.assertEqual(exclusion["event_id"], "sr:match:2")
        self.assertIn("No bet", exclusion["reason"])
        self.assertEqual(rec["buffer_exclusions"], 1)
        self.assertEqual(rec["producer_skipped"], 2)
        self.assertEqual(
            len(rec["producer_skipped_entries"]), 2)
        self.assertEqual(
            rec["producer_skipped_by_reason"],
            {"srl_simulated: Simulated fixture": 1,
             "no exact offered markets": 1})
        self.assertEqual(
            rec["not_considered_for_signing_count"], 1)
        self.assertIn("1 signed selection", rec["plain"])
        self.assertNotIn("every choice is a signed selection",
                         rec["plain"])

    def test_all_fixtures_pass_prints_no_buffer_sentence(self):
        rec = self.build_record(future_only=False)
        self.assertEqual(rec["buffer_exclusions"], 0)
        self.assertIn("did not run", rec["plain"])
        self.assertNotIn(
            "excluded by name before signing", rec["plain"])


class TestCensusReasonsFailClosed(unittest.TestCase):
    def test_empty_category_without_reason_fails_census_closed(self):
        census = arbiter_producer.category_population_census(
            {"three_odds": {"legs": [], "empty_reason": None},
             "lottery_ticket": {
                 "legs": [{"event_id": "sr:match:1"}],
                 "empty_reason": None}},
            ["sr:match:1", "sr:match:2"],
            uncovered_reasons={
                "sr:match:2": "lottery_full_40: Lottery already "
                              "carries forty legs"})
        self.assertFalse(census["census_complete"])
        self.assertEqual(
            census["empty_categories_without_reason"],
            ["three_odds"])
        self.assertIn("without a named reason", census["plain"])
        self.assertNotIn("empty with a named reason each",
                         census["plain"])
        self.assertEqual(
            census["finals_uncovered"],
            [{"event_id": "sr:match:2",
              "reason": "lottery_full_40: Lottery already "
                        "carries forty legs"}])

    def test_uncovered_final_without_pool_reason_is_unexplained(self):
        census = arbiter_producer.category_population_census(
            {"lottery_ticket": {"legs": [],
                                "empty_reason": "no candidate"}},
            ["sr:match:9"])
        self.assertTrue(census["census_complete"])
        uncovered = census["finals_uncovered"][0]
        self.assertEqual(uncovered["event_id"], "sr:match:9")
        self.assertIn("unexplained", uncovered["reason"])


class TestSyntheticParityBoundaryPendingRuling(unittest.TestCase):
    """The audit label on a synthetic leg, a different market
    from the signed final, still fences through parity. That
    fence is Peter's pending ruling: keep it, narrow it to its
    own market, or remove it. Lane 229 does not remove it and
    does not claim the audit fence is closed. The exact signed
    leg reaches slips, proven above. The synthetic leg stays
    fenced until Peter rules.
    """

    def test_synthetic_leg_still_fenced_by_parity_evidence_floor(self):
        verdict = final_row(implied_prob=63.3)
        synthetic = {
            "eventId": verdict["eventId"],
            "market": "Over/Under", "specifier": "total=1.5",
            "outcome": "Over 1.5", "odds": 1.17,
            "confidence": 80.0, "c_hat": 80.0,
            "ev_value": round(80.0 * 1.17 - 100.0, 1),
            "sourced_from": "family_best_line",
            "evidence_verdict": "NOT_SUPPORTED",
        }
        record = leg_parity.stamp_parity(synthetic, verdict)
        self.assertFalse(record["ok"])
        self.assertIn("evidence_floor", record["reasons"])
        self.assertTrue(leg_parity.parity_required(synthetic))

    def test_exact_signed_leg_admission_stays_open(self):
        cfg = slip_builder.load_config(CONFIG)
        ok, reasons = slip_builder.slip_admission(
            final_row(), cfg, "lottery_ticket")
        self.assertTrue(ok, reasons)


class TestStaleContractCommentsRemoved(unittest.TestCase):
    def test_no_comment_rebuilds_the_signed_final_fence(self):
        stale = {
            "slip_builder.py": "no slip at all, Lottery included",
            "leg_parity.py": "block every slip at booking too",
            "release_gates.py": "hard-block everywhere",
            "board_presentation.py": "hard block, Q4",
        }
        for name, phrase in stale.items():
            with open(os.path.join(STAGE, name),
                      encoding="utf-8") as fh:
                self.assertFalse(phrase in fh.read(), name)


if __name__ == "__main__":
    unittest.main()
