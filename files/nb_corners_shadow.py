#!/usr/bin/env python3
"""P1-1 NB corners shadow (14 Dec 2026, FINAL-PLAN P1-1 + section 8).

RECORD-ONLY. Corners flag GOAT_BATCHC_CORNERS_NB stays OFF; nothing
here selects, prices a live candidate, or ships an Under. Every row
carries decides=False / selectable=False by construction. Kill switch
GOAT_NB_CORNERS_SHADOW=0/off/false/no records nothing.

Delta over corners_pricing.py (which already prices Over lines with a
single global variance ratio, refit 1.35, flag OFF): dispersion is
fitted PER LEAGUE with partial pooling toward the prior ratio 1.19
(Yip et al. 2021 measured 1.1856), and ALL offered lines -- home team,
away team, total; Over and Under -- are priced from ONE probability
space per fixture so the families cannot disagree. Under probabilities
exist only to complete/score the space; under_direction=True and
selectable=False always (never-ship-Under is live doctrine).

One space: home ~ NB(mu_h, VR), away ~ NB(mu_a, VR) with var=mu*VR.
Both share p=1/VR, so under independence total ~ NB(mu_h+mu_a, VR)
exactly (NB sums at common p). Independence is a stated assumption;
the shadow log records mu/VR per row so a correlated refit can be
re-scored from the log alone.

Partial pooling: league VR_hat = sample var/mean of observed counts;
pooled VR = (n*VR_hat + K*PRIOR)/(n+K), K=30 pseudo-matches, clipped
[1.0, 2.0]. Small leagues stay near the prior; no league gets a wild
dispersion from a handful of matches. VR<=1 collapses to Poisson.

Pre-registered promotion bar (R12, section 8 -- supersedes the weaker
>=7-day ROI/CLV bar in P1-1 text): primary paired Brier/log-loss vs
Poisson AND vs devigged market on all candidate rows, day-clustered
CI upper bound < 0; >=28 scored days; >=3,000 paired rows; family
share <=35%; CLV secondary (coverage >=80%); ROI reported with CI,
never the gate. Clearing it still needs explicit human approval and
the corners flag decision. Hashed/dated below before shadow starts.
"""
import hashlib
import json
import math
import os

PREREG = {
    "slice": "P1-1 NB corners shadow",
    "registered_wat": "2026-12-14",
    "model": "NB per league, VR partial-pooled to prior 1.19 (K=30), "
             "one space for home/away/total, all offered lines",
    "comparators": ["Poisson same mu", "devigged market"],
    "primary_metric": "paired Brier and log-loss vs Poisson and vs "
                      "devigged market, all candidate rows",
    "promotion_bar": "day-clustered CI upper bound < 0 vs both "
                     "comparators AND >=28 scored days AND >=3000 "
                     "paired rows AND family share <=35%",
    "clv": "secondary, coverage >=80%, tiers unpooled",
    "roi": "reported with CI, never the gate (R12)",
    "live_change": "none; corners flag stays OFF; promotion needs "
                   "explicit human approval",
}
PREREG_HASH = hashlib.sha256(
    json.dumps(PREREG, sort_keys=True).encode()).hexdigest()[:16]

PRIOR_VR = 1.19
POOL_K = 30.0
VR_CLIP = (1.0, 2.0)
LOG_NAME = "nb_corners_shadow.jsonl"
_TOTAL_MARKET = "Corners - Over/Under"
_TEAM_MARKETS = (("home", "Home Team Total Corners"),
                 ("away", "Away Team Total Corners"))


def enabled():
    """Record-only shadow on unless kill switch set. Never enables
    live corners pricing (that flag is separate and stays OFF)."""
    return os.environ.get("GOAT_NB_CORNERS_SHADOW", "").strip().lower() \
        not in ("0", "off", "false", "no")


def _clip_vr(vr):
    return max(VR_CLIP[0], min(VR_CLIP[1], float(vr)))


def pooled_vr(counts, prior=PRIOR_VR, k=POOL_K):
    """Partial-pooled variance ratio from observed counts (one league
    or the global pool). Empty/thin data returns the prior."""
    xs = [float(x) for x in (counts or [])
          if isinstance(x, (int, float)) and x >= 0]
    n = len(xs)
    if n < 2:
        return {"n": n, "mean": xs[0] if xs else None, "vr_raw": None,
                "vr_pooled": _clip_vr(prior)}
    mean = sum(xs) / n
    if mean <= 0:
        return {"n": n, "mean": mean, "vr_raw": None,
                "vr_pooled": _clip_vr(prior)}
    var = sum((x - mean) ** 2 for x in xs) / (n - 1)
    vr_raw = var / mean
    return {"n": n, "mean": mean, "vr_raw": vr_raw,
            "vr_pooled": _clip_vr((n * vr_raw + k * prior) / (n + k))}


def fit_dispersion(counts_by_league, prior=PRIOR_VR, k=POOL_K):
    """{league: pooled_vr(...)} plus '_global' over all counts. The
    global pool is the fallback for a league with no history."""
    out, all_counts = {}, []
    for league, counts in (counts_by_league or {}).items():
        out[league] = pooled_vr(counts, prior, k)
        all_counts.extend(counts or [])
    out["_global"] = pooled_vr(all_counts, prior, k)
    return out


def vr_for_league(fit, league):
    row = (fit or {}).get(league) or (fit or {}).get("_global") or {}
    return _clip_vr(row.get("vr_pooled", PRIOR_VR))


