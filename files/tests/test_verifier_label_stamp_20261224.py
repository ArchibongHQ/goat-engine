#!/usr/bin/env python3
"""Verifier label stamping at promotion (24 Dec 2026 early board).

Tonight shape: Goal Verifier PASS_LABELLED promoted two KEEP_LABELLED
legs, the supported-only rebuild found zero eligible legs, and the
final validator still failed with three R27 unlabelled violations
(verifier_labelled, m1_hard_trigger, audit_weakly_supported) because
the promoted selections kept their pre-verifier gate_labels. The
early rebuild re-gated in memory and discarded the result, so the
labels never reached the canonical early_verdicts.json.

Promotion must stamp every selection violation into gate_labels,
idempotently, without touching a clean supported leg, the claim
fields, or supported-only eligibility. The early rebuild must also
persist its gated verdicts. Pipeline health must record the early
stage the early cron names, isolated from main outcome counting.
"""
import copy
import json
import os
import shutil
import sys
import tempfile
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import board_gate  # noqa: E402
import merge_early  # noqa: E402
import pipeline_health as health  # noqa: E402
from engine import goal_verifier as gv  # noqa: E402

DATE = "2026-12-24"


def _audit(verdict, event_id, market, outcome, specifier, odds):
    return {"verdict": verdict, "delta_pts": 1.0,
            "evidence_key": {"eventId": event_id, "market": market,
                             "outcome": outcome,
                             "specifier": specifier, "odds": odds}}


def _leg_a():
    # Waterhouse shape: KEEP_LABELLED, trigger GOAL_STORY, bound
    # audit UNVERIFIABLE. Pre-verifier labels only.
    return {
        "eventId": "sr:match:77708596", "home": "Waterhouse FC",
        "away": "Humble Lions FC", "verdict": "SELECTION",
        "market": "1st Half - 1X2", "outcome": "Draw",
        "market_family": "halves_1x2", "specifier": "", "odds": 4.0,
        "confidence": 20.2, "value_edge": -2.4, "raw_edge": 2.6,
        "raw_prob": 27.6, "implied_prob": 25.0, "c_hat": 20.2,
        "ev_value": -19.2, "combined_score": 30.0,
        "gate_labels": ["negative_value_edge",
                        "below_confidence_floor", "data_thin",
                        "negative_ev", "negative_ev", "no_story_pick",
                        "evidence_audit_stale", "audit_unverifiable"],
        "ranking_penalty_pts": 175.0, "combined_score_labelled": -145.0,
        "slip_eligible": True,
        "goal_verifier": {
            "action": "KEEP_LABELLED", "trigger": "GOAL_STORY",
            "reason": "GOAL_TARGET_AUDIT: swap reverted, leg kept",
            "evidence_audit": _audit(
                "UNVERIFIABLE", "sr:match:77708596",
                "1st Half - 1X2", "Draw", "", 4.0),
            "swap_target_audit": _audit(
                "WEAKLY_SUPPORTED", "sr:match:77708596",
                "Double Chance", "Home or Draw", "", 1.01)}}


def _leg_b():
    # Alajuelense shape: KEEP_LABELLED, trigger M1, bound audit
    # WEAKLY_SUPPORTED, stale audit_unverifiable label recorded.
    return {
        "eventId": "sr:match:78100636",
        "home": "Liga Deportiva Alajuelense",
        "away": "CS Cartagines", "verdict": "SELECTION",
        "market": "Home O/U", "outcome": "Over 0.5",
        "market_family": "home_total", "specifier": "total=0.5",
        "odds": 1.31, "confidence": 73.0, "value_edge": 2.0,
        "raw_edge": 7.0, "raw_prob": 83.3, "implied_prob": 76.3,
        "c_hat": 73.0, "ev_value": -4.4, "combined_score": 60.0,
        "gate_labels": ["data_thin", "negative_ev", "no_story_pick",
                        "evidence_audit_stale", "audit_unverifiable"],
        "ranking_penalty_pts": 125.0, "combined_score_labelled": -65.0,
        "slip_eligible": True,
        "goal_verifier": {
            "action": "KEEP_LABELLED", "trigger": "M1",
            "reason": "GOAL_TARGET_AUDIT: swap reverted, leg kept",
            "evidence_audit": _audit(
                "WEAKLY_SUPPORTED", "sr:match:78100636",
                "Home O/U", "Over 0.5", "total=0.5", 1.31),
            "swap_target_audit": _audit(
                "WEAKLY_SUPPORTED", "sr:match:78100636",
                "Over/Under", "Over 0.5", "total=0.5", 1.1)}}


