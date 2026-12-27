"""Synthetic tests for the ledger denominator evaluator, lane843.

Baseline: four decisive present rows with lawful signed claims and
valid taken prices (complete claimed and market denominators), one
push excluded, one legacy row excluded by count. Settlement journal
has a collapsed duplicate, a void, and a pending occurrence.
Closing journal has a three-outcome Shin row, a two-outcome power
row, a collapsed duplicate, and one unresolved occurrence with no
closing capture. Every mutation registry entry mutates one named
thing and must surface its exact code. No real ledger, tracker, or
board data appears anywhere in this file.
"""

import copy
import hashlib
import json
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import ledger_denominator_evaluator as evaluator


def claimed_obj(event_id, fraction):
    obj = {
        "schema_version": "claimed_probability_v1",
        "probability_fraction": fraction,
        "confidence_pct": fraction * 100.0,
        "scale": "fraction_0_to_1",
        "basis": "unconditional_win_probability",
        "basis_evidence": "arbiter_core_claimed_unconditional_win",
        "calibration_status": "interim_unfitted",
        "chosen_engine": "goat",
        "event_id": event_id,
        "market": "totals",
        "specifier": "2.5",
        "outcome": "over",
        "board_date": "2026-12-24",
        "generation_id": "syn843-generation",
        "generation_binding_limit": None,
        "signed_at_wat": "2026-12-24T01:00:00+01:00",
        "source_card_field": "clean_card_probability",
        "probability_source": "verdict",
    }
    body = json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)
    obj["claimed_probability_sha256"] = hashlib.sha256(
        body.encode("utf-8")).hexdigest()
    return obj


def ledger_row(event_id, fraction, odds, result):
    obj = claimed_obj(event_id, fraction)
    return {
        "date": "2026-12-24",
        "eventId": event_id,
        "event_id": event_id,
        "market": "totals",
        "specifier": "2.5",
        "outcome": "over",
        "odds": odds,
        "result": result,
        "p_ship": fraction,
        "claimed_probability": obj,
        "claimed_probability_fraction": fraction,
        "claimed_probability_status": "present",
        "claimed_probability_reason": None,
        "claimed_probability_scale": "fraction_0_to_1",
        "claimed_probability_basis": "unconditional_win_probability",
        "claimed_probability_source": "verdict",
        "claimed_probability_sha256":
            obj["claimed_probability_sha256"],
        "chosen_engine": "goat",
        "claimed_row_version": 1,
        "claimed_denominator": 4,
        "claimed_present": 4,
        "claimed_missing": 0,
        "claimed_invalid": 0,
        "claimed_excluded": 1,
        "claimed_denominator_included": result in ("W", "L"),
        "q": 1.0 / odds,
        "q_definition": "raw_implied_not_devigged",
        "verdict_confidence_pct": fraction * 100.0,
    }


def closing_occurrence(event_id, booked, built, outcomes, method,
                       fair, consumed=True):
    value = math.log(booked * fair)
    return {
        "event_id": event_id,
        "market": "totals",
        "specifier": "2.5",
        "outcome": "over",
        "booked_odds": booked,
        "built_odds": built,
        "kickoff_at": "2026-12-24T20:00:00+01:00",
        "closing": {
            "captured_at": "2026-12-24T19:30:00+01:00",
            "snapshot_id": "syn843-snap-" + event_id,
            "outcomes": outcomes,
            "method": method,
            "fair": fair,
            "value_log": value,
            "consumed": consumed,
            "stamp": {
                "event_id": event_id,
                "market": "totals",
                "specifier": "2.5",
                "outcome": "over",
                "booked_odds": booked,
                "closing_snapshot_id": "syn843-snap-" + event_id,
                "captured_at": "2026-12-24T19:30:00+01:00",
                "method": method,
            },
        },
    }


def shin_fair(outcomes, selected):
    return evaluator.devig_fair(outcomes, selected, "shin")


def power_fair(outcomes, selected):
    return evaluator.devig_fair(outcomes, selected, "power")


