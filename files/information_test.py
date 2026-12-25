#!/usr/bin/env python3
"""P0-2 incremental-information test (live measurement, 14 Dec 2026).

Question: does the engine know anything the closing price does not?

On resolved (decisive W/L) picks with a closing market group, fit a
logit opinion pool

    logit(p_pool) = w * logit(p_engine) + (1 - w) * logit(p_market)

where p_market is the proportionally de-vigged closing probability of
the picked outcome (full closing market group, partition markets only)
and p_engine is the board's stated win probability (raw_prob, falling
back to confidence).  w = 0 means the engine adds nothing to the price;
w = 1 means the price adds nothing to the engine.

Reported, overall and stratified by league tier (top5 / mid / obscure)
and by market family:

  * w-hat with a day-clustered bootstrap CI, with and without a
    Beta(3, 7) prior (mean 0.3 -- the prior the audit flagged as
    pulling w away from 0, so both fits are always printed);
  * paired Brier and log-loss differences, engine minus market, with
    day-clustered bootstrap CIs (R12 primary: upper bound < 0);
  * Murphy REL / RES / UNC decomposition per family (engine + market);
  * CLV (log form) mean and coverage, unpooled per tier (R12
    secondary: coverage >= 80% before CLV may support any claim);
  * ROI with a day-clustered CI -- reported, NEVER a gate (R12).

Live wiring: morning_scoring.py regenerates the report after each
morning scoring and publishes information_test.json/.md into the
scored run folder and today's board folder; build_report.py prints
the panel (w-hat, paired diffs, per-tier CLV coverage, claims
narrowing) in the board header.  It changes no selection, weight or
slip -- it publishes what the evidence proves and narrows claims
to match.  Reads run folders (scores.json +
closing_odds/<date>.jsonl) read-only.

Honesty rules baked in:
  * Pushes / half results are excluded from probability scores
    (p_engine is the no-push conditional win probability); they are
    counted, never silently dropped.
  * Markets whose closing outcomes do not partition the outcome space
    (goal bounds, excluded-goals ranges, double chance as a raw trio)
    cannot be proportionally de-vigged.  Double chance is derived
    from the de-vigged closing 1X2 triple; the rest are excluded from
    the primary test and counted by family.  A sensitivity run with
    raw implied closing probability (1 / closing odds, margin still
    in) covers every matched pick and is labelled as biased in the
    market's favour for short prices.
  * League tier is a name heuristic (see league_tier): the pick rows
    carry no country field.  Unknown leagues fall to "obscure".
  * Days are the bootstrap cluster: picks on one board share the
    day's model state, data outages and grading population.
"""

import argparse
import collections
import gzip
import json
import math
import os
import random
import re
import sys

EPS = 1e-9
PRIOR_ALPHA, PRIOR_BETA = 3.0, 7.0  # mean 0.3, strength 10
OVERROUND_MIN, OVERROUND_MAX = 1.001, 1.30
R12_MIN_DAYS, R12_MIN_PICKS, R12_CLV_COVERAGE = 7, 3000, 0.80

TOP5_LEAGUES = {"Premier League", "LaLiga", "Bundesliga", "Serie A",
                "Ligue 1"}
MID_LEAGUES = {
    # Big-five second tiers + major first tiers / UEFA senior cups.
    "Championship", "Serie B", "LaLiga 2", "Ligue 2", "2. Bundesliga",
    "Eredivisie", "Primeira Liga", "Super Lig", "Premiership",
    "UEFA Champions League", "UEFA Europa League",
    "UEFA Conference League", "MLS", "Brasileirao Serie A",
    "Liga MX", "Primeira Divisao", "Pro League", "Super League",
    "Superliga", "Allsvenskan", "Eliteserien", "Ekstraklasa",
    "Super League 1", "HNL", "Fortuna Liga", "Bundesliga, Women",
    "FA Cup", "Copa del Rey", "Coppa Italia", "DFB Pokal",
    "Coupe de France", "EFL Cup",
}
# Name collisions are real ("Super League" / "Superliga" / "Pro League"
# exist in several countries); without a country field these names are
# classified mid and the report says so.  Everything else: obscure.


def league_tier(league):
    name = (league or "").strip()
    if name in TOP5_LEAGUES:
        return "top5"
    if name in MID_LEAGUES:
        return "mid"
    return "obscure"


def _clip(p):
    return min(1.0 - EPS, max(EPS, float(p)))


def _logit(p):
    p = _clip(p)
    return math.log(p / (1.0 - p))


def _sigmoid(x):
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-x))
    e = math.exp(x)
    return e / (1.0 + e)


# ---------------------------------------------------------------- pool fit

