"""Doctrine tests (14 Dec 2026 board audit): story-first argmax,
never-Under non-handicap pivot, EV-aware slip ranking, handicap cap,
kill switches. w-hat=0: no edge claimed anywhere here."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import doctrine  # noqa: E402


def _cand(market, outcome, family, score, odds=1.9):
    return {"market": market, "outcome": outcome, "family": family,
            "combined_score": score, "odds": odds}


def _verdict(family="handicap_3way", market="Handicap",
             outcome="Home (0:1)"):
    return {"story_pick": {"market": market, "outcome": outcome,
                           "family": family, "story": "RESULT_HANDICAP"}}


def test_argmax_only_within_story_aligned():
    pool = [_cand("Over/Under", "Over 2.5", "totals", 90.0),
            _cand("Asian Handicap", "Home (+0.5)", "asian_handicap", 60.0),
            _cand("Handicap", "Home (0:1)", "handicap_3way", 55.0)]
    best, rec = doctrine.choose_pick(pool, _verdict(), under_argmax=False)
    assert best["family"] == "asian_handicap"  # aligned group, not 90.0
    assert rec["selector"] == "story_first_argmax_aligned"
    assert rec["story_aligned_pool"] == 2
    assert rec["global_argmax_score"] == 90.0


def test_no_aligned_argmax_story_only_no_swap():
    # Slice 5 (15 Dec 2026 audit): argmax story only. No aligned
    # candidate means no global-argmax swap; assigned pick stands.
    # Test change reason: fall-through shipped unaligned picks.
    pool = [_cand("Over/Under", "Over 2.5", "totals", 90.0),
            _cand("1X2", "Home", "1x2", 60.0)]
    best, rec = doctrine.choose_pick(pool, _verdict(), under_argmax=False)
    assert best is None
    assert rec["selector"] == "story_first_no_aligned_candidate"
    # Never-Under pivot still lands, labelled.
    best, rec = doctrine.choose_pick(pool, _verdict(), under_argmax=True)
    assert best["family"] == "totals"
    assert rec["selector"] == "story_first_fallthrough_global_argmax"


def test_under_pivot_prefers_supported_non_handicap():
    # Story is RESULT_TOTALS: aligned = result_and_totals + totals
    # group is separate; use a totals story with an AH-shaped trap:
    # aligned pool holds AH-group and non-AH via exact story market.
    verdict = {"story_pick": {"market": "Asian Handicap",
                              "outcome": "Home (+0.5)",
                              "family": "asian_handicap"}}
    pool = [_cand("Asian Handicap", "Home (+0.5)", "asian_handicap", 70.0),
            _cand("Handicap", "Home (0:1)", "handicap_3way", 68.0)]
    # No aligned non-handicap exists -> AH landing, labelled.
    best, rec = doctrine.choose_pick(pool, verdict, under_argmax=True)
    assert doctrine.is_handicap(best)
    assert rec["pivot_landing"] == "story_aligned_handicap"


def test_under_pivot_non_ah_when_supported():
    # Halves story: aligned group includes both_halves (non-AH).
    verdict = {"story_pick": {"market": "Both Halves Over",
                              "outcome": "Yes", "family": "both_halves"}}
    pool = [_cand("Asian Handicap", "Home (+0.5)", "asian_handicap", 99.0),
            _cand("Both Halves Over", "Yes", "both_halves", 65.0),
            _cand("1st Half Over/Under", "Over 0.5", "halves", 60.0)]
    best, rec = doctrine.choose_pick(pool, verdict, under_argmax=True)
    assert not doctrine.is_handicap(best)
    assert rec["pivot_landing"] == "story_aligned_non_handicap"


def test_pivot_support_window():
    # Aligned set = handicap group; exact-match non-AH story market
    # is aligned by exact match even outside the family group.
    verdict = {"story_pick": {"market": "Draw No Bet", "outcome": "Home",
                              "family": "handicap_3way"}}
    weak = [_cand("Asian Handicap", "Home (+0.5)", "asian_handicap", 80.0),
            _cand("Draw No Bet", "Home", "draw_no_bet", 55.0)]
    best, rec = doctrine.choose_pick(weak, verdict, under_argmax=True)
    assert doctrine.is_handicap(best)  # 25 pts weaker: unsupported
    assert "pivot_non_ah_unsupported" in rec
    strong = [_cand("Asian Handicap", "Home (+0.5)", "asian_handicap", 80.0),
              _cand("Draw No Bet", "Home", "draw_no_bet", 74.0)]
    best, rec = doctrine.choose_pick(strong, verdict, under_argmax=True)
    assert best["family"] == "draw_no_bet"  # within window: preferred
    assert rec["pivot_landing"] == "story_aligned_non_handicap"


def test_kill_switches():
    pool = [_cand("Over/Under", "Over 2.5", "totals", 90.0),
            _cand("Asian Handicap", "Home (+0.5)", "asian_handicap", 60.0)]
    for env in ({"GOAT_DOCTRINE_STORY_FIRST": "0"},
                {"GOAT_AUDIT_DOCTRINE": "off"}):
        best, rec = doctrine.choose_pick(pool, _verdict(), False, env=env)
        assert best["family"] == "totals"
        assert rec["selector"] == "global_argmax_constrained_non_under"
    assert not doctrine.ev_rank_on({"GOAT_DOCTRINE_EV_RANK": "no"})
    assert not doctrine.ah_cap_on({"GOAT_AUDIT_DOCTRINE": "0"})
    assert doctrine.ah_cap_frac({}) == 0.35
    assert doctrine.ah_cap_frac({"GOAT_DOCTRINE_AH_CAP_PCT": "20"}) == 0.20


def _leg(eid, family, conf, odds, implied, ev=None):
    leg = {"eventId": eid, "market_family": family, "confidence": conf,
           "odds": odds, "implied_prob": implied, "kickoff_wat": "12:00",
           "combined_score": 50.0, "gate_labels": [],
           "ranking_penalty_pts": 0.0, "raw_prob": conf,
           "value_edge": 0.0, "story_exact_match": True}
    if ev is not None:
        leg["ev_value"] = ev
    return leg


def test_ev_lower_bound_shrinks_and_penalises():
    leg = _leg("a", "totals", 60.0, 1.9, 50.0)
    assert doctrine.point_ev(leg) > 0
    lb = doctrine.ev_lower_bound(leg)
    assert lb < doctrine.point_ev(leg)  # shrinkage + sd, no edge claim
    neg = _leg("b", "totals", 40.0, 1.9, 50.0)
    assert doctrine.ev_rank_key(neg)[0] == 1
    assert doctrine.ev_rank_key(leg) < doctrine.ev_rank_key(neg)
    # Negative calibrated value never promotes on lower bound, even
    # with high confidence: it sorts behind a negative-EV leg whose
    # value edge is non-negative.
    neg_value = _leg("c", "totals", 90.0, 1.5, 66.7)
    neg_value["value_edge"] = -2.0
    assert doctrine.ev_rank_key(neg) < doctrine.ev_rank_key(neg_value)


def test_slip_ranker_negative_ev_never_fills_clean_first(monkeypatch):
    import slip_builder as sb
    monkeypatch.delenv("GOAT_AUDIT_DOCTRINE", raising=False)
    monkeypatch.delenv("GOAT_DOCTRINE_EV_RANK", raising=False)
    # Same penalty tier; negative-EV leg has the higher edge/score.
    neg = _leg("neg", "asian_handicap", 40.0, 1.9, 50.0, ev=-24.0)
    neg["value_edge"] = 9.0
    neg["combined_score"] = 80.0
    pos = _leg("pos", "totals", 60.0, 1.9, 50.0, ev=14.0)
    pos["value_edge"] = 1.0
    sb._DOCTRINE_CATEGORY[0] = "defensible_10"
    try:
        ranked = sb._rank_edge([neg, pos])
        assert [l["eventId"] for l in ranked] == ["pos", "neg"]
        # Lottery exempt: old order (edge first) stands, labelled.
        sb._DOCTRINE_CATEGORY[0] = "lottery_ticket"
        ranked = sb._rank_edge([neg, pos])
        assert [l["eventId"] for l in ranked] == ["neg", "pos"]
    finally:
        sb._DOCTRINE_CATEGORY[0] = None


def test_handicap_cap_replaces_with_alternatives():
    legs = [_leg("h%d" % i, "asian_handicap", 60.0, 1.5, 60.0)
            for i in range(6)]
    legs += [_leg("t%d" % i, "totals", 60.0, 1.5, 60.0)
             for i in range(4)]
    alts = [_leg("a%d" % i, "1x2", 60.0, 1.5, 60.0) for i in range(5)]
    out, rec = doctrine.apply_handicap_cap(legs, alts)
    assert len(out) == 10
    assert rec["handicap_after"] == 3  # floor(0.35*10)
    assert rec["replaced"] == 3 and rec["cap_met"]
    assert "within" not in (doctrine.cap_note("x", rec) or "")


def test_handicap_cap_drops_or_labels_unmet():
    legs = [_leg("h%d" % i, "handicap_3way", 60.0, 1.5, 60.0)
            for i in range(6)]
    legs += [_leg("t%d" % i, "totals", 60.0, 1.5, 60.0)
             for i in range(4)]
    out, rec = doctrine.apply_handicap_cap(legs, [])
    share = rec["handicap_after"] / len(out)
    assert share <= 0.35 and rec["cap_met"] and rec["dropped"] >= 3
    out2, rec2 = doctrine.apply_handicap_cap(
        legs, [], preserve_count=True)
    assert len(out2) == 10 and not rec2["cap_met"]
    assert "UNMET" in doctrine.cap_note("lottery_ticket", rec2)
    # Kill switch: untouched.
    out3, rec3 = doctrine.apply_handicap_cap(
        legs, [], env={"GOAT_DOCTRINE_AH_CAP": "0"})
    assert len(out3) == 10 and rec3["disabled"]


def test_opposite_side_not_aligned_and_pivot_same_side_result():
    verdict = _verdict()  # story Handicap Home (0:1)
    assert not doctrine.story_aligned(
        _cand("Asian Handicap", "Away (+1.5)", "asian_handicap", 70.0),
        verdict)
    pool = [_cand("Asian Handicap", "Home (+0.5)", "asian_handicap", 70.0),
            _cand("Draw No Bet", "Home", "draw_no_bet", 66.0),
            _cand("Draw No Bet", "Away", "draw_no_bet", 69.0)]
    best, rec = doctrine.choose_pick(pool, verdict, under_argmax=True)
    assert best["outcome"] == "Home" and best["family"] == "draw_no_bet"
    assert rec["pivot_landing"] == "story_aligned_non_handicap"
