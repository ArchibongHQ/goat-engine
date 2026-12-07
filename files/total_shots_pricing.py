#!/usr/bin/env python3
"""Total Shots pricing — G.O.A.T. workstream H, Total-Shots slice (staging only).

RESOLVED COUNTING RULE (5 Dec 2026 investigation, evidence in FINDING_TOTAL_SHOTS.md):
  Model counts, per team per game: shots on target + shots off target + shots blocked,
  from Sportradar gismo match_statistics, averaged over the last 5 played matches.
  - Identity verified: goal_attempts == SOT + off-target on 498/498 team-matches
    (1 Dec raw cache audit).
  - Timelines agree: timeline (shotontarget + shotofftarget + shotblocked) ==
    stats (goal_attempts + blocked) on 405/418 matches, mean diff +0.09, median 0.00
    (2 Dec raw audit). No fourth shot category exists in either source
    (timeline event types audited: only shotontarget / shotofftarget / shotblocked).
  - The book's implied lambda exceeds the counted shots by median +3.1 shots
    (2 Dec, n=10 fixtures) / +5.0 shots (3 Dec, n=13 fixtures), concentrated in
    home-team lines; against ACTUAL counted post-match shots (n=14) the book is
    -6.39 mean from reality vs the model -2.37, and for home-team shots the model
    is unbiased (+0.31) while the book is -4.01 high. The mismatch is therefore a
    BOOK-SIDE elevation, not a model undercount. There is no counting-rule change
    that makes modelP match bookImp, and none is applied: inflating lambda by
    ~3-5 shots to chase the book would fabricate value.
  - Measured refinements (do not close the gap, recorded honestly):
    venue effect (pooled 2 Dec per-match rows): shots_for at home 13.37 vs away
    12.09 (+1.28; SOT only +0.11 — the venue effect lives in off-target +0.55
    and blocked +0.62). Venue-aware shrunk lambda moves the total median gap
    -0.196 -> -0.171. For/against correction moves it to -0.236 (worse).
    Overdispersion: match-total shots Var/Mean = 1.69 (n=188); NB tail adds
    ~+0.03 to P(Over) at lines near the mean.
  - Consequence: priced off the TRUE count, Total Shots Overs are negative-value
    at book lines (median modelP - bookImp about -0.17 to -0.20 after refinements).
    This module prices them anyway, honestly: candidates are built, edges are
    negative, Overs are in-set (same as corners/cards) but will not be selected
    by value scoring, and Unders stay out (rule 17). The family is therefore
    EVALUATED-NOT-SELECTED-ON-VALUE, not "not priced". If a future board ever
    shows a positive-edge Shots Over (e.g. book line set low on a high-shooting
    fixture), it is eligible on the same terms as any other Over.

INTERFACE (landed 7 Dec 2026, closeout/market-unlock — the Total-Shots
slice): the wide engine (analyze_batch6.py) prices Shots inline beside
the corners loop using the same conventions (Poisson p_over, Over
in-set / Under out by rule 17, dead-record skip, n>=3 quarantine);
this module is the pure-function reference and the verifier arm
(verify_shots_candidate re-derives any driver candidate). The driver
loop mirrors price_shots exactly — if one changes, change both and
re-run test_golden_total_shots.py.
  - Inputs are exactly what the packet already carries: ng_home / ng_away with
  - Inputs are exactly what the packet already carries: ng_home / ng_away with
    total_shots_for_avg + matches_with_data (and, when the enrich adds them,
    optional venue splits under ng_*["shots_venue"] = {"for_home_avg", "for_away_avg",
    "n_home", "n_away"} — used when present, ignored otherwise).
  - No new packet field is required. The for/against correction is NOT applied
    to shots: the packet carries no shots_blocked {for,against}, so a
    for/against lambda would silently drop blocked shots (~3.7/team/game) and
    worsen the gap to -0.48 (measured). Do not add it without the enrich first
    carrying blocked-against.
  - Pure functions only; no driver import, no file I/O, no live calls.

Landed 7 Dec 2026 (closeout/market-unlock). The driver prices Shots
inline; this module is the reference + verifier arm (see INTERFACE).
"""
import math
import re
from math import exp, factorial, lgamma

FAMILY = "cards_shots_fouls_offsides"
TOTAL_MARKET = "Shots Over/Under"
HOME_MARKET = "Home Team Shots Over/Under"
AWAY_MARKET = "Away Team Shots Over/Under"

# Pooled venue means (2 Dec enrichment per_match, 258 team-matches) — shrinkage
# priors for the optional venue-split lambda. Only used when venue splits exist.
VENUE_PRIOR_HOME_FOR = 13.37
VENUE_PRIOR_AWAY_FOR = 12.09
VENUE_SHRINK_K = 3