def _pool_nll(rows, w, prior=False):
    """Mean log-loss of the logit pool at weight w (+ prior penalty)."""
    total = 0.0
    for r in rows:
        p = _sigmoid(r["_lm"] + w * r["_d"])
        total += -(math.log(p) if r["y"] else math.log(1.0 - p))
    nll = total / len(rows)
    if prior:
        wc = min(1.0 - 1e-6, max(1e-6, w))
        nll += (-(PRIOR_ALPHA - 1.0) * math.log(wc)
                - (PRIOR_BETA - 1.0) * math.log(1.0 - wc)) / len(rows)
    return nll


def _pool_grad_hess(data, w, prior=False):
    """Gradient/Hessian of mean NLL. data = [(logit_mkt, d, y), ...]."""
    g = h = 0.0
    for lm, d, y in data:
        p = _sigmoid(lm + w * d)
        g += (p - y) * d
        h += p * (1.0 - p) * d * d
    n = len(data)
    g, h = g / n, h / n
    if prior:
        wc = min(1.0 - 1e-6, max(1e-6, w))
        g += (-(PRIOR_ALPHA - 1.0) / wc
              + (PRIOR_BETA - 1.0) / (1.0 - wc)) / n
        h += ((PRIOR_ALPHA - 1.0) / wc ** 2
              + (PRIOR_BETA - 1.0) / (1.0 - wc) ** 2) / n
    return g, h


def fit_w(rows, prior=False):
    """w-hat in [0, 1]: safeguarded Newton on the convex objective.

    Boundary solutions are returned exactly (0.0 / 1.0), as in the
    Pitcan null this test mirrors.
    """
    if not rows:
        return None
    data = [(r["_lm"], r["_d"], r["y"]) for r in rows]
    if not prior:
        if _pool_grad_hess(data, 0.0)[0] >= 0:
            return 0.0
        if _pool_grad_hess(data, 1.0)[0] <= 0:
            return 1.0
    lo, hi, w = 0.0, 1.0, 0.3 if prior else 0.5
    for _ in range(50):
        g, h = _pool_grad_hess(data, w, prior)
        if g > 0:
            hi = w
        else:
            lo = w
        step = w - g / h if h > 0 else (lo + hi) / 2.0
        w_next = step if lo < step < hi else (lo + hi) / 2.0
        if abs(w_next - w) < 1e-9:
            w = w_next
            break
        w = w_next
    return min(1.0, max(0.0, w))


def _prepare(rows):
    for r in rows:
        r["_lm"] = _logit(r["p_market"])
        r["_d"] = _logit(r["p_engine"]) - r["_lm"]
    return rows


# ------------------------------------------------------------- bootstrap

def _day_groups(rows):
    days = collections.defaultdict(list)
    for r in rows:
        days[r["date"]].append(r)
    return [days[d] for d in sorted(days)]


def _ci(values):
    if not values:
        return (None, None)
    s = sorted(values)
    return (s[int(0.025 * (len(s) - 1))], s[int(0.975 * (len(s) - 1))])


def cluster_bootstrap(rows, stat, resamples=1000, seed=7):
    """Day-clustered bootstrap CI for stat(rows) -> float."""
    groups = _day_groups(rows)
    if len(groups) < 2 or not rows:
        return (None, None)
    rng = random.Random(seed)
    vals = []
    for _ in range(resamples):
        sample = []
        for _ in range(len(groups)):
            sample.extend(groups[rng.randrange(len(groups))])
        v = stat(sample)
        if v is not None and math.isfinite(v):
            vals.append(v)
    return _ci(vals)


def _mean_diff(rows, key_engine, key_market):
    return (sum(r[key_engine] - r[key_market] for r in rows) / len(rows)
            if rows else None)


# ---------------------------------------------------------------- scores

def brier(p, y):
    return (p - y) ** 2


def logloss(p, y):
    p = _clip(p)
    return -(math.log(p) if y else math.log(1.0 - p))


def murphy(rows, p_key, bins=10):
    """Murphy decomposition: Brier = REL - RES + UNC (exact identity
    when each bin is scored at its mean forecast)."""
    if not rows:
        return None
    n = len(rows)
    base = sum(r["y"] for r in rows) / n
    unc = base * (1.0 - base)
    groups = collections.defaultdict(list)
    for r in rows:
        groups[min(bins - 1, int(_clip(r[p_key]) * bins))].append(r)
    rel = res = brier_binned = 0.0
    for g in groups.values():
        f = sum(r[p_key] for r in g) / len(g)
        o = sum(r["y"] for r in g) / len(g)
        rel += len(g) / n * (f - o) ** 2
        res += len(g) / n * (o - base) ** 2
        brier_binned += sum((f - r["y"]) ** 2 for r in g) / n
    return {"n": n, "base_rate": base, "rel": rel, "res": res,
            "unc": unc, "brier_binned": brier_binned,
            "brier": sum(brier(r[p_key], r["y"]) for r in rows) / n,
            "identity_gap": abs((rel - res + unc) - brier_binned)}