def baseline():
    rows = [
        ledger_row("syn843-e1", 0.70, 1.5, "W"),
        ledger_row("syn843-e2", 0.60, 2.0, "L"),
        ledger_row("syn843-e3", 0.80, 1.3, "W"),
        ledger_row("syn843-e4", 0.55, 2.2, "L"),
    ]
    push = ledger_row("syn843-e5", 0.65, 1.8, "P")
    legacy = {
        "date": "2026-12-23", "eventId": "syn843-old",
        "event_id": "syn843-old", "market": "totals",
        "specifier": "2.5", "outcome": "over", "odds": 1.9,
        "result": "W", "p_ship": None,
        "claimed_probability": None,
        "claimed_probability_fraction": None,
        "claimed_probability_status": "missing",
        "claimed_probability_reason":
            "legacy_tracker_no_scale_or_source_field",
        "claimed_probability_scale": None,
        "claimed_probability_basis": None,
        "claimed_probability_source": None,
        "claimed_probability_sha256": None,
        "chosen_engine": None,
        "q": 1.0 / 1.9,
        "q_definition": "raw_implied_not_devigged",
    }
    shin_outcomes = {"over": 1.80, "under": 2.10, "exactly": 9.0}
    power_outcomes = {"over": 1.70, "under": 2.20}
    shin_row = closing_occurrence(
        "syn843-e1", 1.90, 1.85, shin_outcomes, "shin",
        shin_fair(shin_outcomes, "over"))
    power_row = closing_occurrence(
        "syn843-e2", 2.10, 2.00, power_outcomes, "power",
        power_fair(power_outcomes, "over"))
    unresolved = {
        "event_id": "syn843-e3", "market": "totals",
        "specifier": "2.5", "outcome": "over",
        "booked_odds": 1.40, "built_odds": 1.35,
        "kickoff_at": "2026-12-24T20:00:00+01:00",
        "closing": None,
    }
    mean_value = (shin_row["closing"]["value_log"]
                  + power_row["closing"]["value_log"]) / 2.0
    return {
        "schema_version": "ledger-denominator-record-1",
        "synthetic": True,
        "ledger_rows": rows + [push, legacy],
        "calibration_block": {
            "n": 4,
            "claimed_denominator": 4,
            "claimed_present": 4,
            "claimed_missing": 0,
            "claimed_invalid": 0,
            "claimed_excluded": 1,
            "claimed_conflict_count": 0,
            "market_denominator": 4,
            "market_valid": 4,
            "market_missing": 0,
            "market_invalid": 0,
            "market_status": "complete",
            "market_reason": None,
            "claimed_status": "complete",
            "brier_status": "complete",
            "log_loss_status": "complete",
            "brier_oracle": 0.198125,
            "brier_market": 0.155244,
            "brier_skill": -0.276214,
            "logloss_oracle": 0.573654,
            "logloss_market": 0.491778,
            "logloss_skill": -0.16649,
            "present_subset_n": 0,
            "brier_present_subset_mean": None,
            "logloss_present_subset_mean": None,
            "brier_market_present_subset_mean": None,
            "present_subset_label":
                "complete denominator, no subset mean",
        },
        "settlement": {
            "journal_occurrences": [
                {"event_id": "syn843-e1", "market": "totals",
                 "specifier": "2.5", "outcome": "over",
                 "result": "won", "slip_id": "syn843-s1"},
                {"event_id": "syn843-e1", "market": "totals",
                 "specifier": "2.5", "outcome": "over",
                 "result": "won", "slip_id": "syn843-s1"},
                {"event_id": "syn843-e2", "market": "totals",
                 "specifier": "2.5", "outcome": "over",
                 "result": "lost", "slip_id": "syn843-s1"},
                {"event_id": "syn843-e3", "market": "totals",
                 "specifier": "2.5", "outcome": "over",
                 "result": "void", "slip_id": "syn843-s2"},
                {"event_id": "syn843-e4", "market": "totals",
                 "specifier": "2.5", "outcome": "over",
                 "result": "pending", "slip_id": "syn843-s2"},
            ],
            "slips": [
                {"slip_id": "syn843-s1", "state": "decided_lost"},
                {"slip_id": "syn843-s2", "state": "incomplete"},
            ],
            "stated": {
                "occurrences": 5, "won": 2, "lost": 1, "void": 1,
                "pending": 1, "not_gradeable": 0, "blocked": 0,
                "canonical_unique": 4, "duplicate_collapsed": 1,
                "unresolved_due": 1,
                "hit_rate": 2.0 / 3.0, "hit_status": "partial",
                "slips_total": 2, "slips_settled_won": 0,
                "slips_settled_void": 0, "slips_settled_lost": 0,
                "slips_decided_lost": 1, "slips_incomplete": 1,
                "slips_pending": 0, "slips_blocked": 0,
            },
        },
        "closing": {
            "journal_occurrences": [
                shin_row, copy.deepcopy(shin_row), power_row,
                unresolved,
            ],
            "stated": {
                "booked_occurrences": 4,
                "canonical_unique": 3,
                "duplicate_collapsed": 1,
                "unresolved_due": 1,
                "denominator": 2,
                "consumed": 2,
                "subset_n": 2,
                "coverage": 1.0,
                "mean_value_log": mean_value,
                "mean_status": "complete",
            },
        },
    }


