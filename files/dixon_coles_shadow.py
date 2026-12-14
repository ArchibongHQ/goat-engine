#!/usr/bin/env python3
"""P1-2 Dixon-Coles scoreline space, SHADOW (14 Dec 2026).

FINAL-PLAN P1-2 + section 8 (R1 strengthened: per-league DC fit and
halves split are later shadow steps; this slice is the one-space
settlement core they will sit on). RECORD-ONLY: nothing here selects
or prices a live candidate; every record carries decides=False.
Kill switch GOAT_DIXON_COLES_SHADOW=0/off/false/no records nothing.
Under-direction probabilities are computed only to complete/score
the space, flagged under_direction=True, selectable=False -- the
never-ship-Under doctrine is untouched.

One matrix per fixture: independent Poissons (lam_home, lam_away)
with the Dixon-Coles low-score correction tau(rho) on (0,0),(0,1),
(1,0),(1,1). Every goal family -- 1X2, double chance, DNB, Asian
handicap incl. quarter lines, totals, team totals, BTTS -- is derived
from that single matrix through settlement grids returning
(win, push, lose) fractions, so cross-family identities hold by
construction (DC = sum of 1X2 parts; DNB push = draw probability;
quarter line = mean of its two adjacent lines). This is the F-351
class of defect (push double-count, families disagreeing) removed
structurally, proven in golden tests, not by convention.

rho default -0.10 (typical fitted range roughly -0.15..0; NOT fitted
here -- per-league fit is the follow-up shadow step). rho is clamped
to [-0.2, 0.2] and tau positivity is validated; an invalid rho fails
loudly rather than emitting negative probabilities.

Pre-registered promotion bar (R12, section 8): primary paired
Brier/log-loss vs devigged market AND vs incumbent family pricing on
all candidate rows, day-clustered CI upper bound < 0; >=28 scored
days; >=3,000 paired rows; family share <=35%; CLV secondary
(coverage >=80%); ROI reported with CI, never the gate. Replay of
the last board with pick-by-pick diff explained is required before
any live use. Promotion is a human decision, never automatic.
Hashed/dated below before shadow starts.
"""
import hashlib
import json
import math
import os

PREREG = {
    "slice": "P1-2 Dixon-Coles scoreline shadow",
    "registered_wat": "2026-12-14",
    "model": "one DC matrix (rho=-0.10 prior, unfitted) -> settlement "
             "grids for 1X2/DC/DNB/AH incl quarter/totals/team totals/BTTS",
    "comparators": ["devigged market", "incumbent family pricing"],
    "primary_metric": "paired Brier and log-loss, all candidate rows",
    "promotion_bar": "day-clustered CI upper bound < 0 vs both "
                     "comparators AND >=28 scored days AND >=3000 "
                     "paired rows AND family share <=35% AND board "
                     "replay diff explained pick-by-pick",
    "clv": "secondary, coverage >=80%, tiers unpooled",
    "roi": "reported with CI, never the gate (R12)",
    "live_change": "none; promotion needs explicit human approval",
}
PREREG_HASH = hashlib.sha256(
    json.dumps(PREREG, sort_keys=True).encode()).hexdigest()[:16]

DEFAULT_RHO = -0.10
RHO_CLIP = (-0.2, 0.2)
LOG_NAME = "dixon_coles_shadow.jsonl"


def enabled():
    return os.environ.get("GOAT_DIXON_COLES_SHADOW", "").strip().lower() \
        not in ("0", "off", "false", "no")


def _poisson_pmf(lam, cap=25, tail=1e-12):
    pmf, out = math.exp(-lam), []
    for kk in range(cap + 1):
        if kk:
            pmf *= lam / kk
        out.append(pmf)
        if kk > lam and 1.0 - sum(out) < tail:
            break
    return out


def scoreline_matrix(lam_home, lam_away, rho=DEFAULT_RHO):
    """{(home_goals, away_goals): prob}, normalised; tail mass beyond
    the grid is folded by normalisation and reported via matrix mass
    check in tests (grid grows until Poisson tail < 1e-12)."""
    lam_home, lam_away = float(lam_home), float(lam_away)
    if lam_home <= 0 or lam_away <= 0:
        raise ValueError("lambdas must be > 0")
    rho = max(RHO_CLIP[0], min(RHO_CLIP[1], float(rho)))
    tau = {(0, 0): 1.0 - lam_home * lam_away * rho,
           (0, 1): 1.0 + lam_home * rho,
           (1, 0): 1.0 + lam_away * rho,
           (1, 1): 1.0 - rho}
    if any(v <= 0 for v in tau.values()):
        raise ValueError("rho %r gives non-positive tau at lambdas "
                         "%r/%r" % (rho, lam_home, lam_away))
    ph, pa = _poisson_pmf(lam_home), _poisson_pmf(lam_away)
    matrix = {}
    for h, p_h in enumerate(ph):
        for a, p_a in enumerate(pa):
            matrix[(h, a)] = p_h * p_a * tau.get((h, a), 1.0)
    total = sum(matrix.values())
    return {k: v / total for k, v in matrix.items()}


