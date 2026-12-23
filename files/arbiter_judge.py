"""Production judge checker for the Arbiter.

The live producer entrypoint injects this checker on every run.
It routes the fact check packet through the Trinity router as an
Arbiter judgement job. Until the live transport is approved and
wired, the router refusal becomes a plain unavailable result and
the Arbiter deterministic fallback decides, named honestly in the
record. No credential is read here and no model reply is invented.
When a live transport is wired through the registered connector,
the same checker parses its JSON verdict with no Arbiter change.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import trinity_router


class JudgeUnavailable(RuntimeError):
    """The judge route cannot run a model fact check right now."""


def _parse_reply(reply):
    if isinstance(reply, dict) and "verdict" in reply:
        return dict(reply)
    text = reply.get("text") if isinstance(reply, dict) else reply
    if not isinstance(text, str):
        raise JudgeUnavailable("judge reply had no verdict text")
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.startswith("json"):
            text = text[4:].strip()
    try:
        parsed = json.loads(text)
    except ValueError:
        raise JudgeUnavailable("judge reply was not JSON")
    if not isinstance(parsed, dict) or "verdict" not in parsed:
        raise JudgeUnavailable("judge reply had no verdict")
    return parsed


def make_judge_checker(transport=None, router=None):
    """Return a checker callable for arbiter_core.run_factcheck."""
    if router is None:
        router = trinity_router.TrinityRouter(
            transport=transport
            if transport is not None
            else trinity_router.LiveTransport())

    def checker(packet, feedback=None, route=None):
        request = {
            "job_type": "arbiter_judgement",
            "difficulty": "hard",
            "latency_need": "standard",
            "context_size": "standard",
            "stakes": "high",
            "prompt": (
                "Fact check the two candidate cards in the packet. "
                "Reply with JSON only: verdict A_stands, B_stands or "
                "abstain, killed_premises list, unsupported_claims "
                "list, checker_confidence number, reason string. "
                "Choose only a card in the packet. Never invent a "
                "third pick."),
            "payload": {"packet": packet, "feedback": feedback,
                        "route": route},
        }
        try:
            result = router.route(request)
        except trinity_router.LiveTransportRefused:
            raise JudgeUnavailable(
                "judge live transport is not wired yet")
        if not result.get("model_ran"):
            raise JudgeUnavailable(
                "judge route fell back: %s"
                % (result.get("fallback_reason") or "unavailable"))
        output = _parse_reply(result.get("reply"))
        output["_meta"] = {"model": result.get("model"),
                           "cost": 0.0}
        return output

    checker.judge_route = "kimi_judge"
    return checker


def default_judge_checker():
    """The checker the live producer entrypoint always injects."""
    return make_judge_checker()
