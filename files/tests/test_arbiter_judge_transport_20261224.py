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
            time.sleep(0.05)
            with lock:
                active[0] -= 1
            output = verdict()
            output["_meta"] = {"model": "test", "provider": "fake",
                               "latency_ms": 50}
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
        import merge_early
        import nightly_settlement
        import regenerate_board
        environ = {
            "GOAT_JUDGE_ROUTE": "gemini_testing",
            "GOAT_JUDGE_GEMINI_CONNECTOR": "registered-name",
            "GOAT_JUDGE_GEMINI_THINKING_LEVEL": "LOW",
            "GOAT_JUDGE_TIMEOUT_S": "75",
        }
        for helper in (merge_early._judge_cli_args_from_env,
                       regenerate_board._judge_cli_args_from_env):
            args = helper(environ)
            self.assertIn(
                "--judge-gemini-connector=registered-name", args)
            self.assertIn(
                "--judge-gemini-thinking-level=LOW", args)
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
            "model_fact_check_ran": True,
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
        sequences = [
            ([verdict("abstain"), invalid],
             "judge_verdict_unusable"),
            ([invalid, verdict("abstain")],
             "judge_verdict_unusable"),
            ([verdict("abstain"), verdict("abstain")],
             "abstain_twice"),
            ([invalid, invalid], "invalid_twice")]
        for replies, expected in sequences:
            queue = list(replies)

            def checker(packet, feedback=None, route=None,
                        queue=queue):
                return dict(queue.pop(0))

            result = arb.run_factcheck(packet, checker)
            self.assertEqual(result["status"], expected)
            self.assertEqual(result["log"]["failure_kind"], expected)
            self.assertEqual(result["log"]["attempts"], 2)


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
            judge_model="kimi-k3.1-pro",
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
            judge_model="kimi-k3.1-pro",
            intended_judge_model="Kimi K3.1 Pro",
            judge_triggers=["agreement_audit_sample"],
            agreement_audit_due=True, agreement=True,
            strong_agreement=True, margin=0.0, path="factcheck",
            reason="Audit sample.", slip_eligible=True,
            gate_failures=[])
        def stamp_for(record):
            result = {"fixtures": [{
                "event_id": "sr:1",
                "final_pick": {
                    "chosen_engine": "goat", "market": "1X2",
                    "specifier": "", "outcome": "Home",
                    "odds": 1.9, "agreement": True},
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
            judge_model="kimi-k3.1-pro")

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
            judge_model="kimi-k3.1-pro")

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
            judge_model="kimi-k3.1-pro")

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
            judge_model="kimi-k3.1-pro")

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
