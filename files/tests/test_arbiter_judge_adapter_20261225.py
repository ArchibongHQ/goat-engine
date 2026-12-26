"""Agnostic judge adapter routes: Muse, Vercel gateway, no model.

Lane 214, 25 December 2026. Every transport here runs behind a fake
opener. No credential, purchase or network call happens in tests.
Unconfigured routes must fail with an exact named kind so the
Arbiter deterministic fallback is recorded as degraded, never as
judge approval.
"""
import io
import json
import os
import sys
import unittest
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
import arbiter_judge as judge


VERDICT = {
    "verdict": "A_stands",
    "killed_premises": [],
    "unsupported_claims": [],
    "checker_confidence": 0.8,
    "reason": "Candidate A premises cite packet evidence.",
}


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
        return False


def _opener(payload, seen):
    def open_request(request, timeout=None):
        seen.append(request)
        return _Response(json.dumps(payload).encode("utf-8"))
    return open_request


def _failing_opener(status):
    def open_request(request, timeout=None):
        raise urllib.error.HTTPError(
            request.full_url, status, "error", hdrs=None, fp=None)
    return open_request


def _packet():
    return {
        "candidates": {
            "A": {"leg": {"market": "Draw No Bet", "outcome": "Home"}},
            "B": {"leg": {"market": "Draw No Bet", "outcome": "Away"}},
        },
        "evidence_ids": ["ev-1"],
        "triggers": ["disagreement"],
    }


class AdapterRegistryTests(unittest.TestCase):
    def test_registry_names_every_route_and_state(self):
        registry = judge.ADAPTER_REGISTRY
        for route in ("gemini_testing", "kimi_token_pass",
                      "claude_connector", "vercel_gateway",
                      "deterministic", "no_model"):
            self.assertIn(route, registry)
            self.assertIn("state", registry[route])
            self.assertIn("authority", registry[route])
        self.assertEqual(
            registry["kimi_token_pass"]["state"], "not_purchased")
        self.assertEqual(
            registry["vercel_gateway"]["state"],
            "not_purchased_or_not_configured")
        self.assertEqual(registry["no_model"]["state"], "disabled")

    def test_no_model_route_is_named_disabled(self):
        checker = judge.default_judge_checker(
            environ={"GOAT_JUDGE_ROUTE": "no_model"})
        with self.assertRaises(judge.JudgeUnavailable) as caught:
            checker(_packet())
        self.assertEqual(caught.exception.kind, "judge_route_disabled")
        self.assertEqual(caught.exception.transport_attempts, 0)

    def test_claude_unconfigured_is_exact_kind(self):
        checker = judge.default_judge_checker(
            environ={"GOAT_JUDGE_ROUTE": "claude_connector"})
        self.assertEqual(checker.judge_route, "claude_connector")
        with self.assertRaises(judge.JudgeUnavailable) as caught:
            checker(_packet())
        self.assertEqual(
            caught.exception.kind, "credential_route_not_configured")

    def test_gateway_unconfigured_is_exact_kind(self):
        checker = judge.default_judge_checker(
            environ={"GOAT_JUDGE_ROUTE": "vercel_gateway"})
        self.assertEqual(checker.judge_route, "vercel_gateway")
        with self.assertRaises(judge.JudgeUnavailable) as caught:
            checker(_packet())
        self.assertEqual(
            caught.exception.kind, "credential_route_not_configured")

    def test_gateway_deepseek_model_is_misconfigured(self):
        checker = judge.default_judge_checker(environ={
            "GOAT_JUDGE_ROUTE": "vercel_gateway",
            "GOAT_JUDGE_GATEWAY_CONNECTOR": "gateway-connector",
            "GOAT_JUDGE_GATEWAY_MODEL": "deepseek/deepseek-chat",
        })
        with self.assertRaises(judge.JudgeUnavailable) as caught:
            checker(_packet())
        self.assertEqual(
            caught.exception.kind, "judge_route_misconfigured")

    def test_claude_wrong_family_model_is_misconfigured(self):
        checker = judge.default_judge_checker(environ={
            "GOAT_JUDGE_ROUTE": "claude_connector",
            "GOAT_JUDGE_CLAUDE_CONNECTOR": "claude-connector",
            "GOAT_JUDGE_CLAUDE_MODEL": "gemini-3.5-flash",
        })
        with self.assertRaises(judge.JudgeUnavailable) as caught:
            checker(_packet())
        self.assertEqual(
            caught.exception.kind, "judge_route_misconfigured")


