#!/usr/bin/env python3
"""Owner H integrity: verifier swap writer semantics + early lh/la.

A swap must be reversible and auditable from its record alone:
original, target, final shipped leg, final reason and bookAs all
describe the same leg. Early verdicts must record lh/la so lambda
and game-state consumers are not locked out.

Run from the pipeline files dir:
    python3 -m unittest tests.test_owner_h_swap_writer_early_lambda -v
"""
import copy
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from engine.goat_verifier import _apply_repairs, _revert_swaps
from engine.goat_verifier_swap import make_swap_record, validate_log_record
from engine.goal_verifier_evidence import resolve_lambdas
import board_gate


def _verdict():
    return {
        "eventId": "sr:match:9001", "home": "Alpha FC", "away": "Beta FC",
        "league": "Test League", "verdict": "SELECTION",
        "market": "Over/Under", "market_id": "18", "specifier": "total=2.5",
        "outcome": "Over 2.5", "odds": 2.0, "market_family": "totals",
        "confidence": 70.0, "raw_prob": 76.2, "implied_prob": 66.7,
        "raw_edge": 9.5, "value_edge": 3.3, "combined_score": 72.0,
        "score_breakdown": {"edge": 16.5, "confidence": 70.0, "data": 65,
                            "lowvar": 100, "news": 70},
        "rationale": "Original rationale. Model lam 1.80/1.20.",
        "decision_reason": "Selected: Over/Under Over 2.5.",
        "bookAs": None,
        "gate_labels": ["old_label"], "ranking_penalty_pts": 25.0,
        "combined_score_labelled": 47.0, "slip_eligible": False,
        "evaluated_families": {
            "totals": {"selected": True,
                       "reason": "Selected: Over/Under Over 2.5."},
            "double_chance": {"selected": False,
                              "reason": "Not selected: Double Chance."},
        },
    }


def _record(verdict):
    from engine.goat_verifier_swap import _original_block
    rederived = {"recorded_prob": 76.2, "recorded_edge": 9.5,
                 "p_mm": 0.70, "ev_mm": 5.0, "fixture": "Alpha FC v Beta FC",
                 "slip": None}
    base = {
        "swap_id": "V-20261219-001", "date": "2026-12-19",
        "run_id": "test", "event_id": verdict["eventId"],
        "fixture": "Alpha FC v Beta FC", "league": "Test League",
        "slips_affected": [],
        "original": _original_block(verdict, None, rederived),
        "evidence": {"p_mm_original": 0.70, "p_mm_swapped": None,
                     "ev_mm_original": 5.0, "ev_mm_swapped": None},
        "verifier_version": "test", "timestamp": "2026-12-19T07:45:00+00:00",
    }
    target = {"market": "Double Chance", "market_id": "24", "specifier": "",
              "outcome": "Home or Away", "odds": 1.50, "probability": 0.75,
              "p_mm": 0.74, "ev_mm": 11.0, "edge": 8.3, "confidence": 72.0,
              "calibrated_edge": 5.3, "implied_prob": 66.7,
              "combined_score": 74.0, "ev_lb": 0.01,
              "family": "double_chance", "score_gain": 5.0,
              "pmm_gain_pp": 4.0}
    _act, record = make_swap_record(
        base, target, "GOAL_AUDIT", "target wins by >2 pts",
        base["evidence"], verdict)
    return record