def codes(result):
    return [f["code"] for f in result["findings"]]


class BaselineTests(unittest.TestCase):
    def test_baseline_clean_grants_false(self):
        result = evaluator.judge_record(baseline())
        self.assertEqual(result["verdict"], "clean", result)
        self.assertEqual(result["findings"], [])
        self.assertFalse(result["closes_issue_7"])
        self.assertFalse(result["tracker_write_allowed"])
        self.assertFalse(result["grading_allowed"])
        self.assertFalse(result["halt_lift_granted"])
        claimed = result["recomputed"]["claimed"]
        self.assertEqual(
            (claimed["denominator"], claimed["present"],
             claimed["missing"], claimed["invalid"],
             claimed["excluded"], claimed["legacy_excluded"]),
            (4, 4, 0, 0, 1, 1))

    def test_empty_denominator_not_applicable_never_zero(self):
        record = baseline()
        record["ledger_rows"] = []
        block = record["calibration_block"]
        block.update({
            "n": 0, "claimed_denominator": 0, "claimed_present": 0,
            "claimed_excluded": 0, "market_denominator": 0,
            "market_valid": 0, "market_status": "not_applicable",
            "claimed_status": "not_applicable",
            "brier_status": "not_applicable",
            "log_loss_status": "not_applicable",
            "brier_oracle": None, "brier_market": None,
            "brier_skill": None, "logloss_oracle": None,
            "logloss_market": None, "logloss_skill": None,
            "present_subset_label":
                "empty denominator, no subset mean",
        })
        result = evaluator.judge_record(record)
        self.assertEqual(result["verdict"], "clean", result)

    def test_partial_market_subset_diagnostic_only(self):
        record = baseline()
        record["ledger_rows"][0]["odds"] = None
        record["ledger_rows"][0]["q"] = None
        block = record["calibration_block"]
        block.update({
            "market_valid": 3, "market_missing": 1,
            "market_status": "partial",
            "market_reason": "market_odds_missing",
            "brier_status": "partial", "log_loss_status": "partial",
            "brier_oracle": None, "brier_market": None,
            "brier_skill": None, "logloss_oracle": None,
            "logloss_market": None, "logloss_skill": None,
            "present_subset_n": 3,
            "present_subset_label":
                "market odds incomplete, subset diagnostic only, "
                "not headline",
        })
        # Subset means over the three valid-price present rows.
        pairs = [(0.60, 0, 2.0), (0.80, 1, 1.3), (0.55, 0, 2.2)]
        block["brier_present_subset_mean"] = round(
            sum((p - y) ** 2 for p, y, _o in pairs) / 3.0, 6)
        block["brier_market_present_subset_mean"] = round(
            sum((1.0 / o - y) ** 2 for _p, y, o in pairs) / 3.0, 6)
        block["logloss_present_subset_mean"] = round(
            sum(-(y * math.log(p) + (1 - y) * math.log(1 - p))
                for p, y, _o in pairs) / 3.0, 6)
        result = evaluator.judge_record(record)
        self.assertEqual(result["verdict"], "clean", result)

    def test_closing_denominator_zero_not_applicable(self):
        record = baseline()
        for occ in record["closing"]["journal_occurrences"]:
            occ["closing"] = None
        record["closing"]["stated"].update({
            "unresolved_due": 3, "denominator": 0, "consumed": 0,
            "subset_n": 0, "coverage": None,
            "mean_value_log": None, "mean_status": "not_applicable",
        })
        result = evaluator.judge_record(record)
        self.assertEqual(result["verdict"], "clean", result)

    def test_consumed_zero_not_proven_no_threshold(self):
        record = baseline()
        for occ in record["closing"]["journal_occurrences"]:
            if occ["closing"]:
                occ["closing"]["consumed"] = False
        record["closing"]["stated"].update({
            "consumed": 0, "subset_n": 0, "coverage": 0.0,
            "mean_value_log": None, "mean_status": "not_proven",
        })
        result = evaluator.judge_record(record)
        self.assertEqual(result["verdict"], "clean", result)

    def test_conflict_exactly_005_does_not_disclose(self):
        record = baseline()
        record["ledger_rows"][0]["verdict_confidence_pct"] = 70.05
        result = evaluator.judge_record(record)
        self.assertEqual(result["verdict"], "clean", result)


