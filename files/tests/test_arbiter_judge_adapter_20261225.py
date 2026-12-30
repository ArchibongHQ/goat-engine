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


class Lane715JudgeLowFixTests(unittest.TestCase):
    """Lane 704 lows: pair order, dark fence, wording, stamp."""

    def test_producer_pair_order_matches_lane500_exact(self):
        import arbiter_producer as producer
        parser = producer._build_parser()
        dests = [action.dest for action in parser._actions
                 if action.dest.startswith("judge_")]
        self.assertEqual(dests, [
            "judge_route", "judge_gemini_connector",
            "judge_gemini_fallback_connector",
            "judge_gemini_model", "judge_gemini_thinking_level",
            "judge_claude_connector", "judge_claude_model",
            "judge_gateway_connector", "judge_gateway_model",
            "judge_timeout_seconds"])
        args = parser.parse_args([
            "--run-dir", "run", "--judge-route", "gemini_testing",
            "--judge-gemini-connector", "gemini-connector",
            "--judge-gemini-model", "gemini-3.5-flash",
            "--judge-gemini-thinking-level", "MINIMAL",
            "--judge-claude-connector", "claude-connector",
            "--judge-claude-model", "claude-sonnet-4-5",
            "--judge-gateway-connector", "gateway-connector",
            "--judge-gateway-model", "anthropic/claude-sonnet-4-5",
            "--judge-timeout-seconds", "75"])
        environ = producer._judge_environ_from_args(args, {})
        self.assertEqual(list(environ), [
            "GOAT_JUDGE_ROUTE", "GOAT_JUDGE_GEMINI_CONNECTOR",
            "GOAT_JUDGE_GEMINI_MODEL",
            "GOAT_JUDGE_GEMINI_THINKING_LEVEL",
            "GOAT_JUDGE_CLAUDE_CONNECTOR", "GOAT_JUDGE_CLAUDE_MODEL",
            "GOAT_JUDGE_GATEWAY_CONNECTOR",
            "GOAT_JUDGE_GATEWAY_MODEL", "GOAT_JUDGE_TIMEOUT_S"])

    def test_dark_routes_need_explicit_slot_flag(self):
        cases = (
            ("claude_connector", "ClaudeConnectorTransport",
             "GOAT_JUDGE_CLAUDE_CONNECTOR", "claude-connector",
             "GOAT_JUDGE_CLAUDE_MODEL", "claude-sonnet-4-5",
             "vercel_gateway"),
            ("vercel_gateway", "VercelGatewayTransport",
             "GOAT_JUDGE_GATEWAY_CONNECTOR", "gateway-connector",
             "GOAT_JUDGE_GATEWAY_MODEL",
             "anthropic/claude-sonnet-4-5", "claude_connector"))
        for (route, class_name, connector_env, connector,
             model_env, model, other) in cases:
            built = []

            class FakeTransport:
                def __init__(self, **kwargs):
                    built.append(kwargs)

                def __call__(self, request):
                    raise judge.JudgeUnavailable(
                        "credential_route_unavailable")

            original = getattr(judge, class_name)
            setattr(judge, class_name, FakeTransport)
            try:
                base = {"GOAT_JUDGE_ROUTE": route,
                        connector_env: connector, model_env: model}
                for flag in (None, other, "yes"):
                    environ = dict(base)
                    if flag is not None:
                        environ["GOAT_JUDGE_DARK_SLOT"] = flag
                    checker = judge.default_judge_checker(
                        environ=environ)
                    with self.assertRaises(
                            judge.JudgeUnavailable) as caught:
                        checker(_packet())
                    self.assertEqual(
                        caught.exception.kind,
                        "judge_route_dark_slot_required",
                        (route, flag))
                    self.assertEqual(
                        caught.exception.transport_attempts, 0)
                self.assertEqual(built, [], route)
                environ = dict(base, GOAT_JUDGE_DARK_SLOT=route)
                checker = judge.default_judge_checker(
                    environ=environ)
                with self.assertRaises(
                        judge.JudgeUnavailable) as caught:
                    checker(_packet())
                self.assertEqual(
                    caught.exception.kind,
                    "credential_route_unavailable", route)
                self.assertEqual(len(built), 1, route)
            finally:
                setattr(judge, class_name, original)
            record = _arbitrate(judge.default_judge_checker(
                environ={"GOAT_JUDGE_ROUTE": route,
                         connector_env: connector,
                         model_env: model}))
            self.assertEqual(
                record["judge_error_kind"],
                "judge_route_dark_slot_required", route)
            self.assertEqual(
                arb.coherent_judge_cohort(record),
                "deterministic_fallback_degraded", route)
            self.assertIn("stayed dark",
                          record["model_fact_check_note"])

    def test_mixed_kimi_wording_counts_only_kimi_fixtures(self):
        import build_report
        kimi = {"arbiter": {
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
        gemini = {"arbiter": {
            "decision_cohort": "judge",
            "judge_route": "gemini_testing",
            "judge_route_attempted": "gemini_testing",
            "judge_provider": "gemini_testing",
            "judge_model": "gemini-3.5-flash",
            "judge_triggers": ["disagreement"],
            "judge_model_attempted": True,
            "judge_model_response_received": True,
            "judge_model_decided": True,
            "model_fact_check_ran": True, "judge_attempts": 1,
            "judge_transport_attempts": 1,
            "judge_latency_ms": 800}}
        line = build_report.arbiter_disclosure_line(
            [kimi, gemini], {})
        self.assertIn(
            "Kimi through Token Pass Plus decided 1 of 2 "
            "judge fixtures", line)
        self.assertNotIn("decided the judge fixtures", line)

    def test_fact_check_note_stamp_hash_summary_only(self):
        import hashlib
        import arbiter_producer as producer
        marker = "raw-note-marker-must-not-copy"
        stamp = producer._fact_check_note_stamp(
            {"model_fact_check_note": marker},
            {"model_fact_check_ran": True,
             "judge_model_decided": True,
             "judge_degraded": False})
        self.assertEqual(stamp, {
            "model_fact_check_note_summary":
                "model_fact_check_ran_and_decided",
            "model_fact_check_note_sha256":
                hashlib.sha256(marker.encode()).hexdigest()})
        self.assertNotIn(marker, json.dumps(stamp))
        stamp = producer._fact_check_note_stamp(
            {"model_fact_check_note": marker},
            {"model_fact_check_ran": False,
             "judge_model_decided": False,
             "judge_degraded": True})
        self.assertEqual(
            stamp["model_fact_check_note_summary"],
            "no_model_fact_check_decided_degraded_fallback")
        self.assertNotIn(marker, json.dumps(stamp))

    def test_seed_provenance_fresh_and_frozen_missing(self):
        import hashlib
        import arbiter_producer as producer
        record = _arbitrate(None)
        provenance = record["agreement_audit_seed"]
        digest = hashlib.sha256(b"adapter").hexdigest()
        self.assertEqual(provenance["formula"],
                         "agreement-audit-seed-v1")
        self.assertEqual(provenance["sampler"],
                         "sha256_mod_10000")
        self.assertEqual(provenance["bucket"],
                         int(digest, 16) % 10000)
        self.assertEqual(provenance["source"], "explicit_seed")
        self.assertEqual(provenance["event_id"], "sr:1")
        self.assertEqual(provenance["seed_sha256"], digest)
        self.assertEqual(provenance["rate"], 0.0)
        self.assertEqual(provenance["mod"], 10000)
        self.assertIs(provenance["sampled"], False)
        self.assertIs(provenance["strong_agreement"], False)
        self.assertIs(provenance["audit_due"], False)
        self.assertEqual(provenance["denominator"],
                         "strong_agreement_fixtures")
        stamp = producer._agreement_audit_seed_stamp(record)
        self.assertNotIn("event_id", stamp)
        self.assertIs(stamp["event_bound"], True)
        self.assertEqual(stamp["seed_sha256"], digest)
        self.assertEqual(
            producer._agreement_audit_seed_stamp({}),
            {"state": "missing_frozen_record_not_backfilled"})
        missing = arb.agreement_audit_seed_provenance(
            seed=None, source="missing", event_id="sr:1",
            rate=0.10, strong_agreement=True)
        self.assertIsNone(missing["bucket"])
        self.assertIsNone(missing["seed_sha256"])
        self.assertIs(missing["sampled"], False)
        self.assertIs(missing["audit_due"], False)
        self.assertEqual(missing["missing_reason"],
                         "seed_and_bucket_hash_missing")

    def test_forged_stamp_limit_documented(self):
        import inspect
        source = inspect.getsource(arb._coherent_judge_cohort)
        self.assertIn("stamp alone is never proof", source)
        self.assertIn("census recompute", source)



class Lane747DarkFlagEnvironmentStripTests(unittest.TestCase):
    """Lane 747: a parent dark-slot flag never reaches the checker.

    Census lane739 proved the flag set nowhere searched, but
    regenerate and the producer forwarded the full parent
    environment, so inheritance alone could arm a dark route
    beside route, connector, and model settings. The strip sits
    at every forwarding construction. Arming stays possible only
    by deliberately placing the flag in the immediate checker
    environment, the explicit test harness path the fence tests
    above already use; no pipeline or producer path forwards it.
    """

    def test_producer_strips_parent_flag_every_shape(self):
        import arbiter_producer as producer
        parser = producer._build_parser()
        args = parser.parse_args([
            "--run-dir", "run", "--judge-route", "claude_connector",
            "--judge-claude-connector", "claude-connector",
            "--judge-claude-model", "claude-sonnet-4-5"])
        for parent_value in (" claude_connector ",
                             "claude_connector", "vercel_gateway"):
            environ = producer._judge_environ_from_args(args, {
                "GOAT_JUDGE_DARK_SLOT": parent_value,
                "GOAT_JUDGE_ROUTE": "gemini_testing"})
            self.assertNotIn("GOAT_JUDGE_DARK_SLOT", environ,
                             parent_value)
            self.assertEqual(environ["GOAT_JUDGE_ROUTE"],
                             "claude_connector")
            self.assertEqual(
                environ["GOAT_JUDGE_CLAUDE_CONNECTOR"],
                "claude-connector")
            self.assertEqual(environ["GOAT_JUDGE_CLAUDE_MODEL"],
                             "claude-sonnet-4-5")
            checker = judge.default_judge_checker(environ=environ)
            with self.assertRaises(
                    judge.JudgeUnavailable) as caught:
                checker(_packet())
            self.assertEqual(
                caught.exception.kind,
                "judge_route_dark_slot_required", parent_value)
            self.assertEqual(
                caught.exception.transport_attempts, 0)

    def test_producer_flag_absent_unchanged(self):
        import arbiter_producer as producer
        parser = producer._build_parser()
        args = parser.parse_args(["--run-dir", "run"])
        environ = producer._judge_environ_from_args(
            args, {"UNRELATED": "kept"})
        self.assertEqual(environ, {"UNRELATED": "kept"})

    def test_pipeline_env_deletes_flag_and_run_step_strips(self):
        import tempfile
        from unittest import mock
        import regenerate_board as rb
        env = rb.pipeline_env(
            "/tmp/run-2026-12-25",
            "/tmp/run-2026-12-25/regen_manifest.json",
            rb.parse_regen_time("2026-12-25 21:33:00+01:00"))
        self.assertIn("GOAT_JUDGE_DARK_SLOT", env)
        self.assertIsNone(env["GOAT_JUDGE_DARK_SLOT"])
        probe = [sys.executable, "-c",
                 "import os; print(os.environ.get("
                 "'GOAT_JUDGE_DARK_SLOT')); "
                 "print(os.environ.get('GOAT_JUDGE_ROUTE'))"]
        with mock.patch.dict(os.environ, {
                "GOAT_JUDGE_DARK_SLOT": " claude_connector ",
                "GOAT_JUDGE_ROUTE": "claude_connector"}):
            for env_extra in (env, None,
                              {"GOAT_JUDGE_DARK_SLOT":
                               "claude_connector"}):
                out = rb.run_step(
                    "dark-flag-probe", probe,
                    tempfile.gettempdir(), env_extra,
                    timeout_s=30)
                self.assertEqual(
                    out.stdout.splitlines(),
                    ["None", "claude_connector"], env_extra)

    def test_merge_early_producer_environment_strips_flag(self):
        from unittest import mock
        import merge_early
        with mock.patch.dict(os.environ, {
                "GOAT_JUDGE_DARK_SLOT": " vercel_gateway ",
                "GOAT_JUDGE_ROUTE": "vercel_gateway"}):
            environ = merge_early._producer_environ()
        self.assertNotIn("GOAT_JUDGE_DARK_SLOT", environ)
        self.assertEqual(environ["GOAT_JUDGE_ROUTE"],
                         "vercel_gateway")

    def test_fresh_suite_environment_strips_flag(self):
        import tempfile
        import types
        from unittest import mock
        import regenerate_board as rb
        seen = {}

        def fake_runner(command, cwd, env, log_path):
            seen.update(env)
            return 0

        fake_gate = types.SimpleNamespace(
            record_suite_result=lambda *a: {"status": "PASS"},
            SuiteRecordRefused=type(
                "SuiteRecordRefused", (Exception,), {}))
        files_dir = os.path.dirname(os.path.dirname(
            os.path.abspath(__file__)))
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, {
                    "GOAT_JUDGE_DARK_SLOT": "claude_connector",
                    "GOAT_JUDGE_ROUTE": "claude_connector"}), \
                mock.patch.dict(sys.modules,
                                {"suite_gate": fake_gate}):
            rb.record_fresh_suite(
                tmp, suite_dir=files_dir, runner=fake_runner)
        self.assertFalse("GOAT_JUDGE_DARK_SLOT" in seen)
        self.assertEqual(seen.get("GOAT_JUDGE_ROUTE"),
                         "claude_connector")


if __name__ == "__main__":
    unittest.main()
