"""Arbiter and Oracle contract at the live producer seam.

The live producer must run Oracle exactly as imported, never a
copied producer card ranked from GOAT candidates. The Arbiter then
chooses the GOAT pick or the Oracle pick. A judge checker injected
by the caller decides disagreements. With no judge injected, the
deterministic fallback decides and every surface names that plainly
instead of counting the fallback as a failed fact check.
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_core
import arbiter_judge
import trinity_router
import arbiter_live
import arbiter_producer as producer
import arbiter_producers
import oracle_adapter

WAT = timezone(timedelta(hours=1))


def row():
    kickoff = datetime.now(WAT) + timedelta(hours=3)
    return {
        "eventId": "sr:1", "home": "Home FC", "away": "Away FC",
        "kickoff_wat": kickoff.isoformat(), "verdict": "SELECTION",
        "market": "Over/Under", "specifier": "total=1.5",
        "outcome": "Over 1.5", "odds": 1.40, "confidence": 72.0,
        "implied_prob": 68.0, "combined_score": 80, "lb_ev": 0.02,
        "odds_age_hours": 1.0,
        "data_score_published": 65, "gate_labels": [],
        "slip_eligible": True, "thin_data": False,
        "story_pick": {"family": "totals", "market": "Over/Under",
                       "outcome": "Over 1.5", "odds": 1.40,
                       "confidence": 72.0, "story": "GOALS"},
        "evaluated_families": {
            "totals": {"best_line": {
                "market": "Over/Under", "specifier": "total=1.5",
                "outcome": "Over 1.5", "odds": 1.40,
                "confidence": 72.0, "combined_score": 80,
                "implied_prob": 68.0}},
            "btts": {"best_line": {
                "market": "Both Teams To Score", "specifier": "",
                "outcome": "Yes", "odds": 1.85, "confidence": 58.0,
                "combined_score": 45, "implied_prob": 52.0}},
        },
    }


def build(checker=None, oracle_results=None):
    """Build through the live producer with Oracle results stubbed
    only where a test names them. The real imported run has its
    own test below, so the seam wiring is proven without paying
    the imported engine start cost in every case."""
    with tempfile.TemporaryDirectory() as tmp:
        with open(os.path.join(tmp, "verdicts.json"), "w") as fh:
            json.dump({"verdicts": [row()]}, fh)
        if oracle_results is None:
            return producer.build(tmp, checker=checker)
        with mock.patch.object(
                arbiter_producers.oracle_adapter, "run_oracle_many",
                return_value=oracle_results):
            return producer.build(tmp, checker=checker)


def oracle_no_pick():
    return [{
        "status": "no_bet", "chosen": None,
        "no_bet_reason": "insufficient stats: venue matches home 0",
        "reason": "insufficient stats: venue matches home 0",
        "story_scores": {}, "story_unscored": {}, "coverage": {},
        "stats_src": None, "fixture_class": "senior",
        "priced_market_keys": [], "missing_features": [],
        "warnings": [], "oracle_version": oracle_adapter.ORACLE_VERSION,
    }]


def oracle_pick():
    return [{
        "status": "pick",
        "chosen": {
            "book_as": {"market_name": "Both Teams To Score",
                        "specifier": "", "selection_desc": "Yes"},
            "odds": 1.85, "p_stats": 0.58, "ev": 0.07,
            "story": "BTTS", "story_strength": 0.8,
            "chosen_by": "imported story selection",
            "rationale": "Both sides score in this fixture.",
            "evidence_lines": [], "caveats": [],
        },
        "no_bet_reason": None, "story_scores": {"BTTS": 0.8},
        "story_unscored": {}, "coverage": {"stats": 1.0},
        "stats_src": "sidecar", "fixture_class": "senior",
        "priced_market_keys": [["Both Teams To Score", ""]],
        "missing_features": [], "warnings": [],
        "oracle_version": oracle_adapter.ORACLE_VERSION,
    }]


class OracleExactlyImported(unittest.TestCase):
    def test_live_producer_oracle_card_is_imported_not_copied(self):
        result, _rows, _selected = build(
            oracle_results=oracle_pick())
        fixture = result["fixtures"][0]
        oracle = fixture["oracle_card"]
        self.assertEqual(oracle["core"]["engine_version"],
                         oracle_adapter.ORACLE_VERSION)
        self.assertNotIn("copied", oracle["rationale"].lower())
        self.assertNotIn("copied_producer_not_oracle_import",
                         str(oracle["core"].get("tags")))
        self.assertEqual(oracle["leg"]["market_name"],
                         "Both Teams To Score")
        self.assertIn(fixture["final_pick"]["chosen_engine"],
                      ("goat", "oracle"))
        self.assertEqual(result["summary"]["chosen"], 1)
        self.assertEqual(result["summary"]["reject_both"], 0)

    def test_oracle_final_restamps_derived_claim_fields(self):
        # 23 Dec 2026 fresh board: Arbiter chose Oracle on 46
        # fixtures, but the applied rows kept GOAT c_hat, raw
        # probability and edge fields beside Oracle odds and
        # confidence. Release gate quarantined 45 of 46 Oracle
        # picks as edge inconsistent, clean coverage collapsed
        # to 16 unique fixtures, and the board withheld. The
        # joining layer must restamp every derived claim field
        # from the chosen leg. Oracle stays exactly imported
        # and Arbiter still chooses only.
        stale = row()
        stale.update({
            "c_hat": 72.0, "raw_prob": 72.0,
            "value_edge": 4.0, "raw_edge": 4.0,
            "ev_value": 0.8, "p_push_pct": 0.0,
            "p_win_pct": 72.0, "p_lose_pct": 28.0,
        })

        final = {
            "event_id": "sr:1", "market": "Both Teams To Score",
            "specifier": "", "outcome": "Yes", "odds": 1.85,
            "probability": 0.58, "lower_bound_ev": 0.07,
            "chosen_engine": "oracle", "agreement": False,
            "thin_data": False, "data_tier": "full",
            "market_family": "BTTS",
        }
        card = {
            "leg": {"market_name": "Both Teams To Score",
                    "specifier": "", "outcome": "Yes"},
            "decision": "pick", "no_bet_reason": None,
            "core": {
                "engine_version": oracle_adapter.ORACLE_VERSION,
                "raw_probability": 0.58,
                "fair_probability": 0.52,
                "ev_pct": 7.3,
                "audit": {"status": "SUPPORTED",
                          "method": "rederived_from_bucket_evidence"},
            },
        }
        result = {"fixtures": [{
            "event_id": "sr:1", "final_pick": final,
            "record": {"path": "factcheck", "reason": "judge",
                       "slip_eligible": True, "gate_failures": []},
            "goat_card": {"leg": None, "decision": "pick",
                          "core": {}},
            "oracle_card": card, "presentation": None,
        }]}
        rows = [stale]
        self.assertEqual(
            result["fixtures"][0]["final_pick"]["chosen_engine"],
            "oracle")
        applied = producer.apply_to_verdicts(result, rows)[0]
        self.assertEqual(applied["market"],
                         "Both Teams To Score")
        self.assertAlmostEqual(applied["confidence"], 58.0)
        self.assertAlmostEqual(applied["c_hat"], 58.0)
        self.assertAlmostEqual(applied["raw_prob"], 58.0)
        self.assertAlmostEqual(
            applied["value_edge"],
            applied["confidence"] - applied["implied_prob"],
            places=6)
        self.assertAlmostEqual(applied["raw_edge"],
                               applied["value_edge"], places=6)
        self.assertAlmostEqual(
            applied["ev_value"],
            (applied["c_hat"] * applied["odds"] - 100.0),
            places=6)
        import release_gates
        self.assertEqual(
            release_gates.quarantine_check(applied)["reasons"],
            [])

    def test_oracle_no_pick_travels_and_goat_stands(self):
        result, rows, _selected = build(
            oracle_results=oracle_no_pick())
        fixture = result["fixtures"][0]
        self.assertEqual(fixture["oracle_card"]["decision"], "no_bet")
        self.assertIn("insufficient stats",
                      fixture["oracle_card"]["no_bet_reason"])
        self.assertEqual(fixture["final_pick"]["chosen_engine"],
                         "goat")
        applied = producer.apply_to_verdicts(result, rows)
        self.assertIsNone(applied[0]["arbiter"]["oracle_pick"])
        self.assertEqual(
            applied[0]["arbiter"]["oracle_decision"], "no_bet")

    def test_real_imported_oracle_runs_through_live_producer(self):
        result, _rows, _selected = build()
        oracle = result["fixtures"][0]["oracle_card"]
        self.assertEqual(oracle["core"]["engine_version"],
                         oracle_adapter.ORACLE_VERSION)
        self.assertEqual(
            oracle["core"].get("oracle_imported_revision"), "40ddf8a")
        self.assertNotIn("copied producer",
                         oracle["rationale"].lower())
        self.assertEqual(oracle_adapter.verify_manifest(), [])


class JudgeInjection(unittest.TestCase):
    def test_injected_judge_decides_disagreement(self):
        calls = []

        def judge(packet, feedback=None, route=None):
            calls.append(route)
            return {"verdict": "A_stands", "killed_premises": [],
                    "unsupported_claims": [],
                    "checker_confidence": 0.9,
                    "reason": "Candidate A premises stand.",
                    "_meta": {"model": "Kimi K3.1 Pro", "cost": 0.0,
                              "provider": "kimi_token_pass",
                              "route": "kimi_judge"}}
        judge.judge_route = "kimi_judge"
        judge.judge_provider = "kimi_token_pass"
        judge.intended_judge_model = "Kimi K3.1 Pro"

        result, _rows, _selected = build(
            checker=judge, oracle_results=oracle_pick())
        record = result["fixtures"][0]["record"]
        self.assertTrue(calls)
        self.assertEqual(calls[0]["judge_route"], "kimi_judge")
        self.assertEqual(record["judge_route"], "kimi_judge")
        self.assertTrue(record["model_fact_check_ran"])
        self.assertEqual(result["summary"]["model_fact_checks_ran"], 1)
        self.assertEqual(result["summary"]["deterministic_fallbacks"], 0)
        self.assertEqual(result["summary"]["factcheck_failed"], 0)

    def test_no_judge_names_honest_deterministic_fallback(self):
        result, rows, _selected = build(
            oracle_results=oracle_pick())
        record = result["fixtures"][0]["record"]
        self.assertEqual(record["judge_route"],
                         "deterministic_fallback")
        self.assertEqual(record["judge_model"],
                         arbiter_core.DETERMINISTIC_CHECKER_MODEL)
        self.assertEqual(record["judge_fallback_cause"],
                         "no_judge_checker_injected")
        self.assertFalse(record["model_fact_check_ran"])
        self.assertIn("No model fact check ran",
                      record["model_fact_check_note"])
        summary = result["summary"]
        self.assertEqual(summary["model_fact_checks_ran"], 0)
        self.assertEqual(summary["deterministic_fallbacks"], 1)
        # The approved fallback decided, so it is not a failed
        # fact check and must not withhold booking on its own.
        self.assertEqual(summary["factcheck_failed"], 0)
        self.assertEqual(summary["factcheck_ran"],
                         summary["factcheck_needed"])
        text = result["fixtures"][0]["presentation"]["paragraph"]
        self.assertIn("deterministic", text.lower())
        self.assertIn("no model fact check", text.lower())
        applied = producer.apply_to_verdicts(result, rows)
        stamp = applied[0]["arbiter"]
        self.assertEqual(stamp["judge_route"],
                         "deterministic_fallback")
        self.assertEqual(stamp["judge_model"],
                         arbiter_core.DETERMINISTIC_CHECKER_MODEL)
        self.assertFalse(stamp["model_fact_check_ran"])
        self.assertEqual(stamp["decision_cohort"],
                         "deterministic_fallback_degraded")
        self.assertTrue(stamp["judge_degraded"])
        self.assertEqual(stamp["judge_error_kind"],
                         "no_judge_checker_injected")
        self.assertEqual(result["scored_rows"][0]["decision_cohort"],
                         "deterministic_fallback_degraded")


class ProductionJudgeInjection(unittest.TestCase):
    def test_entrypoint_injects_judge_checker(self):
        import inspect
        source = inspect.getsource(producer.main)
        parser_source = inspect.getsource(producer._build_parser)
        self.assertIn("default_judge_checker(", source)
        self.assertIn("--judge-gemini-connector", parser_source)
        self.assertIn("checker=", source)
        self.assertIn('"judge_present_class_census":', source)
        self.assertIn(
            'result["summary"].get(\n'
            '                              "judge_present_class_census")',
            source)

    def test_default_judge_unavailable_until_live_wiring(self):
        checker = arbiter_judge.default_judge_checker()
        with self.assertRaises(arbiter_judge.JudgeUnavailable):
            checker({"packet_hash": "x"}, route={"judge_route": "kimi_judge"})

    def test_mock_transport_judge_decides_through_producer(self):
        reply = json.dumps({
            "verdict": "A_stands", "killed_premises": [],
            "unsupported_claims": [], "checker_confidence": 0.9,
            "reason": "Candidate A premises stand."})
        checker = arbiter_judge.make_judge_checker(
            transport=trinity_router.MockTransport(reply=reply))
        result, _rows, _selected = build(
            checker=checker, oracle_results=oracle_pick())
        self.assertEqual(result["summary"]["model_fact_checks_ran"], 1)
        self.assertTrue(result["judge_contract"]["checker_injected"])
        self.assertEqual(result["judge_contract"]["checker_route"],
                         "kimi_judge")
        self.assertEqual(
            result["summary"]["judge_census"]["decision_cohorts"]
            ["judge"], 1)
        present = result["summary"]["judge_present_class_census"]
        self.assertEqual(
            present["schema"],
            "arbiter-judge-present-class-census-v2")
        self.assertEqual(present["records"], 1)
        self.assertEqual(present["unknown"], 0)
        self.assertEqual(
            result["judge_contract"]["judge_present_class_census"],
            present)
        self.assertEqual(result["scored_rows"][0]["decision_cohort"],
                         "judge")
        self.assertIn("calibration_fields", result["scored_rows"][0])
        applied = producer.apply_to_verdicts(result, _rows)
        stamp = applied[0]["arbiter"]
        self.assertEqual(stamp["decision_cohort"], "judge")
        self.assertFalse(stamp["judge_degraded"])
        self.assertTrue(stamp["judge_triggers"])

    def test_dark_route_named_in_producer_judge_contract(self):
        # Lane 308 Medium 1. Naming only: the checker is a fake
        # that refuses as unconfigured, so no dark route is
        # enabled or connected by this test.
        for route, model in (
                ("claude_connector", "claude-sonnet-4-5"),
                ("vercel_gateway", "moonshotai/kimi-k2-thinking")):
            def checker(packet, feedback=None, route=None):
                raise arbiter_judge.JudgeUnavailable(
                    "credential_route_not_configured")

            checker.judge_route = route
            checker.judge_provider = route
            checker.intended_judge_model = model
            result, _rows, _selected = build(
                checker=checker, oracle_results=oracle_pick())
            contract = result["judge_contract"]
            self.assertEqual(contract["checker_route"], route, route)
            self.assertEqual(
                contract["checker_provider"], route, route)


if __name__ == "__main__":
    unittest.main()
