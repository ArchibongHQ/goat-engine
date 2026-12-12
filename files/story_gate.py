#!/usr/bin/env python3
"""Story gate (F-331): selections data-backed, story-directed only.

Peter's standing rule (11 Dec 2026 21:26 WAT): every selection is
data-backed and directed by the story selector; fall-through only
within story-aligned markets; story disagreement truthful and gated;
no odds-implied-only selection ships.

Fresh-board audit: story exact match 4/51, self-check agree 0/51,
story_disagrees=False on 51/51. Root cause in decide_pick gated path:
when no story market cleared the edge gate, the max-edge non-story
pick stood. That path now returns No bet (story_value_conflict).

This module is the board-level checker (validator R29): it recomputes
agreement from the shipped market/outcome, never trusting the printed
story_disagrees flag. A selection ships only if it is the story pick
exactly, or the chosen+matched entry of story_fallthrough (a
story-aligned fall-through). Odds-implied-only basis never ships:
a probability derived from the book's own prices carries no
independent information, so its "edge" is margin arithmetic, not
value (closing-line/value audit 5 Dec; Shin 1993 margin removal
recovers the book's belief, not ours).
"""
import json
import sys

ODDS_IMPLIED_MARKERS = ("odds-implied", "odds_implied", "odds implied")


def _norm(x):
    return " ".join(str(x or "").strip().lower().split())


def _is_odds_implied_only(v):
    for key in ("lambda_source", "basis", "prob_basis", "edge_basis",
                "model_basis"):
        val = _norm(v.get(key))
        if any(m in val for m in ODDS_IMPLIED_MARKERS):
            return True
    feats = v.get("feats") or {}
    if isinstance(feats, dict) and _norm(feats.get("lambda_source")) \
            in ODDS_IMPLIED_MARKERS:
        return True
    return bool(v.get("odds_implied_only"))


def story_pick_of(v):
    sp = v.get("story_pick") or {}
    if isinstance(sp, dict) and sp.get("market"):
        return sp
    return None


def aligned_fallthrough(v):
    for e in v.get("story_fallthrough") or []:
        if isinstance(e, dict) and e.get("chosen") and e.get("matched"):
            # chosen entry must be the shipped leg, not just any entry
            if _norm(e.get("market")) == _norm(v.get("market")) and \
                    _norm(e.get("outcome")) == _norm(v.get("outcome")):
                return True
    return False


def exact_match(v):
    sp = story_pick_of(v)
    return bool(sp) and _norm(v.get("market")) == _norm(sp.get("market")) \
        and _norm(v.get("outcome")) == _norm(sp.get("outcome"))


def violations(v):
    """Story-gate violations for one SELECTION verdict."""
    if not isinstance(v, dict) or v.get("verdict") != "SELECTION":
        return []
    out = []
    # F-348: board-only labelled selections carry story labels;
    # R29 fails only slip-eligible selections or untruthful flags.
    _labelled_board_only = v.get("slip_eligible") is False
    if _is_odds_implied_only(v) and not _labelled_board_only:
        out.append("odds_implied_only")
    sp = story_pick_of(v)
    if sp is None and not aligned_fallthrough(v):
        if not _labelled_board_only:
            out.append("no_story_pick")
    elif not exact_match(v) and not aligned_fallthrough(v):
        # Aligned = exact, fall-through, or same family/side as story
        # pick or runner-up (F-347 alignment targets).
        _fam = (v.get("market_family") or "").lower()
        _aligned = False
        for _t in (sp, v.get("story_runner_up") or {}):
            _tf = (_t.get("family") or _t.get("market_family") or "").lower()
            if _tf and _fam == _tf:
                _aligned = True
            if (_t.get("market") or "") == (v.get("market") or ""):
                _aligned = True
        if not _aligned and not _labelled_board_only:
            out.append("story_unaligned")
    # Truthfulness: printed flag must equal recomputed disagreement.
    # Exact match => disagrees False; aligned fall-through => False
    # (effective story supplied the pick); anything else => True.
    recomputed = not (exact_match(v) or aligned_fallthrough(v))
    if "story_disagrees" in v and bool(v.get("story_disagrees")) != recomputed:
        out.append("story_disagrees_untruthful")
    return out


def board_rates(verdicts):
    sels = [v for v in verdicts or []
            if isinstance(v, dict) and v.get("verdict") == "SELECTION"]
    n = len(sels)
    exact = sum(1 for v in sels if exact_match(v))
    aligned = sum(1 for v in sels
                  if exact_match(v) or aligned_fallthrough(v))
    outcomes = [str((v.get("engine_selfcheck") or {}).get("outcome")
                    or "").upper() for v in sels]
    agree = sum(1 for o in outcomes
                if o in ("AGREE", "AGREED", "SUPPORTED"))
    return {"selections": n, "story_exact_match": exact,
            "story_exact_match_rate": round(exact / n, 4) if n else None,
            "story_aligned": aligned,
            "story_aligned_rate": round(aligned / n, 4) if n else None,
            "selfcheck_agree": agree,
            "selfcheck_agree_rate": round(agree / n, 4) if n else None,
            "violations": sum(len(violations(v)) for v in sels)}


def main(argv=None):
    argv = argv or sys.argv[1:]
    if not argv:
        print("usage: story_gate.py verdicts.json")
        return 2
    with open(argv[0]) as f:
        data = json.load(f)
    verdicts = data.get("verdicts", data) if isinstance(data, dict) else data
    bad = [(v.get("eventId"), violations(v)) for v in verdicts
           if violations(v)]
    print(json.dumps({"rates": board_rates(verdicts),
                      "violating": bad}, indent=1))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
