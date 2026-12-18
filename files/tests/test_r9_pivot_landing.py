"""R9 line 42 pivot landing (18 Dec 2026).

Pivot doctrine (Peter, 18 Dec 2026 18:45 WAT): never Under or
GG-No; a pivot lands on the best dominant-team market the story
supports, Asian Handicap preferred when it is that market, not by
default. Evidence: 60 of 62 pivots on the shipped 18 Dec board
landed non-handicap. These tests pin that every pivot record names
the AH evidence either way, and that the verifier no longer treats
a non-handicap landing as a miss.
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


def test_verifier_has_no_non_handicap_pivot_flag():
    # A non-handicap landing is the normal case under the 18 Dec
    # doctrine, so the old PIVOT_NOT_AH miss flag is gone. The
    # unauditable-original check stays.
    assert not hasattr(gve, "pivot_not_ah")
    src = open(os.path.join(FILES, "engine",
                            "goal_verifier_evidence.py")).read()
    assert 'flags.append("PIVOT_NOT_AH")' not in src
    assert "PIVOT_UNAUDITABLE" in src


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
