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
import oracle_views  # noqa: E402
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
        # No bound fresh audit rides final_row, so the exact
        # signed final carries both printed labels, stale
        # included, and is never hard blocked (30 Dec 2026
        # board blockers).
        disp = release_gates.audit_disposition(final_row())
        self.assertEqual(disp["status"], "ok")
        self.assertEqual(disp["reasons"],
                         ["audit_not_supported", "audit_stale"])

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


class TestSyntheticAuditFenceOwnMarketA1(unittest.TestCase):
    """A1 adopted 25 Dec 2026 under Peter delegated approval.

    The synthetic audit fence narrows to its own market.
    A cross-market synthetic leg carries the audit label
    printed and penalty-ranked and never fences on it, in
    parity, admission and oracle views. An own-market
    synthetic leg keeps the audit fence. Thin data fences
    either way. The exact signed leg is settled and ships
    labelled on every surface.
    """

    def synthetic(self, verdict, **kw):
        leg = {
            "eventId": verdict["eventId"],
            "market": "Over/Under", "specifier": "total=1.5",
            "outcome": "Over 1.5", "odds": 1.17,
            "confidence": 80.0, "c_hat": 80.0,
            "ev_value": round(80.0 * 1.17 - 100.0, 1),
            "sourced_from": "family_best_line",
            "evidence_verdict": "NOT_SUPPORTED",
        }
        leg.update(kw)
        return leg

    def test_cross_market_synthetic_labelled_not_fenced_parity(self):
        verdict = final_row(implied_prob=63.3)
        synthetic = self.synthetic(verdict)
        record = leg_parity.stamp_parity(synthetic, verdict)
        self.assertTrue(record["ok"], record)
        self.assertNotIn("evidence_floor", record["reasons"])
        self.assertIn("audit_not_supported", record["labels"])
        self.assertTrue(leg_parity.parity_required(synthetic))
        self.assertEqual(
            leg_parity.audit_block_reasons(synthetic), [])

    def test_own_market_synthetic_still_fenced_parity(self):
        verdict = final_row(implied_prob=63.3)
        synthetic = self.synthetic(
            verdict, market=verdict["market"],
            specifier="total=1.5", outcome="Over 1.5")
        record = leg_parity.stamp_parity(synthetic, verdict)
        self.assertFalse(record["ok"])
        self.assertIn("evidence_floor", record["reasons"])
        self.assertIn(
            "audit_not_supported",
            leg_parity.audit_block_reasons(synthetic))

    def test_cross_market_synthetic_admission_label_penalty(self):
        cfg = slip_builder.load_config(CONFIG)
        verdict = final_row()
        synthetic = self.synthetic(
            verdict, odds=1.9, confidence=60.0,
            ranking_penalty_pts=0.0, gate_labels=[])
        ok, reasons = slip_builder.slip_admission(
            synthetic, cfg, "lottery_ticket", verdict=verdict)
        self.assertTrue(ok, reasons)
        self.assertIn(
            "audit_not_supported", synthetic["gate_labels"])
        self.assertEqual(synthetic["ranking_penalty_pts"], 25.0)
        self.assertIn(
            "audit_not_supported",
            slip_builder.slip_ranking_labels(
                synthetic, cfg, "lottery_ticket",
                verdict=verdict))
        # Idempotent: a second admission adds no second penalty.
        ok, reasons = slip_builder.slip_admission(
            synthetic, cfg, "lottery_ticket", verdict=verdict)
        self.assertTrue(ok, reasons)
        self.assertEqual(synthetic["ranking_penalty_pts"], 25.0)

    def test_cross_market_synthetic_thin_still_fences(self):
        cfg = slip_builder.load_config(CONFIG)
        verdict = final_row(thin_data=True)
        synthetic = self.synthetic(
            verdict, odds=1.9, confidence=60.0, thin_data=True)
        ok, reasons = slip_builder.slip_admission(
            synthetic, cfg, "lottery_ticket", verdict=verdict)
        self.assertFalse(ok)
        self.assertIn("thin_data", reasons)
        self.assertNotIn("audit_not_supported", reasons)

    def test_own_market_synthetic_admission_audit_fence(self):
        cfg = slip_builder.load_config(CONFIG)
        verdict = final_row()
        synthetic = self.synthetic(
            verdict, market=verdict["market"],
            specifier="total=1.5", outcome="Over 1.5",
            odds=1.9, confidence=60.0)
        ok, reasons = slip_builder.slip_admission(
            synthetic, cfg, "lottery_ticket", verdict=verdict)
        self.assertFalse(ok)
        self.assertIn("audit_not_supported", reasons)

    def test_oracle_views_cross_market_and_exact_ship_labelled(self):
        verdict = final_row(
            implied_prob=63.3, gate_labels=[], ranking_penalty_pts=0.0,
            priced_legs=[{
                "market": "Over/Under", "specifier": "total=1.5",
                "outcome": "Over 1.5", "odds": 1.17,
                "confidence": 80.0,
                "evidence_verdict": "NOT_SUPPORTED"}])
        views = oracle_views.build_oracle_views([verdict])
        ladder = views["oracle_ladder_over15"]["legs"]
        self.assertEqual(len(ladder), 1, views["oracle_ladder_over15"])
        self.assertIn(
            "audit_not_supported", ladder[0]["gate_labels"])
        best = views["oracle_stats_best"]["legs"]
        self.assertEqual(len(best), 1, views["oracle_stats_best"])
        self.assertIn(
            "audit_not_supported", best[0]["gate_labels"])

    def test_exact_signed_leg_admission_stays_open(self):
        cfg = slip_builder.load_config(CONFIG)
        ok, reasons = slip_builder.slip_admission(
            final_row(), cfg, "lottery_ticket")
        self.assertTrue(ok, reasons)