def _set(path, value):
    def mutate(record):
        node = record
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = value
    return mutate


MUTATORS = {
    "legacy_label_present": _set(
        ("ledger_rows", 5, "claimed_probability_scale"),
        "fraction_0_to_1"),
    "claimed_stamp_mismatch": _set(
        ("ledger_rows", 0, "claimed_denominator"), 5),
    "duplicate_identity": lambda r: r["ledger_rows"].append(
        copy.deepcopy(r["ledger_rows"][0])),
    "claimed_status_mismatch": _set(
        ("ledger_rows", 0, "claimed_probability_status"), "missing"),
    "claimed_reason_mismatch": _set(
        ("ledger_rows", 0, "claimed_probability_reason"),
        "claimed_probability_absent"),
    "p_ship_mismatch": _set(("ledger_rows", 0, "p_ship"), 0.71),
    "claimed_label_mismatch": _set(
        ("ledger_rows", 0, "claimed_probability_source"),
        "oracle_p_stats"),
    "stale_claim_coherence": _set(
        ("ledger_rows", 0, "claimed_probability_stale_reason"),
        False),
    "q_mismatch": _set(("ledger_rows", 0, "q"), 0.5),
    "q_definition_mismatch": _set(
        ("ledger_rows", 0, "q_definition"), "devigged_fair"),
    "market_count_mismatch": _set(
        ("calibration_block", "market_valid"), 3),
    "market_status_mismatch": _set(
        ("calibration_block", "market_status"), "partial"),
    "headline_status_mismatch": _set(
        ("calibration_block", "brier_status"), "partial"),
    "headline_value_mismatch": _set(
        ("calibration_block", "brier_oracle"), 0.25),
    "headline_not_null": lambda r: (
        r["ledger_rows"][0].update({"odds": None, "q": None}),
        r["calibration_block"].update({
            "market_valid": 3, "market_missing": 1,
            "market_status": "partial",
            "market_reason": "market_odds_missing",
            "brier_status": "partial",
            "log_loss_status": "partial",
            "present_subset_n": 3,
            "present_subset_label":
                "market odds incomplete, subset diagnostic only, "
                "not headline",
            "brier_present_subset_mean": 0.0,
            "logloss_present_subset_mean": 0.0,
            "brier_market_present_subset_mean": 0.0})),
    "subset_mismatch": _set(
        ("calibration_block", "present_subset_n"), 4),
    "subset_label_mismatch": _set(
        ("calibration_block", "present_subset_label"),
        "partial subset diagnostic only, not headline"),
    "conflict_count_mismatch": _set(
        ("ledger_rows", 0, "verdict_confidence_pct"), 71.0),
    "denominator_equation_mismatch": _set(
        ("calibration_block", "claimed_missing"), 1),
    "settlement_count_mismatch": _set(
        ("settlement", "stated", "won"), 1),
    "settlement_duplicate_conflict": _set(
        ("settlement", "journal_occurrences", 1, "result"), "lost"),
    "hit_rate_mismatch": _set(
        ("settlement", "stated", "hit_rate"), 0.5),
    "slip_count_mismatch": _set(
        ("settlement", "stated", "slips_incomplete"), 0),
    "closing_count_mismatch": _set(
        ("closing", "stated", "denominator"), 3),
    "closing_duplicate_conflict": _set(
        ("closing", "journal_occurrences", 1, "booked_odds"), 1.95),
    "closing_consumed_unlawful": _set(
        ("closing", "journal_occurrences", 0, "closing",
         "captured_at"), "2026-12-24T20:30:00+01:00"),
    "closing_stamp_mismatch": _set(
        ("closing", "journal_occurrences", 0, "closing", "stamp",
         "booked_odds"), 1.85),
    "closing_value_mismatch": _set(
        ("closing", "journal_occurrences", 0, "closing",
         "value_log"), 0.5),
    "closing_mean_mismatch": _set(
        ("closing", "stated", "mean_value_log"), 0.5),
    "coverage_mismatch": _set(
        ("closing", "stated", "coverage"), 0.5),
}