class ClaudeTransportTests(unittest.TestCase):
    def _transport(self, opener, applied):
        return judge.ClaudeConnectorTransport(
            model="claude-sonnet-4-5",
            credential_applier=lambda request: applied.append(
                request.full_url),
            opener=opener)

    def test_claude_success_parses_verdict_and_usage(self):
        seen, applied = [], []
        payload = {
            "model": "claude-sonnet-4-5",
            "stop_reason": "end_turn",
            "content": [{"type": "text",
                         "text": json.dumps(VERDICT)}],
            "usage": {"input_tokens": 120, "output_tokens": 40},
        }
        reply = self._transport(_opener(payload, seen), applied)(
            {"schema": judge.REQUEST_SCHEMA})
        self.assertEqual(reply["provider"], "claude_connector")
        self.assertEqual(reply["route"], "claude_connector")
        self.assertEqual(reply["model"], "claude-sonnet-4-5")
        self.assertEqual(reply["usage"]["tokens_in"], 120)
        self.assertEqual(reply["usage"]["tokens_out"], 40)
        self.assertTrue(seen[0].full_url.startswith(
            "https://api.anthropic.com/"))
        self.assertEqual(applied, [seen[0].full_url])
        body = json.loads(seen[0].data.decode("utf-8"))
        self.assertEqual(body["model"], "claude-sonnet-4-5")
        self.assertEqual(body["temperature"], 0)

    def test_claude_rate_limit_and_auth_kinds(self):
        for status, kind, retryable in (
                (429, "rate_limited", True),
                (401, "authentication_failed", False),
                (404, "model_not_found", False),
                (503, "provider_unavailable", True)):
            transport = self._transport(_failing_opener(status), [])
            with self.assertRaises(judge.JudgeUnavailable) as caught:
                transport({"schema": judge.REQUEST_SCHEMA})
            self.assertEqual(caught.exception.kind, kind)
            self.assertEqual(caught.exception.retryable, retryable)

    def test_claude_without_applier_never_calls_network(self):
        transport = judge.ClaudeConnectorTransport(
            model="claude-sonnet-4-5", credential_applier=None,
            opener=_failing_opener(500))
        with self.assertRaises(judge.JudgeUnavailable) as caught:
            transport({"schema": judge.REQUEST_SCHEMA})
        self.assertEqual(
            caught.exception.kind, "credential_route_not_configured")

    def test_claude_checker_records_provider_route_model(self):
        seen, applied = [], []
        payload = {
            "model": "claude-sonnet-4-5",
            "stop_reason": "end_turn",
            "content": [{"type": "text",
                         "text": json.dumps(VERDICT)}],
            "usage": {"input_tokens": 10, "output_tokens": 5},
        }
        checker = judge.make_judge_checker(
            sender=self._transport(_opener(payload, seen), applied),
            provider="claude_connector", route_name="claude_connector",
            intended_model="claude-sonnet-4-5")
        output = checker(_packet())
        self.assertEqual(output["verdict"], "A_stands")
        self.assertEqual(output["_meta"]["provider"],
                         "claude_connector")
        self.assertEqual(output["_meta"]["route"], "claude_connector")
        self.assertEqual(output["_meta"]["model"],
                         "claude-sonnet-4-5")


