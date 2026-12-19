"""Karpathy Loop in the audit layer only, shadow.

One change per cycle. Walk-forward on scored history. Auto-keep
only config values inside owner ranges, past bars, with reviewer
tests green and rollback ready, in shadow only. Gates, scorer
weights outside range, proof bars, spend, promotion, rollback of
a promoted change and standing rules need the owner first. The
Loop never touches the verifier or scorer and never scores itself.
"""
import math

from arbiter_slips import load_config


def _clip(p):
    return min(max(float(p), 1e-9), 1.0 - 1e-9)


def _scores(rows, key):
    brier = sum((_clip(r[key]) - r["outcome"]) ** 2 for r in rows) / len(rows)
    log_loss = -sum(
        r["outcome"] * math.log(_clip(r[key]))
        + (1 - r["outcome"]) * math.log(1 - _clip(r[key]))
        for r in rows) / len(rows)
    return {"brier": brier, "log_loss": log_loss}


def walk_forward(rows, min_train_days=7):
    """Expanding window by day. Test days never train themselves."""
    days = sorted({r["date"] for r in rows})
    folds = []
    for i in range(min_train_days, len(days)):
        test = [r for r in rows if r["date"] == days[i]]
        if not test:
            continue
        folds.append({
            "train_days": days[:i],
            "test_day": days[i],
            "baseline": _scores(test, "baseline_p"),
            "candidate": _scores(test, "candidate_p"),
            "rows": len(test),
        })
    if not folds:
        return {"folds": [], "rows": 0, "distinct_days": len(days),
                "baseline": None, "candidate": None}
    test_rows = [r for r in rows if r["date"] in {f["test_day"] for f in folds}]
    return {"folds": folds, "rows": len(test_rows),
            "distinct_days": len(days),
            "baseline": _scores(test_rows, "baseline_p"),
            "candidate": _scores(test_rows, "candidate_p")}


def classify_change(change, cfg=None):
    cfg = cfg or load_config()
    karpathy = cfg["karpathy"]
    target = str(change.get("target", ""))
    for forbidden in karpathy["forbidden_targets"]:
        if target == forbidden or target.startswith(forbidden + "."):
            return {"allowed": False, "reason": "loop_never_touches_%s" % forbidden,
                    "peter_gate": True}
    if change.get("kind") in karpathy["peter_gates"]:
        return {"allowed": False, "reason": "owner_gate_%s" % change["kind"],
                "peter_gate": True}
    ranges = karpathy["auto_keep_ranges_provisional_shadow"]
    if target not in ranges:
        return {"allowed": False, "reason": "no_owner_range_for_target",
                "peter_gate": True}
    low, high = ranges[target]
    if not (low <= float(change["value"]) <= high):
        return {"allowed": False, "reason": "value_outside_owner_range",
                "peter_gate": True}
    return {"allowed": True, "reason": "inside_owner_range_shadow",
            "peter_gate": False}


def decide_cycle(change, rows, reviewer, scorer, cfg=None):
    """One change, one verdict. Shadow keep is not promotion."""
    cfg = cfg or load_config()
    if isinstance(change, list):
        if len(change) != 1:
            return {"verdict": "refused", "reason": "one_change_per_cycle"}
        change = change[0]
    proposer = change.get("proposer")
    if not proposer or reviewer.get("id") == proposer:
        return {"verdict": "refused", "reason": "reviewer_must_not_be_proposer"}
    if scorer.get("id") == proposer:
        return {"verdict": "refused", "reason": "loop_never_own_scorer"}
    gate = classify_change(change, cfg)
    if not gate["allowed"]:
        return {"verdict": "owner_gate", "reason": gate["reason"],
                "peter_gate": True}
    if not reviewer.get("tests_green"):
        return {"verdict": "refused", "reason": "reviewer_tests_not_green"}
    if change.get("previous_value") is None:
        return {"verdict": "refused", "reason": "rollback_not_ready"}
    result = walk_forward(rows)
    bars = cfg["karpathy"]["walk_forward_bars"]
    if (result["rows"] < bars["min_rows"]
            or result["distinct_days"] < bars["min_distinct_days"]):
        return {"verdict": "shadow_continue", "reason": "bars_not_met_yet",
                "walk_forward": result}
    if not result["candidate"]["brier"] < result["baseline"]["brier"]:
        return {"verdict": "rejected", "reason": "brier_not_improved",
                "walk_forward": result}
    if result["candidate"]["log_loss"] > result["baseline"]["log_loss"]:
        return {"verdict": "rejected", "reason": "log_loss_worsened",
                "walk_forward": result}
    return {"verdict": "auto_keep_shadow", "reason": "bars_passed_shadow_only",
            "promotion_requires_owner": True,
            "rollback": {"target": change["target"],
                         "restore_value": change["previous_value"]},
            "walk_forward": result}


def shadow_proof(record, cfg=None):
    """Promotion eligibility and kill bars. Eligibility is not promotion."""
    cfg = cfg or load_config()
    proof, kill = cfg["shadow_proof"], cfg["kill_bars"]
    kill_reasons = []
    if record.get("integrity_fault"):
        kill_reasons.append("integrity_fault_immediate")
    if record.get("cost_breach"):
        kill_reasons.append("cost_breach")
    decided = record.get("decided", 0)
    if (decided >= kill["brier_worse_than_both_parents_and_fair_after_decided"]
            and record.get("brier_worse_than_both_parents_and_fair")):
        kill_reasons.append("brier_worse_than_both_parents_and_fair")
    cal = kill["calibration_breach_points_at_decided"]
    if (decided >= cal["decided"]
            and record.get("calibration_gap_points", 0) > cal["points"]):
        kill_reasons.append("calibration_breach")
    sl = kill["slice_roi_below_with_negative_clv_at_decided"]
    if (record.get("slice_decided", 0) >= sl["decided"]
            and record.get("slice_roi", 0) < sl["roi"]
            and record.get("slice_clv", 0) < 0):
        kill_reasons.append("slice_roi_and_clv_kill")
    if (record.get("fact_checks", 0)
            >= kill["fact_check_overturn_negative_at_checked"]
            and record.get("fact_check_overturn_value", 0) < 0):
        kill_reasons.append("fact_check_overturn_negative")
    if kill_reasons:
        return {"verdict": "kill_or_demote_to_shadow", "reasons": kill_reasons,
                "booking_stops": True}
    ready = (record.get("scored_days", 0) >= proof["min_scored_days"]
             and record.get("fixtures", 0) >= proof["min_fixtures"]
             and record.get("disagreements", 0) >= proof["min_disagreements"]
             and record.get("clv_coverage", 0) >= proof["clv_min_coverage"]
             and record.get("no_worse_than_parents_and_fair") is True
             and record.get("chosen_beats_rejected_paired") is True
             and record.get("integrity_drills_zero_faults") is True)
    if ready:
        return {"verdict": "promotion_eligible_owner_decides", "reasons": [],
                "promotion_requires_owner": True}
    return {"verdict": "shadow_continue", "reasons": ["proof_bars_not_met"]}


def rollback_record(change, promoted, owner_approved=False):
    if promoted and not owner_approved:
        return {"verdict": "owner_gate",
                "reason": "rollback_of_promoted_change_needs_owner"}
    return {"verdict": "rollback_ready", "target": change["target"],
            "restore_value": change["previous_value"]}
