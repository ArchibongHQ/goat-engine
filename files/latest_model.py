"""Latest model rule: resolve the newest model in each family at call time.

Owner rule, 21 Dec 2026. No model route hard pins a version. Every route
names a family, and each call resolves the latest available model in
that family from the catalogue the caller injects, so a newer release is
picked up without a code change. The exact resolved model and its
version are recorded on every call, and the resolved versions are shown
on the owner dashboard.

A newly resolved version must pass an evaluation regression gate before
it takes board path traffic. The gate is an injected evaluator that
compares the candidate against the previous version on held out cases.
When the gate fails, or when no evaluator is wired for a board route,
resolution rolls back to the previous version automatically and the
rollback is recorded. Non board routes adopt the latest version at once
and record it, because they cannot move a board.

The owner may pin one route to one model for a short incident window.
Only the owner may pin, every pin and every pin expiry writes an audit
entry, and the latest default returns by itself when the pin expires.
This module holds no credential and calls no model.
"""

import re
from datetime import datetime, timezone

# Every model route in the system. The Trinity router job types cover
# the Arbiter judge, the failure maker and checker, gap filling, both
# reshaping routes, report writing, coding, and subscriber chat.
MODEL_ROUTES = (
    "arbiter_judgement",
    "failure_maker",
    "failure_checker",
    "gap_filling",
    "verifier_reshaping",
    "news_reshaping",
    "report_writing",
    "daily_learning_report",
    "coding",
    "subscriber_chat",
)

# Routes whose output can reach a board. A new version on one of these
# routes must pass the evaluation regression gate first.
BOARD_ROUTES = (
    "arbiter_judgement",
    "gap_filling",
    "verifier_reshaping",
    "news_reshaping",
)

# A family is a prefix before the version numbers and a suffix after
# them. The flash tier is its own family, so a flash route never
# resolves to the full model and the full model never resolves to
# flash. The bare Gemini name is its own family, so subscriber chat on
# Gemini resolves only to a plain numbered Gemini release, never to a
# flash tier by accident.
_FAMILY_PATTERNS = (
    (re.compile(r"^(kimi-k)(\d+(?:\.\d+)*)(-pro)$"), "kimi-pro"),
    (re.compile(r"^(glm-)(\d+(?:\.\d+)*)(-flash)$"), "glm-flash"),
    (re.compile(r"^(glm-)(\d+(?:\.\d+)*)()$"), "glm"),
    (re.compile(r"^(deepseek-v)(\d+(?:\.\d+)*)(-flash)$"),
     "deepseek-flash"),
    (re.compile(r"^(deepseek-v)(\d+(?:\.\d+)*)()$"), "deepseek"),
    (re.compile(r"^(ergo-)(\d+(?:\.\d+)*)()$"), "ergo"),
    (re.compile(r"^(gemini-)(\d+(?:\.\d+)*)(-flash-lite)$"),
     "gemini-flash-lite"),
    (re.compile(r"^(gemini-)(\d+(?:\.\d+)*)()$"), "gemini"),
    (re.compile(r"^(gemini)()()$"), "gemini"),
)


def _parse(model_id):
    """Return family, version text, and version numbers for one model."""
    text = str(model_id or "").strip()
    for pattern, family in _FAMILY_PATTERNS:
        match = pattern.match(text)
        if match:
            version = match.group(2) or "0"
            numbers = tuple(int(part) for part in version.split("."))
            return family, version, numbers
    return text, "0", (0,)


def family_of(model_id):
    """Name the family one model identifier belongs to."""
    return _parse(model_id)[0]


def version_of(model_id):
    """Name the version text inside one model identifier."""
    return _parse(model_id)[1]


def resolve_latest(catalogue, base_model):
    """Pick the latest available model in the base model family.

    The base model itself is always a candidate, so resolution never
    returns nothing and never moves backwards when the catalogue is
    empty or unreachable.
    """
    family = family_of(base_model)
    candidates = [str(item) for item in (catalogue or [])
                  if family_of(item) == family]
    if base_model not in candidates:
        candidates.append(str(base_model))
    return max(candidates, key=lambda item: (_parse(item)[2], item))


