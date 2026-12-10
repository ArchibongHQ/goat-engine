#!/usr/bin/env python3
"""coherence_check.py — F9: market-coherence check (Week 3).

Every market for one fixture is derived from ONE score matrix
(lh, la, rho) — the F6 matrix (model_core.match_probabilities) — or
checked against it. Two violation classes:
  C1 — a published pick the grid CONTRADICTS (D-61 revision, Dec
       2026): either the grid prices the pick at or below the
       odds-implied probability (no edge by the grid's own numbers),
       or, for binary markets (Over/Under, BTTS), the grid
       probability is below 50% — i.e. the grid favours the exact
       opposite of the pick. The old modal-outcome rule is gone: a
       1X2 pick is NOT a violation merely because another outcome is
       more likely. A value pick on an underdog is coherent with the
       grid when the grid itself prices it above the odds-implied
       probability; without odds a 1X2 pick cannot be judged on edge
       and is not flagged.
  C2 — two published views on one fixture whose full-time scoreline
       win-sets are DISJOINT (e.g. Over 2.5 {h+a>=3} and a 0-0 view
       {(0,0)}). Pure logic on (market, outcome, specifier); needs
       no probabilities and no matrix.
Half-level and corners markets have no full-time scoreline set and
are unmappable, never violations. The checker is matrix-agnostic: it
takes (lh, la, rho) + picks, so it works whether the F6 flag is ON
(ensemble lambdas) or OFF (book-derived lambdas). Screen on the
fresh 8 Dec board: C1 0, C2 0 (46 comparable pairs), C3 0
(18 fixtures in >1 slip leg, all identical legs). Full record:
week3/f9/LANDING-RECORD-F9.md. D-61 re-screen on the fresh 9+10 Dec
boards under the revised C1 (Dec 2026): C1 14 on 9 Dec + 2 on 10
Dec — all 16 are prong (a) flags on short-odds picks (odds
1.08–1.75) whose edge exists only after margin removal and
calibration; the grid's raw numbers do not support them. The two
old-rule violations (Benkovski, Xelaju) are non-violations under the
revised rule. C2 unchanged (4 on 9 Dec, 0 on 10 Dec).
"""
import re

import model_core as _mc

MAX_GOALS = 10


def _over_under(outcome, spec):
    m = re.search(r"total=([\d.]+)", spec or "")
    if not outcome or not m:
        return None
    line = float(m.group(1))
    if outcome.startswith("Over"):
        return lambda h, a: h + a > line
    if outcome.startswith("Under"):
        return lambda h, a: h + a < line
    return None


def scoreline_pred(market, outcome, spec):
    """Full-time scoreline win-set predicate for a pick, or None when
    the market has no full-time scoreline set (half-level, corners,
    both-halves). (h, a) range 0..MAX_GOALS."""
    if market == "1X2":
        if outcome == "Home":
            return lambda h, a: h > a
        if outcome == "Draw":
            return lambda h, a: h == a
        if outcome == "Away":
            return lambda h, a: h < a
        return None
    if market == "Double Chance":
        if outcome == "Home or Draw":
            return lambda h, a: h >= a
        if outcome == "Draw or Away":
            return lambda h, a: h <= a
        if outcome == "Home or Away":
            return lambda h, a: h != a
        return None
    if market in ("Draw No Bet", "DNB"):
        if outcome == "Home":
            return lambda h, a: h > a
        if outcome == "Away":
            return lambda h, a: h < a
        return None
    if market == "Over/Under":
        return _over_under(outcome, spec)
    if market in ("GG/NG", "BTTS"):
        if outcome == "Yes":
            return lambda h, a: h >= 1 and a >= 1
        if outcome == "No":
            return lambda h, a: h == 0 or a == 0
        return None
    if market in ("Home O/U", "Away O/U"):
        m = re.search(r"total=([\d.]+)", spec or "")
        if not m or not (outcome or "").startswith("Over"):
            return None
        line = float(m.group(1))
        if market == "Home O/U":
            return lambda h, a: h > line
        return lambda h, a: a > line
    if market == "Goal Bounds":
        m = re.search(r"(\d+)\s*-\s*(\d+)", outcome or "")
        if not m:
            return None
        lo, hi = int(m.group(1)), int(m.group(2))
        return lambda h, a: lo <= h + a <= hi
    if market in ("Away Team Or Over X.5", "Draw Or Over X.5",
                  "Home Team Or Over X.5"):
        m = re.search(r"total=([\d.]+)", spec or "")
        if not m:
            return None
        line = float(m.group(1))
        if market.startswith("Away Team Or Over"):
            return lambda h, a: a > line or h + a > line
        if market.startswith("Draw Or Over"):
            return lambda h, a: h == a or h + a > line
        return lambda h, a: h > line or h + a > line
    if market == "Handicap":
        m = re.search(r"(Home|Away) \(\+?(-?[\d.]+)\)", outcome or "")
        if m:
            side, line = m.group(1), float(m.group(2))
            if side == "Home":
                return lambda h, a: h + line > a
            return lambda h, a: a + line > h
        m = re.search(r"(Home|Away) \((\d+):(\d+)\)", outcome or "")
        if m:
            side, x, y = m.group(1), int(m.group(2)), int(m.group(3))
            if side == "Home":
                return lambda h, a: h + x > a + y
            return lambda h, a: a + y > h + x
        return None
    if market == "Correct Score":
        m = re.search(r"(\d+)\s*-\s*(\d+)", outcome or "")
        if not m:
            return None
        sh, sa = int(m.group(1)), int(m.group(2))
        return lambda h, a: h == sh and a == sa
    return None


