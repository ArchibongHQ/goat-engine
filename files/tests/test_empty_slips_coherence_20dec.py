"""20 Dec 2026 empty-slips audit fixes.

One slip-eligible rule for header, cards and clean pool; Slip
Score tier translation; stale audit fail-closed with a clear
fresh-audit reason; empty slips cannot pass silently.
Fixture legs only. No booking, no network, no stakes.
"""
import copy
import os
import sys
from datetime import datetime, timezone

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE)

import board_presentation as bp  # noqa: E402
import leg_parity  # noqa: E402
import run_checklist  # noqa: E402
import slip_builder  # noqa: E402
import slip_contract as sc  # noqa: E402

NOW = datetime(2026, 12, 20, 6, 0, tzinfo=timezone.utc)


def leg(i=0, **kw):
    base = {
        "eventId": "sr:match:%d" % (7000 + i),
        "home": "Home %d" % i, "away": "Away %d" % i,
        "league": "Synthetic League", "level": "Senior",
        "kickoff_wat": "2026-12-20T15:00:00+01:00",
        "verdict": "SELECTION", "market": "Over/Under",
        "outcome": "Over 2.5", "market_family": "totals",
        "market_id": "18", "specifier": "total=2.5",
        "odds": 1.50, "confidence": 72.0, "c_hat": 72.0,
        "raw_prob": 72.0, "ev_value": 8.0, "lb_ev": 0.01,
        "lb_basis": "push_included_v2", "p_push": 0.0,
        "implied_prob": 64.0, "value_edge": 5.33,
        "combined_score": 65.0, "thin_data": False,
        "early_pass_done": False, "odds_age_hours": 1.0,
        "odds_retrieved_at": "2026-12-20T05:00:00+00:00",
        "story_pick": {"market": "Over/Under", "outcome": "Over 2.5"},
        "story_disagrees": False, "story_aligned": True,
        "goal_verifier": {"action": "KEEP", "trigger": "NONE",
                          "evidence_audit": {
                              "verdict": "WEAKLY_SUPPORTED",
                              "audited_market": "Over/Under",
                              "audited_specifier": "total=2.5",
                              "audited_outcome": "Over 2.5",
                              "audited_odds": 1.50}},
    }
    base.update(kw)
    return base


# 1. Label-pool coherence: the clean pool the builder draws from
# is the header/card slip-eligible pool. A WEAKLY_SUPPORTED leg
# inside the clean lb band is in both, even with a negative_ev
# ranking label and no story stamp.
def test_gate_pass_matches_clean_pool():
    v = leg(gate_labels=["negative_ev"])
    del v["story_aligned"]
    assert leg_parity.slip_admission_ok("single_pick", copy.deepcopy(v))
    assert bp.gate_pass(v, NOW) is True
    assert bp.pick_label(v, NOW) == "Slip-eligible"
    data = bp.board_data([v], NOW)
    assert data["header"]["counts"]["slip_eligible"] == 1
    assert data["header"]["counts"]["watchlist"] == 0


def test_gate_pass_blocks_what_clean_pool_blocks():
    for bad in (leg(lb_ev=-0.30), leg(thin_data=True),
                leg(outcome="Under 2.5"),
                leg(implied_prob=None)):
        assert not leg_parity.slip_admission_ok(
            "single_pick", copy.deepcopy(bad)) or bad.get("thin_data") \
            or bad["outcome"].startswith("Under")
        assert bp.gate_pass(bad, NOW) is False, bad
        assert bp.pick_label(bad, NOW) == "Analysis pick (watchlist)"


# Arsenal shape: NOT_SUPPORTED plus stale audit. Watchlist, and
# the card says why in plain words, naming the fresh audit need.
def test_arsenal_watchlist_reason_clear():
    v = leg(market="Away Team Total Corners", outcome="Over 2.5",
            specifier="total=2.5", odds=1.46, confidence=69.2,
            implied_prob=62.0, ev_value=1.0, slip_eligible=True,
            gate_labels=["verifier_labelled", "evidence_audit_stale",
                         "audit_not_supported"],
            evidence_audit_stale=True)
    v["goal_verifier"]["evidence_audit"]["verdict"] = "NOT_SUPPORTED"
    assert bp.gate_pass(v, NOW) is False
    reason = bp.watchlist_reason(v, NOW)
    assert "NOT_SUPPORTED" in reason
    assert "stale" in reason and "fresh audit" in reason
    assert "fresh audit" in bp.card_text(v, NOW)
    data = bp.board_data([v], NOW)
    assert data["cards"][0]["watchlist_reason"] == reason
    assert data["header"]["counts"]["slip_eligible"] == 0


# 3. Stale audit alone blocks, fail closed, wherever recorded.
def test_stale_audit_blocks_everywhere_recorded():
    for mutate in (
            lambda v: v.update(evidence_audit_stale=True),
            lambda v: v.update(gate_labels=["evidence_audit_stale"]),
            lambda v: v["goal_verifier"]["evidence_audit"].update(
                stale=True)):
        v = leg()
        v["goal_verifier"]["evidence_audit"]["verdict"] = "SUPPORTED"
        mutate(v)
        assert bp.gate_pass(v, NOW) is False
        assert "fresh audit" in bp.watchlist_reason(v, NOW)
        assert not leg_parity.slip_admission_ok(
            "single_pick", copy.deepcopy(v))