class LatestModelResolver:
    """Resolve, gate, pin, and record model versions for every route."""

    def __init__(self, catalogue=None, evaluator=None, board_routes=None):
        self._catalogue = catalogue
        self._evaluator = evaluator
        self._board_routes = tuple(board_routes or BOARD_ROUTES)
        self._approved = {}
        self._pins = {}
        self._expired_pin_routes = set()
        self.records = []
        self.audit = []
        self._last = {}

    def _available(self):
        if callable(self._catalogue):
            return list(self._catalogue() or [])
        return list(self._catalogue or [])

    def set_pin(self, route, model, expires_at, actor_role, reason,
                at=None):
        """Pin one route for incident control. Owner only, audited."""
        at = at or datetime.now(timezone.utc)
        if actor_role != "owner":
            self.audit.append({
                "action": "model_pin_refused", "route": route,
                "model": model, "actor_role": actor_role,
                "reason": reason, "at": at.isoformat(),
            })
            return {"ok": False, "error": "owner_only"}
        if expires_at <= at:
            return {"ok": False, "error": "pin_expiry_must_be_future"}
        self._pins[route] = {
            "model": str(model), "expires_at": expires_at,
            "reason": reason, "set_at": at,
        }
        self._expired_pin_routes.discard(route)
        self.audit.append({
            "action": "model_pin_set", "route": route, "model": str(model),
            "expires_at": expires_at.isoformat(), "actor_role": actor_role,
            "reason": reason, "at": at.isoformat(),
        })
        return {"ok": True, "route": route, "model": str(model),
                "expires_at": expires_at.isoformat()}

    def resolve(self, route, base_model, at=None):
        """Resolve one call and record the exact model and version."""
        at = at or datetime.now(timezone.utc)
        pin = self._pins.get(route)
        if pin is not None and at >= pin["expires_at"]:
            del self._pins[route]
            if route not in self._expired_pin_routes:
                self._expired_pin_routes.add(route)
                self.audit.append({
                    "action": "model_pin_expired", "route": route,
                    "model": pin["model"], "at": at.isoformat(),
                    "note": "The pin expired, so the latest default "
                            "returned by itself.",
                })
            pin = None
        candidate = resolve_latest(self._available(), base_model)
        previous = self._approved.get(route, str(base_model))
        gate = None
        if pin is not None:
            resolved, source = pin["model"], "pin"
        elif candidate == previous:
            resolved, source = candidate, "latest"
            self._approved[route] = candidate
        elif route in self._board_routes:
            passed = False
            detail = "No evaluator is wired, so the gate fails closed."
            if self._evaluator is not None:
                verdict = self._evaluator(route, candidate, previous)
                if isinstance(verdict, dict):
                    passed = verdict.get("passed") is True
                    detail = str(verdict.get("detail") or "")
                else:
                    passed = verdict is True
                    detail = "Evaluator verdict recorded."
            gate = {"candidate": candidate, "previous": previous,
                    "passed": passed, "detail": detail}
            if passed:
                resolved, source = candidate, "gate_approved"
                self._approved[route] = candidate
            else:
                resolved, source = previous, "rollback"
                self.audit.append({
                    "action": "model_gate_rollback", "route": route,
                    "candidate": candidate, "rolled_back_to": previous,
                    "at": at.isoformat(),
                })
        else:
            resolved, source = candidate, "latest"
            self._approved[route] = candidate
        record = {
            "route": route,
            "family": family_of(base_model),
            "base_model": str(base_model),
            "resolved_model": resolved,
            "resolved_version": version_of(resolved),
            "source": source,
            "gate": gate,
            "pin_expires_at": (pin["expires_at"].isoformat()
                               if pin is not None else None),
            "at": at.isoformat(),
        }
        self.records.append(record)
        self._last[route] = record
        return dict(record)

    def dashboard_view(self):
        """Resolved version per route, for the owner dashboard."""
        rows = []
        for route in MODEL_ROUTES:
            last = self._last.get(route)
            pin = self._pins.get(route)
            rows.append({
                "route": route,
                "resolved_model": last["resolved_model"] if last else None,
                "resolved_version": (last["resolved_version"]
                                     if last else None),
                "source": last["source"] if last else "not_called_yet",
                "pin": ({"model": pin["model"],
                         "expires_at": pin["expires_at"].isoformat()}
                        if pin else None),
            })
        return rows
