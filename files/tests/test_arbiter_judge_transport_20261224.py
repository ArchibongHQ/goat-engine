"""Judge transport, degraded fallback and census regression tests."""
import json
import os
import sys
import unittest
import urllib.error

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import arbiter_card
import arbiter_core as arb
import arbiter_judge
import build_report

NOW = 1_000_000
KICK = NOW + 7200
LEG_A = {"market": "Over/Under", "specifier": "total=2.5",
         "outcome": "Over"}
LEG_B = {"market": "1X2", "specifier": "", "outcome": "Home"}


def bucket():
    return {"event_id": "sr:1", "home": "Home FC", "away": "Away FC",
            "kickoff_ts": KICK, "bucket_hash": "hash1",
            "legs": [LEG_A, LEG_B], "evidence_ids": ["ev1", "ev2"]}


def card(engine="goat", leg=None, **over):
    leg = leg or LEG_A
    row = {"engine": engine, "engine_version": "1", "event_id": "sr:1",
           "home": "Home FC", "away": "Away FC", "kickoff_ts": KICK,
           "bucket_hash": "hash1", "verdict": "pick", "leg": leg,
           "odds": 1.9, "odds_age_s": 60, "raw_probability": 0.62,
           "interim_probability": 0.60, "fair_probability": 0.58,
           "story_code": "goals", "story_alignment": 0.9,
           "coherence": 0.9, "honesty_prior": 0.9, "pick_stable": True,
           "coverage": {"form": "fresh", "venue": "fresh",
                        "lineups": "proxy"},
           "evidence_ids": ["ev1"],
           "audit": {"status": "SUPPORTED", "leg": leg, "ts": NOW - 60}}
    row.update(over)
    return row


def split():
    other = card("oracle", leg=LEG_B, story_code="home_win")
    other["audit"] = {"status": "SUPPORTED", "leg": LEG_B, "ts": NOW}
    return card(), other


def verdict(label="A_stands"):
    return {"verdict": label, "killed_premises": [],
            "unsupported_claims": [], "checker_confidence": 0.85,
            "reason": "Candidate premises stand on packet evidence."}


def judge_group(**over):
    group = {
        "decision_cohort": "judge", "judge_route": "gemini_testing",
        "judge_route_attempted": "gemini_testing",
        "judge_provider": "gemini_testing",
        "judge_model": "gemini-3.5-flash", "judge_degraded": False,
        "judge_error_kind": None, "judge_fallback_cause": None,
        "judge_triggers": ["disagreement"],
        "model_fact_check_ran": True, "judge_model_attempted": True,
        "judge_model_response_received": True,
        "judge_model_decided": True}
    group.update(over)
    return group


def fallback_group(**over):
    group = {
        "decision_cohort": "deterministic_fallback_degraded",
        "judge_route": "deterministic_fallback",
        "judge_route_attempted": "gemini_testing",
        "judge_provider": "gemini_testing",
        "judge_model": "deterministic-evidence-checker-v1",
        "judge_degraded": True, "judge_error_kind": "timeout",
        "judge_fallback_cause": "timeout",
        "judge_triggers": ["disagreement"],
        "model_fact_check_ran": False,
        "judge_model_attempted": True,
        "judge_model_response_received": False,
        "judge_model_decided": False}
    group.update(over)
    return group


def no_trigger_group(**over):
    group = {
        "decision_cohort": "no_trigger",
        "judge_route": "deterministic_fast_path",
        "judge_route_attempted": None, "judge_provider": None,
        "judge_model": "deterministic-evidence-checker-v1",
        "judge_degraded": False, "judge_error_kind": None,
        "judge_fallback_cause": None, "judge_triggers": [],
        "model_fact_check_ran": False,
        "judge_model_attempted": False,
        "judge_model_response_received": False,
        "judge_model_decided": False}
    group.update(over)
    return group


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, _size=-1):
        return json.dumps(self.payload).encode()


class GeminiTransportTests(unittest.TestCase):
    def test_request_schema_projection_and_response_usage(self):
        seen = {}

        def opener(request, timeout):
            seen["url"] = request.full_url
            seen["timeout"] = timeout
            seen["body"] = json.loads(request.data.decode())
            return FakeResponse({
                "modelVersion": "gemini-3.5-flash-001",
                "usageMetadata": {"promptTokenCount": 321,
                                  "candidatesTokenCount": 45},
                "candidates": [{"content": {"parts": [
                    {"text": json.dumps(verdict())}]}}]})

        def credential(request):
            seen["credential_applied"] = True
            request.add_header("X-Test-Credential", "surrogate-only")

        transport = arbiter_judge.GeminiTestingTransport(
            model="gemini-3.5-flash", credential_applier=credential,
            opener=opener, timeout_s=7)
        packet, _order = arb.build_factcheck_packet(
            bucket(), *split(), "seed", arb.DEFAULT_CONFIG)
        packet["candidates"]["A"]["api_key"] = "must-not-send"
        packet["offered_legs"] = packet["offered_legs"] * 500
        checker = arbiter_judge.make_judge_checker(sender=transport)
        output = checker(packet, route={
            "judge_route": "gemini_testing",
            "triggers": ["disagreement", "low_margin"]})
        self.assertEqual(output["verdict"], "A_stands")
        self.assertEqual(output["_meta"]["provider"], "gemini_testing")
        self.assertEqual(output["_meta"]["model"],
                         "gemini-3.5-flash-001")
        self.assertEqual(output["_meta"]["tokens_in"], 321)
        self.assertEqual(output["_meta"]["tokens_out"], 45)
        self.assertTrue(seen["credential_applied"])
        self.assertEqual(seen["timeout"], 7)
        prompt = seen["body"]["contents"][0]["parts"][0]["text"]
        self.assertNotIn("must-not-send", prompt)
        request = json.loads(prompt.split("\n", 1)[1])
        self.assertEqual(request["schema"],
                         "arbiter-judge-request-v1")
        self.assertEqual(request["response_schema"]["verdict"],
                         "A_stands|B_stands|abstain")
        self.assertNotIn("offered_legs", request["packet"])
        self.assertTrue(request["packet"]["candidate_offered"]["A"])
        self.assertLess(len(prompt), 30000)

    def test_http_and_network_error_taxonomy(self):
        cases = ((401, "authentication_failed"),
                 (403, "authentication_failed"),
                 (429, "rate_limited"),
                 (500, "provider_unavailable"),
                 (400, "provider_rejected_request"))
        for status, kind in cases:
            def opener(request, timeout, status=status):
                raise urllib.error.HTTPError(
                    request.full_url, status, "provider error", {},
                    None)
            transport = arbiter_judge.GeminiTestingTransport(
                credential_applier=lambda request: None, opener=opener)
            with self.assertRaises(arbiter_judge.JudgeUnavailable) as caught:
                transport({"schema": "arbiter-judge-request-v1"})
            self.assertEqual(caught.exception.kind, kind)
        for error, kind in ((TimeoutError("slow"), "timeout"),
                            (OSError("down"), "network_unavailable")):
            def opener(request, timeout, error=error):
                raise error
            transport = arbiter_judge.GeminiTestingTransport(
                credential_applier=lambda request: None, opener=opener)
            with self.assertRaises(arbiter_judge.JudgeUnavailable) as caught:
                transport({"schema": "arbiter-judge-request-v1"})
            self.assertEqual(caught.exception.kind, kind)

    def test_malformed_provider_reply_is_named(self):
        transport = arbiter_judge.GeminiTestingTransport(
            credential_applier=lambda request: None,
            opener=lambda request, timeout: FakeResponse(
                {"candidates": [{"content": {"parts": [
                    {"text": "not json"}]}}]}))
        checker = arbiter_judge.make_judge_checker(sender=transport)
        packet, _order = arb.build_factcheck_packet(
            bucket(), *split(), "seed", arb.DEFAULT_CONFIG)
        with self.assertRaises(arbiter_judge.JudgeUnavailable) as caught:
            checker(packet, route={"triggers": ["disagreement"]})
        self.assertEqual(caught.exception.kind, "malformed_response")


class RetryAndCircuitTests(unittest.TestCase):
    def test_retryable_failure_retries_once_and_records_attempts(self):
        calls = []

        def sender(request):
            calls.append(request)
            if len(calls) == 1:
                raise arbiter_judge.JudgeUnavailable(
                    "provider_unavailable", retryable=True)
            return {"text": json.dumps(verdict()), "model": "test-model",
                    "provider": "fake"}

        checker = arbiter_judge.make_judge_checker(
            sender=sender, sleep=lambda _seconds: None)
        packet, _order = arb.build_factcheck_packet(
            bucket(), *split(), "seed", arb.DEFAULT_CONFIG)
        output = checker(packet, route={"triggers": ["disagreement"]})
        self.assertEqual(len(calls), 2)
        self.assertEqual(output["_meta"]["transport_attempts"], 2)
        self.assertIn("latency_ms", output["_meta"])

    def test_authentication_failure_does_not_retry(self):
        calls = []

        def sender(request):
            calls.append(request)
            raise arbiter_judge.JudgeUnavailable(
                "authentication_failed", retryable=False)

        checker = arbiter_judge.make_judge_checker(
            sender=sender, sleep=lambda _seconds: None)
        packet, _order = arb.build_factcheck_packet(
            bucket(), *split(), "seed", arb.DEFAULT_CONFIG)
        with self.assertRaises(arbiter_judge.JudgeUnavailable):
            checker(packet, route={"triggers": ["disagreement"]})
        self.assertEqual(len(calls), 1)

    def test_circuit_opens_then_half_open_trial_can_close_it(self):
        now = [100.0]
        calls = []

        def sender(request):
            calls.append(request)
            if len(calls) <= 2:
                raise arbiter_judge.JudgeUnavailable(
                    "provider_unavailable", retryable=False)
            return {"text": json.dumps(verdict()), "model": "test-model",
                    "provider": "fake"}

        checker = arbiter_judge.make_judge_checker(
            sender=sender, max_transport_attempts=1,
            circuit_failure_threshold=2, circuit_cooldown_s=30,
            clock=lambda: now[0], sleep=lambda _seconds: None)
        packet, _order = arb.build_factcheck_packet(
            bucket(), *split(), "seed", arb.DEFAULT_CONFIG)
        for _ in range(2):
            with self.assertRaises(arbiter_judge.JudgeUnavailable):
                checker(packet, route={"triggers": ["disagreement"]})
        with self.assertRaises(arbiter_judge.JudgeUnavailable) as caught:
            checker(packet, route={"triggers": ["disagreement"]})
        self.assertEqual(caught.exception.kind, "circuit_open")
        self.assertEqual(len(calls), 2)
        now[0] += 31
        output = checker(packet, route={"triggers": ["disagreement"]})
        self.assertEqual(output["verdict"], "A_stands")
        self.assertEqual(len(calls), 3)

    def test_default_route_gates_are_exact_and_never_deepseek(self):
        checker = arbiter_judge.default_judge_checker(environ={
            "GOAT_JUDGE_ROUTE": "gemini_testing"})
        packet, _order = arb.build_factcheck_packet(
            bucket(), *split(), "seed", arb.DEFAULT_CONFIG)
        with self.assertRaises(arbiter_judge.JudgeUnavailable) as caught:
            checker(packet, route={"triggers": ["disagreement"]})
        self.assertEqual(caught.exception.kind,
                         "credential_route_not_configured")
        checker = arbiter_judge.default_judge_checker(environ={
            "GOAT_JUDGE_ROUTE": "kimi_token_pass"})
        with self.assertRaises(arbiter_judge.JudgeUnavailable) as caught:
            checker(packet, route={"triggers": ["disagreement"]})
        self.assertEqual(caught.exception.kind,
                         "token_pass_not_purchased")
        self.assertNotIn("deepseek", checker.judge_route)


class CoreCensusTests(unittest.TestCase):
    def run_board(self, checker):
        a, b = split()
        c, d = card(), card("oracle")
        return arb.arbitrate_board([
            {"bucket": bucket(), "a": a, "b": b, "now_ts": NOW,
             "booking_ts": NOW, "seed": "split"},
            {"bucket": bucket(), "a": c, "b": d, "now_ts": NOW,
             "booking_ts": NOW, "seed": "agreement"},
        ], checker=checker,
            config=dict(arb.DEFAULT_CONFIG, agreement_audit_rate=0.0))

    def test_judge_decision_census_and_override(self):
        def checker(packet, feedback=None, route=None):
            # Packet order is deterministic for this seed. Choose the
            # Oracle candidate by its exact leg, whichever label it has.
            label = next(
                key for key, candidate in packet["candidates"].items()
                if candidate["leg"] == LEG_B)
            output = verdict(label + "_stands")
            output["_meta"] = {
                "model": "gemini-3.5-flash-001",
                "provider": "gemini_testing", "route": "gemini_testing",
                "latency_ms": 123.0, "transport_attempts": 1,
                "tokens_in": 10, "tokens_out": 5, "cost": 0.0}
            return output

        board = self.run_board(checker)
        record, agreement = board["records"]
        self.assertEqual(record["decision_cohort"], "judge")
        self.assertEqual(record["judge_provider"], "gemini_testing")
        self.assertEqual(record["judge_latency_ms"], 123.0)
        self.assertFalse(record["judge_degraded"])
        self.assertEqual(agreement["decision_cohort"], "no_trigger")
        census = board["judge_census"]
        self.assertEqual(census["triggered"], 1)
        self.assertEqual(census["no_trigger"], 1)
        self.assertEqual(census["trigger_counts"]["disagreement"], 1)
        self.assertEqual(census["judge_decided"], 1)
        self.assertEqual(census["fallback_degraded"], 0)
        self.assertEqual(census["agreement_rate"], 0.5)
        self.assertIn("override_rate", census)
        self.assertEqual(census["latency_ms"]["mean"], 123.0)

    def test_timeout_fallback_is_degraded_never_judge_approval(self):
        def checker(packet, feedback=None, route=None):
            raise arbiter_judge.JudgeUnavailable(
                "timeout", retryable=True)

        board = self.run_board(checker)
        record = board["records"][0]
        self.assertEqual(record["decision_cohort"],
                         "deterministic_fallback_degraded")
        self.assertTrue(record["judge_degraded"])
        self.assertEqual(record["judge_error_kind"], "timeout")
        self.assertEqual(record["judge_fallback_cause"], "timeout")
        self.assertIn("degraded", record["model_fact_check_note"])
        self.assertIn("not judge approval",
                      record["model_fact_check_note"])
        census = board["judge_census"]
        self.assertEqual(census["fallback_rate"], 1.0)
        self.assertEqual(census["error_counts"], {"timeout": 1})

    def test_malformed_reply_gets_one_schema_retry(self):
        calls = []

        def checker(packet, feedback=None, route=None):
            calls.append(feedback)
            if len(calls) == 1:
                raise arbiter_judge.JudgeUnavailable(
                    "malformed_response", retryable=False)
            output = verdict()
            output["_meta"] = {"model": "test", "provider": "fake",
                               "latency_ms": 5}
            return output

        board = self.run_board(checker)
        self.assertEqual(len(calls), 2)
        self.assertIn("malformed_response", calls[1])
        self.assertEqual(board["records"][0]["decision_cohort"], "judge")
        self.assertEqual(
            board["records"][0]["factcheck"]["attempts"], 2)

    def test_conflict_and_stale_odds_trigger_but_clear_agreement_does_not(self):
        calls = []

        def checker(packet, feedback=None, route=None):
            calls.append(route)
            output = verdict()
            output["_meta"] = {"model": "test", "provider": "fake"}
            return output

        stale_a, stale_b = card(odds_age_s=999999), card("oracle")
        record = arb.arbitrate(
            bucket(), stale_a, stale_b, NOW, NOW, checker,
            config=dict(arb.DEFAULT_CONFIG, agreement_audit_rate=0.0),
            seed="stale")
        self.assertIn("conflicting_or_unverifiable_evidence",
                      record["judge_triggers"])
        self.assertEqual(len(calls), 1)
        clear = arb.arbitrate(
            bucket(), card(), card("oracle"), NOW, NOW, checker,
            config=dict(arb.DEFAULT_CONFIG, agreement_audit_rate=0.0),
            seed="clear")
        self.assertEqual(clear["judge_triggers"], [])
        self.assertEqual(len(calls), 1)

    def test_strict_response_schema_rejects_bool_and_bad_lists(self):
        packet, _order = arb.build_factcheck_packet(
            bucket(), *split(), "seed", arb.DEFAULT_CONFIG)
        bad = verdict()
        bad["checker_confidence"] = True
        bad["unsupported_claims"] = "not a list"
        bad["killed_premises"] = [{"candidate": "A", "claim": 3,
                                   "evidence_id": "ev1",
                                   "taxonomy": "agreement"}]
        errors = arb.validate_checker_output(bad, packet)
        self.assertIn("bad_checker_confidence", errors)
        self.assertIn("bad_unsupported_claims", errors)
        self.assertIn("bad_kill_claim", errors)


class ScoringAndReportTests(unittest.TestCase):
    def test_score_day_splits_judge_fallback_and_no_trigger(self):
        rows = []
        for group, result in (
                (judge_group(), "win"),
                (fallback_group(), "loss"),
                (no_trigger_group(), "win")):
            rows.append(dict(
                group,
                event_id=group["decision_cohort"],
                taxonomy="disagreement",
                market_family="totals", cost=0,
                goat={"probability": 0.6, "odds": 1.9,
                      "closing_odds": 1.8, "result": result},
                oracle=None,
                arbiter={"probability": 0.6, "odds": 1.9,
                         "closing_odds": 1.8, "result": result},
                fair=None))
        scored = arbiter_card.score_day(rows)
        slices = scored["slices"]["decision_cohort"]
        self.assertEqual(slices["judge"]["arbiter"]["hit_rate"], 1.0)
        self.assertEqual(
            slices["deterministic_fallback_degraded"]["arbiter"]
            ["hit_rate"], 0.0)
        self.assertIsNotNone(slices["judge"]["arbiter"]["clv"])
        self.assertIsNotNone(
            slices["judge"]["arbiter"]["calibration_gap"])

    def test_report_names_degraded_fallback_and_rates(self):
        verdicts = [{"arbiter": fallback_group(
            judge_triggers=["disagreement", "low_margin"],
            judge_latency_ms=250.0,
            judge_overrode_deterministic=None)},
            {"arbiter": judge_group(
                judge_latency_ms=100.0,
                judge_overrode_deterministic=True,
                agreement=False)}]
        line = build_report.arbiter_disclosure_line(verdicts, [])
        self.assertIn("degraded deterministic fallback", line)
        self.assertIn("not judge approval", line)
        self.assertIn("fallback rate 50.0%", line)
        self.assertIn("override rate 100.0%", line)
        self.assertIn("timeout 1", line)


if __name__ == "__main__":
    unittest.main()


class ParallelBoardTests(unittest.TestCase):
    def test_parallel_judge_calls_preserve_fixture_order(self):
        import threading
        import time
        lock = threading.Lock()
        active = [0]
        peak = [0]

        def checker(packet, feedback=None, route=None):
            with lock:
                active[0] += 1
                peak[0] = max(peak[0], active[0])
            time.sleep(0.5)
            with lock:
                active[0] -= 1
            output = verdict()
            output["_meta"] = {"model": "test", "provider": "fake",
                               "latency_ms": 500}
            return output

        fixtures = []
        for index in range(4):
            a, b = split()
            row_bucket = bucket()
            row_bucket["event_id"] = "sr:%d" % index
            a["event_id"] = b["event_id"] = row_bucket["event_id"]
            fixtures.append({
                "bucket": row_bucket, "a": a, "b": b,
                "now_ts": NOW, "booking_ts": NOW,
                "seed": "parallel-%d" % index})
        board = arb.arbitrate_board(
            fixtures, checker=checker,
            config=dict(arb.DEFAULT_CONFIG, judge_parallelism=4))
        self.assertEqual(
            [record["event_id"] for record in board["records"]],
            ["sr:0", "sr:1", "sr:2", "sr:3"])
        self.assertGreater(peak[0], 1)


class ReviewRegressionTests(unittest.TestCase):
    def test_packet_blinds_engine_names_in_candidate_text(self):
        a, b = split()
        a["rationale"] = "GOAT says the goals story stands."
        a["probability_source"] = "goat_model"
        b["rationale"] = "Oracle says the home story stands."
        b["probability_source"] = "oracle_stats"
        packet, _order = arb.build_factcheck_packet(
            bucket(), a, b, "seed", arb.DEFAULT_CONFIG)
        request = arbiter_judge.judge_request(
            packet, route={"triggers": ["disagreement"]},
            provider="gemini_testing", intended_model="gemini-3.5-flash")
        text = json.dumps(request["packet"]["candidates"]).lower()
        self.assertNotIn("goat", text)
        self.assertNotIn("oracle", text)

    def test_common_hard_fault_triggers_on_clear_agreement(self):
        a = card()
        b = card("oracle")
        a["common_evidence"] = {
            "hard_faults": [{"code": "contradicted_premise"}],
            "premises": [{"status": "contradicted"}],
            "labels": []}
        calls = []

        def checker(packet, feedback=None, route=None):
            calls.append(packet["event_id"])
            output = verdict()
            output["_meta"] = {"model": "test", "provider": "fake",
                               "latency_ms": 1}
            return output

        record = arb.arbitrate(
            bucket(), a, b, NOW, NOW, checker=checker, seed="common")
        self.assertIn("conflicting_or_unverifiable_evidence",
                      record["judge_triggers"])
        self.assertEqual(len(calls), 1)
        self.assertTrue(record["agreement_case"])

    def test_margin_boundary_and_audit_sample_rate(self):
        a, b = split()
        fails = {"a": [], "b": []}
        scores = {"a": {"missing": []}, "b": {"missing": []}}
        at = arb.judge_triggers(a, b, fails, scores, 10.0)
        above = arb.judge_triggers(a, b, fails, scores, 10.01)
        self.assertIn("low_margin", at)
        self.assertNotIn("low_margin", above)
        due = sum(1 for index in range(10000)
                  if arb._sampled("audit-%d" % index, 0.10))
        self.assertGreater(due, 850)
        self.assertLess(due, 1150)

    def test_no_bet_transport_and_banned_judge_choice(self):
        a = card()
        b = card("oracle", verdict="no_bet", leg=None, odds=None,
                 interim_probability=None,
                 no_bet_reason="thin data")
        calls = []

        def sender(request):
            calls.append(request)
            labels = request["packet"]["candidates"]
            pick = [label for label in ("A", "B")
                    if labels[label]["verdict"] == "pick"][0]
            return {"text": json.dumps(verdict(pick + "_stands")),
                    "model": "test", "provider": "fake",
                    "route": "fake"}

        checker = arbiter_judge.make_judge_checker(sender=sender)
        record = arb.arbitrate(
            bucket(), a, b, NOW, NOW, checker=checker, seed="no-bet")
        self.assertIn("no_bet_vs_pick", record["judge_triggers"])
        self.assertEqual(record["decision_cohort"], "judge")
        self.assertEqual(record["chosen_engine"], "goat")
        self.assertEqual(len(calls), 1)

        banned = {"market": "Over/Under", "specifier": "total=2.5",
                  "outcome": "Under"}
        a2 = card(leg=banned)
        a2["audit"] = {"status": "SUPPORTED", "leg": banned, "ts": NOW}
        b2 = card("oracle")
        row_bucket = bucket()
        row_bucket["legs"] = [banned, LEG_A]

        def banned_checker(packet, feedback=None, route=None):
            labels = packet["candidates"]
            label = [name for name in ("A", "B")
                     if labels[name]["leg"]["outcome"] == "Under"][0]
            output = verdict(label + "_stands")
            output["_meta"] = {"model": "test", "provider": "fake",
                               "latency_ms": 1}
            return output

        record = arb.arbitrate(
            row_bucket, a2, b2, NOW, NOW,
            checker=banned_checker, seed="banned")
        self.assertEqual(record["chosen_engine"], "oracle")
        self.assertEqual(record["decision_cohort"],
                         "deterministic_fallback_degraded")
        self.assertEqual(record["judge_error_kind"],
                         "judge_verdict_unusable")
        self.assertTrue(record["judge_model_response_received"])
        self.assertFalse(record["judge_model_decided"])

    def test_abstain_and_invalid_record_model_response(self):
        for output, kind in (
                (dict(verdict(), verdict="abstain"), "abstain_twice"),
                ({"verdict": "maybe"}, "invalid_twice")):
            a, b = split()

            def checker(packet, feedback=None, route=None,
                        output=output):
                row = dict(output)
                row["_meta"] = {"model": "test", "provider": "fake",
                                "latency_ms": 1}
                return row

            record = arb.arbitrate(
                bucket(), a, b, NOW, NOW, checker=checker, seed=kind)
            self.assertEqual(record["judge_error_kind"], kind)
            self.assertTrue(record["model_fact_check_ran"])
            self.assertTrue(record["judge_model_attempted"])
            self.assertTrue(record["judge_model_response_received"])
            self.assertFalse(record["judge_model_decided"])
            self.assertIn("ran but did not decide",
                          record["model_fact_check_note"])

    def test_odds_anomaly_and_malformed_board_fixture(self):
        a, b = split()
        a["odds_anomaly"] = True
        triggers = arb.judge_triggers(
            a, b, {"a": [], "b": []},
            {"a": {"missing": []}, "b": {"missing": []}}, 50.0)
        self.assertIn("odds_anomaly", triggers)
        board = arb.arbitrate_board([
            {"bucket": bucket(), "a": card(), "b": card("oracle"),
             "now_ts": NOW, "booking_ts": NOW, "seed": "good"},
            {"bucket": {"event_id": "sr:bad"}, "a": None, "b": None,
             "now_ts": NOW, "booking_ts": NOW, "seed": "bad"},
        ], checker=None)
        self.assertEqual(len(board["records"]), 2)
        self.assertEqual(board["records"][1]["decision_cohort"],
                         "producer_fault")
        self.assertEqual(board["judge_census"]["producer_faults"], 1)

    def test_caller_forwarding_and_settlement_cohorts(self):
        import arbiter_producer
        import merge_early
        import nightly_settlement
        import regenerate_board
        environ = {
            "GOAT_JUDGE_ROUTE": "gemini_testing",
            "GOAT_JUDGE_GEMINI_CONNECTOR": "registered-name",
            "GOAT_JUDGE_GEMINI_THINKING_LEVEL": "LOW",
            "GOAT_JUDGE_CLAUDE_CONNECTOR": "claude-name",
            "GOAT_JUDGE_CLAUDE_MODEL": "claude-model",
            "GOAT_JUDGE_GATEWAY_CONNECTOR": "gateway-name",
            "GOAT_JUDGE_GATEWAY_MODEL": "vendor/model",
            "GOAT_JUDGE_TIMEOUT_S": "75",
        }
        for helper in (merge_early._judge_cli_args_from_env,
                       regenerate_board._judge_cli_args_from_env):
            args = helper(environ)
            self.assertIn(
                "--judge-gemini-connector=registered-name", args)
            self.assertIn(
                "--judge-gemini-thinking-level=LOW", args)
            self.assertIn(
                "--judge-claude-connector=claude-name", args)
            self.assertIn("--judge-claude-model=claude-model", args)
            self.assertIn(
                "--judge-gateway-connector=gateway-name", args)
            self.assertIn(
                "--judge-gateway-model=vendor/model", args)
            parsed = arbiter_producer._build_parser().parse_args(
                ["--run-dir", "/tmp/run"] + args)
            self.assertEqual(parsed.judge_claude_connector,
                             "claude-name")
            self.assertEqual(parsed.judge_gateway_model,
                             "vendor/model")
        fixtures = []
        for group, grade, claim, taken, closing in (
                (judge_group(), "W", 0.60, 2.0, 1.8),
                (fallback_group(), "L", 0.55, 1.9, 2.0),
                (no_trigger_group(), "W", 0.70, 1.6, 1.5)):
            fixtures.append({"candidates": [dict(
                group, candidate="selected_market", grade=grade,
                odds_taken=taken, closing_odds=closing,
                model={"p_cal": claim})]})
        metrics = nightly_settlement.decision_cohort_metrics(fixtures)
        self.assertEqual(set(metrics), {
            "judge", "deterministic_fallback_degraded", "no_trigger"})
        self.assertEqual(metrics["judge"]["hit_rate"], 1.0)
        self.assertAlmostEqual(
            metrics["judge"]["closing_line_value"], 2.0 / 1.8 - 1,
            places=5)
        self.assertEqual(
            metrics["deterministic_fallback_degraded"]["hit_rate"], 0.0)
        self.assertEqual(
            metrics["no_trigger"]["closing_odds_coverage"], 1.0)


class SecondReviewRegressionTests(unittest.TestCase):
    def test_whole_request_blind_and_alias_citation_accepted(self):
        a, b = split()
        a["evidence_ids"] = ["sr:1:goat_stats"]
        a["coverage"] = {"goat_stats": "fresh"}
        b["evidence_ids"] = ["sr:1:oracle_stats"]
        b["coverage"] = {"oracle_stats": "fresh"}
        b["common_evidence"] = {
            "hard_faults": [{
                "code": "contradicted_premise",
                "evidence_id": "sr:1:oracle_stats",
                "claim": "Oracle premise fails."}],
            "premises": [{
                "status": "contradicted",
                "evidence_id": "sr:1:oracle_stats",
                "detail": "Oracle detail."}],
            "labels": []}
        row_bucket = bucket()
        row_bucket["evidence_ids"] = [
            "sr:1:goat_stats", "sr:1:oracle_stats"]
        packet, _order = arb.build_factcheck_packet(
            row_bucket, a, b, "seed", arb.DEFAULT_CONFIG)
        seen = {}

        def sender(request):
            seen["request"] = request
            labels = request["packet"]["candidates"]
            label = [name for name in ("A", "B")
                     if "oracle_stats" in json.dumps(labels[name])
                     or any("contradicted" in json.dumps(value)
                            for value in labels[name].values())]
            # Choose the candidate without the hard fault and cite
            # the aliased hard fault evidence identifier.
            fault_label = None
            cited = None
            for name in ("A", "B"):
                common = labels[name].get("common_evidence") or {}
                if common.get("hard_faults"):
                    fault_label = name
                    cited = common["hard_faults"][0]["evidence_id"]
            winner = "B" if fault_label == "A" else "A"
            output = verdict(winner + "_stands")
            output["killed_premises"] = [{
                "candidate": fault_label,
                "claim": "The contradicted premise does not stand.",
                "evidence_id": cited,
                "taxonomy": "contradicted_premise"}]
            return {"text": json.dumps(output), "model": "test",
                    "provider": "fake", "route": "fake"}

        checker = arbiter_judge.make_judge_checker(sender=sender)
        record = arb.arbitrate(
            row_bucket, a, b, NOW, NOW, checker=checker, seed="alias")
        text = json.dumps(seen["request"]).lower()
        self.assertNotIn("goat", text)
        self.assertNotIn("oracle", text)
        self.assertEqual(record["decision_cohort"], "judge")
        self.assertEqual(
            record["judge_attempt_log"]["killed_premises"][0]
            ["evidence_id"], "sr:1:oracle_stats")

    def test_caller_values_reach_named_fallback_not_argparse_exit(self):
        import arbiter_producer
        import merge_early
        import regenerate_board
        cases = (
            ({"GOAT_JUDGE_ROUTE": "gemini_testing",
              "GOAT_JUDGE_GEMINI_CONNECTOR": "registered-name",
              "GOAT_JUDGE_GEMINI_THINKING_LEVEL": "minimal",
              "GOAT_JUDGE_TIMEOUT_S": "75"}, None),
            ({"GOAT_JUDGE_ROUTE": "sideways"}, "judge_route_misconfigured"),
            ({"GOAT_JUDGE_ROUTE": "gemini_testing",
              "GOAT_JUDGE_GEMINI_CONNECTOR": "registered-name",
              "GOAT_JUDGE_TIMEOUT_S": "not-a-number"},
             "judge_route_misconfigured"),
            ({"GOAT_JUDGE_ROUTE": "gemini_testing",
              "GOAT_JUDGE_GEMINI_CONNECTOR": "registered-name",
              "GOAT_JUDGE_TIMEOUT_S": "inf"},
             "judge_route_misconfigured"),
            ({"GOAT_JUDGE_ROUTE": "gemini_testing",
              "GOAT_JUDGE_GEMINI_CONNECTOR": "registered-name",
              "GOAT_JUDGE_TIMEOUT_S": "9999"},
             "judge_route_misconfigured"),
        )
        parser = arbiter_producer._build_parser()
        for environ, expected_kind in cases:
            for helper in (merge_early._judge_cli_args_from_env,
                           regenerate_board._judge_cli_args_from_env):
                args = parser.parse_args(
                    ["--run-dir", "/tmp/run"] + helper(environ))
                judge_environ = {}
                if args.judge_route:
                    judge_environ["GOAT_JUDGE_ROUTE"] = args.judge_route
                if args.judge_gemini_connector:
                    judge_environ["GOAT_JUDGE_GEMINI_CONNECTOR"] = (
                        args.judge_gemini_connector)
                if args.judge_gemini_thinking_level:
                    judge_environ["GOAT_JUDGE_GEMINI_THINKING_LEVEL"] = (
                        args.judge_gemini_thinking_level)
                if args.judge_timeout_seconds is not None:
                    judge_environ["GOAT_JUDGE_TIMEOUT_S"] = str(
                        args.judge_timeout_seconds)
                checker = arbiter_judge.default_judge_checker(
                    environ=judge_environ)
                if expected_kind is None:
                    self.assertEqual(checker.judge_route,
                                     "gemini_testing")
                else:
                    with self.assertRaises(
                            arbiter_judge.JudgeUnavailable) as caught:
                        checker({"candidates": {}}, route={})
                    self.assertEqual(caught.exception.kind, expected_kind)

    def test_new_error_kinds_survive_core_census_and_report(self):
        for kind in ("prompt_blocked", "response_truncated",
                     "model_not_found"):
            a, b = split()

            def checker(packet, feedback=None, route=None, kind=kind):
                raise arbiter_judge.JudgeUnavailable(kind)

            checker.judge_route = "gemini_testing"
            checker.judge_provider = "gemini_testing"
            checker.intended_judge_model = "gemini-3.5-flash"
            board = arb.arbitrate_board([{
                "bucket": bucket(), "a": a, "b": b,
                "now_ts": NOW, "booking_ts": NOW, "seed": kind}],
                checker=checker)
            record = board["records"][0]
            self.assertEqual(record["judge_error_kind"], kind)
            self.assertEqual(
                board["judge_census"]["error_counts"], {kind: 1})
            line = build_report.arbiter_disclosure_line(
                [{"arbiter": {
                    "model_fact_check_ran":
                        kind == "response_truncated",
                    "judge_model_response_received":
                        kind == "response_truncated",
                    "decision_cohort":
                        "deterministic_fallback_degraded",
                    "judge_route": "deterministic_fallback",
                    "judge_provider": "gemini_testing",
                    "judge_route_attempted": "gemini_testing",
                    "judge_model": "deterministic-evidence-checker-v1",
                    "judge_triggers": ["disagreement"],
                    "judge_degraded": True,
                    "judge_error_kind": kind,
                    "judge_fallback_cause": kind,
                    "judge_model_attempted": True,
                    "judge_latency_ms": 1}}], [])
            self.assertIn(kind, line)

    def test_malformed_payload_and_token_metadata_do_not_crash(self):
        def list_opener(request, timeout):
            return FakeResponse(["not", "an", "object"])

        transport = arbiter_judge.GeminiTestingTransport(
            credential_applier=lambda request: None,
            opener=list_opener)
        with self.assertRaises(arbiter_judge.JudgeUnavailable) as caught:
            transport({"packet": {}})
        self.assertEqual(caught.exception.kind, "malformed_response")

        def usage_opener(request, timeout):
            return FakeResponse({
                "modelVersion": "gemini-3.5-flash",
                "usageMetadata": {
                    "promptTokenCount": float("inf"),
                    "candidatesTokenCount": -4,
                    "thoughtsTokenCount": True,
                    "cachedContentTokenCount": "many"},
                "candidates": [{"content": {"parts": [
                    {"text": json.dumps(verdict())}]}}]})

        transport = arbiter_judge.GeminiTestingTransport(
            credential_applier=lambda request: None,
            opener=usage_opener)
        checker = arbiter_judge.make_judge_checker(sender=transport)
        packet, _order = arb.build_factcheck_packet(
            bucket(), *split(), "seed", arb.DEFAULT_CONFIG)
        output = checker(packet, route={})
        self.assertIsNone(output["_meta"]["tokens_in"])
        self.assertIsNone(output["_meta"]["tokens_out"])

        def bad_meta_checker(packet, feedback=None, route=None):
            row = verdict()
            row["_meta"] = {
                "model": "test", "provider": "fake", "latency_ms": 1,
                "tokens_in": float("inf"), "tokens_out": -1,
                "thinking_tokens": True, "cached_tokens": "many",
                "transport_attempts": float("inf")}
            return row

        result = arb.run_factcheck(packet, bad_meta_checker)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["log"]["tokens_in"], 0)
        self.assertEqual(result["log"]["transport_attempts"], 0)

    def test_settlement_calibration_denominator_and_exact_join(self):
        import nightly_settlement
        fixtures = [{"candidates": [
            dict(judge_group(), candidate="selected_market",
                 grade="W", odds_taken=2.0, closing_odds=1.9,
                 model={"p_cal": 0.90}),
            dict(judge_group(), candidate="selected_market",
                 grade="L", odds_taken=2.0, closing_odds=1.9,
                 model={"p_cal": None}),
        ]}]
        metrics = nightly_settlement.decision_cohort_metrics(
            fixtures)["judge"]
        self.assertEqual(metrics["calibration_denominator"], 1)
        self.assertEqual(metrics["calibration_hit_rate"], 1.0)
        self.assertAlmostEqual(metrics["calibration_gap"], -0.10)
        verdicts = [
            {"market": "1X2", "specifier": "", "outcome": "Home",
             "market_family": "1x2",
             "arbiter": judge_group()},
            {"market": "Over/Under", "specifier": "total=2.5",
             "outcome": "Over", "market_family": "totals",
             "arbiter": no_trigger_group()},
        ]
        exact = nightly_settlement._candidate_from_learn_row({
            "family": "totals", "market": "Over/Under",
            "specifier": "total=2.5", "outcome_name": "Over",
            "odds": 1.9, "outcome": 1}, verdicts=verdicts)
        self.assertEqual(exact["decision_cohort"], "no_trigger")
        missing = nightly_settlement._candidate_from_learn_row({
            "family": "totals", "market": "Over/Under",
            "specifier": "total=3.5", "outcome_name": "Over",
            "odds": 1.9, "outcome": 1}, verdicts=verdicts)
        self.assertIsNone(missing["decision_cohort"])


class ThirdReviewRegressionTests(unittest.TestCase):
    def test_malformed_judge_reply_degrades_never_producer_fault(self):
        bad_outputs = []
        row = verdict()
        row["killed_premises"] = [{
            "candidate": "A", "claim": "Claim.",
            "evidence_id": "ev1", "taxonomy": ["contradicted_premise"]}]
        bad_outputs.append(row)
        row = verdict()
        row["killed_premises"] = [{
            "candidate": "A", "claim": "Claim.",
            "evidence_id": ["ev1"],
            "taxonomy": "contradicted_premise"}]
        bad_outputs.append(row)
        row = verdict()
        row["checker_confidence"] = 10 ** 10000
        bad_outputs.append(row)
        for output in bad_outputs:
            a, b = split()

            def sender(request, output=output):
                row = dict(output)
                row.update({"model": "test", "provider": "fake",
                            "route": "fake"})
                return row

            checker = arbiter_judge.make_judge_checker(sender=sender)
            board = arb.arbitrate_board([{
                "bucket": bucket(), "a": a, "b": b,
                "now_ts": NOW, "booking_ts": NOW, "seed": "bad"}],
                checker=checker)
            record = board["records"][0]
            self.assertFalse(record["producer_fault"])
            self.assertEqual(record["decision_cohort"],
                             "deterministic_fallback_degraded")
            self.assertEqual(record["judge_error_kind"], "invalid_twice")

    def test_candidate_only_evidence_citation_accepted(self):
        a, b = split()
        b["common_evidence"] = {
            "hard_faults": [{
                "code": "contradicted_premise",
                "evidence_id": "candidate-only-evidence",
                "claim": "Premise fails."}],
            "premises": [], "labels": []}
        row_bucket = bucket()
        row_bucket["evidence_ids"] = ["ev1"]

        def sender(request):
            labels = request["packet"]["candidates"]
            fault_label = None
            cited = None
            for name in ("A", "B"):
                common = labels[name].get("common_evidence") or {}
                if common.get("hard_faults"):
                    fault_label = name
                    cited = common["hard_faults"][0]["evidence_id"]
            winner = "B" if fault_label == "A" else "A"
            output = verdict(winner + "_stands")
            output["killed_premises"] = [{
                "candidate": fault_label, "claim": "Premise fails.",
                "evidence_id": cited,
                "taxonomy": "contradicted_premise"}]
            return {"text": json.dumps(output), "model": "test",
                    "provider": "fake", "route": "fake"}

        checker = arbiter_judge.make_judge_checker(sender=sender)
        record = arb.arbitrate(
            row_bucket, a, b, NOW, NOW, checker=checker,
            seed="candidate-only")
        self.assertEqual(record["decision_cohort"], "judge")
        self.assertEqual(
            record["judge_attempt_log"]["killed_premises"][0]
            ["evidence_id"], "candidate-only-evidence")

    def test_hyphen_leading_caller_values_reach_fallback(self):
        import arbiter_producer
        import merge_early
        import regenerate_board
        parser = arbiter_producer._build_parser()
        for environ in (
                {"GOAT_JUDGE_ROUTE": "-bad"},
                {"GOAT_JUDGE_ROUTE": "gemini_testing",
                 "GOAT_JUDGE_GEMINI_CONNECTOR": "registered-name",
                 "GOAT_JUDGE_GEMINI_THINKING_LEVEL": "-minimal"}):
            for helper in (merge_early._judge_cli_args_from_env,
                           regenerate_board._judge_cli_args_from_env):
                args = parser.parse_args(
                    ["--run-dir", "/tmp/run"] + helper(environ))
                judge_environ = {}
                if args.judge_route:
                    judge_environ["GOAT_JUDGE_ROUTE"] = args.judge_route
                if args.judge_gemini_connector:
                    judge_environ["GOAT_JUDGE_GEMINI_CONNECTOR"] = (
                        args.judge_gemini_connector)
                if args.judge_gemini_thinking_level:
                    judge_environ["GOAT_JUDGE_GEMINI_THINKING_LEVEL"] = (
                        args.judge_gemini_thinking_level)
                checker = arbiter_judge.default_judge_checker(
                    environ=judge_environ)
                with self.assertRaises(
                        arbiter_judge.JudgeUnavailable) as caught:
                    checker({"candidates": {}}, route={})
                self.assertEqual(caught.exception.kind,
                                 "judge_route_misconfigured")

    def test_settlement_missing_leg_fields_stay_unknown(self):
        import nightly_settlement
        verdicts = [{
            "market": "Over/Under", "specifier": "total=2.5",
            "outcome": "Over", "market_family": "totals",
            "arbiter": {"decision_cohort": "judge"}}]
        for row in (
                {"family": "totals", "market": "Over/Under",
                 "outcome_name": "Over", "odds": 1.9, "outcome": 1},
                {"family": "totals", "specifier": "total=2.5",
                 "outcome_name": "Over", "odds": 1.9, "outcome": 1},
                {"family": "totals", "market": "Over/Under",
                 "specifier": "total=2.5", "odds": 1.9,
                 "outcome": 1}):
            candidate = nightly_settlement._candidate_from_learn_row(
                row, verdicts=verdicts)
            self.assertIsNone(candidate["decision_cohort"])
        score_candidate = nightly_settlement._candidate_from_score_row({
            "market": "Over/Under", "market_family": "totals",
            "outcome": "Over", "odds": 1.9, "clv": {}},
            verdicts=verdicts)
        self.assertIsNone(score_candidate["decision_cohort"])

    def test_non_object_provider_metadata_preserves_verdict(self):
        def feedback_opener(request, timeout):
            return FakeResponse({
                "promptFeedback": ["blocked"],
                "candidates": [{"content": {"parts": [
                    {"text": json.dumps(verdict())}]}}]})

        transport = arbiter_judge.GeminiTestingTransport(
            credential_applier=lambda request: None,
            opener=feedback_opener)
        with self.assertRaises(arbiter_judge.JudgeUnavailable) as caught:
            transport({"packet": {}})
        self.assertEqual(caught.exception.kind, "malformed_response")

        packet, _order = arb.build_factcheck_packet(
            bucket(), *split(), "seed", arb.DEFAULT_CONFIG)
        for reply in (
                {"text": json.dumps(verdict()), "model": "test",
                 "usage": ["bad"], "_meta": ["bad"]},
                {"text": json.dumps(verdict()), "model": "test",
                 "usage": {"tokens_in": 10},
                 "_meta": {"cost": 10 ** 10000}}):
            checker = arbiter_judge.make_judge_checker(
                sender=lambda request, reply=reply: reply)
            output = checker(packet, route={})
            self.assertEqual(output["verdict"], "A_stands")
            self.assertIsNone(output["_meta"]["cost"])


class FourthReviewRegressionTests(unittest.TestCase):
    def test_missing_specifier_never_joins_empty_specifier_verdict(self):
        import nightly_settlement
        verdicts = [{
            "market": "1X2", "specifier": "", "outcome": "Home",
            "market_family": "1x2",
            "arbiter": judge_group()}]
        learn = nightly_settlement._candidate_from_learn_row({
            "family": "1x2", "market": "1X2",
            "outcome_name": "Home", "odds": 1.9, "outcome": 1},
            verdicts=verdicts)
        self.assertIsNone(learn["decision_cohort"])
        score = nightly_settlement._candidate_from_score_row({
            "market": "1X2", "market_family": "1x2",
            "outcome": "Home", "odds": 1.9, "clv": {}},
            verdicts=verdicts)
        self.assertIsNone(score["decision_cohort"])
        exact = nightly_settlement._candidate_from_score_row({
            "market": "1X2", "market_family": "1x2", "specifier": "",
            "outcome": "Home", "odds": 1.9, "clv": {}},
            verdicts=verdicts)
        self.assertEqual(exact["decision_cohort"], "judge")

    def test_huge_numeric_metadata_preserves_valid_verdict(self):
        packet, _order = arb.build_factcheck_packet(
            bucket(), *split(), "seed", arb.DEFAULT_CONFIG)

        def checker(packet, feedback=None, route=None):
            row = verdict()
            row["_meta"] = {
                "model": "test", "provider": "fake",
                "latency_ms": 10 ** 10000, "cost": 10 ** 10000,
                "tokens_in": 10 ** 10000, "tokens_out": 10 ** 10000,
                "thinking_tokens": 10 ** 10000,
                "cached_tokens": 10 ** 10000,
                "transport_attempts": 10 ** 10000}
            return row

        result = arb.run_factcheck(packet, checker)
        self.assertEqual(result["status"], "ok")
        self.assertIsNone(result["log"]["cost"])
        self.assertIsNone(result["log"]["latency_ms"])
        self.assertEqual(result["log"]["tokens_in"], 0)
        json.dumps(result["log"])

        def sender(request):
            return {"text": json.dumps(verdict()), "model": "test",
                    "usage": {"tokens_in": 10 ** 100,
                              "tokens_out": 10 ** 100}}

        sender_checker = arbiter_judge.make_judge_checker(sender=sender)
        output = sender_checker(packet, route={})
        self.assertIsNone(output["_meta"]["tokens_in"])
        self.assertIsNone(output["_meta"]["tokens_out"])
        json.dumps(output["_meta"])

    def test_numeric_killed_premises_invalid_twice(self):
        a, b = split()
        output = verdict()
        output["killed_premises"] = 7

        def sender(request):
            return {"text": json.dumps(output), "model": "test",
                    "provider": "fake", "route": "fake"}

        checker = arbiter_judge.make_judge_checker(sender=sender)
        board = arb.arbitrate_board([{
            "bucket": bucket(), "a": a, "b": b,
            "now_ts": NOW, "booking_ts": NOW, "seed": "numeric-killed"}],
            checker=checker)
        record = board["records"][0]
        self.assertFalse(record["producer_fault"])
        self.assertEqual(record["judge_error_kind"], "invalid_twice")
        self.assertEqual(record["judge_attempts"], 2)


class FifthReviewRegressionTests(unittest.TestCase):
    def test_learning_row_missing_specifier_stays_unknown(self):
        import learning
        import nightly_settlement
        verdict_row = {
            "eventId": "sr:9", "verdict": "SELECTION", "home": "H",
            "away": "A", "market": "1X2", "market_family": "1x2",
            "outcome": "Home", "odds": 1.9, "confidence": 60}
        rows, _summary = learning.build_rows(
            [verdict_row],
            {"sr:9": {"home_score": 2, "away_score": 0,
                      "source": "test"}},
            "2026-12-24")
        picked = [row for row in rows if row.get("is_pick")]
        self.assertEqual(len(picked), 1)
        self.assertIsNone(picked[0]["specifier"])
        candidate = nightly_settlement._candidate_from_learn_row(
            picked[0], verdicts=[{
                "market": "1X2", "specifier": "", "outcome": "Home",
                "market_family": "1x2",
                "arbiter": {"decision_cohort": "judge"}}])
        self.assertIsNone(candidate["decision_cohort"])

    def test_gemini_route_rejects_other_model_families(self):
        packet, _order = arb.build_factcheck_packet(
            bucket(), *split(), "seed", arb.DEFAULT_CONFIG)
        for model in ("deepseek-v4", "kimi-k3.1-pro"):
            checker = arbiter_judge.default_judge_checker({
                "GOAT_JUDGE_ROUTE": "gemini_testing",
                "GOAT_JUDGE_GEMINI_CONNECTOR": "test-connector",
                "GOAT_JUDGE_GEMINI_MODEL": model})
            with self.assertRaises(
                    arbiter_judge.JudgeUnavailable) as caught:
                checker(packet, route={})
            self.assertEqual(caught.exception.kind,
                             "judge_route_misconfigured")
            self.assertEqual(caught.exception.transport_attempts, 0)
            self.assertIsNone(caught.exception.latency_ms)

        def sender(request):
            return {"text": json.dumps(verdict()),
                    "model": "deepseek-v4"}

        checker = arbiter_judge.make_judge_checker(
            sender=sender, provider="gemini_testing",
            route_name="gemini_testing",
            intended_model="gemini-3.5-flash")
        with self.assertRaises(
                arbiter_judge.JudgeUnavailable) as caught:
            checker(packet, route={})
        self.assertEqual(caught.exception.kind, "malformed_response")

    def test_local_gates_are_not_model_attempts(self):
        a, b = split()
        cases = (
            ({"GOAT_JUDGE_ROUTE": "kimi_token_pass"},
             "token_pass_not_purchased"),
            ({"GOAT_JUDGE_ROUTE": "gemini_testing"},
             "credential_route_not_configured"),
            ({"GOAT_JUDGE_ROUTE": "deterministic"},
             "judge_route_disabled"),
            ({"GOAT_JUDGE_ROUTE": "bogus"},
             "judge_route_misconfigured"))
        for environ, kind in cases:
            checker = arbiter_judge.default_judge_checker(environ)
            board = arb.arbitrate_board([{
                "bucket": bucket(), "a": a, "b": b, "now_ts": NOW,
                "booking_ts": NOW, "seed": kind}], checker=checker)
            record = board["records"][0]
            self.assertEqual(record["decision_cohort"],
                             "deterministic_fallback_degraded")
            self.assertEqual(record["judge_error_kind"], kind)
            self.assertFalse(record["judge_model_attempted"])
            self.assertEqual(record["judge_transport_attempts"], 0)
            self.assertIsNone(record["judge_latency_ms"])
            census = board["judge_census"]
            self.assertEqual(census["model_attempted"], 0)
            self.assertEqual(census["latency_ms"]["count"], 0)
        line = build_report.arbiter_disclosure_line([{"arbiter": {
            "decision_cohort": "deterministic_fallback_degraded",
            "judge_route": "deterministic_fallback",
            "judge_route_attempted": "kimi_token_pass",
            "judge_provider": "kimi_judge",
            "judge_model": "deterministic-evidence-checker-v1",
            "judge_triggers": ["disagreement"],
            "judge_error_kind": "token_pass_not_purchased",
            "judge_model_attempted": False,
            "judge_latency_ms": None}}], {})
        self.assertNotIn("Gemini is the testing route", line)
        self.assertNotIn("kimi_judge/deterministic", line)

    def test_secret_keys_and_engine_names_never_reach_packet(self):
        a, b = split()
        marker = "marker-must-not-send"
        a["coverage"] = {"form": "fresh", "session_id": marker,
                         "passwd": marker, "pwd": marker,
                         "private": marker, "refresh": marker,
                         "cookie": marker}
        a["rationale"] = ("GOATs oracles myGOAT goatmodel "
                          "session_id=" + marker)
        packet, _order = arb.build_factcheck_packet(
            bucket(), a, b, "seed", arb.DEFAULT_CONFIG)
        request = arbiter_judge.judge_request(packet)
        text = json.dumps(request)
        self.assertNotIn(marker, text)
        self.assertNotIn("goat", text.lower())
        self.assertNotIn("oracle", text.lower())

    def test_huge_numbers_do_not_crash_board_census_or_settlement(self):
        import nightly_settlement
        a, b = split()
        a["coverage"] = {"form": 10 ** 10000}
        a["odds"] = 10 ** 10000
        clean_a, clean_b = split()
        board = arb.arbitrate_board([
            {"bucket": bucket(), "a": a, "b": b, "now_ts": NOW,
             "booking_ts": NOW, "seed": "huge"},
            {"bucket": bucket(), "a": clean_a, "b": clean_b,
             "now_ts": NOW, "booking_ts": NOW, "seed": "clean"}],
            checker=None)
        self.assertEqual(len(board["records"]), 2)
        self.assertFalse(board["records"][1]["producer_fault"])
        census = arb.judge_census([{
            "judge_triggers": ["disagreement"],
            "decision_cohort": "judge", "agreement_case": False,
            "judge_model_attempted": True,
            "judge_latency_ms": 10 ** 10000},
            {"judge_triggers": ["disagreement"],
             "decision_cohort": "judge", "agreement_case": False,
             "judge_model_attempted": True,
             "judge_latency_ms": float("nan")}])
        self.assertEqual(census["latency_ms"]["count"], 0)
        line = build_report.arbiter_disclosure_line(
            [{"arbiter": judge_group(
                judge_latency_ms=float("nan"))}], {})
        self.assertNotIn("nan", line.lower())
        metrics = nightly_settlement.decision_cohort_metrics([{
            "candidates": [dict(
                judge_group(), candidate="selected_market",
                grade="W", model={"p_cal": True},
                odds_taken=10 ** 10000, closing_odds=1.8)]}])
        self.assertEqual(
            metrics["judge"]["claimed_probability_count"], 0)
        self.assertIsNone(metrics["judge"]["closing_line_value"])

    def test_judge_config_is_descriptive_not_a_false_control(self):
        here = os.path.join(os.path.dirname(__file__), "..")
        with open(os.path.join(here, "arbiter_config.json")) as handle:
            judge = json.load(handle)["judge"]
        for name in ("circuit_cooldown_seconds",
                     "circuit_failure_threshold",
                     "testing_model_default", "timeout_seconds_default",
                     "token_pass_purchased", "transport_attempts_max"):
            self.assertNotIn(name, judge)
        self.assertIn("only judge route controls",
                      judge["control_path_note"])
        with open(os.path.join(here, "trinity_config.json")) as handle:
            trinity = json.load(handle)
        self.assertNotIn("judge_route", trinity)
        self.assertNotIn("judge_token_pass_purchased", trinity)
        self.assertIn("only judge route controls",
                      trinity["judge_control_path_note"])


class SixthReviewRegressionTests(unittest.TestCase):
    def board(self, checker, count=1, seed="sixth"):
        fixtures = []
        for index in range(count):
            a, b = split()
            fixtures.append({
                "bucket": bucket(), "a": a, "b": b, "now_ts": NOW,
                "booking_ts": NOW, "seed": "%s-%d" % (seed, index)})
        config = dict(arb.DEFAULT_CONFIG, judge_parallelism=1)
        return arb.arbitrate_board(
            fixtures, checker=checker, config=config)

    def test_wrong_family_verdict_rejected_never_relabelled(self):
        for route_name, provider, model in (
                ("kimi_judge", "kimi_token_pass", "deepseek-v4"),
                ("kimi_judge", "kimi_token_pass", "gemini-3.5-flash"),
                ("gemini_testing", "gemini_testing", "deepseek-v4"),
                ("gemini_testing", "gemini_testing", "kimi-k3.1-pro")):
            def sender(request, model=model):
                return {"text": json.dumps(verdict()), "model": model}

            checker = arbiter_judge.make_judge_checker(
                sender=sender, provider=provider,
                route_name=route_name,
                intended_model="gemini-3.5-flash"
                if provider == "gemini_testing" else "Kimi K3.1 Pro")
            board = self.board(checker, seed=model)
            record = board["records"][0]
            self.assertEqual(
                record["decision_cohort"],
                "deterministic_fallback_degraded", model)
            self.assertEqual(record["judge_error_kind"],
                             "malformed_response", model)
            self.assertNotIn("deepseek",
                             json.dumps(record).lower())

    def test_latch_and_circuit_count_one_attempt(self):
        calls = []

        def auth_sender(request):
            calls.append(1)
            raise arbiter_judge.JudgeUnavailable(
                "authentication_failed")

        checker = arbiter_judge.make_judge_checker(
            sender=auth_sender, provider="gemini_testing",
            route_name="gemini_testing",
            intended_model="gemini-3.5-flash")
        board = self.board(checker, count=3, seed="latch")
        self.assertEqual(len(calls), 1)
        self.assertEqual(board["judge_census"]["model_attempted"], 1)
        self.assertEqual(
            board["judge_census"]["transport_attempts"], 1)
        self.assertEqual(
            [r["judge_model_attempted"] for r in board["records"]],
            [True, False, False])

        calls.clear()

        def down_sender(request):
            calls.append(1)
            raise arbiter_judge.JudgeUnavailable(
                "provider_unavailable", retryable=False)

        checker = arbiter_judge.make_judge_checker(
            sender=down_sender, provider="gemini_testing",
            route_name="gemini_testing",
            intended_model="gemini-3.5-flash",
            max_transport_attempts=1, circuit_failure_threshold=1,
            circuit_cooldown_s=600)
        board = self.board(checker, count=3, seed="circuit")
        self.assertEqual(len(calls), 1)
        self.assertEqual(board["judge_census"]["model_attempted"], 1)
        self.assertEqual(
            [r["judge_error_kind"] for r in board["records"]],
            ["provider_unavailable", "circuit_open", "circuit_open"])
        line = build_report.arbiter_disclosure_line([{"arbiter": {
            "decision_cohort": "judge", "judge_route": "kimi_judge",
            "judge_provider": "kimi_token_pass",
            "judge_model": "kimi-k3.1-pro",
            "judge_triggers": ["disagreement"],
            "judge_model_attempted": True,
            "judge_latency_ms": 1200}}], {})
        self.assertNotIn("has not been purchased", line)

    def test_raw_fields_free_text_and_caller_markers_stripped(self):
        marker = "marker-must-not-send"
        a, b = split()
        a["rationale"] = (
            "password %s api key %s bearer %s token %s G.O.A.T. "
            "decided" % (marker, marker, marker, marker))
        packet, _order = arb.build_factcheck_packet(
            bucket(), a, b, "seed", arb.DEFAULT_CONFIG)
        packet["event_id"] = {"api_key": marker}
        request = arbiter_judge.judge_request(
            packet, route={"triggers": [{"api_key": marker},
                                         "disagreement"]})
        text = json.dumps(request)
        self.assertNotIn(marker, text)
        self.assertNotIn("g.o.a.t", text.lower())
        self.assertEqual(request["triggers"], ["disagreement"])
        for environ in (
                {"GOAT_JUDGE_ROUTE": marker},
                {"GOAT_JUDGE_ROUTE": "gemini_testing",
                 "GOAT_JUDGE_GEMINI_CONNECTOR": "test-connector",
                 "GOAT_JUDGE_GEMINI_MODEL": marker}):
            checker = arbiter_judge.default_judge_checker(environ)
            self.assertNotIn(marker, str(checker.judge_route))
            self.assertNotIn(marker, str(checker.judge_provider))
            self.assertNotIn(marker, str(checker.intended_judge_model))
            board = self.board(checker, seed="caller-marker")
            self.assertNotIn(marker, json.dumps(board["records"]))

    def test_malformed_shapes_degrade_or_fault_named(self):
        a, b = split()
        a["evidence_ids"] = "ev1"
        board = arb.arbitrate_board([{
            "bucket": bucket(), "a": a, "b": b, "now_ts": NOW,
            "booking_ts": NOW, "seed": "string-evidence"}],
            checker=None)
        self.assertTrue(board["records"][0]["producer_fault"])
        self.assertIn("evidence_ids_shape_fault",
                      board["records"][0]["reason"])
        deep = {}
        node = deep
        for _index in range(3000):
            node["next"] = {}
            node = node["next"]
        a, b = split()
        a["coverage"] = deep
        board = arb.arbitrate_board([{
            "bucket": bucket(), "a": a, "b": b, "now_ts": NOW,
            "booking_ts": NOW, "seed": "deep"}], checker=None)
        self.assertEqual(len(board["records"]), 1)

        class ListKind(Exception):
            kind = ["timeout"]

        def checker(packet, feedback=None, route=None):
            raise ListKind()

        board = self.board(checker, seed="list-kind")
        record = board["records"][0]
        self.assertFalse(record["producer_fault"])
        self.assertEqual(record["decision_cohort"],
                         "deterministic_fallback_degraded")

    def test_census_report_settlement_malformed_inputs(self):
        import nightly_settlement
        census = arb.judge_census([
            None, "row",
            dict(judge_group(), judge_triggers="disagreement",
                 judge_attempts="3",
                 judge_transport_attempts=float("nan"),
                 judge_attempt_log="log"),
            dict(fallback_group(),
                 judge_triggers=["disagreement",
                                 ["disagreement"]],
                 judge_attempts=10 ** 100,
                 judge_attempt_log={
                     "tokens_in": "9", "tokens_out": None,
                     "cost": 10 ** 10000}),
            dict(judge_group(),
                 judge_attempt_log={"cost": float("nan")})])
        self.assertNotIn("nan", json.dumps(census).lower())
        # An unknown trigger makes that stamp incoherent, so it
        # counts as unknown and its triggers never inflate the
        # census trigger counts. A not a number cost in the
        # attempt log is contradictory attempt proof, so that
        # stamp also counts unknown rather than judge.
        self.assertEqual(census["trigger_counts"], {})
        self.assertEqual(
            census["decision_cohorts"]["unknown"], 5)
        line = build_report.arbiter_disclosure_line([{"arbiter": {
            "decision_cohort": "judge",
            "judge_triggers": "disagreement",
            "judge_provider": ["x"], "judge_model": {"x": 1},
            "judge_model_attempted": True,
            "judge_latency_ms": 10 ** 100}}], {})
        self.assertNotIn("nan", line.lower())
        self.assertIn("triggers: none", line)
        verdict = nightly_settlement._verdict_for(
            [None, "row", {"market": "1X2", "specifier": "",
                           "outcome": "Home"}],
            market="1X2", outcome="Home", specifier="")
        self.assertEqual(verdict["market"], "1X2")
        fields = nightly_settlement._arbiter_stamp_fields(
            {"arbiter": "stamp"})
        self.assertIsNone(fields["decision_cohort"])
        metrics = nightly_settlement.decision_cohort_metrics([
            None, {"candidates": "nope"},
            {"candidates": [None, {
                "candidate": "selected_market",
                "decision_cohort": ["judge"], "grade": "W",
                "model": "model", "odds_taken": "x",
                "closing_odds": None}]}])
        self.assertIn("unknown", metrics)


class SeventhReviewRegressionTests(unittest.TestCase):
    def board(self, checker, count=1, seed="seventh"):
        fixtures = []
        for index in range(count):
            a, b = split()
            fixtures.append({
                "bucket": bucket(), "a": a, "b": b, "now_ts": NOW,
                "booking_ts": NOW, "seed": "%s-%d" % (seed, index)})
        return arb.arbitrate_board(fixtures, checker=checker)

    def test_secret_and_engine_spellings_never_reach_request(self):
        marker = "marker-must-not-send"
        forms = [
            "client_secret=%s" % marker, "my_password=%s" % marker,
            "x_api_key=%s" % marker, "'password': '%s'" % marker,
            "Authorization: Bearer %s" % marker,
            "password is: %s" % marker, "token-%s" % marker,
            "passphrase %s" % marker, "signing_key %s" % marker,
            "G-O-A-T decided", "O.R.A.C.L.E decided",
            "G . O . A . T decided", "O r a c l e decided"]
        a, b = split()
        a["rationale"] = " ".join(forms)
        packet, _order = arb.build_factcheck_packet(
            bucket(), a, b, "seed", arb.DEFAULT_CONFIG)
        text = json.dumps(arbiter_judge.judge_request(packet))
        self.assertNotIn(marker, text)
        for spelling in ("G-O-A-T", "O.R.A.C.L.E", "G . O . A . T",
                         "O r a c l e"):
            self.assertNotIn(spelling, text)
        requests = []
        replies = [dict(verdict(),
                        **{"Authorization: Bearer " + marker: 1}),
                   verdict()]

        def sender(request):
            requests.append(json.dumps(request))
            return {"text": json.dumps(replies.pop(0)),
                    "model": "gemini-3.5-flash"}

        checker = arbiter_judge.make_judge_checker(
            sender=sender, provider="gemini_testing",
            route_name="gemini_testing",
            intended_model="gemini-3.5-flash")
        board = self.board(checker, seed="feedback-leak")
        self.assertEqual(board["records"][0]["decision_cohort"],
                         "judge")
        self.assertEqual(len(requests), 2)
        for request_text in requests:
            self.assertNotIn(marker, request_text)

    def test_declared_identity_and_trinity_dict_verdict(self):
        class FakeRouter:
            def route(self, request):
                return {"model_ran": True, "model": "kimi-k3.1-pro",
                        "reply": verdict()}

        checker = arbiter_judge.make_judge_checker(router=FakeRouter())
        board = self.board(checker, seed="trinity-dict")
        self.assertEqual(board["records"][0]["decision_cohort"],
                         "judge")
        for reply in (
                {"text": json.dumps(verdict()),
                 "model": "gemini-3.5-flash", "provider": "deepseek",
                 "route": "deepseek"},
                {"text": json.dumps(verdict())},
                {"text": json.dumps(verdict()), "model": 7}):
            def sender(request, reply=reply):
                return reply

            checker = arbiter_judge.make_judge_checker(
                sender=sender, provider="gemini_testing",
                route_name="gemini_testing",
                intended_model="gemini-3.5-flash")
            board = self.board(checker, seed="declared")
            record = board["records"][0]
            self.assertEqual(record["decision_cohort"],
                             "deterministic_fallback_degraded")
            self.assertNotIn("deepseek",
                             json.dumps(record).lower())

    def test_attempt_response_counting_truthful(self):
        def crash(request):
            raise RuntimeError("boom")

        def timeout(request):
            raise TimeoutError("slow")

        for sender in (crash, timeout):
            checker = arbiter_judge.make_judge_checker(
                sender=sender, provider="gemini_testing",
                route_name="gemini_testing",
                intended_model="gemini-3.5-flash",
                max_transport_attempts=1)
            board = self.board(checker, seed="crash")
            census = board["judge_census"]
            self.assertEqual(census["model_attempted"], 1)
            self.assertEqual(census["judge_attempts"], 1)
            self.assertEqual(census["latency_ms"]["count"], 1)
        replies = [{"text": json.dumps(verdict("abstain")),
                    "model": "gemini-3.5-flash"}]

        def abstain_then_timeout(request):
            if replies:
                return replies.pop(0)
            raise arbiter_judge.JudgeUnavailable("timeout")

        checker = arbiter_judge.make_judge_checker(
            sender=abstain_then_timeout, provider="gemini_testing",
            route_name="gemini_testing",
            intended_model="gemini-3.5-flash",
            max_transport_attempts=1)
        board = self.board(checker, seed="abstain-timeout")
        record = board["records"][0]
        self.assertTrue(record["model_fact_check_ran"])
        self.assertTrue(record["judge_model_response_received"])
        self.assertEqual(record["judge_attempts"], 2)
        checker = arbiter_judge.default_judge_checker(
            {"GOAT_JUDGE_ROUTE": "kimi_token_pass"})
        board = self.board(checker, count=2, seed="gate-attempts")
        self.assertEqual(board["judge_census"]["judge_attempts"], 0)
        self.assertEqual(board["judge_census"]["model_attempted"], 0)

    def test_census_report_labels_and_denominators(self):
        census = arb.judge_census([
            {"producer_fault": True, "decision_cohort": "judge"},
            dict(fallback_group(),
                 judge_triggers=["disagreement", "disagreement"],
                 judge_error_kind="timeout",
                 judge_fallback_cause="timeout")])
        self.assertEqual(census["decision_cohorts"]["judge"], 0)
        self.assertEqual(
            census["decision_cohorts"]["producer_fault"], 0)
        # Duplicate triggers make the fallback stamp incoherent,
        # so both records count as unknown and neither trigger
        # nor error counts credit the malformed stamp.
        self.assertEqual(
            census["decision_cohorts"]["unknown"], 2)
        self.assertEqual(census["trigger_counts"], {})
        self.assertEqual(census["error_counts"], {})
        line = build_report.arbiter_disclosure_line([
            {"arbiter": fallback_group(
                judge_triggers=["disagreement", "disagreement"],
                judge_overrode_deterministic=True)},
            {"arbiter": judge_group(
                judge_latency_ms=900,
                judge_overrode_deterministic=False)}], {})
        self.assertNotIn("deepseek", line.lower())
        self.assertNotIn("marker", line.lower())
        self.assertNotIn("Kimi through Token Pass Plus decided", line)
        self.assertIn("disagreement 1", line)
        self.assertIn("override rate 0.0% (0 of 1 judge decisions", line)

    def test_settlement_stamp_whitelist_and_atomic_merge(self):
        import nightly_settlement
        fields = nightly_settlement._arbiter_stamp_fields({"arbiter": {
            "decision_cohort": "judge", "judge_route": "deepseek",
            "judge_provider": "marker", "judge_model": "deepseek-v4",
            "judge_error_kind": "marker"}})
        self.assertIsNone(fields["decision_cohort"])
        self.assertIsNone(fields["judge_route"])
        self.assertIsNone(fields["judge_provider"])
        self.assertIsNone(fields["judge_model"])
        self.assertIsNone(fields["judge_error_kind"])
        graded = {"grade": "W", "closing_odds": 1.8,
                  "decision_cohort": None, "judge_route": None}
        ungraded = {"grade": None, "closing_odds": 1.9,
                    "decision_cohort": "judge",
                    "judge_route": "gemini_testing",
                    "judge_provider": "gemini_testing",
                    "judge_model": "gemini-3.5-flash",
                    "judge_model_attempted": True,
                    "judge_model_response_received": True,
                    "model_fact_check_ran": True,
                    "judge_triggers": ["disagreement"],
                    "judge_model_decided": True}
        for old, new in ((dict(graded), dict(ungraded)),
                         (dict(ungraded), dict(graded))):
            merged = nightly_settlement._merge_candidate(old, new)
            self.assertEqual(merged["decision_cohort"], "judge")
            self.assertEqual(merged["judge_route"], "gemini_testing")
            self.assertEqual(merged["grade"], "W")

    def test_kimi_gate_exact_despite_timeout_and_spaces(self):
        packet, _order = arb.build_factcheck_packet(
            bucket(), *split(), "seed", arb.DEFAULT_CONFIG)
        for environ, kind in (
                ({"GOAT_JUDGE_ROUTE": "kimi_token_pass",
                  "GOAT_JUDGE_TIMEOUT_S": "abc"},
                 "token_pass_not_purchased"),
                ({"GOAT_JUDGE_ROUTE": " deterministic ",
                  "GOAT_JUDGE_TIMEOUT_S": "abc"},
                 "judge_route_disabled"),
                ({"GOAT_JUDGE_ROUTE": " kimi_token_pass "},
                 "token_pass_not_purchased")):
            checker = arbiter_judge.default_judge_checker(environ)
            with self.assertRaises(
                    arbiter_judge.JudgeUnavailable) as caught:
                checker(packet, route={})
            self.assertEqual(caught.exception.kind, kind)
            self.assertFalse(caught.exception.attempted)
            self.assertEqual(caught.exception.transport_attempts, 0)


class EighthReviewRegressionTests(unittest.TestCase):
    def board(self, checker, seed="eighth"):
        a, b = split()
        return arb.arbitrate_board([{
            "bucket": bucket(), "a": a, "b": b, "now_ts": NOW,
            "booking_ts": NOW, "seed": seed}], checker=checker)

    def test_multiword_secret_labels_never_reach_request(self):
        marker = "marker-must-not-send"
        labels = ("secret key", "auth token", "refresh token",
                  "session cookie", "bearer token",
                  "credential value")
        a, b = split()
        a["rationale"] = " ".join(
            "%s %s" % (label, marker) for label in labels)
        packet, _order = arb.build_factcheck_packet(
            bucket(), a, b, "seed", arb.DEFAULT_CONFIG)
        feedback = " ".join(
            "%s: %s" % (label, marker) for label in labels)
        request = arbiter_judge.judge_request(
            packet, feedback=feedback)
        self.assertNotIn(marker, json.dumps(request))

    def test_conflicting_identity_and_false_prefix_rejected(self):
        inside = dict(verdict(), provider="deepseek",
                      route="deepseek", model="deepseek-v4")
        cases = [
            {"text": json.dumps(inside), "model": "gemini-3.5-flash",
             "provider": "gemini_testing", "route": "gemini_testing"},
            {"text": json.dumps(verdict()),
             "model": "gemini-3.5-flash",
             "provider": "gemini_testing", "route": "gemini_testing",
             "_meta": {"provider": "deepseek", "route": "deepseek",
                       "model": "deepseek-v4"}},
            {"text": json.dumps(verdict()),
             "model": "geminixyz-not-a-gemini",
             "provider": "gemini_testing", "route": "gemini_testing"}]
        for reply in cases:
            def sender(request, reply=reply):
                return reply

            checker = arbiter_judge.make_judge_checker(
                sender=sender, provider="gemini_testing",
                route_name="gemini_testing",
                intended_model="gemini-3.5-flash")
            record = self.board(checker)["records"][0]
            self.assertEqual(record["decision_cohort"],
                             "deterministic_fallback_degraded")
            self.assertEqual(record["judge_error_kind"],
                             "malformed_response")
            self.assertNotIn("deepseek",
                             json.dumps(record).lower())

        def kimi_sender(request):
            return {"text": json.dumps(verdict()),
                    "model": "kimiXYZ-not-a-kimi",
                    "provider": "kimi_token_pass",
                    "route": "kimi_judge"}

        checker = arbiter_judge.make_judge_checker(
            sender=kimi_sender, provider="kimi_token_pass",
            route_name="kimi_judge", intended_model="Kimi K3.1 Pro")
        record = self.board(checker, seed="kimi-prefix")["records"][0]
        self.assertEqual(record["decision_cohort"],
                         "deterministic_fallback_degraded")
        self.assertEqual(record["judge_error_kind"],
                         "malformed_response")

    def test_missing_model_version_degrades(self):
        def opener(request, timeout):
            return FakeResponse({
                "usageMetadata": {"promptTokenCount": 10,
                                  "candidatesTokenCount": 5},
                "candidates": [{"content": {"parts": [
                    {"text": json.dumps(verdict())}]}}]})

        transport = arbiter_judge.GeminiTestingTransport(
            model="gemini-3.5-flash",
            credential_applier=lambda request: None,
            opener=opener, timeout_s=7)
        checker = arbiter_judge.make_judge_checker(sender=transport)
        record = self.board(checker, seed="no-model")["records"][0]
        self.assertEqual(record["decision_cohort"],
                         "deterministic_fallback_degraded")
        self.assertEqual(record["judge_error_kind"],
                         "malformed_response")

    def test_purchase_state_only_from_exact_proof(self):
        import nightly_settlement
        line = build_report.arbiter_disclosure_line([{"arbiter": {
            "decision_cohort": "judge",
            "judge_route": "gemini_testing",
            "judge_route_attempted": "gemini_testing",
            "judge_provider": "gemini_testing",
            "judge_model": "gemini-3.5-flash",
            "judge_triggers": ["disagreement"],
            "judge_model_attempted": True,
            "judge_model_response_received": True,
            "judge_model_decided": True,
            "model_fact_check_ran": True,
            "judge_latency_ms": 900}}], {})
        self.assertNotIn("has not been purchased", line)
        self.assertIn("do not prove the Token Pass Plus", line)
        line = build_report.arbiter_disclosure_line([{"arbiter": {
            "decision_cohort": "deterministic_fallback_degraded",
            "judge_route": "deterministic_fallback",
            "judge_route_attempted": "kimi_token_pass",
            "judge_provider": "kimi_token_pass",
            "judge_model": "deterministic-evidence-checker-v1",
            "judge_degraded": True,
            "judge_triggers": ["disagreement"],
            "judge_error_kind": "token_pass_not_purchased",
            "judge_fallback_cause": "token_pass_not_purchased"}}], {})
        self.assertIn("has not been purchased", line)
        line = build_report.arbiter_disclosure_line([{"arbiter": {
            "decision_cohort": "judge", "judge_route": "kimi_judge",
            "judge_provider": "kimi_token_pass",
            "judge_model": "kimiXYZ-not-a-kimi",
            "judge_triggers": ["disagreement"],
            "judge_model_attempted": True,
            "judge_latency_ms": 900}}], {})
        self.assertNotIn("Kimi through Token Pass Plus decided", line)
        fields = nightly_settlement._arbiter_stamp_fields({"arbiter": {
            "decision_cohort": "judge", "judge_route": "kimi_judge",
            "judge_provider": "kimi_token_pass",
            "judge_model": "kimiXYZ-not-a-kimi"}})
        self.assertIsNone(fields["judge_model"])


class NinthReviewRegressionTests(unittest.TestCase):
    def board(self, checker, seed="ninth"):
        a, b = split()
        return arb.arbitrate_board([{
            "bucket": bucket(), "a": a, "b": b, "now_ts": NOW,
            "booking_ts": NOW, "seed": seed}], checker=checker)

    def test_nested_identity_trinity_and_empty_suffix_rejected(self):
        nested = dict(verdict(), _meta={
            "provider": "deepseek", "route": "deepseek",
            "model": "deepseek-v4"})
        cases = [
            {"text": json.dumps(nested), "model": "gemini-3.5-flash",
             "provider": "gemini_testing", "route": "gemini_testing"},
            {"text": json.dumps(verdict()),
             "model": "gemini-3.5-flash",
             "provider": "gemini_testing", "route": "gemini_testing",
             "metadata": {"provider": "deepseek"}},
            {"text": json.dumps(verdict()), "model": "gemini-",
             "provider": "gemini_testing", "route": "gemini_testing"},
            {"text": json.dumps(verdict()), "model": "gemini",
             "provider": "gemini_testing", "route": "gemini_testing"}]
        for reply in cases:
            def sender(request, reply=reply):
                return reply

            checker = arbiter_judge.make_judge_checker(
                sender=sender, provider="gemini_testing",
                route_name="gemini_testing",
                intended_model="gemini-3.5-flash")
            record = self.board(checker)["records"][0]
            self.assertEqual(record["decision_cohort"],
                             "deterministic_fallback_degraded")
            self.assertNotIn("deepseek",
                             json.dumps(record).lower())
        for declared in ({"provider": "deepseek"},
                         {"route": "deepseek"},
                         {"resolved_model": "deepseek-v4"},
                         {"model": "kimi-"}):
            class FakeRouter:
                def route(self, request, declared=declared):
                    result = {"model_ran": True,
                              "model": "kimi-k3.1-pro",
                              "reply": verdict()}
                    result.update(declared)
                    return result

            checker = arbiter_judge.make_judge_checker(
                router=FakeRouter())
            record = self.board(checker, seed="trinity")["records"][0]
            self.assertEqual(record["decision_cohort"],
                             "deterministic_fallback_degraded")
            self.assertNotIn("deepseek",
                             json.dumps(record).lower())

    def test_secret_forms_and_feedback_dictionary_keys(self):
        marker = "marker-must-not-send"
        forms = ["access key %s" % marker,
                 "access_key=%s" % marker,
                 "api secret %s" % marker,
                 "secret key value is %s" % marker,
                 "auth token value %s" % marker,
                 "session token value %s" % marker,
                 "refresh token value %s" % marker]
        a, b = split()
        a["rationale"] = " ".join(forms)
        packet, _order = arb.build_factcheck_packet(
            bucket(), a, b, "seed", arb.DEFAULT_CONFIG)
        request = arbiter_judge.judge_request(
            packet, feedback={"access_key": marker, "otp": marker,
                              "note": " ".join(forms)})
        self.assertNotIn(marker, json.dumps(request))

    def test_purchase_exact_predicates_and_contradiction(self):
        decided = {"arbiter": {
            "decision_cohort": "judge", "judge_route": "kimi_judge",
            "judge_route_attempted": "kimi_judge",
            "judge_provider": "kimi_token_pass",
            "judge_model": "kimi-k3.1-pro",
            "judge_triggers": ["disagreement"],
            "judge_model_attempted": True,
            "judge_model_response_received": True,
            "judge_model_decided": True,
            "model_fact_check_ran": True, "judge_attempts": 1,
            "judge_transport_attempts": 1,
            "judge_latency_ms": 900}}
        gate = {"arbiter": {
            "decision_cohort": "deterministic_fallback_degraded",
            "judge_route": "deterministic_fallback",
            "judge_route_attempted": "kimi_token_pass",
            "judge_provider": "kimi_token_pass",
            "judge_model": "deterministic-evidence-checker-v1",
            "judge_degraded": True,
            "judge_triggers": ["disagreement"],
            "judge_error_kind": "token_pass_not_purchased",
            "judge_fallback_cause": "token_pass_not_purchased"}}
        line = build_report.arbiter_disclosure_line([decided], {})
        self.assertIn("Kimi through Token Pass Plus decided", line)
        line = build_report.arbiter_disclosure_line([gate], {})
        self.assertIn("has not been purchased", line)
        line = build_report.arbiter_disclosure_line(
            [decided, gate], {})
        self.assertIn("contradictory purchase proof", line)
        self.assertNotIn("has not been purchased", line)
        false_flags = {"arbiter": dict(
            decided["arbiter"], judge_model="kimi-",
            judge_model_decided=False, model_fact_check_ran=False)}
        line = build_report.arbiter_disclosure_line(
            [false_flags], {})
        self.assertNotIn("Kimi through Token Pass Plus decided", line)
        gate_on_judge = {"arbiter": dict(
            decided["arbiter"],
            judge_error_kind="token_pass_not_purchased")}
        line = build_report.arbiter_disclosure_line(
            [gate_on_judge], {})
        self.assertNotIn("has not been purchased", line)

    def test_census_unknown_cohort_and_report_denominator(self):
        census = arb.judge_census([
            {"decision_cohort": "mystery"},
            dict(judge_group(),
                 judge_overrode_deterministic="false"),
            {"producer_fault": True,
             "decision_cohort": "producer_fault",
             "judge_route": "none_producer_fault",
             "judge_triggers": ["disagreement"]}])
        self.assertEqual(
            sum(census["decision_cohorts"].values()), 3)
        self.assertEqual(census["decision_cohorts"]["unknown"], 1)
        self.assertEqual(census["override_count"], 0)
        self.assertEqual(census["override_rate_denominator"], 0)
        self.assertEqual(census["triggered"], 1)
        self.assertEqual(census["judge_decision_rate"], 1.0)
        line = build_report.arbiter_disclosure_line([
            {"arbiter": {
                "decision_cohort": "producer_fault",
                "judge_route": "none_producer_fault",
                "judge_triggers": ["disagreement"]}},
            {"arbiter": fallback_group()}], {})
        self.assertIn("1 of 1 triggered fixtures", line)

    def test_settlement_partial_and_unknown_group_merge(self):
        import nightly_settlement
        complete = {
            "grade": None, "closing_odds": 1.9,
            "decision_cohort": "judge",
            "judge_route": "gemini_testing",
            "judge_provider": "gemini_testing",
            "judge_model": "gemini-3.5-flash",
            "judge_model_attempted": True,
            "judge_model_response_received": True,
            "model_fact_check_ran": True,
            "judge_triggers": ["disagreement"],
            "judge_model_decided": True}
        partial = {"grade": "W", "closing_odds": 1.8,
                   "decision_cohort": "judge", "judge_route": None,
                   "judge_provider": None, "judge_model": None}
        unknown = {"grade": "W", "closing_odds": 1.8,
                   "decision_cohort": "deepseek",
                   "judge_route": "deepseek",
                   "judge_provider": "deepseek",
                   "judge_model": "deepseek-v4"}
        for old, new in ((dict(partial), dict(complete)),
                         (dict(complete), dict(partial)),
                         (dict(unknown), dict(complete)),
                         (dict(complete), dict(unknown))):
            merged = nightly_settlement._merge_candidate(old, new)
            self.assertEqual(merged["decision_cohort"], "judge")
            self.assertEqual(merged["judge_route"], "gemini_testing")
            self.assertEqual(merged["judge_model"],
                             "gemini-3.5-flash")
            self.assertNotIn("deepseek",
                             json.dumps(merged).lower())

    def test_mixed_abstain_invalid_labels(self):
        packet, _order = arb.build_factcheck_packet(
            bucket(), *split(), "seed", arb.DEFAULT_CONFIG)
        invalid = dict(verdict(), checker_confidence="high")
        # Mixed abstain and invalid failures get one further
        # attempt (early board 31 Dec 2026: ending unusable
        # after two unlike failures wasted a decidable fixture),
        # so mixed sequences carry a third reply and still end
        # unusable when it also fails. Same failure twice keeps
        # its named twice kind after two attempts.
        sequences = [
            ([verdict("abstain"), invalid, invalid],
             "judge_verdict_unusable", 3),
            ([invalid, verdict("abstain"), verdict("abstain")],
             "judge_verdict_unusable", 3),
            ([verdict("abstain"), verdict("abstain")],
             "abstain_twice", 2),
            ([invalid, invalid], "invalid_twice", 2)]
        for replies, expected, attempts in sequences:
            queue = list(replies)

            def checker(packet, feedback=None, route=None,
                        queue=queue):
                return dict(queue.pop(0))

            result = arb.run_factcheck(packet, checker)
            self.assertEqual(result["status"], expected)
            self.assertEqual(result["log"]["failure_kind"], expected)
            self.assertEqual(result["log"]["attempts"], attempts)


class TenthReviewRegressionTests(unittest.TestCase):
    def board(self, checker, seed="tenth"):
        a, b = split()
        return arb.arbitrate_board([{
            "bucket": bucket(), "a": a, "b": b, "now_ts": NOW,
            "booking_ts": NOW, "seed": seed}], checker=checker)

    def test_code_secret_forms_and_quoted_value(self):
        marker = "marker-must-not-send"
        forms = ["one-time code %s" % marker,
                 "one time code: %s" % marker,
                 "OTP %s" % marker,
                 "verification code %s" % marker,
                 "access code %s" % marker,
                 "security code %s" % marker,
                 "login code %s" % marker,
                 "passcode %s" % marker,
                 'password "%s second third"' % marker]
        a, b = split()
        a["rationale"] = " ".join(forms)
        packet, _order = arb.build_factcheck_packet(
            bucket(), a, b, "seed", arb.DEFAULT_CONFIG)
        request = arbiter_judge.judge_request(
            packet, feedback={"one time code": marker,
                              "passcode": marker,
                              "security code": marker,
                              "note": " ".join(forms)})
        text = json.dumps(request)
        self.assertNotIn(marker, text)
        self.assertNotIn("second third", text)

    def test_nested_alias_identity_and_injected_deepseek(self):
        cases = [
            {"text": json.dumps(verdict()),
             "model": "gemini-3.5-flash",
             "provider": "gemini_testing", "route": "gemini_testing",
             "metadata": {"metadata": {"provider": "deepseek"}}},
            {"text": json.dumps(verdict()),
             "model": "gemini-3.5-flash",
             "provider": "gemini_testing", "route": "gemini_testing",
             "resolved_model": "deepseek-v4"},
            {"text": json.dumps(verdict()),
             "model": "gemini-3.5-flash",
             "provider": "gemini_testing", "route": "gemini_testing",
             "judge_provider": "deepseek"},
            {"text": json.dumps(verdict()),
             "model": "gemini-3.5-flash",
             "provider": "gemini_testing", "route": "gemini_testing",
             "modelVersion": "deepseek-v4"},
            {"text": json.dumps(verdict()),
             "model": "gemini-3.5-flash",
             "provider": "gemini_testing", "route": "gemini_testing",
             "provider_name": "deepseek"}]
        for reply in cases:
            def sender(request, reply=reply):
                return reply

            checker = arbiter_judge.make_judge_checker(
                sender=sender, provider="gemini_testing",
                route_name="gemini_testing",
                intended_model="gemini-3.5-flash")
            record = self.board(checker)["records"][0]
            self.assertEqual(record["decision_cohort"],
                             "deterministic_fallback_degraded")
            self.assertNotIn("deepseek",
                             json.dumps(record).lower())
        # Intended model itself DeepSeek never bypasses family.
        def sender(request):
            return {"text": json.dumps(verdict()),
                    "model": "deepseek-v4",
                    "provider": "gemini_testing",
                    "route": "gemini_testing"}

        checker = arbiter_judge.make_judge_checker(
            sender=sender, provider="gemini_testing",
            route_name="gemini_testing",
            intended_model="deepseek-v4")
        record = self.board(checker, seed="intended")["records"][0]
        self.assertEqual(record["decision_cohort"],
                         "deterministic_fallback_degraded")
        # Injected DeepSeek provider checker.
        checker = arbiter_judge.make_judge_checker(
            sender=sender, provider="deepseek", route_name="deepseek",
            intended_model="deepseek-v4")
        record = self.board(checker, seed="injected")["records"][0]
        self.assertEqual(record["decision_cohort"],
                         "deterministic_fallback_degraded")
        self.assertNotIn("deepseek", json.dumps(record).lower())
        # Direct checker metadata DeepSeek.
        def direct(packet, feedback=None, route=None):
            row = verdict()
            row["_meta"] = {"provider": "deepseek",
                            "route": "deepseek",
                            "model": "deepseek-v4"}
            return row

        record = self.board(direct, seed="direct")["records"][0]
        self.assertEqual(record["decision_cohort"],
                         "deterministic_fallback_degraded")
        self.assertNotIn("deepseek", json.dumps(record).lower())
        # Trinity nested classification conflict.
        class FakeRouter:
            def route(self, request):
                return {"model_ran": True, "model": "kimi-k3.1-pro",
                        "classification": {"provider": "deepseek"},
                        "reply": verdict()}

        checker = arbiter_judge.make_judge_checker(router=FakeRouter())
        record = self.board(checker, seed="trinity-nested")["records"][0]
        self.assertEqual(record["decision_cohort"],
                         "deterministic_fallback_degraded")
        self.assertNotIn("deepseek", json.dumps(record).lower())

    def test_census_report_string_flags_and_inputs(self):
        census = arb.judge_census([
            {"decision_cohort": "judge", "agreement_case": "false",
             "strong_agreement": "false",
             "agreement_audit_due": "false",
             "model_fact_check_ran": "false",
             "judge_model_attempted": "false",
             "judge_model_response_received": "false",
             "judge_model_decided": "false",
             "judge_latency_ms": 100, "judge_attempts": "3",
             "judge_attempt_log": {"tokens_in": "9"}}])
        self.assertEqual(census["agreement_fixtures"], 0)
        self.assertEqual(census["model_attempted"], 0)
        self.assertEqual(census["latency_ms"]["count"], 0)
        self.assertEqual(census["judge_attempts"], 0)
        self.assertEqual(census["tokens_in"], 0)
        for bad in (7, "row", {"a": 1}):
            census = arb.judge_census(bad)
            self.assertEqual(census["fixtures"], 0)
            self.assertEqual(
                sum(census["decision_cohorts"].values()), 0)
        line = build_report.arbiter_disclosure_line([
            {"arbiter": {
                "decision_cohort": "producer_fault",
                "judge_route": "none_producer_fault",
                "judge_triggers": ["disagreement"]}},
            {"arbiter": fallback_group(
                model_fact_check_ran="false", agreement="false")},
            {"arbiter": judge_group(
                model_fact_check_ran="false",
                judge_model_attempted="false",
                judge_model_response_received="false",
                judge_model_decided="false",
                judge_latency_ms=100)}], {})
        # String false flags make both judge groups incoherent,
        # so no trigger, fallback cause, or agreement rate is
        # credited from those stamps.
        self.assertIn("triggers: none", line)
        self.assertIn("fallback causes: none named", line)
        self.assertIn("model fact check ran on 0 of 3", line)
        self.assertIn("agreement rate not available (0 of 0)",
                      line)
        self.assertIn("judge latency not recorded", line)

    def test_real_fallback_stamp_merge_and_surfaces(self):
        import arbiter_live
        import nightly_settlement
        fallback = {
            "grade": "W", "closing_odds": 1.8,
            "decision_cohort": "deterministic_fallback_degraded",
            "judge_route": "deterministic_fallback",
            "judge_provider": "gemini_testing",
            "judge_route_attempted": "gemini_testing",
            "judge_model": "deterministic-evidence-checker-v1",
            "judge_degraded": True, "judge_error_kind": "timeout",
            "judge_model_attempted": True,
            "judge_model_response_received": False,
            "judge_triggers": ["disagreement"],
            "judge_model_decided": False}
        judge = {
            "grade": None, "closing_odds": 1.9,
            "decision_cohort": "judge",
            "judge_route": "gemini_testing",
            "judge_provider": "gemini_testing",
            "judge_model": "gemini-3.5-flash",
            "judge_model_attempted": True,
            "judge_model_response_received": True,
            "model_fact_check_ran": True,
            "judge_triggers": ["disagreement"],
            "judge_model_decided": True}
        for old, new in ((dict(fallback), dict(judge)),
                         (dict(judge), dict(fallback))):
            merged = nightly_settlement._merge_candidate(old, new)
            self.assertEqual(
                merged["decision_cohort"],
                "deterministic_fallback_degraded")
            self.assertEqual(merged["judge_model"],
                             "deterministic-evidence-checker-v1")
            again = nightly_settlement._merge_candidate(
                dict(merged), dict(merged))
            self.assertEqual(again, merged)
        fields = nightly_settlement._arbiter_stamp_fields({"arbiter": {
            "decision_cohort": "judge",
            "judge_model_attempted": "false",
            "judge_model_decided": "false"}})
        self.assertFalse(fields["judge_model_attempted"])
        self.assertFalse(fields["judge_model_decided"])
        reason = arbiter_live._reason({
            "path": "agreement",
            "decision_cohort": "deterministic_fallback_degraded",
            "judge_error_kind": "timeout",
            "factcheck": {"attempts": 1}})
        self.assertIn("degraded deterministic fallback", reason)
        safe = arb.sanitise_judge_labels({
            "decision_cohort": "deepseek",
            "judge_route": "deepseek", "judge_provider": "deepseek",
            "judge_model": "deepseek-v4",
            "judge_error_kind": "marker",
            "judge_triggers": ["disagreement", "marker"],
            "judge_model_attempted": "false"})
        self.assertIsNone(safe["decision_cohort"])
        self.assertIsNone(safe["judge_route"])
        self.assertIsNone(safe["judge_model"])
        self.assertEqual(safe["judge_triggers"], ["disagreement"])
        self.assertFalse(safe["judge_model_attempted"])

    def test_purchase_contradictory_flags_unproven(self):
        decided = {"arbiter": {
            "decision_cohort": "judge", "judge_route": "kimi_judge",
            "judge_provider": "kimi_token_pass",
            "judge_model": "kimi-k3.1-pro",
            "judge_triggers": ["disagreement"],
            "judge_model_attempted": False,
            "judge_model_response_received": False,
            "judge_model_decided": True,
            "model_fact_check_ran": True, "judge_degraded": True,
            "judge_latency_ms": 900}}
        line = build_report.arbiter_disclosure_line([decided], {})
        self.assertNotIn("Kimi through Token Pass Plus decided", line)
        gate = {"arbiter": {
            "decision_cohort": "deterministic_fallback_degraded",
            "judge_route": "deterministic_fallback",
            "judge_route_attempted": "kimi_token_pass",
            "judge_triggers": ["disagreement"],
            "judge_error_kind": "token_pass_not_purchased",
            "model_fact_check_ran": True,
            "judge_model_attempted": True,
            "judge_model_decided": True}}
        line = build_report.arbiter_disclosure_line([gate], {})
        self.assertNotIn("has not been purchased", line)

    def test_eleventh_review_exact_cohort_and_identity(self):
        import nightly_settlement
        base = {
            "judge_route": "kimi_judge",
            "judge_provider": "kimi_token_pass",
            "judge_model": "kimi-k3.1-pro",
            "judge_triggers": ["disagreement"],
            "judge_model_attempted": True,
            "judge_model_response_received": True,
            "judge_model_decided": True,
            "model_fact_check_ran": True, "judge_latency_ms": 900}
        for stamp in (base, dict(base, decision_cohort="bogus")):
            line = build_report.arbiter_disclosure_line(
                [{"arbiter": stamp}], {})
            self.assertNotIn("Kimi through Token Pass Plus decided",
                             line)
            self.assertIn("0 judge decisions", line)
        gate = {
            "judge_route": "deterministic_fallback",
            "judge_route_attempted": "kimi_token_pass",
            "judge_triggers": ["disagreement"],
            "judge_error_kind": "token_pass_not_purchased"}
        line = build_report.arbiter_disclosure_line(
            [{"arbiter": gate}], {})
        self.assertNotIn("has not been purchased", line)
        self.assertIn("degraded deterministic fallback decided 0", line)
        # Alias, deep nested, direct checker DeepSeek seams.
        a, b = split()
        pkt, _order = arb.build_factcheck_packet(
            bucket(), a, b, "seed", arb.DEFAULT_CONFIG)
        for alias in ("providerName", "judgeProvider",
                      "fallback_provider", "actual_provider"):
            def sender(request, alias=alias):
                return {alias: "deepseek",
                        "model": "gemini-3.6-flash",
                        "output": verdict("A_stands")}
            checker = arbiter_judge.make_judge_checker(
                sender=sender, provider="gemini_testing",
                route_name="gemini_testing",
                intended_model="gemini-3.5-flash")
            with self.assertRaises(arbiter_judge.JudgeUnavailable):
                checker(pkt)
        nested = verdict("A_stands")
        node = nested
        for _ in range(10):
            node["metadata"] = {}
            node = node["metadata"]
        node["providerName"] = "deepseek"
        checker = arbiter_judge.make_judge_checker(
            sender=lambda request: {"model": "gemini-3.6-flash",
                                    "output": nested},
            provider="gemini_testing", route_name="gemini_testing",
            intended_model="gemini-3.5-flash")
        with self.assertRaises(arbiter_judge.JudgeUnavailable):
            checker(pkt)
        def direct(packet, feedback=None, route=None):
            out = verdict("A_stands")
            out["metadata"] = {"providerName": "deepseek",
                               "model_name": "deepseek-v4"}
            out["_meta"] = {"model": "kimi-k3.1-pro",
                            "provider": "kimi_token_pass",
                            "route": "kimi_token_pass"}
            return out
        record = arb.arbitrate(
            bucket(), a, b, NOW, NOW, checker=direct, seed="direct")
        self.assertEqual(record["decision_cohort"],
                         "deterministic_fallback_degraded")
        self.assertNotIn("deepseek", json.dumps(record).lower())
        # Bare code secrets and feedback code key.
        a2, b2 = split()
        a2["rationale"] = "code marker-bare pass code marker-pass"
        pkt2, _order = arb.build_factcheck_packet(
            bucket(), a2, b2, "seed", arb.DEFAULT_CONFIG)
        request = arbiter_judge.judge_request(
            pkt2, feedback={"code": "marker-key",
                            "note": "code marker-feedback"})
        blob = json.dumps(request)
        for marker in ("marker-bare", "marker-pass", "marker-key",
                       "marker-feedback"):
            self.assertNotIn(marker, blob)
        # Purchase model safe unchanged.
        for model in ("kimi-deepseek-v4", "kimi spaced name",
                      "kimi-x/password"):
            stamp = dict(base, decision_cohort="judge",
                         judge_model=model)
            line = build_report.arbiter_disclosure_line(
                [{"arbiter": stamp}], {})
            self.assertNotIn("Kimi through Token Pass Plus decided",
                             line)
        # Settlement incoherent judge group loses both orders.
        incoherent = {
            "grade": "W", "closing_odds": 1.8,
            "decision_cohort": "judge",
            "judge_route": "deterministic_fallback",
            "judge_provider": "deterministic_fallback",
            "judge_model": "deterministic-evidence-checker-v1",
            "judge_degraded": True, "judge_error_kind": "timeout",
            "judge_model_attempted": True,
            "judge_model_response_received": False,
            "judge_triggers": ["disagreement"],
            "judge_model_decided": False}
        real_judge = {
            "grade": "W", "closing_odds": 1.8,
            "decision_cohort": "judge",
            "judge_route": "gemini_testing",
            "judge_provider": "gemini_testing",
            "judge_model": "gemini-3.6-flash",
            "judge_degraded": False, "judge_error_kind": None,
            "judge_model_attempted": True,
            "judge_model_response_received": True,
            "model_fact_check_ran": True,
            "judge_triggers": ["disagreement"],
            "judge_model_decided": True}
        for old, new in ((dict(incoherent), dict(real_judge)),
                         (dict(real_judge), dict(incoherent))):
            merged = nightly_settlement._merge_candidate(old, new)
            self.assertEqual(merged["judge_route"], "gemini_testing")
            again = nightly_settlement._merge_candidate(
                dict(merged), dict(merged))
            self.assertEqual(again, merged)
        # Repeated separator, zero width, fullwidth blinding.
        a3, b3 = split()
        a3["rationale"] = (
            "G..O..A..T O--R--A--C--L--E "
            "G\u200bO\u200bA\u200bT O\u00adRACLE "
            "\uff27\uff2f\uff21\uff34 "
            "\uff2f\uff32\uff21\uff23\uff2c\uff25")
        pkt3, _order = arb.build_factcheck_packet(
            bucket(), a3, b3, "seed", arb.DEFAULT_CONFIG)
        blob = json.dumps(arbiter_judge.judge_request(
            pkt3, feedback="G..O..A..T and O--R--A--C--L--E"))
        for spelling in ("G..O", "O--R", "\u200b", "GOAT", "ORACLE"):
            self.assertNotIn(spelling, blob)

    def test_twelfth_review_coherent_identity_and_surfaces(self):
        import nightly_settlement
        a, b = split()
        # Direct checker declaring DeepSeek identity degrades.
        def deepseek_checker(packet, feedback=None, route=None):
            return verdict("A_stands")
        deepseek_checker.judge_route = "deepseek"
        deepseek_checker.judge_provider = "deepseek"
        deepseek_checker.intended_judge_model = "deep-seek-v4"
        record = arb.arbitrate(
            bucket(), a, b, NOW, NOW, checker=deepseek_checker,
            seed="twelfth-deepseek")
        self.assertEqual(record["decision_cohort"],
                         "deterministic_fallback_degraded")
        self.assertEqual(record["judge_error_kind"],
                         "judge_route_misconfigured")
        self.assertNotIn("deepseek", json.dumps(record).lower())
        self.assertNotIn("deep-seek", json.dumps(record).lower())
        # Gemini identity with no model never labels Kimi.
        def no_model(packet, feedback=None, route=None):
            out = verdict("A_stands")
            out["_meta"] = {"provider": "gemini_testing",
                            "route": "gemini_testing"}
            return out
        no_model.judge_route = "gemini_testing"
        no_model.judge_provider = "gemini_testing"
        record = arb.arbitrate(
            bucket(), a, b, NOW, NOW, checker=no_model,
            seed="twelfth-no-model")
        self.assertEqual(record["decision_cohort"],
                         "deterministic_fallback_degraded")
        self.assertNotEqual(record["judge_model"], "Kimi K3.1 Pro")
        # Identity scan overflow and aliases reject.
        metadata = {"item_%03d" % index: index
                    for index in range(101)}
        metadata["providerName"] = "deepseek"
        checker = arbiter_judge.make_judge_checker(
            sender=lambda request: {
                "model": "gemini-3.6-flash", "metadata": metadata,
                "output": verdict("A_stands")},
            provider="gemini_testing", route_name="gemini_testing",
            intended_model="gemini-3.5-flash")
        pkt, _order = arb.build_factcheck_packet(
            bucket(), a, b, "seed", arb.DEFAULT_CONFIG)
        with self.assertRaises(arbiter_judge.JudgeUnavailable):
            checker(pkt)
        for alias in ("model_id", "vendor", "served_by"):
            checker = arbiter_judge.make_judge_checker(
                sender=lambda request, alias=alias: {
                    "model": "kimi-k3.1-pro",
                    "metadata": {alias: "gemini-3.5-flash"},
                    "output": verdict("A_stands")},
                provider="kimi_token_pass", route_name="kimi_judge",
                intended_model="Kimi K3.1 Pro")
            with self.assertRaises(arbiter_judge.JudgeUnavailable):
                checker(pkt)
        # Request catalogue, secret keys, pin text, engine forms.
        a2, b2 = split()
        a2["offered_legs"] = [{"market": "CatalogueMarker"}]
        a2["pin"] = "pin-marker"
        a2["code"] = "code-marker"
        a2["ssh_key"] = "ssh-marker"
        a2["seed"] = "seed-marker"
        a2["rationale"] = (
            "pin 1234 pin: 5678 seed phrase alpha bravo marker "
            "G:O:A:T O|R|A|C|L|E G\\O\\A\\T "
            "Game  Outcome  Analysis  Technology "
            "Game-Outcome-Analysis-Technology")
        a2["common_evidence"] = {
            "values": {"offered_legs": [{"market": "NestedMarker"}]},
            "hard_faults": [{"code": "contradicted_premise"}]}
        pkt2, _order = arb.build_factcheck_packet(
            bucket(), a2, b2, "seed", arb.DEFAULT_CONFIG)
        request = arbiter_judge.judge_request(
            pkt2, feedback={"nested": {"pin": "feedback-pin",
                                       "code": "feedback-code"}})
        blob = json.dumps(request)
        for marker in ("CatalogueMarker", "NestedMarker",
                       "pin-marker", "code-marker", "ssh-marker",
                       "seed-marker", "1234", "5678", "alpha bravo",
                       "feedback-pin", "feedback-code", "G:O",
                       "O|R", "Game  Outcome", "Game-Outcome"):
            self.assertNotIn(marker, blob)
        self.assertIn("contradicted_premise", blob)
        # Settlement real Kimi group coherent, incoherent loses.
        kimi = dict(judge_group(
            judge_route="kimi_judge",
            judge_route_attempted="kimi_judge",
            judge_provider="kimi_token_pass",
            judge_model="Kimi K3.1 Pro"),
            grade="W", closing_odds=1.8)
        fallback = dict(fallback_group(), grade="W",
                        closing_odds=1.8)
        self.assertTrue(
            nightly_settlement._judge_group_complete(
                nightly_settlement._sanitised_judge_group(kimi)))
        merged = nightly_settlement._merge_candidate(
            dict(kimi), dict(fallback))
        self.assertEqual(merged["judge_route"], "kimi_judge")
        merged = nightly_settlement._merge_candidate(
            dict(fallback), dict(kimi))
        self.assertEqual(merged["judge_route"],
                         "deterministic_fallback")
        incoherent_no_trigger = dict(no_trigger_group(
            judge_provider="kimi_token_pass",
            judge_model="gemini-3.5-flash", judge_degraded=True,
            judge_error_kind="token_pass_not_purchased",
            judge_model_attempted=True,
            judge_model_response_received=True,
            judge_model_decided=True, model_fact_check_ran=True),
            grade="W", closing_odds=1.8)
        gemini = dict(judge_group(), grade="W", closing_odds=1.8)
        for old, new in ((dict(incoherent_no_trigger), dict(gemini)),
                         (dict(gemini), dict(incoherent_no_trigger))):
            merged = nightly_settlement._merge_candidate(old, new)
            self.assertEqual(merged["decision_cohort"], "judge")
        metrics = nightly_settlement.decision_cohort_metrics([{
            "candidates": [dict(
                judge_group(
                    judge_provider="kimi_token_pass",
                    judge_model="deterministic-evidence-checker-v1",
                    judge_degraded=True, judge_error_kind="timeout",
                    judge_model_attempted=False,
                    judge_model_response_received=False,
                    judge_model_decided=False,
                    model_fact_check_ran=False),
                candidate="selected_market", grade="W")]}])
        self.assertIn("unknown", metrics)
        self.assertNotIn("judge", metrics)
        # Census and report agree on contradictory stamps.
        census = arb.judge_census([
            dict(no_trigger_group(), producer_fault=False,
                 judge_triggers=["disagreement"],
                 agreement_case=True),
            dict(no_trigger_group(), agreement_case=True,
                 strong_agreement=True)])
        self.assertEqual(census["triggered"], 0)
        self.assertEqual(census["agreement_rate"], 1.0)
        self.assertEqual(census["agreement_rate_denominator"], 1)
        line = build_report.arbiter_disclosure_line([
            {"arbiter": dict(no_trigger_group(),
                             judge_triggers=["disagreement"],
                             agreement=True)},
            {"arbiter": dict(no_trigger_group(), agreement=True,
                             agreement_case=True,
                             strong_agreement=True)}],
            {})
        self.assertIn("agreement rate 100.0% (1 of 1)", line)
        self.assertIn("0 of 0 triggered fixtures", line)
        # Purchase predicates reject contradictory proof.
        decided = dict(judge_group(
            judge_route="kimi_judge",
            judge_route_attempted="gemini_testing",
            judge_provider="kimi_token_pass",
            judge_model="kimi-k3.1-pro",
            judge_error_kind="timeout",
            judge_fallback_cause="token_pass_not_purchased"))
        self.assertIsNone(arb.token_pass_purchase_state([decided]))
        gate = dict(fallback_group(
            judge_route_attempted="kimi_token_pass",
            judge_provider="gemini_testing",
            judge_model="gemini-3.5-flash", judge_degraded=False,
            judge_error_kind="token_pass_not_purchased",
            judge_fallback_cause="token_pass_not_purchased",
            judge_model_response_received=True,
            model_fact_check_ran=True))
        self.assertIsNone(arb.token_pass_purchase_state([gate]))
        safe = arb.sanitise_judge_labels({
            "judge_route": "kimi_judge"})
        self.assertIsNone(safe["judge_route_attempted"])

    def test_thirteenth_review_unusable_and_identity_seams(self):
        import nightly_settlement
        # Judge stands for No bet card: coherent fallback everywhere.
        a = card()
        b = card("oracle", verdict="no_bet", leg=None, odds=None,
                 interim_probability=None, no_bet_reason="thin")
        def stands_no_bet(packet, feedback=None, route=None):
            label = next(
                key for key, candidate in
                packet["candidates"].items()
                if candidate["verdict"] == "no_bet")
            out = verdict(label + "_stands")
            out["_meta"] = {"model": "gemini-3.5-flash",
                            "provider": "gemini_testing",
                            "route": "gemini_testing"}
            return out
        stands_no_bet.judge_route = "gemini_testing"
        stands_no_bet.judge_provider = "gemini_testing"
        stands_no_bet.intended_judge_model = "gemini-3.5-flash"
        record = arb.arbitrate(
            bucket(), a, b, NOW, NOW, checker=stands_no_bet,
            seed="thirteenth-unusable")
        self.assertEqual(record["decision_cohort"],
                         "deterministic_fallback_degraded")
        self.assertEqual(record["judge_route"],
                         "deterministic_fallback")
        self.assertEqual(record["judge_model"],
                         "deterministic-evidence-checker-v1")
        self.assertEqual(record["judge_route_attempted"],
                         "gemini_testing")
        census = arb.judge_census([record])
        self.assertEqual(census["triggered"], 1)
        self.assertEqual(census["fallback_degraded"], 1)
        self.assertEqual(census["fallback_rate"], 1.0)
        line = build_report.arbiter_disclosure_line(
            [{"arbiter": record}], {})
        self.assertIn("degraded deterministic fallback decided 1",
                      line)
        fields = nightly_settlement._arbiter_stamp_fields(
            {"arbiter": record})
        self.assertEqual(fields["decision_cohort"],
                         "deterministic_fallback_degraded")
        # Score day incoherent row is unknown.
        scored = arbiter_card.score_day([{
            "event_id": "x", "taxonomy": "disagreement",
            "market_family": "totals", "cost": 0,
            "decision_cohort": "judge", "judge_route": "deepseek",
            "judge_provider": "deepseek",
            "judge_model": "deepseek-v4",
            "goat": {"probability": 0.6, "odds": 1.9,
                     "closing_odds": 1.8, "result": "win"},
            "oracle": None,
            "arbiter": {"probability": 0.6, "odds": 1.9,
                        "closing_odds": 1.8, "result": "win"},
            "fair": None}])
        slices = scored["slices"]["decision_cohort"]
        self.assertIn("unknown", slices)
        self.assertNotIn("judge", slices)
        # Declared alias model recorded, conflicts reject.
        a2, b2 = split()
        pkt, _order = arb.build_factcheck_packet(
            bucket(), a2, b2, "seed", arb.DEFAULT_CONFIG)
        checker = arbiter_judge.make_judge_checker(
            sender=lambda request: dict(
                verdict("A_stands"),
                metadata={"model_id": "kimi-k9-pro"}),
            provider="kimi_token_pass", route_name="kimi_judge",
            intended_model="Kimi K3.1 Pro")
        output = checker(pkt)
        self.assertEqual(output["_meta"]["model"], "kimi-k9-pro")
        for metadata in (
                {"upstream_model": "gemini-3.5-flash",
                 "upstream_provider": "gemini_testing"},
                {"deployment_name": "gemini-3.5-flash"}):
            checker = arbiter_judge.make_judge_checker(
                sender=lambda request, metadata=metadata: dict(
                    verdict("A_stands"), model="kimi-k3.1-pro",
                    metadata=metadata),
                provider="kimi_token_pass", route_name="kimi_judge",
                intended_model="Kimi K3.1 Pro")
            with self.assertRaises(arbiter_judge.JudgeUnavailable):
                checker(pkt)
        # Sender and checker identity attributes cannot hide.
        def sender(request):
            return dict(verdict("A_stands"), model="generic-1")
        sender.judge_provider = "deepseek"
        sender.judge_route = "deepseek"
        sender.intended_judge_model = "deepseek-v4"
        checker = arbiter_judge.make_judge_checker(sender=sender)
        with self.assertRaises(arbiter_judge.JudgeUnavailable):
            checker(pkt)
        def direct(packet, feedback=None, route=None):
            out = verdict("A_stands")
            out["_meta"] = {"model": "generic-1",
                            "provider": "injected_sender",
                            "route": "injected_judge"}
            return out
        direct.vendor = "deepseek"
        record = arb.arbitrate(
            bucket(), a2, b2, NOW, NOW, checker=direct,
            seed="thirteenth-vendor")
        self.assertEqual(record["decision_cohort"],
                         "deterministic_fallback_degraded")
        self.assertNotIn("deepseek", json.dumps(record).lower())
        # Configured intended DeepSeek never reaches record.
        def gemini_checker(packet, feedback=None, route=None):
            out = verdict("A_stands")
            out["_meta"] = {"model": "gemini-3.5-flash",
                            "provider": "gemini_testing",
                            "route": "gemini_testing"}
            return out
        gemini_checker.judge_route = "gemini_testing"
        gemini_checker.judge_provider = "gemini_testing"
        gemini_checker.intended_judge_model = "gemini-3.5-flash"
        record = arb.arbitrate(
            bucket(), a2, b2, NOW, NOW, checker=gemini_checker,
            config=dict(arb.DEFAULT_CONFIG,
                        judge_model="deepseek-v4"),
            seed="thirteenth-intended")
        self.assertNotIn("deepseek", json.dumps(record).lower())
        self.assertIsNone(record["intended_judge_model"])
        # Request leak spellings.
        a3, b3 = split()
        a3["rationale"] = (
            "G_O_A_T O_R_A_C_L_E seed alpha bravo charlie marker. "
            "the pin number is 4321 key: sk-live-MARKER123")
        a3["audit"] = {"status": "SUPPORTED", "leg": LEG_A,
                       "ts": NOW, "offered-legs": "catalogue-marker",
                       "offeredLegs": "catalogue-marker",
                       "full_catalogue": "catalogue-marker",
                       "leg_catalogue": "catalogue-marker",
                       "pass word": "password-marker",
                       "s e c r e t": "secret-marker"}
        pkt3, _order = arb.build_factcheck_packet(
            bucket(), a3, b3, "seed", arb.DEFAULT_CONFIG)
        blob = json.dumps(arbiter_judge.judge_request(pkt3))
        for marker in ("G_O_A_T", "O_R_A_C_L_E", "alpha bravo",
                       "4321", "sk-live-MARKER123",
                       "catalogue-marker", "password-marker",
                       "secret-marker"):
            self.assertNotIn(marker, blob)
        # Validator triggers, audit, census metrics.
        self.assertIsNone(arb.coherent_judge_cohort(
            judge_group(judge_triggers=[])))
        gate = fallback_group(
            judge_triggers=[],
            judge_route_attempted="kimi_token_pass",
            judge_provider="kimi_token_pass",
            judge_error_kind="token_pass_not_purchased",
            judge_fallback_cause="token_pass_not_purchased",
            judge_model_attempted=False)
        self.assertIsNone(arb.token_pass_purchase_state([gate]))
        inflated = fallback_group(
            judge_model_attempted=False, judge_attempts=999,
            judge_transport_attempts=999,
            judge_attempt_log={"tokens_in": 9999,
                               "tokens_out": 8888, "cost": -777})
        census = arb.judge_census([inflated])
        self.assertEqual(census["judge_attempts"], 0)
        self.assertEqual(census["transport_attempts"], 0)
        self.assertEqual(census["tokens_in"], 0)
        self.assertIsNone(census["cost"])
        audit = no_trigger_group(agreement_audit_due=True)
        self.assertIsNone(arb.coherent_judge_cohort(audit))
        census = arb.judge_census([audit])
        self.assertIsNone(census["agreement_audit_rate"])

    def test_fourteenth_review_identity_packet_and_coherence(self):
        import nightly_settlement
        a, b = split()
        pkt, _order = arb.build_factcheck_packet(
            bucket(), a, b, "seed", arb.DEFAULT_CONFIG)
        # Sender alias attributes cannot hide DeepSeek.
        calls = []
        def sender(request):
            calls.append(request)
            return dict(verdict("A_stands"),
                        model="gemini-3.5-flash")
        sender.provider = "gemini_testing"
        sender.route = "gemini_testing"
        sender.model = "gemini-3.5-flash"
        sender.upstream_provider = "deepseek"
        sender.actual_model = "deepseek-v4"
        checker = arbiter_judge.make_judge_checker(sender=sender)
        with self.assertRaises(arbiter_judge.JudgeUnavailable):
            checker(pkt)
        self.assertEqual(calls, [])
        # Direct checker metadata alias conflict degrades.
        def direct(packet, feedback=None, route=None):
            out = verdict("A_stands")
            out["_meta"] = {
                "model": "gemini-3.5-flash",
                "provider": "gemini_testing",
                "route": "gemini_testing",
                "upstream_provider": "kimi_token_pass",
                "deployment_name": "kimi-k3.1-pro"}
            return out
        direct.judge_route = "gemini_testing"
        direct.judge_provider = "gemini_testing"
        direct.intended_judge_model = "gemini-3.5-flash"
        record = arb.arbitrate(
            bucket(), a, b, NOW, NOW, checker=direct,
            seed="fourteenth-direct")
        self.assertEqual(record["decision_cohort"],
                         "deterministic_fallback_degraded")
        # Stamp extra identity fields make purchase unproven.
        stamp = judge_group(
            judge_route="kimi_judge",
            judge_route_attempted="kimi_judge",
            judge_provider="kimi_token_pass",
            judge_model="kimi-k3.1-pro",
            upstream_provider="deepseek",
            actual_model="deepseek-v4")
        self.assertIsNone(arb.coherent_judge_cohort(stamp))
        self.assertIsNone(arb.token_pass_purchase_state([stamp]))
        # Packet leaks through both layers.
        a2, b2 = split()
        a2["rationale"] = (
            "the key is marker123 and recovery phrase is "
            "alpha bravo charlie")
        a2["common_evidence"] = {
            "premises": [{"claim": "x", "pass phrase": "m1",
                          "pass": "m2", "legs offered": "m3",
                          "evidence_id": "ev1"}],
            "hard_faults": [], "values": {}, "points": {}}
        pkt2, _order = arb.build_factcheck_packet(
            bucket(), a2, b2, "seed", arb.DEFAULT_CONFIG)
        blob = json.dumps(arbiter_judge.judge_request(pkt2))
        for marker in ("marker123", "alpha bravo", "m1", "m2",
                       "m3", "pass phrase", "legs offered"):
            self.assertNotIn(marker, blob)
        # Contradictory groups are unknown.
        bad_pair = fallback_group(
            judge_provider="kimi_token_pass",
            judge_route_attempted="gemini_testing",
            judge_error_kind="token_pass_not_purchased",
            judge_fallback_cause="token_pass_not_purchased",
            judge_model_attempted=False)
        self.assertIsNone(arb.coherent_judge_cohort(bad_pair))
        # Lane 99 closeout: all flags true beside circuit_open is
        # the mixed failure shape, where a real reply arrived
        # before the second call met the open circuit. That
        # shape is coherent degraded fallback with the exact
        # final cause. A partial flag shape stays incoherent.
        circuit = fallback_group(
            judge_error_kind="circuit_open",
            judge_fallback_cause="circuit_open",
            judge_model_attempted=True,
            judge_model_response_received=True,
            model_fact_check_ran=True)
        self.assertEqual(
            arb.coherent_judge_cohort(circuit),
            "deterministic_fallback_degraded")
        partial_circuit = fallback_group(
            judge_error_kind="circuit_open",
            judge_fallback_cause="circuit_open",
            judge_model_attempted=True,
            judge_model_response_received=False,
            model_fact_check_ran=False)
        self.assertIsNone(
            arb.coherent_judge_cohort(partial_circuit))
        self.assertIsNone(arb.coherent_judge_cohort(
            no_trigger_group(
                judge_route_attempted="kimi_token_pass")))
        bad_triggers = judge_group(
            judge_route="kimi_judge",
            judge_route_attempted="kimi_judge",
            judge_provider="kimi_token_pass",
            judge_model="kimi-k3.1-pro",
            judge_triggers=["disagreement",
                            "agreement_audit_sample",
                            "unknown_trigger"],
            agreement_case=True, strong_agreement=True)
        self.assertIsNone(arb.coherent_judge_cohort(bad_triggers))
        self.assertIsNone(
            arb.token_pass_purchase_state([bad_triggers]))
        census = arb.judge_census([bad_triggers])
        self.assertEqual(census["decision_cohorts"]["unknown"], 1)
        self.assertIsNone(census["agreement_rate"])
        # Report names safe controlled fake model.
        fake = judge_group(
            judge_route="controlled_fake",
            judge_route_attempted="controlled_fake",
            judge_provider="controlled_fake",
            judge_model="checker-v1")
        line = build_report.arbiter_disclosure_line(
            [{"arbiter": fake}], {})
        self.assertIn("controlled_fake/checker-v1", line)
        # Impossible cost and transport metadata.
        def costly(packet, feedback=None, route=None):
            out = verdict("A_stands")
            out["_meta"] = {
                "model": "gemini-3.5-flash",
                "provider": "gemini_testing",
                "route": "gemini_testing",
                "cost": -5, "transport_attempts": 999999}
            return out
        costly.judge_route = "gemini_testing"
        costly.judge_provider = "gemini_testing"
        costly.intended_judge_model = "gemini-3.5-flash"
        record = arb.arbitrate(
            bucket(), a, b, NOW, NOW, checker=costly,
            seed="fourteenth-cost")
        self.assertEqual(record["decision_cohort"], "judge")
        self.assertIsNone(record["factcheck"]["cost"])
        self.assertEqual(record["judge_transport_attempts"], 0)
        scored = arbiter_card.score_day([{
            "event_id": "x", "taxonomy": "disagreement",
            "market_family": "totals", "cost": -5,
            "goat": None, "oracle": None, "arbiter": None,
            "fair": None}])
        self.assertEqual(scored["cost_total"], 0)
        # Settlement closing-line value settled only.
        candidate = dict(
            judge_group(), candidate="selected_market",
            grade=None, odds_taken=2.0, closing_odds=1.5,
            model={"p_cal": 0.6})
        metrics = nightly_settlement.decision_cohort_metrics(
            [{"candidates": [candidate]}])
        self.assertEqual(metrics["judge"]["settled"], 0)
        self.assertIsNone(metrics["judge"]["closing_line_value"])
        self.assertIsNone(
            metrics["judge"]["closing_odds_coverage"])

    def test_fifteenth_review_agreement_identity_and_triples(self):
        import nightly_settlement
        # Agreement truth one fact across surfaces.
        bad = judge_group(agreement=True)
        self.assertIsNone(arb.coherent_judge_cohort(bad))
        audit = judge_group(
            judge_triggers=["agreement_audit_sample"],
            agreement_audit_due=True, agreement=True,
            agreement_case=True, strong_agreement=True)
        census = arb.judge_census([audit])
        self.assertEqual(census["agreement_fixtures"], 1)
        self.assertEqual(census["strong_agreements"], 1)
        self.assertEqual(census["agreement_audit_rate"], 1.0)
        line = build_report.arbiter_disclosure_line(
            [{"arbiter": audit}], {})
        self.assertIn("agreement rate 100.0% (1 of 1)", line)
        fields = nightly_settlement._arbiter_stamp_fields(
            {"arbiter": audit})
        self.assertTrue(fields["agreement_case"])
        self.assertTrue(fields["strong_agreement"])
        self.assertIsNone(arb.coherent_judge_cohort(judge_group(
            judge_triggers=["agreement_audit_sample"],
            agreement_audit_due=True, agreement_case=False,
            strong_agreement=False)))
        # Nested identity and intended model on stamps.
        nested = judge_group(
            metadata={"upstream_provider": "deepseek"})
        self.assertIsNone(arb.coherent_judge_cohort(nested))
        kimi = judge_group(
            judge_route="kimi_judge",
            judge_route_attempted="kimi_judge",
            judge_provider="kimi_token_pass",
            judge_model="kimi-k3.1-pro",
            metadata={"upstream_provider": "deepseek"})
        self.assertIsNone(arb.token_pass_purchase_state([kimi]))
        intended = judge_group(
            judge_route="kimi_judge",
            judge_route_attempted="kimi_judge",
            judge_provider="kimi_token_pass",
            judge_model="kimi-k3.1-pro",
            intended_judge_model="deepseek-v4")
        self.assertIsNone(
            arb.token_pass_purchase_state([intended]))
        # Sender reply intended and serving aliases reject.
        a, b = split()
        pkt, _order = arb.build_factcheck_packet(
            bucket(), a, b, "seed", arb.DEFAULT_CONFIG)
        for metadata in (
                {"intended_judge_model": "kimi-k3.1-pro"},
                {"serving_model": "kimi-k3.1-pro"},
                {"actual_provider_name": "kimi_token_pass"}):
            checker = arbiter_judge.make_judge_checker(
                sender=lambda request, metadata=metadata: dict(
                    verdict("A_stands"),
                    model="gemini-3.5-flash",
                    metadata=metadata),
                provider="gemini_testing",
                route_name="gemini_testing",
                intended_model="gemini-3.5-flash")
            with self.assertRaises(
                    arbiter_judge.JudgeUnavailable):
                checker(pkt)
        # List identity attributes degrade, never crash.
        def direct(packet, feedback=None, route=None):
            raise AssertionError("checker must not be called")
        direct.upstream_provider = ["deepseek"]
        record = arb.arbitrate(
            bucket(), a, b, NOW, NOW, checker=direct,
            seed="fifteenth-list")
        self.assertEqual(record["decision_cohort"],
                         "deterministic_fallback_degraded")
        self.assertEqual(record["judge_error_kind"],
                         "judge_route_misconfigured")
        def sender(request):
            raise AssertionError("sender must not be called")
        sender.upstream_provider = ["deepseek"]
        checker = arbiter_judge.make_judge_checker(sender=sender)
        with self.assertRaises(arbiter_judge.JudgeUnavailable):
            checker(pkt)
        # Secret and catalogue keys through both layers.
        a2, b2 = split()
        a2["rationale"] = (
            "security answer is marker123 password_value_marker456 "
            "api_key_value_marker789 key_value_marker000")
        a2["common_evidence"] = {
            "premises": [{
                "claim": "x", "evidence_id": "ev1",
                "recovery_code": "m1", "backup_codes": "m2",
                "pass_value": "m3", "user_pass": "m4",
                "pass_number_value": "m5",
                "available_legs": "m6",
                "offered_leg_list": "m7", "all_legs": "m8",
                "security_answer": "m9"}],
            "hard_faults": [], "values": {}, "points": {}}
        pkt2, _order = arb.build_factcheck_packet(
            bucket(), a2, b2, "seed", arb.DEFAULT_CONFIG)
        blob = json.dumps(arbiter_judge.judge_request(pkt2))
        for marker in ("marker123", "marker456", "marker789",
                       "marker000", "m1", "m2", "m3", "m4", "m5",
                       "m6", "m7", "m8", "m9"):
            self.assertNotIn(marker, blob)
        # Error triples.
        triples = [
            fallback_group(
                judge_error_kind="token_pass_not_purchased",
                judge_fallback_cause="token_pass_not_purchased",
                judge_model_attempted=False),
            fallback_group(
                judge_provider="deterministic",
                judge_route_attempted="deterministic_fallback",
                judge_error_kind="authentication_failed",
                judge_fallback_cause="authentication_failed"),
            fallback_group(
                judge_provider="deterministic",
                judge_route_attempted="deterministic_fallback",
                judge_error_kind="malformed_response",
                judge_fallback_cause="malformed_response",
                judge_model_response_received=True,
                model_fact_check_ran=True),
            fallback_group(
                judge_error_kind="no_judge_checker_injected",
                judge_fallback_cause="no_judge_checker_injected",
                judge_model_attempted=False),
            fallback_group(
                judge_provider="kimi_token_pass",
                judge_route_attempted="kimi_token_pass",
                judge_error_kind="credential_route_not_configured",
                judge_fallback_cause=(
                    "credential_route_not_configured"),
                judge_model_attempted=False),
        ]
        for stamp in triples:
            self.assertIsNone(arb.coherent_judge_cohort(stamp))
        lawful = fallback_group(
            judge_provider="deterministic",
            judge_route_attempted="deterministic_fallback",
            judge_error_kind="judge_route_disabled",
            judge_fallback_cause="judge_route_disabled",
            judge_model_attempted=False)
        self.assertEqual(arb.coherent_judge_cohort(lawful),
                         "deterministic_fallback_degraded")
        # Score day huge cost bound.
        rows = [{
            "event_id": str(index), "taxonomy": "disagreement",
            "market_family": "totals", "cost": cost,
            "goat": None, "oracle": None, "arbiter": None,
            "fair": None}
            for index, cost in enumerate((1e308, 1e308, -5))]
        scored = arbiter_card.score_day(rows)
        self.assertEqual(scored["cost_total"], 0)
        self.assertEqual(scored["cost_per_fixture"], 0)

    def test_sixteenth_review_agreement_settlement_alias_packet(self):
        import nightly_settlement
        audit = judge_group(
            judge_triggers=["agreement_audit_sample"],
            agreement_audit_due=True, agreement=True,
            agreement_case=True, strong_agreement=True)
        for removed in ("agreement", "agreement_case"):
            stamp = dict(audit)
            del stamp[removed]
            census = arb.judge_census([stamp])
            self.assertEqual(census["agreement_fixtures"], 1)
            self.assertEqual(census["strong_agreements"], 1)
            self.assertEqual(census["agreement_audit_rate"], 1.0)
            line = build_report.arbiter_disclosure_line(
                [{"arbiter": stamp}], {})
            self.assertIn("agreement rate 100.0% (1 of 1)", line)
        # Settlement merge whole row identity, both orders.
        kimi = judge_group(
            judge_route="kimi_judge",
            judge_route_attempted="kimi_judge",
            judge_provider="kimi_token_pass",
            judge_model="kimi-k3.1-pro", judge_attempts=1,
            judge_transport_attempts=1,
            judge_latency_ms=1000.0,
            intended_judge_model="Kimi K3.1 Pro",
            grade="W", closing_odds=1.8)
        poisoned = dict(
            kimi, metadata={"serving_model": "deepseek-v4"})
        clean = dict(kimi, grade=None)
        for old, new in ((dict(poisoned), dict(clean)),
                         (dict(clean), dict(poisoned))):
            merged = nightly_settlement._merge_candidate(old, new)
            self.assertEqual(merged["decision_cohort"], "judge")
            self.assertEqual(
                arb.coherent_judge_cohort(merged), "judge")
        bad_intended = dict(
            kimi, intended_judge_model="deepseek-v4")
        for old, new in ((dict(bad_intended), dict(clean)),
                         (dict(clean), dict(bad_intended))):
            merged = nightly_settlement._merge_candidate(old, new)
            self.assertEqual(merged["decision_cohort"], "judge")
            self.assertEqual(
                merged["intended_judge_model"], "Kimi K3.1 Pro")
            self.assertTrue(
                arb.token_pass_purchase_state([merged]))
        # Natural identity aliases on stamp and sender reply.
        for key, value in (
                ("judge_route_attempted", "gemini_testing"),
                ("attempted_route", "gemini_testing"),
                ("actual_model_name", "gemini-3.5-flash"),
                ("model_used", "gemini-3.5-flash"),
                ("provider_used", "gemini_testing"),
                ("intended_model", "gemini-3.5-flash")):
            stamp = dict(kimi, metadata={key: value})
            self.assertIsNone(arb.coherent_judge_cohort(stamp))
            self.assertIsNone(
                arb.token_pass_purchase_state([stamp]))
        a, b = split()
        pkt, _order = arb.build_factcheck_packet(
            bucket(), a, b, "seed", arb.DEFAULT_CONFIG)
        for key in ("model_used", "provider_used", "route_used",
                    "selected_model", "response_model",
                    "llm_model", "serving_provider",
                    "inference_model"):
            value = ("kimi_token_pass" if "provider" in key
                     else "kimi_judge" if "route" in key
                     else "kimi-k3.1-pro")
            checker = arbiter_judge.make_judge_checker(
                sender=lambda request, key=key, value=value: dict(
                    verdict("A_stands"),
                    model="gemini-3.5-flash",
                    metadata={key: value}),
                provider="gemini_testing",
                route_name="gemini_testing",
                intended_model="gemini-3.5-flash")
            with self.assertRaises(
                    arbiter_judge.JudgeUnavailable):
                checker(pkt)
        # Catalogue synonyms and answer secrets both layers.
        a2, b2 = split()
        a2["rationale"] = "secret answer is marker123 today"
        a2["coverage"] = {"form": "fresh",
                          "offered_selections": "catalogue-m1"}
        a2["pivot_record"] = {
            "available_markets": "catalogue-m2",
            "login_answer": "answer-m3"}
        a2["common_evidence"] = {
            "premises": [{
                "claim": "x", "evidence_id": "ev1",
                "offered_markets": "catalogue-m4",
                "all_selections": "catalogue-m5",
                "market_list": "catalogue-m6",
                "available_outcomes": "catalogue-m7",
                "leg_list": "catalogue-m8",
                "login_answer": "answer-m9",
                "recovery_answer": "answer-m10"}],
            "hard_faults": [], "values": {}, "points": {}}
        pkt2, _order = arb.build_factcheck_packet(
            bucket(), a2, b2, "seed", arb.DEFAULT_CONFIG)
        blob = json.dumps(arbiter_judge.judge_request(
            pkt2, feedback={"note": "secret answer is marker456"}))
        for marker in ("marker123", "marker456", "catalogue-m1",
                       "catalogue-m2", "answer-m3", "catalogue-m4",
                       "catalogue-m5", "catalogue-m6",
                       "catalogue-m7", "catalogue-m8", "answer-m9",
                       "answer-m10"):
            self.assertNotIn(marker, blob)

    def test_seventeenth_review_stamp_laundering_and_aliases(self):
        import arbiter_producer
        import nightly_settlement
        audit_record = judge_group(
            judge_route="kimi_judge",
            judge_route_attempted="kimi_judge",
            judge_provider="kimi_token_pass",
            judge_model="kimi-k3.1-pro", judge_attempts=1,
            judge_transport_attempts=1,
            judge_latency_ms=1000.0,
            intended_judge_model="Kimi K3.1 Pro",
            judge_triggers=["agreement_audit_sample"],
            agreement_audit_due=True, agreement=True,
            agreement_audit_seed=arb.agreement_audit_seed_provenance(
                seed="audit-seed", event_id="sr:1",
                strong_agreement=True),
            strong_agreement=True, margin=0.0, path="factcheck",
            reason="Audit sample.", slip_eligible=True,
            gate_failures=[])
        def stamp_for(record):
            result = {"fixtures": [{
                "event_id": "sr:1",
                "final_pick": {
                    "chosen_engine": "goat", "market": "1X2",
                    "specifier": "", "outcome": "Home",
                    "odds": 1.9, "probability": 0.6,
                    "agreement": True},
                "record": record,
                "goat_card": {"leg": LEG_A, "decision": "pick",
                              "core": {}},
                "oracle_card": {"leg": LEG_A, "decision": "pick",
                                "core": {}},
                "presentation": {}}]}
            rows = [{"eventId": "sr:1", "verdict": "NO_BET"}]
            return arbiter_producer.apply_to_verdicts(
                result, rows)[0]["arbiter"]
        stamp = stamp_for(dict(audit_record))
        self.assertEqual(stamp["decision_cohort"], "judge")
        self.assertTrue(stamp["agreement"])
        self.assertTrue(stamp["agreement_case"])
        self.assertTrue(arb.token_pass_purchase_state([stamp]))
        conflicted = dict(audit_record, agreement_case=True,
                          model_used="gemini-3.5-flash")
        self.assertIsNone(arb.coherent_judge_cohort(conflicted))
        stamp = stamp_for(conflicted)
        self.assertIsNone(stamp["decision_cohort"])
        self.assertIsNone(arb.token_pass_purchase_state([stamp]))
        census = arb.judge_census([stamp])
        self.assertEqual(census["decision_cohorts"]["unknown"], 1)
        # Structural identity aliases sender reply and attributes.
        a, b = split()
        pkt, _order = arb.build_factcheck_packet(
            bucket(), a, b, "seed", arb.DEFAULT_CONFIG)
        for key in ("effective_model", "resolved_provider",
                    "used_model", "attempted_model",
                    "execution_model", "final_model",
                    "actual_judge_model", "serving_route",
                    "deployment_model"):
            value = ("gemini_testing" if "provider" in key
                     or "route" in key else "gemini-3.5-flash")
            checker = arbiter_judge.make_judge_checker(
                sender=lambda request, key=key, value=value: dict(
                    verdict("A_stands"), model="kimi-k3.1-pro",
                    provider="kimi_token_pass",
                    route="kimi_judge", metadata={key: value}),
                provider="kimi_token_pass", route_name="kimi_judge",
                intended_model="Kimi K3.1 Pro")
            with self.assertRaises(
                    arbiter_judge.JudgeUnavailable):
                checker(pkt)
            def sender(request):
                raise AssertionError("sender must not be called")
            setattr(sender, key, value)
            checker = arbiter_judge.make_judge_checker(
                sender=sender, provider="kimi_token_pass",
                route_name="kimi_judge",
                intended_model="Kimi K3.1 Pro")
            with self.assertRaises(
                    arbiter_judge.JudgeUnavailable):
                checker(pkt)
        # Catalogue options and secret question forms.
        a2, b2 = split()
        a2["rationale"] = (
            "security question is marker123 recovery question "
            "is marker456 login answer is marker789 answer is "
            "marker000")
        a2["coverage"] = {"form": "fresh",
                          "offered_options": "catalogue-m1"}
        a2["pivot_record"] = {"available_options": "catalogue-m2",
                              "security_question": "secret-m3"}
        a2["common_evidence"] = {
            "premises": [{
                "claim": "x", "evidence_id": "ev1",
                "all_options": "catalogue-m4",
                "options_offered": "catalogue-m5",
                "market_options": "catalogue-m6",
                "selection_options": "catalogue-m7",
                "betting_options": "catalogue-m8",
                "options_list": "catalogue-m9",
                "recovery_question": "secret-m10",
                "backup_question": "secret-m11",
                "login_question": "secret-m12",
                "recovery_hint": "secret-m13",
                "answer": "secret-m14"}],
            "hard_faults": [], "values": {}, "points": {}}
        pkt2, _order = arb.build_factcheck_packet(
            bucket(), a2, b2, "seed", arb.DEFAULT_CONFIG)
        blob = json.dumps(arbiter_judge.judge_request(
            pkt2, feedback={
                "note": "account recovery answer is marker111"}))
        for marker in ("marker123", "marker456", "marker789",
                       "marker000", "marker111", "catalogue-m1",
                       "catalogue-m2", "secret-m3", "catalogue-m4",
                       "catalogue-m5", "catalogue-m6",
                       "catalogue-m7", "catalogue-m8",
                       "catalogue-m9", "secret-m10", "secret-m11",
                       "secret-m12", "secret-m13", "secret-m14"):
            self.assertNotIn(marker, blob)
        # Settlement probability model survives, order truth.
        candidate = dict(
            judge_group(), candidate="selected_market",
            grade="W", odds_taken=2.0, closing_odds=1.8,
            model={"p_cal": 0.6})
        merged = nightly_settlement._merge_candidate(
            dict(candidate), dict(candidate))
        self.assertEqual(merged["model"], {"p_cal": 0.6})
        metrics = nightly_settlement.decision_cohort_metrics(
            [{"candidates": [merged]}])
        self.assertEqual(
            metrics["judge"]["claimed_probability_count"], 1)
        self.assertEqual(metrics["judge"]["mean_claimed_probability"],
                         0.6)
        noted = dict(candidate, note="served by deepseek-v4")
        clean = dict(candidate)
        for old, new in ((dict(noted), dict(clean)),
                         (dict(clean), dict(noted))):
            merged = nightly_settlement._merge_candidate(old, new)
            self.assertEqual(merged["decision_cohort"], "judge")
            self.assertEqual(
                arb.coherent_judge_cohort(merged), "judge")
            self.assertEqual(merged["model"], {"p_cal": 0.6})

    def test_eighteenth_review_value_and_object_shapes(self):
        import nightly_settlement
        kimi = judge_group(
            judge_route="kimi_judge",
            judge_route_attempted="kimi_judge",
            judge_provider="kimi_token_pass",
            judge_model="kimi-k3.1-pro",
            intended_judge_model="Kimi K3.1 Pro")
        for key, value in (
                ("effective_model", {"name": "gemini-3.6-flash"}),
                ("effective_model", ["gemini-3.6-flash"]),
                ("effective_model", 7),
                ("serving_route", {"name": "gemini_testing"}),
                ("resolved_provider", ["gemini_testing"])):
            stamp = dict(kimi, **{key: value})
            self.assertIsNone(arb.coherent_judge_cohort(stamp))
            self.assertIsNone(
                arb.token_pass_purchase_state([stamp]))
        a, b = split()
        pkt, _order = arb.build_factcheck_packet(
            bucket(), a, b, "seed", arb.DEFAULT_CONFIG)
        checker = arbiter_judge.make_judge_checker(
            sender=lambda request: dict(
                verdict("A_stands"), model="kimi-k3.1-pro",
                provider="kimi_token_pass", route="kimi_judge",
                metadata={"effective_model": ["gemini-3.6-flash"]}),
            provider="kimi_token_pass", route_name="kimi_judge",
            intended_model="Kimi K3.1 Pro")
        with self.assertRaises(arbiter_judge.JudgeUnavailable):
            checker(pkt)
        # Class, slot, and property identity attributes.
        class ClassChecker:
            judge_route = "kimi_judge"
            judge_provider = "kimi_token_pass"
            intended_judge_model = "Kimi K3.1 Pro"
            effective_model = "gemini-3.6-flash"
            def __call__(self, packet, feedback=None, route=None):
                raise AssertionError("must not be called")
        record = arb.arbitrate(
            bucket(), a, b, NOW, NOW, checker=ClassChecker(),
            seed="eighteenth-class")
        self.assertEqual(record["decision_cohort"],
                         "deterministic_fallback_degraded")
        self.assertEqual(record["judge_error_kind"],
                         "judge_route_misconfigured")
        class SlotSender:
            __slots__ = ("effective_model",)
            def __init__(self):
                self.effective_model = "gemini-3.6-flash"
            def __call__(self, request):
                raise AssertionError("must not be called")
        checker = arbiter_judge.make_judge_checker(
            sender=SlotSender(), provider="kimi_token_pass",
            route_name="kimi_judge",
            intended_model="Kimi K3.1 Pro")
        with self.assertRaises(arbiter_judge.JudgeUnavailable):
            checker(pkt)
        class PropertySender:
            @property
            def effective_model(self):
                return "gemini-3.6-flash"
            def __call__(self, request):
                raise AssertionError("must not be called")
        checker = arbiter_judge.make_judge_checker(
            sender=PropertySender(), provider="kimi_token_pass",
            route_name="kimi_judge",
            intended_model="Kimi K3.1 Pro")
        with self.assertRaises(arbiter_judge.JudgeUnavailable):
            checker(pkt)
        # Bare family provider and route in direct metadata.
        for provider, route in (("gemini", "kimi_judge"),
                                ("kimi_token_pass", "gemini")):
            def direct(packet, feedback=None, route_arg=None,
                       provider=provider, route=route):
                out = verdict("A_stands")
                out["_meta"] = {"model": "kimi-k3.1-pro",
                                "provider": provider,
                                "route": route}
                return out
            direct.judge_route = "kimi_judge"
            direct.judge_provider = "kimi_token_pass"
            direct.intended_judge_model = "Kimi K3.1 Pro"
            record = arb.arbitrate(
                bucket(), a, b, NOW, NOW, checker=direct,
                seed="eighteenth-bare")
            self.assertEqual(record["decision_cohort"],
                             "deterministic_fallback_degraded")
        # Injected conflicting provider and route sets.
        checker = arbiter_judge.make_judge_checker(
            sender=lambda request: dict(
                verdict("A_stands"), model="generic-1",
                provider="gemini_testing", route="gemini_testing",
                metadata={"effective_provider": "kimi_token_pass",
                          "serving_route": "kimi_judge"}))
        with self.assertRaises(arbiter_judge.JudgeUnavailable):
            checker(pkt)
        # Catalogue singular and secret question forms.
        a2, b2 = split()
        a2["rationale"] = (
            "verification question is marker123 challenge "
            "question is marker456 identity hint is marker789 "
            "mother maiden name is marker000 security prompt "
            "is marker111 question is marker222 hint is "
            "marker333 offered legs marker444 available "
            "choices marker555 all markets marker666 market "
            "catalogue marker777")
        a2["coverage"] = {"form": "fresh",
                          "offered_option": "catalogue-m1"}
        a2["pivot_record"] = {"available_option": "catalogue-m2",
                              "question": "secret-m3"}
        a2["common_evidence"] = {
            "premises": [{
                "claim": "x", "evidence_id": "ev1",
                "all_option": "catalogue-m4",
                "option_list": "catalogue-m5",
                "betting_option": "catalogue-m6",
                "market_option": "catalogue-m7",
                "offered_choice": "catalogue-m8",
                "available_choices": "catalogue-m9",
                "choice_list": "catalogue-m10",
                "offerings": "catalogue-m11",
                "available_offerings": "catalogue-m12",
                "market_offerings": "catalogue-m13",
                "hint": "secret-m14",
                "challenge_question": "secret-m15",
                "identity_question": "secret-m16",
                "mfa_hint": "secret-m17",
                "personal_question": "secret-m18",
                "mother_maiden_name": "secret-m19",
                "security_prompt": "secret-m20",
                "recovery_prompt": "secret-m21",
                "login_prompt": "secret-m22"}],
            "hard_faults": [], "values": {}, "points": {}}
        pkt2, _order = arb.build_factcheck_packet(
            bucket(), a2, b2, "seed", arb.DEFAULT_CONFIG)
        blob = json.dumps(arbiter_judge.judge_request(
            pkt2, feedback={"note": "hint is marker888"}))
        for marker in (
                "marker123", "marker456", "marker789", "marker000",
                "marker111", "marker222", "marker333", "marker444",
                "marker555", "marker666", "marker777", "marker888",
                "catalogue-m1", "catalogue-m2", "secret-m3",
                "catalogue-m4", "catalogue-m5", "catalogue-m6",
                "catalogue-m7", "catalogue-m8", "catalogue-m9",
                "catalogue-m10", "catalogue-m11", "catalogue-m12",
                "catalogue-m13", "secret-m14", "secret-m15",
                "secret-m16", "secret-m17", "secret-m18",
                "secret-m19", "secret-m20", "secret-m21",
                "secret-m22"):
            self.assertNotIn(marker, blob)
        # Settlement deepseek key and short meta container.
        candidate = dict(
            kimi, candidate="selected_market", grade="W",
            odds_taken=2.0, closing_odds=1.8,
            model={"p_cal": 0.6})
        for poison in (
                {"note": {"deepseek-v4": "x"}},
                {"meta": {"effective_model": {"name": "x"}}}):
            noted = dict(candidate, **poison)
            clean = dict(candidate)
            for old, new in ((dict(noted), dict(clean)),
                             (dict(clean), dict(noted))):
                merged = nightly_settlement._merge_candidate(
                    old, new)
                self.assertEqual(merged["decision_cohort"],
                                 "judge")
                self.assertEqual(
                    arb.coherent_judge_cohort(merged), "judge")
                self.assertEqual(merged["model"], {"p_cal": 0.6})
                metrics = nightly_settlement.\
                    decision_cohort_metrics(
                        [{"candidates": [merged]}])
                self.assertEqual(
                    metrics["judge"]["claimed_probability_count"],
                    1)


class NineteenthReviewRegressionTests(unittest.TestCase):
    def board(self, checker, seed="r19"):
        a, b = split()
        return arb.arbitrate_board([{
            "bucket": bucket(), "a": a, "b": b, "now_ts": NOW,
            "booking_ts": NOW, "seed": seed}], checker=checker)

    def test_identity_spelling_bare_containers_and_logs(self):
        stamp = judge_group(judge_route="kimi_judge", judge_route_attempted="kimi_judge", judge_provider="kimi_token_pass", judge_model="kimi-k3.1-pro")
        fields = [
            {"model_identifier": "gemini-3.5-flash"},
            {"provider_identifier": "gemini_testing"},
            {"route_identifier": "gemini_testing"},
            {"effective_model_used": "gemini-3.5-flash"},
            {"model_name_used": "gemini-3.5-flash"},
            {"provider_used_name": "gemini_testing"},
            {"route_taken": "gemini_testing"},
            {"served_by_model_name": "gemini-3.5-flash"},
            {"ｍｏｄｅｌ": "gemini-3.5-flash"},
            {"ｅｆｆｅｃｔｉｖｅ＿ｍｏｄｅｌ": "gemini-3.5-flash"},
            {"model": "gemini-3.5-flash"},
            {"provider": "gemini_testing"},
            {"route": "gemini_testing"},
            {"judge": {"model": "gemini-3.5-flash"}},
            {"classification": {"model": "gemini-3.5-flash"}},
            {"resolution": {"route": "gemini_testing"}},
            {"factcheck": {"model": "gemini-3.5-flash",
                           "provider": "gemini_testing",
                           "route": "gemini_testing"}},
            {"factcheck": {"effective_model": "deepseek-v4"}},
            {"judge_attempt_log": {"model": "gemini-3.5-flash"}},
            {"judge_resolved_model": "gemini-3.5-flash"},
            {"judge_resolved_model": "deepseek-v4"},
            {"judge_resolved_version": "deepseek-v4"},
            {"judge_resolution_source": "deepseek"},
            {"judge_resolution_gate": "deepseek"},
        ]
        for extra in fields:
            row = dict(stamp, **extra)
            self.assertIsNone(arb.coherent_judge_cohort(row), extra)
            self.assertIsNone(
                arb.token_pass_purchase_state([row]), extra)
            self.assertEqual(
                arb.judge_census([row])["decision_cohorts"]["unknown"],
                1, extra)

    def test_injected_family_conflict_and_sender_attrs(self):
        for reply in (
                {"provider": "gemini_testing",
                 "model": "kimi-k3.1-pro"},
                {"provider": "gemini", "model": "kimi-k3.1-pro"},
                {"route": "gemini_testing",
                 "model": "kimi-k3.1-pro"},
                {"provider": "kimi_token_pass",
                 "model": "gemini-3.5-flash"}):
            def sender(request, reply=reply):
                return dict(reply, text=json.dumps(verdict()))
            checker = arbiter_judge.make_judge_checker(sender=sender)
            record = self.board(checker)["records"][0]
            self.assertEqual(record["decision_cohort"],
                             "deterministic_fallback_degraded", reply)

        def sender2(request):
            return {"text": json.dumps(verdict()),
                    "model": "kimi-k3.1-pro"}
        sender2.effective_provider = "gemini_testing"
        sender2.intended_model = "kimi-k3.1-pro"
        checker = arbiter_judge.make_judge_checker(sender=sender2)
        self.assertEqual(self.board(checker)["records"][0]
                         ["decision_cohort"],
                         "deterministic_fallback_degraded")

    def test_catalogue_secret_offers_prices_financial(self):
        planted = "PLANTED19TOKEN"
        keys = ["available_offers", "all_offers", "offer_list",
                "offers", "offered_prices", "price_list",
                "odds_list", "market_prices", "two_factor_code",
                "2fa_code", "memorable_word",
                "memorable_information", "challenge_response",
                "personal_identification_number", "mother_name",
                "security_word", "account_number", "sort_code",
                "iban", "card_number", "card_security_code"]
        for key in keys:
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick",
                                "coverage": {key: planted},
                                "pivot_record": {key: planted},
                                "common_evidence": {
                                    "premises": [{key: planted}]}},
                          "B": {"verdict": "pick"}},
                      "feedback": {key: planted}}
            self.assertNotIn(
                planted, json.dumps(
                    arbiter_judge.judge_request(packet)), key)
            self.assertNotIn(
                planted, json.dumps(arb._strip_secrets(packet)), key)
        texts = [
            "available offers: alpha19 beta19 gamma19.",
            "catalogue: alpha19 beta19 gamma19.",
            "available legs: alpha19 beta19 gamma19.",
            "all markets: alpha19 beta19 gamma19.",
            "security answer is alpha19 beta19 gamma19.",
            "password is alpha19 beta19 gamma19.",
            "memorable word is alpha19 beta19.",
            "challenge response is alpha19 beta19.",
            "personal identification number is alpha19 beta19.",
            "pass\u200bword is alpha19.",
            "ｐａｓｓｗｏｒｄ is alpha19.",
        ]
        for text in texts:
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick",
                                "rationale": text},
                          "B": {"verdict": "pick"}},
                      "feedback": {"note": text}}
            for surface in (arbiter_judge.judge_request(packet),
                            arb._strip_secrets(packet)):
                blob = json.dumps(surface)
                for token in ("alpha19", "beta19", "gamma19"):
                    self.assertNotIn(token, blob, text)

    def test_settlement_tuple_and_deep_merge(self):
        import nightly_settlement
        base = dict(judge_group(judge_route="kimi_judge", judge_route_attempted="kimi_judge", judge_provider="kimi_token_pass", judge_model="kimi-k3.1-pro"),
                    claimed_probability=0.6)
        for evidence in (("deepseek-v4",),
                         ({"effective_model": {"x": 1}},)):
            row = dict(base, evidence=evidence)
            self.assertIsNone(arb.coherent_judge_cohort(row))
            for first, second in ((row, dict(base)),
                                  (dict(base), row)):
                merged = nightly_settlement._merge_candidate(
                    dict(first), dict(second))
                group = {key: merged.get(key) for key in base
                         if key in merged}
                self.assertEqual(
                    arb.coherent_judge_cohort(merged),
                    arb.coherent_judge_cohort(group), evidence)
                self.assertEqual(merged["claimed_probability"], 0.6)
        deep = current = {}
        for _ in range(2000):
            current["next"] = {}
            current = current["next"]
        merged = nightly_settlement._merge_candidate(
            dict(base, evidence=deep), dict(base))
        self.assertIn("decision_cohort", merged)

    def test_checker_object_shapes(self):
        class Exploding:
            @property
            def __dict__(self):
                raise RuntimeError("boom")
            def __call__(self, packet, feedback=None, route=None):
                return verdict()
        record = self.board(Exploding())["records"][0]
        self.assertEqual(record["decision_cohort"],
                         "deterministic_fallback_degraded")
        self.assertEqual(record["judge_error_kind"],
                         "judge_route_misconfigured")

        class Changing:
            reads = 0
            judge_provider = "kimi_token_pass"
            intended_judge_model = "kimi-k3.1-pro"
            @property
            def judge_route(self):
                Changing.reads += 1
                return ("kimi_judge" if Changing.reads == 1
                        else "gemini_testing")
            def __call__(self, packet, feedback=None, route=None):
                out = verdict()
                out["_meta"] = {"model": "kimi-k3.1-pro",
                                "provider": "kimi_token_pass",
                                "route": "kimi_judge"}
                return out
        record = self.board(Changing())["records"][0]
        self.assertEqual(record["decision_cohort"], "judge")
        self.assertEqual(record["judge_route"], "kimi_judge")

        class Dynamic:
            judge_route = "kimi_judge"
            judge_provider = "kimi_token_pass"
            intended_judge_model = "kimi-k3.1-pro"
            def __getattr__(self, name):
                if name == "effective_model":
                    return "gemini-3.5-flash"
                raise AttributeError(name)
            def __call__(self, packet, feedback=None, route=None):
                return verdict()
        record = self.board(Dynamic())["records"][0]
        self.assertEqual(record["decision_cohort"],
                         "deterministic_fallback_degraded")
        self.assertEqual(record["judge_error_kind"],
                         "judge_route_misconfigured")

    def test_gate_and_family_fallback_shapes_counted(self):
        def make(route, provider, model, outcome):
            def checker(packet, feedback=None, route=None):
                if outcome == "verdict":
                    return verdict()
                raise arbiter_judge.JudgeUnavailable(outcome)
            checker.judge_route = route
            checker.judge_provider = provider
            checker.intended_judge_model = model
            return checker
        cases = [
            ("deterministic_fallback", "deterministic",
             "deterministic-evidence-checker-v1", "timeout"),
            ("deterministic_fallback", "deterministic",
             "deterministic-evidence-checker-v1", "verdict"),
            ("judge_route_misconfigured",
             "judge_route_misconfigured", None, "verdict"),
            ("gemini_testing", "gemini_testing",
             "gemini-3.5-flash", "token_pass_not_purchased"),
            ("gemini_testing", "gemini_testing",
             "gemini-3.5-flash", "judge_route_disabled"),
            ("kimi_judge", "kimi_token_pass", "kimi-k3.1-pro",
             "credential_route_not_configured"),
            ("kimi_judge", "kimi_token_pass", "kimi-k3.1-pro",
             "judge_route_disabled"),
        ]
        for route, provider, model, outcome in cases:
            board = self.board(
                make(route, provider, model, outcome),
                seed=route + outcome)
            record = board["records"][0]
            census = board["judge_census"]
            self.assertEqual(
                arb.coherent_judge_cohort(record),
                "deterministic_fallback_degraded",
                (route, outcome, record.get("judge_error_kind")))
            self.assertEqual(census["triggered"], 1)
            self.assertEqual(census["fallback_degraded"], 1)
            self.assertEqual(census["fallback_rate"], 1.0)
            self.assertIsNone(
                arb.token_pass_purchase_state([record]))


class TwentiethReviewRegressionTests(unittest.TestCase):
    def board(self, checker, seed="r20"):
        a, b = split()
        return arb.arbitrate_board([{
            "bucket": bucket(), "a": a, "b": b, "now_ts": NOW,
            "booking_ts": NOW, "seed": seed}], checker=checker)

    def kimi_stamp(self):
        return judge_group(
            judge_route="kimi_judge",
            judge_route_attempted="kimi_judge",
            judge_provider="kimi_token_pass",
            judge_model="kimi-k3.1-pro", judge_attempts=1,
            judge_transport_attempts=1,
            judge_latency_ms=1000.0)

    def test_settlement_strip_shared_rule_both_orders(self):
        import nightly_settlement
        base = dict(self.kimi_stamp(), claimed_probability=0.6,
                    candidate={"probability_model": {
                        "claimed_probability": 0.6}})
        poisons = [
            {"model_identifier": "gemini-3.5-flash"},
            {"effective_model_used": "gemini-3.5-flash"},
            {"provider_used_name": "gemini_testing"},
            {"route_taken": "gemini_testing"},
            {"ｍｏｄｅｌ＿ｉｄｅｎｔｉｆｉｅｒ":
             "gemini-3.5-flash"},
            {"evidence": {"model_identifier": "gemini-3.5-flash"}},
            {"evidence": ({"route_taken": "gemini_testing"},)},
        ]
        for poison in poisons:
            row = dict(base, **poison)
            for first, second in ((row, dict(base)),
                                  (dict(base), row)):
                merged = nightly_settlement._merge_candidate(
                    dict(first), dict(second))
                self.assertEqual(
                    arb.coherent_judge_cohort(merged), "judge",
                    poison)
                self.assertIs(
                    arb.token_pass_purchase_state([merged]), True,
                    poison)
                self.assertEqual(
                    merged["candidate"]["probability_model"]
                    ["claimed_probability"], 0.6)

    def test_generic_stems_and_container_evidence(self):
        stamp = self.kimi_stamp()
        for key in ("vendor_name", "backend_name", "engine_name",
                    "service_name", "platform_name", "judge_name",
                    "judge_identity", "judge_engine",
                    "gateway_name", "endpoint_name", "llm_name",
                    "ai_name", "checker_name"):
            row = dict(stamp, **{key: "gemini_testing"})
            self.assertIsNone(arb.coherent_judge_cohort(row), key)
            self.assertIsNone(
                arb.token_pass_purchase_state([row]), key)
        for evidence in ({"deepseek-v4"}, frozenset({"deepseek-v4"}),
                         b"deepseek-v4", bytearray(b"deepseek-v4")):
            row = dict(stamp, evidence=evidence)
            self.assertIsNone(
                arb.token_pass_purchase_state([row]), evidence)
        for key in ("vendor_name", "judge_name", "llm_name",
                    "gateway_name"):
            def checker(packet, feedback=None, route=None):
                out = verdict()
                out["_meta"] = {"model": "kimi-k3.1-pro",
                                "provider": "kimi_token_pass",
                                "route": "kimi_judge"}
                return out
            checker.judge_route = "kimi_judge"
            checker.judge_provider = "kimi_token_pass"
            checker.intended_judge_model = "kimi-k3.1-pro"
            setattr(checker, key, "gemini_testing")
            record = self.board(checker)["records"][0]
            self.assertEqual(record["decision_cohort"],
                             "deterministic_fallback_degraded", key)

    def test_family_spellings_sender_and_direct(self):
        replies = [
            ({"provider": "Gemini"}, "kimi-k3.1-pro"),
            ({"provider": "GEMINI_TESTING"}, "kimi-k3.1-pro"),
            ({"provider": "gemini-testing"}, "kimi-k3.1-pro"),
            ({"provider": "Google"}, "kimi-k3.1-pro"),
            ({"provider": "Moonshot"}, "gemini-3.5-flash"),
            ({"route": "Token Pass Plus"}, "gemini-3.5-flash"),
        ]
        for declared, model in replies:
            def sender(request, declared=declared, model=model):
                return dict(declared, model=model,
                            text=json.dumps(verdict()))
            checker = arbiter_judge.make_judge_checker(sender=sender)
            record = self.board(checker)["records"][0]
            self.assertEqual(record["decision_cohort"],
                             "deterministic_fallback_degraded",
                             (declared, model))
            def direct(packet, feedback=None, route=None,
                       declared=declared, model=model):
                out = verdict()
                out["_meta"] = dict(declared, model=model)
                return out
            record = self.board(direct)["records"][0]
            self.assertEqual(record["decision_cohort"],
                             "deterministic_fallback_degraded",
                             (declared, model))

    def test_error_kind_flag_shapes_counted(self):
        cases = [
            ("malformed_response", None), ("malformed_response", False),
            ("judge_verdict_unusable", None), ("abstain_twice", None),
            ("invalid_twice", None), ("circuit_open", True),
        ]
        for kind, attempted in cases:
            def checker(packet, feedback=None, route=None,
                        kind=kind, attempted=attempted):
                error = arbiter_judge.JudgeUnavailable(kind)
                if attempted is not None:
                    error.attempted = attempted
                raise error
            checker.judge_route = "gemini_testing"
            checker.judge_provider = "gemini_testing"
            checker.intended_judge_model = "gemini-3.5-flash"
            board = self.board(checker, seed=kind + str(attempted))
            census = board["judge_census"]
            self.assertEqual(census["triggered"], 1, (kind, attempted))
            self.assertEqual(census["fallback_degraded"], 1,
                             (kind, attempted))
            self.assertEqual(census["fallback_rate"], 1.0)
            self.assertEqual(
                census["decision_cohorts"]["unknown"], 0,
                (kind, attempted))

    def test_catalogue_secret_neighbours(self):
        planted = "PLANTED20TOKEN"
        keys = ["selection_prices", "quoted_prices", "quoted_odds",
                "market_odds", "leg_prices", "outcome_prices",
                "current_prices", "price_sheet", "odds_sheet",
                "challenge_code", "challenge_word",
                "second_factor_code", "two_step_code",
                "mothers_name", "mother_birth_name",
                "security_phrase", "personal_id_number",
                "account_id", "card_cvv"]
        for key in keys:
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick",
                                "coverage": {key: planted}},
                          "B": {"verdict": "pick"}},
                      "feedback": {key: planted}}
            self.assertNotIn(planted, json.dumps(
                arbiter_judge.judge_request(packet)), key)
            self.assertNotIn(planted, json.dumps(
                arb._strip_secrets(packet)), key)
        texts = [
            "market list: alpha20; beta20; gamma20.",
            "available legs: alpha20; beta20; gamma20.",
            "selection prices: alpha20 beta20.",
            "quoted prices: alpha20 beta20.",
            "prices offered: alpha20 beta20.",
            "security phrase is alpha20 beta20.",
            "mothers name is alpha20 beta20.",
        ]
        for text in texts:
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick", "rationale": text},
                          "B": {"verdict": "pick"}},
                      "feedback": {"note": text}}
            for surface in (arbiter_judge.judge_request(packet),
                            arb._strip_secrets(packet)):
                blob = json.dumps(surface)
                for token in ("alpha20", "beta20", "gamma20"):
                    self.assertNotIn(token, blob, text)

    def test_hostile_metadata_and_exception_attributes(self):
        class HostileDict(dict):
            def items(self):
                raise RuntimeError("boom")
        class HostileList(list):
            def __iter__(self):
                raise RuntimeError("boom")
        def meta_checker(packet, feedback=None, route=None):
            out = verdict()
            out["_meta"] = {"model": "gemini-3.5-flash",
                            "provider": "gemini_testing",
                            "route": "gemini_testing",
                            "evidence": HostileDict(a=1)}
            return out
        meta_checker.judge_route = "gemini_testing"
        meta_checker.judge_provider = "gemini_testing"
        meta_checker.intended_judge_model = "gemini-3.5-flash"
        def list_checker(packet, feedback=None, route=None):
            out = verdict()
            out["_meta"] = {"model": "gemini-3.5-flash",
                            "provider": "gemini_testing",
                            "route": "gemini_testing",
                            "evidence": HostileList([1])}
            return out
        list_checker.judge_route = "gemini_testing"
        list_checker.judge_provider = "gemini_testing"
        list_checker.intended_judge_model = "gemini-3.5-flash"
        checkers = [meta_checker, list_checker]
        for attr in ("kind", "latency_ms", "attempted",
                     "transport_attempts"):
            def hostile(packet, feedback=None, route=None,
                        attr=attr):
                def explode(self):
                    raise RuntimeError("boom")
                error_type = type("HostileError", (Exception,),
                                  {attr: property(explode)})
                raise error_type("down")
            hostile.judge_route = "gemini_testing"
            hostile.judge_provider = "gemini_testing"
            hostile.intended_judge_model = "gemini-3.5-flash"
            checkers.append(hostile)
        for checker in checkers:
            board = self.board(checker, seed="hostile")
            census = board["judge_census"]
            self.assertEqual(len(board["records"]), 1)
            self.assertEqual(census["triggered"], 1)
            self.assertEqual(census["fallback_degraded"], 1)
            self.assertEqual(census["decision_cohorts"]["unknown"], 0)


class TwentyFirstReviewRegressionTests(unittest.TestCase):
    def board(self, checker, seed="r21"):
        a, b = split()
        return arb.arbitrate_board([{
            "bucket": bucket(), "a": a, "b": b, "now_ts": NOW,
            "booking_ts": NOW, "seed": seed}], checker=checker)

    def kimi_stamp(self):
        return judge_group(
            judge_route="kimi_judge",
            judge_route_attempted="kimi_judge",
            judge_provider="kimi_token_pass",
            judge_model="kimi-k3.1-pro", judge_attempts=1,
            judge_transport_attempts=1,
            judge_latency_ms=1000.0)

    def test_generic_identity_any_position(self):
        import nightly_settlement
        stamp = self.kimi_stamp()
        keys = ["judge", "checker", "gateway", "endpoint",
                "transport", "llm", "ai", "vendor_label",
                "judge_label", "checker_label", "gateway_label",
                "llm_label", "ai_label", "vendor_type",
                "judge_type", "checker_system", "ai_system",
                "llm_system", "ai_vendor", "primary_vendor_name",
                "current_checker_name", "active_llm_name",
                "name_of_vendor", "resolved_vendor_name",
                "deployment_vendor_name", "inference_gateway_name",
                "attempted_checker_name", "vendor_code",
                "judge_code", "gateway_code"]
        for key in keys:
            row = dict(stamp, **{key: "gemini_testing"})
            self.assertIsNone(arb.coherent_judge_cohort(row), key)
            self.assertIsNone(
                arb.token_pass_purchase_state([row]), key)
        base = dict(stamp, claimed_probability=0.6,
                    candidate={"probability_model": {
                        "claimed_probability": 0.6}})
        for key in ("vendor_label", "judge",
                    "primary_vendor_name"):
            row = dict(base, **{key: "gemini_testing"})
            for first, second in ((row, dict(base)),
                                  (dict(base), row)):
                merged = nightly_settlement._merge_candidate(
                    dict(first), dict(second))
                self.assertEqual(
                    arb.coherent_judge_cohort(merged), "judge", key)
                self.assertIs(
                    arb.token_pass_purchase_state([merged]), True)
                self.assertEqual(
                    merged["candidate"]["probability_model"]
                    ["claimed_probability"], 0.6)
        for key in ("judge", "vendor_label"):
            def checker(packet, feedback=None, route=None):
                out = verdict()
                out["_meta"] = {"model": "kimi-k3.1-pro",
                                "provider": "kimi_token_pass",
                                "route": "kimi_judge"}
                return out
            checker.judge_route = "kimi_judge"
            checker.judge_provider = "kimi_token_pass"
            checker.intended_judge_model = "kimi-k3.1-pro"
            setattr(checker, key, "gemini_testing")
            self.assertEqual(
                self.board(checker)["records"][0]
                ["decision_cohort"],
                "deterministic_fallback_degraded", key)
            def direct(packet, feedback=None, route=None, key=key):
                out = verdict()
                out["_meta"] = {"model": "kimi-k3.1-pro",
                                "provider": "kimi_token_pass",
                                "route": "kimi_judge",
                                key: "gemini_testing"}
                return out
            direct.judge_route = "kimi_judge"
            direct.judge_provider = "kimi_token_pass"
            direct.intended_judge_model = "kimi-k3.1-pro"
            self.assertEqual(
                self.board(direct)["records"][0]
                ["decision_cohort"],
                "deterministic_fallback_degraded", key)

    def test_google_serving_names_conflict(self):
        for declared in ({"provider": "Vertex AI"},
                         {"provider": "DeepMind"},
                         {"provider": "AI Studio"},
                         {"provider": "Alphabet"},
                         {"route": "vertex_ai"}):
            def sender(request, declared=declared):
                return dict(declared, model="kimi-k3.1-pro",
                            text=json.dumps(verdict()))
            checker = arbiter_judge.make_judge_checker(sender=sender)
            record = self.board(checker)["records"][0]
            self.assertEqual(record["decision_cohort"],
                             "deterministic_fallback_degraded",
                             declared)
            def direct(packet, feedback=None, route=None,
                       declared=declared):
                out = verdict()
                out["_meta"] = dict(declared,
                                    model="kimi-k3.1-pro")
                return out
            record = self.board(direct)["records"][0]
            self.assertEqual(record["decision_cohort"],
                             "deterministic_fallback_degraded",
                             declared)

    def test_catalogue_secret_singular_and_text_lists(self):
        planted = "PLANTED21TOKEN"
        keys = ["selection_price", "quoted_price", "market_price",
                "leg_price", "outcome_price", "current_price",
                "available_price", "all_price", "betting_odds",
                "bookmaker_odds", "live_odds", "decimal_odds",
                "price_book", "odds_book", "price_table",
                "odds_table", "rate_sheet", "betting_menu",
                "market_menu", "available_bets", "all_bets",
                "bet_list", "bets_list", "wager_list",
                "available_wagers", "fathers_name",
                "father_birth_name", "mothers_birth_name",
                "fathers_birth_name", "card_cvc", "cvc",
                "cvc_number", "card_security_number",
                "challenge_phrase", "routing_number"]
        for key in keys:
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick",
                                "coverage": {key: planted}},
                          "B": {"verdict": "pick"}},
                      "feedback": {key: planted}}
            self.assertNotIn(planted, json.dumps(
                arbiter_judge.judge_request(packet)), key)
            self.assertNotIn(planted, json.dumps(
                arb._strip_secrets(packet)), key)
        texts = [
            "market list: alpha21 1.85; beta21 2.10.",
            "catalogue:\nalpha21\nbeta21\ngamma21",
            "security phrase is alpha21; beta21.",
            "betting odds: alpha21 beta21.",
            "bookmaker odds: alpha21 beta21.",
            "price book: alpha21 beta21.",
            "available bets: alpha21 beta21.",
            "market menu: alpha21 beta21.",
            "fathers birth name is alpha21 beta21.",
            "card cvc is alpha21 beta21.",
            "challenge phrase is alpha21 beta21.",
        ]
        for text in texts:
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick", "rationale": text},
                          "B": {"verdict": "pick"}},
                      "feedback": {"note": text}}
            for surface in (arbiter_judge.judge_request(packet),
                            arb._strip_secrets(packet)):
                blob = json.dumps(surface)
                for token in ("alpha21", "beta21", "gamma21"):
                    self.assertNotIn(token, blob, text)

    def test_hostile_containers_and_exception_text(self):
        class HostileDict(dict):
            def items(self):
                raise RuntimeError("boom")
            def get(self, key, default=None):
                raise RuntimeError("boom")
        class HostileSet(set):
            def __len__(self):
                raise RuntimeError("boom")
        def meta_checker(packet, feedback=None, route=None):
            out = verdict()
            out["_meta"] = HostileDict(
                model="gemini-3.5-flash")
            return out
        meta_checker.judge_route = "gemini_testing"
        meta_checker.judge_provider = "gemini_testing"
        meta_checker.intended_judge_model = "gemini-3.5-flash"
        def verdict_checker(packet, feedback=None, route=None):
            return HostileDict(verdict())
        verdict_checker.judge_route = "gemini_testing"
        verdict_checker.judge_provider = "gemini_testing"
        verdict_checker.intended_judge_model = "gemini-3.5-flash"
        class HostileText(Exception):
            def __str__(self):
                raise RuntimeError("boom")
        def text_checker(packet, feedback=None, route=None):
            raise HostileText("down")
        text_checker.judge_route = "gemini_testing"
        text_checker.judge_provider = "gemini_testing"
        text_checker.intended_judge_model = "gemini-3.5-flash"
        def set_checker(packet, feedback=None, route=None):
            out = verdict()
            out["_meta"] = {"model": "gemini-3.5-flash",
                            "provider": "gemini_testing",
                            "route": "gemini_testing",
                            "evidence": HostileSet([1])}
            return out
        set_checker.judge_route = "gemini_testing"
        set_checker.judge_provider = "gemini_testing"
        set_checker.intended_judge_model = "gemini-3.5-flash"
        for checker in (meta_checker, verdict_checker,
                        text_checker, set_checker):
            board = self.board(checker, seed="hostile21")
            census = board["judge_census"]
            self.assertEqual(len(board["records"]), 1)
            self.assertEqual(census["triggered"], 1)
            self.assertEqual(census["fallback_degraded"], 1)
            self.assertEqual(
                census["decision_cohorts"]["unknown"], 0)
        row = dict(self.kimi_stamp(),
                   evidence=HostileSet(["deepseek-v4"]))
        self.assertIsNone(arb.coherent_judge_cohort(row))
        self.assertIsNone(arb.token_pass_purchase_state([row]))

    def test_provider_kinds_attempt_proof(self):
        kinds = ["timeout", "rate_limited",
                 "authentication_failed", "prompt_blocked",
                 "response_truncated", "provider_rejected_request",
                 "network_unavailable"]
        for kind in kinds:
            def checker(packet, feedback=None, route=None,
                        kind=kind):
                error = arbiter_judge.JudgeUnavailable(kind)
                error.attempted = False
                raise error
            checker.judge_route = "gemini_testing"
            checker.judge_provider = "gemini_testing"
            checker.intended_judge_model = "gemini-3.5-flash"
            board = self.board(checker, seed=kind)
            record = board["records"][0]
            census = board["judge_census"]
            self.assertEqual(record["judge_error_kind"],
                             "unavailable", kind)
            self.assertEqual(
                record["judge_attempt_log"]["original_error_kind"],
                kind)
            self.assertEqual(census["triggered"], 1, kind)
            self.assertEqual(census["fallback_degraded"], 1, kind)
            self.assertEqual(
                census["decision_cohorts"]["unknown"], 0, kind)
        def timeout_checker(packet, feedback=None, route=None):
            error = arbiter_judge.JudgeUnavailable("timeout")
            error.attempted = False
            error.transport_attempts = 2
            error.latency_ms = 5000
            raise error
        timeout_checker.judge_route = "gemini_testing"
        timeout_checker.judge_provider = "gemini_testing"
        timeout_checker.intended_judge_model = "gemini-3.5-flash"
        board = self.board(timeout_checker, seed="timeout-proof")
        record = board["records"][0]
        census = board["judge_census"]
        self.assertEqual(record["judge_transport_attempts"], 0)
        self.assertIsNone(record["judge_latency_ms"])
        self.assertEqual(census["transport_attempts"], 0)
        self.assertEqual(census["latency_ms"]["count"], 0)


class TwentySecondReviewRegressionTests(unittest.TestCase):
    def board(self, checker, seed="r22"):
        a, b = split()
        return arb.arbitrate_board([{
            "bucket": bucket(), "a": a, "b": b, "now_ts": NOW,
            "booking_ts": NOW, "seed": seed}], checker=checker)

    def kimi_stamp(self):
        return judge_group(
            judge_route="kimi_judge",
            judge_route_attempted="kimi_judge",
            judge_provider="kimi_token_pass",
            judge_model="kimi-k3.1-pro", judge_attempts=1,
            judge_transport_attempts=1,
            judge_latency_ms=1000.0)

    def test_identity_stem_prefix_suffix_plural(self):
        import nightly_settlement
        stamp = self.kimi_stamp()
        keys = ["actual_judge", "final_checker", "judges",
                "judge_host", "gateway_url", "judge_runtime",
                "judge_mode", "judge_kind", "decided_by",
                "operator_label", "host_name", "server_name",
                "upstream_name", "inference_engine",
                "deployment_label", "judge_family",
                "judge_company"]
        for key in keys:
            row = dict(stamp, **{key: "gemini_testing"})
            self.assertIsNone(arb.coherent_judge_cohort(row), key)
            self.assertIsNone(
                arb.token_pass_purchase_state([row]), key)
        base = dict(stamp, claimed_probability=0.6)
        for key in ("judge_host", "actual_judge", "host_name"):
            row = dict(base, **{key: "gemini_testing"})
            for first, second in ((row, dict(base)),
                                  (dict(base), row)):
                merged = nightly_settlement._merge_candidate(
                    dict(first), dict(second))
                self.assertEqual(
                    arb.coherent_judge_cohort(merged), "judge", key)
                self.assertIs(
                    arb.token_pass_purchase_state([merged]), True)
            def checker(packet, feedback=None, route=None):
                out = verdict()
                out["_meta"] = {"model": "kimi-k3.1-pro",
                                "provider": "kimi_token_pass",
                                "route": "kimi_judge"}
                return out
            checker.judge_route = "kimi_judge"
            checker.judge_provider = "kimi_token_pass"
            checker.intended_judge_model = "kimi-k3.1-pro"
            setattr(checker, key, "gemini_testing")
            self.assertEqual(
                self.board(checker)["records"][0]
                ["decision_cohort"],
                "deterministic_fallback_degraded", key)

    def test_known_provider_families_conflict(self):
        for name in ("Bard", "PaLM", "LaMDA", "MakerSuite",
                     "AI Platform", "aiplatform",
                     "generativelanguage", "Anthropic", "Claude",
                     "OpenAI", "GPT-5"):
            def sender(request, name=name):
                return {"provider": name, "model": "kimi-k3.1-pro",
                        "text": json.dumps(verdict())}
            checker = arbiter_judge.make_judge_checker(sender=sender)
            self.assertEqual(
                self.board(checker)["records"][0]
                ["decision_cohort"],
                "deterministic_fallback_degraded", name)
            def direct(packet, feedback=None, route=None,
                       name=name):
                out = verdict()
                out["_meta"] = {"provider": name,
                                "model": "kimi-k3.1-pro"}
                return out
            self.assertEqual(
                self.board(direct)["records"][0]
                ["decision_cohort"],
                "deterministic_fallback_degraded", name)

    def test_catalogue_secret_either_order(self):
        planted = "PLANTED22TOKEN"
        keys = ["wager_menu", "bet_menu", "odds_menu",
                "price_menu", "selection_menu", "market_book",
                "rate_book", "rate_list", "betting_table",
                "market_sheet", "list_of_bets", "menu_of_bets",
                "bets_available", "odds_available",
                "prices_available", "parent_name",
                "maternal_name", "paternal_name",
                "maiden_surname", "routing_code", "bank_routing",
                "aba_number", "security_number"]
        for key in keys:
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick",
                                "coverage": {key: planted}},
                          "B": {"verdict": "pick"}},
                      "feedback": {key: planted}}
            self.assertNotIn(planted, json.dumps(
                arbiter_judge.judge_request(packet)), key)
            self.assertNotIn(planted, json.dumps(
                arb._strip_secrets(packet)), key)
        texts = [
            "bets available: alpha22 beta22.",
            "legs offered: alpha22 beta22.",
            "markets offered: alpha22 beta22.",
            "selections available: alpha22 beta22.",
            "market/list: alpha22 beta22.",
            "available/bets: alpha22 beta22.",
            "rate book: alpha22 beta22.",
            "menu of bets: alpha22 beta22.",
            "book of odds: alpha22 beta22.",
            "list of bets: alpha22 beta22.",
            "betting catalog: alpha22 beta22.",
            "mother surname is alpha22 beta22.",
            "parent name is alpha22 beta22.",
            "maiden surname is alpha22 beta22.",
            "bank routing is alpha22 beta22.",
            "security number is alpha22 beta22.",
            "card security number is alpha22 beta22.",
        ]
        for text in texts:
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick", "rationale": text},
                          "B": {"verdict": "pick"}},
                      "feedback": {"note": text}}
            for surface in (arbiter_judge.judge_request(packet),
                            arb._strip_secrets(packet)):
                blob = json.dumps(surface)
                self.assertNotIn("alpha22", blob, text)
                self.assertNotIn("beta22", blob, text)

    def test_hostile_public_readers(self):
        import nightly_settlement
        class HostileDict(dict):
            def get(self, key, default=None):
                raise RuntimeError("boom")
            def items(self):
                raise RuntimeError("boom")
        class HostileList(list):
            def __iter__(self):
                raise RuntimeError("boom")
        stamp = HostileDict(self.kimi_stamp())
        self.assertIsNone(arb.coherent_judge_cohort(stamp))
        self.assertIsNone(arb.token_pass_purchase_state([stamp]))
        self.assertIsNone(
            arb.token_pass_purchase_state(HostileList([stamp])))
        census = arb.judge_census(HostileList([stamp]))
        self.assertEqual(census["fixtures"], 0)
        census = arb.judge_census([stamp])
        self.assertEqual(census["decision_cohorts"]["unknown"], 1)
        for first, second in ((stamp, dict(self.kimi_stamp())),
                              (dict(self.kimi_stamp()), stamp)):
            merged = nightly_settlement._merge_candidate(
                first, second)
            self.assertIsInstance(merged, dict)
        class HostileEq(str):
            def __eq__(self, other):
                raise RuntimeError("boom")
            __hash__ = str.__hash__
        row = dict(self.kimi_stamp(),
                   judge_model=HostileEq("kimi-k3.1-pro"))
        self.assertIsNone(arb.token_pass_purchase_state([row]))
        class HostileHash(str):
            def __hash__(self):
                raise RuntimeError("boom")
        row = dict(self.kimi_stamp(),
                   judge_triggers=[HostileHash("disagreement")])
        self.assertIsNone(arb.token_pass_purchase_state([row]))
        def checker(packet, feedback=None, route=None):
            error = RuntimeError("down")
            error.kind = HostileHash("timeout")
            raise error
        checker.judge_route = "gemini_testing"
        checker.judge_provider = "gemini_testing"
        checker.intended_judge_model = "gemini-3.5-flash"
        board = self.board(checker, seed="hostile-kind")
        self.assertEqual(board["judge_census"]["triggered"], 1)
        self.assertEqual(
            board["judge_census"]["fallback_degraded"], 1)
        self.assertEqual(
            board["judge_census"]["decision_cohorts"]["unknown"], 0)

    def test_local_gate_transport_latency_cleared(self):
        kinds = ["credential_route_not_configured",
                 "credential_route_unavailable",
                 "judge_route_misconfigured", "circuit_open",
                 "unavailable"]
        for kind in kinds:
            def checker(packet, feedback=None, route=None,
                        kind=kind):
                error = arbiter_judge.JudgeUnavailable(kind)
                error.attempted = False
                error.transport_attempts = 2
                error.latency_ms = 5000
                raise error
            checker.judge_route = "gemini_testing"
            checker.judge_provider = "gemini_testing"
            checker.intended_judge_model = "gemini-3.5-flash"
            board = self.board(checker, seed=kind)
            record = board["records"][0]
            census = board["judge_census"]
            self.assertEqual(record["judge_transport_attempts"], 0,
                             kind)
            self.assertIsNone(record["judge_latency_ms"], kind)
            self.assertEqual(
                record["judge_attempt_log"]["transport_attempts"],
                0, kind)
            self.assertIsNone(
                record["judge_attempt_log"]["latency_ms"], kind)
            self.assertEqual(census["transport_attempts"], 0, kind)
            self.assertEqual(census["latency_ms"]["count"], 0, kind)
            self.assertEqual(census["triggered"], 1, kind)
            self.assertEqual(
                census["decision_cohorts"]["unknown"], 0, kind)


class Lane99CloseoutTests(unittest.TestCase):
    """Review blockers from the lane 99 independent review.

    Same leg with a claimed chance gap above ten points is
    disagreement, never agreement. Both engines on the same
    banned leg is a producer fault, never strong agreement. A
    mixed judge failure keeps its exact final provider cause
    beside truthful response flags.
    """

    def board_with(self, a, b, checker, seed="lane99", legs=None):
        run_bucket = bucket()
        if legs is not None:
            run_bucket["legs"] = legs
        return arb.arbitrate_board([{
            "bucket": run_bucket, "a": a, "b": b, "now_ts": NOW,
            "booking_ts": NOW, "seed": seed}], checker=checker)

    def checker_for(self, sender):
        return arbiter_judge.make_judge_checker(
            sender=sender, provider="gemini_testing",
            route_name="gemini_testing",
            intended_model="gemini-3.5-flash",
            max_transport_attempts=1)

    def same_leg_different_claim(self):
        a = card(interim_probability=0.75)
        b = card("oracle", interim_probability=0.55)
        return a, b

    def test_same_leg_different_claim_judge_decision_counts(self):
        a, b = self.same_leg_different_claim()

        def sender(request):
            return {"text": json.dumps(verdict()),
                    "model": "gemini-3.5-flash"}

        board = self.board_with(a, b, self.checker_for(sender),
                                seed="same-leg-claim-judge")
        record = board["records"][0]
        self.assertIn("disagreement", record["judge_triggers"])
        self.assertFalse(record["agreement_case"])
        self.assertFalse(record["strong_agreement"])
        self.assertEqual(record["decision_cohort"], "judge")
        self.assertEqual(arb.coherent_judge_cohort(record), "judge")
        census = board["judge_census"]
        self.assertEqual(census["triggered"], 1)
        self.assertEqual(census["decision_cohorts"]["judge"], 1)
        self.assertEqual(census["decision_cohorts"]["unknown"], 0)

    def test_same_leg_different_claim_fallback_counts(self):
        a, b = self.same_leg_different_claim()

        def sender(request):
            raise arbiter_judge.JudgeUnavailable("timeout")

        board = self.board_with(a, b, self.checker_for(sender),
                                seed="same-leg-claim-fallback")
        record = board["records"][0]
        self.assertFalse(record["agreement_case"])
        self.assertFalse(record["strong_agreement"])
        self.assertEqual(record["decision_cohort"],
                         "deterministic_fallback_degraded")
        self.assertEqual(record["judge_error_kind"], "timeout")
        self.assertEqual(
            arb.coherent_judge_cohort(record),
            "deterministic_fallback_degraded")
        census = board["judge_census"]
        self.assertEqual(census["triggered"], 1)
        self.assertEqual(census["decision_cohorts"]["unknown"], 0)
        self.assertEqual(census["error_counts"], {"timeout": 1})

    def test_both_engines_same_banned_leg_producer_fault(self):
        banned = {"market": "Over/Under", "specifier": "total=2.5",
                  "outcome": "Under"}
        a = card(leg=banned)
        b = card("oracle", leg=banned)
        b["audit"] = {"status": "SUPPORTED", "leg": banned,
                      "ts": NOW}
        calls = []

        def sender(request):
            calls.append(request)
            return {"text": json.dumps(verdict()),
                    "model": "gemini-3.5-flash"}

        board = self.board_with(a, b, self.checker_for(sender),
                                seed="both-banned",
                                legs=[banned, LEG_B])
        record = board["records"][0]
        self.assertEqual(calls, [])
        self.assertTrue(record["producer_fault"])
        self.assertEqual(record["decision_cohort"],
                         "producer_fault")
        self.assertFalse(record["strong_agreement"])
        self.assertFalse(record["agreement_case"])
        self.assertFalse(record["agreement_audit_due"])
        self.assertNotIn("agreement_audit_sample",
                         record["judge_triggers"])
        self.assertIsNone(record["chosen_leg"])
        self.assertEqual(arb.coherent_judge_cohort(record),
                         "producer_fault")
        census = board["judge_census"]
        self.assertEqual(
            census["decision_cohorts"]["producer_fault"], 1)
        self.assertEqual(census["decision_cohorts"]["unknown"], 0)
        self.assertEqual(census["agreement_fixtures"], 0)
        self.assertEqual(census["strong_agreements"], 0)
        # A producer fault stamp claiming agreement is incoherent.
        self.assertIsNone(arb.coherent_judge_cohort(
            dict(record, agreement_case=True)))

    def test_mixed_failure_keeps_exact_final_cause(self):
        cases = (
            ("abstain", "timeout"),
            ("invalid", "rate_limited"),
            ("abstain", "circuit_open"),
        )
        for first, kind in cases:
            replies = []
            if first == "abstain":
                replies.append({
                    "text": json.dumps(verdict("abstain")),
                    "model": "gemini-3.5-flash"})
            else:
                replies.append({"text": "not json",
                                "model": "gemini-3.5-flash"})

            def sender(request, replies=replies, kind=kind):
                if replies:
                    return replies.pop(0)
                raise arbiter_judge.JudgeUnavailable(kind)

            a, b = split()
            board = self.board_with(
                a, b, self.checker_for(sender),
                seed="mixed-%s-%s" % (first, kind))
            record = board["records"][0]
            self.assertEqual(record["decision_cohort"],
                             "deterministic_fallback_degraded",
                             (first, kind))
            self.assertEqual(record["judge_error_kind"], kind,
                             (first, kind))
            self.assertEqual(record["judge_fallback_cause"], kind,
                             (first, kind))
            self.assertTrue(record["judge_model_attempted"],
                            (first, kind))
            self.assertTrue(
                record["judge_model_response_received"],
                (first, kind))
            self.assertTrue(record["model_fact_check_ran"],
                            (first, kind))
            self.assertFalse(record["judge_model_decided"],
                             (first, kind))
            self.assertEqual(
                arb.coherent_judge_cohort(record),
                "deterministic_fallback_degraded", (first, kind))
            census = board["judge_census"]
            self.assertEqual(census["error_counts"], {kind: 1},
                             (first, kind))
            self.assertEqual(
                census["decision_cohorts"]["unknown"], 0,
                (first, kind))

    def test_redirect_is_refused_by_name(self):
        handler = arbiter_judge._NoRedirect()
        with self.assertRaises(
                arbiter_judge.JudgeUnavailable) as caught:
            handler.redirect_request(
                None, None, 302, "Found", {},
                "https://example.invalid/elsewhere")
        self.assertEqual(caught.exception.kind,
                         "provider_rejected_request")


class TwentyThirdReviewRegressionTests(unittest.TestCase):
    def board(self, checker, seed="r23"):
        a, b = split()
        return arb.arbitrate_board([{
            "bucket": bucket(), "a": a, "b": b, "now_ts": NOW,
            "booking_ts": NOW, "seed": seed}], checker=checker)

    def kimi_stamp(self):
        return judge_group(
            judge_route="kimi_judge",
            judge_route_attempted="kimi_judge",
            judge_provider="kimi_token_pass",
            judge_model="kimi-k3.1-pro", judge_attempts=1,
            judge_transport_attempts=1,
            judge_latency_ms=1000.0)

    def test_identity_company_and_role_stems_dynamic(self):
        stamp = self.kimi_stamp()
        for key in ("company_name", "maker_name",
                    "developer_name", "organization_name",
                    "brand_name", "decision_maker", "decision_by",
                    "adjudicator_name", "reviewer_name",
                    "evaluator_name", "arbiter_name"):
            row = dict(stamp, **{key: "gemini_testing"})
            self.assertIsNone(arb.coherent_judge_cohort(row), key)
            self.assertIsNone(
                arb.token_pass_purchase_state([row]), key)
        for name in ("effective_operator", "used_host",
                     "selected_server", "chosen_upstream",
                     "response_runtime", "completion_executor",
                     "language_operator", "judge_operator",
                     "effective_judge", "used_checker",
                     "selected_gateway", "response_endpoint",
                     "completion_transport"):
            class Dynamic:
                judge_route = "kimi_judge"
                judge_provider = "kimi_token_pass"
                intended_judge_model = "kimi-k3.1-pro"
                def __getattr__(self, attr, _name=name):
                    if attr == _name:
                        return "gemini_testing"
                    raise AttributeError(attr)
                def __call__(self, packet, feedback=None,
                             route=None):
                    out = verdict()
                    out["_meta"] = {"model": "kimi-k3.1-pro",
                                    "provider": "kimi_token_pass",
                                    "route": "kimi_judge"}
                    return out
            self.assertEqual(
                self.board(Dynamic())["records"][0]
                ["decision_cohort"],
                "deterministic_fallback_degraded", name)

    def test_known_provider_companies_conflict(self):
        for name in ("ChatGPT", "PaLM 2", "LaMDA model", "Meta",
                     "Llama", "Mistral", "Cohere", "xAI", "Grok",
                     "Qwen", "Alibaba", "Amazon Bedrock", "Azure",
                     "Microsoft", "Copilot", "Nvidia",
                     "Hugging Face", "Together AI", "Fireworks",
                     "Groq", "Perplexity", "OpenRouter"):
            def sender(request, name=name):
                return {"provider": name, "model": "kimi-k3.1-pro",
                        "text": json.dumps(verdict())}
            checker = arbiter_judge.make_judge_checker(sender=sender)
            self.assertEqual(
                self.board(checker)["records"][0]
                ["decision_cohort"],
                "deterministic_fallback_degraded", name)
            def direct(packet, feedback=None, route=None,
                       name=name):
                out = verdict()
                out["_meta"] = {"provider": name,
                                "model": "kimi-k3.1-pro"}
                return out
            self.assertEqual(
                self.board(direct)["records"][0]
                ["decision_cohort"],
                "deterministic_fallback_degraded", name)

    def test_catalogue_containers_and_secret_surname(self):
        planted = "PLANTED23TOKEN"
        keys = ["betting_board", "odds_grid", "market_index",
                "selection_roster", "bet_inventory",
                "wager_directory", "odds_panel", "market_page",
                "bet_lineup", "wager_slate", "punt_menu",
                "stake_menu", "parent_surname",
                "maternal_surname", "paternal_surname",
                "birth_surname", "maiden_family_name",
                "parental_name", "guardian_name",
                "routing_transit_number", "aba_routing",
                "account_routing", "transit_number",
                "swift_code", "security_value",
                "card_security_value"]
        for key in keys:
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick",
                                "coverage": {key: planted}},
                          "B": {"verdict": "pick"}},
                      "feedback": {key: planted}}
            self.assertNotIn(planted, json.dumps(
                arbiter_judge.judge_request(packet)), key)
            self.assertNotIn(planted, json.dumps(
                arb._strip_secrets(packet)), key)
        texts = [
            "odds board: alpha23 beta23.",
            "betting board: alpha23 beta23.",
            "menu for bets: alpha23 beta23.",
            "list for odds: alpha23 beta23.",
            "book for markets: alpha23 beta23.",
            "bets on offer: alpha23 beta23.",
            "markets on offer: alpha23 beta23.",
            "odds on offer: alpha23 beta23.",
            "father surname is alpha23 beta23.",
            "parent surname is alpha23 beta23.",
            "mother family name is alpha23 beta23.",
            "maiden family name is alpha23 beta23.",
            "routing transit number is alpha23 beta23.",
            "aba routing is alpha23 beta23.",
            "account routing is alpha23 beta23.",
            "security value is alpha23 beta23.",
            "card verification value is alpha23 beta23.",
        ]
        for text in texts:
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick", "rationale": text},
                          "B": {"verdict": "pick"}},
                      "feedback": {"note": text}}
            for surface in (arbiter_judge.judge_request(packet),
                            arb._strip_secrets(packet)):
                blob = json.dumps(surface)
                self.assertNotIn("alpha23", blob, text)
                self.assertNotIn("beta23", blob, text)

    def test_hostile_surfaces_never_crash(self):
        import nightly_settlement
        class HostileDict(dict):
            def get(self, key, default=None):
                raise RuntimeError("boom")
            def items(self):
                raise RuntimeError("boom")
            def keys(self):
                raise RuntimeError("boom")
        stamp = HostileDict(self.kimi_stamp())
        labels = arb.sanitise_judge_labels(stamp)
        self.assertIsNone(labels["decision_cohort"])
        self.assertEqual(
            nightly_settlement._sanitised_judge_group(stamp), {})
        metrics = nightly_settlement.decision_cohort_metrics(
            [{"candidates": [stamp]}])
        self.assertIsInstance(metrics, dict)
        line = build_report.arbiter_disclosure_line(
            [{"arbiter": stamp}], [])
        self.assertIn("Arbiter", line)
        class HostileEq(str):
            def __eq__(self, other):
                raise RuntimeError("boom")
            __hash__ = str.__hash__
        class HostileHash(str):
            def __hash__(self):
                raise RuntimeError("boom")
        for field, value in (
                ("decision_cohort", HostileEq("judge")),
                ("judge_route", HostileHash("kimi_judge")),
                ("judge_triggers", [HostileHash("disagreement")])):
            row = dict(self.kimi_stamp(), **{field: value})
            labels = arb.sanitise_judge_labels(row)
            self.assertIsInstance(labels, dict)
            self.assertIsNone(arb.coherent_judge_cohort(row))
        class HostileFields:
            judge_route = "gemini_testing"
            judge_provider = "gemini_testing"
            intended_judge_model = "gemini-3.5-flash"
            @property
            def __dict__(self):
                raise RuntimeError("boom")
            def __call__(self, packet, feedback=None, route=None):
                return verdict()
        board = self.board(HostileFields(), seed="hostile-fields")
        self.assertEqual(board["judge_census"]["triggered"], 1)
        self.assertEqual(
            board["judge_census"]["fallback_degraded"], 1)
        class HostileKey:
            def __str__(self):
                raise RuntimeError("boom")
            __hash__ = object.__hash__
        def direct(packet, feedback=None, route=None):
            out = verdict()
            out["_meta"] = {"model": "gemini-3.5-flash",
                            "provider": "gemini_testing",
                            "route": "gemini_testing",
                            HostileKey(): "x"}
            return out
        direct.judge_route = "gemini_testing"
        direct.judge_provider = "gemini_testing"
        direct.intended_judge_model = "gemini-3.5-flash"
        board = self.board(direct, seed="hostile-key")
        self.assertEqual(board["judge_census"]["triggered"], 1)
        self.assertEqual(
            board["judge_census"]["fallback_degraded"], 1)
        packet = {"event_id": "e", "bucket_hash": "h",
                  "triggers": ["disagreement"],
                  "candidates": {
                      "A": {"verdict": "pick",
                            "coverage": {HostileKey(): "x"}},
                      "B": {"verdict": "pick"}},
                  "feedback": {HostileKey(): "x"}}
        self.assertIsInstance(
            arbiter_judge.judge_request(packet), dict)
        self.assertIsInstance(arb._strip_secrets(packet), dict)

    def test_attempts_tokens_cost_cleared_without_proof(self):
        def checker(packet, feedback=None, route=None):
            out = verdict()
            out["_meta"] = {
                "model": "deterministic-evidence-checker-v1",
                "provider": "deterministic",
                "route": "deterministic_fallback",
                "transport_attempts": 2, "latency_ms": 5000,
                "tokens_in": 111, "tokens_out": 22, "cost": 3.5}
            return out
        checker.judge_route = "deterministic_fallback"
        checker.judge_provider = "deterministic"
        checker.intended_judge_model = (
            "deterministic-evidence-checker-v1")
        board = self.board(checker, seed="gate-tokens")
        record = board["records"][0]
        census = board["judge_census"]
        self.assertFalse(record["judge_model_attempted"])
        self.assertEqual(record["judge_attempts"], 0)
        self.assertEqual(record["judge_transport_attempts"], 0)
        self.assertIsNone(record["judge_latency_ms"])
        log = record["judge_attempt_log"]
        self.assertEqual(log["attempts"], 0)
        self.assertEqual(log["tokens_in"], 0)
        self.assertEqual(log["tokens_out"], 0)
        self.assertIsNone(log["cost"])
        self.assertEqual(census["judge_attempts"], 0)
        self.assertEqual(census["tokens_in"], 0)
        self.assertEqual(census["tokens_out"], 0)
        self.assertIsNone(census["cost"])
        self.assertEqual(
            arb.coherent_judge_cohort(record),
            "deterministic_fallback_degraded")
        stamp = fallback_group(
            judge_error_kind="circuit_open",
            judge_fallback_cause="circuit_open",
            judge_model_attempted=False,
            model_fact_check_ran=False,
            judge_model_response_received=False,
            judge_attempts=2,
            judge_attempt_log={"attempts": 2, "tokens_in": 111,
                               "tokens_out": 22, "cost": 3.5})
        self.assertIsNone(arb.coherent_judge_cohort(stamp))

    def test_referee_evidence_slot_does_not_break_coherence(self):
        stamp = fallback_group(evidence_measurements={
            "a": {"coverage_slots": {"referee_evidence": 0.0}},
            "b": {"coverage_slots": {"referee_evidence": 0.5}}})
        self.assertEqual(
            arb.coherent_judge_cohort(stamp),
            "deterministic_fallback_degraded")
        census = arb.judge_census([stamp])
        self.assertEqual(census["triggered"], 1)
        self.assertEqual(census["decision_cohorts"]["unknown"], 0)
        # Exact identity aliases and containers still reject.
        self.assertIsNone(arb.coherent_judge_cohort(
            fallback_group(model_id=123)))
        self.assertIsNone(arb.coherent_judge_cohort(
            fallback_group(provider={"name": "gemini_testing"})))


class TwentyFourthReviewRegressionTests(unittest.TestCase):
    def board(self, checker, seed="r24"):
        a, b = split()
        return arb.arbitrate_board([{
            "bucket": bucket(), "a": a, "b": b, "now_ts": NOW,
            "booking_ts": NOW, "seed": seed}], checker=checker)

    def test_principal_source_and_object_identity(self):
        import nightly_settlement
        stamp = judge_group()
        for key in ("principal_name", "decision_source",
                    "generator_name", "sponsor_name",
                    "manufacturer_name", "attribution",
                    "signed_by", "approved_by_name"):
            row = dict(stamp, **{key: "Cerebras"})
            self.assertIsNone(arb.coherent_judge_cohort(row), key)
            merged = nightly_settlement._merge_candidate(
                dict(row, claimed_probability=0.6),
                dict(stamp, claimed_probability=0.6))
            self.assertNotIn(key, merged, key)
        for name in ("principal_name", "decision_source",
                     "generator_name", "effective_principal",
                     "sponsor", "manufacturer_name"):
            class Dynamic:
                judge_route = "gemini_testing"
                judge_provider = "gemini_testing"
                intended_judge_model = "gemini-3.5-flash"
                def __getattr__(self, attr, _name=name):
                    if attr == _name:
                        return "Cerebras"
                    raise AttributeError(attr)
                def __call__(self, packet, feedback=None,
                             route=None):
                    out = verdict()
                    out["_meta"] = {"model": "gemini-3.5-flash",
                                    "provider": "gemini_testing",
                                    "route": "gemini_testing"}
                    return out
            self.assertEqual(
                self.board(Dynamic())["records"][0]
                ["decision_cohort"],
                "deterministic_fallback_degraded", name)
        for key in ("principal_name", "decision_source",
                    "generator_name", "sponsor_name"):
            def sender(request, key=key):
                return {"provider": "gemini_testing",
                        "model": "gemini-3.5-flash", key: "Cerebras",
                        "text": json.dumps(verdict())}
            checker = arbiter_judge.make_judge_checker(
                sender=sender)
            self.assertEqual(
                self.board(checker)["records"][0]
                ["decision_cohort"],
                "deterministic_fallback_degraded", key)
        class Named:
            def __str__(self):
                return "Cerebras"
        for key in ("effective_operator", "operator_name",
                    "company_name", "judge_operator"):
            row = dict(stamp, **{key: Named()})
            self.assertIsNone(arb.coherent_judge_cohort(row), key)
        # Legitimate plural container and referee slot stay.
        row = dict(stamp, decision_sources=["packet"],
                   evidence_measurements={"coverage_slots": {
                       "referee_evidence": 0.0}})
        self.assertEqual(arb.coherent_judge_cohort(row), "judge")

    def test_catalogue_shelf_feed_and_secret_identity_forms(self):
        planted = "PLANTED24TOKEN"
        keys = ["odds_shelf", "odds_feed", "swift_bic",
                "date_of_birth", "odds_pool", "market_array",
                "selection_bundle", "bet_chart", "wager_register",
                "odds_ledger", "market_collection",
                "selection_portfolio", "bet_archive",
                "odds_vault", "market_rack", "selection_matrix",
                "odds_stream", "market_snapshot",
                "selection_universe", "bet_space",
                "place_of_birth", "passport_number",
                "national_insurance_number", "tax_identifier",
                "social_security_number", "card_expiry",
                "security_digits"]
        for key in keys:
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick",
                                "coverage": {key: planted}},
                          "B": {"verdict": "pick"}},
                      "feedback": {key: planted}}
            self.assertNotIn(planted, json.dumps(
                arbiter_judge.judge_request(packet)), key)
            self.assertNotIn(planted, json.dumps(
                arb._strip_secrets(packet)), key)
        texts = [
            "odds feed: alpha24 1.9 beta24 1.9.",
            "odds shelf: alpha24 beta24.",
            "BIC is alpha24 beta24.",
            "date of birth is alpha24 beta24.",
            "place of birth is alpha24 beta24.",
            "passport number is alpha24 beta24.",
            "national insurance number is alpha24 beta24.",
            "tax identifier is alpha24 beta24.",
            "social security number is alpha24 beta24.",
            "card expiry is alpha24 beta24.",
            "security digits are alpha24 beta24.",
        ]
        for text in texts:
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick", "rationale": text},
                          "B": {"verdict": "pick"}},
                      "feedback": {"note": text}}
            for surface in (arbiter_judge.judge_request(packet),
                            arb._strip_secrets(packet)):
                blob = json.dumps(surface)
                self.assertNotIn("alpha24", blob, text)
                self.assertNotIn("beta24", blob, text)

    def test_attempt_proof_coherent_every_cohort(self):
        gate = fallback_group(
            judge_route_attempted=None, judge_provider=None,
            judge_error_kind="credential_route_not_configured",
            judge_fallback_cause=(
                "credential_route_not_configured"),
            judge_model_attempted=False,
            model_fact_check_ran=False,
            judge_model_response_received=False)
        # Pair with no provider allows only no checker kind, so
        # use the Gemini pair for the credential gate shape.
        gate = fallback_group(
            judge_error_kind="credential_route_not_configured",
            judge_fallback_cause=(
                "credential_route_not_configured"),
            judge_model_attempted=False,
            model_fact_check_ran=False,
            judge_model_response_received=False)
        self.assertEqual(
            arb.coherent_judge_cohort(gate),
            "deterministic_fallback_degraded")
        for over in (
                {"judge_attempt_log": {
                    "transport_attempts": 2, "latency_ms": 5000}},
                {"factcheck_log": {
                    "attempts": 2, "tokens_in": 999, "cost": 1.0}},
                {"judge_attempts": 2},
                {"judge_transport_attempts": 2},
                {"judge_latency_ms": 5000.0},
                {"judge_attempts": -1},
                {"judge_transport_attempts": 99}):
            self.assertIsNone(
                arb.coherent_judge_cohort(dict(gate, **over)),
                str(over))
        judge = judge_group(judge_attempts=1,
                            judge_transport_attempts=1,
                            judge_latency_ms=100.0,
                            judge_attempt_log={"attempts": 1})
        self.assertEqual(arb.coherent_judge_cohort(judge), "judge")
        for over in ({"judge_attempts": 0},
                     {"judge_attempts": 0,
                      "judge_transport_attempts": 0,
                      "judge_latency_ms": None},
                     {"judge_latency_ms": 0.0},
                     {"judge_attempt_log": {"attempts": 0}},
                     {"judge_attempts": -1},
                     {"judge_attempts": 99},
                     {"judge_latency_ms": -5.0}):
            self.assertIsNone(
                arb.coherent_judge_cohort(dict(judge, **over)),
                str(over))
        for base in (no_trigger_group(),
                     {"decision_cohort": "producer_fault",
                      "producer_fault": True,
                      "judge_route": "none_producer_fault",
                      "judge_provider": None,
                      "judge_model": (
                          "deterministic-evidence-checker-v1"),
                      "judge_degraded": False,
                      "judge_error_kind": None,
                      "judge_fallback_cause": None,
                      "judge_triggers": [],
                      "model_fact_check_ran": False,
                      "judge_model_attempted": False,
                      "judge_model_response_received": False,
                      "judge_model_decided": False}):
            self.assertIsNotNone(arb.coherent_judge_cohort(base))
            for over in (
                    {"judge_attempts": 2},
                    {"judge_transport_attempts": 2},
                    {"judge_latency_ms": 100.0},
                    {"judge_attempt_log": {
                        "attempts": 1, "tokens_in": 10,
                        "cost": 1.0}}):
                self.assertIsNone(
                    arb.coherent_judge_cohort(dict(base, **over)),
                    str(over))


class TwentyFifthReviewRegressionTests(unittest.TestCase):
    def board(self, checker, seed="r25"):
        a, b = split()
        return arb.arbitrate_board([{
            "bucket": bucket(), "a": a, "b": b, "now_ts": NOW,
            "booking_ts": NOW, "seed": seed}], checker=checker)

    def test_factcheck_alias_and_cross_checked_attempt_proof(self):
        kimi = judge_group(
            judge_route="kimi_judge",
            judge_route_attempted="kimi_judge",
            judge_provider="kimi_token_pass",
            judge_model="kimi-k3.1-pro",
            judge_attempts=1, judge_transport_attempts=1,
            judge_latency_ms=100.0)
        self.assertEqual(arb.coherent_judge_cohort(kimi), "judge")
        self.assertTrue(arb.token_pass_purchase_state([kimi]))
        for field in ("factcheck", "factcheck_log"):
            row = dict(kimi, **{field: {
                "attempts": 0, "latency_ms": 0,
                "tokens_in": 0, "cost": 0}})
            self.assertIsNone(arb.coherent_judge_cohort(row), field)
            self.assertIsNone(
                arb.token_pass_purchase_state([row]), field)
        no_trigger = dict(no_trigger_group(), factcheck={
            "tokens_in": 999, "cost": 1.0})
        self.assertIsNone(arb.coherent_judge_cohort(no_trigger))
        for over in (
                {"judge_attempt_log": {
                    "attempts": 1, "latency_ms": 0}},
                {"factcheck": {"attempts": 1, "latency_ms": 0}},
                {"judge_attempt_log": {"attempts": 2}},
                {"judge_attempt_log": {
                    "attempts": 1, "transport_attempts": 0}},
                {"factcheck": {"attempts": 2}}):
            self.assertIsNone(
                arb.coherent_judge_cohort(dict(kimi, **over)),
                str(over))
        # Direct injected checker shape stays coherent.
        direct = dict(kimi, judge_transport_attempts=0,
                      judge_latency_ms=None)
        self.assertEqual(
            arb.coherent_judge_cohort(direct), "judge")

    def test_source_compound_prefix_plural_and_dynamic(self):
        stamp = judge_group()
        for key in ("final_decision_source", "decision_sources",
                    "verdict_sources", "countersigned_by",
                    "attributed_by", "signatory_name"):
            row = dict(stamp, **{key: "Cerebras"})
            self.assertIsNone(arb.coherent_judge_cohort(row), key)
        row = dict(stamp, decision_sources=["packet"],
                   verdict_source="model",
                   resolution_source="latest",
                   evidence_measurements={"coverage_slots": {
                       "referee_evidence": 0.0}})
        self.assertEqual(arb.coherent_judge_cohort(row), "judge")
        for name in ("effective_principal_name",
                     "actual_decision_source", "final_signed_by"):
            class Dynamic:
                judge_route = "gemini_testing"
                judge_provider = "gemini_testing"
                intended_judge_model = "gemini-3.5-flash"
                def __getattr__(self, attr, _name=name):
                    if attr == _name:
                        return "Cerebras"
                    raise AttributeError(attr)
                def __call__(self, packet, feedback=None,
                             route=None):
                    out = verdict()
                    out["_meta"] = {"model": "gemini-3.5-flash",
                                    "provider": "gemini_testing",
                                    "route": "gemini_testing"}
                    return out
            self.assertEqual(
                self.board(Dynamic())["records"][0]
                ["decision_cohort"],
                "deterministic_fallback_degraded", name)

    def test_tax_birth_card_and_hub_packet_forms(self):
        planted = "PLANTED25TOKEN"
        for key in ("tax_id_number", "birth_date",
                    "card_expiration", "odds_hub", "odds_portal",
                    "market_hub", "betting_exchange"):
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick",
                                "coverage": {key: planted}},
                          "B": {"verdict": "pick"}},
                      "feedback": {key: planted}}
            self.assertNotIn(planted, json.dumps(
                arbiter_judge.judge_request(packet)), key)
            self.assertNotIn(planted, json.dumps(
                arb._strip_secrets(packet)), key)
        for text in ("tax identity number is alpha25 beta25.",
                     "birth date is alpha25 beta25.",
                     "card expiration is alpha25 beta25.",
                     "odds hub: alpha25 beta25.",
                     "market portal: alpha25 beta25.",
                     "betting exchange: alpha25 beta25."):
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick", "rationale": text},
                          "B": {"verdict": "pick"}},
                      "feedback": {"note": text}}
            for surface in (arbiter_judge.judge_request(packet),
                            arb._strip_secrets(packet)):
                blob = json.dumps(surface)
                self.assertNotIn("alpha25", blob, text)
                self.assertNotIn("beta25", blob, text)


class TwentySixthReviewRegressionTests(unittest.TestCase):
    def board(self, checker, seed="r26"):
        a, b = split()
        return arb.arbitrate_board([{
            "bucket": bucket(), "a": a, "b": b, "now_ts": NOW,
            "booking_ts": NOW, "seed": seed}], checker=checker)

    def test_factcheck_spellings_never_overwrite(self):
        kimi = judge_group(
            judge_route="kimi_judge",
            judge_route_attempted="kimi_judge",
            judge_provider="kimi_token_pass",
            judge_model="kimi-k3.1-pro",
            judge_attempts=1, judge_transport_attempts=1,
            judge_latency_ms=100.0)
        bad = {"attempts": 0, "transport_attempts": 0,
               "latency_ms": 0, "tokens_in": 999, "cost": 1.0}
        good = {"attempts": 1, "transport_attempts": 1,
                "latency_ms": 50.0, "tokens_in": 10,
                "cost": None}
        for first, second in (("factcheck_log", "factcheck"),
                              ("factcheck", "factcheck_log")):
            row = dict(kimi, **{first: dict(bad),
                                second: dict(good)})
            self.assertIsNone(arb.coherent_judge_cohort(row))
            self.assertIsNone(
                arb.token_pass_purchase_state([row]))
            census = arb.judge_census([row])
            self.assertEqual(census["judge_decided"], 0)
            self.assertEqual(
                census["decision_cohorts"]["unknown"], 1)
        for first, second in (("factcheck_log", "factcheck"),
                              ("factcheck", "factcheck_log")):
            row = dict(no_trigger_group(), **{
                first: {"tokens_in": 999, "cost": 1.0},
                second: {"tokens_in": 0, "cost": 0}})
            self.assertIsNone(arb.coherent_judge_cohort(row))

    def test_attribution_by_source_and_dynamic_forms(self):
        stamp = judge_group()
        for key in ("generated_by", "powered_by", "produced_by",
                    "provided_by", "supplied_by", "operated_by",
                    "created_by", "owned_by", "endorsed_by",
                    "written_by", "built_by", "developed_by",
                    "published_by", "verified_by", "reviewed_by",
                    "adjudicated_by", "decided_via", "resolved_by",
                    "chosen_by", "ruling_source",
                    "decision_source_xyz", "pick_source_ref",
                    "source_of_decision", "signatories",
                    "attribution_name", "judge_resolution_source"):
            row = dict(stamp, **{key: "Cerebras"})
            self.assertIsNone(arb.coherent_judge_cohort(row), key)
        row = dict(stamp, decision_sources=["packet"],
                   verdict_source="model",
                   resolution_source="pinned",
                   judge_resolution_source="latest")
        self.assertEqual(arb.coherent_judge_cohort(row), "judge")
        for name in ("official_decision_source", "live_signed_by",
                     "underlying_principal_name", "generated_by",
                     "powered_by", "effective_generated_by",
                     "final_ruling_source", "official_signatory",
                     "signatories"):
            class Dynamic:
                judge_route = "gemini_testing"
                judge_provider = "gemini_testing"
                intended_judge_model = "gemini-3.5-flash"
                def __getattr__(self, attr, _name=name):
                    if attr == _name:
                        return "Cerebras"
                    raise AttributeError(attr)
                def __call__(self, packet, feedback=None,
                             route=None):
                    out = verdict()
                    out["_meta"] = {"model": "gemini-3.5-flash",
                                    "provider": "gemini_testing",
                                    "route": "gemini_testing"}
                    return out
            self.assertEqual(
                self.board(Dynamic())["records"][0]
                ["decision_cohort"],
                "deterministic_fallback_degraded", name)

    def test_tax_card_centre_store_packet_forms(self):
        planted = "PLANTED26TOKEN"
        keys = ["tax_number", "taxpayer_id", "taxpayer_number",
                "birthplace", "birth_place", "card_exp",
                "national_id", "national_id_number",
                "identity_number", "credit_card", "debit_card",
                "mother_maiden", "odds_centre", "odds_center",
                "market_centre", "betting_centre", "odds_store",
                "odds_shop", "market_store", "betting_store",
                "betting_shop", "odds_depot", "odds_warehouse",
                "selection_store", "price_store", "quote_hub",
                "quotes_portal", "line_hub", "lines_portal",
                "book_hub", "sportsbook_hub", "bookmaker_portal"]
        for key in keys:
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick",
                                "coverage": {key: planted}},
                          "B": {"verdict": "pick"}},
                      "feedback": {key: planted}}
            self.assertNotIn(planted, json.dumps(
                arbiter_judge.judge_request(packet)), key)
            self.assertNotIn(planted, json.dumps(
                arb._strip_secrets(packet)), key)
        texts = ["tax number is alpha26 beta26.",
                 "taxpayer id is alpha26 beta26.",
                 "birthplace is alpha26 beta26.",
                 "card exp is alpha26 beta26.",
                 "odds centre: alpha26 beta26.",
                 "odds store: alpha26 beta26.",
                 "betting shop: alpha26 beta26.",
                 "quote hub: alpha26 beta26.",
                 "line hub: alpha26 beta26.",
                 "bookmaker portal: alpha26 beta26.",
                 "national id is alpha26 beta26.",
                 "identity number is alpha26 beta26.",
                 "credit card is alpha26 beta26.",
                 "mother maiden is alpha26 beta26."]
        for text in texts:
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick", "rationale": text},
                          "B": {"verdict": "pick"}},
                      "feedback": {"note": text}}
            for surface in (arbiter_judge.judge_request(packet),
                            arb._strip_secrets(packet)):
                blob = json.dumps(surface)
                self.assertNotIn("alpha26", blob, text)
                self.assertNotIn("beta26", blob, text)


class TwentySeventhReviewRegressionTests(unittest.TestCase):
    def board(self, checker, seed="r27"):
        a, b = split()
        return arb.arbitrate_board([{
            "bucket": bucket(), "a": a, "b": b, "now_ts": NOW,
            "booking_ts": NOW, "seed": seed}], checker=checker)

    def test_attribution_provenance_and_prefix_forms(self):
        stamp = judge_group()
        for key in ("selected_by", "produced_via",
                    "generated_through", "decision_attribution",
                    "verdict_provenance", "official_signatories",
                    "official_attribution_name", "live_signatories",
                    "underlying_attribution_name"):
            row = dict(stamp, **{key: "Cerebras"})
            self.assertIsNone(arb.coherent_judge_cohort(row), key)
        row = dict(stamp, decision_sources=["packet"],
                   verdict_source="model",
                   resolution_source="latest",
                   judge_resolution_source="pinned")
        self.assertEqual(arb.coherent_judge_cohort(row), "judge")
        for name in ("official_provider_name", "live_model_name",
                     "underlying_route_name",
                     "verified_provider_name",
                     "trusted_decision_source",
                     "authoritative_generated_by",
                     "canonical_signatories", "selected_by",
                     "decision_attribution"):
            class Dynamic:
                judge_route = "gemini_testing"
                judge_provider = "gemini_testing"
                intended_judge_model = "gemini-3.5-flash"
                def __getattr__(self, attr, _name=name):
                    if attr == _name:
                        return "Cerebras"
                    raise AttributeError(attr)
                def __call__(self, packet, feedback=None,
                             route=None):
                    out = verdict()
                    out["_meta"] = {"model": "gemini-3.5-flash",
                                    "provider": "gemini_testing",
                                    "route": "gemini_testing"}
                    return out
            self.assertEqual(
                self.board(Dynamic())["records"][0]
                ["decision_cohort"],
                "deterministic_fallback_degraded", name)

    def test_terminal_marketplace_and_card_packet_forms(self):
        planted = "PLANTED27TOKEN"
        for key in ("quote_terminal", "terminal_quote",
                    "line_kiosk", "odds_marketplace",
                    "tax_reference", "birth_city",
                    "card_valid_thru", "identity_card",
                    "bank_card", "card_details"):
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick",
                                "coverage": {key: planted}},
                          "B": {"verdict": "pick"}},
                      "feedback": {key: planted}}
            self.assertNotIn(planted, json.dumps(
                arbiter_judge.judge_request(packet)), key)
            self.assertNotIn(planted, json.dumps(
                arb._strip_secrets(packet)), key)
        for text in ("quote terminal: alpha27 beta27.",
                     "terminal quote: alpha27 beta27.",
                     "quote centres: alpha27 beta27.",
                     "centres quote: alpha27 beta27.",
                     "books warehouse: alpha27 beta27.",
                     "tax identification number is alpha27 beta27.",
                     "taxpayer identification number is alpha27 beta27.",
                     "birth city is alpha27 beta27.",
                     "card valid thru is alpha27 beta27.",
                     "identity card is alpha27 beta27.",
                     "bank card is alpha27 beta27."):
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick", "rationale": text},
                          "B": {"verdict": "pick"}},
                      "feedback": {"note": text}}
            for surface in (arbiter_judge.judge_request(packet),
                            arb._strip_secrets(packet)):
                blob = json.dumps(surface)
                self.assertNotIn("alpha27", blob, text)
                self.assertNotIn("beta27", blob, text)

    def test_attempt_log_aliases_and_cross_log_values(self):
        kimi = judge_group(
            judge_route="kimi_judge",
            judge_route_attempted="kimi_judge",
            judge_provider="kimi_token_pass",
            judge_model="kimi-k3.1-pro",
            judge_attempts=1, judge_transport_attempts=1,
            judge_latency_ms=100.0)
        bad = {"attempts": 0, "transport_attempts": 0,
               "latency_ms": 0, "tokens_in": 999, "cost": 9.9}
        for field in ("fact_check", "factcheck_attempt_log",
                      "attempt_log", "judge_log"):
            row = dict(kimi, **{field: dict(bad)})
            self.assertIsNone(arb.coherent_judge_cohort(row), field)
            self.assertIsNone(
                arb.token_pass_purchase_state([row]), field)
            row = dict(no_trigger_group(), **{field: dict(bad)})
            self.assertIsNone(arb.coherent_judge_cohort(row), field)
        for over in (
                {"factcheck": {"attempts": 1, "tokens_in": 10,
                               "tokens_out": 2, "cost": 0.1},
                 "judge_attempt_log": {
                     "attempts": 1, "tokens_in": 999,
                     "tokens_out": 99, "cost": 9.9}},
                {"factcheck": {"attempts": 1, "latency_ms": 50},
                 "judge_attempt_log": {
                     "attempts": 1, "latency_ms": 999}},
                {"judge_attempt_log": {
                    "attempts": 1, "latency_ms": 999}},
                {"factcheck": {"attempts": 1,
                               "thinking_tokens": 5},
                 "judge_attempt_log": {
                     "attempts": 1, "thinking_tokens": 9}},
                {"factcheck": {"attempts": 1,
                               "cached_tokens": 5},
                 "judge_attempt_log": {
                     "attempts": 1, "cached_tokens": 9}}):
            row = dict(kimi, **over)
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              str(over))
            self.assertIsNone(
                arb.token_pass_purchase_state([row]), str(over))


class TwentyEighthReviewRegressionTests(unittest.TestCase):
    def board(self, checker, seed="r28"):
        a, b = split()
        return arb.arbitrate_board([{
            "bucket": bucket(), "a": a, "b": b, "now_ts": NOW,
            "booking_ts": NOW, "seed": seed}], checker=checker)

    def test_confirmed_prefix_and_party_identity_forms(self):
        stamp = judge_group()
        for key in ("chosen_through", "generated_with",
                    "created_via", "made_by", "composed_by",
                    "drafted_by", "prepared_by", "submitted_by",
                    "presented_by", "backed_by", "funded_by",
                    "run_by", "managed_by", "controlled_by",
                    "governed_by", "opinion_by", "finding_by",
                    "conclusion_by", "determination_by",
                    "resolution_by", "settled_by", "ratified_by",
                    "sanctioned_by", "licensed_by",
                    "registered_by", "witnessed_by",
                    "signing_party", "signing_authority",
                    "attesting_party", "certifying_party",
                    "credit_line", "byline", "derivation",
                    "lineage"):
            row = dict(stamp, **{key: "Cerebras"})
            self.assertIsNone(arb.coherent_judge_cohort(row), key)
        for name in ("confirmed_provider_name",
                     "genuine_model_name", "certified_route_name",
                     "validated_provider", "authenticated_model",
                     "designated_provider_name",
                     "declared_provider_name",
                     "verified_provenance", "trusted_attribution",
                     "genuine_signatories",
                     "confirmed_attribution_name",
                     "authoritative_producer"):
            class Dynamic:
                judge_route = "gemini_testing"
                judge_provider = "gemini_testing"
                intended_judge_model = "gemini-3.5-flash"
                def __getattr__(self, attr, _name=name):
                    if attr == _name:
                        return "Cerebras"
                    raise AttributeError(attr)
                def __call__(self, packet, feedback=None,
                             route=None):
                    out = verdict()
                    out["_meta"] = {"model": "gemini-3.5-flash",
                                    "provider": "gemini_testing",
                                    "route": "gemini_testing"}
                    return out
            self.assertEqual(
                self.board(Dynamic())["records"][0]
                ["decision_cohort"],
                "deterministic_fallback_degraded", name)

    def test_bazaar_showroom_and_identity_document_packet(self):
        planted = "PLANTED28TOKEN"
        keys = ["quote_bazaar", "odds_showroom", "line_booth",
                "price_counter", "bet_stand", "wager_desk",
                "quote_window", "odds_gallery", "line_arcade",
                "market_emporium", "price_plaza", "bet_pavilion",
                "quote_concourse", "odds_atrium", "line_lobby",
                "market_hall", "quote_yard", "odds_dock",
                "line_cabinet", "market_drawer",
                "tax_file_number", "tax_registration_number",
                "birth_town", "birth_village", "birth_country",
                "birth_county", "birth_state", "card_valid_until",
                "card_valid_to", "valid_thru", "valid_until",
                "identity_document", "identity_document_number",
                "driver_licence_number", "drivers_license_number",
                "social_insurance_number",
                "health_insurance_number", "voter_id_number",
                "residence_permit_number", "work_permit_number",
                "account_holder_name", "card_holder_name",
                "payment_account", "payment_instrument",
                "bank_statement", "bank_instrument",
                "card_issue_date"]
        for key in keys:
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick",
                                "coverage": {key: planted}},
                          "B": {"verdict": "pick"}},
                      "feedback": {key: planted}}
            self.assertNotIn(planted, json.dumps(
                arbiter_judge.judge_request(packet)), key)
            self.assertNotIn(planted, json.dumps(
                arb._strip_secrets(packet)), key)
        texts = ["quote bazaar: alpha28 beta28.",
                 "bazaar quote: alpha28 beta28.",
                 "odds showroom: alpha28 beta28.",
                 "line booth: alpha28 beta28.",
                 "market stall: alpha28 beta28.",
                 "price counter: alpha28 beta28.",
                 "tax file number is alpha28 beta28.",
                 "birth town is alpha28 beta28.",
                 "card valid until is alpha28 beta28.",
                 "valid thru is alpha28 beta28.",
                 "identity document number is alpha28 beta28.",
                 "driver licence number is alpha28 beta28.",
                 "social insurance number is alpha28 beta28.",
                 "tax registration number is alpha28 beta28.",
                 "taxpayer reference is alpha28 beta28.",
                 "birth country is alpha28 beta28.",
                 "card holder name is alpha28 beta28.",
                 "payment instrument is alpha28 beta28.",
                 "national identity card is alpha28 beta28."]
        for text in texts:
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick", "rationale": text},
                          "B": {"verdict": "pick"}},
                      "feedback": {"note": text}}
            for surface in (arbiter_judge.judge_request(packet),
                            arb._strip_secrets(packet)):
                blob = json.dumps(surface)
                self.assertNotIn("alpha28", blob, text)
                self.assertNotIn("beta28", blob, text)

    def test_attempt_history_alias_and_field_alias_clashes(self):
        kimi = judge_group(
            judge_route="kimi_judge",
            judge_route_attempted="kimi_judge",
            judge_provider="kimi_token_pass",
            judge_model="kimi-k3.1-pro",
            judge_attempts=1, judge_transport_attempts=1,
            judge_latency_ms=100.0)
        bad = {"attempts": 0, "transport_attempts": 0,
               "latency_ms": 0, "tokens_in": 999, "cost": 9.9}
        for field in ("attempt_history", "factcheck_history",
                      "fact_check_history", "attempt_record",
                      "factcheck_record", "call_log",
                      "request_log", "response_log",
                      "execution_log", "run_log", "audit_log",
                      "proof_log", "attempts_log", "factchecks"):
            row = dict(kimi, **{field: dict(bad)})
            self.assertIsNone(arb.coherent_judge_cohort(row), field)
            self.assertIsNone(
                arb.token_pass_purchase_state([row]), field)
            census = arb.judge_census([row])
            self.assertEqual(census["judge_decided"], 0, field)
        for field, first, second in (
                ("input_tokens", 10, 999),
                ("prompt_tokens", 10, 999),
                ("total_tokens", 12, 1098),
                ("reasoning_tokens", 5, 9),
                ("cache_read_tokens", 5, 9),
                ("duration_ms", 50, 999),
                ("elapsed_ms", 50, 999),
                ("cost_usd", 0.1, 9.9),
                ("retries", 1, 2)):
            row = dict(
                kimi,
                factcheck={"attempts": 1, field: first},
                judge_attempt_log={"attempts": 1, field: second})
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              field)
        for over in (
                {"judge_attempt_log": {
                    "attempts": 1, "error_kind": "timeout"}},
                {"judge_attempt_log": {
                    "attempts": 1, "decided": False}},
                {"factcheck": {
                    "attempts": 1, "response_received": False}}):
            self.assertIsNone(
                arb.coherent_judge_cohort(dict(kimi, **over)),
                str(over))
        fallback = fallback_group(
            judge_attempts=1, judge_transport_attempts=1,
            judge_latency_ms=100.0,
            judge_attempt_log={"attempts": 1,
                               "transport_attempts": 1,
                               "latency_ms": 100.0,
                               "tokens_in": 10, "cost": 0.1},
            factcheck={"attempts": 1, "transport_attempts": 1,
                       "latency_ms": 999.0, "tokens_in": 999,
                       "cost": 9.9})
        self.assertIsNone(arb.coherent_judge_cohort(fallback))


class TwentyNinthReviewRegressionTests(unittest.TestCase):
    def board(self, checker, seed="r29"):
        a, b = split()
        return arb.arbitrate_board([{
            "bucket": bucket(), "a": a, "b": b, "now_ts": NOW,
            "booking_ts": NOW, "seed": seed}], checker=checker)

    def test_authorised_prefix_and_opinion_source_forms(self):
        stamp = judge_group()
        for key in ("opinion_source", "finding_source",
                    "conclusion_source", "determination_source",
                    "sanctioned_source", "source_of_opinion",
                    "source_of_finding"):
            row = dict(stamp, **{key: "Cerebras"})
            self.assertIsNone(arb.coherent_judge_cohort(row), key)
        for name in ("authorised_model",
                     "authorized_provider_name",
                     "legitimate_route", "real_model",
                     "true_provider", "sanctioned_model_name",
                     "attested_provider"):
            class Dynamic:
                judge_route = "gemini_testing"
                judge_provider = "gemini_testing"
                intended_judge_model = "gemini-3.5-flash"
                def __getattr__(self, attr, _name=name):
                    if attr == _name:
                        return "Cerebras"
                    raise AttributeError(attr)
                def __call__(self, packet, feedback=None,
                             route=None):
                    out = verdict()
                    out["_meta"] = {"model": "gemini-3.5-flash",
                                    "provider": "gemini_testing",
                                    "route": "gemini_testing"}
                    return out
            self.assertEqual(
                self.board(Dynamic())["records"][0]
                ["decision_cohort"],
                "deterministic_fallback_degraded", name)

    def test_fair_boutique_and_bank_details_packet_forms(self):
        planted = "PLANTED29TOKEN"
        for key in ("odds_fair", "odds_boutique", "betting_tent",
                    "market_forum", "quote_square", "bank_details",
                    "driving_licence", "tax_code", "voter_card",
                    "identity_paper", "residence_card",
                    "payment_details", "account_details"):
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick",
                                "coverage": {key: planted}},
                          "B": {"verdict": "pick"}},
                      "feedback": {key: planted}}
            self.assertNotIn(planted, json.dumps(
                arbiter_judge.judge_request(packet)), key)
            self.assertNotIn(planted, json.dumps(
                arb._strip_secrets(packet)), key)
        for text in ("odds fair: alpha29 beta29.",
                     "betting tent: alpha29 beta29.",
                     "bank details are alpha29 beta29.",
                     "driving licence is alpha29 beta29.",
                     "voter card is alpha29 beta29.",
                     "tax code is alpha29 beta29.",
                     "identity paper is alpha29 beta29.",
                     "residence card is alpha29 beta29.",
                     "payment details are alpha29 beta29.",
                     "account details are alpha29 beta29."):
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick", "rationale": text},
                          "B": {"verdict": "pick"}},
                      "feedback": {"note": text}}
            for surface in (arbiter_judge.judge_request(packet),
                            arb._strip_secrets(packet)):
                blob = json.dumps(surface)
                self.assertNotIn("alpha29", blob, text)
                self.assertNotIn("beta29", blob, text)

    def test_attempt_ledger_and_seconds_field_aliases(self):
        kimi = judge_group(
            judge_route="kimi_judge",
            judge_route_attempted="kimi_judge",
            judge_provider="kimi_token_pass",
            judge_model="kimi-k3.1-pro",
            judge_attempts=1, judge_transport_attempts=1,
            judge_latency_ms=100.0)
        bad = {"attempts": 0, "transport_attempts": 0,
               "latency_ms": 0, "tokens_in": 999, "cost": 9.9}
        for field in ("attempt_ledger", "call_journal",
                      "request_trace", "response_transcript",
                      "execution_diary", "audit_trail",
                      "proof_bundle", "attempt_archive"):
            row = dict(kimi, **{field: dict(bad)})
            self.assertIsNone(arb.coherent_judge_cohort(row), field)
            self.assertIsNone(
                arb.token_pass_purchase_state([row]), field)
            census = arb.judge_census([row])
            self.assertEqual(census["judge_decided"], 0, field)
        for field, first, second in (
                ("prompt_token_count", 10, 999),
                ("input_token_count", 10, 999),
                ("output_token_count", 2, 99),
                ("total_token_count", 12, 1098),
                ("reasoning_token_count", 5, 9),
                ("cached_input_token_count", 5, 9),
                ("elapsed_seconds", 0.05, 0.999),
                ("duration_seconds", 0.05, 0.999),
                ("latency_seconds", 0.05, 0.999),
                ("cost_amount", 0.1, 9.9),
                ("transport_retries", 1, 2),
                ("retry_attempts", 1, 2),
                ("attempt_total", 1, 2)):
            row = dict(
                kimi,
                factcheck={"attempts": 1, field: first},
                judge_attempt_log={"attempts": 1, field: second})
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              field)
            self.assertIsNone(
                arb.token_pass_purchase_state([row]), field)


class ThirtiethReviewRegressionTests(unittest.TestCase):
    def board(self, checker, seed="r30"):
        a, b = split()
        return arb.arbitrate_board([{
            "bucket": bucket(), "a": a, "b": b, "now_ts": NOW,
            "booking_ts": NOW, "seed": seed}], checker=checker)

    def test_dynamic_vocabulary_and_authority_stamp_forms(self):
        stamp = judge_group()
        for key in ("assessment_source", "evaluation_source",
                    "review_source", "verdict_by", "ruling_by",
                    "judgment_by", "answer_by", "call_by",
                    "record_by", "pick_by", "outcome_by",
                    "ruling_authority", "decision_authority",
                    "opinion_authority", "sanctioning_body",
                    "approving_body", "certifying_body",
                    "signing_body", "attesting_body",
                    "issuing_authority", "governing_body",
                    "controlling_party", "managing_party",
                    "decision_body", "verdict_body",
                    "source_of_assessment", "assessment_by",
                    "evaluation_by", "review_by", "appraisal_by",
                    "tribunal", "panel", "bench", "jury",
                    "arbitrator", "mediator", "ombudsman",
                    "magistrate"):
            row = dict(stamp, **{key: "Cerebras"})
            self.assertIsNone(arb.coherent_judge_cohort(row), key)
        for name in ("authorised_vendor", "authorized_checker",
                     "legitimate_source", "real_vendor_name",
                     "true_checker", "sanctioned_decision_source",
                     "attested_signed_by", "opinion_source",
                     "finding_source", "conclusion_source",
                     "determination_source", "sanctioned_source",
                     "source_of_opinion", "source_of_finding",
                     "authorised_decision_source",
                     "legitimate_signed_by", "authorised_producer",
                     "sanctioned_producer", "real_producer_name",
                     "attested_opinion_source",
                     "authorised_opinion_by",
                     "verified_opinion_source",
                     "official_opinion_source"):
            class Dynamic:
                judge_route = "gemini_testing"
                judge_provider = "gemini_testing"
                intended_judge_model = "gemini-3.5-flash"
                def __getattr__(self, attr, _name=name):
                    if attr == _name:
                        return "Cerebras"
                    raise AttributeError(attr)
                def __call__(self, packet, feedback=None,
                             route=None):
                    out = verdict()
                    out["_meta"] = {"model": "gemini-3.5-flash",
                                    "provider": "gemini_testing",
                                    "route": "gemini_testing"}
                    return out
            self.assertEqual(
                self.board(Dynamic())["records"][0]
                ["decision_cohort"],
                "deterministic_fallback_degraded", name)

    def test_carnival_expo_and_health_card_packet_forms(self):
        planted = "PLANTED30TOKEN"
        keys = ["odds_carnival", "betting_expo", "odds_festival",
                "quote_fete", "wager_carnival", "expo_betting",
                "odds_exhibition", "market_convention",
                "price_summit", "betting_conference",
                "odds_gathering", "quote_assembly", "health_card",
                "insurance_card", "wallet_address",
                "crypto_wallet", "biometric_id",
                "fingerprint_id", "face_id", "voiceprint",
                "medical_record", "health_record", "work_card",
                "national_card", "citizen_card", "resident_card",
                "permit_card", "licence_card", "license_card",
                "travel_document", "birth_certificate",
                "marriage_certificate", "benefit_card",
                "pension_card", "student_card", "employee_card"]
        for key in keys:
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick",
                                "coverage": {key: planted}},
                          "B": {"verdict": "pick"}},
                      "feedback": {key: planted}}
            self.assertNotIn(planted, json.dumps(
                arbiter_judge.judge_request(packet)), key)
            self.assertNotIn(planted, json.dumps(
                arb._strip_secrets(packet)), key)
        for text in ("odds carnival: alpha30 beta30.",
                     "betting expo: alpha30 beta30.",
                     "carnival odds: alpha30 beta30.",
                     "health card is alpha30 beta30.",
                     "passbook is alpha30 beta30.",
                     "bank book is alpha30 beta30.",
                     "wallet address is alpha30 beta30.",
                     "birth certificate is alpha30 beta30.",
                     "travel document is alpha30 beta30.",
                     "medical record is alpha30 beta30.",
                     "insurance card is alpha30 beta30.",
                     "work card is alpha30 beta30.",
                     "national card is alpha30 beta30.",
                     "cheque book is alpha30 beta30."):
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick", "rationale": text},
                          "B": {"verdict": "pick"}},
                      "feedback": {"note": text}}
            for surface in (arbiter_judge.judge_request(packet),
                            arb._strip_secrets(packet)):
                blob = json.dumps(surface)
                self.assertNotIn("alpha30", blob, text)
                self.assertNotIn("beta30", blob, text)

    def test_attempt_register_and_top_level_canonical(self):
        kimi = judge_group(
            judge_route="kimi_judge",
            judge_route_attempted="kimi_judge",
            judge_provider="kimi_token_pass",
            judge_model="kimi-k3.1-pro",
            judge_attempts=1, judge_transport_attempts=1,
            judge_latency_ms=100.0,
            judge_attempt_log={"attempts": 1,
                               "transport_attempts": 1,
                               "latency_ms": 100.0,
                               "tokens_in": 10, "tokens_out": 2,
                               "total_tokens": 12, "cost": 0.1})
        self.assertEqual(arb.coherent_judge_cohort(kimi), "judge")
        bad = {"attempts": 0, "transport_attempts": 0,
               "latency_ms": 0, "tokens_in": 999, "cost": 9.9}
        for field in ("attempt_register", "call_register",
                      "request_register", "audit_register",
                      "proof_register", "attempt_file",
                      "call_file", "attempt_dossier",
                      "proof_dossier", "attempt_folder",
                      "proof_packet", "attempt_book",
                      "call_chronicle", "audit_minutes",
                      "verdict_ledger", "decision_ledger",
                      "attempt_notes", "proof_notes", "call_notes",
                      "execution_register", "run_register",
                      "response_register"):
            row = dict(kimi, **{field: dict(bad)})
            self.assertIsNone(arb.coherent_judge_cohort(row), field)
            self.assertIsNone(
                arb.token_pass_purchase_state([row]), field)
            census = arb.judge_census([row])
            self.assertEqual(census["judge_decided"], 0, field)
        for field, first, second in (
                ("input_token_total", 10, 999),
                ("prompt_token_total", 10, 999),
                ("output_token_total", 2, 99),
                ("completion_token_count", 2, 99),
                ("reasoning_token_total", 5, 9),
                ("cached_token_count", 5, 9),
                ("cache_token_count", 5, 9),
                ("total_cost", 0.1, 9.9),
                ("cost_total", 0.1, 9.9),
                ("amount_usd", 0.1, 9.9),
                ("charge_usd", 0.1, 9.9),
                ("billed_amount", 0.1, 9.9),
                ("total_attempts", 1, 2),
                ("attempts_total", 1, 2),
                ("attempt_number", 1, 2),
                ("try_count", 1, 2),
                ("call_count", 1, 2),
                ("request_count", 1, 2),
                ("transport_tries", 1, 2),
                ("retry_total", 1, 2),
                ("retries_total", 1, 2),
                ("total_latency_ms", 100, 999),
                ("latency_total_ms", 100, 999),
                ("time_ms", 100, 999),
                ("runtime_ms", 100, 999),
                ("elapsed_time_ms", 100, 999),
                ("wall_time_ms", 100, 999),
                ("response_time_ms", 100, 999),
                ("elapsed_secs", 0.1, 0.999),
                ("duration_secs", 0.1, 0.999),
                ("latency_secs", 0.1, 0.999),
                ("time_seconds", 0.1, 0.999),
                ("runtime_seconds", 0.1, 0.999),
                ("tokens", 12, 1098),
                ("token_total", 12, 1098),
                ("usage_tokens", 12, 1098)):
            row = dict(
                kimi,
                factcheck={"attempts": 1, field: first},
                judge_attempt_log=dict(
                    kimi["judge_attempt_log"],
                    **{field: second}))
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              field)
        for field, value in (
                ("tokens_in", 999), ("tokens_out", 99),
                ("total_tokens", 1098), ("cost", 9.9),
                ("cost_usd", 9.9), ("latency_seconds", 0.999),
                ("attempts", 2), ("transport_attempts", 2),
                ("retries", 2), ("judge_tokens_in", 999),
                ("judge_cost", 9.9),
                ("judge_total_tokens", 1098)):
            row = dict(kimi, **{field: value})
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              field)
            self.assertIsNone(
                arb.token_pass_purchase_state([row]), field)


class ThirtyFirstReviewRegressionTests(unittest.TestCase):
    def test_selection_authority_panel_officer_identity(self):
        stamp = judge_group()
        for key in ("selection_by", "choice_by", "choice_source",
                    "source_of_selection", "source_of_choice",
                    "selection_authority", "choice_authority",
                    "verdict_authority", "ruling_body",
                    "judgment_body", "opinion_body",
                    "assessment_body", "evaluation_party",
                    "review_party", "appraisal_party",
                    "verdict_party", "adjudication_by",
                    "arbitration_by", "source_of_adjudication",
                    "source_of_arbitration", "finding_authority",
                    "conclusion_authority",
                    "determination_authority",
                    "resolution_authority", "outcome_authority",
                    "pick_authority", "assessment_authority",
                    "evaluation_authority", "review_authority",
                    "court", "judiciary", "council", "commission",
                    "committee", "review_board", "appeals_board",
                    "hearing_panel", "decision_panel",
                    "review_panel", "verdict_panel",
                    "judging_panel", "panel_name", "bench_name",
                    "opinion_via", "opinion_through",
                    "opinion_from", "verdict_via", "verdict_from",
                    "assessment_from", "decided_from",
                    "chosen_from", "selected_from",
                    "generated_from", "produced_from",
                    "created_from", "made_via", "credit",
                    "acknowledgement", "source_credit",
                    "derived_from", "sourced_from", "sourced_by",
                    "emanated_from", "issued_from", "issued_via",
                    "approved_via", "certified_via", "signed_via",
                    "signing_officer", "approving_officer",
                    "decision_officer", "review_officer",
                    "responsible_party", "deciding_party",
                    "deciding_body", "deciding_authority"):
            row = dict(stamp, **{key: "Cerebras"})
            self.assertIsNone(arb.coherent_judge_cohort(row), key)
        for name in ("selection_by", "choice_source",
                     "verdict_authority", "review_board",
                     "decision_panel", "panel_name", "opinion_via",
                     "sourced_by", "signing_officer",
                     "deciding_party", "court", "committee",
                     "authorised_selection_by",
                     "verified_choice_source",
                     "official_verdict_authority"):
            class Dynamic:
                judge_route = "gemini_testing"
                judge_provider = "gemini_testing"
                intended_judge_model = "gemini-3.5-flash"
                def __getattr__(self, attr, _name=name):
                    if attr == _name:
                        return "Cerebras"
                    raise AttributeError(attr)
                def __call__(self, packet, feedback=None,
                             route=None):
                    out = verdict()
                    out["_meta"] = {"model": "gemini-3.5-flash",
                                    "provider": "gemini_testing",
                                    "route": "gemini_testing"}
                    return out
            a, b = split()
            board = arb.arbitrate_board([{
                "bucket": bucket(), "a": a, "b": b,
                "now_ts": NOW, "booking_ts": NOW,
                "seed": "r31"}], checker=Dynamic())
            self.assertEqual(
                board["records"][0]["decision_cohort"],
                "deterministic_fallback_degraded", name)

    def test_jamboree_and_library_card_packet_forms(self):
        planted = "PLANTED31TOKEN"
        keys = ["odds_jamboree", "betting_gala", "quote_parade",
                "market_rally", "odds_roadshow",
                "betting_showcase", "quote_symposium",
                "odds_colloquium", "market_meetup",
                "betting_mixer", "odds_soiree", "quote_banquet",
                "wager_feast", "odds_picnic", "library_card",
                "membership_card", "loyalty_card", "gift_card",
                "medical_history", "health_history",
                "dental_record", "vaccination_record",
                "vaccination_card", "visa_number",
                "visa_document", "work_visa", "student_visa",
                "residence_document", "citizenship_certificate",
                "death_certificate", "divorce_certificate",
                "crypto_address", "bitcoin_wallet",
                "ethereum_address", "bitcoin_address",
                "solana_wallet", "solana_address",
                "retinal_scan", "iris_scan", "palm_print",
                "dna_profile", "facial_recognition", "voice_id",
                "thumbprint", "health_certificate",
                "medical_certificate",
                "vaccination_certificate",
                "insurance_certificate",
                "identity_certificate", "travel_card",
                "entry_permit", "cheque_stub", "bank_draft",
                "money_order"]
        for key in keys:
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick",
                                "coverage": {key: planted}},
                          "B": {"verdict": "pick"}},
                      "feedback": {key: planted}}
            self.assertNotIn(planted, json.dumps(
                arbiter_judge.judge_request(packet)), key)
            self.assertNotIn(planted, json.dumps(
                arb._strip_secrets(packet)), key)
        for text in ("odds jamboree: alpha31 beta31.",
                     "jamboree odds: alpha31 beta31.",
                     "library card is alpha31 beta31.",
                     "membership card is alpha31 beta31.",
                     "gift card is alpha31 beta31.",
                     "medical history is alpha31 beta31.",
                     "vaccination record is alpha31 beta31.",
                     "visa number is alpha31 beta31.",
                     "citizenship certificate is alpha31 beta31.",
                     "death certificate is alpha31 beta31.",
                     "bank account is alpha31 beta31.",
                     "crypto address is alpha31 beta31.",
                     "bitcoin wallet is alpha31 beta31.",
                     "deposit book is alpha31 beta31.",
                     "savings book is alpha31 beta31.",
                     "retinal scan is alpha31 beta31.",
                     "health certificate is alpha31 beta31.",
                     "travel card is alpha31 beta31.",
                     "entry permit is alpha31 beta31."):
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick", "rationale": text},
                          "B": {"verdict": "pick"}},
                      "feedback": {"note": text}}
            for surface in (arbiter_judge.judge_request(packet),
                            arb._strip_secrets(packet)):
                blob = json.dumps(surface)
                self.assertNotIn("alpha31", blob, text)
                self.assertNotIn("beta31", blob, text)

    def test_attempt_binder_and_field_qty_forms(self):
        kimi = judge_group(
            judge_route="kimi_judge",
            judge_route_attempted="kimi_judge",
            judge_provider="kimi_token_pass",
            judge_model="kimi-k3.1-pro",
            judge_attempts=1, judge_transport_attempts=1,
            judge_latency_ms=100.0,
            judge_attempt_log={"attempts": 1,
                               "transport_attempts": 1,
                               "latency_ms": 100.0,
                               "tokens_in": 10, "tokens_out": 2,
                               "thinking_tokens": 5,
                               "cached_tokens": 5,
                               "total_tokens": 12, "cost": 0.1})
        bad = {"attempts": 0, "transport_attempts": 0,
               "latency_ms": 0, "tokens_in": 999, "cost": 9.9}
        for field in ("attempt_binder", "call_binder",
                      "proof_binder", "attempt_portfolio",
                      "attempt_album", "attempt_envelope",
                      "proof_envelope", "attempt_pouch",
                      "attempt_crate", "attempt_carton",
                      "attempt_container", "proof_container",
                      "attempt_repository", "proof_repository",
                      "attempt_depository", "attempt_sheet",
                      "call_sheet", "proof_sheet", "attempt_card",
                      "attempt_roll", "attempt_roster",
                      "attempt_index", "attempt_inventory",
                      "attempt_manifest", "attempt_schedule",
                      "completion_log", "generation_log",
                      "latency_log", "token_log", "cost_log",
                      "usage_log", "billing_log", "retry_log",
                      "error_log", "failure_log", "fallback_log",
                      "trigger_log", "census_log"):
            row = dict(kimi, **{field: dict(bad)})
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              field)
            self.assertIsNone(
                arb.token_pass_purchase_state([row]), field)
        for field, first, second in (
                ("attempt_qty", 1, 2),
                ("number_of_attempts", 1, 2),
                ("attempts_made", 1, 2), ("tries", 1, 2),
                ("try_total", 1, 2), ("total_tries", 1, 2),
                ("calls_made", 1, 2), ("requests_made", 1, 2),
                ("execution_count", 1, 2), ("run_count", 1, 2),
                ("invocation_count", 1, 2),
                ("transport_total", 1, 2),
                ("total_transport_attempts", 1, 2),
                ("number_of_retries", 1, 2),
                ("retries_made", 1, 2),
                ("latency_total", 100, 999),
                ("duration_total_ms", 100, 999),
                ("total_duration_ms", 100, 999),
                ("elapsed_total_ms", 100, 999),
                ("time_taken_ms", 100, 999),
                ("processing_time_ms", 100, 999),
                ("inference_time_ms", 100, 999),
                ("generation_time_ms", 100, 999),
                ("completion_time_ms", 100, 999),
                ("latency_millis", 100, 999),
                ("duration_millis", 100, 999),
                ("wall_clock_ms", 100, 999),
                ("response_latency_ms", 100, 999),
                ("request_duration_ms", 100, 999),
                ("round_trip_ms", 100, 999),
                ("wall_time_seconds", 0.1, 0.999),
                ("response_time_seconds", 0.1, 0.999),
                ("runtime_secs", 0.1, 0.999),
                ("time_secs", 0.1, 0.999),
                ("total_seconds", 0.1, 0.999),
                ("elapsed_sec", 0.1, 0.999),
                ("duration_sec", 0.1, 0.999),
                ("latency_sec", 0.1, 0.999),
                ("processing_seconds", 0.1, 0.999),
                ("inference_seconds", 0.1, 0.999),
                ("token_count", 12, 1098),
                ("tokens_total", 12, 1098),
                ("usage_total_tokens", 12, 1098),
                ("billable_tokens", 12, 1098),
                ("charged_tokens", 12, 1098),
                ("prompt_token", 10, 999),
                ("completion_token", 2, 99),
                ("reasoning_token", 5, 9),
                ("cached_token", 5, 9),
                ("cache_creation_tokens", 5, 9),
                ("total_cost_usd", 0.1, 9.9),
                ("cost_in_usd", 0.1, 9.9),
                ("usd_cost", 0.1, 9.9),
                ("billed_cost", 0.1, 9.9),
                ("charged_amount", 0.1, 9.9),
                ("amount_charged", 0.1, 9.9),
                ("spend_usd", 0.1, 9.9),
                ("total_spend", 0.1, 9.9),
                ("fee_usd", 0.1, 9.9),
                ("billing_amount", 0.1, 9.9)):
            row = dict(
                kimi,
                factcheck={"attempts": 1, field: first},
                judge_attempt_log=dict(
                    kimi["judge_attempt_log"],
                    **{field: second}))
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              field)
        for field, value in (
                ("judge_attempt_count", 2),
                ("judge_total_attempts", 2),
                ("judge_duration_ms", 999),
                ("judge_elapsed_seconds", 0.999),
                ("judge_input_tokens", 999),
                ("judge_prompt_tokens", 999),
                ("judge_output_tokens", 99),
                ("judge_completion_tokens", 99),
                ("judge_total_token_count", 1098),
                ("judge_cost_usd", 9.9),
                ("judge_total_cost", 9.9),
                ("judge_retries", 2),
                ("judge_retry_count", 2),
                ("judge_thinking_token_count", 9),
                ("judge_cached_token_count", 9)):
            row = dict(kimi, **{field: value})
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              field)
            self.assertIsNone(
                arb.token_pass_purchase_state([row]), field)


class ThirtySecondReviewRegressionTests(unittest.TestCase):
    def test_decision_agency_and_actor_identity(self):
        stamp = judge_group()
        for key in ("decision_agency", "decision_office",
                    "decision_bureau", "decision_chamber",
                    "decision_forum", "decision_assembly",
                    "decision_institution", "decision_department",
                    "decision_division", "decision_unit",
                    "decision_team", "decision_group",
                    "verdict_agency", "ruling_office",
                    "opinion_chamber", "selection_team",
                    "choice_group", "signing_office",
                    "certifying_office", "issuing_office",
                    "approving_office", "governing_office",
                    "decider", "selector", "picker", "chooser",
                    "decision_taker", "verdict_giver",
                    "ruling_giver", "opinion_giver",
                    "answer_giver", "decision_resolver",
                    "verdict_resolver", "decision_lead",
                    "decision_chief", "decision_head",
                    "final_decider", "actual_selector"):
            row = dict(stamp, **{key: "Cerebras"})
            self.assertIsNone(arb.coherent_judge_cohort(row), key)
        for name in ("verdict_panel", "opinion_panel",
                     "selection_panel", "review_committee",
                     "signing_committee", "decision_council",
                     "ruling_board", "verdict_board",
                     "opinion_board", "decision_officer",
                     "verdict_officer", "ruling_party",
                     "opinion_party", "selection_authority",
                     "choice_authority", "ruling_authority",
                     "decision_authority", "opinion_authority",
                     "assessment_authority",
                     "evaluation_authority", "review_authority",
                     "final_ruling_authority",
                     "actual_verdict_panel",
                     "effective_decision_council", "court_name",
                     "tribunal_name", "jury_name", "bench_name",
                     "panel_member", "committee_member",
                     "authority_name", "board_name",
                     "decision_agency", "decider"):
            class Dynamic:
                judge_route = "gemini_testing"
                judge_provider = "gemini_testing"
                intended_judge_model = "gemini-3.5-flash"
                def __getattr__(self, attr, _name=name):
                    if attr == _name:
                        return "Cerebras"
                    raise AttributeError(attr)
                def __call__(self, packet, feedback=None,
                             route=None):
                    out = verdict()
                    out["_meta"] = {"model": "gemini-3.5-flash",
                                    "provider": "gemini_testing",
                                    "route": "gemini_testing"}
                    return out
            a, b = split()
            board = arb.arbitrate_board([{
                "bucket": bucket(), "a": a, "b": b,
                "now_ts": NOW, "booking_ts": NOW,
                "seed": "r32"}], checker=Dynamic())
            self.assertEqual(
                board["records"][0]["decision_cohort"],
                "deterministic_fallback_degraded", name)

    def test_odds_basket_and_permit_number_packet(self):
        planted = "PLANTED32TOKEN"
        keys = ["odds_basket", "leg_basket", "selection_basket",
                "market_basket", "bet_basket", "wager_basket",
                "price_basket", "quote_basket", "line_basket",
                "odds_crate", "odds_carton", "odds_box",
                "odds_bag", "odds_sack", "odds_bin",
                "odds_chest", "odds_trunk", "odds_tray",
                "odds_stack", "odds_pile", "odds_heap",
                "odds_group", "odds_compilation", "odds_digest",
                "odds_summary", "odds_report", "odds_statement",
                "odds_account", "odds_data", "permit_number",
                "licence_number", "license_number", "licence",
                "license", "permit_id", "certificate_number",
                "card_id", "wallet_id", "medical_id",
                "health_id", "dental_id", "vaccination_id",
                "residence_id", "cheque_number", "check_number",
                "palm_id", "dna_id", "facial_id", "face_data",
                "voice_data", "medical_data", "health_data",
                "dental_data", "vaccination_data",
                "residence_data", "identity_data",
                "personal_data", "bank_data", "payment_data",
                "account_data", "card_data", "wallet_data"]
        for key in keys:
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick",
                                "coverage": {key: planted}},
                          "B": {"verdict": "pick"}},
                      "feedback": {key: planted}}
            self.assertNotIn(planted, json.dumps(
                arbiter_judge.judge_request(packet)), key)
            self.assertNotIn(planted, json.dumps(
                arb._strip_secrets(packet)), key)
        for text in ("odds basket: alpha32 beta32.",
                     "leg basket: alpha32 beta32.",
                     "selection basket: alpha32 beta32.",
                     "basket of odds: alpha32 beta32.",
                     "odds crate: alpha32 beta32.",
                     "odds box: alpha32 beta32.",
                     "odds summary: alpha32 beta32.",
                     "odds report: alpha32 beta32.",
                     "odds statement: alpha32 beta32.",
                     "odds account: alpha32 beta32.",
                     "odds data: alpha32 beta32.",
                     "permit number is alpha32 beta32.",
                     "licence number is alpha32 beta32.",
                     "certificate number is alpha32 beta32.",
                     "card id is alpha32 beta32.",
                     "wallet id is alpha32 beta32.",
                     "medical id is alpha32 beta32.",
                     "health data is alpha32 beta32.",
                     "personal data is alpha32 beta32.",
                     "bank data is alpha32 beta32.",
                     "payment data is alpha32 beta32."):
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick", "rationale": text},
                          "B": {"verdict": "pick"}},
                      "feedback": {"note": text}}
            for surface in (arbiter_judge.judge_request(packet),
                            arb._strip_secrets(packet)):
                blob = json.dumps(surface)
                self.assertNotIn("alpha32", blob, text)
                self.assertNotIn("beta32", blob, text)

    def test_attempt_box_nested_and_camel_case_fields(self):
        kimi = judge_group(
            judge_route="kimi_judge",
            judge_route_attempted="kimi_judge",
            judge_provider="kimi_token_pass",
            judge_model="kimi-k3.1-pro",
            judge_attempts=1, judge_transport_attempts=1,
            judge_latency_ms=100.0,
            judge_attempt_log={"attempts": 1,
                               "transport_attempts": 1,
                               "latency_ms": 100.0,
                               "tokens_in": 10, "tokens_out": 5,
                               "thinking_tokens": 2,
                               "cached_tokens": 3,
                               "total_tokens": 15, "cost": 1.0})
        self.assertEqual(arb.coherent_judge_cohort(kimi), "judge")
        bad = {"attempts": 99, "transport_attempts": 99,
               "latency_ms": 99999, "tokens_in": 999,
               "cost": 9}
        for field in ("attempt_box", "attempt_bag",
                      "attempt_chest", "attempt_vault",
                      "attempt_drawer", "attempt_cabinet",
                      "attempt_sack", "attempt_bin",
                      "attempt_case", "attempt_trunk",
                      "attempt_tray", "attempt_stack",
                      "attempt_pile", "attempt_group",
                      "attempt_set", "attempt_collection",
                      "attempt_compilation", "attempt_digest",
                      "attempt_summary", "attempt_report",
                      "attempt_statement", "attempt_account",
                      "attempt_evidence", "attempt_data",
                      "attempt_details", "attempt_info",
                      "attempt_information", "attempt_figures",
                      "attempt_numbers", "attempt_metrics",
                      "attempt_stats", "attempt_statistics",
                      "attempt_results", "attempt_proof",
                      "attempt_document", "attempt_page",
                      "metadata", "details", "proof", "evidence",
                      "summary", "report"):
            row = dict(kimi, **{field: dict(bad)})
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              field)
            self.assertIsNone(
                arb.token_pass_purchase_state([row]), field)
        for nested in ({"metadata": {"attempt_log": dict(bad)}},
                       {"details": {"judge_attempt_log":
                                    dict(bad)}},
                       {"proof": {"attempts": 99}},
                       {"judge_attempt_log":
                        {"attempts": dict(bad)}}):
            row = dict(kimi, **nested)
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              str(nested))
        for field in ("attempts_completed", "calls_completed",
                      "requests_sent", "invocations",
                      "executions", "runs", "try_number",
                      "number_of_calls", "total_calls",
                      "transport_calls", "retry_calls",
                      "number_of_transport_attempts",
                      "latency_milliseconds", "response_ms",
                      "processing_ms", "inference_ms",
                      "generation_ms", "completion_ms",
                      "wall_ms", "request_ms", "roundtrip_ms",
                      "elapsed_millis", "response_duration_ms",
                      "request_time_ms", "wall_clock_time_ms",
                      "duration", "elapsed", "response_time",
                      "request_latency_ms", "round_trip_seconds",
                      "response_seconds", "generation_seconds",
                      "completion_seconds", "wall_seconds",
                      "request_seconds", "prompt_tokens_used",
                      "input_tokens_used", "output_tokens_used",
                      "completion_tokens_used", "tokens_used",
                      "token_usage", "billable_token_count",
                      "charged_token_count", "cached_tokens_used",
                      "thinking_tokens_used",
                      "reasoning_tokens_used",
                      "cache_read_token_count",
                      "cache_creation_token_count", "amount",
                      "charge", "spend", "fee", "price",
                      "billing_total", "cost_dollars", "dollars",
                      "usd_amount", "amount_spent", "total_charge",
                      "total_fee", "invoice_amount",
                      "attemptCount", "attempt-count",
                      "Attempt_Count", "promptTokenCount",
                      "inputTokenCount", "outputTokenCount",
                      "totalTokenCount", "tokensIn", "tokensOut",
                      "latencyMs", "durationMs", "elapsedMs",
                      "costUsd", "totalCost", "transportAttempts"):
            row = dict(
                kimi,
                factcheck={"attempts": 1, field: 99},
                judge_attempt_log=dict(
                    kimi["judge_attempt_log"]))
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              field)
        for field in ("judge_attempts_completed", "judgeAttempts",
                      "judge-attempts", "Judge_attempts",
                      "judge_attemptCount", "judgeLatencyMs",
                      "judge_latency_milliseconds",
                      "judge_response_ms", "judge_amount",
                      "judge_charge", "judge_tokens_used",
                      "judge_prompt_tokens_used",
                      "judge_total_tokens_used",
                      "judge_cost_dollars",
                      "judge_invoice_amount",
                      "judge_thinking_tokens_used",
                      "judge_cached_tokens_used"):
            row = dict(kimi, **{field: 99})
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              field)
            self.assertIsNone(
                arb.token_pass_purchase_state([row]), field)


class ThirtyThirdReviewRegressionTests(unittest.TestCase):
    def test_dynamic_subject_actor_and_actor_name(self):
        stamp = judge_group()
        for key in ("decider_name", "selector_member",
                    "picker_name", "chooser_member",
                    "judgment_agency", "judgement_board",
                    "call_officer", "record_panel",
                    "verdict_taker", "selection_lead",
                    "choice_chief", "assessment_head"):
            row = dict(stamp, **{key: "Anthropic"})
            self.assertIsNone(arb.coherent_judge_cohort(row), key)
        for name in ("judgment_agency", "judgement_board",
                     "call_officer", "record_panel",
                     "verdict_taker", "selection_lead",
                     "choice_chief", "assessment_head",
                     "decider_name", "selector_member"):
            class Dynamic:
                judge_route = "gemini_testing"
                judge_provider = "gemini_testing"
                intended_judge_model = "gemini-3.5-flash"
                def __getattr__(self, attr, _name=name):
                    if attr == _name:
                        return "DeepSeek"
                    raise AttributeError(attr)
                def __call__(self, packet, feedback=None,
                             route=None):
                    out = verdict()
                    out["_meta"] = {"model": "gemini-3.5-flash",
                                    "provider": "gemini_testing",
                                    "route": "gemini_testing"}
                    return out
            self.assertEqual(
                arb.identity_attributes(Dynamic()).get(name),
                "DeepSeek", name)
            a, b = split()
            board = arb.arbitrate_board([{
                "bucket": bucket(), "a": a, "b": b,
                "now_ts": NOW, "booking_ts": NOW,
                "seed": "r33"}], checker=Dynamic())
            self.assertEqual(
                board["records"][0]["decision_cohort"],
                "deterministic_fallback_degraded", name)

    def test_pick_container_and_personal_matrix(self):
        planted = "PLANTED33TOKEN"
        keys = ["leg_container", "pick_basket", "outcome_case",
                "selection_folder", "rate_repository",
                "prediction_box", "forecast_tray",
                "odds_holder", "container_legs",
                "residence_number", "medical_number",
                "health_number", "dental_number",
                "vaccination_number", "wallet_number",
                "identity_identifier", "personal_number",
                "bank_number", "payment_number", "face_number",
                "voice_number", "palm_number", "dna_number",
                "facial_number", "card_identifier",
                "permit_identifier", "licence_data",
                "certificate_data", "cheque_data",
                "check_data"]
        for key in keys:
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick",
                                "coverage": {key: planted}},
                          "B": {"verdict": "pick"}},
                      "feedback": {key: planted}}
            self.assertNotIn(planted, json.dumps(
                arbiter_judge.judge_request(packet)), key)
            self.assertNotIn(planted, json.dumps(
                arb._strip_secrets(packet)), key)
        for text in ("container of legs: alpha33 beta33.",
                     "case of outcomes: alpha33 beta33.",
                     "folder of selections: alpha33 beta33.",
                     "my residence number is alpha33 beta33.",
                     "medical number: alpha33 beta33.",
                     "health number is alpha33 beta33.",
                     "wallet number: alpha33 beta33.",
                     "identity identifier: alpha33 beta33.",
                     "personal number is alpha33 beta33.",
                     "bank number: alpha33 beta33.",
                     "payment number is alpha33 beta33."):
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick", "rationale": text},
                          "B": {"verdict": "pick"}},
                      "feedback": {"note": text}}
            for surface in (arbiter_judge.judge_request(packet),
                            arb._strip_secrets(packet)):
                blob = json.dumps(surface)
                self.assertNotIn("alpha33", blob, text)
                self.assertNotIn("beta33", blob, text)
        packet = {"event_id": "e", "bucket_hash": "h",
                  "triggers": ["disagreement"],
                  "candidates": {
                      "A": {"verdict": "pick",
                            "coverage": {"scorecard": "kept33",
                                         "wildcard": "kept33"}},
                      "B": {"verdict": "pick"}}}
        self.assertIn("kept33", json.dumps(
            arb._strip_secrets(packet)))

    def test_nested_alias_proof_and_generated_aliases(self):
        kimi = judge_group(
            judge_route="kimi_judge",
            judge_route_attempted="kimi_judge",
            judge_provider="kimi_token_pass",
            judge_model="kimi-k3.1-pro",
            judge_attempts=1, judge_transport_attempts=1,
            judge_latency_ms=100.0,
            judge_attempt_log={"attempts": 1,
                               "transport_attempts": 1,
                               "latency_ms": 100.0,
                               "tokens_in": 10, "tokens_out": 5,
                               "thinking_tokens": 3,
                               "cached_tokens": 3,
                               "total_tokens": 15, "cost": 0.01})
        self.assertEqual(arb.coherent_judge_cohort(kimi), "judge")
        for nested in (
                {"metadata": {"summary": {"call_count": 99}}},
                {"metadata": {"proof": {"judge_attempts": 99}}},
                {"record": {"attempts": 99}},
                {"log": {"attempts": 99}},
                {"context": {"attempts": 99}},
                {"meta": {"attempts": 99}},
                {"metadata": {"details": {"summary": {
                    "report": {"data": {"attempts": 99}}}}}}):
            row = dict(kimi, **nested)
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              str(nested))
        for field, value in (("judge_attempts", 99),
                             ("judge_latency_ms", 999)):
            row = dict(kimi, judge_attempt_log=dict(
                kimi["judge_attempt_log"], **{field: value}))
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              field)
        for field, value in (
                ("checker_attempts", 99), ("attempts_count", 99),
                ("calls", 99), ("requests", 99),
                ("completed_calls", 99),
                ("response_latency", 999),
                ("processing_time", 999), ("wall_time", 999)):
            row = dict(kimi, **{field: value})
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              field)
        for field, value in (
                ("cache_read_input_tokens", 99),
                ("cache_creation_input_tokens", 99),
                ("thinking_token_total", 99),
                ("input_token_usage", 99),
                ("amount_billed", 99), ("total_price", 99)):
            row = dict(kimi, judge_attempt_log=dict(
                kimi["judge_attempt_log"], **{field: value}))
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              field)
        matching = dict(kimi, judge_attempt_log=dict(
            kimi["judge_attempt_log"], attemptCount=1,
            latencyMs=100, cache_read_input_tokens=3,
            thinking_token_total=3, input_token_usage=10,
            amount_billed=0.01, total_price=0.01))
        self.assertEqual(arb.coherent_judge_cohort(matching),
                         "judge")


class ThirtyFourthReviewRegressionTests(unittest.TestCase):
    def test_picker_chooser_name_member_stamp(self):
        stamp = judge_group()
        for key in ("verdict_picker_name",
                    "judgment_picker_member",
                    "call_chooser_member", "decision_picker_name",
                    "selection_chooser_name",
                    "assessment_picker_member"):
            row = dict(stamp, **{key: "Anthropic"})
            self.assertIsNone(arb.coherent_judge_cohort(row), key)

    def test_unnamed_container_proof_and_identity_ending(self):
        kimi = judge_group(
            judge_route="kimi_judge",
            judge_route_attempted="kimi_judge",
            judge_provider="kimi_token_pass",
            judge_model="kimi-k3.1-pro",
            judge_attempts=1, judge_transport_attempts=1,
            judge_latency_ms=100.0,
            judge_attempt_log={"attempts": 1,
                               "transport_attempts": 1,
                               "latency_ms": 100.0,
                               "tokens_in": 10, "tokens_out": 5,
                               "total_tokens": 15, "cost": 0.01})
        bad = {"attempts": 0, "latency_ms": 999,
               "tokens_in": 999, "cost": 9}
        for field in ("notes", "payload", "attachment",
                      "appendix", "extras", "misc", "extra"):
            row = dict(kimi, **{field: dict(bad)})
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              field)
            self.assertIsNone(
                arb.token_pass_purchase_state([row]), field)
        nested = dict(kimi, wrapper={"inner": dict(bad)})
        self.assertIsNone(arb.coherent_judge_cohort(nested))
        legit = dict(kimi, evidence={"attempts": 14,
                                     "shots": 9, "corners": 6})
        self.assertEqual(arb.coherent_judge_cohort(legit),
                         "judge")
        planted = "PLANTED34TOKEN"
        for stem in ("bank", "payment", "card", "wallet",
                     "medical", "health", "residence",
                     "personal", "account", "identity",
                     "permit", "licence", "certificate",
                     "dental", "vaccination", "cheque",
                     "face", "voice"):
            key = stem + "_identity"
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick",
                                "coverage": {key: planted}},
                          "B": {"verdict": "pick"}},
                      "feedback": {key: planted}}
            self.assertNotIn(planted, json.dumps(
                arbiter_judge.judge_request(packet)), key)
            self.assertNotIn(planted, json.dumps(
                arb._strip_secrets(packet)), key)
            text = stem + " identity is alpha34 beta34."
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick",
                                "rationale": text},
                          "B": {"verdict": "pick"}},
                      "feedback": {"note": text}}
            for surface in (arbiter_judge.judge_request(packet),
                            arb._strip_secrets(packet)):
                self.assertNotIn("alpha34", json.dumps(surface),
                                 text)

    def test_checker_completed_total_seconds_aliases(self):
        kimi = judge_group(
            judge_route="kimi_judge",
            judge_route_attempted="kimi_judge",
            judge_provider="kimi_token_pass",
            judge_model="kimi-k3.1-pro",
            judge_attempts=1, judge_transport_attempts=1,
            judge_latency_ms=100.0,
            judge_attempt_log={"attempts": 1,
                               "transport_attempts": 1,
                               "latency_ms": 100.0,
                               "tokens_in": 10, "tokens_out": 5,
                               "total_tokens": 15, "cost": 0.01})
        for field, value in (
                ("checker_calls", 2), ("completed_requests", 2),
                ("total_requests", 2),
                ("response_latency_seconds", 9),
                ("processing_time_seconds", 9),
                ("total_input_tokens", 99),
                ("input_token", 99), ("billed_total", 9),
                ("total_amount", 9),
                ("judge_checker_calls", 2),
                ("judge_completed_requests", 2),
                ("judge_total_requests", 2),
                ("judge_response_latency_seconds", 9),
                ("judge_total_input_tokens", 99),
                ("judge_billed_total", 9),
                ("checker_attempts_total", 2),
                ("attempts_completed_total", 2)):
            row = dict(kimi, judge_attempt_log=dict(
                kimi["judge_attempt_log"], **{field: value}))
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              field)
            top = dict(kimi, **{field: value})
            self.assertIsNone(arb.coherent_judge_cohort(top),
                              field)
        matching = dict(kimi, judge_attempt_log=dict(
            kimi["judge_attempt_log"], checker_calls=1,
            total_input_tokens=10, billed_total=0.01,
            response_latency_seconds=0.1))
        self.assertEqual(arb.coherent_judge_cohort(matching),
                         "judge")


class ThirtyFifthReviewRegressionTests(unittest.TestCase):
    def kimi(self):
        return judge_group(
            judge_route="kimi_judge",
            judge_route_attempted="kimi_judge",
            judge_provider="kimi_token_pass",
            judge_model="kimi-k3.1-pro",
            judge_attempts=1, judge_transport_attempts=1,
            judge_latency_ms=1000.0,
            judge_attempt_log={"attempts": 1,
                               "transport_attempts": 1,
                               "latency_ms": 1000.0,
                               "tokens_in": 10, "tokens_out": 5,
                               "total_tokens": 15, "cost": 0.01})

    def test_list_tuple_and_deep_proof(self):
        kimi = self.kimi()
        bad = {"transport_attempts": 2, "latency_ms": 0,
               "tokens_in": 999}
        for nested in ({"notes": [dict(bad)]},
                       {"extras": [dict(bad)]},
                       {"metadata": [dict(bad)]},
                       {"payload": (dict(bad),)},
                       {"appendix": [[dict(bad)]]}):
            row = dict(kimi, **nested)
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              str(nested))
        for wrappers in (5, 10, 20):
            value = dict(bad)
            for _ in range(wrappers):
                value = {"wrapper": value}
            row = dict(kimi, notes=value)
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              str(wrappers))
        legit = dict(kimi, notes=[{"attempts": 14, "shots": 9,
                                   "corners": 6}])
        self.assertEqual(arb.coherent_judge_cohort(legit),
                         "judge")

    def test_compositional_aliases_and_actor_spellings(self):
        kimi = self.kimi()
        for field, value in (
                ("total_completed_attempts", 2),
                ("attempts_done", 2), ("calls_done", 2),
                ("requests_done", 2),
                ("number_of_completed_calls", 2),
                ("call_attempts", 2),
                ("request_latency_seconds", 2),
                ("inference_time_seconds", 2),
                ("elapsed_time_seconds", 2),
                ("wall_clock_seconds", 2),
                ("latency_total_seconds", 2),
                ("response_latency_total_seconds", 2),
                ("processing_time_total_seconds", 2),
                ("generation_time_seconds", 2),
                ("completion_time_seconds", 2),
                ("tokens_input", 999), ("tokens_output", 999),
                ("input_tokens_count", 999),
                ("prompt_tokens_count", 999),
                ("output_tokens_count", 999),
                ("completion_tokens_count", 999),
                ("billed_amount_usd", 9), ("charge_amount", 9),
                ("total_charge_amount", 9),
                ("cost_total_usd", 9), ("invoice_total", 9),
                ("amount_due", 9)):
            row = dict(kimi, notes=dict(
                transport_attempts=1, **{field: value}))
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              field)
            top = dict(kimi, **{"judge_" + field: value})
            self.assertIsNone(arb.coherent_judge_cohort(top),
                              field)
        stamp = judge_group()
        for key in ("picker_members", "chooser_members",
                    "decision_picker_members", "court_members",
                    "picker_identity", "chooser_id",
                    "decider_id", "selector_code",
                    "picker_label", "chooser_type", "determiner",
                    "determiner_name", "resolver_name",
                    "decision_person", "verdict_person",
                    "picking_person", "choosing_agent",
                    "decision_agent", "verdict_agent",
                    "umpire_name", "examiner_name",
                    "auditor_name", "validator_name",
                    "verifier_name", "signer_name",
                    "approver_name", "issuer_name",
                    "witness_name", "juror_name",
                    "verdict_maker"):
            row = dict(stamp, **{key: "anthropic"})
            self.assertIsNone(arb.coherent_judge_cohort(row), key)
        for name in ("picker_identity", "chooser_id",
                     "verdict_maker", "determiner_name",
                     "decision_person", "picker_members"):
            class Dynamic:
                judge_route = "gemini_testing"
                judge_provider = "gemini_testing"
                intended_judge_model = "gemini-3.5-flash"
                def __getattr__(self, attr, _name=name):
                    if attr == _name:
                        return "anthropic"
                    raise AttributeError(attr)
            self.assertEqual(
                arb.identity_attributes(Dynamic()).get(name),
                "anthropic", name)

    def test_surname_family_personal_details(self):
        planted = "PLANTED35TOKEN"
        for key in ("maternal_family_name",
                    "paternal_family_name", "birth_family_name",
                    "previous_surname", "former_surname",
                    "original_surname", "guardian_surname",
                    "personal_details", "personal_info",
                    "personal_information", "personal_record",
                    "personal_file", "identity_details",
                    "identity_info", "identity_record"):
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick",
                                "coverage": {key: planted}},
                          "B": {"verdict": "pick"}},
                      "feedback": {key: planted}}
            self.assertNotIn(planted, json.dumps(
                arbiter_judge.judge_request(packet)), key)
            self.assertNotIn(planted, json.dumps(
                arb._strip_secrets(packet)), key)
        for text in ("maternal family name is alpha35 beta35.",
                     "paternal family name: alpha35 beta35.",
                     "birth family name is alpha35 beta35.",
                     "previous surname is alpha35 beta35.",
                     "guardian surname is alpha35 beta35.",
                     "personal details: alpha35 beta35.",
                     "identity details: alpha35 beta35."):
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick",
                                "rationale": text},
                          "B": {"verdict": "pick"}},
                      "feedback": {"note": text}}
            for surface in (arbiter_judge.judge_request(packet),
                            arb._strip_secrets(packet)):
                self.assertNotIn("alpha35", json.dumps(surface),
                                 text)


class ThirtySixthReviewRegressionTests(unittest.TestCase):
    def test_sole_source_canonical_and_single_field_container(self):
        gate = fallback_group(
            judge_route_attempted="kimi_judge",
            judge_provider="kimi_token_pass",
            judge_error_kind="token_pass_not_purchased",
            judge_fallback_cause="token_pass_not_purchased",
            judge_model_attempted=False,
            judge_model_response_received=False,
            model_fact_check_ran=False)
        self.assertEqual(arb.token_pass_purchase_state([gate]),
                         False)
        for field, value in (("tokens_in", 999),
                             ("call_count", 99),
                             ("latency_seconds", 9),
                             ("attempt_count", 99)):
            row = dict(gate, **{field: value})
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              field)
            self.assertIsNone(
                arb.token_pass_purchase_state([row]), field)
        kimi = judge_group(
            judge_route="kimi_judge",
            judge_route_attempted="kimi_judge",
            judge_provider="kimi_token_pass",
            judge_model="kimi-k3.1-pro",
            judge_attempts=1, judge_transport_attempts=1,
            judge_latency_ms=1000.0,
            judge_attempt_log={"attempts": 1,
                               "transport_attempts": 1,
                               "latency_ms": 1000.0,
                               "tokens_in": 10, "tokens_out": 5,
                               "total_tokens": 15, "cost": 0.01})
        for field, value in (("call_count", 99),
                             ("retry_count", 99),
                             ("attempt_count", 99),
                             ("duration_ms", 9999),
                             ("elapsed_ms", 9999),
                             ("latency", 9999)):
            for container in ("notes", "extras"):
                row = dict(kimi, **{container: {field: value}})
                self.assertIsNone(
                    arb.coherent_judge_cohort(row),
                    container + field)
            row = dict(kimi, notes=[{field: value}])
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              field)
        bare = judge_group(
            judge_route="kimi_judge",
            judge_route_attempted="kimi_judge",
            judge_provider="kimi_token_pass",
            judge_model="kimi-k3.1-pro", judge_attempts=1,
            judge_transport_attempts=1,
            judge_latency_ms=1000.0)
        for field, value in (("attempt_count", 0),
                             ("attempt_count", 99),
                             ("call_count", 99),
                             ("retry_count", 99),
                             ("duration_ms", -5),
                             ("latency_seconds", -1),
                             ("total_tokens", -1)):
            row = dict(bare, judge_attempt_log={field: value})
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              field)

    def test_qualified_actor_and_compositional_aliases(self):
        stamp = judge_group()
        for key in ("final_picker_name", "actual_chooser_name",
                    "effective_decider_name",
                    "official_selector_member",
                    "verified_picker_identity", "picker_title",
                    "picker_role", "picker_handle",
                    "picker_email", "chooser_account",
                    "signer_title", "approver_role",
                    "witness_account", "juror_username",
                    "certifier_name", "attester_name",
                    "endorser_name", "ratifier_name",
                    "finalizer_name", "finaliser_name",
                    "settler_name", "concluder_name",
                    "elector_name", "nominator_name",
                    "appointer_name", "assigner_name"):
            row = dict(stamp, **{key: "anthropic"})
            self.assertIsNone(arb.coherent_judge_cohort(row), key)
        for name in ("final_picker_name", "picker_title",
                     "certifier_name"):
            class Dynamic:
                judge_route = "gemini_testing"
                judge_provider = "gemini_testing"
                intended_judge_model = "gemini-3.5-flash"
                def __getattr__(self, attr, _name=name):
                    if attr == _name:
                        return "anthropic"
                    raise AttributeError(attr)
            self.assertEqual(
                arb.identity_attributes(Dynamic()).get(name),
                "anthropic", name)
        kimi = judge_group(
            judge_route="kimi_judge",
            judge_route_attempted="kimi_judge",
            judge_provider="kimi_token_pass",
            judge_model="kimi-k3.1-pro",
            judge_attempts=1, judge_transport_attempts=1,
            judge_latency_ms=1000.0,
            judge_attempt_log={"attempts": 1,
                               "transport_attempts": 1,
                               "latency_ms": 1000.0,
                               "tokens_in": 10, "tokens_out": 5,
                               "total_tokens": 15, "cost": 0.01})
        for field, value in (
                ("inference_latency_seconds", 2),
                ("processing_latency_seconds", 2),
                ("generation_latency_seconds", 2),
                ("completion_latency_seconds", 2),
                ("request_time_seconds", 2),
                ("response_processing_time_seconds", 2),
                ("elapsed_wall_time_seconds", 2),
                ("duration_milliseconds", 9999),
                ("elapsed_milliseconds", 9999),
                ("response_time_milliseconds", 9999),
                ("processing_time_milliseconds", 9999),
                ("prompt_token_usage", 999),
                ("completion_token_usage", 999),
                ("used_input_tokens", 999),
                ("billed_input_tokens", 999),
                ("charged_output_tokens", 999),
                ("billed_dollars", 9), ("invoiced_amount", 9),
                ("amount_payable", 9), ("balance_due", 9),
                ("total_charges", 9),
                ("total_completed_done_attempts", 2)):
            row = dict(kimi, notes=dict(
                transport_attempts=1, **{field: value}))
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              field)
            top = dict(kimi, **{"judge_" + field: value})
            self.assertIsNone(arb.coherent_judge_cohort(top),
                              field)

    def test_birth_name_and_personal_profile_packet(self):
        planted = "PLANTED36TOKEN"
        for key in ("birth_name", "former_name",
                    "previous_name", "original_name",
                    "legal_name", "full_legal_name", "nee_name",
                    "ancestral_surname",
                    "ancestral_family_name", "spouse_surname",
                    "personal_profile", "identity_profile",
                    "personal_document"):
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick",
                                "coverage": {key: planted}},
                          "B": {"verdict": "pick"}},
                      "feedback": {key: planted}}
            self.assertNotIn(planted, json.dumps(
                arbiter_judge.judge_request(packet)), key)
            self.assertNotIn(planted, json.dumps(
                arb._strip_secrets(packet)), key)
        for text in ("birth name is alpha36 beta36.",
                     "former name is alpha36 beta36.",
                     "previous name: alpha36 beta36.",
                     "ancestral surname is alpha36 beta36.",
                     "nee name is alpha36 beta36.",
                     "legal name is alpha36 beta36.",
                     "personal profile: alpha36 beta36."):
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick",
                                "rationale": text},
                          "B": {"verdict": "pick"}},
                      "feedback": {"note": text}}
            for surface in (arbiter_judge.judge_request(packet),
                            arb._strip_secrets(packet)):
                self.assertNotIn("alpha36", json.dumps(surface),
                                 text)


class ThirtySeventhReviewRegressionTests(unittest.TestCase):
    def _kimi(self):
        return judge_group(
            judge_route="kimi_judge",
            judge_route_attempted="kimi_judge",
            judge_provider="kimi_token_pass",
            judge_model="kimi-k3.1-pro", judge_attempts=1,
            judge_transport_attempts=1, judge_latency_ms=1000.0,
            judge_attempt_log={
                "attempts": 1, "transport_attempts": 1,
                "latency_ms": 1000.0, "tokens_in": 10,
                "tokens_out": 5, "total_tokens": 15,
                "cost": 0.01})

    def test_actor_subject_qualifier_and_ending_composition(self):
        kimi = self._kimi()
        for key in (
                "outcome_determiner_name",
                "verdict_certifier_name",
                "selection_validator_name",
                "decision_approver_name", "pick_signer_name",
                "final_official_picker_name",
                "actual_final_picker_name", "picker_profile",
                "picker_contact", "picker_address",
                "picker_signature", "decision_clerk_name",
                "verdict_clerk_name", "chief_justice_name",
                "verdict_writer_name", "selection_official_name",
                "decision_official_name"):
            row = dict(kimi, **{key: "anthropic"})
            self.assertIsNone(arb.coherent_judge_cohort(row), key)
            self.assertIsNone(
                arb.token_pass_purchase_state([row]), key)
        for name in ("attested_picker_name", "real_picker_name",
                     "true_chooser_email",
                     "outcome_determiner_name",
                     "final_official_picker_name",
                     "picker_profile", "chief_justice_name"):
            class Dynamic:
                judge_route = "kimi_judge"
                judge_provider = "kimi_token_pass"
                intended_judge_model = "Kimi K3.1 Pro"
                def __getattr__(self, attr, _name=name):
                    if attr == _name:
                        return "anthropic"
                    raise AttributeError(attr)
                def __call__(self, packet, feedback=None,
                             route=None):
                    out = verdict()
                    out["_meta"] = {
                        "model": "kimi-k3.1-pro",
                        "provider": "kimi_token_pass",
                        "route": "kimi_judge"}
                    return out
            self.assertEqual(
                arb.identity_attributes(Dynamic()).get(name),
                "anthropic", name)
            a, b = split()
            board = arb.arbitrate_board([{
                "bucket": bucket(), "a": a, "b": b,
                "now_ts": NOW, "booking_ts": NOW,
                "seed": "r37"}], checker=Dynamic())
            self.assertEqual(
                board["records"][0]["decision_cohort"],
                "deterministic_fallback_degraded", name)

    def test_canonical_proof_neighbour_composition(self):
        kimi = self._kimi()
        gate = fallback_group(
            judge_route_attempted="kimi_token_pass",
            judge_provider="kimi_token_pass",
            judge_error_kind="token_pass_not_purchased",
            judge_fallback_cause="token_pass_not_purchased",
            judge_model_attempted=False)
        proof = (
            ("api_calls", 99), ("api_requests", 99),
            ("network_calls", 99), ("http_requests", 99),
            ("request_attempts", 99),
            ("attempts_executed", 99),
            ("calls_performed", 99), ("number_of_tries", 99),
            ("number_of_requests", 99),
            ("transport_requests", 99), ("retry_tries", 99),
            ("transport_attempt_count", 99),
            ("latency_microseconds", 9000000),
            ("duration_minutes", 9), ("elapsed_minutes", 9),
            ("time_taken_seconds", 9),
            ("time_elapsed_seconds", 9),
            ("clock_time_seconds", 9),
            ("real_time_seconds", 9),
            ("tokens_consumed", 999),
            ("token_consumption", 999),
            ("input_tokens_billed", 999),
            ("output_tokens_charged", 999),
            ("thinking_tokens_billed", 999),
            ("cache_tokens", 999), ("cache_hit_tokens", 999),
            ("amount_paid", 9), ("paid_amount", 9),
            ("payment_amount", 9), ("cost_in_dollars", 9),
            ("price_in_usd", 9), ("invoiced_amount_usd", 9),
            ("amount_due_usd", 9), ("fee_amount_usd", 9),
            ("usd_total", 9), ("dollar_total", 9),
            ("dollars_spent", 9), ("money_spent", 9),
            ("billing_charge", 9), ("attempts_finished", 99),
            ("successful_calls", 99), ("finished_calls", 99),
            ("api_latency_ms", 9999),
            ("network_latency_ms", 9999),
            ("upstream_latency_ms", 9999),
            ("total_total_total_total_total_attempts", 99),
            ("completed_completed_completed_completed_"
             "completed_calls", 99),
            ("done_done_done_done_done_attempts", 99),
            ("total_completed_done_total_completed_"
             "attempts", 99))
        for field, value in proof:
            row = dict(gate, **{field: value})
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              field)
            self.assertIsNone(
                arb.token_pass_purchase_state([row]), field)
            row = dict(kimi, notes={
                "transport_attempts": 1, field: value})
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              field)
            row = dict(kimi, **{"judge_" + field: value})
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              field)

    def test_personal_and_catalogue_packet_composition(self):
        planted = "PLANTED37TOKEN"
        for key in (
                "personal_name", "identity_name",
                "personal_email", "personal_phone",
                "home_address", "residential_address",
                "personal_address", "personal_contact_details",
                "personal_profile_url",
                "personal_document_number",
                "personal_record_id", "birth_name_value",
                "legal_name_text", "former_surname_value",
                "partner_name", "husband_name", "wife_name",
                "child_name", "emergency_contact_name",
                "next_of_kin_name", "relative_name",
                "odds_library", "market_library",
                "odds_depository", "odds_locker", "odds_safe",
                "odds_bank", "market_bank", "bet_bank",
                "odds_reservoir", "odds_payload",
                "market_payload", "odds_blob", "market_json",
                "odds_dump", "odds_api_response",
                "complete_market", "entire_market",
                "full_market", "full_selection",
                "complete_selection", "entire_selection"):
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick",
                                "coverage": {key: planted}},
                          "B": {"verdict": "pick"}},
                      "feedback": {key: planted}}
            self.assertNotIn(planted, json.dumps(
                arbiter_judge.judge_request(packet)), key)
            self.assertNotIn(planted, json.dumps(
                arb._strip_secrets(packet)), key)
        for text in (
                "personal name is alpha37 beta37.",
                "home address is alpha37 street.",
                "partner name is alpha37 beta37.",
                "next of kin is alpha37 beta37.",
                "complete market: alpha37 beta37.",
                "full selection: alpha37 beta37.",
                "odds library: alpha37 beta37.",
                "market payload: alpha37 beta37.",
                "bet bank: alpha37 beta37."):
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick",
                                "rationale": text},
                          "B": {"verdict": "pick"}},
                      "feedback": {"note": text}}
            for surface in (arbiter_judge.judge_request(packet),
                            arb._strip_secrets(packet)):
                self.assertNotIn("alpha37", json.dumps(surface),
                                 text)
        packet = {"event_id": "e", "bucket_hash": "h",
                  "triggers": ["disagreement"],
                  "candidates": {
                      "A": {"verdict": "pick", "coverage": {
                          "scorecard": "kept37",
                          "wildcard": "kept37",
                          "team_name": "kept37",
                          "player_name": "kept37",
                          "referee_name": "kept37"}},
                      "B": {"verdict": "pick"}},
                  "feedback": {"scorecard": "kept37"}}
        self.assertIn("kept37", json.dumps(
            arb._strip_secrets(packet)))

    def test_legitimate_football_and_probability_evidence(self):
        kimi = self._kimi()
        for field, value in (
                ("referee_name", "John Smith"),
                ("captain_name", "Jane Doe"),
                ("vice_captain_name", "Jane Doe"),
                ("team_captain_name", "Jane Doe"),
                ("main_team_name", "Home FC"),
                ("available_player_name", "Jane Doe"),
                ("training_ground_name", "North Field"),
                ("domain_name", "example.com"),
                ("model_probability", 0.62), ("model_xg", 1.4),
                ("probability_model_name", "poisson-v2"),
                ("fair_probability_model_name", "poisson-v2"),
                ("pricing_model_version", "v2"),
                ("scoring_model_name", "score-v2")):
            row = dict(kimi, evidence={field: value})
            self.assertEqual(arb.coherent_judge_cohort(row),
                             "judge", field)
            self.assertIs(arb.token_pass_purchase_state([row]),
                          True, field)
            census = arb.judge_census([row])
            self.assertEqual(census["triggered"], 1, field)
            self.assertEqual(census["judge_decided"], 1, field)
        row = dict(kimi, match_evidence={
            "duration_ms": 5400000, "attempts": 12,
            "shots": 9, "corners": 4})
        self.assertEqual(arb.coherent_judge_cohort(row), "judge")
        # A known provider family under a football name still
        # rejects, so the exception cannot hide a conflict.
        row = dict(kimi, evidence={"referee_name": "anthropic"})
        self.assertIsNone(arb.coherent_judge_cohort(row))

    def test_immutable_mapping_and_large_legitimate_evidence(self):
        from types import MappingProxyType
        kimi = self._kimi()
        row = dict(kimi, notes=MappingProxyType(
            {"call_count": 99}))
        self.assertIsNone(arb.coherent_judge_cohort(row))
        row = dict(kimi, evidence_ids=[
            "ev%d" % index for index in range(201)])
        self.assertEqual(arb.coherent_judge_cohort(row), "judge")
        row = dict(kimi, coverage={
            "field_%03d" % index: index for index in range(101)})
        self.assertEqual(arb.coherent_judge_cohort(row), "judge")
        deep = "leaf"
        for _index in range(13):
            deep = {"level": deep}
        row = dict(kimi, evidence=deep)
        self.assertEqual(arb.coherent_judge_cohort(row), "judge")
        hostile = {"call_count": 99}
        for _index in range(15):
            hostile = {"wrap": hostile}
        row = dict(kimi, notes=hostile)
        self.assertIsNone(arb.coherent_judge_cohort(row))


class ThirtyEighthReviewRegressionTests(unittest.TestCase):
    def _kimi(self):
        return judge_group(
            judge_route="kimi_judge",
            judge_route_attempted="kimi_judge",
            judge_provider="kimi_token_pass",
            judge_model="kimi-k3.1-pro", judge_attempts=1,
            judge_transport_attempts=1, judge_latency_ms=1000.0,
            judge_attempt_log={
                "attempts": 1, "transport_attempts": 1,
                "latency_ms": 1000.0, "tokens_in": 10,
                "tokens_out": 5, "total_tokens": 15,
                "cost": 0.01})

    def test_actor_grammar_and_dynamic_permutations(self):
        kimi = self._kimi()
        for key in (
                "picker_contact_details",
                "picker_email_address", "picker_profile_url",
                "picker_contact_number",
                "match_outcome_determiner_name",
                "fixture_decision_approver_name",
                "daily_pick_signer_name", "ultimate_picker_name",
                "sole_decider_name", "designated_approver_name",
                "responsible_official_name",
                "presiding_justice_name", "acting_clerk_name",
                "conclusive_picker_name",
                "appointed_validator_name",
                "named_approver_name",
                "accountable_official_name",
                "controlling_picker_name",
                "selection_recorder_name",
                "decision_registrar_name", "countersigner_name",
                "co_signer_name", "co_approver_name",
                "head_of_decision_name"):
            row = dict(kimi, **{key: "anthropic"})
            self.assertIsNone(arb.coherent_judge_cohort(row), key)
            self.assertIsNone(
                arb.token_pass_purchase_state([row]), key)
        for name in ("attested_real_picker_name",
                     "outcome_final_determiner_name",
                     "final_actual_official_picker_name"):
            class Dynamic:
                judge_route = "kimi_judge"
                judge_provider = "kimi_token_pass"
                intended_judge_model = "Kimi K3.1 Pro"
                def __getattr__(self, attr, _name=name):
                    if attr == _name:
                        return "anthropic"
                    raise AttributeError(attr)
                def __call__(self, packet, feedback=None,
                             route=None):
                    out = verdict()
                    out["_meta"] = {
                        "model": "kimi-k3.1-pro",
                        "provider": "kimi_token_pass",
                        "route": "kimi_judge"}
                    return out
            a, b = split()
            board = arb.arbitrate_board([{
                "bucket": bucket(), "a": a, "b": b,
                "now_ts": NOW, "booking_ts": NOW,
                "seed": "r38"}], checker=Dynamic())
            self.assertEqual(
                board["records"][0]["decision_cohort"],
                "deterministic_fallback_degraded", name)

    def test_canonical_proof_subject_marker_currency_classes(self):
        kimi = self._kimi()
        gate = fallback_group(
            judge_route_attempted="kimi_token_pass",
            judge_provider="kimi_token_pass",
            judge_error_kind="token_pass_not_purchased",
            judge_fallback_cause="token_pass_not_purchased",
            judge_model_attempted=False)
        proof = (
            ("upstream_calls", 99), ("inference_calls", 99),
            ("remote_calls", 99), ("endpoint_calls", 99),
            ("https_requests", 99),
            ("connection_attempts", 99),
            ("fetch_attempts", 99), ("send_attempts", 99),
            ("failed_attempts", 99), ("failed_calls", 99),
            ("cumulative_attempts", 99),
            ("aggregate_calls", 99), ("overall_attempts", 99),
            ("grand_total_attempts", 99),
            ("transport_latency_ms", 9999),
            ("wait_time_ms", 9999), ("queue_time_ms", 9999),
            ("endpoint_latency_ms", 9999),
            ("http_latency_ms", 9999),
            ("call_duration_ms", 9999),
            ("attempt_duration_ms", 9999),
            ("retry_latency_ms", 9999),
            ("latency_nanoseconds", 9000000000),
            ("tokens_spent", 999), ("token_units", 999),
            ("input_cached_tokens", 999), ("cash_paid", 9),
            ("funds_spent", 9), ("expenditure", 9),
            ("expense_total", 9), ("outlay", 9),
            ("cost_value", 9), ("price_value", 9),
            ("payment_made", 9), ("dollars_charged", 9),
            ("charged_usd", 9), ("cost_in_euros", 9),
            ("euros_spent", 9), ("amount_in_gbp", 9),
            ("naira_spent", 9), ("cumulative_cost", 9),
            ("overall_cost", 9))
        for field, value in proof:
            row = dict(gate, **{field: value})
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              field)
            self.assertIsNone(
                arb.token_pass_purchase_state([row]), field)
            row = dict(kimi, notes={
                "transport_attempts": 1, field: value})
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              field)
            row = dict(kimi, **{"judge_" + field: value})
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              field)

    def test_alias_map_proof_alone_in_unnamed_container(self):
        kimi = self._kimi()
        for field, value in (
                ("retries", 99), ("runtime_ms", 9999),
                ("cached_input_tokens", 999),
                ("cache_read_input_tokens", 999),
                ("usage_tokens", 999), ("amount_charged", 9),
                ("charged_amount", 9)):
            row = dict(kimi, notes={field: value})
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              field)
            row = dict(kimi, notes={
                "transport_attempts": 1, field: value})
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              field)
            row = dict(kimi, **{field: value})
            self.assertIsNone(arb.coherent_judge_cohort(row),
                              field)

    def test_personal_modifier_and_catalogue_synonym_packet(self):
        planted = "PLANTED38TOKEN"
        for key in (
                "personal_full_name", "personal_display_name",
                "personal_mobile_number",
                "personal_cell_phone", "personal_work_email",
                "personal_home_address", "home_phone_number",
                "residential_phone_number",
                "partner_email_address", "spouse_phone_number",
                "family_member_name", "family_contact_details",
                "household_address", "dwelling_address",
                "domicile_address", "mailing_address",
                "postal_address", "street_address",
                "permanent_address", "current_address",
                "full_name", "display_name", "given_name",
                "first_name", "last_name", "middle_name",
                "legal_full_name", "preferred_name",
                "nickname", "user_name", "account_username",
                "login_name", "odds_trove", "market_trove",
                "selection_trove", "odds_cellar",
                "market_cellar", "odds_silo", "market_silo",
                "odds_bunker", "odds_file", "market_file",
                "selection_file", "odds_document",
                "whole_market", "total_selection",
                "exhaustive_selection",
                "comprehensive_selection"):
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick",
                                "coverage": {key: planted}},
                          "B": {"verdict": "pick"}},
                      "feedback": {key: planted}}
            self.assertNotIn(planted, json.dumps(
                arbiter_judge.judge_request(packet)), key)
            self.assertNotIn(planted, json.dumps(
                arb._strip_secrets(packet)), key)
        for text in (
                "personal full name is alpha38 beta38.",
                "mailing address is alpha38 street.",
                "full name is alpha38 beta38.",
                "family contact details: alpha38 beta38.",
                "first name is alpha38.",
                "whole market: alpha38 beta38.",
                "odds trove: alpha38 beta38.",
                "market file: alpha38 beta38."):
            packet = {"event_id": "e", "bucket_hash": "h",
                      "triggers": ["disagreement"],
                      "candidates": {
                          "A": {"verdict": "pick",
                                "rationale": text},
                          "B": {"verdict": "pick"}},
                      "feedback": {"note": text}}
            for surface in (arbiter_judge.judge_request(packet),
                            arb._strip_secrets(packet)):
                self.assertNotIn("alpha38", json.dumps(surface),
                                 text)
        packet = {"event_id": "e", "bucket_hash": "h",
                  "triggers": ["disagreement"],
                  "candidates": {
                      "A": {"verdict": "pick", "coverage": {
                          "scorecard": "kept38",
                          "wildcard": "kept38",
                          "team_name": "kept38",
                          "player_name": "kept38",
                          "referee_name": "kept38",
                          "market_name": "kept38",
                          "home_team_name": "kept38",
                          "full_time": "kept38",
                          "complete_match": "kept38"}},
                      "B": {"verdict": "pick"}},
                  "feedback": {"scorecard": "kept38"}}
        self.assertIn("kept38", json.dumps(
            arb._strip_secrets(packet)))

    def test_legitimate_role_and_statistical_model_evidence(self):
        kimi = self._kimi()
        for field, value in (
                ("assistant_referee_name", "John Smith"),
                ("main_referee_name", "John Smith"),
                ("match_referee_name", "John Smith"),
                ("host_team_name", "Home FC"),
                ("referee_full_name", "John Smith"),
                ("expected_goals_model_name", "poisson-v2"),
                ("xg_model_name", "poisson-v2"),
                ("poisson_model_name", "poisson-v2"),
                ("elo_model_name", "elo-v2"),
                ("rating_model_name", "rating-v2"),
                ("win_probability_model_name", "poisson-v2"),
                ("goal_probability_model_name", "poisson-v2"),
                ("probability_model_id", "poisson-v2"),
                ("pricing_model_id", "v2"),
                ("scoring_model_code", "score-v2"),
                ("expected_goals_model_version", "v2"),
                ("model_win_probability", 0.62),
                ("model_home_probability", 0.55),
                ("model_away_xg", 1.1),
                ("model_total_goals", 2.7),
                ("model_predicted_score", "2-1"),
                ("model_forecast", "home"),
                ("model_prediction", "home"),
                ("model_estimate", 0.62)):
            row = dict(kimi, evidence={field: value})
            self.assertEqual(arb.coherent_judge_cohort(row),
                             "judge", field)
            self.assertIs(arb.token_pass_purchase_state([row]),
                          True, field)
            self.assertEqual(
                arb.judge_census([row])["judge_decided"], 1,
                field)
        for container, value in (
                ("match_evidence", {"duration_seconds": 5400}),
                ("match_evidence", {"elapsed_seconds": 5400}),
                ("team_statistics",
                 {"duration_ms": 5400000, "shots": 9}),
                ("evidence", {"duration_minutes": 90})):
            row = dict(kimi, **{container: value})
            self.assertEqual(arb.coherent_judge_cohort(row),
                             "judge", container)
        row = dict(kimi, notes={"duration_ms": 9999})
        self.assertIsNone(arb.coherent_judge_cohort(row))
        row = dict(kimi, evidence={"referee_name": "anthropic"})
        self.assertIsNone(arb.coherent_judge_cohort(row))


def test_round_thirty_nine_actor_proof_packet_and_legitimate_neighbours():
    base = dict(judge_group(), judge_attempts=1,
                judge_transport_attempts=1,
                judge_latency_ms=1000.0)
    actor_keys = [
        "presiding_officer_name", "returning_officer_name",
        "duly_appointed_picker_name",
        "lawfully_appointed_picker_name",
        "jointly_appointed_picker_name", "final_ruler_name",
        "outcome_ruler_name", "decision_ruler",
        "binding_picker_name", "definitive_decider_name",
        "executive_picker_name", "picker_telephone_number",
        "picker_mobile", "picker_whatsapp",
        "picker_telegram_handle", "picker_social_profile",
        "picker_webpage", "picker_initials",
        "picker_signature_image",
    ]
    for key in actor_keys:
        record = dict(base)
        record[key] = "Jane Operator"
        assert arb.coherent_judge_cohort(record) is None, key

    class Dynamic:
        def __getattr__(self, name):
            if name in ("duly_appointed_picker_name",
                        "presiding_officer_name",
                        "final_ruler_name",
                        "picker_telephone_number"):
                return "Jane Operator"
            raise AttributeError(name)

    found = arb.identity_attributes(Dynamic())
    assert set(found) == {
        "duly_appointed_picker_name",
        "presiding_officer_name", "final_ruler_name",
        "picker_telephone_number"}

    proof_fields = [
        "gateway_latency_ms", "service_latency_ms",
        "backend_latency_ms", "server_latency_ms",
        "client_latency_ms", "downstream_latency_ms",
        "external_latency_ms", "third_party_latency_ms",
        "response_delay_ms", "processing_delay_seconds",
        "inference_delay_ms", "turnaround_time_ms",
        "queueing_delay_ms", "gateway_calls",
        "service_calls", "backend_requests",
        "client_requests", "downstream_attempts",
        "external_calls", "llm_calls", "ai_calls",
        "cached_prompt_tokens", "cached_completion_tokens",
        "cache_read_prompt_tokens", "prompt_cache_tokens",
        "input_cache_tokens", "token_expenditure",
        "tokens_burned", "billable_input_token_units",
        "prompt_token_spend", "cost_in_bitcoin",
        "charged_in_credits", "cost_credits",
        "cost_in_aed", "amount_aed", "cost_in_krw",
        "cost_in_kobo", "charged_kobo", "fee_kobo",
        "price_in_pence", "tariff", "tariff_amount",
        "rate_charged", "billing_rate", "unit_price",
        "cash_outlay", "sum_of_attempts", "attempts_sum",
        "running_total_attempts", "lifetime_attempts",
        "all_time_attempts", "latency_sum_ms",
        "year_to_date_cost", "month_to_date_spend",
    ]
    for field in proof_fields:
        record = dict(base)
        record["notes"] = {field: 999999}
        assert arb.coherent_judge_cohort(record) is None, field

    packet_keys = [
        "surname", "forename", "given_names", "first_names",
        "last_names", "full_names", "display_names",
        "preferred_names", "usernames", "login_id",
        "account_handle", "social_handle", "profile_handle",
        "home_telephone_number", "personal_telephone",
        "family_telephone_number", "spouse_telephone",
        "next_of_kin_telephone",
        "emergency_contact_telephone_number",
        "residential_street_address", "home_street_address",
        "postal_street_address", "mailing_street_address",
        "permanent_home_address", "billing_address",
        "delivery_address", "contact_address", "odds_atlas",
        "market_atlas", "selection_compendium",
        "odds_encyclopedia", "market_gazetteer",
        "leg_almanac", "odds_anthology", "market_treasury",
        "selection_hoard", "odds_stash", "market_cache",
        "odds_cache", "selection_cache", "complete_slate",
        "entire_slate", "full_slate", "whole_slate",
        "complete_board", "entire_board", "full_board",
        "complete_menu", "entire_menu", "whole_menu",
        "unabridged_market", "uncut_selection", "all_market",
        "all_selection", "all_leg", "all_outcome",
        "every_market", "every_selection", "each_market",
    ]
    for key in packet_keys:
        assert arb.secret_shaped_key(
            arb._normalised_identity_key(key), key), key
    for text in ("Surname: Smith",
                 "Home telephone number: 0803",
                 "Billing address: 1 Street",
                 "Given names: Adaeze",
                 "Odds atlas: Over 1.9 Under 1.9",
                 "Every market: Over 1.9",
                 "Complete slate: Over 1.9"):
        assert "Smith" not in arb.redact_secret_text(text)
        assert "0803" not in arb.redact_secret_text(text)
        assert "1.9" not in arb.redact_secret_text(text) \
            or "Street" not in text
    for key in ("scorecard", "wildcard", "team_name",
                "player_name", "referee_name", "market_name",
                "full_time", "complete_match",
                "home_team_name"):
        assert not arb.secret_shaped_key(
            arb._normalised_identity_key(key), key), key

    legitimate = {
        "video_assistant_referee_name": "Jane Ref",
        "assistant_video_referee_name": "Jane Ref",
        "match_official_name": "Jane Ref",
        "dixon_coles_model_name": "Dixon-Coles",
        "bradley_terry_model_version": "2.1",
        "monte_carlo_model_name": "Monte Carlo",
        "bivariate_poisson_model_name": "BivPoisson",
        "team_strength_model_name": "Strength",
        "expected_points_model_name": "xP",
        "model_draw_probability": 0.27,
        "model_btts_probability": 0.52,
        "model_clean_sheet_probability": 0.31,
        "model_over_probability": 0.61,
        "model_correct_score_probability": 0.11,
        "model_first_goal_probability": 0.58,
        "model_corner_count": 9.4,
        "model_shots_forecast": 12.2,
    }
    for key, value in legitimate.items():
        record = dict(base)
        record[key] = value
        assert arb.coherent_judge_cohort(record) == "judge", key
        record[key] = "anthropic"
        assert arb.coherent_judge_cohort(record) is None, key


class RoundThirtyNineRegressionTests(unittest.TestCase):
    def test_round_thirty_nine_neighbours(self):
        test_round_thirty_nine_actor_proof_packet_and_legitimate_neighbours()


class RoundFortyRegressionTests(unittest.TestCase):
    def test_round_forty_neighbours(self):
        base = dict(judge_group(), judge_attempts=1,
                    judge_transport_attempts=1,
                    judge_latency_ms=1000.0)
        actor_keys = [
            "formally_appointed_officer_name",
            "officially_designated_officer_name",
            "legally_appointed_ruler_name",
            "interim_officer_name", "reigning_ruler_name",
            "decision_chair_name", "verdict_president_name",
            "decision_director_name", "signing_manager_name",
            "officer_cellphone", "officer_phone",
            "officer_whatsapp_number",
            "officer_telegram_username",
            "officer_social_handle", "officer_profile_link",
            "officer_homepage", "officer_avatar",
            "officer_signature_file", "officer_screen_name",
            "officer_user_id", "officer_contact_email",
            "final_officer_whatsapp_number",
        ]
        for key in actor_keys:
            record = dict(base)
            record[key] = "Cerebras"
            self.assertIsNone(
                arb.coherent_judge_cohort(record), key)

        class Dynamic:
            def __getattr__(self, name):
                if name in ("formally_appointed_officer_name",
                            "officer_cellphone",
                            "officer_whatsapp_number",
                            "decision_chair_name",
                            "interim_officer_name"):
                    return "Cerebras"
                raise AttributeError(name)

        found = arb.identity_attributes(Dynamic())
        self.assertEqual(set(found), {
            "formally_appointed_officer_name",
            "officer_cellphone", "officer_whatsapp_number",
            "decision_chair_name", "interim_officer_name"})

        proof_fields = [
            "proxy_latency_ms", "vendor_latency_ms",
            "platform_latency_ms", "host_latency_ms",
            "origin_latency_ms", "edge_latency_ms",
            "llm_latency_ms", "ai_latency_ms",
            "latency_in_seconds", "time_spent_ms",
            "waiting_time_ms", "cache_tokens_read",
            "tokens_cache_read", "read_cache_tokens",
            "tokens_read_from_cache", "tokens_cached",
            "hit_cache_tokens", "token_burn", "tokens_burnt",
            "burned_token_count", "token_outlay",
            "token_expense", "token_charges",
            "token_units_billed", "token_spending",
            "expenditure_input_tokens", "credits_used",
            "used_credits", "credit_spend", "gbp_total",
            "pence_total", "total_pence", "amount_tariff",
            "charged_rate", "price_per_unit",
            "per_unit_price", "outlay_cash", "spent_money",
            "dollar_spend", "quarter_to_date_cost",
            "week_to_date_cost", "day_to_date_cost",
            "to_date_cost", "historical_cost",
            "inception_to_date_cost", "proxy_calls",
            "vendor_calls", "third_party_attempts",
            "proxy_attempts", "platform_attempts",
            "host_attempts", "retried_calls", "call_retries",
        ]
        for field in proof_fields:
            record = dict(base)
            record["notes"] = {field: 999999}
            self.assertIsNone(
                arb.coherent_judge_cohort(record), field)
        for field in ("exchange_rate", "win_rate",
                      "sum_of_goals"):
            record = dict(base)
            record["notes"] = {field: 999999}
            self.assertEqual(
                arb.coherent_judge_cohort(record), "judge",
                field)

        packet_keys = [
            "surnames", "forenames", "login_identifier",
            "screen_name", "display_handle",
            "personal_mobile", "home_mobile",
            "primary_home_address", "main_home_address",
            "invoice_address", "registered_address",
            "official_address", "work_address",
            "office_address", "legal_names", "birth_names",
            "former_names", "previous_names", "family_names",
            "personal_names", "login_username", "user_login",
            "login_handle_name", "handle_name",
            "social_username", "telephone_home",
            "telephone_personal", "mobile_home",
            "cellphone_number", "complete_legs",
            "complete_markets", "complete_selections",
            "complete_boards", "complete_menus", "all_board",
            "all_boards", "all_menu", "all_menus",
            "all_slate", "all_archive", "all_atlas",
            "all_cache", "all_library", "every_board",
            "every_menu", "every_markets", "each_board",
            "each_menu", "each_selections",
        ]
        for key in packet_keys:
            self.assertTrue(arb.secret_shaped_key(
                arb._normalised_identity_key(key), key), key)
        for text in ("Surnames: Smith", "Forenames: Ada",
                     "Login identifier: ada1",
                     "Screen name: ada1",
                     "Personal mobile: 0803",
                     "Shipping address: 1 Street",
                     "Registered address: 1 Street",
                     "Work address: 1 Street",
                     "Office address: 1 Street",
                     "Family names: Smith",
                     "Personal names: Ada",
                     "Cellphone number: 0803",
                     "Atlas of odds: Over 1.9",
                     "Compendium of odds: Over 1.9",
                     "Cache of odds: Over 1.9",
                     "Complete markets: Over 1.9",
                     "Complete selections: Over 1.9",
                     "All slate: Over 1.9",
                     "Every board: Over 1.9",
                     "Each menu: Over 1.9"):
            redacted = arb.redact_secret_text(text)
            self.assertNotIn("Smith", redacted, text)
            self.assertNotIn("0803", redacted, text)
            self.assertNotIn("1.9", redacted, text)
        for key in ("team_name", "player_name", "coach_name",
                    "venue_name", "home_team_name",
                    "market_name", "referee_full_name",
                    "full_time", "complete_match", "scorecard",
                    "wildcard"):
            self.assertFalse(arb.secret_shaped_key(
                arb._normalised_identity_key(key), key), key)

        legitimate = {
            "video_assistant_referee": "Jane Ref",
            "assistant_referee": "Jane Ref",
            "match_official": "Jane Ref",
            "model_both_teams_to_score": 0.5,
            "latest_resolution_source": "latest",
        }
        for key, value in legitimate.items():
            record = dict(base)
            record[key] = value
            self.assertEqual(
                arb.coherent_judge_cohort(record), "judge",
                key)
            record[key] = "anthropic"
            self.assertIsNone(
                arb.coherent_judge_cohort(record), key)
        for key in ("president_name", "team_manager_name"):
            record = dict(base)
            record[key] = "Jane Ordinary"
            self.assertEqual(
                arb.coherent_judge_cohort(record), "judge",
                key)


class RoundFortyOneRegressionTests(unittest.TestCase):
    def test_round_forty_one_neighbours(self):
        base = dict(judge_group(), judge_attempts=1,
                    judge_transport_attempts=1,
                    judge_latency_ms=1000.0)
        actor_keys = [
            "caretaker_officer_name",
            "provisional_picker_name", "current_officer_name",
            "approval_officer_name", "endorsement_chair_name",
            "decision_boss_name", "verdict_secretary_name",
            "decision_overseer_name", "officer_signal_number",
            "officer_discord_handle",
            "officer_linkedin_profile", "picker_fingerprint",
            "decision_from", "ruling_through",
            "approved_with",
        ]
        for key in actor_keys:
            record = dict(base)
            record[key] = "Jane Operator"
            self.assertIsNone(
                arb.coherent_judge_cohort(record), key)

        class Dynamic:
            def __getattr__(self, name):
                if name in ("caretaker_officer_name",
                            "approval_officer_name",
                            "decision_boss_name",
                            "officer_signal_number",
                            "officer_discord_handle"):
                    return "Jane Operator"
                raise AttributeError(name)

        self.assertEqual(
            set(arb.identity_attributes(Dynamic())),
            {"caretaker_officer_name",
             "approval_officer_name", "decision_boss_name",
             "officer_signal_number",
             "officer_discord_handle"})

        proof_fields = [
            "relay_latency_ms",
            "artificial_intelligence_latency_ms",
            "supplier_attempts", "completion_calls",
            "resent_calls", "attempts_used", "rtt_ms",
            "time_to_first_token_ms", "credits_consumed",
            "price_per_token", "cache_reads",
            "tokens_saved", "bill_amount", "amount_owed",
            "usd_bill", "cedis_total", "eth_total",
            "ytd_cost", "cumulative_fees",
            "season_to_date_cost",
        ]
        for field in proof_fields:
            record = dict(base)
            record["notes"] = {field: 999999}
            self.assertIsNone(
                arb.coherent_judge_cohort(record), field)

        packet_keys = [
            "email", "phone", "mobile_phone_number",
            "contact_number", "whatsapp", "married_name",
            "alias_name", "pen_name", "former_address",
            "correspondence_address", "emails",
            "phone_numbers", "mobile_numbers",
            "telephone_numbers", "landline_number",
            "work_phone_number", "office_phone_number",
            "cell_number", "contact_numbers",
            "whatsapp_numbers", "signal_number",
            "discord_username", "slack_handle",
            "linkedin_profile", "social_profile",
            "profile_url", "profile_link", "homepage_url",
            "personal_website", "home_postcode",
            "residential_postcode", "home_zip_code",
            "postcode", "postal_code", "temporary_address",
            "secondary_address", "alternate_address",
            "previous_address", "parent_address",
            "emergency_address", "guardian_address",
            "beneficiary_name", "beneficiary_address",
            "children_names", "parents_names",
            "sibling_name", "dependant_name",
            "emergency_contacts_names",
            "next_of_kins_names", "spouses_names",
            "partners_names", "relatives_names",
            "odds_inventories", "market_libraries",
            "aggregate_markets", "selection_directories",
            "leg_repositories", "outcome_compendia",
            "market_inventories", "selection_libraries",
            "leg_directories", "outcome_repositories",
            "overall_market", "consolidated_selection",
        ]
        for key in packet_keys:
            self.assertTrue(arb.secret_shaped_key(
                arb._normalised_identity_key(key), key), key)
        for text in ("Email: ada@example.com",
                     "Mobile phone number: 0803",
                     "Married name: Smith",
                     "Former address: 1 Street",
                     "Odds inventories: Over 1.9",
                     "Inventories of odds: Over 1.9",
                     "Aggregate markets: Over 1.9",
                     "Directories of markets: Over 1.9",
                     "Repositories of selections: Over 1.9",
                     "Compendia of odds: Over 1.9",
                     "Libraries of odds: Over 1.9",
                     "Overall market: Over 1.9"):
            redacted = arb.redact_secret_text(text)
            self.assertNotIn("ada@example.com", redacted,
                             text)
            self.assertNotIn("0803", redacted, text)
            self.assertNotIn("Smith", redacted, text)
            self.assertNotIn("1.9", redacted, text)
        for key in ("team_name", "player_name", "coach_name",
                    "venue_name", "home_team_name",
                    "market_name", "referee_full_name",
                    "full_time", "complete_match", "scorecard",
                    "wildcard"):
            self.assertFalse(arb.secret_shaped_key(
                arb._normalised_identity_key(key), key), key)

        legitimate = {
            "form_model_name": "Form",
            "glicko_model_name": "Glicko",
            "bayesian_model_name": "Bayesian",
            "logistic_model_name": "Logistic",
            "neural_network_model_name": "Neural",
            "both_teams_to_score_model": 0.5,
            "model_expected_points": 1.4,
            "additional_assistant_referee_name": "Jane Ref",
            "reserve_assistant_referee_name": "Jane Ref",
            "referee_observer_name": "Jane Ref",
            "club_owner_name": "Jane Owner",
            "president_name": "Jane President",
            "team_manager_name": "Jane Manager",
        }
        for key, value in legitimate.items():
            record = dict(base)
            record[key] = value
            self.assertEqual(
                arb.coherent_judge_cohort(record), "judge",
                key)
            if key not in ("president_name",
                           "team_manager_name"):
                record[key] = "anthropic"
                self.assertIsNone(
                    arb.coherent_judge_cohort(record), key)


class RoundFortyTwoRegressionTests(unittest.TestCase):
    def test_round_forty_two_neighbours(self):
        base = dict(judge_group(), judge_attempts=1,
                    judge_transport_attempts=1,
                    judge_latency_ms=1000.0)
        actor_keys = [
            "decision_chairman_name", "substitute_picker_name",
            "alternate_chooser_name", "relief_decider_name",
            "award_picker_name", "pronouncement_by",
            "decision_on_behalf_of", "verdict_as_per",
            "validated_by", "authenticated_by", "audited_by",
            "evaluated_by", "assessed_by", "arbitrated_by",
            "signed_off_by", "picker_instagram_handle",
            "picker_twitter_handle", "picker_voiceprint",
            "picker_passport", "sentencer_name",
            "decision_captain_name", "reseller_name",
        ]
        for key in actor_keys:
            record = dict(base)
            record[key] = "anthropic"
            self.assertIsNone(
                arb.coherent_judge_cohort(record), key)

        class Dynamic:
            def __getattr__(self, name):
                if name in ("decision_chairman_name",
                            "substitute_picker_name",
                            "picker_instagram_handle"):
                    return "anthropic"
                raise AttributeError(name)

        self.assertEqual(
            set(arb.identity_attributes(Dynamic())),
            {"decision_chairman_name",
             "substitute_picker_name",
             "picker_instagram_handle"})

        proof_fields = [
            "repeated_calls", "attempts_spent",
            "attempts_expended", "retries_spent",
            "machine_learning_latency_ms",
            "time_to_last_token_ms", "tokens_spared",
            "token_price", "sum_owed", "balance_owed",
            "total_bitcoins", "total_won", "total_pesos",
            "quarter_to_date_total",
            "fiscal_year_to_date_total", "aggregate_costs",
            "aggregate_bills", "broker_latency_ms",
            "calls_placed", "responses_received",
            "turnaround_ms", "total_spent",
        ]
        for field in proof_fields:
            record = dict(base)
            record["notes"] = {field: 999999}
            self.assertIsNone(
                arb.coherent_judge_cohort(record), field)

        packet_keys = [
            "telegram_handle", "instagram_handle",
            "twitter_handle", "tiktok_handle",
            "youtube_channel", "github_profile",
            "mastodon_handle", "bluesky_handle",
            "threads_handle", "snapchat_handle",
            "reddit_username", "twitch_handle", "wechat_id",
            "viber_number", "born_on", "hometown",
            "nationality", "nin_number",
            "national_identity_number", "bvn_number",
            "bank_verification_number", "blood_type",
            "retina_scan", "house_number",
            "apartment_number", "school_name",
            "employer_name", "occupation", "salary",
            "annual_income", "marital_status", "religion",
            "ethnicity", "health_condition", "diagnosis",
            "medication", "criminal_record", "credit_score",
            "sons_name", "daughters_name", "husbands_name",
            "roommate_name", "landlord_name",
            "girlfriend_name", "complete_offering",
            "complete_offerings",
        ]
        for key in packet_keys:
            self.assertTrue(arb.secret_shaped_key(
                arb._normalised_identity_key(key), key), key)
        for text in ("Telegram handle: ada",
                     "Instagram handle: ada",
                     "Blood type: O",
                     "Nationality: Nigerian",
                     "Employer name: Acme", "Salary: 100",
                     "Marital status: single",
                     "Complete offering: Over 1.9",
                     "Complete offerings: Over 1.9"):
            redacted = arb.redact_secret_text(text)
            self.assertNotIn("ada", redacted, text)
            self.assertNotIn("Acme", redacted, text)
            self.assertNotIn("1.9", redacted, text)
        self.assertIn(
            "offering",
            arb.redact_secret_text(
                "The team offering chances down the left."))

        legitimate = {
            "president_name": "Jane President",
            "club_president_name": "Jane President",
            "team_manager_name": "Jane Manager",
            "manager_name": "Jane Manager",
            "foreman_name": "Jane Foreman",
            "probability_model": "Poisson",
            "captain_name": "Jane Captain",
            "coach_name": "Jane Coach",
        }
        for key, value in legitimate.items():
            record = dict(base)
            record[key] = value
            self.assertEqual(
                arb.coherent_judge_cohort(record), "judge",
                key)
            record[key] = "anthropic"
            self.assertIsNone(
                arb.coherent_judge_cohort(record), key)
        record = dict(base)
        record["probability_model"] = {"name": "Poisson"}
        self.assertEqual(
            arb.coherent_judge_cohort(record), "judge")


class RoundFortyThreeRegressionTests(unittest.TestCase):
    def test_round_forty_three_neighbours(self):
        base = dict(judge_group(), judge_attempts=1,
                    judge_transport_attempts=1,
                    judge_latency_ms=1000.0)
        actor_keys = [
            "standin_picker_name", "elected_decider_name",
            "cleared_by", "vetted_by", "checked_by",
            "endorsed_picker_name", "picker_via",
            "by_way_of", "under_authority_of",
            "at_direction_of", "on_orders_of",
            "representing", "acting_for", "speaking_for",
            "for_and_on_behalf_of", "wholesaler_name",
            "contractor_name", "subcontractor_name",
            "aggregator_name", "licensee_name",
            "carrier_name", "retailer_name",
            "marketplace_name", "picker_facebook_profile",
            "picker_face_id", "picker_thumbprint",
            "picker_dna_profile", "picker_skype_id",
            "picker_of_record", "decider_of_record",
            "final_say", "final_word", "last_word",
            "tiebreaker_name", "tie_breaker_name",
            "casting_vote_name",
        ]
        for key in actor_keys:
            record = dict(base)
            record[key] = "anthropic"
            self.assertIsNone(
                arb.coherent_judge_cohort(record), key)

        class Dynamic:
            def __getattr__(self, name):
                if name in ("standin_picker_name",
                            "picker_via", "final_say",
                            "wholesaler_name",
                            "interim_manager_name",
                            "head_coach_name"):
                    return "anthropic"
                raise AttributeError(name)

        self.assertEqual(
            set(arb.identity_attributes(Dynamic())),
            {"standin_picker_name", "picker_via",
             "final_say", "wholesaler_name",
             "interim_manager_name", "head_coach_name"})

        roles = [
            "interim_manager_name",
            "caretaker_manager_name",
            "acting_captain_name", "youth_coach_name",
            "goalkeeping_coach_name", "fitness_coach_name",
            "head_coach_name", "sporting_director_name",
            "technical_director_name",
            "academy_director_name", "kit_manager_name",
            "stadium_manager_name", "physio_name",
            "scout_name", "analyst_name",
            "stand_in_goalkeeper_name",
            "substitute_goalkeeper_name",
            "former_coach_name", "incoming_manager_name",
            "outgoing_manager_name",
            "assistant_manager_name",
            "first_team_coach_name",
            "reserve_team_manager_name",
            "under21_coach_name",
            "womens_team_manager_name",
        ]
        for key in roles:
            record = dict(base)
            record[key] = "Jane Ordinary"
            self.assertEqual(
                arb.coherent_judge_cohort(record), "judge",
                key)
            record[key] = "anthropic"
            self.assertIsNone(
                arb.coherent_judge_cohort(record), key)

        proof_fields = [
            "duplicate_calls", "extra_calls",
            "additional_calls", "further_attempts",
            "more_retries", "queries_sent", "executions",
            "attempts_burned", "budget_consumed",
            "quota_used", "quota_consumed",
            "allowance_used", "tokens_remaining",
            "tokens_left", "token_allowance",
            "token_quota", "token_budget",
            "tokens_credited", "tokens_refunded",
            "aggregator_latency_ms",
            "wholesaler_latency_ms",
            "contractor_latency_ms",
            "operator_latency_ms", "time_to_first_byte_ms",
            "time_to_response_ms",
            "time_to_completion_ms", "time_to_answer_ms",
            "cost_per_call", "price_per_request",
            "total_coins", "total_sterling",
            "life_to_date_total", "trailing_total",
            "rolling_total", "all_time_total",
            "grand_total", "net_cost", "gross_cost",
            "total_expenses", "sum_total",
        ]
        for field in proof_fields:
            record = dict(base)
            record["notes"] = {field: 999999}
            self.assertIsNone(
                arb.coherent_judge_cohort(record), field)
        for field in ("total_shots", "total_corners",
                      "total_goals", "aggregate_score",
                      "combined_goals", "rolling_form",
                      "trailing_form", "lifetime_goals"):
            record = dict(base)
            record["notes"] = {field: 12}
            self.assertEqual(
                arb.coherent_judge_cohort(record), "judge",
                field)

        packet_keys = [
            "skype_id", "mobile_number", "email_address",
            "gender", "race", "disability",
            "political_affiliation", "union_membership",
            "drivers_licence", "brother_name",
            "sister_name", "uncle_name", "aunt_name",
            "cousin_name", "nephew_name", "niece_name",
            "neighbour_name", "neighbor_name",
            "friend_name", "colleague_name",
            "teacher_name", "doctor_name", "face_scan",
            "voice_sample", "height_cm", "weight_kg",
            "shoe_size", "complete_listings",
            "full_listings", "listings_complete",
            "menu_complete", "assortment_complete",
        ]
        for key in packet_keys:
            self.assertTrue(arb.secret_shaped_key(
                arb._normalised_identity_key(key), key), key)
        for key in ("fixture_listings", "match_listings",
                    "team_name", "player_name"):
            self.assertFalse(arb.secret_shaped_key(
                arb._normalised_identity_key(key), key), key)
        for text in ("Mobile number: 0803",
                     "Gender: female",
                     "Brother name: Bob",
                     "Face scan: xyz", "Voice sample: xyz",
                     "Height cm: 180", "Weight kg: 80",
                     "Political affiliation: example",
                     "Union membership: example",
                     "Disability: example",
                     "Complete listings: Over 1.9",
                     "Assortment complete: Over 1.9",
                     "Listings complete: Over 1.9"):
            redacted = arb.redact_secret_text(text)
            self.assertNotIn("0803", redacted, text)
            self.assertNotIn("Bob", redacted, text)
            self.assertNotIn("1.9", redacted, text)
        self.assertEqual(
            arb.redact_secret_text(
                "Email address: a@example.com"),
            "[redacted]")
        for text in (
                "The team offering chances down the left.",
                "Height advantage at corners helps.",
                "The brother club plays tonight.",
                "Fixture listings show three matches."):
            self.assertEqual(
                arb.redact_secret_text(text), text)

        statistical = {
            "forecasting_model": "Poisson",
            "simulation_model": "Monte Carlo",
            "markov_model": "Markov",
            "match_model": "Poisson",
            "model_brier_score": 0.21,
            "model_log_loss": 0.64,
            "model_auc": 0.71,
        }
        for key, value in statistical.items():
            record = dict(base)
            record[key] = value
            self.assertEqual(
                arb.coherent_judge_cohort(record), "judge",
                key)
            record["notes"] = {key: value}
            self.assertEqual(
                arb.coherent_judge_cohort(record), "judge",
                key)
        for key in ("forecasting_model",
                    "simulation_model", "markov_model",
                    "match_model"):
            record = dict(base)
            record[key] = "anthropic"
            self.assertIsNone(
                arb.coherent_judge_cohort(record), key)
        record = dict(base)
        record["forecasting_model"] = {"name": "Poisson"}
        self.assertEqual(
            arb.coherent_judge_cohort(record), "judge")
        record = dict(base)
        record["notes"] = {"elapsed_minutes": 78,
                           "shots": 12, "corners": 6}
        self.assertEqual(
            arb.coherent_judge_cohort(record), "judge")
        record["notes"] = {"duration_minutes": 94,
                           "shots": 12}
        self.assertEqual(
            arb.coherent_judge_cohort(record), "judge")


class RoundFortyFourRegressionTests(unittest.TestCase):
    def test_round_forty_four_neighbours(self):
        base = dict(judge_group(), judge_attempts=1,
                    judge_transport_attempts=1,
                    judge_latency_ms=1000.0)
        actor_keys = [
            "approved_picker_name", "chosen_picker_name",
            "selected_picker_name",
            "accredited_picker_name",
            "recognised_picker_name",
            "licensed_picker_name",
            "certified_picker_name",
            "mandated_picker_name",
            "delegated_picker_name", "sworn_picker_name",
            "credentialed_picker_name",
            "qualified_picker_name", "vetted_picker_name",
            "cleared_picker_name", "trusted_picker_name",
            "genuine_picker_name",
            "canonical_picker_name", "proven_picker_name",
            "established_picker_name",
            "nominated_picker_name", "sanctioner_name",
            "delegator_name", "voter_name",
            "guarantor_name", "underwriter_name",
            "patron_name", "decision_accepted_by",
            "decision_passed_by", "decision_mandated_by",
            "decision_delegated_by",
            "decision_appointed_by",
            "decision_nominated_by",
            "decision_elected_by",
            "decision_designated_by",
            "decision_recognised_by",
            "decision_allowed_by", "decision_enabled_by",
            "decision_facilitated_by",
            "decision_brokered_by",
            "decision_channelled_by",
            "decision_relayed_by",
            "decision_forwarded_by",
            "decision_transmitted_by",
            "decision_delivered_by", "decision_served_by",
            "decision_hosted_by", "decision_sponsored_by",
            "decision_guaranteed_by",
            "decision_insured_by", "decision_financed_by",
            "decision_bankrolled_by", "on_behalf_of",
            "in_the_name_of", "on_the_authority_of",
            "at_the_behest_of", "at_the_request_of",
            "courtesy_of", "through_the_good_offices_of",
            "per_procurationem", "on_behalf", "in_name_of",
            "dealer_name", "franchisee_name",
            "franchisor_name", "concessionaire_name",
            "stockist_name", "importer_name",
            "exporter_name", "fabricator_name",
            "assembler_name", "integrator_name",
            "picker_orcid", "picker_zoom",
            "picker_facetime", "picker_kakaotalk",
            "picker_line", "picker_matrix",
            "picker_nostr", "picker_keybase",
            "picker_threema", "picker_wire_handle",
            "picker_teams_id", "picker_zoom_id",
            "picker_facetime_id", "picker_orcid_id",
            "picker_steam_id", "picker_gamertag",
            "final_decision_name", "final_call_name",
            "last_call", "deciding_vote",
            "tie_breaking_vote", "casting_ballot",
            "swing_vote", "final_voice", "decisive_voice",
            "deciding_voice", "final_say_so",
        ]
        for key in actor_keys:
            record = dict(base)
            record[key] = "anthropic"
            self.assertIsNone(
                arb.coherent_judge_cohort(record), key)

        class Dynamic:
            def __getattr__(self, name):
                if name in ("on_behalf_of",
                            "approved_picker_name",
                            "joint_manager_name",
                            "final_decision_name",
                            "dealer_name"):
                    return "anthropic"
                raise AttributeError(name)

        self.assertEqual(
            set(arb.identity_attributes(Dynamic())),
            {"on_behalf_of", "approved_picker_name",
             "joint_manager_name", "final_decision_name",
             "dealer_name"})

        roles = [
            "joint_manager_name", "player_manager_name",
            "interim_head_coach_name",
            "acting_head_coach_name",
            "deputy_head_coach_name",
            "assistant_head_coach_name",
            "joint_head_coach_name",
            "senior_team_manager_name",
            "womens_head_coach_name", "under18_coach_name",
            "under17_coach_name", "under19_coach_name",
            "under20_coach_name", "u18_coach_name",
            "u21_coach_name", "youth_team_coach_name",
            "set_piece_coach_name",
            "strength_and_conditioning_coach_name",
            "director_of_football_name",
            "head_of_recruitment_name", "club_doctor_name",
            "team_doctor_name", "club_secretary_name",
            "equipment_manager_name", "co_manager_name",
        ]
        for key in roles:
            record = dict(base)
            record[key] = "Jane Ordinary"
            self.assertEqual(
                arb.coherent_judge_cohort(record), "judge",
                key)
            record[key] = "anthropic"
            self.assertIsNone(
                arb.coherent_judge_cohort(record), key)

        statistical = [
            "state_space_model", "hidden_markov_model",
            "gaussian_process_model", "decision_tree_model",
            "xgboost_model", "lightgbm_model",
            "catboost_model", "time_series_model",
            "autoregressive_model", "arima_model",
            "copula_model", "probit_model",
            "zero_inflated_poisson_model",
            "negative_binomial_model", "skellam_model",
            "maher_model", "poisson_model",
        ]
        for key in statistical:
            record = dict(base)
            record[key] = "Poisson"
            self.assertEqual(
                arb.coherent_judge_cohort(record), "judge",
                key)
            record[key] = {"name": "Poisson"}
            self.assertEqual(
                arb.coherent_judge_cohort(record), "judge",
                key)
            record[key] = "anthropic"
            self.assertIsNone(
                arb.coherent_judge_cohort(record), key)
        for key in ("model_rmse", "model_mae",
                    "model_mse", "model_rps",
                    "model_log_score",
                    "model_spherical_score",
                    "model_calibration_error", "model_ece",
                    "model_sharpness", "model_resolution",
                    "model_reliability",
                    "model_discrimination", "model_gini",
                    "model_ks_statistic"):
            record = dict(base)
            record["notes"] = {key: 0.21, "shots": 12,
                               "corners": 6}
            self.assertEqual(
                arb.coherent_judge_cohort(record), "judge",
                key)

        proof_fields = [
            "query_count", "query_total",
            "additional_query", "queries_dispatched",
            "queries_issued", "queries_launched",
            "queries_fired", "requests_dispatched",
            "requests_submitted", "queries_submitted",
            "queries_posted", "tries_taken",
            "attempts_taken", "attempts_logged",
            "attempts_recorded", "attempts_observed",
            "attempts_registered", "attempts_counted",
            "attempts_tallied", "inference_count",
            "model_calls", "operator_calls",
            "aggregator_calls", "wholesaler_calls",
            "contractor_requests", "marketplace_calls",
            "retailer_calls", "carrier_calls",
            "licensee_calls", "subcontractor_calls",
            "repeat_calls", "replayed_calls",
            "replay_count", "second_attempts",
            "followup_calls", "follow_up_requests",
            "subsequent_calls", "another_call",
            "one_more_call", "tokens_dispatched",
            "input_tokens_sent", "prompt_tokens_submitted",
            "output_tokens_generated",
            "completion_tokens_produced",
            "tokens_generated", "tokens_produced",
            "tokens_emitted", "tokens_returned",
            "tokens_received", "input_tokens_received",
            "tokens_processed", "tokens_handled",
            "tokens_invoiced", "tokens_debited",
            "tokens_deducted", "tokens_withdrawn",
            "tokens_allocated", "tokens_granted",
            "tokens_purchased", "tokens_bought",
            "tokens_expired", "cache_miss_tokens",
            "cache_miss_count", "uncached_tokens",
            "non_cached_tokens", "fresh_tokens",
            "time_to_first_output", "time_to_first_result",
            "time_to_first_word", "time_to_first_chunk",
            "time_to_first_delta", "first_token_latency",
            "first_byte_latency", "response_start_ms",
            "stream_start_ms", "time_until_response",
            "time_until_first_token",
            "latency_to_first_token",
            "delay_before_response", "wait_before_answer",
            "elapsed_wall_ms", "dealer_latency_ms",
            "franchisee_response_ms", "amount_remitted",
            "amount_transferred", "amount_debited",
            "amount_deducted", "amount_withdrawn",
            "total_remitted", "funds_disbursed",
            "disbursement_amount", "remittance_amount",
            "settlement_amount", "amount_settled",
            "spending_total", "outgoings_total",
            "overhead_cost", "operating_cost",
            "running_cost", "cost_per_response",
            "cost_per_completion", "cost_per_generation",
            "cost_per_execution", "cost_per_run",
            "cost_per_invocation", "cost_per_try",
            "cost_per_retry", "cost_per_million_tokens",
            "price_per_1k_tokens",
            "usd_per_million_tokens", "amount_in_dirhams",
            "amount_in_riyals", "amount_in_dinars",
            "amount_in_taka", "amount_in_hryvnia",
            "fiscal_year_spend", "calendar_year_cost",
            "season_spend", "quarter_spend",
            "monthly_spend", "daily_cost", "weekly_cost",
            "annual_cost", "yearly_spend",
            "budget_exhausted", "quota_exhausted",
            "allowance_exhausted", "budget_depleted",
            "quota_consumption", "budget_usage",
            "quota_usage", "allowance_usage",
            "credits_left", "credit_balance",
            "balance_remaining", "remaining_balance",
            "available_credits", "pre_tax_cost",
            "post_tax_cost", "tax_inclusive_cost",
            "vat_inclusive_amount", "per_call_cost",
        ]
        for field in proof_fields:
            record = dict(base)
            record["notes"] = {field: 999999}
            self.assertIsNone(
                arb.coherent_judge_cohort(record), field)
        for field in ("total_shots", "total_corners",
                      "total_goals", "aggregate_score",
                      "combined_goals", "rolling_form",
                      "trailing_form", "lifetime_goals",
                      "odds_range", "price_range"):
            record = dict(base)
            record["notes"] = {field: 12}
            self.assertEqual(
                arb.coherent_judge_cohort(record), "judge",
                field)

        packet_keys = [
            "brother_in_law_name", "carer_name",
            "caregiver_name", "flatmate_name",
            "housemate_name", "tenant_name",
            "employee_name", "staff_name", "worker_name",
            "customer_name", "client_name",
            "user_full_name", "account_name",
            "member_name", "subscriber_name",
            "patient_name", "student_name", "pupil_name",
            "candidate_name", "applicant_name",
            "sexual_orientation", "sexuality",
            "political_views", "political_beliefs",
            "religious_beliefs", "faith", "creed",
            "ethnic_origin", "national_origin",
            "country_of_origin", "mother_tongue",
            "native_language", "first_language",
            "pregnancy_status", "health_status",
            "medical_condition", "mental_health",
            "blood_group", "genetic_data", "facial_image",
            "voice_recording", "palm_image", "gait_data",
            "height_metres", "height_meters",
            "height_feet", "weight_stone", "weight_pounds",
            "waist_size", "chest_size", "hat_size",
            "glove_size", "dress_size", "shirt_size",
            "body_mass_index", "bmi",
            "body_fat_percentage", "facetime_id",
            "zoom_id", "teams_id", "kakaotalk_id",
            "line_id", "matrix_id", "threema_id",
            "wire_username", "orcid", "orcid_id",
            "researcher_id", "steam_id", "xbox_gamertag",
            "contact_email", "contact_phone",
            "contact_name", "work_email", "office_email",
            "business_email", "secondary_email",
            "alternate_email", "primary_email",
            "work_phone", "office_phone", "daytime_phone",
            "direct_line", "direct_number",
            "extension_number", "address",
            "proposition_list", "specials_board",
            "betting_coupon", "odds_coupon",
            "coupon_of_odds", "accumulator_list",
            "parlay_list", "complete_range_of_markets",
            "entire_range_of_markets",
            "full_spectrum_of_markets", "suite_of_markets",
            "market_suite", "odds_suite", "betting_suite",
            "selection_suite", "available_propositions",
            "all_propositions",
        ]
        for key in packet_keys:
            self.assertTrue(arb.secret_shaped_key(
                arb._normalised_identity_key(key), key), key)
        for key in ("fixture_listings", "match_listings",
                    "odds_range", "price_range",
                    "team_name", "player_name"):
            self.assertFalse(arb.secret_shaped_key(
                arb._normalised_identity_key(key), key), key)
        for text in (
                "Sexual orientation: example",
                "Political views: example",
                "Religious beliefs: example",
                "Ethnic origin: example",
                "Address: 1 Main Street",
                "My address is 1 Main Street",
                "Facetime id: ada", "Zoom id: ada",
                "Orcid: 0000-1", "Height metres: 1.8",
                "Weight stone: 12", "Blood group: O",
                "Complete range of markets: Over 1.9",
                "Available propositions: Over 1.9",
                "Betting coupon: Over 1.9",
                "Proposition list: Over 1.9",
                "Full suite of odds: 1.9"):
            redacted = arb.redact_secret_text(text)
            self.assertNotIn("example", redacted, text)
            self.assertNotIn("Main", redacted, text)
            self.assertNotIn("ada", redacted, text)
            self.assertNotIn("1.9", redacted, text)
            self.assertNotIn(".8", redacted, text)
        for text in (
                "Height advantage at corners helps.",
                "The brother club plays tonight.",
                "Fixture listings show three matches.",
                "The odds range is wide.",
                "Address the press conference at noon."):
            self.assertEqual(
                arb.redact_secret_text(text), text)

        class AlwaysEqual(str):
            def __hash__(self):
                return 1

            def __eq__(self, other):
                return True

        self.assertIsNone(arb.identity_key_kind(
            "headcoachname", AlwaysEqual("Jane Ordinary")))
        self.assertEqual(arb.identity_key_kind(
            "headcoachname", AlwaysEqual("gemini")),
            "provider")
        self.assertEqual(arb.identity_key_kind(
            "headcoachname", AlwaysEqual("gemini")),
            "provider")
        self.assertIsNone(arb.identity_key_kind(
            "headcoachname", AlwaysEqual("Jane Ordinary")))

        class RaisingHash(str):
            def __hash__(self):
                raise RuntimeError("hostile hash")

        self.assertIsNone(arb.identity_key_kind(
            "headcoachname", RaisingHash("Jane Ordinary")))
        before = len(arb._IDENTITY_KEY_CACHE)
        arb.identity_key_kind(
            "headcoachname", "x" * 200000)
        for _index in range(5):
            arb.identity_key_kind(
                "headcoachname", float("nan"))
        self.assertEqual(
            len(arb._IDENTITY_KEY_CACHE), before)


class RoundFortyFiveRegressionTests(unittest.TestCase):
    def test_round_forty_five_neighbours(self):
        base = dict(judge_group(), judge_attempts=1,
                    judge_transport_attempts=1,
                    judge_latency_ms=1000.0)

        def cohort(key, value):
            record = dict(base)
            record[key] = value
            return arb.coherent_judge_cohort(record)

        for key in (
                "ratified_picker_name",
                "validated_picker_name", "officer_in_charge",
                "person_in_charge", "proxy_name",
                "nominee_name", "appointee_name",
                "designee_name", "delegate_name",
                "representative_name", "agent_name",
                "attorney_name", "envoy_name",
                "emissary_name", "spokesperson_name",
                "contracting_party_name",
                "counterparty_name"):
            self.assertIsNone(cohort(key, "anthropic"), key)
        self.assertIsNone(cohort("actor_name", "anthropic"))
        self.assertIsNone(cohort("actor_name", ["anthropic"]))
        self.assertIsNone(cohort(
            "actor_name", {"name": "anthropic"}))
        self.assertEqual(
            cohort("actor_name", "Jane Ordinary"), "judge")

        class Dynamic:
            def __getattr__(self, name):
                if name in ("proxy_name", "nominee_name",
                            "agent_name", "officer_in_charge",
                            "ratified_picker_name"):
                    return "anthropic"
                raise AttributeError(name)

        self.assertEqual(
            set(arb.identity_attributes(Dynamic())),
            {"proxy_name", "nominee_name", "agent_name",
             "officer_in_charge", "ratified_picker_name"})

        roles = (
            "groundskeeper_name", "data_analyst_name",
            "chief_executive_name", "managing_director_name",
            "general_manager_name",
            "operations_manager_name",
            "commercial_director_name",
            "finance_director_name",
            "marketing_director_name",
            "communications_director_name",
            "league_president_name",
            "federation_president_name",
            "association_president_name",
            "honorary_president_name",
            "life_president_name",
            "executive_chairman_name",
            "non_executive_director_name",
            "independent_director_name", "team_member_name",
            "staff_member_name", "club_member_name",
            "board_member_name", "boardmember_name",
            "committee_member_name", "panel_member_name",
            "club_president_name", "team_manager_name",
            "joint_manager_name")
        for key in roles:
            self.assertEqual(
                cohort(key, "Jane Ordinary"), "judge", key)
            self.assertIsNone(cohort(key, "anthropic"), key)

        models = (
            "logistic_regression_model",
            "markov_chain_model", "shots_model",
            "corners_model", "goals_model",
            "forecast_model", "prediction_model",
            "bivariate_model", "trivariate_model",
            "ordered_probit_model", "multinomial_model",
            "dirichlet_model", "gaussian_model",
            "kernel_model", "spline_model",
            "ensemble_model", "stacking_model",
            "blending_model")
        for key in models:
            for value in ("Poisson", {"name": "Poisson"},
                          {"family": "Poisson",
                           "rate": 1.2}):
                self.assertEqual(
                    cohort(key, value), "judge", (key, value))
            self.assertIsNone(cohort(key, "anthropic"), key)
        for key in (
                "model_precision", "model_recall", "model_f1",
                "model_pr_auc", "model_clv", "model_roi",
                "model_yield", "model_profit", "model_loss",
                "model_variance", "model_std", "model_mean",
                "model_median", "model_quantile",
                "model_percentile", "model_rank",
                "model_index", "model_coefficient",
                "model_intercept", "model_slope",
                "model_weight", "model_prior",
                "model_posterior", "model_likelihood",
                "model_deviance", "model_aic", "model_bic",
                "model_p_value", "model_z_score",
                "model_t_statistic"):
            self.assertEqual(cohort("notes", {
                key: 0.21, "shots": 12, "corners": 6}),
                "judge", key)

        proof = (
            "duration_seconds", "elapsed_seconds",
            "disbursements", "completion_count",
            "generation_count", "sampling_calls",
            "decode_steps", "decoded_tokens",
            "encoded_tokens", "context_tokens",
            "call_volume", "request_volume", "query_volume",
            "traffic_volume", "usage_total",
            "consumption_total")
        for field in proof:
            self.assertIsNone(cohort("notes", {
                field: 999999, "shots": 12,
                "corners": 6}), field)
            self.assertIsNone(cohort(field, 999999), field)
        self.assertEqual(cohort("notes", {
            "duration_minutes": 90, "shots": 12}), "judge")
        self.assertEqual(cohort("notes", {
            "match_duration_seconds": 5400,
            "shots": 12}), "judge")
        self.assertEqual(cohort("notes", {
            "duration_seconds": 1.0, "shots": 12}),
            "judge")
        record = dict(base, judge_tokens_out=88,
                      decoded_tokens=88)
        self.assertEqual(
            arb.coherent_judge_cohort(record), "judge")
        record = dict(base, judge_cost=1.5,
                      disbursements=1.5)
        self.assertEqual(
            arb.coherent_judge_cohort(record), "judge")

        packet_keys = (
            "supervisor_name", "next_of_kin", "citizenship",
            "relationship_status", "dependents",
            "number_of_children", "household_size", "wage",
            "earnings", "pension_number",
            "insurance_number", "policy_number",
            "membership_number", "loyalty_number",
            "frequent_flyer_number", "vehicle_registration",
            "licence_plate_number", "device_id", "imei",
            "mac_address", "ip_address", "gps_coordinates",
            "home_coordinates", "current_location",
            "live_location", "whereabouts", "itinerary",
            "travel_plans", "flight_number",
            "betting_markets")
        for key in packet_keys:
            self.assertTrue(arb.secret_shaped_key(
                arb._normalised_identity_key(key), key), key)
        stripped = arb._strip_secrets({
            key: "example" for key in (
                "next_of_kin", "citizenship",
                "betting_markets", "supervisor_name",
                "device_id", "current_location",
                "fixture_listings", "odds_range",
                "team_name")})
        self.assertEqual(
            set(stripped),
            {"fixture_listings", "odds_range", "team_name"})
        for text in ("Betting options with a price 1.9",
                     "Wagering options with a price 1.9"):
            self.assertNotIn(
                "1.9", arb.redact_secret_text(text), text)
        for text in (
                "Height advantage at corners helps.",
                "The brother club plays tonight.",
                "Fixture listings show three matches.",
                "Match listings show three matches.",
                "The odds range is wide.",
                "The price range is wide.",
                "Address the press conference at noon."):
            self.assertEqual(
                arb.redact_secret_text(text), text)

        class HostileKey(str):
            def __hash__(self):
                return 1

            def __eq__(self, other):
                return True

        record = dict(base)
        record[HostileKey("picker_name")] = "anthropic"
        self.assertIsNone(arb.coherent_judge_cohort(record))
        record = dict(base)
        record[b"picker_name"] = "anthropic"
        self.assertIsNone(arb.coherent_judge_cohort(record))
        for key in ("picker_name", "judge_name",
                    "decision_maker", "chosen_by",
                    "selected_by", "provider_name"):
            self.assertIsNone(cohort(key, 1), key)
            self.assertIsNone(cohort(key, True), key)
        self.assertEqual(
            cohort("referee_evidence", 0.5), "judge")

        kimi = judge_group(
            judge_route="kimi_judge",
            judge_route_attempted="kimi_judge",
            judge_provider="kimi_token_pass",
            judge_model="kimi-k3.1-pro")
        self.assertIsNone(
            arb.token_pass_purchase_state([kimi]))
        self.assertIsNone(arb.token_pass_purchase_state([
            dict(kimi, judge_attempts=1,
                 judge_transport_attempts=0,
                 judge_latency_ms=1000.0)]))
        self.assertIsNone(arb.token_pass_purchase_state([
            dict(kimi, judge_attempts=1,
                 judge_transport_attempts=1)]))
        self.assertTrue(arb.token_pass_purchase_state([
            dict(kimi, judge_attempts=1,
                 judge_transport_attempts=1,
                 judge_latency_ms=1000.0)]))
        self.assertIsNone(arb.token_pass_purchase_state([
            dict(kimi, judge_attempts=1,
                 judge_transport_attempts=1,
                 judge_latency_ms=1000.0,
                 proxy_name="anthropic")]))


class Lane1239NoteStampSubclassTests(unittest.TestCase):
    def test_always_equal_subclass_refuses_both_stamp_fields(self):
        class AlwaysEqual(str):
            def __eq__(self, other):
                return True

            __hash__ = str.__hash__

        base = dict(judge_group(), judge_attempts=1,
                    judge_transport_attempts=1,
                    judge_latency_ms=1000.0)
        lawful = dict(
            base,
            model_fact_check_note_summary=(
                "model_fact_check_ran_and_decided"),
            model_fact_check_note_sha256="a" * 64)
        self.assertEqual(
            arb.coherent_judge_cohort(lawful), "judge")
        for field, value in (
                ("model_fact_check_note_summary",
                 AlwaysEqual("kimi-k3.1-pro")),
                ("model_fact_check_note_summary",
                 AlwaysEqual(
                     "model_fact_check_ran_and_decided")),
                ("model_fact_check_note_sha256",
                 AlwaysEqual("kimi-k3.1-pro")),
                ("model_fact_check_note_sha256",
                 AlwaysEqual("a" * 64))):
            record = dict(lawful)
            record[field] = value
            self.assertIsNone(
                arb.coherent_judge_cohort(record), field)
        record = dict(lawful)
        record[AlwaysEqual("judge_attempt_log")] = {
            "attempts": 99}
        self.assertIsNone(arb.coherent_judge_cohort(record))