# Overdispersion measured on 188 recorded match totals: Var/Mean = 1.69.
VAR_OVER_MEAN = 1.69

MIN_SAMPLE = 3  # n>=3 quarantine, rule-23 analogue (same as F2 P5)


def pois(lam, k):
    if lam <= 0:
        return 1.0 if k == 0 else 0.0
    return exp(-lam) * lam ** k / factorial(k)


def p_over_big(lam, line):
    """Poisson P(Over line) with the F2 _p_over_big tail (NOT the shared p_over,
    which caps its sum at k=12 and prices every shots line above 12.5 at 0.0).
    Whole-number lines return win + 0.5*push."""
    if lam is None or lam <= 0:
        return 0.0
    hi = int(lam + 12 * math.sqrt(lam) + 20) + 1
    if abs(line - round(line)) < 1e-9:
        n = int(round(line))
        win = sum(pois(lam, k) for k in range(n + 1, hi))
        return win + 0.5 * pois(lam, n)
    n = int(math.floor(line))
    return sum(pois(lam, k) for k in range(n + 1, hi))


def p_over_nb(lam, line):
    """Negative-binomial P(Over line) at the same mean, with Var/Mean = 1.69
    (measured). Used only as a reported refinement; the primary price is Poisson
    (F2 parity)."""
    if lam is None or lam <= 0:
        return 0.0
    r = lam / (VAR_OVER_MEAN - 1.0)
    p = r / (r + lam)
    n = int(math.floor(line))
    hi = int(lam + 12 * math.sqrt(lam * VAR_OVER_MEAN) + 40) + 1
    tot = 0.0
    for k in range(n + 1, hi):
        tot += exp(lgamma(k + r) - lgamma(r) - lgamma(k + 1)
                   + r * math.log(p) + k * math.log(1 - p))
    if abs(line - round(line)) < 1e-9:
        k = int(round(line))
        push = exp(lgamma(k + r) - lgamma(r) - lgamma(k + 1)
                   + r * math.log(p) + k * math.log(1 - p))
        return tot + 0.5 * push
    return tot


def margin_removed_implied(outcomes):
    """Proportional de-vig over the live outcomes (same convention as the F2
    calibration recomputation). Returns {outcome: implied_prob}."""
    s = sum(1.0 / o for o in outcomes.values())
    return {k: (1.0 / v) / s for k, v in outcomes.items()}


def shots_lambda(ng_home, ng_away):
    """Resolved counting-rule lambda for Total Shots.
    Returns (lam_total, lam_home, lam_away, diag) or (None, None, None, diag)
    when the rates are quarantined / absent.
    Base rule (V0, venue-blind for-sum): lam_total = th + ta, where th/ta are
    total_shots_for_avg = SOT + off-target + blocked per game, last 5.
    Venue refinement (only when the packet carries ng_*["shots_venue"] splits):
    each side's rate is replaced by its venue-split rate shrunk toward the pooled
    venue prior (k=3); the total is the sum of the shrunk venue rates."""
    diag = {"rule": "SOT+off_target+blocked, last-5 for-avg sum",
            "venue_used": False, "quarantined": False, "reason": None}
    ng_h = ng_home or {}
    ng_a = ng_away or {}
    th = ng_h.get("total_shots_for_avg")
    ta = ng_a.get("total_shots_for_avg")
    mh = ng_h.get("matches_with_data") or 0
    ma = ng_a.get("matches_with_data") or 0
    if th is None or ta is None:
        diag["quarantined"] = True
        diag["reason"] = "No last-5 match_statistics in the packet — Not publicly available"
        return None, None, None, diag
    if min(mh, ma) < MIN_SAMPLE:
        diag["quarantined"] = True
        diag["reason"] = ("Last-5 rates present but n<%d on at least one side "
                          "(n=%s/%s) — quarantined (rule-23 analogue)"
                          % (MIN_SAMPLE, mh, ma))
        return None, None, None, diag
    lam_h, lam_a = th, ta
    vh = ng_h.get("shots_venue") or {}
    va = ng_a.get("shots_venue") or {}
    fh_h = vh.get("for_home_avg")
    fa_a = va.get("for_away_avg")
    if fh_h is not None and fa_a is not None:
        nh = vh.get("n_home") or 0
        na = va.get("n_away") or 0
        lam_h = (nh * fh_h + VENUE_SHRINK_K * VENUE_PRIOR_HOME_FOR) / (nh + VENUE_SHRINK_K)
        lam_a = (na * fa_a + VENUE_SHRINK_K * VENUE_PRIOR_AWAY_FOR) / (na + VENUE_SHRINK_K)
        diag["venue_used"] = True
        diag["rule"] = "venue-split for-avg, shrunk k=3 toward pooled venue priors"
    return lam_h + lam_a, lam_h, lam_a, diag


