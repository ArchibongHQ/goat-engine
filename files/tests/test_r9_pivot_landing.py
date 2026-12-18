"""R9 line 42 pivot landing (18 Dec 2026).

Rule 18 order: dominant team Asian Handicap line clearing the
value gate, else the next strongly supported market. The 14 Dec
doctrine prefers a supported story-aligned non-handicap landing.
That ordering conflict needs a ruling, so these tests pin only
what code must prove either way: every pivot record names the AH
evidence, a fallback with no qualifying AH is not flagged as a
miss, and a displaced qualifying AH still is.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "engine"))

import doctrine  # noqa: E402
import goal_verifier_evidence as gve  # noqa: E402

FILES = os.path.join(os.path.dirname(__file__), "..")


def _cand(market, outcome, family, score):
    return {"market": market, "outcome": outcome, "family": family,
            "combined_score": score, "odds": 1.9}


def test_doctrine_record_names_ah_evidence_when_non_ah_lands():
    verdict = {"story_pick": {"market": "Both Halves Over",
                              "outcome": "Yes", "family": "both_halves"}}
    pool = [_cand("Handicap", "Home (-0.5)", "asian_handicap", 99.0),
            _cand("Both Halves Over", "Yes", "both_halves", 65.0)]
    best, rec = doctrine.choose_pick(pool, verdict, under_argmax=True)
    assert not doctrine.is_handicap(best)
    assert rec["ah_offered"] is True
    assert rec["ah_best_outcome"] == "Home (-0.5)"
    assert rec["ah_best_score"] == 99.0


def test_doctrine_fallthrough_records_landing_and_ah_absence():
    verdict = {"story_pick": {"market": "Handicap",
                              "outcome": "Home (0:1)",
                              "family": "handicap_3way"}}
    pool = [_cand("Over/Under", "Over 2.5", "totals", 90.0)]
    best, rec = doctrine.choose_pick(pool, verdict, under_argmax=True)
    assert best["family"] == "totals"
    assert rec["pivot_landing"] == "global_non_handicap"
    assert rec["ah_offered"] is False


def test_verifier_no_flag_when_record_proves_no_qualifying_ah():
    v = {"pivoted": True, "pivot_record": {
        "ah_considered": [{"label": "Handicap Home (-0.5)",
                           "raw_edge": 1.0}]}}
    assert gve.pivot_not_ah(v, "clean_sheet") is False


def test_verifier_flags_displaced_qualifying_ah():
    v = {"pivoted": True, "pivot_record": {
        "ah_considered": [{"label": "Handicap Home (-0.5)",
                           "raw_edge": 4.5}]}}
    assert gve.pivot_not_ah(v, "clean_sheet") is True
    v2 = {"pivoted": True, "pivot_record": {"doctrine": {
        "pivot_landing": "story_aligned_non_handicap",
        "displaced_handicap_score": 51.0}}}
    assert gve.pivot_not_ah(v2, "halves") is True


def test_verifier_handicap_3way_is_a_handicap_landing():
    v = {"pivoted": True, "pivot_record": {"ah_considered": []}}
    assert gve.pivot_not_ah(v, "handicap_3way") is False
    assert gve.pivot_not_ah(v, "asian_handicap") is False


def test_verifier_empty_ah_considered_proves_nothing():
    # Batch drivers recorded an empty list even when AH lines
    # were offered, so empty is unauditable, never proof.
    v = {"pivoted": True, "pivot_record": {"ah_considered": []}}
    assert gve.pivot_not_ah(v, "halves") is True


def test_verifier_missing_record_still_flags():
    assert gve.pivot_not_ah({"pivoted": True}, "halves") is True
    assert gve.pivot_not_ah({"pivoted": False}, "halves") is False


def test_batch_pivot_audit_and_fallback_guards():
    # Batch drivers 1 to 3: ah_considered must match AH outcomes
    # like "Home (-0.5)", never the bare side name, and the
    # fallback pool must carry the same value floor batch 5 uses,
    # so a longshot draw cannot win on edge alone.
    for name in ("analyse_batch1.py", "analyse_batch2.py",
                 "analyse_batch3.py"):
        src = open(os.path.join(FILES, name)).read()
        assert 'c["outcome"] == dom' not in src, name
        assert "PIVOT_FALLBACK_VALUE_FLOOR" in src, name


def test_batch4_and_batch6_pivot_audit_guards():
    # R15: same exact outcome bug R9 fixed in batch drivers 1 to 3.
    # Batch 4 built ah_considered with an exact match, so it stayed
    # empty for outcomes like "Home (-0.5)". Batch 6 built its whole
    # dominant side AH pool that way, so no AH line could qualify
    # and ah_considered stayed empty too. Both files are read as
    # text only here, never imported or executed.
    for name in ("analyse_batch4.py", "analyze_batch6.py"):
        src = open(os.path.join(FILES, name)).read()
        assert 'c["outcome"] == dom' not in src, name
        assert "c['outcome'] == dom" not in src, name
        assert "PIVOT_FALLBACK_VALUE_FLOOR" in src, name
    src4 = open(os.path.join(FILES, "analyse_batch4.py")).read()
    assert 'c["outcome"].startswith(dom)' in src4
    src6 = open(os.path.join(FILES, "analyze_batch6.py")).read()
    assert "c['outcome'].startswith(dom)" in src6