class TestLane284ReReviewRepair(unittest.TestCase):
    """Lane 261 findings, repaired lane 284, 25 Dec 2026.

    The signed corners card split from the slip builder, the
    reconciliation trusted summary counts, the census failed
    open on empty categories and identifierless legs, and a
    synthetic leg borrowed the signed final exemption at
    admission. Each surface must read the exact signed leg
    one way, and every count must reconcile or name its fault.
    """

    NOW = datetime(2026, 12, 25, 13, 50, tzinfo=WAT)

    def setUp(self):
        self.cfg = slip_builder.load_config(CONFIG)

    def corners_row(self, **kw):
        base = dict(market="Total Corners", specifier="total=8.5",
                    outcome="Over 8.5", market_family="corners",
                    implied_prob=63.3, slip_eligible=True)
        base.update(kw)
        return final_row(**base)

    def test_signed_corners_final_agrees_on_every_surface(self):
        row = self.corners_row()
        ok, reason = slip_builder.eligibility(row, self.cfg)
        self.assertTrue(ok, reason)
        ok, reasons = slip_builder.slip_admission(
            dict(row), self.cfg, "lottery_ticket", verdict=row)
        self.assertTrue(ok, reasons)
        self.assertTrue(
            board_presentation.gate_pass(row, self.NOW))
        self.assertEqual(
            board_presentation.watchlist_reason(row, self.NOW), "")
        # Headlines keep the stricter positive-proof bar: slip
        # eligible never means crowned.
        self.assertFalse(
            board_presentation.headline_pass(row, self.NOW))

    def test_unsigned_corners_lambda_still_watchlists(self):
        row = self.corners_row(
            arbiter_final=False, arbiter=None,
            evidence_verdict="SUPPORTED", gate_labels=[],
            goal_verifier={"action": "KEEP",
                           "evidence_audit": {
                               "verdict": "SUPPORTED"}})
        self.assertFalse(
            board_presentation.gate_pass(row, self.NOW))
        self.assertIn(
            "corners lambda not sourced",
            board_presentation.watchlist_reason(row, self.NOW))

    def test_reconciliation_names_summary_mismatch_as_fault(self):
        result = {
            "summary": {"chosen": 5, "chosen_goat": 4,
                        "chosen_oracle": 2, "producer_faults": 0},
            "fixtures": [
                {"event_id": "sr:match:1",
                 "final_pick": {"chosen_engine": "goat"}},
                {"event_id": "sr:match:2",
                 "final_pick": {"chosen_engine": "oracle"}},
            ],
        }
        applied = [
            {"eventId": "sr:match:1", "verdict": "SELECTION",
             "arbiter_final": True},
            {"eventId": "sr:match:2", "verdict": "NO_BET",
             "arbiter_final": False},
        ]
        universe = [{"eventId": "sr:match:1"},
                    {"eventId": "sr:match:2"}]
        rec = arbiter_producer.reconciliation_record(
            result, applied, universe, universe, [], [])
        self.assertFalse(rec["counts_consistent"])
        self.assertEqual(rec["final_pick_choices"], 2)
        faults = " ".join(rec["reconciliation_faults"])
        self.assertIn("summary chosen 5", faults)
        self.assertIn("2 fixtures with a final pick", faults)
        self.assertIn("chosen GOAT 4 plus chosen Oracle 2", faults)
        self.assertIn("Fault:", rec["plain"])
        self.assertIn("does not reconcile", rec["plain"])

    def test_reconciliation_consistent_counts_carry_no_fault(self):
        rec = TestReconciliationCountsAppliedRows(
            "test_signed_selections_counted_from_applied_rows"
        ).build_record()
        self.assertTrue(rec["counts_consistent"])
        self.assertEqual(rec["reconciliation_faults"], [])
        self.assertEqual(rec["final_pick_choices"], 2)
        self.assertNotIn("Fault:", rec["plain"])

    def test_duplicate_applied_rows_named_not_double_counted(self):
        result = {
            "summary": {"chosen": 1, "chosen_goat": 1,
                        "chosen_oracle": 0, "producer_faults": 0},
            "fixtures": [{"event_id": "sr:match:1",
                          "final_pick": {
                              "chosen_engine": "goat"}}],
        }
        applied = [
            {"eventId": "sr:match:1", "verdict": "SELECTION",
             "arbiter_final": True},
            {"eventId": "sr:match:1", "verdict": "NO_BET",
             "arbiter_final": False},
        ]
        universe = [{"eventId": "sr:match:1"}]
        rec = arbiter_producer.reconciliation_record(
            result, applied, universe, universe, [], [])
        self.assertEqual(rec["signed_selections"], 1)
        self.assertEqual(rec["signed_selection_event_ids"],
                         ["sr:match:1"])
        self.assertEqual(
            rec["choice_to_selection_exclusion_count"], 0)
        self.assertEqual(rec["duplicate_applied_event_ids"],
                         ["sr:match:1"])
        self.assertFalse(rec["counts_consistent"])
        self.assertIn("duplicate applied rows", rec["plain"])

    def test_empty_census_beside_signed_finals_fails_closed(self):
        census = arbiter_producer.category_population_census(
            {}, ["sr:match:1"])
        self.assertFalse(census["census_complete"])
        # A10: funnel census is a fix-item trigger, never a
        # withholding gate by itself.
        self.assertTrue(census["fix_item_trigger"])
        self.assertFalse(census["withholding_gate"])
        self.assertIn("no categories were built",
                      census["plain"])
        self.assertIn("never a withholding gate",
                      census["plain"])
        failed = arbiter_producer.category_population_census(
            {}, [], builder_status="failed_closed")
        self.assertFalse(failed["census_complete"])
        self.assertIn("builder failed closed", failed["plain"])

    def test_identifierless_leg_is_malformed_never_unique(self):
        census = arbiter_producer.category_population_census(
            {"lottery_ticket": {
                "legs": [{"market": "Over/Under"},
                         {"event_id": None},
                         {"event_id": "sr:match:1"}],
                "empty_reason": None}},
            ["sr:match:1"])
        self.assertFalse(census["census_complete"])
        self.assertEqual(census["malformed_legs"], 2)
        self.assertEqual(
            census["categories"]["lottery_ticket"]
            ["unique_fixtures"], 1)
        self.assertIn("malformed", census["plain"])
        self.assertEqual(census["finals_covered_by_slip_legs"], 1)

    def test_duplicate_finals_deduped_and_named(self):
        census = arbiter_producer.category_population_census(
            {"lottery_ticket": {
                "legs": [{"event_id": "sr:match:1"}],
                "empty_reason": None}},
            ["sr:match:1", "sr:match:1"])
        self.assertEqual(census["signed_finals"], 1)
        self.assertEqual(census["duplicate_final_event_ids"],
                         ["sr:match:1"])
        self.assertFalse(census["census_complete"])
        self.assertIn("duplicate signed final", census["plain"])

    def test_pool_code_reason_translated_to_plain_words(self):
        census = arbiter_producer.category_population_census(
            {"lottery_ticket": {"legs": [],
                                "empty_reason": "no candidate"}},
            ["sr:match:1", "sr:match:2"],
            uncovered_reasons={
                "sr:match:1": "clean_capacity",
                "sr:match:2": "slip_contract:audit_stale"})
        reasons = {row["event_id"]: row["reason"]
                   for row in census["finals_uncovered"]}
        self.assertIn("clean slips had no capacity",
                      reasons["sr:match:1"])
        self.assertIn("clean_capacity", reasons["sr:match:1"])
        self.assertIn("slip contract check",
                      reasons["sr:match:2"])
        self.assertNotEqual(reasons["sr:match:1"], "clean_capacity")

    def test_synthetic_leg_keeps_thin_at_admission_a1(self):
        verdict = final_row(thin_data=True)
        synthetic = {
            "eventId": verdict["eventId"],
            "market": "Over/Under", "specifier": "total=2.5",
            "outcome": "Over 2.5", "odds": 1.9,
            "confidence": 60.0,
            "evidence_verdict": "NOT_SUPPORTED",
            "thin_data": True,
            "sourced_from": "family_best_line",
            # A copied signed stamp on a different market is
            # still a synthetic leg, never the exact final.
            "arbiter_final": True,
        }
        # A1: this synthetic leg is cross-market, so the
        # audit label prints and penalty-ranks and never
        # fences; thin data still fences it at admission.
        ok, reasons = slip_builder.slip_admission(
            synthetic, self.cfg, "lottery_ticket",
            verdict=verdict)
        self.assertFalse(ok)
        self.assertNotIn("audit_not_supported", reasons)
        self.assertIn("thin_data", reasons)
        self.assertIn(
            "audit_not_supported", synthetic["gate_labels"])

    def test_exact_signed_leg_copy_stays_admitted(self):
        verdict = final_row(thin_data=True)
        # Specifier format alone never splits the exact leg:
        # total=0.5 on the verdict and 0.5 on the leg copy
        # name the same line.
        exact_copy = dict(verdict, specifier="0.5")
        ok, reasons = slip_builder.slip_admission(
            exact_copy, self.cfg, "lottery_ticket",
            verdict=verdict)
        self.assertTrue(ok, reasons)