def summarise(rows, resamples=1000, seed=7, with_w=True):
    """Full P0-2 summary block for one population of rows."""
    if not rows:
        return {"n": 0}
    _prepare(rows)
    for r in rows:
        r["_b_e"] = brier(r["p_engine"], r["y"])
        r["_b_m"] = brier(r["p_market"], r["y"])
        r["_l_e"] = logloss(r["p_engine"], r["y"])
        r["_l_m"] = logloss(r["p_market"], r["y"])
    out = {
        "n": len(rows),
        "days": len({r["date"] for r in rows}),
        "hit_rate": sum(r["y"] for r in rows) / len(rows),
        "mean_p_engine": sum(r["p_engine"] for r in rows) / len(rows),
        "mean_p_market": sum(r["p_market"] for r in rows) / len(rows),
        "brier_engine": sum(r["_b_e"] for r in rows) / len(rows),
        "brier_market": sum(r["_b_m"] for r in rows) / len(rows),
        "logloss_engine": sum(r["_l_e"] for r in rows) / len(rows),
        "logloss_market": sum(r["_l_m"] for r in rows) / len(rows),
    }
    out["brier_diff"] = out["brier_engine"] - out["brier_market"]
    out["logloss_diff"] = out["logloss_engine"] - out["logloss_market"]
    out["brier_diff_ci"] = cluster_bootstrap(
        rows, lambda s: _mean_diff(s, "_b_e", "_b_m"), resamples, seed)
    out["logloss_diff_ci"] = cluster_bootstrap(
        rows, lambda s: _mean_diff(s, "_l_e", "_l_m"), resamples, seed + 1)
    if with_w:
        out["w_hat"] = fit_w(rows)
        out["w_hat_prior"] = fit_w(rows, prior=True)
        out["w_ci"] = cluster_bootstrap(
            rows, lambda s: fit_w(s), resamples, seed + 2)
        out["w_ci_prior"] = cluster_bootstrap(
            rows, lambda s: fit_w(s, prior=True), resamples, seed + 3)
    # CLV + ROI (secondary / never-a-gate respectively).
    clv = [r["clv_log"] for r in rows if r.get("clv_log") is not None]
    out["clv_n"] = len(clv)
    out["clv_coverage"] = len(clv) / len(rows)
    out["clv_mean_log"] = sum(clv) / len(clv) if clv else None
    roi_rows = [r for r in rows if r.get("profit_units") is not None]
    if roi_rows:
        out["roi"] = (sum(r["profit_units"] for r in roi_rows)
                      / len(roi_rows))
        out["roi_ci"] = cluster_bootstrap(
            roi_rows,
            lambda s: sum(r["profit_units"] for r in s) / len(s),
            resamples, seed + 4)
    out["murphy_engine"] = murphy(rows, "p_engine")
    out["murphy_market"] = murphy(rows, "p_market")
    return out


# ---------------------------------------------------------------- loader

_EVENT_RE = re.compile(r'"eventId":\s*"(sr:match:\d+)"')


def _open_maybe_gz(path):
    if path.endswith(".gz"):
        return gzip.open(path, "rt", encoding="utf-8", errors="replace")
    return open(path, encoding="utf-8", errors="replace")


def _closing_snapshots(run_dir, date, wanted):
    """Closing market snapshots for wanted (eventId, market) pairs.

    Returns {(eventId, market, specifier): {seen_at: {outcome: odds}}}
    keeping only pre-kickoff rows.  Streams the jsonl so the 200MB+
    full-capture days never load whole.
    """
    snaps = {}
    path = os.path.join(run_dir, "closing_odds", date + ".jsonl")
    if not os.path.exists(path):
        path += ".gz"
    if not os.path.exists(path):
        return snaps
    wanted_events = {e for e, _ in wanted}
    with _open_maybe_gz(path) as fh:
        for line in fh:
            m = _EVENT_RE.search(line)
            if not m or m.group(1) not in wanted_events:
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if (e["eventId"], e.get("market")) not in wanted:
                continue
            seen, ko = e.get("seen_at"), e.get("kickoff_utc")
            if not seen or not ko or seen >= ko:
                continue
            odds = e.get("odds_closing")
            if not odds or float(odds) <= 1.0:
                continue
            key = (e["eventId"], e.get("market"),
                   str(e.get("specifier") or ""))
            by_seen = snaps.setdefault(key, {})
            by_seen.setdefault(seen, {})[
                str(e.get("outcome") or "").strip()] = float(odds)
    return snaps