class VercelGatewayTransportTests(unittest.TestCase):
    def _transport(self, opener):
        return judge.VercelGatewayTransport(
            model="moonshotai/kimi-k2-thinking",
            credential_applier=lambda request: None,
            opener=opener)

    def test_gateway_success_parses_openai_shape(self):
        seen = []
        payload = {
            "model": "moonshotai/kimi-k2-thinking",
            "choices": [{
                "finish_reason": "stop",
                "message": {"content": json.dumps(VERDICT)},
            }],
            "usage": {"prompt_tokens": 90, "completion_tokens": 30},
        }
        reply = self._transport(_opener(payload, seen))(
            {"schema": judge.REQUEST_SCHEMA})
        self.assertEqual(reply["provider"], "vercel_gateway")
        self.assertEqual(reply["usage"]["tokens_in"], 90)
        self.assertTrue(seen[0].full_url.startswith(
            "https://ai-gateway.vercel.sh/"))
        body = json.loads(seen[0].data.decode("utf-8"))
        self.assertEqual(body["model"],
                         "moonshotai/kimi-k2-thinking")

    def test_gateway_model_mismatch_is_malformed(self):
        payload = {
            "model": "openai/gpt-5",
            "choices": [{
                "finish_reason": "stop",
                "message": {"content": json.dumps(VERDICT)},
            }],
            "usage": {},
        }
        with self.assertRaises(judge.JudgeUnavailable) as caught:
            self._transport(_opener(payload, []))(
                {"schema": judge.REQUEST_SCHEMA})
        self.assertEqual(caught.exception.kind, "malformed_response")

    def test_gateway_checker_records_exact_model(self):
        seen = []
        payload = {
            "model": "moonshotai/kimi-k2-thinking",
            "choices": [{
                "finish_reason": "stop",
                "message": {"content": json.dumps(VERDICT)},
            }],
            "usage": {"prompt_tokens": 9, "completion_tokens": 3},
        }
        checker = judge.make_judge_checker(
            sender=self._transport(_opener(payload, seen)),
            provider="vercel_gateway", route_name="vercel_gateway",
            intended_model="moonshotai/kimi-k2-thinking")
        output = checker(_packet())
        self.assertEqual(output["verdict"], "A_stands")
        self.assertEqual(output["_meta"]["provider"], "vercel_gateway")
        self.assertEqual(output["_meta"]["model"],
                         "moonshotai/kimi-k2-thinking")



import arbiter_core as arb

NOW = 1_000_000
LEG_A = {"market": "Over/Under", "specifier": "total=2.5",
         "outcome": "Over"}
LEG_B = {"market": "1X2", "specifier": "", "outcome": "Home"}


def _bucket():
    return {"event_id": "sr:1", "home": "Home FC", "away": "Away FC",
            "kickoff_ts": NOW + 7200, "bucket_hash": "hash1",
            "legs": [LEG_A, LEG_B], "evidence_ids": ["ev1", "ev2"]}


def _card(engine="goat", leg=None):
    leg = leg or LEG_A
    return {"engine": engine, "engine_version": "1",
            "event_id": "sr:1", "home": "Home FC", "away": "Away FC",
            "kickoff_ts": NOW + 7200, "bucket_hash": "hash1",
            "verdict": "pick", "leg": leg, "odds": 1.9,
            "odds_age_s": 60, "raw_probability": 0.62,
            "interim_probability": 0.60, "fair_probability": 0.58,
            "story_code": "goals", "story_alignment": 0.9,
            "coherence": 0.9, "honesty_prior": 0.9,
            "pick_stable": True,
            "coverage": {"form": "fresh", "venue": "fresh",
                         "lineups": "proxy"},
            "evidence_ids": ["ev1"],
            "audit": {"status": "SUPPORTED", "leg": leg,
                      "ts": NOW - 60}}


def _split():
    other = _card("oracle", leg=LEG_B)
    other["story_code"] = "home_win"
    other["audit"] = {"status": "SUPPORTED", "leg": LEG_B, "ts": NOW}
    return _card(), other


def _arbitrate(checker):
    a, b = _split()
    return arb.arbitrate(
        _bucket(), a, b, NOW, NOW, checker,
        config=dict(arb.DEFAULT_CONFIG, agreement_audit_rate=0.0),
        seed="adapter")


