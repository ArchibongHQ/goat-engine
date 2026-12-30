"""Board judge credential route and suite record (30 Dec 2026).

Peter approved the Gemini proof route: primary registered
connector custom.gemini, model gemini-3.5-flash, fallback
custom.gemini-defter3 only on credential, quota, provider,
network or timeout faults. The stamp must name the connector
that actually answered, never the primary when the fallback
served. Degraded stays degraded and booking authority is
unchanged. The suite recorder must never record a restart
truncated log, or a green log bound to another head, as PASS.
"""
import json
import os
import sys
import io
import tempfile
import urllib.error
import unittest
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.dirname(HERE)
sys.path.insert(0, FILES)

import arbiter_judge as judge  # noqa: E402
import suite_gate  # noqa: E402

VERDICT = {
    "verdict": "A_stands", "killed_premises": [],
    "unsupported_claims": [], "checker_confidence": 0.9,
    "reason": "Candidate A premises stand.",
}
NOW = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)


def _packet():
    return {
        "candidates": {
            "A": {"leg": {"market": "Draw No Bet",
                          "outcome": "Home"}},
            "B": {"leg": {"market": "Draw No Bet",
                          "outcome": "Away"}},
        },
        "evidence_ids": ["ev-1"],
        "triggers": ["disagreement"],
    }


def _reply(connector):
    return {"text": json.dumps(VERDICT),
            "model": "gemini-3.5-flash",
            "provider": "gemini_testing",
            "route": "gemini_testing",
            "connector": connector, "usage": {}}


class FallbackSenderTests(unittest.TestCase):
    def test_fallback_only_on_eligible_faults_and_stamps_actual(self):
        for kind in ("credential_route_not_configured",
                     "credential_route_unavailable",
                     "authentication_failed", "rate_limited",
                     "out_of_token", "provider_unavailable",
                     "network_unavailable", "timeout"):
            calls = []

            def primary(request, kind=kind):
                calls.append("primary")
                raise judge.JudgeUnavailable(kind)

            def fallback(request):
                calls.append("fallback")
                return _reply("custom.gemini-defter3")

            sender = judge.GeminiFallbackSender(
                primary, fallback,
                primary_connector="custom.gemini",
                fallback_connector="custom.gemini-defter3")
            checker = judge.make_judge_checker(
                sender=sender, provider="gemini_testing",
                route_name="gemini_testing",
                intended_model="gemini-3.5-flash",
                max_transport_attempts=1)
            output = checker(_packet())
            self.assertEqual(calls, ["primary", "fallback"], kind)
            self.assertEqual(output["_meta"]["connector"],
                             "custom.gemini-defter3", kind)

    def test_no_fallback_on_non_eligible_faults(self):
        for kind in ("malformed_response", "prompt_blocked",
                     "model_not_found", "provider_rejected_request",
                     "response_truncated", "judge_route_misconfigured",
                     "judge_route_disabled"):
            calls = []

            def primary(request, kind=kind):
                calls.append("primary")
                raise judge.JudgeUnavailable(kind)

            def fallback(request):
                calls.append("fallback")
                return _reply("custom.gemini-defter3")

            sender = judge.GeminiFallbackSender(
                primary, fallback,
                primary_connector="custom.gemini",
                fallback_connector="custom.gemini-defter3")
            with self.assertRaises(judge.JudgeUnavailable) as caught:
                sender({})
            self.assertEqual(caught.exception.kind, kind)
            self.assertEqual(calls, ["primary"], kind)

    def test_primary_success_stamps_primary(self):
        sender = judge.GeminiFallbackSender(
            lambda request: _reply("custom.gemini"),
            lambda request: _reply("custom.gemini-defter3"),
            primary_connector="custom.gemini",
            fallback_connector="custom.gemini-defter3")
        self.assertEqual(sender({})["connector"], "custom.gemini")

    def test_env_forwarding_carries_fallback_connector_name(self):
        import arbiter_producer
        import merge_early
        import regenerate_board
        environ = {
            "GOAT_JUDGE_GEMINI_CONNECTOR": "custom.gemini",
            "GOAT_JUDGE_GEMINI_FALLBACK_CONNECTOR":
                "custom.gemini-defter3",
            "GOAT_JUDGE_GEMINI_MODEL": "gemini-3.5-flash",
        }
        for module in (merge_early, regenerate_board):
            args = module._judge_cli_args_from_env(environ)
            self.assertIn(
                "--judge-gemini-fallback-connector="
                "custom.gemini-defter3", args, module.__name__)
        parser = arbiter_producer._build_parser()
        parsed = parser.parse_args([
            "--run-dir", "/tmp",
            "--judge-gemini-connector", "custom.gemini",
            "--judge-gemini-fallback-connector",
            "custom.gemini-defter3"])
        judge_environ = arbiter_producer._judge_environ_from_args(
            parsed, environ={})
        self.assertEqual(
            judge_environ["GOAT_JUDGE_GEMINI_FALLBACK_CONNECTOR"],
            "custom.gemini-defter3")


class CredentialRejectionTests(unittest.TestCase):
    def test_invalid_api_key_400_is_credential_fault(self):
        # Gemini answers an invalid key with HTTP 400, not 401.
        # That is a credential fault, so the fallback connector
        # must be eligible; provider_rejected_request would
        # strand the board degraded on a dead primary key.
        body = json.dumps({"error": {
            "code": 400, "status": "INVALID_ARGUMENT",
            "message": "API key not valid. Please pass a "
                       "valid API key."}}).encode()

        def opener(request, timeout=None):
            raise urllib.error.HTTPError(
                request.full_url, 400, "Bad Request", {},
                io.BytesIO(body))

        transport = judge.GeminiTestingTransport(
            model="gemini-3.5-flash",
            credential_applier=lambda request: None,
            opener=opener, connector_name="custom.gemini")
        with self.assertRaises(judge.JudgeUnavailable) as caught:
            transport({"schema": judge.REQUEST_SCHEMA})
        self.assertEqual(
            caught.exception.kind, "authentication_failed")
        self.assertEqual(
            caught.exception.connector, "custom.gemini")
        self.assertIn(caught.exception.kind,
                      judge.GEMINI_FALLBACK_KINDS)


class SuiteRecordTests(unittest.TestCase):
    def _record(self, text):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        run = os.path.join(tmp.name, "2026-12-30")
        os.makedirs(run)
        log_path = os.path.join(run, "main_suite.log")
        with open(log_path, "w", encoding="utf-8") as fh:
            fh.write(text)
        stamp = NOW.timestamp()
        os.utime(log_path, (stamp, stamp))
        return suite_gate.record_suite_result(
            run, log_path, 0, FILES, now=NOW)

    def test_restart_truncated_heartbeat_log_never_passes(self):
        rec = self._record(
            "suite started: 2 workers, 904 modules\n"
            "suite heartbeat: 2 workers running, load 16.79\n")
        self.assertEqual(rec["status"], "FAIL")

    def test_green_log_bound_to_another_head_never_passes(self):
        rec = self._record(
            "suite head: " + "0" * 40 + "\n"
            "Ran 10 tests in 1.0s\nOK\n")
        self.assertEqual(rec["status"], "FAIL")
        self.assertIn("suite_log_head", rec)

    def test_green_log_bound_to_exact_head_passes(self):
        head = suite_gate.suite_provenance(FILES)["repo_head"]
        rec = self._record(
            "suite head: %s\nRan 10 tests in 1.0s\nOK\n" % head)
        self.assertEqual(rec["status"], "PASS")
        self.assertEqual(rec["suite_log_head"], head)


if __name__ == "__main__":
    unittest.main()
