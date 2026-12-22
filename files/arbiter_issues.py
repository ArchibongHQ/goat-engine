"""Arbiter issue logging into the daily failure queue, live build.

Trinity change four, 21 December 2026. For every fixture, the
Arbiter writes an issue record where it observes an analysis error,
a rationale weakness, a market selection error, an odds anomaly, or
a data misalignment in either engine. Each record names the engine,
the fixture identity, the market identity, the evidence identifiers,
the severity, whether the issue changed the Arbiter choice, the
failure taxonomy class from the daily failure design, the handoff
route to fixing agents with maker and checker separation, and the
settled outcome field once the result is known.

Odds anomaly is logged as evidence only. It never lets the Arbiter
swap a market, invent a third pick, or reject both engine picks.
Fixes that touch protected areas stop for Peter approval. Board
blocking severity goes to the instant auto repair router at once.
Everything else joins the daily failure queue.
"""
import hashlib
import json

ENGINES = ("goat", "oracle", "arbiter")

ISSUE_KINDS = (
    "analysis_error",
    "rationale_weakness",
    "market_selection_error",
    "odds_anomaly",
    "data_misalignment",
)

# The ten failure classes from the daily failure design, in order.
FAILURE_TAXONOMY = (
    "wrong_pick",
    "confidence_miss",
    "market_selection_error",
    "price_error",
    "missing_or_stale_data",
    "identity_mismatch",
    "pipeline_failure",
    "withheld_board",
    "booking_failure",
    "arbiter_disagreement_rejected_engine_right",
)

SEVERITIES = (
    "board_blocking",
    "money_or_account",
    "data_corrupting",
    "degraded_quality",
    "cosmetic",
)

# A fix touching any of these areas stops for Peter approval, with no
# exceptions and no bundling into a larger change.
PROTECTED_AREAS = (
    "oracle_code",
    "arbiter_behaviour",
    "under_gg_no_ban",
    "slip_fences",
    "free_trial_value",
    "headline_odds_bands",
    "money_movement",
    "credentials",
    "standing_rules",
)

ROUTES = ("daily_failure_queue", "instant_auto_repair",
          "peter_approval_stop")


def _require(value, allowed, name):
    if value not in allowed:
        raise ValueError("%s must be one of %s, got %r"
                         % (name, ", ".join(allowed), value))
    return value


def _check_maker_checker(maker, checker):
    for role, agent in (("maker", maker), ("checker", checker)):
        if not agent or not agent.get("id") or not agent.get("model"):
            raise ValueError(
                "%s must name an agent identifier and a model" % role)
    if maker["id"] == checker["id"]:
        raise ValueError("maker and checker must be different agents")
    if maker["model"] == checker["model"]:
        raise ValueError(
            "maker and checker must not share one model verdict")


def handoff_route(severity, touches=()):
    """Name where one issue goes next, in plain route words."""
    protected = [area for area in touches if area in PROTECTED_AREAS]
    if protected:
        return "peter_approval_stop"
    if severity == "board_blocking":
        return "instant_auto_repair"
    return "daily_failure_queue"


def make_issue(engine, kind, taxonomy_class, fixture_id, market,
               evidence_ids, severity, changed_choice, detail,
               maker, checker, touches=(), board_date=None):
    """Build one validated Arbiter issue record.

    Market identity is the exact market name plus specifier plus
    outcome, never a market identifier alone. The settled outcome
    field starts empty and is filled only after settlement, so an
    issue can never claim an outcome before the result exists.
    """
    _require(engine, ENGINES, "engine")
    _require(kind, ISSUE_KINDS, "kind")
    _require(taxonomy_class, FAILURE_TAXONOMY, "taxonomy_class")
    _require(severity, SEVERITIES, "severity")
    if not fixture_id:
        raise ValueError("fixture identity is required")
    market = dict(market or {})
    for field in ("market", "outcome"):
        if not market.get(field):
            raise ValueError("market identity needs %s" % field)
    market.setdefault("specifier", "")
    evidence_ids = [str(item) for item in (evidence_ids or [])]
    if not evidence_ids:
        raise ValueError("at least one evidence identifier is required")
    if not isinstance(changed_choice, bool):
        raise ValueError("changed_choice must say true or false plainly")
    _check_maker_checker(maker, checker)
    unknown = [area for area in touches if area not in PROTECTED_AREAS]
    if unknown:
        raise ValueError("unknown protected area: %s" % ", ".join(unknown))
    issue = {
        "engine": engine,
        "kind": kind,
        "taxonomy_class": taxonomy_class,
        "fixture_id": str(fixture_id),
        "board_date": board_date,
        "market_identity": {
            "market": market["market"],
            "specifier": market["specifier"],
            "outcome": market["outcome"],
        },
        "evidence_ids": evidence_ids,
        "severity": severity,
        "changed_arbiter_choice": changed_choice,
        "detail": str(detail),
        "touches": list(touches),
        "handoff": {
            "route": handoff_route(severity, touches),
            "maker": {"id": maker["id"], "model": maker["model"]},
            "checker": {"id": checker["id"], "model": checker["model"]},
        },
        "settled_outcome": None,
    }
    canonical = json.dumps(
        {key: issue[key] for key in (
            "engine", "kind", "taxonomy_class", "fixture_id",
            "board_date", "market_identity", "evidence_ids")},
        sort_keys=True, separators=(",", ":"))
    issue["issue_id"] = hashlib.sha256(canonical.encode()).hexdigest()
    return issue


def enqueue_issue(queue, issue):
    """Add one issue to the failure queue exactly once.

    The queue is a plain list owned and persisted by the caller. The
    same issue observed twice keeps one record, so fixing agents
    never receive duplicate work for one observation.
    """
    for existing in queue:
        if existing["issue_id"] == issue["issue_id"]:
            return {"queued": False, "reason": "already_in_queue",
                    "issue_id": issue["issue_id"]}
    queue.append(issue)
    return {"queued": True, "route": issue["handoff"]["route"],
            "issue_id": issue["issue_id"]}


def record_settled_outcome(issue, settled_outcome):
    """Fill the settled outcome field once, after settlement only.

    The original record is not edited. A copy carries the outcome,
    and a second outcome for the same issue is refused, so settled
    evidence can never be quietly rewritten.
    """
    if issue.get("settled_outcome") is not None:
        raise ValueError("settled outcome already recorded for %s"
                         % issue["issue_id"])
    if not settled_outcome or settled_outcome.get("settled") is not True:
        raise ValueError("outcome must state that settlement happened")
    if "issue_confirmed" not in settled_outcome:
        raise ValueError(
            "outcome must say whether the issue was confirmed")
    updated = dict(issue)
    updated["settled_outcome"] = dict(settled_outcome)
    return updated