class ProducerWiringTests(unittest.TestCase):
    """Adapter verdicts must survive the real Arbiter producer."""

    def test_claude_verdict_decides_through_producer(self):
        payload = {
            "model": "claude-sonnet-4-5", "stop_reason": "end_turn",
            "content": [{"type": "text",
                         "text": json.dumps(VERDICT)}],
            "usage": {"input_tokens": 10, "output_tokens": 5},
        }
        seen = []
        transport = judge.ClaudeConnectorTransport(
            model="claude-sonnet-4-5",
            credential_applier=lambda request: None,
            opener=_opener(payload, seen))
        checker = judge.make_judge_checker(
            sender=transport, provider="claude_connector",
            route_name="claude_connector",
            intended_model="claude-sonnet-4-5")
        record = _arbitrate(checker)
        self.assertEqual(record["decision_cohort"], "judge")
        self.assertEqual(record["judge_provider"], "claude_connector")
        self.assertEqual(record["judge_model"], "claude-sonnet-4-5")
        self.assertFalse(record["judge_degraded"])
        self.assertEqual(
            seen[0].get_header("Anthropic-version"), "2023-06-01")
        census = arb.judge_census([record])
        self.assertEqual(census["judge_decided"], 1)
        self.assertEqual(census["fallback_degraded"], 0)

    def test_gateway_verdict_decides_through_producer(self):
        payload = {
            "model": "moonshotai/kimi-k2-thinking",
            "choices": [{"finish_reason": "stop",
                         "message": {"content": json.dumps(VERDICT)}}],
            "usage": {"prompt_tokens": 9, "completion_tokens": 3},
        }
        transport = judge.VercelGatewayTransport(
            model="moonshotai/kimi-k2-thinking",
            credential_applier=lambda request: None,
            opener=_opener(payload, []))
        checker = judge.make_judge_checker(
            sender=transport, provider="vercel_gateway",
            route_name="vercel_gateway",
            intended_model="moonshotai/kimi-k2-thinking")
        record = _arbitrate(checker)
        self.assertEqual(record["decision_cohort"], "judge")
        self.assertEqual(record["judge_provider"], "vercel_gateway")
        self.assertEqual(record["judge_model"],
                         "moonshotai/kimi-k2-thinking")
        census = arb.judge_census([record])
        self.assertEqual(census["judge_decided"], 1)

    def test_unconfigured_adapter_kind_survives_producer(self):
        for route in ("claude_connector", "vercel_gateway"):
            checker = judge.default_judge_checker(
                environ={"GOAT_JUDGE_ROUTE": route})
            record = _arbitrate(checker)
            self.assertEqual(
                record["decision_cohort"],
                "deterministic_fallback_degraded", route)
            self.assertEqual(
                record["judge_error_kind"],
                "credential_route_not_configured", route)
            self.assertEqual(record["judge_provider"], route)
            self.assertEqual(record["judge_route_attempted"], route)
            self.assertTrue(record["judge_degraded"])
            self.assertEqual(
                arb.coherent_judge_cohort(record),
                "deterministic_fallback_degraded", route)
        record = _arbitrate(judge.default_judge_checker(
            environ={"GOAT_JUDGE_ROUTE": "no_model"}))
        self.assertEqual(
            arb.coherent_judge_cohort(record),
            "deterministic_fallback_degraded")
        self.assertEqual(record["judge_error_kind"],
                         "judge_route_disabled")

    def test_claude_refusal_is_prompt_blocked(self):
        payload = {
            "model": "claude-sonnet-4-5", "stop_reason": "refusal",
            "content": [], "usage": {},
        }
        transport = judge.ClaudeConnectorTransport(
            model="claude-sonnet-4-5",
            credential_applier=lambda request: None,
            opener=_opener(payload, []))
        with self.assertRaises(judge.JudgeUnavailable) as caught:
            transport({"schema": judge.REQUEST_SCHEMA})
        self.assertEqual(caught.exception.kind, "prompt_blocked")