class TestLane350ArbiterRepair2(unittest.TestCase):
    """Lane 338 findings, repaired lane 350, 25 Dec 2026.

    The exact signed leg must read one way at parity, family
    and final fence. A copied stamp never widens thin scope.
    Missing counts fault by name. The A1 penalty is enforced
    at 25 whether or not the label arrived first. An absent
    specifier proves the signed line only when the signed
    specifier is absent and the outcome carries the line.
    """

    def setUp(self):
        self.cfg = slip_builder.load_config(CONFIG)

    def test_exact_signed_not_supported_parity_ok_labelled(self):
        verdict = final_row(implied_prob=63.3, ev_value=-2.0)
        leg = dict(verdict)
        record = leg_parity.stamp_parity(leg, verdict)
        self.assertTrue(record["ok"], record)
        self.assertNotIn("evidence_floor", record["reasons"])
        self.assertIn("audit_not_supported", record["labels"])
        self.assertEqual(leg_parity.audit_block_reasons(leg), [])
        self.assertTrue(
            leg_parity.slip_admission_ok("steady_5", leg))
        ok, reasons = slip_builder.slip_admission(
            dict(verdict), self.cfg, "steady_5", verdict=verdict)
        self.assertTrue(ok, reasons)

    def test_thin_cross_market_copied_stamp_fences_parity(self):
        verdict = final_row(thin_data=True, implied_prob=63.3)
        synthetic = {
            "eventId": verdict["eventId"], "market": "Over/Under",
            "specifier": "total=1.5", "outcome": "Over 1.5",
            "odds": 1.9, "confidence": 60.0, "thin_data": True,
            "arbiter_final": True,
            "evidence_verdict": "NOT_SUPPORTED",
            "implied_prob": 60.0,
            "parity": {"verdict_market": verdict["market"],
                       "verdict_outcome": verdict["outcome"],
                       "verdict_specifier": verdict["specifier"]},
        }
        for category in ("steady_5", "lottery_ticket"):
            reasons = leg_parity.admission_reasons(
                category, dict(synthetic))
            self.assertIn("thin_data", reasons, category)
            self.assertFalse(leg_parity.slip_admission_ok(
                category, dict(synthetic)), category)
        exact = dict(verdict)
        exact["parity"] = {
            "verdict_market": verdict["market"],
            "verdict_outcome": verdict["outcome"],
            "verdict_specifier": verdict["specifier"]}
        self.assertNotIn(
            "thin_data",
            leg_parity.admission_reasons("steady_5", exact))

    def test_reconciliation_missing_split_faults_no_none(self):
        result = {
            "summary": {"chosen": 1},
            "fixtures": [{"event_id": "sr:match:1",
                          "final_pick": {
                              "chosen_engine": "goat"}}],
        }
        applied = [{"eventId": "sr:match:1",
                    "verdict": "SELECTION",
                    "arbiter_final": True}]
        universe = [{"eventId": "sr:match:1"}]
        rec = arbiter_producer.reconciliation_record(
            result, applied, universe, universe, [], [])
        self.assertFalse(rec["counts_consistent"])
        faults = " ".join(rec["reconciliation_faults"])
        self.assertIn("chosen GOAT", faults)
        self.assertIn("chosen Oracle", faults)
        self.assertIn("producer faults", faults)
        self.assertNotIn("None", rec["plain"])

    def test_prelabelled_cross_market_penalty_enforced_25(self):
        verdict = final_row()
        synthetic = {
            "eventId": verdict["eventId"], "market": "Over/Under",
            "specifier": "total=1.5", "outcome": "Over 1.5",
            "odds": 1.9, "confidence": 60.0,
            "evidence_verdict": "NOT_SUPPORTED",
            "gate_labels": ["audit_not_supported"],
            "ranking_penalty_pts": 0.0,
        }
        for _ in range(2):
            ok, reasons = slip_builder.slip_admission(
                synthetic, self.cfg, "steady_5", verdict=verdict)
            self.assertTrue(ok, reasons)
            self.assertEqual(
                synthetic["ranking_penalty_pts"], 25.0)
        verdict = final_row(
            implied_prob=63.3, gate_labels=[],
            ranking_penalty_pts=0.0,
            priced_legs=[{
                "market": "Over/Under", "specifier": "total=1.5",
                "outcome": "Over 1.5", "odds": 1.17,
                "confidence": 80.0,
                "evidence_verdict": "NOT_SUPPORTED",
                "gate_labels": ["audit_not_supported"],
                "ranking_penalty_pts": 0.0}])
        views = oracle_views.build_oracle_views([verdict])
        ladder = views["oracle_ladder_over15"]["legs"]
        self.assertEqual(len(ladder), 1, views)
        self.assertEqual(ladder[0]["ranking_penalty_pts"], 25.0)

    def test_specifier_absent_generic_outcome_not_exact(self):
        verdict = final_row(
            market="Over/Under", specifier="total=1.5",
            outcome="Over", implied_prob=63.3)
        leg = dict(verdict, specifier=None)
        record = leg_parity.stamp_parity(dict(leg), verdict)
        self.assertFalse(record["ok"], record)
        self.assertIn("evidence_floor", record["reasons"])
        ok, reasons = slip_builder.slip_admission(
            dict(leg), self.cfg, "steady_5", verdict=verdict)
        self.assertFalse(ok)
        self.assertIn("audit_not_supported", reasons)
        priced = final_row(
            market="Over/Under", specifier="total=1.5",
            outcome="Over", implied_prob=63.3, gate_labels=[],
            ranking_penalty_pts=0.0,
            priced_legs=[{
                "market": "Over/Under", "specifier": None,
                "outcome": "Over", "odds": 1.9,
                "confidence": 60.0,
                "evidence_verdict": "NOT_SUPPORTED"}])
        views = oracle_views.build_oracle_views([priced])
        shipped = [leg for view in views.values()
                   for leg in view["legs"]
                   if leg["outcome"] == "Over"
                   and not leg.get("specifier")]
        self.assertEqual(shipped, [], views)

    def test_specifier_absent_exact_when_line_in_outcome(self):
        verdict = final_row(
            market="Over/Under", specifier="",
            outcome="Over 1.5", implied_prob=63.3,
            ev_value=-2.0)
        leg = dict(verdict, specifier=None)
        record = leg_parity.stamp_parity(dict(leg), verdict)
        self.assertTrue(record["ok"], record)
        self.assertIn("audit_not_supported", record["labels"])
        ok, reasons = slip_builder.slip_admission(
            dict(leg), self.cfg, "steady_5", verdict=verdict)
        self.assertTrue(ok, reasons)

    def test_market_alias_canonical_own_market_identity(self):
        verdict = final_row(
            market="Both Halves Under X.5",
            specifier="total=1.5", outcome="No",
            implied_prob=63.3, ev_value=-2.0)
        exact = dict(verdict, market="Both Halves Under 1.5")
        record = leg_parity.stamp_parity(dict(exact), verdict)
        self.assertTrue(record["ok"], record)
        self.assertIn("audit_not_supported", record["labels"])
        synthetic = dict(
            exact, outcome="Yes", sourced_from="family_best_line")
        record = leg_parity.stamp_parity(
            dict(synthetic), verdict)
        self.assertFalse(record["ok"], record)
        self.assertIn("evidence_floor", record["reasons"])

    def test_census_category_list_named_fault_no_crash(self):
        census = arbiter_producer.category_population_census(
            {"steady_5": [{"event_id": "sr:match:1"}]},
            ["sr:match:1"])
        self.assertFalse(census["census_complete"])
        self.assertIn("steady_5", census["plain"])
        self.assertIn("malformed", census["plain"])
        census = arbiter_producer.category_population_census(
            [{"steady_5": {"legs": []}}], ["sr:match:1"])
        self.assertFalse(census["census_complete"])
        self.assertIn("malformed", census["plain"])