class TestSwapWriterCoherence(unittest.TestCase):
    def test_bookas_written_even_when_original_missing(self):
        verdict = _verdict()
        record = _record(verdict)
        out, _ = _apply_repairs([verdict], {"slips": []}, [], [record])
        self.assertEqual(out[0]["bookAs"], {
            "market_name": "Double Chance", "specifier": "",
            "selection_desc": "Home or Away", "market_id": "24"})

    def test_final_reason_and_family_flags_describe_target(self):
        verdict = _verdict()
        record = _record(verdict)
        out, _ = _apply_repairs([verdict], {"slips": []}, [], [record])
        got = out[0]
        self.assertIn("Double Chance", got["decision_reason"])
        self.assertIn("Home or Away", got["decision_reason"])
        fams = got["evaluated_families"]
        self.assertFalse(fams["totals"]["selected"])
        self.assertTrue(fams["double_chance"]["selected"])
        self.assertIn("Double Chance", fams["double_chance"]["reason"])
        # Original stays auditable on the record.
        self.assertEqual(record["original"]["decision_reason"],
                         "Selected: Over/Under Over 2.5.")
        self.assertIn("Original rationale", record["original"]["rationale"])
        # Final block on the record matches the shipped verdict.
        final = record["final"]
        self.assertEqual(final["market"], got["market"])
        self.assertEqual(final["outcome"], got["outcome"])
        self.assertEqual(final["bookAs"], got["bookAs"])
        self.assertEqual(final["decision_reason"], got["decision_reason"])
        self.assertEqual(validate_log_record(record), [])

    def test_revert_round_trip_restores_original(self):
        verdict = _verdict()
        original = copy.deepcopy(verdict)
        record = _record(verdict)
        swapped, slips = _apply_repairs([verdict], {"slips": []}, [], [record])
        out, _ = _revert_swaps([verdict], {"slips": []}, swapped, slips,
                               [record], ["sr:match:9001"])
        got = dict(out[0])
        self.assertEqual(got.pop("verifier_label"), "VERIFIER_FLAG")
        self.assertEqual(got, original)

    def test_revert_from_record_alone(self):
        # No original verdict list: the record snapshot must suffice.
        verdict = _verdict()
        original = copy.deepcopy(verdict)
        record = _record(verdict)
        swapped, slips = _apply_repairs([verdict], {"slips": []}, [], [record])
        out, _ = _revert_swaps([], {"slips": []}, swapped, slips,
                               [record], ["sr:match:9001"])
        got = dict(out[0])
        self.assertEqual(got.pop("verifier_label"), "VERIFIER_FLAG")
        self.assertEqual(got, original)

    def test_validate_rejects_incoherent_book_as_and_missing_reason(self):
        verdict = _verdict()
        record = _record(verdict)
        _apply_repairs([verdict], {"slips": []}, [], [record])
        bad = copy.deepcopy(record)
        bad["swapped"]["book_as"]["market_id"] = "18"  # original's id
        problems = validate_log_record(bad)
        self.assertTrue(any("book_as" in p for p in problems), problems)
        bad2 = copy.deepcopy(record)
        bad2["reason"] = ""
        problems2 = validate_log_record(bad2)
        self.assertTrue(any("reason" in p for p in problems2), problems2)
        bad3 = copy.deepcopy(record)
        bad3["final"]["bookAs"]["market_name"] = "Over/Under"
        problems3 = validate_log_record(bad3)
        self.assertTrue(any("final" in p for p in problems3), problems3)


class TestBoardGateSwapBookAs(unittest.TestCase):
    def test_candidate_without_market_id_never_inherits_original_id(self):
        v = _verdict()
        v["bookAs"] = {"market_name": "Over/Under", "specifier": "total=2.5",
                       "selection_desc": "Over 2.5", "market_id": "18"}
        cand = {"market": "Double Chance", "outcome": "Home or Away",
                "family": "double_chance", "odds": 1.50, "specifier": "",
                "confidence": 72.0, "value_edge": 5.3, "raw_edge": 8.3,
                "implied_prob": 66.7, "market_id": None,
                "combined_score": 74.0,
                "score_breakdown": {"edge": 26.5, "confidence": 72.0,
                                    "data": 65, "lowvar": 100, "news": 70}}
        board_gate._swap_to(v, cand, ["test_violation"], reason="test")
        self.assertEqual(v["bookAs"]["market_name"], "Double Chance")
        self.assertIsNone(v["bookAs"]["market_id"])


class TestEarlyLambda(unittest.TestCase):
    def test_resolve_lambdas_reads_structured_lh_la(self):
        verdict = {"rationale": "expected goals 1.35 / 1.20. Pick made.",
                   "evaluated_families": {}, "lh": 1.35, "la": 1.20}
        lam_h, lam_a, total, source, _flags = resolve_lambdas(verdict)
        self.assertAlmostEqual(lam_h, 1.35)
        self.assertAlmostEqual(lam_a, 1.20)
        self.assertAlmostEqual(total, 2.55)

    def test_equal_lambda_reads_verdict_lh_la(self):
        flag, pair = board_gate.equal_lambda({"lh": 1.40, "la": 1.40})
        self.assertTrue(flag)
        self.assertEqual(pair, (1.40, 1.40))

    def test_early_builder_records_lh_la(self):
        path = os.path.join(os.path.dirname(HERE), "build_early_analysis.py")
        with open(path, encoding="utf-8") as fh:
            src = fh.read()
        self.assertIn('"lh": md["lh"]', src)
        self.assertIn('"la": md["la"]', src)


if __name__ == "__main__":
    unittest.main()