def _merge_closing_prices(snaps, run_dir, wanted):
    """Merge closing_prices.json(.gz) snapshots into snaps (fallback
    source for days whose jsonl capture is thin).  Files over 32MB
    are skipped: those days carry the full jsonl capture already."""
    for name in ("closing_prices.json", "closing_prices.json.gz"):
        path = os.path.join(run_dir, name)
        if not os.path.exists(path) or os.path.getsize(path) > 32_000_000:
            continue
        try:
            with _open_maybe_gz(path) as fh:
                prices = (json.load(fh).get("prices") or {})
        except (OSError, ValueError):
            return
        for event_id, entries in prices.items():
            for e in entries or []:
                if (event_id, e.get("market")) not in wanted:
                    continue
                seen, ko = e.get("retrieved_at"), e.get("kickoff_utc")
                odds = e.get("odds")
                if not seen or not ko or seen >= ko or not odds \
                        or float(odds) <= 1.0:
                    continue
                key = (event_id, e.get("market"),
                       str(e.get("specifier") or ""))
                snaps.setdefault(key, {}).setdefault(seen, {})[
                    str(e.get("outcome") or "").strip()] = float(odds)
        return


def _devigged(snaps, event_id, market, specifier, outcome):
    """(p_market, closing_odds, overround, why_not) for one pick.

    Latest snapshot containing the picked outcome; proportional devig
    over that snapshot's outcome group, partition markets only.
    """
    cands = [(seen, g) for seen, g in
             snaps.get((event_id, market, specifier), {}).items()
             if outcome in g]
    if not cands:
        return None, None, None, "no_closing_group"
    cands.sort(key=lambda t: t[0])
    closing_odds = cands[-1][1][outcome]
    # Latest snapshot whose group actually partitions (a later
    # singleton tick must not destroy an earlier complete close).
    for _seen, group in reversed(cands):
        if len(group) < 2:
            continue
        overround = sum(1.0 / o for o in group.values())
        if OVERROUND_MIN <= overround <= OVERROUND_MAX:
            return ((1.0 / group[outcome]) / overround,
                    group[outcome], overround, None)
    group = cands[-1][1]
    if len(group) < 2:
        return None, closing_odds, None, "closing_group_singleton"
    overround = sum(1.0 / o for o in group.values())
    return None, closing_odds, overround, "non_partition_market"


_FAMILY_BY_MARKET = {
    "1X2": "1x2", "Over/Under": "totals", "GG/NG": "btts",
    "Double Chance": "double_chance", "Draw No Bet": "draw_no_bet",
    "Handicap": "asian_handicap", "Home O/U": "team_totals",
    "Away O/U": "team_totals", "Goal Bounds": "goal_bounds",
    "Both Halves Under X.5": "both_halves",
    "Home Team Total Corners": "corners",
    "Away Team Total Corners": "corners",
    "1st Half - Over/Under": "halves", "2nd Half - Total": "halves",
}

_DC_MAP = {"Home or Draw": ("Home", "Draw"),
           "Draw or Away": ("Draw", "Away"),
           "Home or Away": ("Home", "Away")}


def _dc_from_1x2(snaps, event_id, outcome):
    """Double-chance fair probability from the devigged 1X2 triple."""
    parts = _DC_MAP.get(outcome)
    if not parts:
        return None, None, "dc_outcome_unknown"
    best = None
    for seen, group in snaps.get((event_id, "1X2", ""), {}).items():
        if all(k in group for k in ("Home", "Draw", "Away")) \
                and (best is None or seen > best[0]):
            best = (seen, group)
    if best is None:
        # Fallback: de-vig the DC trio itself.  Fair DC probabilities
        # sum to 2 (each 1X2 outcome sits in two DC outcomes), so
        # p = 2 * implied / sum(implied) under proportional margin.
        trio = None
        for seen, group in snaps.get((event_id, "Double Chance", ""),
                                     {}).items():
            if outcome in group and len(group) == 3 \
                    and (trio is None or seen > trio[0]):
                trio = (seen, group)
        if trio is not None:
            implied = {k: 1.0 / o for k, o in trio[1].items()}
            total = sum(implied.values())
            if 2.0 < total < 2.6:
                return 2.0 * implied[outcome] / total, total, None
        return None, None, "no_closing_1x2_for_dc"
    group = best[1]
    overround = sum(1.0 / group[k] for k in ("Home", "Draw", "Away"))
    if not (OVERROUND_MIN <= overround <= OVERROUND_MAX):
        return None, overround, "non_partition_market"
    p = sum((1.0 / group[k]) / overround for k in parts)
    return p, overround, None