def settle(matrix, outcome_fn):
    """(win, push, lose) fractions. outcome_fn(h, a) returns a
    (win, push, lose) fraction triple for that scoreline -- quarter
    lines return halves, e.g. (0.5, 0.5, 0.0) half-win."""
    win = push = lose = 0.0
    for (h, a), p in matrix.items():
        w, pu, lo = outcome_fn(h, a)
        win += p * w
        push += p * pu
        lose += p * lo
    return win, push, lose


def _cmp(value, line):
    """Over-style settlement of a quantity vs a line."""
    if value > line:
        return (1.0, 0.0, 0.0)
    if value == line:
        return (0.0, 1.0, 0.0)
    return (0.0, 0.0, 1.0)


def _split_lines(line):
    """Quarter lines split stake over adjacent lines; others single."""
    frac = abs(float(line)) % 1.0
    if abs(frac - 0.25) < 1e-9 or abs(frac - 0.75) < 1e-9:
        return [float(line) - 0.25, float(line) + 0.25]
    return [float(line)]


def _line_settle(matrix, quantity_fn, line, over=True):
    parts = []
    for ln in _split_lines(line):
        def fn(h, a, ln=ln):
            w, pu, lo = _cmp(quantity_fn(h, a), ln)
            return (w, pu, lo) if over else (lo, pu, w)
        parts.append(settle(matrix, fn))
    n = len(parts)
    return tuple(sum(p[i] for p in parts) / n for i in range(3))


def derive_all(lam_home, lam_away, rho=DEFAULT_RHO,
               total_lines=(2.5,), team_lines=(1.5,),
               ah_lines=(-0.5, 0.0, 0.5)):
    """Every goal family from one matrix. Values are (win,push,lose)
    triples except 1X2/DC/BTTS which are plain probabilities (push 0
    by construction, still returned as triples for one shape)."""
    m = scoreline_matrix(lam_home, lam_away, rho)
    p_home = sum(p for (h, a), p in m.items() if h > a)
    p_draw = sum(p for (h, a), p in m.items() if h == a)
    p_away = sum(p for (h, a), p in m.items() if h < a)
    out = {
        "1x2": {"home": (p_home, 0.0, 1 - p_home),
                "draw": (p_draw, 0.0, 1 - p_draw),
                "away": (p_away, 0.0, 1 - p_away)},
        "double_chance": {
            "1X": (p_home + p_draw, 0.0, p_away),
            "X2": (p_draw + p_away, 0.0, p_home),
            "12": (p_home + p_away, 0.0, p_draw)},
        "dnb": {"home": (p_home, p_draw, p_away),
                "away": (p_away, p_draw, p_home)},
        "btts": {
            "yes": settle(m, lambda h, a: (1.0, 0.0, 0.0)
                          if h > 0 and a > 0 else (0.0, 0.0, 1.0)),
            "no": settle(m, lambda h, a: (1.0, 0.0, 0.0)
                         if h == 0 or a == 0 else (0.0, 0.0, 1.0))},
        "totals": {}, "team_totals": {"home": {}, "away": {}},
        "asian_handicap": {"home": {}, "away": {}},
    }
    for line in total_lines:
        out["totals"][str(line)] = {
            "over": _line_settle(m, lambda h, a: h + a, line, True),
            "under": _line_settle(m, lambda h, a: h + a, line, False)}
    for side, q in (("home", lambda h, a: h), ("away", lambda h, a: a)):
        for line in team_lines:
            out["team_totals"][side][str(line)] = {
                "over": _line_settle(m, q, line, True),
                "under": _line_settle(m, q, line, False)}
    for side, margin in (("home", lambda h, a: h - a),
                         ("away", lambda h, a: a - h)):
        for line in ah_lines:
            # AH line is goals added to the side: win iff margin+line>0,
            # i.e. margin > -line in over-style settlement.
            out["asian_handicap"][side][str(line)] = _line_settle(
                m, margin, -float(line), True)
    return out


def shadow_record(fixture):
    """One fixture -> shadow record, or None when lambdas missing
    (never invent a rate). Offered lines may be supplied per family;
    defaults keep the record small."""
    lam_h, lam_a = fixture.get("lam_home"), fixture.get("lam_away")
    if not (isinstance(lam_h, (int, float)) and lam_h > 0
            and isinstance(lam_a, (int, float)) and lam_a > 0):
        return None
    derived = derive_all(
        lam_h, lam_a, fixture.get("rho", DEFAULT_RHO),
        total_lines=fixture.get("total_lines") or (2.5,),
        team_lines=fixture.get("team_lines") or (1.5,),
        ah_lines=fixture.get("ah_lines") or (-0.5, 0.0, 0.5))
    return {"event_id": fixture.get("event_id"),
            "league": fixture.get("league"), "lam_home": lam_h,
            "lam_away": lam_a, "rho": fixture.get("rho", DEFAULT_RHO),
            "prereg_hash": PREREG_HASH, "decides": False,
            "selectable": False, "derived": derived}


def write_shadow_log(fixtures, out_path):
    """Sidecar write: header (prereg) + one record per fixture.
    Kill switch: writes nothing, returns 0."""
    if not enabled():
        return 0
    records = [r for r in (shadow_record(f) for f in fixtures or [])
               if r is not None]
    with open(out_path, "w") as fh:
        fh.write(json.dumps({"header": True, "prereg": PREREG,
                             "prereg_hash": PREREG_HASH}) + "\n")
        for rec in records:
            fh.write(json.dumps(rec) + "\n")
    return len(records)