class GatewaySlashModelTests(unittest.TestCase):
    def test_family_vendor_slash_models_are_safe(self):
        for model in ("anthropic/claude-sonnet-4-5",
                      "kimi/kimi-k2-thinking",
                      "google/gemini-3.5-flash",
                      "moonshotai/kimi-k2-thinking"):
            self.assertEqual(arb._safe_judge_model(model), model)
        for model in ("deepseek/deepseek-chat",
                      "moonshotai/deepseek-v4",
                      "anthropic/../claude-sonnet-4-5",
                      "anthropic/claude sonnet"):
            self.assertIsNone(arb._safe_judge_model(model))

    def test_gateway_family_vendor_model_decides(self):
        payload = {
            "model": "anthropic/claude-sonnet-4-5",
            "choices": [{"finish_reason": "stop",
                         "message": {"content": json.dumps(VERDICT)}}],
            "usage": {"prompt_tokens": 9, "completion_tokens": 3},
        }
        transport = judge.VercelGatewayTransport(
            model="anthropic/claude-sonnet-4-5",
            credential_applier=lambda request: None,
            opener=_opener(payload, []))
        checker = judge.make_judge_checker(
            sender=transport, provider="vercel_gateway",
            route_name="vercel_gateway",
            intended_model="anthropic/claude-sonnet-4-5")
        record = _arbitrate(checker)
        self.assertEqual(record["decision_cohort"], "judge")
        self.assertEqual(record["judge_model"],
                         "anthropic/claude-sonnet-4-5")
        self.assertEqual(
            arb.coherent_judge_cohort(record), "judge")


class CauseMapperAndWordingTests(unittest.TestCase):
    def test_wrong_family_kind_maps_coherent_under_adapters(self):
        for route in ("claude_connector", "vercel_gateway"):
            def checker(packet, feedback=None, route=None):
                raise judge.JudgeUnavailable("token_pass_not_purchased")
            checker.judge_route = route
            checker.judge_provider = route
            checker.intended_judge_model = (
                "claude-sonnet-4-5" if route == "claude_connector"
                else "moonshotai/kimi-k2-thinking")
            record = _arbitrate(checker)
            self.assertEqual(
                arb.coherent_judge_cohort(record),
                "deterministic_fallback_degraded", route)
            self.assertEqual(record["judge_error_kind"],
                             "unavailable", route)

    def test_reader_note_names_adapter_not_gemini(self):
        checker = judge.default_judge_checker(
            environ={"GOAT_JUDGE_ROUTE": "claude_connector"})
        record = _arbitrate(checker)
        note = record["model_fact_check_note"]
        self.assertIn("Claude connector credential route", note)
        self.assertNotIn("Gemini", note)


class DarkRouteReaderNamingTests(unittest.TestCase):
    """Lane 308: enabled dark routes must be named, not unknown.

    Naming only. Neither route is enabled by these tests or by
    the reader allowlists; connection stays Peter-held.
    """

    def _record(self, route):
        if route == "claude_connector":
            payload = {
                "model": "claude-sonnet-4-5",
                "stop_reason": "end_turn",
                "content": [{"type": "text",
                             "text": json.dumps(VERDICT)}],
                "usage": {"input_tokens": 10, "output_tokens": 5},
            }
            transport = judge.ClaudeConnectorTransport(
                model="claude-sonnet-4-5",
                credential_applier=lambda request: None,
                opener=_opener(payload, []))
            model = "claude-sonnet-4-5"
        else:
            payload = {
                "model": "moonshotai/kimi-k2-thinking",
                "choices": [{"finish_reason": "stop",
                             "message": {
                                 "content": json.dumps(VERDICT)}}],
                "usage": {"prompt_tokens": 9,
                          "completion_tokens": 3},
            }
            transport = judge.VercelGatewayTransport(
                model="moonshotai/kimi-k2-thinking",
                credential_applier=lambda request: None,
                opener=_opener(payload, []))
            model = "moonshotai/kimi-k2-thinking"
        checker = judge.make_judge_checker(
            sender=transport, provider=route, route_name=route,
            intended_model=model)
        return _arbitrate(checker), model

    def test_dark_routes_named_in_report_disclosure(self):
        import build_report
        for route in ("claude_connector", "vercel_gateway"):
            record, model = self._record(route)
            self.assertEqual(
                arb.coherent_judge_cohort(record), "judge", route)
            line = build_report.arbiter_disclosure_line(
                [{"arbiter": record}], [])
            self.assertIn(route + " 1", line, route)
            self.assertIn(route + "/" + model + " 1", line, route)
            self.assertNotIn("unknown_route", line, route)
            self.assertNotIn("provider not named", line, route)

    def test_reader_allowlists_single_source_in_core(self):
        for route in ("claude_connector", "vercel_gateway"):
            self.assertIn(route, arb.JUDGE_READER_ROUTES)
            self.assertIn(route, arb.JUDGE_READER_PROVIDERS)
        self.assertNotIn("unknown_route", arb.JUDGE_READER_ROUTES)
        self.assertNotIn(
            "unknown_provider", arb.JUDGE_READER_PROVIDERS)


