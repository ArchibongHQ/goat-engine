"""LLM reader — test suite.

Named tests, per the verifier design §12 style: every test states
what must never recur. The suite runs hermetic synthetic legs plus
integration tests against the real 2 Dec early board (6 legs) with
the grounded FakeModel.

Temp files live under TMPDIR (the runner sets it to an isolated
dir under ~/workspace/scratch/ — never the shared /tmp).
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from ci_skip import requires_fixture

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from reader import (
    read_one_leg, resolve_params, run_reader, validate_decision,
)
from reader_attach import attach_annotations
from reader_constants import READER_VETO_LABEL
from reader_evidence import build_evidence
from reader_grounding import check_grounding
from reader_model import (
    EnvModelClient, FakeModel, LiveModelNotWiredError,
    MissingModelKeyError, ModelClient, ModelRouter, SYSTEM_PROMPT,
)

EARLY_DIR = os.path.expanduser(
    "~/workspace/daily-runs/2026-12-02")
# Live copy: params live beside the reader modules in files/, not in the
# staging dir (same convention as test_golden_master_e7.py's RUN_DIR).
PARAMS = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "reader_params.json")


def load_params():
    with open(PARAMS, "r", encoding="utf-8") as fh:
        return resolve_params(json.load(fh))


def synthetic_leg():
    """One synthetic leg with a full evidence trail."""
    verdict = {
        "eventId": "sr:match:10000001",
        "home": "CA Bucaramanga",
        "away": "Deportivo Cali",
        "league": "Liga DIMAYOR",
        "kickoff_wat": "2026-12-02 00:20:00+01:00",
        "verdict": "SELECTION",
        "market": "Home Team Total Corners",
        "market_id": "900300",
        "specifier": "total=3.5",
        "outcome": "Over 3.5",
        "odds": 1.50,
        "confidence": 58,
        "raw_prob": 70.6,
        "value_edge": -4.1,
        "raw_edge": 8.8,
        "combined_score": 68.85,
        "rationale": ("Bucaramanga corners last-5: 5.0 for, Cali 4.6 "
                      "against, expected 4.8, P(Over 3.5)=70.6% vs "
                      "margin-removed implied 61.7%."),
        "pivoted": False,
        "thin_data": False,
        "previews_found": 3,
        "previews_second_source": 1,
    }
    leg = {
        "eventId": "sr:match:10000001",
        "home": "CA Bucaramanga",
        "away": "Deportivo Cali",
        "league": "Liga DIMAYOR",
        "market": "Home Team Total Corners",
        "outcome": "Over 3.5",
        "specifier": "total=3.5",
        "odds": 1.50,
        "confidence": 58,
        "combined_score": 68.85,
    }
    enrichment = {
        "eventId": "sr:match:10000001",
        "non_goal_rates": {
            "status": "acquired — home corners last-5 5.0, away conceded 4.6",
        },
        "goal_timing": {"status": "acquired"},
        "h2h": {"status": "3 meetings, home won 2"},
        "xg": None,
        "elo": None,
    }
    p2 = {
        "eventId": "sr:match:10000001",
        "verdict": "AGREE",
        "p_mm": 0.68,
        "ev_mm": 0.02,
        "checks": {"D1": {"status": "AGREE"}, "D5": {"status": "AGREE"}},
    }
    return verdict, leg, enrichment, p2


def evidence_for():
    verdict, leg, enrichment, p2 = synthetic_leg()
    return build_evidence(verdict, leg, enrichment, p2,
                          [("all_early", 2, 6, None)]), verdict


class DictModel(ModelClient):
    """Test model: replies keyed by the leg's eventId (parsed from
    the evidence header); a list per leg plays replies in order,
    so correction turns can be scripted."""

    def __init__(self, replies, default=None):
        self.replies = {k: list(v) for k, v in replies.items()}
        self.default = default
        self.calls = []

    def generate(self, system, messages, tier):
        import re
        self.calls.append((tier, messages))
        event_id = "sr:match:0"
        for msg in messages:
            m = re.search(r"EVIDENCE FOR LEG (sr:match:\d+)",
                          msg.get("content", ""))
            if m:
                event_id = m.group(1)
                break
        queue = self.replies.get(event_id) or []
        if queue:
            return queue.pop(0)
        if self.default is not None:
            return self.default
        return json.dumps({
            "eventId": event_id, "decision": "KEEP", "haircut": 0,
            "reason": "No contradiction in the evidence trail.",
            "citations": ["V1"],
        })


class RaisingModel(ModelClient):
    """Test model: raises on the Nth call (0-based)."""

    def __init__(self, raise_on=0):
        self.raise_on = raise_on
        self.calls = 0

    def generate(self, system, messages, tier):
        self.calls += 1
        if self.calls - 1 == self.raise_on:
            raise RuntimeError("simulated provider failure")
        return json.dumps({
            "eventId": "sr:match:10000001", "decision": "KEEP",
            "haircut": 0, "reason": "No contradiction.",
            "citations": ["V1"],
        })


def downgrade_json(event_id, haircut=10, reason=None, citations=None):
    return json.dumps({
        "eventId": event_id,
        "decision": "DOWNGRADE",
        "haircut": haircut,
        "reason": reason or ("Confidence 58% overstates a 3-match "
                             "sample at odds 1.50."),
        "citations": citations or ["V1", "E1"],
    })


def veto_json(event_id, reason=None, citations=None):
    return json.dumps({
        "eventId": event_id,
        "decision": "VETO",
        "haircut": 0,
        "reason": reason or ("The previews contradict the pick: "
                             "home corners last-5 5.0 is a 3-match "
                             "sample and the rationale overstates it."),
        "citations": citations or ["E1"],
    })


class TestReaderValidation(unittest.TestCase):
    def setUp(self):
        self.params = load_params()
        self.evidence, self.verdict = evidence_for()
        self.team_names = {"CA Bucaramanga", "Deportivo Cali"}

    def test_grounded_fake_keep(self):
        record = read_one_leg(FakeModel(mode="grounded"), self.evidence,
                              self.params, self.team_names)
        self.assertEqual(record["decision"], "KEEP")
        self.assertEqual(record["haircut"], 0)
        self.assertEqual(record["reader_status"], "ok")
        self.assertEqual(record["correction_turns"], 0)
        self.assertTrue(record["grounding"]["passed"])

    def test_hallucinating_model_caught(self):
        # The task's core test: invented 9.99 / ZZ9ZZZ / 99% must be
        # caught by grounding and the deterministic verdict must stand.
        record = read_one_leg(FakeModel(mode="hallucinating"),
                              self.evidence, self.params,
                              self.team_names)
        self.assertEqual(record["decision"], "KEEP")
        self.assertEqual(record["reader_status"], "grounding_failed")
        self.assertEqual(record["correction_turns"], 1)
        failures = " ".join(record["grounding"]["failures"])
        self.assertIn("9.99", failures)
        self.assertIn("ZZ9ZZZ", failures)
        self.assertIn("99%", failures)

    def test_echo_downgrade_accepted(self):
        model = FakeModel(mode="echo",
                          reply_text=downgrade_json("sr:match:10000001"))
        record = read_one_leg(model, self.evidence,
                              self.params, self.team_names)
        self.assertEqual(record["decision"], "DOWNGRADE")
        self.assertEqual(record["haircut"], 10)
        self.assertEqual(record["reader_status"], "ok")
        self.assertTrue(record["grounding"]["passed"])

    def test_echo_veto_accepted_with_evidence_citation(self):
        model = FakeModel(mode="echo",
                          reply_text=veto_json("sr:match:10000001"))
        record = read_one_leg(model, self.evidence,
                              self.params, self.team_names)
        self.assertEqual(record["decision"], "VETO")
        self.assertEqual(record["haircut"], 0)
        self.assertEqual(record["reader_status"], "ok")

    def test_veto_without_evidence_citation_rejected(self):
        # A veto citing only the verdict's own rationale is not a
        # second opinion — it is rejected and the leg is kept.
        model = FakeModel(mode="echo", reply_text=veto_json(
            "sr:match:10000001", citations=["V1"]))
        record = read_one_leg(model, self.evidence,
                              self.params, self.team_names)
        self.assertEqual(record["decision"], "KEEP")
        self.assertEqual(record["reader_status"], "validation_failed")
        self.assertTrue(any("EVIDENCE" in f
                            for f in record["validation_failures"]))

    def test_veto_citing_p_line_accepted(self):
        # The veto bar counts E OR P citations (re-derivation is
        # evidence too) — a veto citing only a P2 line is valid.
        model = FakeModel(mode="echo", reply_text=veto_json(
            "sr:match:10000001",
            reason="The P2 re-derivation disagrees at odds 1.50.",
            citations=["P1"]))
        record = read_one_leg(model, self.evidence,
                              self.params, self.team_names)
        self.assertEqual(record["decision"], "VETO")
        self.assertEqual(record["reader_status"], "ok")

    def test_veto_without_grounded_fact_rejected(self):
        # A veto reason with no verifiable fact in it is not an
        # auditable judgement — it fails grounding even though it
        # cites a real line and invents nothing.
        model = FakeModel(mode="echo", reply_text=veto_json(
            "sr:match:10000001",
            reason="The enrichment record contradicts the pick."))
        record = read_one_leg(model, self.evidence,
                              self.params, self.team_names)
        self.assertEqual(record["decision"], "KEEP")
        self.assertEqual(record["reader_status"], "grounding_failed")
        self.assertEqual(record["correction_turns"], 1)

    def test_invalid_haircut_rejected(self):
        model = FakeModel(mode="echo", reply_text=downgrade_json(
            "sr:match:10000001", haircut=20))
        record = read_one_leg(model, self.evidence,
                              self.params, self.team_names)
        self.assertEqual(record["decision"], "KEEP")
        self.assertEqual(record["reader_status"], "validation_failed")

    def test_float_haircut_rejected(self):
        # 10.0 is not 10: the ladder is ints, and bool/float must
        # not pass by ==.
        model = FakeModel(mode="echo", reply_text=downgrade_json(
            "sr:match:10000001", haircut=10.0))
        record = read_one_leg(model, self.evidence,
                              self.params, self.team_names)
        self.assertEqual(record["reader_status"], "validation_failed")

    def test_duplicate_json_keys_rejected(self):
        raw = ('{"eventId": "sr:match:10000001", '
               '"eventId": "sr:match:10000001", "decision": "KEEP", '
               '"haircut": 0, "reason": "No contradiction.", '
               '"citations": ["V1"]}')
        model = FakeModel(mode="echo", reply_text=raw)
        record = read_one_leg(model, self.evidence,
                              self.params, self.team_names)
        self.assertEqual(record["reader_status"], "validation_failed")

    def test_wrong_event_id_rejected(self):
        model = FakeModel(mode="echo", reply_text=downgrade_json(
            "sr:match:99999999"))
        record = read_one_leg(model, self.evidence,
                              self.params, self.team_names)
        self.assertEqual(record["decision"], "KEEP")
        self.assertEqual(record["reader_status"], "validation_failed")

    def test_add_decision_rejected(self):
        raw = json.dumps({
            "eventId": "sr:match:10000001", "decision": "ADD",
            "haircut": 0, "reason": "Add a better market.",
            "citations": ["V1"]})
        model = FakeModel(mode="echo", reply_text=raw)
        record = read_one_leg(model, self.evidence,
                              self.params, self.team_names)
        self.assertEqual(record["decision"], "KEEP")
        self.assertEqual(record["reader_status"], "validation_failed")

    def test_unknown_citation_rejected(self):
        model = FakeModel(mode="echo", reply_text=downgrade_json(
            "sr:match:10000001", citations=["Z9"]))
        record = read_one_leg(model, self.evidence,
                              self.params, self.team_names)
        self.assertEqual(record["reader_status"], "validation_failed")

    def test_reason_too_long_rejected(self):
        long_reason = "x" * 601
        model = FakeModel(mode="echo", reply_text=downgrade_json(
            "sr:match:10000001", reason=long_reason))
        record = read_one_leg(model, self.evidence,
                              self.params, self.team_names)
        self.assertEqual(record["reader_status"], "validation_failed")

    def test_parse_failure_keeps_leg(self):
        model = FakeModel(mode="echo", reply_text="not json at all")
        record = read_one_leg(model, self.evidence,
                              self.params, self.team_names)
        self.assertEqual(record["decision"], "KEEP")
        self.assertEqual(record["reader_status"], "validation_failed")
        self.assertTrue(record.get("parse_failed"))

    def test_correction_turn_recovers(self):
        # First reply hallucinates, second is grounded: the leg is
        # read, the correction turn is used once, status ok.
        model = DictModel({
            "sr:match:10000001": [
                json.dumps({
                    "eventId": "sr:match:10000001",
                    "decision": "DOWNGRADE", "haircut": 10,
                    "reason": "Too confident at 99% and odds 9.99.",
                    "citations": ["V1"]}),
                json.dumps({
                    "eventId": "sr:match:10000001",
                    "decision": "KEEP", "haircut": 0,
                    "reason": "No contradiction in the evidence trail.",
                    "citations": ["V1"]}),
            ]})
        record = read_one_leg(model, self.evidence,
                              self.params, self.team_names)
        self.assertEqual(record["decision"], "KEEP")
        self.assertEqual(record["reader_status"], "ok")
        self.assertEqual(record["correction_turns"], 1)

    def test_validation_correction_turn_recovers(self):
        # First reply is invalid JSON, second is valid: the
        # validation-failure correction path (not only grounding).
        model = DictModel({
            "sr:match:10000001": [
                "not json at all",
                json.dumps({
                    "eventId": "sr:match:10000001",
                    "decision": "KEEP", "haircut": 0,
                    "reason": "No contradiction.",
                    "citations": ["V1"]}),
            ]})
        record = read_one_leg(model, self.evidence,
                              self.params, self.team_names)
        self.assertEqual(record["decision"], "KEEP")
        self.assertEqual(record["reader_status"], "ok")
        self.assertEqual(record["correction_turns"], 1)
        self.assertNotIn("parse_failed", record)

    def test_only_one_correction_turn_total(self):
        # A leg that fails validation, then grounding, does NOT get
        # a second retry — the correction budget is ONE total, and
        # total model calls per leg is at most 2.
        model = DictModel({
            "sr:match:10000001": [
                "not json at all",
                json.dumps({
                    "eventId": "sr:match:10000001",
                    "decision": "DOWNGRADE", "haircut": 10,
                    "reason": "Too confident at 99% and odds 9.99.",
                    "citations": ["V1"]}),
                json.dumps({
                    "eventId": "sr:match:10000001",
                    "decision": "KEEP", "haircut": 0,
                    "reason": "No contradiction.",
                    "citations": ["V1"]}),
            ]})
        record = read_one_leg(model, self.evidence,
                              self.params, self.team_names)
        self.assertEqual(record["reader_status"], "grounding_failed")
        self.assertEqual(record["correction_turns"], 1)
        self.assertEqual(len(model.calls), 2)

    def test_second_failure_after_grounding(self):
        # Grounding fails, then the retry fails validation: the final
        # status is the final failure (validation_failed), not the
        # first one.
        model = DictModel({
            "sr:match:10000001": [
                json.dumps({
                    "eventId": "sr:match:10000001",
                    "decision": "DOWNGRADE", "haircut": 10,
                    "reason": "Too confident at 99% and odds 9.99.",
                    "citations": ["V1"]}),
                "not json at all",
            ]})
        record = read_one_leg(model, self.evidence,
                              self.params, self.team_names)
        self.assertEqual(record["reader_status"], "validation_failed")
        self.assertEqual(record["correction_turns"], 1)
        self.assertEqual(len(model.calls), 2)

    def test_model_error_first_call(self):
        model = RaisingModel(raise_on=0)
        record = read_one_leg(model, self.evidence,
                              self.params, self.team_names)
        self.assertEqual(record["decision"], "KEEP")
        self.assertEqual(record["reader_status"], "model_error")
        self.assertEqual(record["correction_turns"], 0)
        # Exception text is never embedded (type name only).
        self.assertNotIn("simulated provider failure", record["reason"])

    def test_model_error_on_retry(self):
        # First reply invalid JSON, the retry call raises: model_error.
        model = DictModel({
            "sr:match:10000001": ["not json at all"]})
        original_generate = model.generate

        def flaky(system, messages, tier):
            if len(model.calls) >= 1:
                raise RuntimeError("provider died mid-pass")
            return original_generate(system, messages, tier)
        model.generate = flaky
        record = read_one_leg(model, self.evidence,
                              self.params, self.team_names)
        self.assertEqual(record["reader_status"], "model_error")
        self.assertEqual(record["correction_turns"], 1)

    def test_grounding_catches_invented_team(self):
        # "Millonarios FC" is a real board team but is not in THIS
        # leg's evidence block — naming it must fail grounding.
        reason = ("Millonarios FC also play corners well, so this "
                  "pick is weak.")
        result = check_grounding(reason, self.evidence["text"],
                                 {"CA Bucaramanga", "Deportivo Cali",
                                  "Millonarios FC"})
        self.assertFalse(result)
        self.assertTrue(any("Millonarios FC" in f for f in result.failures))

    def test_accented_and_digit_team_names(self):
        # Accents and digits in team names must survive the grounded
        # FakeModel's header parse and the grounding check.
        verdict, leg, enrichment, p2 = synthetic_leg()
        verdict["home"] = "Atlético Madrid"
        verdict["away"] = "FC 08 Homburg"
        leg["home"] = "Atlético Madrid"
        leg["away"] = "FC 08 Homburg"
        evidence = build_evidence(verdict, leg, enrichment, p2,
                                  [("all_early", 1, 6, None)])
        record = read_one_leg(FakeModel(mode="grounded"), evidence,
                              self.params,
                              {"Atlético Madrid", "FC 08 Homburg"})
        self.assertEqual(record["decision"], "KEEP")
        self.assertEqual(record["reader_status"], "ok")
        self.assertIn("Atlético Madrid v FC 08 Homburg",
                      record["reason"])

    def test_top_tier_refused(self):
        with self.assertRaises(ValueError):
            ModelRouter().model_for("top")
        with self.assertRaises(ValueError):
            FakeModel().generate(SYSTEM_PROMPT, [], "top")

    def test_env_model_client_requires_key(self):
        old = os.environ.pop("GOAT_LLM_API_KEY", None)
        try:
            with self.assertRaises(MissingModelKeyError):
                EnvModelClient()
        finally:
            if old is not None:
                os.environ["GOAT_LLM_API_KEY"] = old
        os.environ["GOAT_LLM_API_KEY"] = "test-key-not-real"
        try:
            client = EnvModelClient()
            self.assertFalse(client.live_wired)
            with self.assertRaises(LiveModelNotWiredError):
                client.generate(SYSTEM_PROMPT, [], "mid")
        finally:
            os.environ.pop("GOAT_LLM_API_KEY", None)


class TestGroundingAdversarial(unittest.TestCase):
    def setUp(self):
        self.evidence = ("EVIDENCE: Real Potosi v FC Universitario de "
                         "Vinto at odds 1.16, confidence 58%, code "
                         "ABC123, kickoff 2026-12-02.")
        self.teams = {"Real Potosi", "FC Universitario de Vinto"}

    def test_one_dp_odds_same_number(self):
        # 1.5 IS 1.50 — the same number in a different spelling passes.
        result = check_grounding(
            "Odds 1.5 look wrong.", "EVIDENCE: odds 1.50.",
            set())
        self.assertTrue(result)

    def test_invented_one_dp_odds_caught(self):
        result = check_grounding(
            "Odds 9.9 look wrong.", "EVIDENCE: odds 1.50.", set())
        self.assertFalse(result)
        self.assertTrue(any("9.9" in f for f in result.failures))

    def test_invented_three_dp_odds_caught(self):
        result = check_grounding(
            "Odds 9.999 look wrong.", "EVIDENCE: odds 1.50.", set())
        self.assertFalse(result)

    def test_substring_percentage_trap(self):
        # 158% is not 58% — token comparison, never substring.
        result = check_grounding(
            "Confidence 158% is too high.", "EVIDENCE: confidence 58%.",
            set())
        self.assertFalse(result)

    def test_substring_odds_trap(self):
        # 1.50 does not live inside 11.50.
        result = check_grounding(
            "Odds 1.50 look fine.", "EVIDENCE: odds 11.50.", set())
        self.assertFalse(result)

    def test_off_board_fixture_caught(self):
        result = check_grounding(
            "Real Madrid v Barcelona are weak at odds 1.50.",
            self.evidence, self.teams)
        self.assertFalse(result)
        self.assertTrue(any("Real Madrid" in f for f in result.failures))

    def test_fixture_mid_sentence_checked(self):
        # The old fixture regex was dead for this phrasing; the
        # phrase check must catch a wrong fixture written mid-sentence.
        result = check_grounding(
            "Real Potosi v FC Universitario de Vinto at odds 1.16.",
            self.evidence, self.teams)
        self.assertTrue(result)
        result = check_grounding(
            "Real Potosi v FC Universitario de Vinto at odds 9.99.",
            self.evidence, self.teams)
        self.assertFalse(result)

    def test_zero_width_smuggling_caught(self):
        # A zero-width char inside an invented number must not hide it.
        result = check_grounding(
            "Odds 9.\u200b99 look wrong.", "EVIDENCE: odds 1.50.", set())
        self.assertFalse(result)
        result = check_grounding(
            "Odds 1.\u200b50 look fine.", "EVIDENCE: odds 1.50.", set())
        self.assertTrue(result)

    def test_spaced_percentage_passes(self):
        result = check_grounding(
            "Confidence 58 % is high.", "EVIDENCE: confidence 58%.",
            set())
        self.assertTrue(result)

    def test_lowercase_code_passes_when_real(self):
        result = check_grounding(
            "Load code abc123.", "EVIDENCE: code ABC123.", set())
        self.assertTrue(result)

    def test_six_letter_words_are_not_codes(self):
        # LEAGUE / MARKET / DOUBLE are prose, not booking codes.
        result = check_grounding(
            "The LEAGUE table and MARKET move suggest a DOUBLE chance.",
            "EVIDENCE: no numbers here.", set())
        self.assertTrue(result)

    def test_written_date_must_be_verbatim(self):
        # "2 December 2026" is the same date as 2026-12-02, but the
        # model must copy the ISO form verbatim — fail closed.
        result = check_grounding(
            "Kickoff 2 December 2026.", "EVIDENCE: kickoff 2026-12-02.",
            set())
        self.assertFalse(result)


class TestEvidenceBlock(unittest.TestCase):
    def test_evidence_frozen_and_complete(self):
        evidence, _ = evidence_for()
        self.assertIn("[V1]", evidence["text"])
        self.assertIn("[P1]", evidence["text"])
        self.assertIn("[E1]", evidence["text"])
        self.assertIn("[S1]", evidence["text"])
        # Verbatim facts the grounding check relies on.
        self.assertIn("CA Bucaramanga v Deportivo Cali", evidence["text"])
        self.assertIn("1.50", evidence["text"])
        self.assertIn("58%", evidence["text"])
        # Missing data is labelled, never invented.
        self.assertIn("Not publicly available", evidence["text"])
        # The preview trail lives in E, not V.
        self.assertIn("Rule-16 previews found:", evidence["text"])
        self.assertTrue(any(line_id.startswith("E")
                            and "Rule-16 previews" in text
                            for line_id, text in evidence["lines"].items()))
        # Line ids in the map match the text.
        for line_id, text in evidence["lines"].items():
            self.assertIn("[%s] %s" % (line_id, text), evidence["text"])

    def test_combined_odds_in_s_line(self):
        evidence, _ = evidence_for()
        verdict, leg, enrichment, p2 = synthetic_leg()
        evidence = build_evidence(verdict, leg, enrichment, p2,
                                  [("all_early", 1, 6, 4.31)])
        self.assertIn("Slip all_early: rank 1 of 6 legs, combined odds "
                      "4.31.", evidence["text"])

    @requires_fixture("runs_2026_12_02")
    def test_real_enrichment_shape_rendered(self):
        # The real enrichment record (not the synthetic shape): the
        # last-5 corner rates must be rendered, not six false
        # "Not publicly available" lines.
        from reader_evidence import load_json, verdict_list
        verdicts = verdict_list(load_json(
            os.path.join(EARLY_DIR, "early_verdicts.json"), "verdicts"))
        enrichment = load_json(
            os.path.join(EARLY_DIR, "early_enrichment_v2.json"),
            "enrichment")
        verdict = [v for v in verdicts
                   if v["eventId"] == "sr:match:76990444"][0]
        evidence = build_evidence(
            verdict, {"eventId": verdict["eventId"]},
            enrichment.get("sr:match:76990444"), None,
            [("all_early", 1, 6, 4.31)])
        self.assertIn("last-5 home: matches", evidence["text"])
        self.assertIn("corners for [", evidence["text"])
        self.assertNotIn("last5: Not publicly available",
                         evidence["text"])
        self.assertIn("Rule-16 previews found:", evidence["text"])

    def test_leg_verdict_mismatch(self):
        from reader_evidence import leg_verdict_mismatch
        verdict, leg, _e, _p = synthetic_leg()
        self.assertEqual(leg_verdict_mismatch(leg, verdict), [])
        changed = dict(leg, odds=1.99)
        self.assertTrue(any("odds" in m
                            for m in leg_verdict_mismatch(changed, verdict)))
        changed = dict(leg, market="Away Team Total Corners")
        self.assertTrue(any("market" in m
                            for m in leg_verdict_mismatch(changed, verdict)))
        changed = dict(leg, specifier="total=4.5")
        self.assertTrue(any("specifier" in m
                            for m in leg_verdict_mismatch(changed, verdict)))


class TestFullPass(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="llm_reader_test_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.params = load_params()

    def _early_paths(self):
        return (
            os.path.join(EARLY_DIR, "early_verdicts.json"),
            os.path.join(EARLY_DIR, "early_slips.json"),
            os.path.join(EARLY_DIR, "early_enrichment_v2.json"),
            os.path.join(EARLY_DIR, "early_verify_board_report.json"),
        )

    def _enable(self):
        old = os.environ.get("GOAT_READER_ENABLED")
        os.environ["GOAT_READER_ENABLED"] = "1"
        return old

    def _restore_enabled(self, old):
        if old is None:
            os.environ.pop("GOAT_READER_ENABLED", None)
        else:
            os.environ["GOAT_READER_ENABLED"] = old

    @requires_fixture("runs_2026_12_02")
    def test_real_early_board_grounded(self):
        # Integration test: the real 2 Dec early board (6 legs) with
        # the grounded FakeModel. The reader must read all 6 legs,
        # keep them all, and never touch the input files.
        verdicts_path, slips_path, enrich_path, verify_path = \
            self._early_paths()
        before = {}
        for path in (verdicts_path, slips_path, enrich_path, verify_path):
            with open(path, "rb") as fh:
                before[path] = hashlib.sha256(fh.read()).hexdigest()
        out_path = os.path.join(self.tmp, "reader_result_2026-12-02.json")
        old_enabled = self._enable()
        try:
            rc = run_reader({
                "verdicts": verdicts_path, "slips": slips_path,
                "enrichment": enrich_path, "verdict_file": verify_path,
                "out": out_path, "date": "2026-12-02", "scope": "all",
                "params": PARAMS, "fake_model": "grounded",
            })
        finally:
            self._restore_enabled(old_enabled)
        self.assertEqual(rc, 0)
        with open(out_path, "r", encoding="utf-8") as fh:
            result = json.load(fh)
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["legs_read"], 6)
        self.assertEqual(result["summary"]["keep"], 6)
        self.assertEqual(result["summary"]["veto"], 0)
        self.assertEqual(result["summary"]["unread"], 0)
        self.assertEqual(result["summary"]["grounding_failures"], 0)
        self.assertTrue(result["p2_present"])
        self.assertEqual(result["p2_legs_covered"], 6)
        self.assertIsNotNone(result["board_hash"])
        # The reader never edits its inputs.
        for path, digest in before.items():
            with open(path, "rb") as fh:
                self.assertEqual(hashlib.sha256(fh.read()).hexdigest(),
                                 digest, "reader modified %s" % path)

    @requires_fixture("runs_2026_12_02")
    def test_veto_rate_flag_end_to_end(self):
        # 2 of 6 legs vetoed (33%) through run_reader with an
        # injected per-leg model: the flag must be set, and the
        # vetoes still attach as labels.
        verdicts_path, slips_path, enrich_path, _ = self._early_paths()
        with open(verdicts_path, "r", encoding="utf-8") as fh:
            verdicts = json.load(fh)["verdicts"]
        veto_ids = [v["eventId"] for v in verdicts[:2]]
        replies = {}
        for v in verdicts[:2]:
            replies[v["eventId"]] = [json.dumps({
                "eventId": v["eventId"], "decision": "VETO", "haircut": 0,
                "reason": ("The enrichment record contradicts the pick "
                           "at odds %.2f." % v["odds"]),
                "citations": ["E1"]})]
        out_path = os.path.join(self.tmp, "reader_veto_rate.json")
        old_enabled = self._enable()
        try:
            rc = run_reader({
                "verdicts": verdicts_path, "slips": slips_path,
                "enrichment": enrich_path, "verdict_file": None,
                "out": out_path, "date": "2026-12-02", "scope": "all",
                "params": PARAMS, "fake_model": None,
            }, model=DictModel(replies))
        finally:
            self._restore_enabled(old_enabled)
        self.assertEqual(rc, 0)
        with open(out_path, "r", encoding="utf-8") as fh:
            result = json.load(fh)
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["legs_read"], 6)
        self.assertEqual(result["summary"]["veto"], 2)
        self.assertTrue(result["summary"]["reader_veto_rate_exceeded"])
        self.assertEqual(
            sorted(leg["eventId"] for leg in result["legs"]
                   if leg["decision"] == "VETO"),
            sorted(veto_ids))

    @requires_fixture("runs_2026_12_02")
    def test_scope_subset_and_unknown(self):
        # A whitespace-padded scope name still matches; an unknown
        # name is recorded and warned, not silently dropped.
        verdicts_path, slips_path, enrich_path, _ = self._early_paths()
        out_path = os.path.join(self.tmp, "reader_scope.json")
        old_enabled = self._enable()
        try:
            rc = run_reader({
                "verdicts": verdicts_path, "slips": slips_path,
                "enrichment": enrich_path, "verdict_file": None,
                "out": out_path, "date": "2026-12-02",
                "scope": " strongest_early , no_such_slip",
                "params": PARAMS, "fake_model": "grounded",
            })
        finally:
            self._restore_enabled(old_enabled)
        self.assertEqual(rc, 0)
        with open(out_path, "r", encoding="utf-8") as fh:
            result = json.load(fh)
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["legs_read"], 3)
        self.assertEqual(result["scope_unknown"], ["no_such_slip"])

    @requires_fixture("runs_2026_12_02")
    def test_empty_board(self):
        verdicts_path = os.path.join(self.tmp, "verdicts_empty.json")
        with open(verdicts_path, "w", encoding="utf-8") as fh:
            json.dump({"verdicts": []}, fh)
        _, slips_path, enrich_path, _ = self._early_paths()
        out_path = os.path.join(self.tmp, "reader_empty.json")
        old_enabled = self._enable()
        try:
            rc = run_reader({
                "verdicts": verdicts_path, "slips": slips_path,
                "enrichment": enrich_path, "verdict_file": None,
                "out": out_path, "date": "2026-12-02", "scope": "all",
                "params": PARAMS, "fake_model": "grounded",
            })
        finally:
            self._restore_enabled(old_enabled)
        self.assertEqual(rc, 0)
        with open(out_path, "r", encoding="utf-8") as fh:
            result = json.load(fh)
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["legs_read"], 0)
        self.assertEqual(len(result["skipped"]), 6)

    @requires_fixture("runs_2026_12_02")
    def test_dedup_across_slips(self):
        # Every early leg is in all_early; three are also in
        # strongest_early. record["slip"] is the alphabetically
        # first slip; membership lists both.
        verdicts_path, slips_path, enrich_path, _ = self._early_paths()
        out_path = os.path.join(self.tmp, "reader_dedup.json")
        old_enabled = self._enable()
        try:
            rc = run_reader({
                "verdicts": verdicts_path, "slips": slips_path,
                "enrichment": enrich_path, "verdict_file": None,
                "out": out_path, "date": "2026-12-02", "scope": "all",
                "params": PARAMS, "fake_model": "grounded",
            })
        finally:
            self._restore_enabled(old_enabled)
        self.assertEqual(rc, 0)
        with open(out_path, "r", encoding="utf-8") as fh:
            result = json.load(fh)
        self.assertTrue(all(leg["slip"] == "all_early"
                            for leg in result["legs"]))
        from reader_evidence import (
            build_evidence, load_json, slip_legs_by_name, verdict_list,
        )
        verdicts = verdict_list(load_json(verdicts_path, "verdicts"))
        slips_by_name = slip_legs_by_name(load_json(slips_path, "slips"))
        enrichment = load_json(enrich_path, "enrichment")
        strongest = slips_by_name["strongest_early"][0]
        verdict = [v for v in verdicts
                   if v["eventId"] == strongest["eventId"]][0]
        membership = [("all_early", 1, 6, 4.31),
                      ("strongest_early", 1, 3, 2.75)]
        evidence = build_evidence(verdict, strongest,
                                  enrichment.get(verdict["eventId"]),
                                  None, membership)
        self.assertIn("Slip all_early:", evidence["text"])
        self.assertIn("Slip strongest_early:", evidence["text"])

    @requires_fixture("runs_2026_12_02")
    def test_echo_cli_via_run_reader(self):
        # --fake-model echo:<json> works through the CLI (it used to
        # crash with a ValueError). Scope to one leg: the echo reply
        # carries that leg's eventId.
        verdicts_path, _, enrich_path, _ = self._early_paths()
        with open(verdicts_path, "r", encoding="utf-8") as fh:
            verdicts = json.load(fh)["verdicts"]
        first = verdicts[0]
        slips_path = os.path.join(self.tmp, "slips_single.json")
        with open(slips_path, "w", encoding="utf-8") as fh:
            json.dump({"slips": [{"name": "single_1", "legs": [{
                "eventId": first["eventId"],
                "market": first["market"], "outcome": first["outcome"],
                "specifier": first.get("specifier") or "",
                "odds": first["odds"]}]}]}, fh)
        echo = json.dumps({
            "eventId": first["eventId"], "decision": "DOWNGRADE",
            "haircut": 10,
            "reason": ("Confidence %s%% overstates thin data at odds "
                       "%.2f." % (first["confidence"], first["odds"])),
            "citations": ["V1", "E1"]})
        out_path = os.path.join(self.tmp, "reader_echo_cli.json")
        old_enabled = self._enable()
        try:
            rc = run_reader({
                "verdicts": verdicts_path, "slips": slips_path,
                "enrichment": enrich_path, "verdict_file": None,
                "out": out_path, "date": "2026-12-02", "scope": "all",
                "params": PARAMS, "fake_model": "echo:%s" % echo,
            })
        finally:
            self._restore_enabled(old_enabled)
        self.assertEqual(rc, 0)
        with open(out_path, "r", encoding="utf-8") as fh:
            result = json.load(fh)
        self.assertEqual(result["legs_read"], 1)
        self.assertEqual(result["legs"][0]["decision"], "DOWNGRADE")
        self.assertEqual(result["legs"][0]["haircut"], 10)

    def test_unknown_fake_model_exit_2(self):
        verdicts_path, slips_path, enrich_path, _ = self._early_paths()
        out_path = os.path.join(self.tmp, "reader_bogus.json")
        old_enabled = self._enable()
        try:
            rc = run_reader({
                "verdicts": verdicts_path, "slips": slips_path,
                "enrichment": enrich_path, "verdict_file": None,
                "out": out_path, "date": "2026-12-02", "scope": "all",
                "params": PARAMS, "fake_model": "bogus",
            })
        finally:
            self._restore_enabled(old_enabled)
        self.assertEqual(rc, 2)

    @requires_fixture("runs_2026_12_02")
    def test_leg_verdict_mismatch_recorded(self):
        # A slip leg whose odds differ from its verdict is not
        # judged: it is recorded evidence_mismatch and kept.
        verdicts_path, _, enrich_path, _ = self._early_paths()
        with open(verdicts_path, "r", encoding="utf-8") as fh:
            verdicts = json.load(fh)["verdicts"]
        first = verdicts[0]
        slips_path = os.path.join(self.tmp, "slips_mismatch.json")
        with open(slips_path, "w", encoding="utf-8") as fh:
            json.dump({"slips": [{"name": "single_1", "legs": [{
                "eventId": first["eventId"],
                "market": first["market"], "outcome": first["outcome"],
                "specifier": first.get("specifier") or "",
                "odds": first["odds"] + 0.50}]}]}, fh)
        out_path = os.path.join(self.tmp, "reader_mismatch.json")
        old_enabled = self._enable()
        try:
            rc = run_reader({
                "verdicts": verdicts_path, "slips": slips_path,
                "enrichment": enrich_path, "verdict_file": None,
                "out": out_path, "date": "2026-12-02", "scope": "all",
                "params": PARAMS, "fake_model": "grounded",
            })
        finally:
            self._restore_enabled(old_enabled)
        self.assertEqual(rc, 0)
        with open(out_path, "r", encoding="utf-8") as fh:
            result = json.load(fh)
        self.assertEqual(result["legs_read"], 0)
        self.assertEqual(result["summary"]["unread"], 1)
        self.assertEqual(result["legs"][0]["reader_status"],
                         "evidence_mismatch")
        self.assertEqual(result["legs"][0]["decision"], "KEEP")

    def test_kill_switch_off(self):
        old = os.environ.pop("GOAT_READER_ENABLED", None)
        try:
            out_path = os.path.join(self.tmp, "reader_disabled.json")
            rc = run_reader({
                "verdicts": os.path.join(EARLY_DIR, "early_verdicts.json"),
                "slips": os.path.join(EARLY_DIR, "early_slips.json"),
                "enrichment": os.path.join(
                    EARLY_DIR, "early_enrichment_v2.json"),
                "verdict_file": None, "out": out_path,
                "date": "2026-12-02", "scope": "all",
                "params": PARAMS, "fake_model": None,
            })
        finally:
            if old is not None:
                os.environ["GOAT_READER_ENABLED"] = old
        self.assertEqual(rc, 0)
        with open(out_path, "r", encoding="utf-8") as fh:
            result = json.load(fh)
        self.assertEqual(result["status"], "reader_disabled")
        self.assertEqual(result["legs_read"], 0)
        self.assertIsNone(result["board_hash"])

    def test_fake_model_does_not_bypass_kill_switch(self):
        # --fake-model is for tests/demos; it does NOT bypass the
        # kill switch.
        old = os.environ.pop("GOAT_READER_ENABLED", None)
        try:
            out_path = os.path.join(self.tmp, "reader_fake_disabled.json")
            rc = run_reader({
                "verdicts": os.path.join(EARLY_DIR, "early_verdicts.json"),
                "slips": os.path.join(EARLY_DIR, "early_slips.json"),
                "enrichment": os.path.join(
                    EARLY_DIR, "early_enrichment_v2.json"),
                "verdict_file": None, "out": out_path,
                "date": "2026-12-02", "scope": "all",
                "params": PARAMS, "fake_model": "grounded",
            })
        finally:
            if old is not None:
                os.environ["GOAT_READER_ENABLED"] = old
        self.assertEqual(rc, 0)
        with open(out_path, "r", encoding="utf-8") as fh:
            result = json.load(fh)
        self.assertEqual(result["status"], "reader_disabled")
        self.assertEqual(result["legs_read"], 0)

    @requires_fixture("runs_2026_12_02")
    def test_no_key_skips_without_fake_fallback(self):
        old_key = os.environ.pop("GOAT_LLM_API_KEY", None)
        old_enabled = os.environ.get("GOAT_READER_ENABLED")
        os.environ["GOAT_READER_ENABLED"] = "1"
        try:
            out_path = os.path.join(self.tmp, "reader_nokey.json")
            rc = run_reader({
                "verdicts": os.path.join(EARLY_DIR, "early_verdicts.json"),
                "slips": os.path.join(EARLY_DIR, "early_slips.json"),
                "enrichment": os.path.join(
                    EARLY_DIR, "early_enrichment_v2.json"),
                "verdict_file": None, "out": out_path,
                "date": "2026-12-02", "scope": "all",
                "params": PARAMS, "fake_model": None,
            })
        finally:
            if old_key is not None:
                os.environ["GOAT_LLM_API_KEY"] = old_key
            if old_enabled is None:
                os.environ.pop("GOAT_READER_ENABLED", None)
            else:
                os.environ["GOAT_READER_ENABLED"] = old_enabled
        self.assertEqual(rc, 0)
        with open(out_path, "r", encoding="utf-8") as fh:
            result = json.load(fh)
        self.assertEqual(result["status"], "reader_skipped")
        self.assertEqual(result["skip_reason"], "no_key")
        self.assertEqual(result["legs_read"], 0)

    @requires_fixture("runs_2026_12_02")
    def test_key_without_adapter_skips(self):
        # A key with no live provider wired is a skipped pass, not a
        # "complete" board of per-leg model errors.
        old_key = os.environ.get("GOAT_LLM_API_KEY")
        old_enabled = os.environ.get("GOAT_READER_ENABLED")
        os.environ["GOAT_LLM_API_KEY"] = "test-key-not-real"
        os.environ["GOAT_READER_ENABLED"] = "1"
        try:
            out_path = os.path.join(self.tmp, "reader_noadapter.json")
            rc = run_reader({
                "verdicts": os.path.join(EARLY_DIR, "early_verdicts.json"),
                "slips": os.path.join(EARLY_DIR, "early_slips.json"),
                "enrichment": os.path.join(
                    EARLY_DIR, "early_enrichment_v2.json"),
                "verdict_file": None, "out": out_path,
                "date": "2026-12-02", "scope": "all",
                "params": PARAMS, "fake_model": None,
            })
        finally:
            if old_key is None:
                os.environ.pop("GOAT_LLM_API_KEY", None)
            else:
                os.environ["GOAT_LLM_API_KEY"] = old_key
            if old_enabled is None:
                os.environ.pop("GOAT_READER_ENABLED", None)
            else:
                os.environ["GOAT_READER_ENABLED"] = old_enabled
        self.assertEqual(rc, 0)
        with open(out_path, "r", encoding="utf-8") as fh:
            result = json.load(fh)
        self.assertEqual(result["status"], "reader_skipped")
        self.assertEqual(result["skip_reason"], "no_live_adapter")
        self.assertEqual(result["legs_read"], 0)

    def test_missing_params_file_exit_2(self):
        verdicts_path, slips_path, enrich_path, _ = self._early_paths()
        out_path = os.path.join(self.tmp, "reader_badparams.json")
        old_enabled = self._enable()
        try:
            rc = run_reader({
                "verdicts": verdicts_path, "slips": slips_path,
                "enrichment": enrich_path, "verdict_file": None,
                "out": out_path, "date": "2026-12-02", "scope": "all",
                "params": os.path.join(self.tmp, "no_such_params.json"),
                "fake_model": "grounded",
            })
        finally:
            self._restore_enabled(old_enabled)
        self.assertEqual(rc, 2)

    def test_malformed_params_exit_2(self):
        bad_params = os.path.join(self.tmp, "params_bad.json")
        with open(bad_params, "w", encoding="utf-8") as fh:
            json.dump({"max_reason_chars": "six hundred"}, fh)
        verdicts_path, slips_path, enrich_path, _ = self._early_paths()
        out_path = os.path.join(self.tmp, "reader_badparams2.json")
        old_enabled = self._enable()
        try:
            rc = run_reader({
                "verdicts": verdicts_path, "slips": slips_path,
                "enrichment": enrich_path, "verdict_file": None,
                "out": out_path, "date": "2026-12-02", "scope": "all",
                "params": bad_params, "fake_model": "grounded",
            })
        finally:
            self._restore_enabled(old_enabled)
        self.assertEqual(rc, 2)

    def test_unreadable_verdicts_exit_2(self):
        _, slips_path, enrich_path, _ = self._early_paths()
        out_path = os.path.join(self.tmp, "reader_badinputs.json")
        old_enabled = self._enable()
        try:
            rc = run_reader({
                "verdicts": os.path.join(self.tmp, "no_such.json"),
                "slips": slips_path, "enrichment": enrich_path,
                "verdict_file": None, "out": out_path,
                "date": "2026-12-02", "scope": "all",
                "params": PARAMS, "fake_model": "grounded",
            })
        finally:
            self._restore_enabled(old_enabled)
        self.assertEqual(rc, 2)

    @requires_fixture("runs_2026_12_02")
    def test_out_collides_with_input_exit_2(self):
        verdicts_path, slips_path, enrich_path, _ = self._early_paths()
        with open(verdicts_path, "rb") as fh:
            before = hashlib.sha256(fh.read()).hexdigest()
        old_enabled = self._enable()
        try:
            rc = run_reader({
                "verdicts": verdicts_path, "slips": slips_path,
                "enrichment": enrich_path, "verdict_file": None,
                "out": verdicts_path, "date": "2026-12-02",
                "scope": "all", "params": PARAMS,
                "fake_model": "grounded",
            })
        finally:
            self._restore_enabled(old_enabled)
        self.assertEqual(rc, 2)
        with open(verdicts_path, "rb") as fh:
            self.assertEqual(hashlib.sha256(fh.read()).hexdigest(), before)

    @requires_fixture("runs_2026_12_02")
    def test_attach_sidecar(self):
        verdicts_path = os.path.join(EARLY_DIR, "early_verdicts.json")
        with open(verdicts_path, "r", encoding="utf-8") as fh:
            verdicts = json.load(fh)["verdicts"]
        with open(verdicts_path, "rb") as fh:
            before = hashlib.sha256(fh.read()).hexdigest()
        first, second = verdicts[0], verdicts[1]
        reader_path = os.path.join(self.tmp, "reader_result.json")
        reader_result = {
            "reader_version": "goat-reader 1.0.0",
            "date": "2026-12-02",
            "summary": {"keep": 4, "downgrade": 1, "veto": 1},
            "legs": [
                {"eventId": first["eventId"], "decision": "DOWNGRADE",
                 "haircut": 10,
                 "reason": "Confidence 68% overstates thin data.",
                 "citations": ["V1"], "reader_status": "ok",
                 "slip": "all_early"},
                {"eventId": second["eventId"], "decision": "VETO",
                 "haircut": 0,
                 "reason": "The enrichment record contradicts the pick.",
                 "citations": ["E1"], "reader_status": "ok",
                 "slip": "all_early"},
            ],
        }
        with open(reader_path, "w", encoding="utf-8") as fh:
            json.dump(reader_result, fh)
        out_path = os.path.join(self.tmp, "reader_annotations.json")
        sidecar = attach_annotations(verdicts_path, reader_path, out_path)
        ann_first = sidecar["annotations"][first["eventId"]]
        self.assertEqual(ann_first["decision"], "DOWNGRADE")
        self.assertEqual(ann_first["display_confidence"],
                         first["confidence"] - 10)
        ann_second = sidecar["annotations"][second["eventId"]]
        self.assertEqual(ann_second["label"], READER_VETO_LABEL)
        self.assertIsNone(ann_second["display_confidence"])
        self.assertEqual(sidecar["verdicts_file"], verdicts_path)
        # The verdict file is byte-identical: the reader never edits it.
        with open(verdicts_path, "rb") as fh:
            self.assertEqual(hashlib.sha256(fh.read()).hexdigest(), before)

    @requires_fixture("runs_2026_12_02")
    def test_attach_rejects_string_haircut(self):
        verdicts_path = os.path.join(EARLY_DIR, "early_verdicts.json")
        with open(verdicts_path, "r", encoding="utf-8") as fh:
            first = json.load(fh)["verdicts"][0]
        reader_path = os.path.join(self.tmp, "reader_str_haircut.json")
        with open(reader_path, "w", encoding="utf-8") as fh:
            json.dump({"date": "2026-12-02", "legs": [
                {"eventId": first["eventId"], "decision": "DOWNGRADE",
                 "haircut": "10", "reason": "x", "citations": ["V1"],
                 "reader_status": "ok"}]}, fh)
        with self.assertRaises(ValueError):
            attach_annotations(verdicts_path, reader_path,
                               os.path.join(self.tmp, "ann.json"))

    @requires_fixture("runs_2026_12_02")
    def test_attach_unknown_event_id_warned(self):
        verdicts_path = os.path.join(EARLY_DIR, "early_verdicts.json")
        reader_path = os.path.join(self.tmp, "reader_unknown.json")
        with open(reader_path, "w", encoding="utf-8") as fh:
            json.dump({"date": "2026-12-02", "legs": [
                {"eventId": "sr:match:99999999", "decision": "VETO",
                 "haircut": 0, "reason": "x", "citations": ["E1"],
                 "reader_status": "ok"}]}, fh)
        sidecar = attach_annotations(
            verdicts_path, reader_path,
            os.path.join(self.tmp, "ann_unknown.json"))
        self.assertEqual(sidecar["annotations"], {})
        self.assertEqual(len(sidecar["warnings"]), 1)
        self.assertIn("sr:match:99999999", sidecar["warnings"][0])

    @requires_fixture("runs_2026_12_02")
    def test_attach_duplicate_event_id_rejected(self):
        verdicts_path = os.path.join(EARLY_DIR, "early_verdicts.json")
        with open(verdicts_path, "r", encoding="utf-8") as fh:
            first = json.load(fh)["verdicts"][0]
        reader_path = os.path.join(self.tmp, "reader_dup.json")
        with open(reader_path, "w", encoding="utf-8") as fh:
            json.dump({"date": "2026-12-02", "legs": [
                {"eventId": first["eventId"], "decision": "KEEP",
                 "haircut": 0, "reason": "x", "citations": ["V1"],
                 "reader_status": "ok"},
                {"eventId": first["eventId"], "decision": "VETO",
                 "haircut": 0, "reason": "y", "citations": ["E1"],
                 "reader_status": "ok"}]}, fh)
        with self.assertRaises(ValueError):
            attach_annotations(verdicts_path, reader_path,
                               os.path.join(self.tmp, "ann_dup.json"))

    @requires_fixture("runs_2026_12_02")
    def test_attach_non_list_legs_rejected(self):
        verdicts_path = os.path.join(EARLY_DIR, "early_verdicts.json")
        reader_path = os.path.join(self.tmp, "reader_nolist.json")
        with open(reader_path, "w", encoding="utf-8") as fh:
            json.dump({"date": "2026-12-02", "legs": "not a list"}, fh)
        with self.assertRaises(ValueError):
            attach_annotations(verdicts_path, reader_path,
                               os.path.join(self.tmp, "ann_nolist.json"))

    @requires_fixture("runs_2026_12_02")
    def test_veto_is_label_never_drop(self):
        # A vetoed leg stays in the verdicts and in every slip; the
        # sidecar carries the label and nothing else changes.
        verdicts_path = os.path.join(EARLY_DIR, "early_verdicts.json")
        slips_path = os.path.join(EARLY_DIR, "early_slips.json")
        with open(verdicts_path, "r", encoding="utf-8") as fh:
            verdicts = json.load(fh)["verdicts"]
        with open(slips_path, "r", encoding="utf-8") as fh:
            slips = json.load(fh)["slips"]
        veto_id = verdicts[0]["eventId"]
        reader_path = os.path.join(self.tmp, "reader_veto.json")
        with open(reader_path, "w", encoding="utf-8") as fh:
            json.dump({
                "reader_version": "goat-reader 1.0.0",
                "date": "2026-12-02", "summary": {"veto": 1},
                "legs": [{"eventId": veto_id, "decision": "VETO",
                          "haircut": 0,
                          "reason": "The enrichment record contradicts it.",
                          "citations": ["E1"], "reader_status": "ok",
                          "slip": "all_early"}],
            }, fh)
        out_path = os.path.join(self.tmp, "reader_veto_ann.json")
        sidecar = attach_annotations(verdicts_path, reader_path, out_path)
        self.assertEqual(
            sidecar["annotations"][veto_id]["label"], READER_VETO_LABEL)
        # The leg is still a selection in the verdicts and in a slip.
        self.assertTrue(any(v["eventId"] == veto_id
                            and v["verdict"] == "SELECTION"
                            for v in verdicts))
        self.assertTrue(any(
            leg.get("eventId") == veto_id
            for slip in slips for leg in slip["legs"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