def load_rows(runs_root, dates=None):
    """Resolved picks joined to de-vigged closing probabilities.

    Returns (rows, audit).  Rows carry p_market=None when no valid
    devig exists; the caller decides the population, the audit counts
    every exclusion reason.
    """
    rows, audit = [], collections.Counter()
    if dates is None:
        dates = sorted(d for d in os.listdir(runs_root)
                       if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d))
    for date in dates:
        run_dir = os.path.join(runs_root, date)
        scores_path = os.path.join(run_dir, "scores.json")
        if not os.path.exists(scores_path):
            audit["days_without_scores"] += 1
            continue
        with open(scores_path) as fh:
            picks = json.load(fh).get("picks") or []
        decisive = []
        for p in picks:
            grade = (p.get("grade") or {}).get("outcome")
            audit["picks_total"] += 1
            if grade in ("W", "L"):
                decisive.append(p)
            else:
                audit["excluded_grade_" + str(grade)] += 1
        wanted = {(p["eventId"], p.get("market")) for p in decisive}
        wanted |= {(p["eventId"], "1X2") for p in decisive
                   if p.get("market") == "Double Chance"}
        snaps = _closing_snapshots(run_dir, date, wanted)
        _merge_closing_prices(snaps, run_dir, wanted)
        for p in decisive:
            raw = p.get("raw_prob")
            conf = p.get("confidence")
            if raw is not None:
                p_engine, p_src = float(raw) / 100.0, "raw_prob"
            elif conf is not None:
                p_engine, p_src = float(conf) / 100.0, "confidence"
                audit["p_engine_from_confidence"] += 1
            else:
                audit["excluded_no_engine_prob"] += 1
                continue
            if not (0.0 < p_engine < 1.0):
                audit["excluded_engine_prob_out_of_range"] += 1
                continue
            spec = str(p.get("specifier") or "")
            outcome = str(p.get("outcome") or "").strip()
            if p.get("market") == "Double Chance":
                p_market, overround, why = _dc_from_1x2(
                    snaps, p["eventId"], outcome)
                _, closing_odds, _, _ = _devigged(
                    snaps, p["eventId"], p.get("market"), spec, outcome)
            else:
                p_market, closing_odds, overround, why = _devigged(
                    snaps, p["eventId"], p.get("market"), spec, outcome)
            if why:
                audit["no_devig_" + why] += 1
                audit["no_devig_family_" + str(p.get("market_family") or _FAMILY_BY_MARKET.get(p.get("market"), "unknown"))] += 1
            clv = p.get("clv") or {}
            if closing_odds is None and clv.get("clv") == "available":
                closing_odds = clv.get("closing_odds")
            odds_taken = p.get("odds")
            clv_log = (math.log(float(odds_taken) / float(closing_odds))
                       if odds_taken and closing_odds else None)
            rows.append({
                "date": date, "eventId": p["eventId"],
                "y": 1 if (p["grade"]["outcome"] == "W") else 0,
                # Printed confidence c_hat (fraction), kept distinct
                # from p_engine: the frozen Venn-Abers bins key on it.
                "confidence": (float(conf) / 100.0
                               if conf is not None else None),
                "p_engine": p_engine, "p_engine_source": p_src,
                "p_market": p_market,
                "p_market_raw_implied": (1.0 / closing_odds
                                         if closing_odds else None),
                "closing_odds": closing_odds, "odds_taken": odds_taken,
                "overround": overround,
                "family": p.get("market_family")
                or _FAMILY_BY_MARKET.get(p.get("market"), "unknown"),
                "league": p.get("league"),
                "tier": league_tier(p.get("league")),
                "clv_log": clv_log,
                "profit_units": (p.get("grade") or {}).get("profit_units"),
                "labelled": bool(p.get("labelled")),
                "in_slip": bool(p.get("in_slip")),
            })
            audit["decisive_rows"] += 1
            if p_market is not None:
                audit["rows_with_devigged_close"] += 1
    return rows, dict(audit)


# ---------------------------------------------------------------- report

def _fmt(x, nd=4):
    return "n/a" if x is None else f"{x:.{nd}f}"


def _fmt_ci(ci, nd=4):
    if not ci or ci[0] is None:
        return "n/a"
    return f"[{ci[0]:.{nd}f}, {ci[1]:.{nd}f}]"


def _finite(value):
    return isinstance(value, (int, float)) \
        and not isinstance(value, bool) and math.isfinite(value)


def _count_ok(value, minimum):
    return _finite(value) and float(value).is_integer() \
        and value >= minimum


def _ci_ok(ci):
    return isinstance(ci, (list, tuple)) and len(ci) == 2 \
        and _finite(ci[0]) and _finite(ci[1]) and ci[0] <= ci[1]


def promotion_bars_met(days=None, paired_picks=None, w_ci=None,
                       brier_diff_ci=None, logloss_diff_ci=None,
                       clv_coverage=None, family_share=None):
    """Item 10 bars for any forecasting-edge claim. Returns
    (met, unmet) with each unmet bar named; missing fails closed.

    Slice F BLOCK fix (16 Dec 2026): bool/str/NaN/inf never pass,
    counts are whole numbers, CIs are ordered finite pairs, CLV
    coverage and family share are shares in [0, 1] with the R12
    family-share cap (<=35%) enforced, not just registered."""
    unmet = []
    if not _count_ok(days, R12_MIN_DAYS):
        unmet.append("scored days %r < %d" % (days, R12_MIN_DAYS))
    if not _count_ok(paired_picks, R12_MIN_PICKS):
        unmet.append("paired picks %r < %d"
                     % (paired_picks, R12_MIN_PICKS))
    if not _ci_ok(w_ci) or w_ci[0] <= 0:
        unmet.append("w-hat CI does not exclude 0")
    for name, ci in (("Brier", brier_diff_ci),
                     ("log-loss", logloss_diff_ci)):
        if not _ci_ok(ci) or ci[1] >= 0:
            unmet.append("paired %s interval upper bound not < 0" % name)
    if not _finite(clv_coverage) \
            or not R12_CLV_COVERAGE <= clv_coverage <= 1.0:
        unmet.append("CLV coverage %r < %.0f%%"
                     % (clv_coverage, R12_CLV_COVERAGE * 100))
    if not _finite(family_share) or not 0.0 <= family_share <= 0.35:
        unmet.append("family share %r > 35%% or unrecorded"
                     % (family_share,))
    return (not unmet, unmet)

