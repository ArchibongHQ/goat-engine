"""Arbiter Karpathy Loop learning inside approved bounds.

Trinity change six, 21 December 2026. The Arbiter improves itself
only inside approved bounds and only on settled evidence. What may
learn is evidence weighting, prompt version, audit sample rate,
judge margin, issue severity thresholds, and routing. What may
never learn itself into existence is a third pick, a market swap,
reject both behaviour, an odds preference, a banned direction, or
weaker honesty gates. Rule changes and bound changes stop for Peter
approval, with the paired evidence shown plainly.

Each candidate change is a hypothesis record with maker and checker
separation. Evaluation is paired on held out settled days against
current Arbiter behaviour, meaning each fixture contributes one
difference between the two behaviours rather than two unrelated
averages. Promotion happens only on earned evidence. Rollback rules
are written before promotion and execute automatically on numeric
breach. This module builds on the existing Karpathy audit bars in
the Arbiter configuration instead of inventing a second bar set.
"""
import hashlib
import json
import math

from arbiter_slips import load_config

# Approved numeric bounds for the learnable knobs. The audit sample
# rate and judge margin bounds match the owner ranges already in the
# Arbiter configuration. Changing any bound itself needs Peter.
APPROVED_BOUNDS = {
    "evidence_weighting": (0.0, 1.0),
    "audit_sample_rate": (0.0, 0.2),
    "judge_margin": (0.0, 20.0),
    "issue_severity_threshold": (0.0, 1.0),
}

# Named value knobs. A candidate value must already be approved by
# name. Inventing a new prompt version or route is a rule change.
APPROVED_VALUES = {
    "prompt_version": ("arbiter-factcheck-v1",),
    "routing": ("deterministic", "glm", "kimi"),
}

# Behaviour the loop may never learn, whatever the numbers say.
FORBIDDEN_TARGETS = (
    "third_pick",
    "market_swap",
    "reject_both",
    "odds_preference",
    "banned_direction",
    "honesty_gate_weakening",
    "oracle_code",
    "standing_rules",
    "spend",
)

LEARNABLE_KNOBS = tuple(APPROVED_BOUNDS) + tuple(APPROVED_VALUES)

# One family may not be damaged beyond this Brier score worsening,
# where the Brier score is the average squared distance between the
# claimed chance and the actual result and lower is better.
FAMILY_BRIER_GUARDRAIL = 0.02
FAMILY_MIN_ROWS = 30


def classify_learning_change(change):
    """Say plainly whether one candidate change may learn or stops.

    A bound change, a rule change, a forbidden target, a value
    outside approved bounds, and a value that was never approved by
    name all stop for Peter approval. Only a learnable knob moving
    inside its approved bound may proceed to evaluation.
    """
    knob = str(change.get("knob", ""))
    if change.get("kind") in ("bound_change", "rule_change"):
        return {"allowed": False, "peter_gate": True,
                "reason": "bound_and_rule_changes_need_peter_approval"}
    if knob in FORBIDDEN_TARGETS or any(
            knob.startswith(target + ".")
            for target in FORBIDDEN_TARGETS):
        return {"allowed": False, "peter_gate": True,
                "reason": "loop_never_learns_%s" % knob}
    if knob in APPROVED_BOUNDS:
        low, high = APPROVED_BOUNDS[knob]
        try:
            value = float(change["candidate_value"])
        except (KeyError, TypeError, ValueError):
            return {"allowed": False, "peter_gate": True,
                    "reason": "candidate_value_must_be_a_number"}
        if not low <= value <= high:
            return {"allowed": False, "peter_gate": True,
                    "reason": "value_outside_approved_bounds"}
        return {"allowed": True, "peter_gate": False,
                "reason": "inside_approved_bounds"}
    if knob in APPROVED_VALUES:
        if change.get("candidate_value") not in APPROVED_VALUES[knob]:
            return {"allowed": False, "peter_gate": True,
                    "reason": "value_not_approved_by_name"}
        return {"allowed": True, "peter_gate": False,
                "reason": "approved_value_by_name"}
    return {"allowed": False, "peter_gate": True,
            "reason": "no_approved_bound_for_knob"}


def make_hypothesis(knob, current_value, candidate_value, maker,
                    checker, discovery_days, rationale,
                    rollback_brier_breach=0.01, kind="weight_adjustment"):
    """Build one hypothesis record before any evaluation runs.

    The rollback rule is written here, before promotion, naming the
    numeric Brier score breach that restores the current value
    automatically. The maker never checks its own hypothesis.
    """
    if not maker or not checker or maker.get("id") == checker.get("id"):
        raise ValueError("maker and checker must be different agents")
    if maker.get("model") == checker.get("model"):
        raise ValueError(
            "maker and checker must not share one model verdict")
    change = {"knob": knob, "candidate_value": candidate_value,
              "kind": kind}
    gate = classify_learning_change(change)
    hypothesis = {
        "knob": knob,
        "kind": kind,
        "current_value": current_value,
        "candidate_value": candidate_value,
        "maker": {"id": maker["id"], "model": maker["model"]},
        "checker": {"id": checker["id"], "model": checker["model"]},
        "discovery_days": sorted(str(day) for day in discovery_days),
        "rationale": str(rationale),
        "gate": gate,
        "rollback_rule": {
            "metric": "brier_score_worse_than_baseline_by",
            "breach_threshold": float(rollback_brier_breach),
            "restore_value": current_value,
            "automatic": True,
        },
        "status": "awaiting_evaluation" if gate["allowed"]
                  else "peter_approval_stop",
    }
    canonical = json.dumps(
        {key: hypothesis[key] for key in (
            "knob", "current_value", "candidate_value",
            "discovery_days")},
        sort_keys=True, separators=(",", ":"), default=str)
    hypothesis["hypothesis_id"] = hashlib.sha256(
        canonical.encode()).hexdigest()
    return hypothesis


