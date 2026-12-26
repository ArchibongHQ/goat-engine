"""Selector candidate and outcome identity helpers, extracted in stage nine.

This module carries the calibrated pick confidence reading, the
engine candidate market, edge and raw probability readings, the
pre-story maximum edge choice, and the canonical outcome meaning
check. The story selector loads this module beside itself by
explicit path and re-exports the same objects, so existing callers
keep the same behaviour. The only import is the standard regular
expression module, which the canonical outcome check needs.
"""

import re


def _pick_confidence_pct(leg):
    """Calibrated confidence on the engine's 0-100 scale: the leg's
    combined-score confidence_adj (final_p minus the interim band
    discount) * 100 when the score was computed, else final_p * 100.
    The band discount is the approved interim calibration (plan SS15);
    it is NOT re-fitted here."""
    if not isinstance(leg, dict):
        return 0.0
    score = leg.get("score") or {}
    adj = score.get("confidence_adj")
    if adj is not None:
        return round(float(adj) * 100.0, 1)
    return round(float(leg.get("final_p") or 0.0) * 100.0, 1)

def _candidate_market(cand):
    """Canonical market string of an engine candidate. Accepted candidate
    shape (grounded in the 4 Dec verdicts.json flat verdicts): {"market",
    "outcome", "value_edge" | "calibrated_edge" (points), "raw_prob"
    (0-100)}. "market_name"/"bookAs" and a nested score.edge are accepted
    as fallbacks; p_stats (0-1 fraction) is accepted for raw_prob."""
    if not isinstance(cand, dict):
        return None
    return (cand.get("market") or cand.get("market_name")
            or cand.get("bookAs"))

def _candidate_edge(cand):
    """Calibrated edge (points) of an engine candidate, or None."""
    if not isinstance(cand, dict):
        return None
    for key in ("calibrated_edge", "value_edge", "edge"):
        v = cand.get(key)
        if isinstance(v, (int, float)):
            return float(v)
    score = cand.get("score")
    if isinstance(score, dict):
        v = score.get("edge")
        if isinstance(v, (int, float)):
            return float(v)
    return None

def _candidate_raw_prob(cand):
    """Raw probability (0-100) of an engine candidate, or None. raw_prob
    is the engine's 0-100 scale (verdicts.json); p_stats is a 0-1
    fraction and is scaled x100."""
    if not isinstance(cand, dict):
        return None
    for key in ("raw_prob", "raw"):
        v = cand.get(key)
        if isinstance(v, (int, float)):
            return float(v)
    p = cand.get("p_stats")
    if isinstance(p, (int, float)):
        return float(p) * 100.0
    return None

def _pre_story_max_edge_candidate(engine_candidates):
    """The engine's pre-story max-EDGE candidate: max calibrated edge
    among candidates with raw_prob >= 50% (extended D-c C1). Returns
    (candidate_or_None, n_eligible)."""
    eligible = []
    for cand in engine_candidates or []:
        raw = _candidate_raw_prob(cand)
        edge = _candidate_edge(cand)
        if raw is None or edge is None:
            continue
        if raw >= 50.0:
            eligible.append((edge, cand))
    if not eligible:
        return None, 0
    eligible.sort(key=lambda t: t[0], reverse=True)
    return eligible[0][1], len(eligible)

def _canonical_outcome(outcome):
    """Meaning of an outcome string as a structured tuple (Fix-9,
    D-67): the side / line / set the outcome MEANS, not its wording.
    "Over 2.5", "Over 2.5 goals", "o 2.5" and "Over 2.50" all mean
    ("over", 2.5); "Home", "Home Win" and "1" all mean ("side",
    "home"); "Home or Draw" and "1X" both mean the {home, draw} set;
    "Yes", "GG Yes" and "BTTS Yes" all mean ("yes",); "Away (+1.0)"
    and "Away +1.0" both mean ("ah", "away", 1.0). Anything
    unrecognised canonicalises to its normalised wording (case and
    whitespace folded), so wording-only differences still agree.
    Returns None for a non-string / empty outcome."""
    if not isinstance(outcome, str):
        return None
    s = " ".join(outcome.strip().lower().split())
    if not s:
        return None
    m = re.match(r"^(over|under|o|u)\s+(\d+(?:\.\d+)?)\b", s)
    if m:
        kind = "over" if m.group(1) in ("over", "o") else "under"
        return (kind, float(m.group(2)))
    m = re.match(r"^(home|away)\s*\(?\s*([+-]?\d+(?:\.\d+)?)\s*\)?$", s)
    if m:
        return ("ah", m.group(1), float(m.group(2)))
    if s in ("1x", "12", "x2"):
        return ("dc", frozenset(
            {"1x": ("home", "draw"), "12": ("home", "away"),
             "x2": ("draw", "away")}[s]))
    m = re.match(r"^(home|away|draw)\s*(?:or|/)\s*(home|away|draw)$", s)
    if m and m.group(1) != m.group(2):
        return ("dc", frozenset((m.group(1), m.group(2))))
    side = {"home": "home", "home win": "home", "1": "home",
            "away": "away", "away win": "away", "2": "away",
            "draw": "draw", "x": "draw"}
    if s in side:
        return ("side", side[s])
    if s in ("yes", "gg yes", "btts yes"):
        return ("yes",)
    if s in ("no", "gg no", "btts no"):
        return ("no",)
    if re.match(r"^\d+\s*-\s*\d+$", s):
        return ("range", s.replace(" ", ""))
    if s == "both teams":
        return ("both_teams",)
    return ("text", s)

def _outcomes_agree(a, b):
    """True when two outcome strings mean the same selection (Fix-9,
    D-67): their canonical meanings (see _canonical_outcome) are
    equal. A wording-only difference agrees; a different side, line
    or set does not. False when either side carries no outcome."""
    if a is None or b is None:
        return False
    ca, cb = _canonical_outcome(a), _canonical_outcome(b)
    if ca is None or cb is None:
        return False
    return ca == cb