def claims_recommendation(block, tier):
    """Per-tier claims language the evidence can carry.  No live claim
    is changed by this tool; this is the recommendation for approval."""
    tier_name = {"top5": "Top five leagues",
                 "mid": "Middle leagues",
                 "obscure": "Less covered leagues"}.get(tier, tier)
    if not block or block.get("n", 0) < 100:
        return (f"{tier_name}: the pick count is too small to "
                "say anything, so no forecasting edge claim "
                "is made for this tier.")
    w_lo = (block.get("w_ci") or (None, None))[0]
    b_hi = (block.get("brier_diff_ci") or (None, None))[1]
    l_hi = (block.get("logloss_diff_ci") or (None, None))[1]
    if w_lo is not None and w_lo > 0 and b_hi is not None and b_hi < 0 \
            and l_hi is not None and l_hi < 0:
        return (f"{tier_name}: the engine adds information "
                "beyond the closing price, because the learned "
                "engine weight confidence interval excludes "
                "zero and the paired scores beat the market. "
                "An edge claim for this tier is supportable "
                "once the sample size requirements are met.")
    return (f"{tier_name}: no proven information beyond the "
            "closing price, because the learned engine weight "
            "confidence interval includes zero, or the paired "
            "score confidence interval does not exclude zero "
            "in the engine's favour, or both. Narrow the "
            "claims and do not claim a forecasting edge in "
            "this tier.")