def _disjoint(p, q):
    for h in range(MAX_GOALS + 1):
        for a in range(MAX_GOALS + 1):
            if p(h, a) and q(h, a):
                return False
    return True


def derive_from_grid(lh, la, rho):
    """Every market's model probability from the ONE (lh, la, rho)
    grid. Under stays internal-only per rule 17 (returned with its
    flag, never a selection)."""
    mp = _mc.match_probabilities(lh, la, rho=rho)
    return {
        "p_home": mp["p_home"], "p_draw": mp["p_draw"],
        "p_away": mp["p_away"],
        "p_over_1_5": mp["p_over_1_5"],
        "p_over_2_5": mp["p_over_2_5"],
        "p_btts_yes": mp["p_btts_yes"],
        "p_0_0": mp["p_0_0"], "p_1_0": mp["p_1_0"],
        "p_0_1": mp["p_0_1"], "p_1_1": mp["p_1_1"],
        "p_under_2_5_internal": mp["p_under_2_5_internal"],
        "under_2_5_is_internal_only": True,
    }


def check_views(picks):
    """C2 only: picks = [(source, market, outcome, specifier), ...].
    Returns [(source_a, pick_a, source_b, pick_b), ...] for every
    pair whose scoreline sets are disjoint. No matrix needed."""
    preds = []
    for (src, market, outcome, spec) in picks:
        p = scoreline_pred(market, outcome, spec)
        if p is not None:
            preds.append((src, (market, outcome, spec), p))
    out = []
    for i in range(len(preds)):
        for j in range(i + 1, len(preds)):
            (s1, pk1, p1), (s2, pk2, p2) = preds[i], preds[j]
            if s1 != s2 and _disjoint(p1, p2):
                out.append((s1, pk1, s2, pk2))
    return out


def check_fixture(lh, la, rho, picks):
    """C1 + C2 for one fixture. picks = [(source, market, outcome,
    specifier, grid_key), ...] or [(source, market, outcome,
    specifier, grid_key, odds), ...] where grid_key names the
    market's probability in derive_from_grid (e.g. "p_over_2_5") or
    is None for markets the grid does not price (halves, corners),
    and odds is the offered decimal odds for the pick (None when
    unknown). 5-tuples keep working: odds defaults to None.

    C1 flags a pick ONLY when the grid contradicts it:
      (a) no edge by the grid's own numbers — odds given and the grid
          probability is at or below the odds-implied probability
          (grid_prob <= 1/odds); or
      (b) direction contradicted — for binary markets (Over/Under,
          BTTS) the grid probability is below 50%, i.e. the grid
          favours the exact opposite of the pick.
    A 1X2 pick is never flagged for not being the modal outcome. A
    Correct Score pick is a single scoreline out of 121, so a
    probability below 50% is not a contradiction for it — it is
    judged on (a) only, when odds are given. Without odds a pick
    that needs the edge test cannot be judged and is not flagged.
    Returns {"c1": [...], "c2": [...]}; each C1 entry is
    (source, pick, grid_prob)."""
    grid = derive_from_grid(lh, la, rho)
    c1 = []
    for pick in picks:
        src, market, outcome, spec, key = pick[:5]
        odds = pick[5] if len(pick) > 5 else None
        if key is None:
            continue
        prob = grid.get(key)
        if prob is None:
            continue
        if odds is not None and odds > 0 and prob <= 1.0 / odds:
            c1.append((src, (market, outcome, spec), prob))
        elif market in ("Over/Under", "GG/NG", "BTTS") and prob < 0.5:
            c1.append((src, (market, outcome, spec), prob))
    c2 = check_views([(s, m, o, sp) for (s, m, o, sp, _k, *_o) in picks])
    return {"c1": c1, "c2": c2}