class TestLane386ArbiterRepair3(unittest.TestCase):
    """Lane 367 findings, repaired lane 386, 25 Dec 2026.

    The parity record must store the signed identity through
    the same bookAs-aware reader exact_signed_leg judges by,
    so parity, audit block and admission cannot split on a
    bookAs-only field. Formatting variants of the exact leg
    (total=2.50, double-spaced outcome) stay exact, and a
    string gate_labels value is one label, never char-split.
    """

    def test_signed_specifier_only_in_bookas_agrees(self):
        verdict = final_row(
            market="Both Halves Under 1.5", specifier=None,
            outcome="No", implied_prob=63.3, ev_value=-2.0,
            bookAs={"specifier": "total=1.5"})
        leg = dict(verdict, specifier="total=1.5")
        del leg["bookAs"]
        record = leg_parity.stamp_parity(leg, verdict)
        self.assertTrue(record["ok"], record)
        self.assertEqual(record["verdict_specifier"], "total=1.5")
        self.assertEqual(leg_parity.audit_block_reasons(leg), [])
        self.assertNotIn(
            "audit_not_supported",
            leg_parity.admission_reasons("steady_5", leg))

    def test_signed_outcome_only_in_bookas_agrees(self):
        verdict = final_row(
            outcome=None, implied_prob=63.3, ev_value=-2.0,
            bookAs={"outcome": "Over 0.5"})
        leg = dict(verdict, outcome="Over 0.5")
        del leg["bookAs"]
        record = leg_parity.stamp_parity(leg, verdict)
        self.assertTrue(record["ok"], record)
        self.assertEqual(record["verdict_outcome"], "Over 0.5")
        self.assertEqual(leg_parity.audit_block_reasons(leg), [])
        self.assertNotIn(
            "audit_not_supported",
            leg_parity.admission_reasons("steady_5", leg))

    def test_signed_market_only_in_bookas_synthetic_fences(self):
        verdict = final_row(
            market=None, specifier="total=1.5", outcome="No",
            implied_prob=63.3, ev_value=-2.0,
            bookAs={"market": "Both Halves Under 1.5"})
        leg = dict(verdict, market="Both Halves Under 1.5",
                   outcome="Yes",
                   sourced_from="family_best_line")
        del leg["bookAs"]
        record = leg_parity.stamp_parity(leg, verdict)
        self.assertFalse(record["ok"], record)
        self.assertIn("evidence_floor", record["reasons"])
        self.assertEqual(
            record["verdict_market"], "Both Halves Under 1.5")
        self.assertIn("audit_not_supported",
                      leg_parity.audit_block_reasons(leg))
        self.assertIn(
            "audit_not_supported",
            leg_parity.admission_reasons("steady_5", leg))
        self.assertFalse(
            leg_parity.slip_admission_ok("steady_5", leg))

    def test_numeric_specifier_and_spaced_outcome_exact(self):
        verdict = final_row(
            market="Over/Under", specifier="total=2.5",
            outcome="Over 2.5", implied_prob=63.3,
            ev_value=-2.0)
        leg = dict(verdict, specifier="total=2.50",
                   outcome="Over  2.5")
        self.assertEqual(
            leg_parity.signed_leg_identity(leg),
            leg_parity.signed_leg_identity(verdict))
        self.assertTrue(leg_parity.exact_signed_leg(leg, verdict))
        record = leg_parity.stamp_parity(leg, verdict)
        self.assertTrue(record["ok"], record)
        self.assertEqual(leg_parity.audit_block_reasons(leg), [])

    def test_string_gate_labels_never_char_split(self):
        leg = {"gate_labels": "audit_not_supported",
               "ranking_penalty_pts": 0.0, "combined_score": 55.0}
        leg_parity.stamp_audit_label_penalty(leg)
        self.assertEqual(leg["gate_labels"],
                         ["audit_not_supported"])
        self.assertEqual(leg["ranking_penalty_pts"], 25.0)
        leg = {"gate_labels": "thin_data",
               "ranking_penalty_pts": 0.0}
        leg_parity.stamp_audit_label_penalty(leg)
        self.assertEqual(
            leg["gate_labels"],
            ["thin_data", "audit_not_supported"])
        self.assertEqual(leg["ranking_penalty_pts"], 25.0)


class TestLane411ArbiterRepair4(unittest.TestCase):
    """Lane 398 findings, repaired lane 411, 25 Dec 2026.

    A blank top-level signed field is absent, so bookAs and
    alias keys supply it. A legacy parity record naming a
    specifier or outcome with an empty verdict_market fails
    closed. Integer gate_labels never crashes a stamper, and
    specifier decimals compare exactly with non-finite values
    refused.
    """

    def test_blank_signed_market_falls_through_to_bookas(self):
        verdict = final_row(
            market="  ", specifier="total=1.5", outcome="No",
            implied_prob=63.3, ev_value=-2.0,
            bookAs={"market": "Both Halves Under 1.5"})
        exact = dict(verdict, market="Both Halves Under 1.5")
        del exact["bookAs"]
        record = leg_parity.stamp_parity(exact, verdict)
        self.assertTrue(record["ok"], record)
        self.assertEqual(
            record["verdict_market"], "Both Halves Under 1.5")
        self.assertEqual(leg_parity.audit_block_reasons(exact), [])
        self.assertNotIn(
            "audit_not_supported",
            leg_parity.admission_reasons("steady_5", exact))
        synthetic = dict(
            exact, outcome="Yes", sourced_from="family_best_line")
        record = leg_parity.stamp_parity(synthetic, verdict)
        self.assertFalse(record["ok"], record)
        self.assertIn("evidence_floor", record["reasons"])
        self.assertIn("audit_not_supported",
                      leg_parity.audit_block_reasons(synthetic))
        self.assertFalse(
            leg_parity.slip_admission_ok("steady_5", synthetic))

    def test_blank_signed_outcome_and_specifier_fall_through(self):
        verdict = final_row(
            outcome=" ", implied_prob=63.3, ev_value=-2.0,
            bookAs={"outcome": "Over 0.5"})
        leg = dict(verdict, outcome="Over 0.5")
        del leg["bookAs"]
        record = leg_parity.stamp_parity(leg, verdict)
        self.assertTrue(record["ok"], record)
        self.assertEqual(record["verdict_outcome"], "Over 0.5")
        self.assertEqual(leg_parity.audit_block_reasons(leg), [])

        verdict = final_row(
            specifier=" ", implied_prob=63.3, ev_value=-2.0,
            bookAs={"specifier": "total=0.5"})
        leg = dict(verdict, specifier="total=0.5")
        del leg["bookAs"]
        record = leg_parity.stamp_parity(leg, verdict)
        self.assertTrue(record["ok"], record)
        self.assertEqual(record["verdict_specifier"], "total=0.5")
        self.assertEqual(leg_parity.audit_block_reasons(leg), [])

    def test_blank_signed_fields_fall_through_to_aliases(self):
        verdict = final_row(
            market="", market_name="Both Halves Under 1.5",
            specifier="total=1.5", outcome="",
            selection_desc="No", implied_prob=63.3, ev_value=-2.0)
        leg = dict(verdict, market="Both Halves Under 1.5",
                   outcome="No")
        record = leg_parity.stamp_parity(leg, verdict)
        self.assertTrue(record["ok"], record)
        self.assertEqual(
            record["verdict_market"], "Both Halves Under 1.5")
        self.assertEqual(record["verdict_outcome"], "No")
        self.assertEqual(leg_parity.audit_block_reasons(leg), [])

    def test_legacy_blank_verdict_market_fails_closed(self):
        for parity in (
                {"verdict_market": "",
                 "verdict_specifier": "total=1.5",
                 "verdict_outcome": "No"},
                {"verdict_market": "  ",
                 "verdict_specifier": "total=1.5"},
                {"verdict_market": None,
                 "verdict_outcome": "No"}):
            leg = final_row(
                market="Both Halves Under 1.5",
                specifier="total=1.5", outcome="Yes",
                sourced_from="family_best_line", parity=parity)
            self.assertFalse(
                leg_parity.exact_signed_leg(leg), parity)
            self.assertIn(
                "audit_not_supported",
                leg_parity.audit_block_reasons(leg), parity)
            self.assertFalse(
                leg_parity.slip_admission_ok("steady_5", leg),
                parity)

    def test_integer_gate_labels_never_crash_stampers(self):
        leg = {"gate_labels": 7, "ranking_penalty_pts": 0.0,
               "combined_score": 55.0}
        leg_parity.stamp_audit_label_penalty(leg)
        self.assertEqual(leg["gate_labels"],
                         ["audit_not_supported"])
        self.assertEqual(leg["ranking_penalty_pts"], 25.0)
        corners = {
            "market": "Corners - Over/Under",
            "market_family": "corners",
            "evidence_verdict": "WEAKLY_SUPPORTED",
            "gate_labels": 7, "ranking_penalty_pts": 0.0}
        labels = slip_builder._stamp_corners_labels(corners)
        self.assertIn("corners_audit_weakly_supported", labels)
        self.assertIsInstance(corners["gate_labels"], list)
        self.assertIn("corners_audit_weakly_supported",
                      corners["gate_labels"])

    def test_specifier_decimals_exact_and_finite(self):
        verdict = final_row(
            market="Over/Under", specifier="total=2.5",
            outcome="Over 2.5", implied_prob=63.3, ev_value=-2.0)
        near = dict(verdict, specifier="total=2.50000000001")
        self.assertNotEqual(
            leg_parity.signed_leg_identity(near),
            leg_parity.signed_leg_identity(verdict))
        self.assertFalse(
            leg_parity.exact_signed_leg(near, verdict))
        for specifier in ("total=nan", "total=inf",
                          "total=-inf", "total=Infinity"):
            bad_verdict = dict(verdict, specifier=specifier)
            bad_leg = dict(verdict, specifier=specifier)
            self.assertFalse(
                leg_parity.exact_signed_leg(
                    bad_leg, bad_verdict), specifier)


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