# 2. Slip Score tier translation and derivation.
def test_slip_score_tier_translation():
    for raw, want in (("partial", "Standard"), ("thin", "Sparse"),
                      ("full", "Full"), ("standard", "Standard"),
                      ("sparse", "Sparse")):
        v = leg(coverage_tier=raw)
        out = sc.compute_slip_score(v, booking_time=NOW)
        assert out is not None and out["data_tier"] == want, (raw, out)


def test_slip_score_reads_one_engine_coverage_tier():
    v = leg(one_engine={"coverage": {"tier": "partial"}})
    out = sc.compute_slip_score(v, booking_time=NOW)
    assert out is not None and out["data_tier"] == "Standard"


def test_slip_score_derives_tier_from_data_100():
    for score, want in ((85, "Full"), (70, "Full"), (65, "Standard"),
                        (40, "Standard"), (39, "Sparse")):
        v = leg(data_100=score)
        out = sc.compute_slip_score(v, booking_time=NOW)
        assert out is not None and out["data_tier"] == want, (score, out)
    # story_data_100 is the same 0-100 data score under its
    # story stamp; data_score is not, and never derives a tier.
    v = leg(story_data_100=65)
    assert sc.compute_slip_score(v, booking_time=NOW)["data_tier"] \
        == "Standard"
    v = leg(data_score=95)
    assert sc.compute_slip_score(v, booking_time=NOW) is None


def test_slip_score_qualified_legs_cannot_empty_silently():
    # The 20 Dec defect: qualified legs with board-presentation
    # tier words ranked to nothing. Now they rank.
    legs = [leg(i, coverage_tier="partial", confidence=72.0 - i,
                c_hat=72.0 - i, raw_prob=72.0 - i,
                ev_value=(72.0 - i) * 1.5 - 100.0,
                value_edge=72.0 - i - 100.0 / 1.5)
            for i in range(9)]
    ranked = sc.rank_by_slip_score(
        legs, "top_3_slip_score", booking_time=NOW)
    assert len(ranked) == 9
    # And an empty reason for a qualified-but-empty category
    # names the qualified count, never a generic placeholder.
    reason, counts = slip_builder._empty_reason_and_counts(
        "top_3_slip_score", {"qualified": 9, "legs": []},
        legs, legs, [])
    assert "9 qualified" in reason and counts["qualified"] == 9


# 4. Empty-slip gate: 63% empty cannot pass silently.
def _slips_doc(empty, full, named=True, qualified=0):
    slips = [{"name": "Full %d" % i, "category": "full_%d" % i,
              "legs": [{"eventId": "e%d" % i}], "qualified": 1,
              "empty_reason": None} for i in range(full)]
    slips += [{"name": "Empty %d" % i, "category": "empty_%d" % i,
               "legs": [], "qualified": qualified,
               "empty_reason": ("0 qualified leg(s) from 9 eligible"
                                if named else None)}
              for i in range(empty)]
    return {"slips": slips}


def test_empty_gate_63_percent_named_is_loud_not_pass():
    status, evidence = run_checklist.empty_slip_check(
        _slips_doc(17, 10))
    assert status in ("WARN", "FAIL")
    assert "17 of 27" in evidence and "63" in evidence


def test_empty_gate_unnamed_empty_fails_at_any_rate():
    status, evidence = run_checklist.empty_slip_check(
        _slips_doc(1, 26, named=False))
    assert status == "FAIL" and "no named reason" in evidence


def test_empty_gate_qualified_but_empty_fails():
    doc = _slips_doc(1, 26, qualified=9)
    doc["slips"][-1]["empty_reason"] = "no qualifying selections"
    status, evidence = run_checklist.empty_slip_check(doc)
    assert status == "FAIL" and "qualified" in evidence


def test_empty_gate_small_named_rate_passes_with_counts():
    status, evidence = run_checklist.empty_slip_check(
        _slips_doc(3, 24))
    assert status == "PASS" and "3 of 27" in evidence


def test_builder_empty_summary_names_rate_and_categories():
    built = {"a": {"legs": [leg(1)], "empty_reason": None},
             "b": {"legs": [], "empty_reason": "0 qualified"},
             "c": {"legs": [], "empty_reason": "overlap cap"}}
    summary = slip_builder.empty_slip_summary(built)
    assert summary["empty"] == 2 and summary["total"] == 3
    assert summary["empty_rate"] > 0.5
    assert "2 of 3" in summary["warning"]
    assert "b" in summary["warning"] and "c" in summary["warning"]
    doc = slip_builder.slips_document(
        {k: dict(v, display_name=k, notes=[], combined_odds=None,
                 qualified=0, shortfall=None, honesty=None,
                 joint_rates=None, joint_honesty=None, overlap=None,
                 concentration=None, speculative=False,
                 slip_metrics=None, metrics_line=None,
                 label_class="clean", exclusions=[],
                 step_up_only=False, singles=[])
         for k, v in built.items()})
    assert doc["empty_slips"]["empty"] == 2
