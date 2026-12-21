"""Latest model rule tests.

Every model route resolves the latest available model in its family at
call time. The exact resolved model and version are recorded on every
call. A newly resolved version must pass an evaluation regression gate
before it takes board path traffic, and a gate failure rolls back to the
previous version automatically. The owner may pin a model for a short
incident window, the pin is audited, and the latest default returns by
itself when the pin expires.
"""
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from latest_model import LatestModelResolver, MODEL_ROUTES, resolve_latest
from trinity_router import TrinityRouter

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
CATALOGUE = [
    "kimi-k3.1-pro", "kimi-k3.2-pro", "glm-5.3", "glm-5.4",
    "glm-5.3-flash", "glm-5.4-flash", "deepseek-v4.1-flash",
    "deepseek-v4.2-flash", "ergo-1.0", "ergo-1.1", "gemini",
]



import unittest


class TestLatestModelRule(unittest.TestCase):
    def test_every_named_route_is_registered(self):
        for route in ("arbiter_judgement", "failure_maker", "failure_checker",
                      "gap_filling", "verifier_reshaping", "news_reshaping",
                      "report_writing", "coding", "subscriber_chat"):
            assert route in MODEL_ROUTES


    def test_latest_in_family_wins_and_flash_tier_stays_flash(self):
        assert resolve_latest(CATALOGUE, "glm-5.3") == "glm-5.4"
        assert resolve_latest(CATALOGUE, "glm-5.3-flash") == "glm-5.4-flash"
        assert resolve_latest(CATALOGUE, "kimi-k3.1-pro") == "kimi-k3.2-pro"
        assert resolve_latest(CATALOGUE, "ergo-1.0") == "ergo-1.1"
        assert resolve_latest(CATALOGUE, "gemini") == "gemini"


    def test_board_route_new_version_needs_gate_and_rolls_back_on_failure(self):
        resolver = LatestModelResolver(
            catalogue=lambda: list(CATALOGUE),
            evaluator=lambda route, candidate, previous: False)
        result = resolver.resolve("arbiter_judgement", "kimi-k3.1-pro", at=NOW)
        assert result["resolved_model"] == "kimi-k3.1-pro"
        assert result["source"] == "rollback"
        assert result["gate"]["candidate"] == "kimi-k3.2-pro"
        assert result["gate"]["passed"] is False


    def test_board_route_new_version_takes_traffic_after_gate_passes(self):
        seen = []
        resolver = LatestModelResolver(
            catalogue=lambda: list(CATALOGUE),
            evaluator=lambda route, candidate, previous: seen.append(
                (route, candidate, previous)) or True)
        result = resolver.resolve("gap_filling", "glm-5.3", at=NOW)
        assert result["resolved_model"] == "glm-5.4"
        assert result["resolved_version"] == "5.4"
        assert result["source"] == "gate_approved"
        assert seen == [("gap_filling", "glm-5.4", "glm-5.3")]
        again = resolver.resolve("gap_filling", "glm-5.3", at=NOW)
        assert again["resolved_model"] == "glm-5.4"
        assert len(seen) == 1


    def test_board_route_without_evaluator_fails_closed(self):
        resolver = LatestModelResolver(catalogue=lambda: list(CATALOGUE))
        result = resolver.resolve("gap_filling", "glm-5.3", at=NOW)
        assert result["resolved_model"] == "glm-5.3"
        assert result["source"] == "rollback"


    def test_owner_pin_is_audited_and_latest_returns_after_expiry(self):
        resolver = LatestModelResolver(
            catalogue=lambda: list(CATALOGUE),
            evaluator=lambda route, candidate, previous: True)
        pin = resolver.set_pin("coding", "glm-5.3", NOW + timedelta(hours=2),
                               actor_role="owner", reason="incident control",
                               at=NOW)
        assert pin["ok"] is True
        during = resolver.resolve("coding", "glm-5.3", at=NOW)
        assert during["resolved_model"] == "glm-5.3"
        assert during["source"] == "pin"
        after = resolver.resolve("coding", "glm-5.3",
                                 at=NOW + timedelta(hours=3))
        assert after["resolved_model"] == "glm-5.4"
        assert after["source"] == "latest"
        actions = [entry["action"] for entry in resolver.audit]
        assert "model_pin_set" in actions
        assert "model_pin_expired" in actions


    def test_non_owner_cannot_pin(self):
        resolver = LatestModelResolver(catalogue=lambda: list(CATALOGUE))
        pin = resolver.set_pin("coding", "glm-5.3", NOW + timedelta(hours=2),
                               actor_role="admin", reason="incident", at=NOW)
        assert pin["ok"] is False


    def test_router_records_exact_resolved_model_and_version_on_every_call(self):
        router = TrinityRouter(
            model_catalogue=lambda: list(CATALOGUE),
            model_evaluator=lambda route, candidate, previous: True)
        result = router.route({"job_type": "coding", "prompt": "fix it"},
                              now=NOW)
        assert result["model"] == "glm-5.4"
        assert result["resolved_model"] == "glm-5.4"
        assert result["resolved_version"] == "5.4"
        assert router.records[-1]["resolved_model"] == "glm-5.4"
        assert router.records[-1]["resolved_version"] == "5.4"
        view = router.model_versions_view()
        coding = [row for row in view if row["route"] == "coding"][0]
        assert coding["resolved_model"] == "glm-5.4"



if __name__ == "__main__":
    unittest.main()