class TestLane447SignedProvenanceRepair(unittest.TestCase):
    """Unsigned cross-market legs keep the audit fence.

    Lane 447, 25 December 2026: the candidate exact suite
    failed the corners and clean-sheet cases because any
    unsigned verdict in another market read as signed
    cross-market. Parity reconstruction also invented signed
    provenance and borrowed the leg event. These tests pin
    the behaviour matrix across parity, admission, slip
    gate, release gate, verifier merge and oracle views.
    """

    def synthetic(self, verdict, **kw):
        leg = {
            "eventId": verdict["eventId"],
            "home": verdict.get("home"), "away": verdict.get("away"),
            "market": "Clean Sheet", "specifier": "",
            "outcome": "Home Yes", "odds": 1.9,
            "confidence": 60.0, "c_hat": 60.0,
            "implied_prob": 52.6,
            "ev_value": round(60.0 * 1.9 - 100.0, 1),
            "lb_ev": -0.05,
            "sourced_from": "family_best_line",
            "evidence_verdict": "NOT_SUPPORTED",
            "is_alt": True, "alt_reason": "family best line",
            "board_pick": {"market": verdict["market"],
                           "specifier": verdict["specifier"],
                           "outcome": verdict["outcome"]},
            "slip_leg": {"market": "Clean Sheet", "specifier": "",
                         "outcome": "Home Yes", "odds": 1.9},
        }
        leg.update(kw)
        return leg

    def unsigned_verdict(self):
        return final_row(
            arbiter_final=False, arbiter=None,
            market="Over/Under", specifier="total=2.5",
            outcome="Over 2.5", implied_prob=52.6)

    def test_unsigned_cross_market_clean_sheet_and_corners_fence(self):
        cfg = slip_builder.load_config(CONFIG)
        verdict = self.unsigned_verdict()
        for leg in (
                self.synthetic(verdict),
                self.synthetic(
                    verdict, market="Away Team Total Corners",
                    specifier="total=4.5", outcome="Over 4.5",
                    market_family="corners")):
            self.assertFalse(
                leg_parity.cross_market_synthetic(leg, verdict))
            ok, reasons = slip_builder.slip_admission(
                leg, cfg, "steady_5", verdict=verdict)
            self.assertFalse(ok, reasons)
            self.assertIn("audit_not_supported", reasons)

    def test_stamp_parity_stores_real_provenance_and_event(self):
        verdict = self.unsigned_verdict()
        leg = self.synthetic(verdict)
        record = leg_parity.stamp_parity(leg, verdict)
        self.assertFalse(record["ok"], record)
        self.assertIn("evidence_floor", record["reasons"])
        self.assertIs(record["verdict_arbiter_final"], False)
        self.assertEqual(
            record["verdict_event_id"], verdict["eventId"])
        self.assertIn(
            "audit_not_supported",
            leg_parity.audit_block_reasons(leg))

        signed = final_row(implied_prob=63.3)
        signed_leg = self.synthetic(signed)
        signed_record = leg_parity.stamp_parity(
            signed_leg, signed)
        self.assertTrue(signed_record["ok"], signed_record)
        self.assertIs(
            signed_record["verdict_arbiter_final"], True)
        self.assertEqual(
            signed_record["verdict_event_id"], signed["eventId"])
        self.assertEqual(
            leg_parity.audit_block_reasons(signed_leg), [])

    def test_audit_readback_provenance_matrix(self):
        verdict = final_row(implied_prob=63.3)
        base_parity = {
            "ok": True, "reasons": [],
            "verdict_market": verdict["market"],
            "verdict_specifier": verdict["specifier"],
            "verdict_outcome": verdict["outcome"],
            "verdict_event_id": verdict["eventId"],
            "verdict_arbiter_final": True,
        }
        cases = [
            ("missing provenance", {
                k: v for k, v in base_parity.items()
                if k != "verdict_arbiter_final"}, True),
            ("explicit false", dict(
                base_parity, verdict_arbiter_final=False), True),
            ("unreadable provenance", dict(
                base_parity, verdict_arbiter_final="true"), True),
            ("signed event missing", dict(
                base_parity, verdict_event_id=""), True),
            ("signed event mismatch", dict(
                base_parity, verdict_event_id="sr:match:other"),
             True),
            ("parity not ok", dict(base_parity, ok=False), True),
            ("parity ok missing", {
                k: v for k, v in base_parity.items()
                if k != "ok"}, True),
            ("signed cross market", dict(base_parity), False),
        ]
        for name, parity, fenced in cases:
            with self.subTest(name=name):
                leg = self.synthetic(
                    verdict, arbiter_final=True, parity=parity)
                reasons = leg_parity.audit_block_reasons(leg)
                self.assertEqual(
                    "audit_not_supported" in reasons, fenced,
                    reasons)

    def test_legacy_exact_own_stamp_and_explicit_false(self):
        verdict = final_row(implied_prob=63.3)
        legacy_parity = {
            "ok": True, "reasons": [],
            "verdict_market": verdict["market"],
            "verdict_specifier": verdict["specifier"],
            "verdict_outcome": verdict["outcome"],
        }
        exact = final_row(implied_prob=63.3, parity=legacy_parity)
        self.assertTrue(leg_parity.exact_signed_leg(exact))
        self.assertEqual(leg_parity.audit_block_reasons(exact), [])

        synthetic = self.synthetic(
            verdict, arbiter_final=True, parity=legacy_parity)
        self.assertFalse(leg_parity.exact_signed_leg(synthetic))
        self.assertIn(
            "audit_not_supported",
            leg_parity.audit_block_reasons(synthetic))

        explicit_false = final_row(
            implied_prob=63.3,
            parity=dict(legacy_parity,
                        verdict_event_id=verdict["eventId"],
                        verdict_arbiter_final=False))
        self.assertFalse(
            leg_parity.exact_signed_leg(explicit_false))
        self.assertIn(
            "audit_not_supported",
            leg_parity.audit_block_reasons(explicit_false))

    def test_exact_beside_unsigned_verdict_needs_signed_verdict(self):
        verdict = self.unsigned_verdict()
        leg = dict(
            verdict, arbiter_final=True,
            market=verdict["market"],
            specifier=verdict["specifier"],
            outcome=verdict["outcome"])
        self.assertFalse(
            leg_parity.exact_signed_leg(leg, verdict))
        cfg = slip_builder.load_config(CONFIG)
        ok, reasons = slip_builder.slip_admission(
            leg, cfg, "steady_5", verdict=verdict)
        self.assertFalse(ok, reasons)
        self.assertIn("audit_not_supported", reasons)

    def test_thin_unsigned_parity_fences_signed_cross_thin_only(self):
        verdict = final_row(implied_prob=63.3)
        unsigned = self.synthetic(
            verdict, thin_data=True,
            parity={
                "ok": True, "reasons": [],
                "verdict_market": verdict["market"],
                "verdict_specifier": verdict["specifier"],
                "verdict_outcome": verdict["outcome"],
                "verdict_event_id": verdict["eventId"],
                "verdict_arbiter_final": False})
        reasons = leg_parity.admission_reasons(
            "steady_5", unsigned)
        self.assertIn("thin_data", reasons)
        self.assertIn("audit_not_supported", reasons)

        signed = self.synthetic(verdict, thin_data=True)
        record = leg_parity.stamp_parity(signed, verdict)
        self.assertTrue(record["ok"], record)
        reasons = leg_parity.admission_reasons("steady_5", signed)
        self.assertIn("thin_data", reasons)
        self.assertNotIn("audit_not_supported", reasons)

    def test_slip_gate_audit_fence_beyond_parity_ok(self):
        import slip_gate
        verdict = final_row(implied_prob=63.3)
        leg = self.synthetic(
            verdict, arbiter_final=True,
            parity={
                "ok": True, "reasons": [],
                "verdict_market": verdict["market"],
                "verdict_specifier": verdict["specifier"],
                "verdict_outcome": verdict["outcome"]})
        record = slip_gate.validate_post_backfill(
            "steady_5", [leg], requested=1, cfg={})
        self.assertFalse(record["ok"], record)
        self.assertIn(
            "audit:", "; ".join(record["violations"]))
        kept, removed, _record = slip_gate.enforce_post_backfill(
            "steady_5", [leg], requested=1, cfg={})
        self.assertEqual(kept, [])
        self.assertEqual(
            [reason for _leg, reason in removed],
            ["audit_blocked"])

    def test_release_gate_reads_parity_provenance(self):
        verdict = final_row(implied_prob=63.3)
        for provenance in (None, False):
            parity = {
                "ok": True, "reasons": [],
                "verdict_market": verdict["market"],
                "verdict_specifier": verdict["specifier"],
                "verdict_outcome": verdict["outcome"],
                "verdict_event_id": verdict["eventId"],
            }
            if provenance is not None:
                parity["verdict_arbiter_final"] = provenance
            leg = self.synthetic(
                verdict, arbiter_final=True, parity=parity)
            disp = release_gates.audit_disposition(leg)
            self.assertEqual(disp["status"], "hard_block", disp)
        signed = self.synthetic(verdict)
        leg_parity.stamp_parity(signed, verdict)
        signed["arbiter_final"] = True
        # Cross-market synthetic leg, not the exact signed
        # final, with no bound fresh audit of its own leg:
        # stale audit keeps the hard block (30 Dec 2026 board
        # blockers; only the exact final is label-only).
        disp = release_gates.audit_disposition(signed)
        self.assertEqual(disp["status"], "hard_block", disp)
        self.assertEqual(disp["reasons"], ["audit_not_supported"])
        # The exact signed final itself stays label-only.
        disp = release_gates.audit_disposition(verdict)
        self.assertEqual(disp["status"], "ok", disp)
        self.assertIn("audit_not_supported", disp["reasons"])

    def test_verifier_lottery_merge_row_provenance_wins(self):
        import arbiter_board_verifier
        row = self.unsigned_verdict()
        leg = self.synthetic(
            row, arbiter_final=True,
            speculative_labels=["booking_safety_only"],
            parity={
                "ok": True, "reasons": [],
                "verdict_market": row["market"],
                "verdict_specifier": row["specifier"],
                "verdict_outcome": row["outcome"],
                "verdict_event_id": row["eventId"],
                "verdict_arbiter_final": True})
        merged = arbiter_board_verifier._lottery_admission_record(
            row, leg)
        self.assertIs(merged["arbiter_final"], False)
        self.assertIs(
            merged["parity"]["verdict_arbiter_final"], False)
        self.assertIn(
            "audit_not_supported",
            leg_parity.admission_reasons(
                "lottery_ticket", merged))
        self.assertFalse(leg_parity.slip_admission_ok(
            "lottery_ticket", merged))

    def test_oracle_views_unsigned_cross_market_drops(self):
        verdict = final_row(
            arbiter_final=False, arbiter=None,
            implied_prob=63.3, gate_labels=[],
            ranking_penalty_pts=0.0,
            priced_legs=[{
                "market": "Over/Under", "specifier": "total=1.5",
                "outcome": "Over 1.5", "odds": 1.17,
                "confidence": 80.0,
                "evidence_verdict": "NOT_SUPPORTED"}])
        views = oracle_views.build_oracle_views([verdict])
        self.assertEqual(
            views["oracle_ladder_over15"]["legs"], [])
        self.assertEqual(views["oracle_stats_best"]["legs"], [])

    def test_empty_parity_copied_stamp_named_limit_still_gated(self):
        verdict = final_row(implied_prob=63.3)
        leg = self.synthetic(
            verdict, arbiter_final=True, parity={})
        # Named limit: identity cannot be proven from the
        # stamp alone, so admission reads exact. Parity is
        # still required and the slip gate fences the empty
        # record without ok.
        self.assertTrue(leg_parity.exact_signed_leg(leg))
        self.assertEqual(leg_parity.audit_block_reasons(leg), [])
        self.assertTrue(leg_parity.parity_required(leg))
        import slip_gate
        kept, removed, _record = slip_gate.enforce_post_backfill(
            "steady_5", [leg], requested=1, cfg={})
        self.assertEqual(kept, [])
        self.assertEqual(
            [reason for _leg, reason in removed], ["parity_fail"])

    def test_shipped_legs_audit_beyond_parity_ok(self):
        row = self.unsigned_verdict()
        leg = self.synthetic(
            row, arbiter_final=True,
            parity={
                "ok": True, "reasons": [],
                "verdict_market": row["market"],
                "verdict_specifier": row["specifier"],
                "verdict_outcome": row["outcome"],
                "verdict_event_id": row["eventId"],
                "verdict_arbiter_final": True})
        slips = [{"category": "steady_5", "name": "Steady 5",
                  "legs": [leg]}]
        violations = leg_parity.audit_shipped_legs(slips, [row])
        self.assertTrue(
            any("audit blocked (audit_not_supported)" in v
                for v in violations), violations)

    def test_release_beside_unsigned_card_and_slip_contract(self):
        row = self.unsigned_verdict()
        leg = self.synthetic(
            row, arbiter_final=True, odds_age_hours=0.1,
            parity={
                "ok": True, "reasons": [],
                "verdict_market": row["market"],
                "verdict_specifier": row["specifier"],
                "verdict_outcome": row["outcome"],
                "verdict_event_id": row["eventId"],
                "verdict_arbiter_final": True})
        disp = release_gates.audit_disposition(leg, verdict=row)
        self.assertEqual(disp["status"], "hard_block", disp)
        violations = release_gates.slip_leg_violations(
            "steady_5", leg, verdict=row)
        self.assertIn("audit_not_supported", violations)
        # No card context: stored provenance decides, and an
        # explicit false record fences through slip contract
        # because a synthetic leg is not its own verdict.
        import slip_contract
        false_leg = self.synthetic(
            row, arbiter_final=True, odds_age_hours=0.1,
            parity={
                "ok": True, "reasons": [],
                "verdict_market": row["market"],
                "verdict_specifier": row["specifier"],
                "verdict_outcome": row["outcome"],
                "verdict_event_id": row["eventId"],
                "verdict_arbiter_final": False})
        reason = slip_contract.release_gate_reason(
            "steady_5", false_leg)
        self.assertIsNotNone(reason)
        self.assertIn("audit_not_supported", reason)

    def test_signed_row_verifier_merge_and_slip_gate_cross(self):
        import arbiter_board_verifier
        import slip_gate
        row = final_row(implied_prob=63.3)
        leg = self.synthetic(
            row, speculative_labels=["booking_safety_only"])
        record = leg_parity.stamp_parity(leg, row)
        self.assertTrue(record["ok"], record)
        merged = arbiter_board_verifier._lottery_admission_record(
            row, leg)
        self.assertIs(merged["arbiter_final"], True)
        self.assertEqual(
            leg_parity.audit_block_reasons(
                merged, verdict=row), [])
        kept, removed, gate = slip_gate.enforce_post_backfill(
            "steady_5", [leg], requested=1, cfg={})
        self.assertEqual(len(kept), 1, (removed, gate))
        self.assertEqual(removed, [])
        # Already-booked Overnight record keeps its exception
        # even when the audit label would fence a fresh leg.
        overnight = self.synthetic(
            self.unsigned_verdict(), early_pass_done=True,
            parity={"ok": True, "reasons": []})
        kept, removed, _gate = slip_gate.enforce_post_backfill(
            "overnight", [overnight], requested=1, cfg={})
        self.assertEqual(len(kept), 1, removed)

    def test_source_only_signed_stamp_and_thin_exact_provenance(self):
        row = final_row(
            arbiter_final=None, source="arbiter_final",
            implied_prob=63.3)
        leg = self.synthetic(row)
        record = leg_parity.stamp_parity(leg, row)
        self.assertIs(record["verdict_arbiter_final"], True)
        self.assertTrue(record["ok"], record)
        for parity in (
                {"ok": True, "verdict_market": row["market"],
                 "verdict_specifier": row["specifier"],
                 "verdict_outcome": row["outcome"],
                 "verdict_event_id": "sr:match:other",
                 "verdict_arbiter_final": True},
                {"ok": True, "verdict_market": row["market"],
                 "verdict_specifier": row["specifier"],
                 "verdict_outcome": row["outcome"],
                 "verdict_event_id": row["eventId"],
                 "verdict_arbiter_final": False}):
            thin_exact = final_row(
                implied_prob=63.3, thin_data=True, parity=parity)
            self.assertFalse(
                leg_parity.exact_signed_leg(thin_exact), parity)
            self.assertIn(
                "thin_data",
                leg_parity.admission_reasons(
                    "steady_5", thin_exact), parity)