class MutationRegistryTests(unittest.TestCase):
    def test_registry_codes_all_exercised(self):
        registry_codes = [entry["code"]
                          for entry in evaluator.MUTATION_REGISTRY]
        self.assertEqual(sorted(registry_codes),
                         sorted(MUTATORS.keys()))
        self.assertEqual(len(registry_codes),
                         len(set(registry_codes)))

    def test_each_mutation_surfaces_exact_code(self):
        for code, mutate in MUTATORS.items():
            with self.subTest(code=code):
                record = baseline()
                mutate(record)
                result = evaluator.judge_record(record)
                self.assertEqual(result["verdict"], "findings")
                self.assertIn(code, codes(result), result)

    def test_refusals(self):
        for mutate in (
                _set(("synthetic",), False),
                _set(("schema_version",), "other-1"),
                _set(("ledger_rows",), {}),
                _set(("calibration_block",), []),
        ):
            record = baseline()
            mutate(record)
            with self.assertRaises(evaluator.RefusalError):
                evaluator.judge_record(record)


HUGE = 10 ** 309


class Lane857LowTests(unittest.TestCase):
    """Lane852 four lows plus closed observations, tests first."""

    def test_complete_headline_keys_must_stand(self):
        for drop in (evaluator.HEADLINE_KEYS, ("brier_skill",)):
            record = baseline()
            for key in drop:
                del record["calibration_block"][key]
            result = evaluator.judge_record(record)
            self.assertEqual(result["verdict"], "findings")
            self.assertIn("headline_value_mismatch", codes(result))

    def test_calibration_claimed_status_judged(self):
        for value in ("partial", None):
            record = baseline()
            if value is None:
                del record["calibration_block"]["claimed_status"]
            else:
                record["calibration_block"]["claimed_status"] = value
            result = evaluator.judge_record(record)
            self.assertIn("claimed_status_mismatch", codes(result))

    def test_huge_shapes_named_never_raised(self):
        cases = []
        record = baseline()
        record["ledger_rows"][0]["odds"] = HUGE
        record["ledger_rows"][0]["q"] = None
        cases.append(record)
        record = baseline()
        obj = record["ledger_rows"][0]["claimed_probability"]
        obj["probability_fraction"] = HUGE
        obj["confidence_pct"] = HUGE
        body = {k: v for k, v in obj.items()
                if k != "claimed_probability_sha256"}
        obj["claimed_probability_sha256"] = hashlib.sha256(
            json.dumps(body, sort_keys=True,
                       separators=(",", ":")).encode()).hexdigest()
        cases.append(record)
        record = baseline()
        record["closing"]["journal_occurrences"][0][
            "booked_odds"] = HUGE
        cases.append(record)
        record = baseline()
        record["closing"]["journal_occurrences"][0]["closing"][
            "outcomes"]["over"] = HUGE
        cases.append(record)
        record = baseline()
        obj = record["ledger_rows"][0]["claimed_probability"]
        obj["basis"] = ["unconditional_win_probability"]
        body = {k: v for k, v in obj.items()
                if k != "claimed_probability_sha256"}
        obj["claimed_probability_sha256"] = hashlib.sha256(
            json.dumps(body, sort_keys=True,
                       separators=(",", ":")).encode()).hexdigest()
        cases.append(record)
        for record in cases:
            result = evaluator.judge_record(record)
            self.assertEqual(result["verdict"], "findings", result)
            self.assertFalse(result["grading_allowed"])
        # A numeric verdict percent is cross-check evidence at
        # any magnitude: huge counts a conflict, never ignored.
        record = baseline()
        record["ledger_rows"][0]["verdict_confidence_pct"] = HUGE
        result = evaluator.judge_record(record)
        self.assertIn("conflict_count_mismatch", codes(result))

    def test_unhashable_identity_shapes_refuse_by_name(self):
        for path in (
                ("settlement", "journal_occurrences", 0, "event_id"),
                ("closing", "journal_occurrences", 0, "event_id"),
                ("closing", "journal_occurrences", 0, "outcome")):
            record = baseline()
            node = record
            for key in path[:-1]:
                node = node[key]
            node[path[-1]] = ["syn843-e1"]
            with self.assertRaises(evaluator.RefusalError):
                evaluator.judge_record(record)

    def test_boolean_counts_and_float_version(self):
        cases = [
            (("calibration_block", "claimed_excluded"), True,
             "denominator_equation_mismatch"),
            (("ledger_rows", 0, "claimed_excluded"), True,
             "claimed_stamp_mismatch"),
            (("calibration_block", "present_subset_n"), False,
             "subset_mismatch"),
            (("settlement", "stated", "lost"), True,
             "settlement_count_mismatch"),
            (("settlement", "stated", "slips_incomplete"), True,
             "slip_count_mismatch"),
            (("closing", "stated", "unresolved_due"), True,
             "closing_count_mismatch"),
        ]
        for path, value, code in cases:
            record = baseline()
            node = record
            for key in path[:-1]:
                node = node[key]
            node[path[-1]] = value
            result = evaluator.judge_record(record)
            self.assertIn(code, codes(result), (path, result))
        record = baseline()
        record["ledger_rows"][0]["claimed_row_version"] = 1.0
        result = evaluator.judge_record(record)
        claimed = result["recomputed"]["claimed"]
        self.assertEqual(
            (claimed["present"], claimed["legacy_excluded"]), (3, 2))

    def test_closing_duplicate_payload_conflict(self):
        record = baseline()
        record["closing"]["journal_occurrences"][1]["closing"][
            "outcomes"] = {"over": 1.90, "under": 2.00,
                           "exactly": 8.0}
        result = evaluator.judge_record(record)
        self.assertIn("closing_duplicate_conflict", codes(result))
        record = baseline()
        record["closing"]["journal_occurrences"][1]["closing"][
            "captured_at"] = "2026-12-24T19:45:00+01:00"
        record["closing"]["journal_occurrences"][1]["closing"][
            "stamp"]["captured_at"] = "2026-12-24T19:45:00+01:00"
        result = evaluator.judge_record(record)
        self.assertIn("closing_duplicate_conflict", codes(result))

    def test_closing_missing_specifier_and_unlawful_value(self):
        # Missing specifier refuses by name at the occurrence,
        # matching settlement; the stamp expectation moved here.
        record = baseline()
        occ = record["closing"]["journal_occurrences"][0]
        del occ["specifier"]
        occ["closing"]["stamp"]["specifier"] = None
        with self.assertRaises(evaluator.RefusalError):
            evaluator.judge_record(record)
        record = baseline()
        closing = record["closing"]["journal_occurrences"][0][
            "closing"]
        closing["captured_at"] = "2026-12-24T20:30:00+01:00"
        closing["stamp"]["captured_at"] = \
            "2026-12-24T20:30:00+01:00"
        closing["consumed"] = False
        result = evaluator.judge_record(record)
        self.assertNotIn("closing_value_mismatch", codes(result))
        closing["fair"] = 0.99
        result = evaluator.judge_record(record)
        self.assertIn("closing_value_mismatch", codes(result))
        # Consumed alone may differ between duplicates: the
        # agreed payload value is the value in the mean.
        record = baseline()
        record["closing"]["journal_occurrences"][1]["closing"][
            "consumed"] = False
        result = evaluator.judge_record(record)
        self.assertEqual(result["verdict"], "clean", result)

    def test_closing_specifier_stands_without_capture(self):
        # Missing or null specifier refuses on every closing
        # occurrence, capture or not, so identity cannot drop a
        # field to evade canonical collapse.
        for mutate in ("missing", "null"):
            record = baseline()
            occ = record["closing"]["journal_occurrences"][3]
            self.assertIsNone(occ["closing"])
            if mutate == "missing":
                del occ["specifier"]
            else:
                occ["specifier"] = None
            with self.assertRaises(evaluator.RefusalError):
                evaluator.judge_record(record)
            # Duplicate evasion: consumed lawful row copied with
            # specifier dropped and closing absent, stated counts
            # adjusted to the inflated canonical set.
            record = baseline()
            dupe = copy.deepcopy(
                record["closing"]["journal_occurrences"][0])
            if mutate == "missing":
                del dupe["specifier"]
            else:
                dupe["specifier"] = None
            dupe["closing"] = None
            record["closing"]["journal_occurrences"].append(dupe)
            stated = record["closing"]["stated"]
            stated.update({"booked_occurrences": 5,
                           "canonical_unique": 4,
                           "unresolved_due": 2})
            with self.assertRaises(evaluator.RefusalError):
                evaluator.judge_record(record)
        # Empty-string specifier stands: it is a stated identity,
        # as claimed identity allows, never a missing one.
        record = baseline()
        record["closing"]["journal_occurrences"][3][
            "specifier"] = ""
        result = evaluator.judge_record(record)
        self.assertEqual(result["verdict"], "clean", result)
        # Absent closing beside a consumed lawful duplicate is
        # journal reload progression, clean in both orders; the
        # mean value is the consumed payload either way.
        for absent_index in (0, 1):
            record = baseline()
            record["closing"]["journal_occurrences"][
                absent_index]["closing"] = None
            result = evaluator.judge_record(record)
            self.assertEqual(result["verdict"], "clean", result)
        # Numeric payload equality: outcome price 9 beside 9.0
        # across duplicates is one payload, not a conflict.
        record = baseline()
        occs = record["closing"]["journal_occurrences"]
        occs[0]["closing"]["outcomes"]["exactly"] = 9
        occs[1]["closing"]["outcomes"]["exactly"] = 9.0
        result = evaluator.judge_record(record)
        self.assertEqual(result["verdict"], "clean", result)

    def test_extra_fields_closed_schema_refuse(self):
        for path in (("extra_field",),
                     ("calibration_block", "extra_field"),
                     ("settlement", "extra_field"),
                     ("settlement", "stated", "extra_field"),
                     ("closing", "extra_field"),
                     ("closing", "stated", "extra_field")):
            record = baseline()
            node = record
            for key in path[:-1]:
                node = node[key]
            node[path[-1]] = 1
            with self.assertRaises(evaluator.RefusalError):
                evaluator.judge_record(record)

    def test_wrapper_duplicate_keys_and_tracker_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "record.json"
            target = root / "out.json"
            text = json.dumps(baseline())
            source.write_text(
                '{"synthetic": false, ' + text[1:], encoding="utf-8")
            self.assertEqual(
                evaluator.main([str(source), str(target)]), 2)
            source.write_text(text, encoding="utf-8")
            tracker_dir = root / "tracker_store"
            tracker_dir.mkdir()
            inside = tracker_dir / "record.json"
            inside.write_text(text, encoding="utf-8")
            self.assertEqual(
                evaluator.main([str(inside), str(target)]), 2)
            link = root / "plain.json"
            os.symlink(inside, link)
            self.assertEqual(
                evaluator.main([str(link), str(target)]), 2)
            # Tracker refusal is path and resolved-target based,
            # not inode based: a hard link under a plain name is
            # the named limit in LIMITS, bounded by synthetic.
            hard = root / "hard.json"
            os.link(inside, hard)
            self.assertEqual(
                evaluator.main([str(hard), str(target)]), 0)
            self.assertEqual(
                evaluator.main([str(source), str(target)]), 0)


if __name__ == "__main__":
    unittest.main()