def build_report(rows, audit, resamples=1000, seed=7):
    primary = [r for r in rows if r["p_market"] is not None]
    report = {"audit": audit, "n_primary": len(primary),
              "days_primary": len({r["date"] for r in primary}),
              "r12_bars": {"min_days": R12_MIN_DAYS,
                           "min_paired_picks": R12_MIN_PICKS,
                           "clv_coverage_min": R12_CLV_COVERAGE,
                           "days_met": len({r["date"] for r in primary})
                           >= R12_MIN_DAYS,
                           "picks_met": len(primary) >= R12_MIN_PICKS}}
    report["overall"] = summarise(primary, resamples, seed)
    report["by_tier"] = {}
    for tier in ("top5", "mid", "obscure"):
        sub = [r for r in primary if r["tier"] == tier]
        report["by_tier"][tier] = summarise(sub, resamples, seed)
    report["by_family"] = {}
    for fam in sorted({r["family"] for r in primary}):
        sub = [r for r in primary if r["family"] == fam]
        # w per family only where the fit is not pure noise.
        report["by_family"][fam] = summarise(
            sub, max(200, resamples // 2), seed, with_w=len(sub) >= 100)
    # Venn-Abers eligibility counter (P3-2, bins frozen 14 Dec 2026):
    # over ALL decisive settled rows, not only the de-vigged-close
    # primary subset — calibration needs (printed confidence, outcome),
    # and tying the count to closing-price availability would bias it.
    # Record-only; eligibility licenses no promotion.
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import venn_abers_bins
    counter = venn_abers_bins.eligibility_counter(rows)
    report["venn_abers"] = counter
    for fam, entry in counter["families"].items():
        if fam in report["by_family"]:
            report["by_family"][fam]["venn_abers"] = entry
    # Sensitivity: raw implied close (margin in), every matched pick.
    sens = []
    for r in rows:
        if r.get("p_market_raw_implied") is not None:
            s = dict(r)
            s["p_market"] = r["p_market_raw_implied"]
            sens.append(s)
    report["sensitivity_raw_implied"] = summarise(sens, resamples, seed)
    def _clv_cov(sub_rows):
        if not sub_rows:
            return None
        return (sum(1 for r in sub_rows if r.get("clv_log") is not None)
                / len(sub_rows))
    report["clv_coverage_decisive"] = _clv_cov(rows)
    report["clv_coverage_decisive_by_tier"] = {
        t: _clv_cov([r for r in rows if r["tier"] == t])
        for t in ("top5", "mid", "obscure")}
    report["n_decisive_by_tier"] = {
        t: sum(1 for r in rows if r["tier"] == t)
        for t in ("top5", "mid", "obscure")}
    # Flat fields for board consumers (slice B P0 section).
    # Item 10: passed/status are computed from the bars, never
    # hardcoded; unmet bars are named so the board cannot claim
    # more than the sample proves.
    overall = report["overall"]
    _fam_ns = [e.get("n") for e in report["by_family"].values()
               if isinstance(e, dict)]
    family_share = (max(_fam_ns) / len(primary)
                    if primary and _fam_ns
                    and all(_count_ok(n, 0) for n in _fam_ns)
                    and sum(_fam_ns) == len(primary) else None)
    report["family_share"] = family_share
    met, unmet = promotion_bars_met(
        days=report["days_primary"], paired_picks=len(primary),
        w_ci=overall.get("w_ci"),
        brier_diff_ci=overall.get("brier_diff_ci"),
        logloss_diff_ci=overall.get("logloss_diff_ci"),
        clv_coverage=report["clv_coverage_decisive"],
        family_share=family_share)
    report["r12_bars"].update({
        "clv_met": not any(u.startswith("CLV") for u in unmet),
        "interval_met": not any("interval" in u or "w-hat" in u
                                for u in unmet),
        "family_share_met": not any(u.startswith("family share")
                                    for u in unmet),
        "unmet": unmet})
    report["w_hat"] = overall.get("w_hat")
    report["passed"] = met
    report["status"] = (
        "passed: all promotion bars clear (7 scored days, 3000 "
        "paired picks, paired intervals, CLV coverage); an edge "
        "claim still needs its claimed tier/family bars in "
        "claims_policy" if met else
        "not passed: " + "; ".join(unmet)
        + "; no forecasting-edge claim in any tier")
    report["claims_recommendation"] = {
        tier: claims_recommendation(report["by_tier"][tier], tier)
        for tier in ("top5", "mid", "obscure")}
    return report


def render_markdown(report, generated_note=""):
    a, o = report["audit"], report["overall"]
    lines = ["# P0-2 incremental-information test", ""]
    if generated_note:
        lines += [generated_note, ""]
    lines += [
        "Published on the board (P0-2, live 14 Dec 2026). No selection, "
        "weight or slip is changed by this test; claims are narrowed "
        "to what it proves, per tier below.", "",
        "## Population and coverage", "",
        f"- Picks in scores.json: {a.get('picks_total', 0)}; decisive "
        f"(W/L): {a.get('decisive_rows', 0)}; with de-vigged closing "
        f"probability (primary): {report['n_primary']} over "
        f"{report['days_primary']} days.",
        f"- Excluded grades: " + ", ".join(
            f"{k.replace('excluded_grade_', '')}={v}" for k, v
            in sorted(a.items()) if k.startswith("excluded_grade_")),
        f"- No valid devig: " + ", ".join(
            f"{k.replace('no_devig_', '')}={v}" for k, v in sorted(a.items())
            if k.startswith("no_devig_")
            and not k.startswith("no_devig_family_")),
        f"- No-devig by family: " + ", ".join(
            f"{k.replace('no_devig_family_', '')}={v}" for k, v
            in sorted(a.items()) if k.startswith("no_devig_family_")),
        f"- p_engine from confidence (raw_prob missing): "
        f"{a.get('p_engine_from_confidence', 0)}",
        f"- R12 sample bars: >= {R12_MIN_DAYS} days "
        f"({'met' if report['r12_bars']['days_met'] else 'NOT met'}), "
        f">= {R12_MIN_PICKS} paired picks "
        f"({'met' if report['r12_bars']['picks_met'] else 'NOT met'}). "
        "Until both are met this is a measurement, not a promotion "
        "or claims verdict.", "",
        "## Overall (primary: de-vigged close)", "",
        f"- n={o['n']}, days={o['days']}, hit rate "
        f"{_fmt(o['hit_rate'], 3)}, mean p_engine "
        f"{_fmt(o['mean_p_engine'], 3)}, mean p_market "
        f"{_fmt(o['mean_p_market'], 3)}",
        f"- w-hat (no prior) = {_fmt(o['w_hat'], 3)}, day-clustered "
        f"95% CI {_fmt_ci(o['w_ci'], 3)}",
        f"- w-hat (Beta(3,7) prior, mean 0.3) = "
        f"{_fmt(o['w_hat_prior'], 3)}, CI {_fmt_ci(o['w_ci_prior'], 3)}",
        f"- Brier engine {_fmt(o['brier_engine'])} vs market "
        f"{_fmt(o['brier_market'])}; paired diff {_fmt(o['brier_diff'])} "
        f"CI {_fmt_ci(o['brier_diff_ci'])} (R12 primary: upper < 0)",
        f"- Log-loss engine {_fmt(o['logloss_engine'])} vs market "
        f"{_fmt(o['logloss_market'])}; paired diff "
        f"{_fmt(o['logloss_diff'])} CI {_fmt_ci(o['logloss_diff_ci'])}",
        f"- CLV log mean {_fmt(o['clv_mean_log'])} on {o['clv_n']} "
        f"primary rows; CLV coverage vs all decisive picks "
        f"{_fmt(report.get('clv_coverage_decisive'), 3)} "
        f"(R12 secondary needs >= {R12_CLV_COVERAGE}, unpooled per "
        f"tier: " + ", ".join(
            f"{t} {_fmt((report.get('clv_coverage_decisive_by_tier') or {}).get(t), 3)}"
            for t in ("top5", "mid", "obscure")) + ")",
        f"- ROI {_fmt(o.get('roi'), 3)} CI {_fmt_ci(o.get('roi_ci'), 3)} "
        "-- reported only, never a gate (R12)", "",
        "## By league tier (unpooled)", "",
        "| tier | n | days | w-hat | w CI | w prior | Brier diff | "
        "Brier CI | logloss diff | CLV cov (decisive) | CLV mean | ROI CI |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for tier in ("top5", "mid", "obscure"):
        b = report["by_tier"][tier]
        if not b.get("n"):
            lines.append(f"| {tier} | 0 | - | - | - | - | - | - | - | "
                         "- | - | - |")
            continue
        lines.append(
            f"| {tier} | {b['n']} | {b['days']} | {_fmt(b['w_hat'], 3)} "
            f"| {_fmt_ci(b['w_ci'], 3)} | {_fmt(b['w_hat_prior'], 3)} "
            f"| {_fmt(b['brier_diff'])} | {_fmt_ci(b['brier_diff_ci'])} "
            f"| {_fmt(b['logloss_diff'])} | "
            f"{_fmt((report.get('clv_coverage_decisive_by_tier') or {}).get(tier, b['clv_coverage']), 3)} "
            f"| {_fmt(b['clv_mean_log'])} | {_fmt_ci(b.get('roi_ci'), 3)} |")
    lines += ["", "## By market family", "",
              "| family | n | w-hat | Brier eng | Brier mkt | diff | "
              "diff CI | REL eng | RES eng | UNC | REL mkt | RES mkt |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for fam, b in report["by_family"].items():
        me, mm = b["murphy_engine"], b["murphy_market"]
        lines.append(
            f"| {fam} | {b['n']} | {_fmt(b.get('w_hat'), 3)} "
            f"| {_fmt(b['brier_engine'])} | {_fmt(b['brier_market'])} "
            f"| {_fmt(b['brier_diff'])} | {_fmt_ci(b['brier_diff_ci'])} "
            f"| {_fmt(me['rel'])} | {_fmt(me['res'])} | {_fmt(me['unc'])} "
            f"| {_fmt(mm['rel'])} | {_fmt(mm['res'])} |")
    s = report["sensitivity_raw_implied"]
    lines += ["", "## Sensitivity: raw implied close (margin still in)",
              "",
              f"n={s['n']}, w-hat {_fmt(s['w_hat'], 3)} CI "
              f"{_fmt_ci(s['w_ci'], 3)}, Brier diff "
              f"{_fmt(s['brier_diff'])} CI {_fmt_ci(s['brier_diff_ci'])}. "
              "This population includes non-partition families; the "
              "market probability is overstated by the margin, so it "
              "is a bound, not the primary test.", "",
              "## Claims narrowing (published on the board)", ""]
    for tier in ("top5", "mid", "obscure"):
        lines.append("- " + report["claims_recommendation"][tier])
    lines += ["", "## Method and gaps", "",
              "- Logit opinion pool; w fitted by log-loss; day-clustered "
              "bootstrap CIs (days resampled with replacement).",
              "- p_market: proportional devig of the full closing "
              "market group (latest pre-kickoff snapshot); double "
              "chance derived from the de-vigged 1X2 triple; "
              "non-partition markets (goal bounds, excluded goals) "
              "excluded from primary and counted above.",
              "- League tier is a league-name heuristic (no country "
              "field on pick rows); ambiguous names (Super League, "
              "Superliga, Pro League) sit in mid; unknown = obscure.",
              "- Grading population differs by day in scores.json "
              "(some days headline picks only, some all selections); "
              "day clustering does not remove that selection "
              "difference -- read tier/family splits with it in mind.",
              "- Closing reference is the SportyBet close (soft, "
              "same feed), not a sharp close; beating it is necessary, "
              "not sufficient, evidence of edge.", ""]
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--runs-root",
                    default=os.path.expanduser("~/workspace/daily-runs"))
    ap.add_argument("--dates", nargs="*", default=None)
    ap.add_argument("--resamples", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out-json", default=None)
    ap.add_argument("--out-md", default=None)
    args = ap.parse_args(argv)
    rows, audit = load_rows(args.runs_root, args.dates)
    report = build_report(rows, audit, args.resamples, args.seed)
    md = render_markdown(report)
    if args.out_json:
        with open(args.out_json, "w") as fh:
            json.dump(report, fh, indent=1, default=str)
    if args.out_md:
        with open(args.out_md, "w") as fh:
            fh.write(md)
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