def exact_row(event_id="sr:match:a", **kw):
    row = {
        "eventId": event_id, "home": "Home " + event_id,
        "away": "Away " + event_id, "league": "Premier League",
        "level": "Senior",
        "kickoff_wat": "2026-12-26 16:00:00+01:00",
        "verdict": "SELECTION", "market": "Double Chance",
        "specifier": "", "outcome": "Home or Draw",
        "odds": 1.5, "confidence": 70.0, "combined_score": 60.0,
        "thin_data": False, "arbiter_final": True,
        "arbiter": {"mode": "live", "chosen_engine": "goat"},
        "evidence_verdict": "SUPPORTED", "gate_labels": [],
        "lb_ev": 0.02, "lb_chance": 0.68, "ev_value": 5.0,
        "implied_prob": 66.7, "raw_prob": 70.0,
        "odds_age_hours": 0.1,
    }
    row.update(kw)
    row["goal_verifier"] = {
        "action": "KEEP",
        "evidence_audit": {
            "verdict": "SUPPORTED",
            "audited_market": row["market"],
            "audited_specifier": str(row["specifier"]).rsplit("=", 1)[-1],
            "audited_outcome": row["outcome"],
            "audited_odds": row["odds"],
        },
    }
    return row


def synthetic_leg(verdict, **kw):
    leg = dict(verdict)
    leg.update({
        "market": "Over/Under", "specifier": "total=1.5",
        "outcome": "Over 1.5", "odds": 1.4, "confidence": 72.0,
        "implied_prob": 71.4, "synthetic": True,
        "sourced_from": "family_best_line",
    })
    leg.update(kw)
    leg["goal_verifier"] = {
        "action": "KEEP",
        "evidence_audit": {
            "verdict": "SUPPORTED",
            "audited_market": leg["market"],
            "audited_specifier": str(leg["specifier"]).rsplit("=", 1)[-1],
            "audited_outcome": leg["outcome"],
            "audited_odds": leg["odds"],
        },
    }
    return leg


