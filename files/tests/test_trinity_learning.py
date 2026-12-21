"""Trinity change six tests: Arbiter Karpathy Loop learning.

Learning moves only inside approved bounds, only on settled held
out evidence, promotes only when earned, rolls back automatically
on numeric breach, and stops for Peter on bound or rule changes.
"""
import copy
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

import arbiter_learning as learning
import arbiter_slips as slips_mod

MAKER = {"id": "maker-1", "model": "glm-5.3"}
CHECKER = {"id": "checker-1", "model": "kimi-k3.1-pro"}


def hypothesis(**kw):
    base = dict(knob="judge_margin", current_value=8.0,
                candidate_value=6.0, maker=MAKER, checker=CHECKER,
                discovery_days=["2026-12-01"],
                rationale="Disagreements inside the margin were lost.")
    base.update(kw)
    return learning.make_hypothesis(**base)


def small_bars_cfg():
    cfg = copy.deepcopy(slips_mod.load_config())
    cfg["karpathy"]["walk_forward_bars"] = {
        "brier_must_improve": True, "log_loss_must_not_worsen": True,
        "min_distinct_days": 3, "min_rows": 30}
    return cfg


def rows(days=5, per_day=10, candidate_better=True, family="goals"):
    out = []
    for day in range(days):
        for i in range(per_day):
            outcome = 1 if i % 2 == 0 else 0
            good = 0.8 if outcome else 0.2
            weak = 0.55 if outcome else 0.45
            out.append({
                "date": "2026-12-%02d" % (10 + day), "settled": True,
                "outcome": outcome, "family": family,
                "baseline_p": weak if candidate_better else good,
                "candidate_p": good if candidate_better else weak})
    return out


def test_learnable_knobs_inside_bounds_may_evaluate():
    for knob, value in (("evidence_weighting", 0.4),
                        ("audit_sample_rate", 0.1),
                        ("judge_margin", 6.0),
                        ("issue_severity_threshold", 0.7),
                        ("prompt_version", "arbiter-factcheck-v1"),
                        ("routing", "kimi")):
        gate = learning.classify_learning_change(
            {"knob": knob, "candidate_value": value})
        assert gate["allowed"] is True, (knob, gate)


def test_forbidden_behaviour_never_learns():
    for knob in learning.FORBIDDEN_TARGETS:
        gate = learning.classify_learning_change(
            {"knob": knob, "candidate_value": 1})
        assert gate["allowed"] is False
        assert gate["peter_gate"] is True


def test_bound_and_rule_changes_stop_for_peter():
    for kind in ("bound_change", "rule_change"):
        gate = learning.classify_learning_change(
            {"knob": "judge_margin", "candidate_value": 6.0,
             "kind": kind})
        assert gate["peter_gate"] is True
    outside = learning.classify_learning_change(
        {"knob": "audit_sample_rate", "candidate_value": 0.9})
    assert outside["reason"] == "value_outside_approved_bounds"
    unapproved = learning.classify_learning_change(
        {"knob": "routing", "candidate_value": "any-model-at-all"})
    assert unapproved["reason"] == "value_not_approved_by_name"


def test_hypothesis_record_carries_rollback_before_promotion():
    record = hypothesis()
    assert record["status"] == "awaiting_evaluation"
    assert record["rollback_rule"]["automatic"] is True
    assert record["rollback_rule"]["restore_value"] == 8.0
    assert record["hypothesis_id"]
    stopped = hypothesis(knob="third_pick", candidate_value=1)
    assert stopped["status"] == "peter_approval_stop"


def test_maker_never_checks_its_own_hypothesis():
    try:
        hypothesis(checker=MAKER)
    except ValueError:
        pass
    else:
        raise AssertionError("maker checked its own hypothesis")


def test_promotion_only_on_earned_held_out_evidence():
    verdict = learning.evaluate_hypothesis(
        hypothesis(), rows(), cfg=small_bars_cfg())
    assert verdict["verdict"] == "promoted_on_earned_evidence"
    assert verdict["live_value"] == 6.0
    assert verdict["evidence"]["held_out_rows"] == 50


def test_unsettled_and_discovery_rows_never_count():
    evidence = rows()
    evidence += [dict(row, settled=False) for row in rows(days=2)]
    evidence += [dict(row, date="2026-12-01") for row in rows(days=2)]
    verdict = learning.evaluate_hypothesis(
        hypothesis(), evidence, cfg=small_bars_cfg())
    assert verdict["evidence"]["excluded"] == {
        "unsettled": 20, "discovery_day": 20}
    thin = learning.evaluate_hypothesis(
        hypothesis(), rows(days=1, per_day=5), cfg=small_bars_cfg())
    assert thin["verdict"] == "not_enough_evidence"
    assert thin["promoted"] is False


def test_worse_candidate_is_rejected():
    verdict = learning.evaluate_hypothesis(
        hypothesis(), rows(candidate_better=False),
        cfg=small_bars_cfg())
    assert verdict["verdict"] == "rejected"
    assert verdict["promoted"] is False


def test_family_damage_blocks_promotion():
    evidence = rows(days=5, per_day=10, family="goals")
    evidence += rows(days=5, per_day=10, candidate_better=False,
                     family="corners")
    verdict = learning.evaluate_hypothesis(
        hypothesis(), evidence, cfg=small_bars_cfg())
    assert verdict["verdict"] == "rejected"
    assert verdict["reason"] == "family_guardrail_breached"
    assert verdict["evidence"]["damaged_families"][0]["family"] == \
        "corners"


def test_automatic_rollback_on_numeric_breach():
    record = hypothesis()
    breach = learning.check_rollback(
        record, rows(days=12, per_day=10, candidate_better=False))
    assert breach["verdict"] == "automatic_rollback"
    assert breach["restore_value"] == 8.0
    assert breach["report_to_peter_same_day"] is True
    healthy = learning.check_rollback(
        record, rows(days=12, per_day=10, candidate_better=True))
    assert healthy["verdict"] == "continue"
    thin = learning.check_rollback(record, rows(days=2, per_day=10))
    assert thin["reason"] == "not_enough_evidence"