def _clean_leg():
    return {
        "eventId": "sr:match:clean", "home": "Clean FC",
        "away": "Supported FC", "verdict": "SELECTION",
        "market": "Over/Under", "outcome": "Over 0.5",
        "market_family": "total", "specifier": "total=0.5",
        "odds": 1.4, "confidence": 75.0, "value_edge": 3.6,
        "raw_edge": 5.0, "raw_prob": 76.4, "implied_prob": 71.4,
        "c_hat": 75.0, "ev_value": 5.0, "combined_score": 80.0,
        "gate_labels": [], "ranking_penalty_pts": 0.0,
        "combined_score_labelled": 80.0, "slip_eligible": True,
        "story_pick": {"market": "Over/Under", "outcome": "Over 0.5"},
        "bookAs": {"market_name": "Over/Under",
                   "selection_desc": "Over 0.5",
                   "specifier": "total=0.5", "market_id": "18"},
        "goal_verifier": {
            "action": "KEEP", "trigger": None, "reason": "supported",
            "evidence_audit": _audit(
                "SUPPORTED", "sr:match:clean", "Over/Under",
                "Over 0.5", "total=0.5", 1.4)}}


def _swapped_leg():
    leg = _clean_leg()
    leg.update({"eventId": "sr:match:swapped", "gate_labels": [],
                "combined_score": 70.0,
                "combined_score_labelled": 70.0})
    leg["goal_verifier"] = {
        "action": "SWAP", "trigger": "GOAL_STORY",
        "reason": "swap target audited weakly",
        "evidence_audit": _audit(
            "SUPPORTED", "sr:match:swapped", "1X2", "Home", "", 2.0),
        "swap_target_audit": _audit(
            "WEAKLY_SUPPORTED", "sr:match:swapped", "Over/Under",
            "Over 0.5", "total=0.5", 1.4)}
    return leg


def _missing_verifier_leg():
    leg = _leg_a()
    leg["eventId"] = "sr:match:no-verifier"
    leg["gate_labels"] = []
    del leg["goal_verifier"]
    return leg


def _write(path, obj):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh)


class PromoteLabelStampCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="verifier-label-stamp-")
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        _write(os.path.join(self.dir, "early_verdicts.json"),
               {"date": DATE, "arbiter_promoted": True,
                "verdicts": [{"eventId": "old"}]})
        _write(os.path.join(self.dir, "early_slips.json"),
               {"date": DATE, "slips": []})
        _write(os.path.join(
            self.dir, "early_verifier_result_%s.json" % DATE),
            {"verdict": "PASS_LABELLED", "exit_code": 0})
        _write(os.path.join(self.dir, "swapped_slips_%s.json" % DATE),
               {"date": DATE, "slips": []})

    def _promote(self, verdicts):
        _write(os.path.join(
            self.dir, "swapped_verdicts_%s.json" % DATE), verdicts)
        gv.promote_swapped_board(self.dir, DATE, prefix="early_")
        with open(os.path.join(self.dir, "early_verdicts.json"),
                  encoding="utf-8") as fh:
            return json.load(fh)["verdicts"]

    def test_tonight_shape_labels_stamped_eligibility_zero(self):
        promoted = self._promote([_leg_a(), _leg_b()])
        labels_a = promoted[0]["gate_labels"]
        labels_b = promoted[1]["gate_labels"]
        self.assertIn("verifier_labelled", labels_a)
        self.assertIn("m1_hard_trigger", labels_b)
        self.assertIn("audit_weakly_supported", labels_b)
        # Duplicate pre-existing labels collapse, order is kept.
        self.assertEqual(len(labels_a), len(set(labels_a)))
        # Validator R27 label checks: no FAIL remains on either leg.
        fails = [msg for severity, msg
                 in board_gate.reason_findings(
                     copy.deepcopy(promoted))
                 if severity == "FAIL"]
        self.assertEqual(fails, [])
        # Supported-only eligibility is unchanged: zero eligible.
        eligible = [v for v in promoted if merge_early.eligible(v)[0]]
        self.assertEqual(eligible, [])
        self.assertEqual(
            [merge_early.eligible(v)[1] for v in promoted],
            ["keep_labelled:GOAL_STORY", "keep_labelled:M1"])
        # Claim fields are preserved exactly.
        for before, after in zip([_leg_a(), _leg_b()], promoted):
            for field in ("confidence", "value_edge", "raw_edge",
                          "raw_prob", "c_hat", "ev_value", "odds",
                          "market", "outcome", "specifier"):
                self.assertEqual(after[field], before[field], field)

    def test_clean_supported_leg_unchanged(self):
        clean = _clean_leg()
        promoted = self._promote([copy.deepcopy(clean)])
        self.assertEqual(promoted[0], clean)
        self.assertTrue(merge_early.eligible(promoted[0])[0])

    def test_rerun_idempotent(self):
        first = self._promote([_leg_a(), _leg_b()])
        second = self._promote(copy.deepcopy(first))
        self.assertEqual(second, first)

    def test_swapped_leg_target_audit_label_stamped(self):
        promoted = self._promote([_swapped_leg()])
        self.assertIn("swap_target_weakly_supported",
                      promoted[0]["gate_labels"])
        fails = [msg for severity, msg
                 in board_gate.reason_findings(
                     copy.deepcopy(promoted))
                 if severity == "FAIL"]
        self.assertEqual(fails, [])
        self.assertFalse(merge_early.eligible(promoted[0])[0])

    def test_missing_verifier_record_stamps_no_verifier_label(self):
        promoted = self._promote([_missing_verifier_leg()])
        labels = promoted[0]["gate_labels"]
        self.assertIn("below_confidence_floor", labels)
        self.assertIn("negative_value_edge", labels)
        self.assertNotIn("verifier_labelled", labels)
        self.assertNotIn("m1_hard_trigger", labels)
        self.assertEqual(merge_early.eligible(promoted[0]),
                         (False, "no_goal_verifier"))


class PipelineHealthEarlyStageCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="pipeline-health-early-")
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.run_dir = os.path.join(self.dir, DATE)
        os.makedirs(self.run_dir)

    def test_early_stage_recorded_isolated_from_main_counting(self):
        for stage in health.STAGES:
            self.assertTrue(
                health.record_stage(self.run_dir, stage, "ok"))
        self.assertTrue(
            health.record_stage(self.run_dir, "early", "failed",
                                detail="zero eligible legs"))
        doc = health.load_stage_results(self.run_dir)
        self.assertEqual(doc["stages"]["early"]["status"], "failed")
        # A failed early stage never moves the main stopped_at.
        self.assertIsNone(doc["stopped_at"])
        self.assertIsNone(health.stopped_at(doc))
        # Main outcome counting is untouched by early recording.
        self.assertEqual(
            health.record_outcome(self.dir, DATE, success=True), 0)
        result = health.evaluate_health(
            self.dir, DATE,
            now=health.datetime(2026, 12, 24, 5, 0,
                                tzinfo=health.WAT),
            ledger_path=os.path.join(self.dir, "no-ledger.json"))
        self.assertEqual(result["consecutive_failures"], 0)
        self.assertEqual(set(result["stages"]), set(health.STAGES))
        self.assertEqual(result["early_stage"], "failed")
        self.assertFalse(any("early" in reason
                             for reason in result["reasons"]))

    def test_early_stage_cli_accepted(self):
        rc = health.main(["record-stage", "--run-dir", self.run_dir,
                          "--stage", "early", "--status", "skipped"])
        self.assertEqual(rc, 0)
        doc = health.load_stage_results(self.run_dir)
        self.assertEqual(doc["stages"]["early"]["status"], "skipped")
        # Before the main pipeline runs, stopped_at still names the
        # first main stage, never the early stage.
        self.assertEqual(doc["stopped_at"], "acquire")


if __name__ == "__main__":
    unittest.main()