def built_info(legs):
    return {"legs": list(legs), "notes": [], "empty_reason": None,
            "combined_odds": slip_builder.combined_odds(legs)
            if legs else None}


class TestExactFinalCompletionCommit3(unittest.TestCase):
    """Lane616 commit 3 probes P3.1 to P3.8, lane622 names."""

    def setUp(self):
        self.cfg = slip_builder.load_config(CONFIG)
        self.regen = datetime(2026, 12, 26, 10, 0, tzinfo=WAT)

    def complete(self, built, verdicts):
        return slip_builder._complete_exact_final_coverage(
            built, verdicts, self.cfg, regen_time=self.regen)

    def identities(self, built, name):
        return [slip_builder._leg_identity(leg)
                for leg in built[name]["legs"]]

    def test_exact_final_synthetic_only_fixture_is_completed_exactly(self):
        a = exact_row("sr:match:a")
        b = exact_row("sr:match:b")
        built = {
            "lottery_ticket": built_info([]),
            "steady_5": built_info([synthetic_leg(a), dict(b)]),
        }
        record = self.complete(built, [a, b])
        self.assertIn(slip_builder._leg_identity(a),
                      self.identities(built, "steady_5"))
        self.assertNotIn(slip_builder._leg_identity(synthetic_leg(a)),
                         self.identities(built, "steady_5"))
        self.assertEqual(record["signed_finals"], 2)
        self.assertEqual(record["fixture_covered"], 2)
        self.assertEqual(record["exact_covered"], 2)
        self.assertEqual(record["synthetic_only_event_ids"], [])
        self.assertEqual(record["exact_uncovered"], [])
        action = record["actions"][0]
        self.assertEqual(action["action"], "replace_same_fixture")
        self.assertEqual(action["category"], "steady_5")
        self.assertEqual(action["replaced_leg_identity"]["market"],
                         "Over/Under")
        self.assertIn("parity", action["rule_checks_passed"])
        self.assertIn("contract", action["rule_checks_passed"])
        doc = slip_builder.slips_document(built)
        self.assertEqual(doc["exact_final_coverage"]["exact_covered"], 2)
        exact_leg = [leg for slip in doc["slips"]
                     if slip["category"] == "steady_5"
                     for leg in slip["legs"]
                     if leg["eventId"] == "sr:match:a"][0]
        self.assertEqual(
            exact_leg["exact_final_identity"]["market"],
            "Double Chance")

    def test_exact_completion_replaces_same_fixture_synthetic_first(self):
        a = exact_row("sr:match:a")
        built = {
            "banker_treble": built_info([]),
            "lottery_ticket": built_info([synthetic_leg(a)]),
            "steady_5": built_info([synthetic_leg(a)]),
        }
        record = self.complete(built, [a])
        self.assertEqual(len(record["actions"]), 1)
        self.assertEqual(record["actions"][0]["action"],
                         "replace_same_fixture")
        self.assertEqual(record["actions"][0]["category"],
                         "lottery_ticket")
        self.assertIn(slip_builder._leg_identity(a),
                      self.identities(built, "lottery_ticket"))
        self.assertEqual(built["banker_treble"]["legs"], [])
        self.assertIn(slip_builder._leg_identity(synthetic_leg(a)),
                      self.identities(built, "steady_5"))

    def test_exact_completion_adds_only_with_headroom(self):
        a = exact_row("sr:match:a")
        b = exact_row("sr:match:b")
        c = exact_row("sr:match:c")
        built = {
            "banker_treble": built_info(
                [dict(b), dict(c),
                 exact_row("sr:match:d", arbiter_final=False)]),
            "steady_5": built_info([dict(b), dict(c)]),
        }
        record = self.complete(built, [a, b, c])
        self.assertEqual(record["actions"][0]["action"], "add_headroom")
        self.assertEqual(record["actions"][0]["category"], "steady_5")
        self.assertIn(slip_builder._leg_identity(a),
                      self.identities(built, "steady_5"))
        # A full slip of sole exact coverage has no lawful
        # swap candidate: one signed final is never erased to
        # place another, so the leg cap refusal stands named.
        full_rows = [exact_row("sr:match:u%d" % i, odds=1.3)
                     for i in range(8)]
        built_full = {"steady_5": built_info(
            [dict(row) for row in full_rows])}
        record_full = self.complete(built_full, [a] + full_rows)
        self.assertNotIn(slip_builder._leg_identity(a),
                         self.identities(built_full, "steady_5"))
        self.assertEqual(record_full["exact_uncovered_event_ids"],
                         ["sr:match:a"])
        refusals = record_full["exact_uncovered"][0][
            "category_refusals"]["steady_5"]
        self.assertTrue(any("leg_cap" in r or "combined_odds_shape" in r
                            for r in refusals), refusals)

    def test_exact_completion_swap_preserves_sole_exact_coverage(self):
        a = exact_row("sr:match:a")
        f = exact_row("sr:match:f")
        g = exact_row("sr:match:g")
        low = synthetic_leg(
            f, combined_score=10.0, confidence=55.0,
            implied_prob=71.4, ev_value=-10.0, lb_ev=-0.10, odds=1.5)
        filler = exact_row("sr:match:z", odds=2.5, confidence=45.0,
                           implied_prob=40.0, arbiter_final=False)
        built = {
            # F exact covered in a full Banker Treble, so no add
            # home has headroom and swap is the only lawful phase.
            "banker_treble": built_info([
                dict(f),
                exact_row("sr:match:y", arbiter_final=False),
                exact_row("sr:match:z2", arbiter_final=False)]),
            "steady_5": built_info([low, dict(g), filler]),
        }
        record = self.complete(built, [a, f, g])
        # Test change reason, 2 Jan 2027: a combined odds target
        # no longer refuses placement into leg cap headroom, so
        # the final adds to Steady 5 and no leg is displaced at
        # all. Sole exact coverage is preserved by construction.
        self.assertEqual(record["actions"][0]["action"],
                         "add_headroom")
        self.assertEqual(record["actions"][0]["category"], "steady_5")
        steady_ids = [leg["eventId"] for leg in built["steady_5"]["legs"]]
        self.assertIn("sr:match:a", steady_ids)
        self.assertIn("sr:match:g", steady_ids)
        self.assertIn("sr:match:f", steady_ids)
        self.assertEqual(record["exact_covered"], 3)
        self.assertEqual(record["exact_uncovered"], [])

    def test_exact_completion_no_lawful_home_records_every_refusal(self):
        # A banned direction refuses every home by name. Audit
        # staleness no longer does: it labels the exact final
        # and the final reaches a lawful slip (30 Dec 2026).
        a = exact_row("sr:match:a", market="Over/Under",
                      specifier="total=2.5", outcome="Under 2.5")
        built = {
            "goal_rush": built_info([synthetic_leg(a)]),
            "lottery_ticket": built_info([]),
            "steady_5": built_info([]),
        }
        record = self.complete(built, [a])
        self.assertEqual(record["fixture_covered"], 1)
        self.assertEqual(record["exact_covered"], 0)
        self.assertEqual(record["synthetic_only_event_ids"],
                         ["sr:match:a"])
        self.assertEqual(len(record["exact_uncovered"]), 1)
        fault = record["exact_uncovered"][0]
        self.assertEqual(fault["fault"], "exact_final_uncovered")
        self.assertEqual(fault["event_id"], "sr:match:a")
        self.assertEqual(fault["exact_identity"]["market"],
                         "Over/Under")
        self.assertEqual(set(fault["category_refusals"]),
                         {"goal_rush", "lottery_ticket", "steady_5"})
        self.assertTrue(any("category_shape" in r for r in
                            fault["category_refusals"]["goal_rush"]))
        self.assertTrue(any("banned_direction" in r for r in
                            fault["category_refusals"]["steady_5"]))
        self.assertTrue(any("banned_direction" in r for r in
                            fault["category_refusals"]["lottery_ticket"]))

    def test_exact_coverage_survives_contract_dedup_and_fence_or_faults(self):
        a = exact_row("sr:match:a")
        b = exact_row("sr:match:b")
        c = exact_row("sr:match:c")
        built = {"banker_treble": built_info([dict(b), dict(c)])}
        record = self.complete(built, [a, b, c])
        self.assertEqual(record["exact_covered"], 3)
        slip_builder.apply_slip_contract(
            built, self.cfg, eligible=[a, b, c],
            verdicts=[a, b, c], regen_time=self.regen)
        slip_builder.apply_exact_duplicate_dedup(built)
        slip_builder.apply_slip_blocking_fence(
            built, [a, b, c], self.cfg)
        refreshed = slip_builder._refresh_exact_final_coverage(
            built, [a, b, c], self.cfg)
        self.assertEqual(refreshed["exact_covered"], 3)
        self.assertEqual(refreshed["exact_uncovered"], [])
        # Fault arm: a later pass removes the exact leg and leaves
        # only same-fixture synthetic coverage. The fault stands
        # named, synthetic coverage never cures it.
        built["banker_treble"]["legs"] = [
            leg for leg in built["banker_treble"]["legs"]
            if leg["eventId"] != "sr:match:a"]
        built["goal_rush"] = built_info([synthetic_leg(a)])
        faulted = slip_builder._refresh_exact_final_coverage(
            built, [a, b, c], self.cfg)
        self.assertEqual(faulted["exact_covered"], 2)
        self.assertEqual(faulted["synthetic_only_event_ids"],
                         ["sr:match:a"])
        self.assertEqual(faulted["exact_uncovered_event_ids"],
                         ["sr:match:a"])
        reasons = faulted["exact_uncovered"][0]["category_refusals"]
        self.assertTrue(any("exact_leg_removed_after_completion" in r
                            for rows in reasons.values() for r in rows),
                        reasons)

    def test_census_prints_fixture_and_exact_coverage_separately(self):
        a = exact_row("sr:match:a")
        b = exact_row("sr:match:b")
        categories = {
            "lottery_ticket": {"legs": [
                {"event_id": "sr:match:a", "market": "Over/Under",
                 "specifier": "total=1.5", "outcome": "Over 1.5"},
                {"event_id": "sr:match:b", "market": "Double Chance",
                 "specifier": "", "outcome": "Home or Draw"}],
                "empty_reason": None},
            "steady_5": {"legs": [
                {"event_id": "sr:match:b", "market": "Double Chance",
                 "specifier": "", "outcome": "Home or Draw"}],
                "empty_reason": None},
        }
        census = arbiter_producer.category_population_census(
            categories, ["sr:match:a", "sr:match:b"],
            signed_final_identities=[a, b])
        self.assertEqual(census["signed_finals"], 2)
        self.assertEqual(census["fixture_covered_finals"], 2)
        self.assertEqual(census["exact_covered_finals"], 1)
        self.assertEqual(census["synthetic_only_event_ids"],
                         ["sr:match:a"])
        self.assertEqual(census["exact_uncovered_event_ids"],
                         ["sr:match:a"])
        self.assertEqual(
            census["exact_uncovered"][0]["exact_identity"]["market"],
            "Double Chance")
        self.assertIn("fixture coverage 2 of 2", census["plain"])
        self.assertIn("exact coverage 1 of 2", census["plain"])

    def test_baish_exact_leg_is_not_forced_into_lottery_band(self):
        baish = exact_row(
            "sr:match:73774694", home="Baish", away="Al Safa SC (SA)",
            market="Away Team Win To Nil", outcome="No", odds=1.09,
            confidence=92.0, implied_prob=91.7)
        other = exact_row("sr:match:other")
        built = {
            "lottery_ticket": built_info([dict(other)]),
            "steady_5": built_info([dict(other)]),
        }
        record = self.complete(built, [baish, other])
        self.assertNotIn("sr:match:73774694",
                         [leg["eventId"]
                          for leg in built["lottery_ticket"]["legs"]])
        self.assertIn(slip_builder._leg_identity(baish),
                      self.identities(built, "steady_5"))
        action = [row for row in record["actions"]
                  if row["event_id"] == "sr:match:73774694"][0]
        self.assertEqual(action["category"], "steady_5")
        lottery_refusals = action["category_refusals_before_action"][
            "lottery_ticket"]
        self.assertTrue(any("combined_odds_shape" in r
                            for r in lottery_refusals),
                        lottery_refusals)
        stale = exact_row(
            "sr:match:73774694", home="Baish", away="Al Safa SC (SA)",
            market="Away Team Win To Nil", outcome="No", odds=1.09,
            confidence=92.0, implied_prob=91.7,
            evidence_audit_stale=True)
        built_stale = {
            "lottery_ticket": built_info([dict(other)]),
            "steady_5": built_info([dict(other)]),
        }
        stale_record = self.complete(built_stale, [stale, other])
        self.assertNotIn("sr:match:73774694",
                         [leg["eventId"]
                          for leg in built_stale["lottery_ticket"]["legs"]])
        # Audit staleness labels the exact final and never
        # erases it (30 Dec 2026): the stale Baish final
        # reaches the lawful non-Lottery home as itself.
        self.assertEqual(stale_record["exact_uncovered"], [])
        self.assertIn(slip_builder._leg_identity(stale),
                      self.identities(built_stale, "steady_5"))


if __name__ == "__main__":
    unittest.main()