class DynamicIdentityCacheTests(unittest.TestCase):
    """Lane 308: dynamic identity probing cached per checker."""

    def test_dynamic_checker_probed_once_verdict_unchanged(self):
        class Dynamic:
            def __getattr__(self, name):
                object.__setattr__(
                    self, "_probes",
                    self.__dict__.get("_probes", 0) + 1)
                values = {
                    "judge_route": "claude_connector",
                    "judge_provider": "claude_connector",
                    "intended_judge_model": "claude-sonnet-4-5",
                }
                if name in values:
                    return values[name]
                raise AttributeError(name)

        checker = Dynamic()
        first = arb.identity_attributes(checker)
        probes_after_first = checker.__dict__["_probes"]
        self.assertGreater(probes_after_first, 100000)
        second = arb.identity_attributes(checker)
        self.assertEqual(
            checker.__dict__["_probes"], probes_after_first)
        self.assertEqual(first, second)
        self.assertEqual(
            arb.collect_declared_identity(first),
            arb.collect_declared_identity(second))
        second["judge_route"] = "tampered"
        third = arb.identity_attributes(checker)
        self.assertEqual(third["judge_route"], "claude_connector")
        self.assertEqual(
            checker.__dict__["_probes"], probes_after_first)

    def test_equal_dynamic_checkers_never_share_snapshot(self):
        class EqualDynamic:
            def __init__(self, route):
                object.__setattr__(self, "_route", route)

            def __hash__(self):
                return 1

            def __eq__(self, other):
                return True

            def __getattr__(self, name):
                if name == "judge_route":
                    return self.__dict__["_route"]
                raise AttributeError(name)

        original = arb._dynamic_identity_names
        arb._dynamic_identity_names = lambda: frozenset(
            {"judge_route"})
        try:
            first = EqualDynamic("claude_connector")
            second = EqualDynamic("vercel_gateway")
            self.assertEqual(
                arb.identity_attributes(first)["judge_route"],
                "claude_connector")
            self.assertEqual(
                arb.identity_attributes(second)["judge_route"],
                "vercel_gateway")
        finally:
            arb._dynamic_identity_names = original

    def test_plain_checker_not_cached_mutation_seen(self):
        def checker(packet, feedback=None, route=None):
            raise judge.JudgeUnavailable("unavailable")

        checker.judge_route = "claude_connector"
        self.assertEqual(
            arb.identity_attributes(checker)["judge_route"],
            "claude_connector")
        checker.judge_route = "vercel_gateway"
        self.assertEqual(
            arb.identity_attributes(checker)["judge_route"],
            "vercel_gateway")


class IntendedModelNamingTests(unittest.TestCase):
    """Lane 308 Low 3: request model is the configured route
    model. The record and stamp field of the old name means Kimi
    launch intent only, so the request field is renamed."""

    def test_request_names_configured_judge_model(self):
        request = judge.judge_request(
            _packet(),
            route={"judge_route": "claude_connector",
                   "model": "claude-sonnet-4-5"},
            provider="claude_connector",
            intended_model="claude-sonnet-4-5")
        self.assertEqual(
            request["configured_judge_model"],
            "claude-sonnet-4-5")
        self.assertNotIn("intended_judge_model", request)


if __name__ == "__main__":
    unittest.main()