def nb_pmf_list(mu, vr, tail=1e-12, cap=200):
    """[P(X=0)..P(X=K)] for NB(mu, var=mu*vr); vr<=1 is Poisson."""
    mu = float(mu)
    if mu <= 0:
        raise ValueError("mu must be > 0")
    if vr <= 1.0:
        pmf, out = math.exp(-mu), []
        for kk in range(cap + 1):
            if kk:
                pmf *= mu / kk
            out.append(pmf)
            if kk > mu and 1.0 - sum(out) < tail:
                break
        return out
    r, p = mu / (vr - 1.0), 1.0 / vr
    pmf, out = p ** r, []
    for kk in range(cap + 1):
        if kk:
            pmf *= (kk - 1 + r) / kk * (1.0 - p)
        out.append(pmf)
        if kk > mu and 1.0 - sum(out) < tail:
            break
    return out


def line_probs(mu, vr, line):
    """(p_over, p_push, p_under) for one line; sums to 1. Whole lines
    carry push mass P(X==line); half/quarter lines push 0 here (corner
    lines are whole/half in practice; quarter handled by caller split
    if ever offered -- see dixon_coles_shadow settlement)."""
    pmf = nb_pmf_list(mu, vr)
    line = float(line)
    p_over = sum(p for kk, p in enumerate(pmf) if kk > line)
    p_push = pmf[int(line)] if line == int(line) and int(line) < len(pmf) \
        else 0.0
    p_under = max(0.0, 1.0 - p_over - p_push)
    return p_over, p_push, p_under


def _offered_lines(book):
    lines = {}
    for outcome, odds in (book or {}).items():
        parts = str(outcome).rsplit(" ", 1)
        if len(parts) == 2 and parts[0] in ("Over", "Under"):
            try:
                lines.setdefault(float(parts[1]), {})[parts[0]] = odds
            except ValueError:
                continue
    return lines


def price_space(mu_home, mu_away, vr, markets):
    """All offered team/total lines from one space. markets maps the
    SportyBet market names to {outcome: odds}. Returns shadow rows;
    odds carried for later devigged-market scoring, never used to
    decide anything here."""
    mus = {"home": float(mu_home), "away": float(mu_away),
           "total": float(mu_home) + float(mu_away)}
    books = {"total": (markets or {}).get(_TOTAL_MARKET) or {}}
    for side, name in _TEAM_MARKETS:
        books[side] = (markets or {}).get(name) or {}
    rows = []
    for scope in ("home", "away", "total"):
        for line, sides in sorted(_offered_lines(books[scope]).items()):
            p_over, p_push, p_under = line_probs(mus[scope], vr, line)
            q_over, _, q_under = line_probs(mus[scope], 1.0, line)
            for direction, p, q in (("Over", p_over, q_over),
                                    ("Under", p_under, q_under)):
                if direction not in sides:
                    continue
                rows.append({
                    "scope": scope, "line": line, "direction": direction,
                    "mu": mus[scope], "vr": vr, "p": p, "p_push": p_push,
                    "p_poisson": q, "odds": sides[direction],
                    "under_direction": direction == "Under",
                    "decides": False, "selectable": False,
                })
    return rows


def shadow_record(fixture, fit=None):
    """One fixture -> shadow record. fixture: event_id, league,
    mu_home, mu_away, markets. Returns None (recorded reason in
    caller) when mus are missing -- never invent a rate."""
    mu_h, mu_a = fixture.get("mu_home"), fixture.get("mu_away")
    if not (isinstance(mu_h, (int, float)) and mu_h > 0
            and isinstance(mu_a, (int, float)) and mu_a > 0):
        return None
    vr = vr_for_league(fit, fixture.get("league"))
    return {"event_id": fixture.get("event_id"),
            "league": fixture.get("league"), "mu_home": mu_h,
            "mu_away": mu_a, "vr": vr, "prereg_hash": PREREG_HASH,
            "decides": False,
            "rows": price_space(mu_h, mu_a, vr, fixture.get("markets"))}


def evaluate(rows):
    """Held-out sanity: paired Brier/log-loss NB vs Poisson on scored
    rows {p, p_poisson, outcome 0/1} (push rows excluded by caller).
    Returns means and paired differences (NB minus Poisson; negative
    favours NB). This is the evaluator the promotion bar consumes;
    it makes no promotion decision."""
    scored = [r for r in (rows or [])
              if r.get("outcome") in (0, 1)
              and isinstance(r.get("p"), (int, float))
              and isinstance(r.get("p_poisson"), (int, float))]
    if not scored:
        return {"n": 0}

    def scores(key):
        brier = sum((r[key] - r["outcome"]) ** 2 for r in scored) / len(scored)
        ll = -sum(r["outcome"] * math.log(max(r[key], 1e-12))
                  + (1 - r["outcome"]) * math.log(max(1 - r[key], 1e-12))
                  for r in scored) / len(scored)
        return brier, ll

    nb_b, nb_l = scores("p")
    po_b, po_l = scores("p_poisson")
    return {"n": len(scored), "brier_nb": nb_b, "brier_poisson": po_b,
            "logloss_nb": nb_l, "logloss_poisson": po_l,
            "brier_diff": nb_b - po_b, "logloss_diff": nb_l - po_l}


def write_shadow_log(fixtures, out_path, fit=None):
    """Append-free sidecar write: header (prereg) + one record per
    fixture. Kill switch: writes nothing, returns 0."""
    if not enabled():
        return 0
    records = [r for r in (shadow_record(f, fit) for f in fixtures or [])
               if r is not None]
    with open(out_path, "w") as fh:
        fh.write(json.dumps({"header": True, "prereg": PREREG,
                             "prereg_hash": PREREG_HASH}) + "\n")
        for rec in records:
            fh.write(json.dumps(rec) + "\n")
    return len(records)
