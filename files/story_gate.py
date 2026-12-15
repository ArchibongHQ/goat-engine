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
story_disagrees flag. ONE aligned definition (F-351), identical for
the flag, the gate label and the R29 rate: aligned iff the shipped
leg is the story pick exactly, or the chosen+matched entry of
story_fallthrough AND on the same side as the story pick.
Family-only (same family, different line/outcome, no chosen
fall-through record) and opposite-side fall-throughs are unaligned
and carry the story_unaligned label/penalty (C-plus: labels rank,
never block). Odds-implied-only basis never ships:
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
    # Early-pass verdicts carry the story record nested as
    # story_verdict (build_early_analysis attach step) with no
    # top-level story_pick. The pick exists, so the truthful label
    # for a different shipped line is story_unaligned, never
    # no_story_pick (15 Dec 2026 early board: story Away Team Total
    # Corners Over 2.5, shipped Over 3.5).
    sv = v.get("story_verdict") or {}
    if isinstance(sv, dict):
        sp = sv.get("story_pick") or {}
        if isinstance(sp, dict) and sp.get("market"):
            return sp
    return None



_SIDE_TOKENS = ("home", "away", "over", "under", "yes", "no")


def side_of(outcome):
    """Primary side token of an outcome, or None.

    Home/Away win over the rest (\"Home Team Or Over\" is a home
    leg); a double-chance outcome naming both sides has no single
    side and returns None, so it is never judged opposite."""
    text = " " + _norm(outcome) + " "
    home, away = " home " in text, " away " in text
    if home and away:
        return None
    if home:
        return "home"
    if away:
        return "away"
    for tok in ("over", "under", "yes", "no"):
        if " %s " % tok in text or text.strip() == tok:
            return tok
    return None


_OPPOSITE = {"home": "away", "away": "home", "over": "under",
             "under": "over", "yes": "no", "no": "yes"}


def same_side(outcome_a, outcome_b):
    """False only when both outcomes name a side and they oppose."""
    a, b = side_of(outcome_a), side_of(outcome_b)
    if a is None or b is None:
        return True
    return _OPPOSITE.get(a) != b


def exact_match(v):
    sp = story_pick_of(v)
    return bool(sp) and _norm(v.get("market")) == _norm(sp.get("market")) \
        and _norm(v.get("outcome")) == _norm(sp.get("outcome"))


def aligned_fallthrough(v):
    """Chosen+matched fall-through entry IS the shipped leg and is
    on the same side as the story pick (F-351 single definition)."""
    sp = story_pick_of(v)
    for e in v.get("story_fallthrough") or []:
        if isinstance(e, dict) and e.get("chosen") and e.get("matched"):
            if _norm(e.get("market")) == _norm(v.get("market")) and \
                    _norm(e.get("outcome")) == _norm(v.get("outcome")):
                if sp is None or same_side(sp.get("outcome"),
                                           v.get("outcome")):
                    return True
    return False


def is_aligned(v):
    """The single aligned definition: exact, or same-side chosen
    fall-through. Family-only and opposite-side are unaligned."""
    return exact_match(v) or aligned_fallthrough(v)


def violations(v):
    """Story-gate labels for one SELECTION verdict (C-plus: labels
    rank by penalty, never block assignment)."""
    if not isinstance(v, dict) or v.get("verdict") != "SELECTION":
        return []
    out = []
    if _is_odds_implied_only(v):
        out.append("odds_implied_only")
    sp = story_pick_of(v)
    if sp is None and not aligned_fallthrough(v):
        out.append("no_story_pick")
    elif not is_aligned(v):
        out.append("story_unaligned")
    # Truthfulness: printed flags must equal the recomputed single
    # definition (disagrees = not aligned; fallthrough flag =
    # fallthrough-only, aligned and not exact, so exact +
    # fallthrough-only = aligned and the counts reconcile).
    if "story_disagrees" in v and \
            bool(v.get("story_disagrees")) != (not is_aligned(v)):
        out.append("story_disagrees_untruthful")
    if "story_aligned_fallthrough" in v and \
            bool(v.get("story_aligned_fallthrough")) != \
            (aligned_fallthrough(v) and not exact_match(v)):
        out.append("story_disagrees_untruthful")
    return list(dict.fromkeys(out))


def board_rates(verdicts):
    """Delegate story/pivot counts to metric_definitions.story_rates,
    the single source; only self-check/violations are added here."""
    import metric_definitions
    rates = metric_definitions.story_rates(verdicts, aligned_fn=is_aligned)
    sels = [v for v in verdicts or []
            if isinstance(v, dict) and v.get("verdict") == "SELECTION"]
    n = rates["selections"]
    outcomes = [str((v.get("engine_selfcheck") or {}).get("outcome")
                    or "").upper() for v in sels]
    agree = sum(1 for o in outcomes
                if o in ("AGREE", "AGREED", "SUPPORTED"))
    rates.update({
        "selfcheck_agree": agree,
        "selfcheck_agree_rate": round(agree / n, 4) if n else None,
        "violations": sum(len(violations(v)) for v in sels)})
    return rates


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