def _clip(probability):
    return min(max(float(probability), 1e-9), 1.0 - 1e-9)


def _paired_scores(rows):
    def scores(key):
        brier = sum((_clip(row[key]) - row["outcome"]) ** 2
                    for row in rows) / len(rows)
        log_loss = -sum(
            row["outcome"] * math.log(_clip(row[key]))
            + (1 - row["outcome"]) * math.log(1 - _clip(row[key]))
            for row in rows) / len(rows)
        return {"brier": brier, "log_loss": log_loss}
    return {"baseline": scores("baseline_p"),
            "candidate": scores("candidate_p")}


def _held_out_settled_rows(hypothesis, rows):
    discovery = set(hypothesis["discovery_days"])
    kept, excluded = [], {"unsettled": 0, "discovery_day": 0}
    for row in rows:
        if row.get("settled") is not True:
            excluded["unsettled"] += 1
        elif str(row["date"]) in discovery:
            excluded["discovery_day"] += 1
        else:
            kept.append(row)
    return kept, excluded


def evaluate_hypothesis(hypothesis, rows, cfg=None):
    """Judge one hypothesis paired on held out settled days only.

    Unsettled rows and discovery days never count, so a candidate is
    judged on evidence it has never seen and only after results are
    known. Promotion needs the configured scored days and rows bar,
    a better Brier score, log loss no worse, and no major family
    damaged beyond its guardrail.
    """
    cfg = cfg or load_config()
    if not hypothesis["gate"]["allowed"]:
        return {"verdict": "peter_approval_stop",
                "reason": hypothesis["gate"]["reason"],
                "promoted": False}
    held_out, excluded = _held_out_settled_rows(hypothesis, rows)
    bars = cfg["karpathy"]["walk_forward_bars"]
    days = sorted({str(row["date"]) for row in held_out})
    evidence = {"held_out_rows": len(held_out),
                "held_out_days": len(days), "excluded": excluded}
    if (len(held_out) < bars["min_rows"]
            or len(days) < bars["min_distinct_days"]):
        return {"verdict": "not_enough_evidence", "promoted": False,
                "evidence": evidence}
    paired = _paired_scores(held_out)
    evidence["paired"] = paired
    families = {}
    for row in held_out:
        families.setdefault(row.get("family", "all"), []).append(row)
    damaged = []
    for family, family_rows in sorted(families.items()):
        if len(family_rows) < FAMILY_MIN_ROWS:
            continue
        family_scores = _paired_scores(family_rows)
        worsening = (family_scores["candidate"]["brier"]
                     - family_scores["baseline"]["brier"])
        if worsening > FAMILY_BRIER_GUARDRAIL:
            damaged.append({"family": family, "rows": len(family_rows),
                            "brier_worsening": worsening})
    evidence["damaged_families"] = damaged
    if damaged:
        return {"verdict": "rejected", "promoted": False,
                "reason": "family_guardrail_breached",
                "evidence": evidence}
    if not paired["candidate"]["brier"] < paired["baseline"]["brier"]:
        return {"verdict": "rejected", "promoted": False,
                "reason": "brier_not_improved", "evidence": evidence}
    if paired["candidate"]["log_loss"] > paired["baseline"]["log_loss"]:
        return {"verdict": "rejected", "promoted": False,
                "reason": "log_loss_worsened", "evidence": evidence}
    return {"verdict": "promoted_on_earned_evidence", "promoted": True,
            "knob": hypothesis["knob"],
            "live_value": hypothesis["candidate_value"],
            "rollback_rule": hypothesis["rollback_rule"],
            "evidence": evidence}


def check_rollback(hypothesis, recent_rows, min_rows=100):
    """Execute the written rollback rule on numeric breach.

    Recent evidence must be settled. When the promoted candidate
    Brier score is worse than baseline by more than the threshold
    written before promotion, rollback is automatic and restores the
    previous value. No fresh approval is needed to undo harm, and
    the breach is reported to Peter the same day by the caller.
    """
    settled = [row for row in recent_rows
               if row.get("settled") is True]
    if len(settled) < min_rows:
        return {"verdict": "continue", "reason": "not_enough_evidence",
                "settled_rows": len(settled)}
    paired = _paired_scores(settled)
    worsening = paired["candidate"]["brier"] - paired["baseline"]["brier"]
    threshold = hypothesis["rollback_rule"]["breach_threshold"]
    if worsening > threshold:
        return {"verdict": "automatic_rollback", "rolled_back": True,
                "knob": hypothesis["knob"],
                "restore_value":
                    hypothesis["rollback_rule"]["restore_value"],
                "brier_worsening": worsening,
                "breach_threshold": threshold,
                "report_to_peter_same_day": True}
    return {"verdict": "continue", "rolled_back": False,
            "brier_worsening": worsening,
            "breach_threshold": threshold}
