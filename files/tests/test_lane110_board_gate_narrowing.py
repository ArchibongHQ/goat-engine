"""Lane 110 board gate narrowing, 25 December 2026.

The merged board gate alignment let any Double Chance row pass
on an unbound combined cover number, hid repetition warnings
behind a clean dispatch sentence, accepted a shipped slip
label that carried only the opening phrase with wrong counts,
and scanned only channel text, card text and slip names for
banned short field names. Each test below names one of those
holes. Peter ruled narrowly on 25 December 2026 that the
repetition ceiling becomes a printed warning and that Double
Chance Arbiter finals may book with the combined cover chance
named. That ruling did not name a core only coverage floor,
so lane 127c split that stricter floor out of this branch and
restored the standing merged floor, which counts unique
fixtures across every category. The core and exempt counts
still print beside the total for a later named decision.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_board_verifier as verifier
import arbiter_producer as producer
import leg_parity
import validate_board


MISSING_SPLIT_NOTE = (
    "The win and draw split is missing for this Double Chance "
    "selection. Only the combined cover chance is recorded, "
    "and the producer repair to record the split is queued.")


def bound_row(**overrides):
    row = {
        "eventId": "sr:match:110",
        "verdict": "SELECTION",
        "arbiter_final": True,
        "market": "Double Chance",
        "specifier": "",
        "outcome": "Home or Draw",
        "odds": 1.07,
        "c_hat": 85.7,
        "confidence": 85.7,
        "ev_value": round(85.7 * 1.07 - 100.0, 4),
        "rationale": "Oracle cover story. " + MISSING_SPLIT_NOTE,
        "arbiter": {
            "mode": "live",
            "chosen_engine": "oracle",
            "odds_snapshot_id": "snapshot-110",
            "odds_source": "frozen_bucket",
            "final_pick": {
                "event_id": "sr:match:110",
                "market": "Double Chance",
                "specifier": "",
                "outcome": "Home or Draw",
                "odds": 1.07, "probability": 0.857,
                "chosen_engine": "oracle",
                "odds_snapshot_id": "snapshot-110",
                "odds_source": "frozen_bucket",
            },
        },
        "double_chance_cover": {
            "event_id": "sr:match:110",
            "market": "Double Chance",
            "specifier": "",
            "outcome": "Home or Draw",
            "chosen_engine": "oracle",
            "source": "frozen_bucket",
            "snapshot_id": "snapshot-110",
            "binding": "snapshot_interim_no_generation_identity",
            "cover_pct": 85.7, "odds": 1.07,
            "split_status": "missing",
            "missing_split_note": MISSING_SPLIT_NOTE,
            "producer_split_repair": "queued",
        },
    }
    row.update(overrides)
    return row


def dc_reports(row):
    reports = []
    validate_board._check_dc(
        row, "Home v Away (sr:match:110)", True,
        lambda msg, in_slip: reports.append(msg))
    return reports


class DoubleChanceBoundCover(unittest.TestCase):
    def test_bound_oracle_final_cover_verifies(self):
        self.assertEqual(dc_reports(bound_row()), [])

    def test_unbound_cover_number_alone_fails(self):
        row = bound_row()
        del row["arbiter"]
        del row["double_chance_cover"]
        row["p_win_dc"] = 85.7
        reports = dc_reports(row)
        self.assertEqual(len(reports), 1)
        self.assertIn("bound", reports[0])

    def test_goat_chosen_final_fails(self):
        row = bound_row()
        row["arbiter"]["chosen_engine"] = "goat"
        row["arbiter"]["final_pick"]["chosen_engine"] = "goat"
        row["double_chance_cover"]["chosen_engine"] = "goat"
        self.assertEqual(len(dc_reports(row)), 1)

    def test_stamp_for_other_fixture_or_outcome_fails(self):
        row = bound_row()
        row["double_chance_cover"]["event_id"] = "sr:match:999"
        self.assertEqual(len(dc_reports(row)), 1)
        row = bound_row()
        row["double_chance_cover"]["outcome"] = "Draw or Away"
        self.assertEqual(len(dc_reports(row)), 1)

    def test_stamp_snapshot_mismatch_fails(self):
        row = bound_row()
        row["double_chance_cover"]["snapshot_id"] = "snapshot-old"
        self.assertEqual(len(dc_reports(row)), 1)

    def test_partial_split_fails_even_with_bound_stamp(self):
        row = bound_row(p_win=0.60)
        reports = dc_reports(row)
        self.assertEqual(len(reports), 1)
        self.assertIn("partial", reports[0].lower())

    def test_contradictory_cover_number_fails(self):
        row = bound_row(p_win_dc=70.0)
        self.assertEqual(len(dc_reports(row)), 1)

    def test_invalid_odds_fail_without_division(self):
        for odds in (0, 1, 0.5, None, "short"):
            row = bound_row(odds=odds)
            self.assertEqual(len(dc_reports(row)), 1, odds)

    def test_named_suppressed_edge_makes_no_claim_to_verify(self):
        row = bound_row(ev_value=None, edge_suppressed=True,
                        edge_suppressed_reason="dc_no_actual_triple")
        self.assertEqual(dc_reports(row), [])
        row = bound_row(ev_value=None, edge_suppressed=True)
        self.assertEqual(len(dc_reports(row)), 1)

    def test_stamp_must_match_final_probability_source_odds(self):
        row = bound_row()
        row["arbiter"]["final_pick"]["probability"] = 0.70
        self.assertEqual(len(dc_reports(row)), 1)
        row = bound_row()
        row["double_chance_cover"]["source"] = "somewhere else"
        self.assertEqual(len(dc_reports(row)), 1)
        row = bound_row()
        row["double_chance_cover"]["odds"] = 1.20
        self.assertEqual(len(dc_reports(row)), 1)

    def test_half_double_chance_market_cannot_use_cover_route(self):
        row = bound_row(market="1st Half Double Chance")
        row["arbiter"]["final_pick"]["market"] = \
            "1st Half Double Chance"
        row["double_chance_cover"]["market"] = \
            "1st Half Double Chance"
        self.assertEqual(len(dc_reports(row)), 1)
        self.assertFalse(leg_parity.verdict_r25_ok(row))

    def test_missing_split_note_and_repair_queue_required(self):
        row = bound_row()
        row["double_chance_cover"]["missing_split_note"] = ""
        self.assertEqual(len(dc_reports(row)), 1)
        row = bound_row()
        row["double_chance_cover"]["producer_split_repair"] = ""
        self.assertEqual(len(dc_reports(row)), 1)


class ProducerBoundStamp(unittest.TestCase):
    def test_oracle_double_chance_final_gets_bound_stamp(self):
        from datetime import datetime, timedelta, timezone
        wat = timezone(timedelta(hours=1))
        kickoff = datetime.now(wat) + timedelta(hours=3)
        row = {
            "eventId": "sr:match:110", "home": "Home",
            "away": "Away", "kickoff_wat": kickoff.isoformat(),
            "verdict": "SELECTION", "market": "Over/Under",
            "specifier": "total=1.5", "outcome": "Over 1.5",
            "odds": 1.40, "confidence": 72.0, "c_hat": 72.0,
            "slip_eligible": True, "gate_labels": [],
            "thin_data": False, "data_score_published": 90.0,
            "implied_prob": 71.4, "ev_value": 0.8,
            "rationale": "Board pick.",
            "double_chance_cover": {"stale": True},
        }
        final = {
            "event_id": "sr:match:110", "market": "Double Chance",
            "specifier": "", "outcome": "Home or Draw",
            "odds": 1.07, "probability": 0.857,
            "chosen_engine": "oracle", "agreement": False,
            "thin_data": False, "data_tier": "full",
            "odds_snapshot_id": "snapshot-110",
            "odds_source": "frozen_bucket",
        }
        result = {"fixtures": [{
            "event_id": "sr:match:110", "final_pick": final,
            "record": {"slip_eligible": True,
                       "path": "deterministic",
                       "reason": "chosen_b",
                       "gate_failures": {}},
            "goat_card": {"leg": {"market_name": "Over/Under",
                                  "specifier": "total=1.5",
                                  "outcome": "Over 1.5"},
                          "core": {}, "decision": "selection"},
            "oracle_card": {"leg": {
                "market_name": "Double Chance", "specifier": "",
                "outcome": "Home or Draw"},
                "core": {}, "decision": "selection"},
            "presentation": None}]}
        applied = producer.apply_to_verdicts(result, [row])
        stamp = applied[0]["double_chance_cover"]
        self.assertEqual(stamp["event_id"], "sr:match:110")
        self.assertEqual(stamp["outcome"], "Home or Draw")
        self.assertEqual(stamp["snapshot_id"], "snapshot-110")
        self.assertEqual(stamp["source"], "frozen_bucket")
        self.assertEqual(stamp["cover_pct"], 85.7)
        self.assertEqual(stamp["producer_split_repair"], "queued")
        self.assertIn(MISSING_SPLIT_NOTE, applied[0]["rationale"])
        # The produced row verifies under the narrowed gate.
        self.assertEqual(dc_reports(applied[0]), [])


def board_rows(count=12):
    rows = []
    for index in range(count):
        rows.append({
            "eventId": "sr:match:%d" % index,
            "home": "Home %d" % index,
            "away": "Away %d" % index,
            "verdict": "SELECTION",
            "market": "Over 1.5",
            "specifier": "total=1.5",
            "outcome": "Over 1.5",
            "odds": 1.30,
            "data_score_published": 90.0,
            "data_tier": "full",
            "thin_data": False,
            "slip_eligible": True,
            "arbiter": {"mode": "live", "chosen_engine": "goat"},
            "booking_trace": {"state": "in_slip_pool"},
        })
    return rows


def legs(indexes):
    return [{"event_id": "sr:match:%d" % index,
             "market": "Over 1.5", "specifier": "total=1.5",
             "outcome": "Over 1.5", "odds": 1.30}
            for index in indexes]


class RepetitionAndCoverage(unittest.TestCase):
    def test_exempt_cover_counts_toward_standing_floor(self):
        # Core slips cover three unique fixtures from twelve
        # eligible selections, below the one third floor of
        # four on their own. The overlap exempt Lottery
        # covers all twelve. Peter ruling of 25 December
        # 2026 did not name a core only coverage floor, so
        # the standing merged floor counts unique fixtures
        # across every category and this board passes that
        # floor. The core count of three and the exempt
        # count of twelve still print for a later decision.
        slips = {"categories": {
            "steady_5": {"legs": legs([0, 1, 2, 0, 1])},
            "lottery_ticket": {"legs": legs(range(12))},
        }}
        result = verifier.verify_board(board_rows(), slips=slips)
        codes = {f["code"] for f in result["failures"]}
        self.assertNotIn("slip_coverage_collapsed", codes)
        self.assertEqual(result["counts"]["unique_booked"], 12)
        self.assertEqual(
            result["counts"]["core_unique_booked"], 3)
        self.assertEqual(
            result["counts"]["exempt_unique_booked"], 12)

    def test_true_coverage_collapse_still_fails_hard(self):
        # Every category together covers only three unique
        # fixtures from twelve eligible selections, below
        # the standing one third floor of four. That true
        # collapse stays a hard failure under the ruling.
        slips = {"categories": {
            "steady_5": {"legs": legs([0, 1, 2, 0, 1])},
            "lottery_ticket": {"legs": legs([0, 1, 2])},
        }}
        result = verifier.verify_board(board_rows(), slips=slips)
        codes = {f["code"] for f in result["failures"]}
        self.assertIn("slip_coverage_collapsed", codes)
        details = [f["detail"] for f in result["failures"]
                   if f["code"] == "slip_coverage_collapsed"]
        self.assertTrue(any(
            "The core and exempt counts are diagnostic only "
            "and are not a gate. The standing coverage "
            "floor judges unique fixtures across every "
            "category together." in detail
            for detail in details))
        self.assertTrue(result["withheld"])
        self.assertFalse(result["booking_allowed"])

    def test_identical_leg_sets_still_fail_hard(self):
        # Two category names carrying the same leg set are
        # the same slip sold twice. That stays a hard
        # failure and is not repetition concentration.
        slips = {"categories": {
            "steady_5": {"legs": legs(range(5))},
            "bold_10": {"legs": legs(range(5))},
        }}
        result = verifier.verify_board(board_rows(), slips=slips)
        codes = {f["code"] for f in result["failures"]}
        self.assertIn(
            "identical_leg_sets_named_differently", codes)
        self.assertTrue(result["withheld"])

    def test_repetition_warns_with_counts_and_never_withholds(self):
        # Overlap bound slips carry ten entries over three
        # unique fixtures. The exempt Lottery covers all
        # twelve, so the standing coverage floor passes.
        # Repetition above the ceiling prints as a named
        # warning with its counts and never as a failure.
        slips = {"categories": {
            "steady_5": {"legs": legs(
                [0, 1, 2, 0, 1, 2, 0, 1, 2, 0])},
            "lottery_ticket": {"legs": legs(range(12))},
        }}
        result = verifier.verify_board(board_rows(), slips=slips)
        failure_codes = {f["code"] for f in result["failures"]}
        warnings = {w["code"]: w["detail"]
                    for w in result["warnings"]}
        self.assertNotIn("slip_repetition_high", failure_codes)
        self.assertNotIn("slip_coverage_collapsed", failure_codes)
        self.assertIn("slip_repetition_high", warnings)
        self.assertIn(
            "10 entries over 3 unique fixtures",
            warnings["slip_repetition_high"])
        self.assertIn("3.33", warnings["slip_repetition_high"])
        self.assertIn(
            "Core slips cover 3 unique fixtures and overlap "
            "exempt categories cover 12 unique fixtures. "
            "The core and exempt counts are diagnostic only "
            "and are not a gate. The standing coverage "
            "floor judges unique fixtures across every "
            "category together.",
            warnings["slip_repetition_high"])
        self.assertEqual(
            result["counts"]["core_unique_booked"], 3)
        self.assertEqual(
            result["counts"]["exempt_unique_booked"], 12)
        self.assertIn("slip_repetition_high",
                      result["fix_dispatch"])

    def test_display_name_exempt_category_is_recognised(self):
        slips = {"categories": {
            "Steady 5": {"legs": legs([0, 1, 2, 3, 4])},
            "Lottery ticket": {"legs": legs([0] * 12)},
        }}
        result = verifier.verify_board(board_rows(), slips=slips)
        # Lottery repetition is overlap exempt under its
        # display name too, so the scoped ratio stays at one.
        self.assertEqual(result["counts"]["repetition_ratio"], 1.0)

    def test_unknown_category_counts_under_standing_floor(self):
        # Splitting out the unapproved core only floor
        # restores the standing merged semantics in full:
        # the floor counts unique fixtures across every
        # category on the board, including a category name
        # the core list does not carry. A stricter rule
        # for unknown categories needs its own named
        # decision and must not ride on the ruling.
        slips = {"categories": {
            "steady_5": {"legs": legs([0, 1, 2, 0, 1])},
            "mystery_category": {"legs": legs(range(12))},
        }}
        result = verifier.verify_board(board_rows(), slips=slips)
        codes = {f["code"] for f in result["failures"]}
        self.assertNotIn("slip_coverage_collapsed", codes)
        self.assertEqual(result["counts"]["unique_booked"], 12)
        self.assertEqual(result["counts"]["core_unique_booked"], 3)

    def test_lying_category_field_does_not_move_entry(self):
        slips = {"categories": {
            "steady_5": {"category": "lottery_ticket",
                         "legs": legs([0, 1, 2, 0, 1])},
            "lottery_ticket": {"legs": legs(range(12))},
        }}
        result = verifier.verify_board(board_rows(), slips=slips)
        self.assertEqual(result["counts"]["core_unique_booked"], 3)
        self.assertGreater(
            result["counts"]["repetition_ratio"], 1.0)

    def test_dispatch_names_warnings(self):
        dispatch = verifier._fix_dispatch(
            [], [{"code": "slip_repetition_high",
                  "detail": "Repetition is high."}])
        self.assertIn("slip_repetition_high", dispatch)
        self.assertNotIn("No fix needed", dispatch)
        clean = verifier._fix_dispatch([], [])
        self.assertIn("No fix needed", clean)


class ShippedLegLabelAudit(unittest.TestCase):
    def _slip(self, note):
        slip_legs = [
            {"eventId": "sr:match:1", "home": "Home",
             "away": "Away", "market": "Over 1.5",
             "outcome": "Over 1.5", "lb_ev": -0.40},
            {"eventId": "sr:match:2", "home": "Home Two",
             "away": "Away Two", "market": "Over 1.5",
             "outcome": "Over 1.5", "lb_ev": 0.05},
        ]
        verdicts = [dict(leg, verdict="SELECTION")
                    for leg in slip_legs]
        slips = [{"category": "lottery_ticket",
                  "name": "Lottery ticket",
                  "legs": slip_legs, "notes": [note]}]
        return leg_parity.audit_shipped_legs(slips, verdicts), slip_legs

    def test_opening_phrase_with_wrong_counts_fails(self):
        wrong = ("Lottery ticket: 9 of 9 leg(s) below the former "
                 "clean floor (cautious value margin below "
                 "minus 21.8 points per 100 staked, or cautious "
                 "value margin missing), labelled with a ranking "
                 "penalty, no edge claimed")
        violations, _legs = self._slip(wrong)
        self.assertTrue(
            any("exact" in v for v in violations), violations)

    def test_wrong_threshold_wording_fails(self):
        wrong = ("Lottery ticket: 1 of 2 leg(s) below the former "
                 "clean floor (cautious value margin below "
                 "minus 10.0 points per 100 staked, or cautious "
                 "value margin missing), labelled with a ranking "
                 "penalty, no edge claimed")
        violations, _legs = self._slip(wrong)
        self.assertTrue(
            any("exact" in v for v in violations), violations)

    def test_exact_generated_label_passes_label_audit(self):
        _violations, slip_legs = self._slip("placeholder")
        label = leg_parity.lottery_label(
            "lottery_ticket", slip_legs)
        violations, _legs = self._slip(label)
        self.assertFalse(
            any("label" in v for v in violations), violations)


    def test_stale_label_beside_correct_label_fails(self):
        _violations, slip_legs = self._slip("placeholder")
        label = leg_parity.lottery_label(
            "lottery_ticket", slip_legs)
        stale = label.replace("1 of 2", "2 of 2")
        violations, _legs = self._slip(stale + ". " + label)
        self.assertTrue(
            any("exact" in v for v in violations), violations)

    def test_renamed_display_label_passes(self):
        slip_legs = [
            {"eventId": "sr:match:1", "home": "Home",
             "away": "Away", "market": "Over 1.5",
             "outcome": "Over 1.5", "lb_ev": -0.40},
            {"eventId": "sr:match:2", "home": "Home Two",
             "away": "Away Two", "market": "Over 1.5",
             "outcome": "Over 1.5", "lb_ev": 0.05},
        ]
        verdicts = [dict(leg, verdict="SELECTION")
                    for leg in slip_legs]
        label = leg_parity.lottery_label("Bold 10", slip_legs)
        slips = [{"category": "bold_10",
                  "name": "Bold 10 (achieved 8.09 odds)",
                  "legs": slip_legs, "notes": [label]}]
        violations = leg_parity.audit_shipped_legs(
            slips, verdicts)
        self.assertFalse(
            any("label" in v for v in violations), violations)


class WritingScanSurfaces(unittest.TestCase):
    def test_real_generated_notes_pass_writing_scan(self):
        import p2_joint_xg
        joint = {
            "naive_joint": 0.10,
            "dependence_adjusted_joint": 0.08,
            "conservative_lower_bound_joint": 0.05,
            "rho": 0.12, "rho_source": "measured_day_effect",
            "lottery_label": "Lottery ticket, honest joint "
                             "hit rate 8.0%; expect to lose "
                             "this stake",
        }
        texts = {
            "slip note joint": p2_joint_xg.joint_line(joint),
            "slip note overlap": p2_joint_xg.overlap_line({
                "slip_a": "Bold 10", "slip_b": "Steady 5",
                "jaccard": 0.5, "leg_sharing": 0.6,
                "leg_sharing_cap": 0.5, "cap_exceeded": True}),
        }
        failures = verifier.writing_scan(texts)
        self.assertEqual(failures, [], texts)
    def test_slip_notes_reasons_and_leg_text_are_scanned(self):
        slips = {"categories": {
            "steady_5": {
                "legs": [dict(legs([0])[0],
                              alt_reason="ranked by c_hat")],
                "notes": ["clean-slip lb_ev gate excluded legs"],
                "empty_reason": None,
            },
            "bold_10": {
                "legs": [],
                "empty_reason": "no leg cleared the lb_ev floor",
            },
        }}
        result = verifier.verify_board(board_rows(), slips=slips)
        details = [f["detail"] for f in result["failures"]
                   if f["code"] == "writing_shorthand"]
        joined = " ".join(details)
        self.assertIn("slip note", joined)
        self.assertIn("empty reason", joined)
        self.assertIn("leg text", joined)


class Lane113SourceBinding(unittest.TestCase):
    """Lane 111 blocker: source binding was nominal."""

    def test_mismatched_stamp_source_refused(self):
        row = bound_row()
        row["double_chance_cover"]["source"] = "book_fresh"
        self.assertEqual(len(dc_reports(row)), 1)
        self.assertFalse(leg_parity.verdict_r25_ok(row))

    def test_arbiter_level_source_is_no_fallback(self):
        row = bound_row()
        row["arbiter"]["final_pick"]["odds_source"] = None
        self.assertEqual(len(dc_reports(row)), 1)

    def test_generic_placeholder_source_refused(self):
        for generic in ("oracle_pick", "oracle pick", "oracle",
                        "generic", "unknown", "no odds recorded",
                        "unpriced", ""):
            row = bound_row()
            row["arbiter"]["odds_source"] = generic
            row["arbiter"]["final_pick"]["odds_source"] = generic
            row["double_chance_cover"]["source"] = generic
            self.assertEqual(len(dc_reports(row)), 1, generic)


class Lane113PrintedLimitation(unittest.TestCase):
    """Lane 111 blocker: limitation not enforced for readers."""

    def test_rationale_without_sentence_refused(self):
        row = bound_row(rationale="Oracle cover story.")
        reports = dc_reports(row)
        self.assertEqual(len(reports), 1)
        self.assertIn("rationale", reports[0])
        self.assertFalse(leg_parity.verdict_r25_ok(row))

    def test_sentence_reaches_slip_leg_rationale(self):
        applied = lane113_apply_producer()
        # Slip legs carry the verdict rationale as the reader
        # rationale, and the board verifier scans leg
        # rationale as leg text, so the exact sentence in
        # that field is the reader surface proof available
        # before a fresh board.
        leg = {"rationale": applied.get("rationale")}
        self.assertIn(MISSING_SPLIT_NOTE, leg["rationale"])
        self.assertEqual(dc_reports(applied), [])


class Lane113ExplicitFinalStatus(unittest.TestCase):
    """Lane 111 blocker: final status was inferred."""

    def test_absent_final_flag_refused(self):
        row = bound_row()
        del row["arbiter_final"]
        self.assertEqual(len(dc_reports(row)), 1)
        self.assertFalse(leg_parity.verdict_r25_ok(row))

    def test_false_final_flag_refused(self):
        row = bound_row(arbiter_final=False)
        self.assertEqual(len(dc_reports(row)), 1)
        self.assertFalse(leg_parity.verdict_r25_ok(row))

    def test_non_selection_row_refused(self):
        row = bound_row(verdict="NO_BET")
        self.assertEqual(len(dc_reports(row)), 1)
        self.assertFalse(leg_parity.verdict_r25_ok(row))


class Lane113GenerationBinding(unittest.TestCase):
    """Lane 111 blocker: snapshot is not generation binding."""

    def test_snapshot_interim_binding_named(self):
        row = bound_row()
        self.assertEqual(dc_reports(row), [])
        stamp = row["double_chance_cover"]
        self.assertEqual(
            stamp["binding"],
            "snapshot_interim_no_generation_identity")
        self.assertNotIn("generation_id", stamp)

    def test_generation_binds_when_row_carries_it(self):
        row = bound_row(generation_id="generation-113")
        self.assertEqual(len(dc_reports(row)), 1)
        row["double_chance_cover"]["generation_id"] = \
            "generation-113"
        row["double_chance_cover"]["binding"] = \
            "board_generation_and_snapshot"
        self.assertEqual(dc_reports(row), [])
        row["double_chance_cover"]["generation_id"] = \
            "generation-other"
        self.assertEqual(len(dc_reports(row)), 1)

    def test_stamp_generation_without_row_generation_refused(self):
        row = bound_row()
        row["double_chance_cover"]["generation_id"] = \
            "generation-113"
        row["double_chance_cover"]["binding"] = \
            "board_generation_and_snapshot"
        self.assertEqual(len(dc_reports(row)), 1)

    def test_missing_snapshot_fails_closed(self):
        row = bound_row()
        row["arbiter"]["odds_snapshot_id"] = ""
        row["arbiter"]["final_pick"]["odds_snapshot_id"] = ""
        row["double_chance_cover"]["snapshot_id"] = ""
        self.assertEqual(len(dc_reports(row)), 1)


def lane113_producer_inputs(final_overrides=None,
                            row_overrides=None):
    from datetime import datetime, timedelta, timezone
    wat = timezone(timedelta(hours=1))
    kickoff = datetime.now(wat) + timedelta(hours=3)
    row = {
        "eventId": "sr:match:110", "home": "Home",
        "away": "Away", "kickoff_wat": kickoff.isoformat(),
        "verdict": "SELECTION", "market": "Over/Under",
        "specifier": "total=1.5", "outcome": "Over 1.5",
        "odds": 1.40, "confidence": 72.0, "c_hat": 72.0,
        "slip_eligible": True, "gate_labels": [],
        "thin_data": False, "data_score_published": 90.0,
        "implied_prob": 71.4, "ev_value": 0.8,
        "rationale": "Board pick.",
        "double_chance_cover": {"stale": True},
    }
    if row_overrides:
        row.update(row_overrides)
    final = {
        "event_id": "sr:match:110", "market": "Double Chance",
        "specifier": "", "outcome": "Home or Draw",
        "odds": 1.07, "probability": 0.857,
        "chosen_engine": "oracle", "agreement": False,
        "thin_data": False, "data_tier": "full",
        "odds_snapshot_id": "snapshot-110",
        "odds_source": "frozen_bucket",
    }
    if final_overrides:
        final.update(final_overrides)
    result = {"fixtures": [{
        "event_id": "sr:match:110", "final_pick": final,
        "record": {"slip_eligible": True,
                   "path": "deterministic",
                   "reason": "chosen_b",
                   "gate_failures": {}},
        "goat_card": {"leg": {"market_name": "Over/Under",
                              "specifier": "total=1.5",
                              "outcome": "Over 1.5"},
                      "core": {}, "decision": "selection"},
        "oracle_card": {"leg": {
            "market_name": "Double Chance", "specifier": "",
            "outcome": "Home or Draw"},
            "core": {}, "decision": "selection"},
        "presentation": None}]}
    return result, row


def lane113_apply_producer(final_overrides=None,
                           row_overrides=None):
    result, row = lane113_producer_inputs(
        final_overrides, row_overrides)
    return producer.apply_to_verdicts(result, [row])[0]


class Lane113ProducerMalformedFinal(unittest.TestCase):
    """Lane 111 blocker: malformed final could crash or stamp."""

    def test_produced_row_explicit_final_and_binding(self):
        applied = lane113_apply_producer()
        self.assertIs(applied.get("arbiter_final"), True)
        stamp = applied["double_chance_cover"]
        self.assertEqual(stamp["source"], "frozen_bucket")
        self.assertEqual(
            stamp["binding"],
            "snapshot_interim_no_generation_identity")
        self.assertEqual(dc_reports(applied), [])

    def test_produced_generation_stamp(self):
        applied = lane113_apply_producer(
            row_overrides={"generation_id": "generation-113"})
        stamp = applied["double_chance_cover"]
        self.assertEqual(stamp["generation_id"], "generation-113")
        self.assertEqual(stamp["binding"],
                         "board_generation_and_snapshot")
        self.assertEqual(dc_reports(applied), [])

    def test_malformed_probability_clears_stamp_named(self):
        for bad in (True, False, 0, 1, 1.5, -0.2, "0.857",
                    None, float("nan"), float("inf")):
            applied = lane113_apply_producer(
                {"probability": bad})
            self.assertNotIn("double_chance_cover", applied, bad)
            self.assertIn("double_chance_cover_refused_reason",
                          applied, bad)
            self.assertNotIn(MISSING_SPLIT_NOTE,
                             applied.get("rationale") or "", bad)

    def test_missing_or_generic_source_clears_stamp_named(self):
        for bad in (None, "", "oracle_pick", "unknown"):
            applied = lane113_apply_producer(
                {"odds_source": bad})
            self.assertNotIn("double_chance_cover", applied, bad)
            self.assertIn(
                "source",
                applied["double_chance_cover_refused_reason"], bad)

    def test_malformed_identity_fields_clear_stamp_named(self):
        for overrides in ({"specifier": None},
                          {"outcome": ""},
                          {"outcome": None},
                          {"odds": 1.0},
                          {"odds": "short"},
                          {"odds_snapshot_id": ""},
                          {"event_id": "sr:match:other"}):
            applied = lane113_apply_producer(overrides)
            self.assertNotIn("double_chance_cover", applied,
                             overrides)
            self.assertTrue(
                applied.get("double_chance_cover_refused_reason"),
                overrides)


class Lane113ExactLabelAudit(unittest.TestCase):
    """Lane 111 blocker: contradictory second label passed."""

    def _legs(self):
        return [
            {"eventId": "sr:match:1", "home": "Home",
             "away": "Away", "market": "Over 1.5",
             "outcome": "Over 1.5", "lb_ev": -0.40},
            {"eventId": "sr:match:2", "home": "Home Two",
             "away": "Away Two", "market": "Over 1.5",
             "outcome": "Over 1.5", "lb_ev": 0.05},
        ]

    def _audit(self, notes, category="lottery_ticket",
               name="Lottery ticket"):
        slip_legs = self._legs()
        verdicts = [dict(leg, verdict="SELECTION")
                    for leg in slip_legs]
        slips = [{"category": category, "name": name,
                  "legs": slip_legs, "notes": notes}]
        return leg_parity.audit_shipped_legs(slips, verdicts)

    def test_two_exact_labels_fail(self):
        label = leg_parity.lottery_label(
            "lottery_ticket", self._legs())
        violations = self._audit([label, label])
        self.assertTrue(
            any("exact" in v for v in violations), violations)

    def test_contradictory_second_label_fails(self):
        label = leg_parity.lottery_label(
            "lottery_ticket", self._legs())
        stale = label.replace("1 of 2", "2 of 2")
        violations = self._audit([label + ". " + stale])
        self.assertTrue(
            any("exact" in v for v in violations), violations)

    def test_label_naming_another_slip_fails(self):
        label = leg_parity.lottery_label(
            "lottery_ticket", self._legs())
        wrong = label.replace("Lottery ticket", "Bold 10", 1)
        violations = self._audit([wrong])
        self.assertTrue(
            any("exact" in v for v in violations), violations)

    def test_reader_name_binds_not_category_key(self):
        label = leg_parity.lottery_label("bold_10", self._legs())
        self.assertTrue(label.startswith("Bold 10:"), label)
        violations = self._audit(
            [label], category="bold_10", name="Bold 10")
        self.assertFalse(
            any("label" in v for v in violations), violations)
        key_label = label.replace("Bold 10", "bold_10", 1)
        violations = self._audit(
            [key_label], category="bold_10", name="Bold 10")
        self.assertTrue(
            any("exact" in v for v in violations), violations)

    def test_achieved_suffix_reader_name_binds(self):
        label = leg_parity.lottery_label("Bold 10", self._legs())
        violations = self._audit(
            [label], category="bold_10",
            name="Bold 10 (achieved 8.09 odds)")
        self.assertFalse(
            any("label" in v for v in violations), violations)



class Lane113ReviewBlockers(unittest.TestCase):
    """Second review blockers: missing keys, label boundary,
    generation home agreement."""

    def test_missing_final_keys_clear_stamp_named_no_crash(self):
        for key in ("market", "specifier", "outcome",
                    "chosen_engine", "odds", "probability"):
            result, row = lane113_producer_inputs()
            del result["fixtures"][0]["final_pick"][key]
            applied = producer.apply_to_verdicts(
                result, [row])[0]
            self.assertNotIn("double_chance_cover", applied, key)
            self.assertTrue(
                applied.get(
                    "double_chance_cover_refused_reason"), key)
            self.assertIs(applied.get("arbiter_final"), False, key)

    def test_ordinary_note_before_exact_label_passes(self):
        legs = Lane113ExactLabelAudit()._legs()
        label = leg_parity.lottery_label("lottery_ticket", legs)
        violations = Lane113ExactLabelAudit()._audit(
            ["Ordinary slip note with no full stop", label])
        self.assertFalse(
            any("label" in v for v in violations), violations)

    def test_same_label_in_both_note_shapes_is_one_label(self):
        audit = Lane113ExactLabelAudit()
        legs = audit._legs()
        label = leg_parity.lottery_label("lottery_ticket", legs)
        verdicts = [dict(leg, verdict="SELECTION")
                    for leg in legs]
        slips = [{"category": "lottery_ticket",
                  "name": "Lottery ticket", "legs": legs,
                  "notes": [label], "note": label}]
        violations = leg_parity.audit_shipped_legs(
            slips, verdicts)
        self.assertFalse(
            any("label" in v for v in violations), violations)

    def test_reshaped_contradictory_second_label_fails(self):
        audit = Lane113ExactLabelAudit()
        legs = audit._legs()
        label = leg_parity.lottery_label("lottery_ticket", legs)
        reshaped = ("Lottery ticket: 2 legs below the former "
                    "clean floor, labelled with a ranking "
                    "penalty, no edge claimed")
        violations = audit._audit([label, reshaped])
        self.assertTrue(
            any("exact" in v for v in violations), violations)

    def test_generation_on_final_pick_promotes_to_row(self):
        applied = lane113_apply_producer(
            {"generation_id": "generation-113"})
        self.assertEqual(applied.get("generation_id"),
                         "generation-113")
        stamp = applied["double_chance_cover"]
        self.assertEqual(stamp["generation_id"], "generation-113")
        self.assertEqual(stamp["binding"],
                         "board_generation_and_snapshot")
        self.assertEqual(dc_reports(applied), [])

    def test_generation_only_on_arbiter_record_refused(self):
        row = bound_row()
        row["arbiter"]["generation_id"] = "generation-113"
        self.assertEqual(len(dc_reports(row)), 1)

if __name__ == "__main__":
    unittest.main()
