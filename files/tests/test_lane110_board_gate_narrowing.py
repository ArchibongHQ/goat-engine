"""Lane 110 board gate narrowing, 25 December 2026.

The merged board gate alignment let any Double Chance row pass
on an unbound combined cover number, let overlap exempt
categories mask a collapsed core in the coverage floor, hid
repetition warnings behind a clean dispatch sentence, accepted
a shipped slip label that carried only the opening phrase with
wrong counts, and scanned only channel text, card text and slip
names for banned short field names. Each test below names one
of those holes. The narrowed gate fails closed by default
while Peter rulings on repetition scope and the Double Chance
route are still pending. Booking stays withheld either way.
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
        "market": "Double Chance",
        "specifier": "",
        "outcome": "Home or Draw",
        "odds": 1.07,
        "c_hat": 85.7,
        "confidence": 85.7,
        "ev_value": round(85.7 * 1.07 - 100.0, 4),
        "arbiter": {
            "mode": "live",
            "chosen_engine": "oracle",
            "odds_snapshot_id": "snapshot-110",
            "odds_source": "oracle_pick",
            "final_pick": {
                "event_id": "sr:match:110",
                "market": "Double Chance",
                "specifier": "",
                "outcome": "Home or Draw",
                "odds": 1.07, "probability": 0.857,
                "chosen_engine": "oracle",
                "odds_snapshot_id": "snapshot-110",
                "odds_source": "oracle_pick",
            },
        },
        "double_chance_cover": {
            "event_id": "sr:match:110",
            "market": "Double Chance",
            "specifier": "",
            "outcome": "Home or Draw",
            "chosen_engine": "oracle",
            "source": "oracle_pick",
            "snapshot_id": "snapshot-110",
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
            "odds_source": "oracle_pick",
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
        self.assertEqual(stamp["source"], "oracle_pick")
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
    def test_exempt_categories_cannot_mask_core_collapse(self):
        # Core slips cover three unique fixtures from twelve
        # eligible selections, below the one third floor of
        # four. The overlap exempt Lottery covers all twelve.
        # The exempt cover must not hide the core collapse.
        slips = {"categories": {
            "steady_5": {"legs": legs([0, 1, 2, 0, 1])},
            "lottery_ticket": {"legs": legs(range(12))},
        }}
        result = verifier.verify_board(board_rows(), slips=slips)
        codes = {f["code"] for f in result["failures"]}
        self.assertIn("slip_coverage_collapsed", codes)
        self.assertEqual(
            result["counts"]["core_unique_booked"], 3)
        self.assertEqual(
            result["counts"]["exempt_unique_booked"], 12)

    def test_display_name_exempt_category_is_recognised(self):
        slips = {"categories": {
            "Steady 5": {"legs": legs([0, 1, 2, 3, 4])},
            "Lottery ticket": {"legs": legs([0] * 12)},
        }}
        result = verifier.verify_board(board_rows(), slips=slips)
        # Lottery repetition is overlap exempt under its
        # display name too, so the scoped ratio stays at one.
        self.assertEqual(result["counts"]["repetition_ratio"], 1.0)

    def test_unknown_category_cannot_mask_core_collapse(self):
        slips = {"categories": {
            "steady_5": {"legs": legs([0, 1, 2, 0, 1])},
            "mystery_category": {"legs": legs(range(12))},
        }}
        result = verifier.verify_board(board_rows(), slips=slips)
        codes = {f["code"] for f in result["failures"]}
        self.assertIn("slip_coverage_collapsed", codes)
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


if __name__ == "__main__":
    unittest.main()