def verify_counting_identity(per_match_rows):
    """Check goal_attempts == SOT + off-target on recorded per-match rows.
    rows: iterable of dicts with goal_attempts_for / shots_on_target_for /
    shots_off_target_for (enrichment per_match shape). Returns
    (n_checked, n_ok, [bad examples])."""
    n_ok = 0
    n = 0
    bad = []
    for r in per_match_rows:
        ga = r.get("goal_attempts_for")
        sot = r.get("shots_on_target_for")
        off = r.get("shots_off_target_for")
        if ga is None or sot is None or off is None:
            continue
        n += 1
        if abs(ga - (sot + off)) < 1e-9:
            n_ok += 1
        elif len(bad) < 5:
            bad.append((r.get("match_id"), ga, sot, off))
    return n, n_ok, bad


def price_shots(packet, use_nb=False):
    """Price Total Shots Over/Under (match + team totals) for one packet.
    Mirrors F2 P5 conventions: Over in-set, Under out (rule 17); dead market
    records (any outcome <= 1.0) skipped whole; n>=3 quarantine.
    Returns (candidates, diag) where each candidate is a dict:
    {family, market, market_id, outcome, line, raw (model P, %), imp, edge (pts),
     under, inset}. raw/imp are probabilities (0..1); edge = (raw - imp) * 100."""
    p = packet or {}
    ng_h = p.get("ng_home") or {}
    ng_a = p.get("ng_away") or {}
    lam_t, lam_h, lam_a, diag = shots_lambda(ng_h, ng_a)
    if lam_t is None:
        return [], diag
    tail = p_over_nb if use_nb else p_over_big
    cands = []
    for name, lam in ((TOTAL_MARKET, lam_t), (HOME_MARKET, lam_h), (AWAY_MARKET, lam_a)):
        for m in find_markets(p, name):
            outcomes = m.get("outcomes") or {}
            if any(o is None or o <= 1.0 for o in outcomes.values()):
                continue  # dead record: skip whole (F4-style local guard)
            imp = margin_removed_implied(outcomes)
            for oc, odds in outcomes.items():
                mm = re.match(r"(Over|Under)\s+(\d+(?:\.\d+)?)", oc)
                if not mm:
                    continue
                line = float(mm.group(2))
                over = mm.group(1) == "Over"
                p_over = tail(lam, line)
                # win/push split for the Under side on whole lines is handled
                # by symmetry: P(Under) = 1 - P(Over) with the push shared.
                val = p_over if over else 1.0 - p_over
                cands.append({
                    "family": FAMILY, "market": name,
                    "market_id": m.get("id"), "outcome": oc, "line": line,
                    "raw": round(val * 100, 2), "imp": round(imp.get(oc, 0.0), 4),
                    "edge": round((val - imp.get(oc, 0.0)) * 100, 2),
                    "under": not over, "inset": over,
                    "lam": round(lam, 2),
                })
    diag["n_candidates"] = len(cands)
    diag["lam_total"] = round(lam_t, 2)
    return cands, diag


def find_markets(packet, name):
    """Packet markets with an exact name match (same as the driver's find_markets)."""
    return [m for m in (packet.get("markets") or []) if m.get("name") == name]


def verify_shots_candidate(packet, cand):
    """Verifier arm: independently re-derive one candidate from the packet
    (fresh lambda + fresh tail, no shared state with price_shots) and compare.
    Returns (ok, rederived_dict, max_abs_diff_pts)."""
    ng_h = packet.get("ng_home") or {}
    ng_a = packet.get("ng_away") or {}
    th = ng_h.get("total_shots_for_avg")
    ta = ng_a.get("total_shots_for_avg")
    lam_map = {TOTAL_MARKET: (th + ta) if th is not None and ta is not None else None,
               HOME_MARKET: th, AWAY_MARKET: ta}
    lam = lam_map.get(cand["market"])
    if lam is None:
        return False, {}, float("inf")
    line = cand["line"]
    p_over = p_over_big(lam, line)
    val = p_over if cand["outcome"].startswith("Over") else 1.0 - p_over
    rederived = {"raw": round(val * 100, 2), "lam": round(lam, 2)}
    diff = abs(rederived["raw"] - cand["raw"])
    return diff < 0.11, rederived, diff
