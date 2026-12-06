#!/usr/bin/env python3
"""Backtest v6 for G.O.A.T. — snapshot replay + walk-forward (ORACLE import item 4).

Adapted from ORACLE ``tools/backtest_v6.py`` (HEAD 184ce80d, 1242 lines;
verified identical against the repo 1 Dec 2026) and
``tools/settlement/grading.py`` (quarter lines). What was copied verbatim,
what was adapted, and why — the whole file is the audit trail:

VERBATIM (structure + constants + decision rules):
- ``load_days`` skeleton: first snapshot per date, keep fixtures kicking
  off after the snapshot, rescheduled fixtures count on the first date
  only, senior filter, ``MIN_FIXTURES = 60`` graded senior fixtures per
  day.
- ``MARKETS`` (SportyBet market IDs) and the ``_over_under`` .5-line
  grader, ``BANDS``, ``top_n`` (one slip/day from the N most probable
  legs, ≤1 leg/fixture, above an odds floor), ``compare_devig``
  (per-family + overall log-loss, paired difference vs proportional,
  95% bootstrap CI resampling WHOLE fixtures, n_boot=2000, seed 7;
  selected = best method whose interval is entirely below 0).
- ``run_v6`` walk-forward shape: maps fitted on earlier days only
  (``min_train_days=7``, ``window 120d``).
- ``quarter_split`` + stake fractions (win 1.0 / half-win 0.5 / push 0.0 /
  half-loss -0.5 / loss -1.0) from ``grading.py`` — backtest_v6's own
  ``_over_under`` grades .5 lines ONLY; the v6 path grades quarter
  lines through the grading rules, as ORACLE does.

ADAPTED (inputs, never the decision rules):
- Inputs are G.O.A.T.'s archive, not ORACLE's ``.tmp``: per-date
  ``events.json`` (one snapshot per date, not gzipped archives) +
  ``results_<date>.json`` files. Results files come from item 5; until
  they exist, the SportyBet-snapshot replay runs on SYNTHETIC results
  in temp dirs only — never invented real results.
- ``event_legs_goat`` reads G.O.A.T.'s events.json market shape
  (``markets: [{id, specifier, outcomes: {desc: odds}}]``) instead of
  ORACLE's ``allMarkets`` list shape. Same leg dicts out.
- De-vig power/shin: the equations are copied from
  ``tools/hfpts_devig.py``, but the root-finding is bisection, not
  scipy ``brentq`` (stdlib-only rule). Same equations, same answers to
  ~1e-9; no scipy in this module.
- ``compare_devig``'s bootstrap is pure Python (no numpy): same
  algorithm — resample whole fixtures with replacement, percentile
  2.5/97.5 — implemented with ``random.Random(seed)``.
- ``run_v6``'s maps/costs come from ORACLE's ``hfpts_calibration`` +
  ``hfpts_pool_v6`` + ``hfpts_routing`` modules, which do not exist in
  G.O.A.T. The G.O.A.T. walk-forward fits the §15 calibration band map
  on earlier days only (band gap = mean implied − observed win rate)
  and applies it as ``p_hat``; there is no routing and no v6 pool.
  The substitution is explicit in ``run_v6_goat``'s docstring.
- The v6 pool / slips arms (``hfpts_slips_v6``, ``hfpts_flags``,
  ``_audit_report`` / ``_paired_report`` / D1 gate) are ORACLE-live
  machinery, not imported: G.O.A.T.'s slip builders are the 22
  categories in the plan (§14), scored by ``backtest_harness.
  replay_snapshot``. This module scores legs and the Top-40 shape.

FOOTBALL-DATA ADAPTER (``fd_csv_to_days``):
- CSV → (events, results) adapter. Football-data CSVs have scores +
  closing odds but NO market inventory, NO SportyBet IDs, NO book_as,
  NO opening odds. Only 1X2 / O/U 2.5 / AH replay — the three markets
  with closing odds columns (AvgC primary, B365C secondary, no
  Pinnacle, per the Phase 2 precedent in
  ``football_data/backtest.py``). BTTS / Both Halves / corners have NO
  odds columns in the CSVs and do not replay.
- METHOD VALIDATION ONLY, stamped on every output: football-data odds
  are Avg/Max/Betfair consensus closing odds, NOT SportyBet prices.
  It validates the estimation method and calibrates the gate; it NEVER
  validates G.O.A.T.'s actual prices.

WALKFORWARD LIMITATION (documented, not built): the walkforward gate
(``significance_gate.significance_accept_gate``) CANNOT use
football-data without a second adapter to Analysis/Resolution record
shape (1X2 probabilities + outcome per fixture). The CSV adapter
produces legs, not AnalysisRecords. Do not build that adapter here —
it belongs with item 5's outcomes dataset, which IS the record source
the gate reads.

NO CLV: this module does not compute closing-line value anywhere.
CLV lives in the settle/learn path (item 5).

Stdlib only. No live calls, no booking, no invented data.
"""

import argparse
import glob
import json
import math
import os
import random
import re
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone

SENIOR_EXCLUDE = re.compile(
    r"\bU-?(1[5-9]|2[0-3])\b|Reserve|Youth|Women|Femen|Frauen|Ladies|Primavera|Juvenil|Academy",
    re.IGNORECASE,
)
MIN_FIXTURES = 60
BANDS = [(0.5, 0.7), (0.7, 0.8), (0.8, 0.9), (0.9, 0.95), (0.95, 0.98), (0.98, 1.01)]
LINE_RE = re.compile(r"total=(-?\d+(?:\.\d+)?)")
COMPARE_DEVIG_BOOT = 2000
COMPARE_DEVIG_SEED = 7
FD_LABEL = ("METHOD VALIDATION ONLY — football-data odds are Avg/Max/"
            "Betfair consensus closing odds, NOT SportyBet prices. "
            "This corpus validates the estimation method and calibrates "
            "the gate; it NEVER validates G.O.A.T.'s actual prices.")


def _pair(a, b):
    return None if a is None or b is None else (a, b)


def _tot(r):
    return _pair(r.get("home_goals"), r.get("away_goals"))


def _sum(r, keys):
    p = _pair(r.get(keys[0]), r.get(keys[1]))
    return None if p is None else p[0] + p[1]


def _corner(r, side):
    return (r.get("corners") or {}).get(side)


def _second_half(r):
    ht = _pair(r.get("home_goals_ht"), r.get("away_goals_ht"))
    ft = _tot(r)
    return None if ht is None or ft is None else ft[0] + ft[1] - ht[0] - ht[1]


def _total_corners(r):
    h, a = _corner(r, "home"), _corner(r, "away")
    return None if h is None or a is None else h + a


# ── Grading (grading.py quarter rules + backtest_v6 .5-line graders) ──

def quarter_split(line):
    """The two half-stakes a QUARTER line splits into, else None.

    Verbatim rule from tools/settlement/grading.py: ``2.25 -> (2.0, 2.5)``,
    ``2.75 -> (2.5, 3.0)``, ``-0.25 -> (-0.5, 0.0)``, ``-0.75 -> (-1.0,
    -0.5)`` — both fractional parts split ``line ± 0.25``. Whole and half
    lines return None — they do not split.
    """
    frac = line - math.floor(line)
    if abs(frac - 0.25) < 1e-9 or abs(frac - 0.75) < 1e-9:
        return (line - 0.25, line + 0.25)
    return None


_STAKE_FRACTION = {"win": 1.0, "half-win": 0.5, "push": 0.0,
                   "half-loss": -0.5, "loss": -1.0}


def pnl_units(outcome, odds):
    """Profit in units staked (grading.py), or None when no price was captured."""
    if odds is None:
        return None
    try:
        o = float(odds)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(o) or o <= 1.0:
        return None
    frac = _STAKE_FRACTION.get(outcome)
    if frac is None:
        return None
    return (o - 1.0) * frac if frac > 0 else frac


def _ou_half(value, line, desc):
    """One half-stake at a whole or half line: win/loss/push, or None.
    (For a .5 line an integer value never pushes; for a whole line an
    exact value pushes.)"""
    if value is None or line is None:
        return None
    if desc.startswith("Over"):
        if value > line:
            return "win"
        if value < line:
            return "loss"
        return "push"
    if desc.startswith("Under"):
        if value < line:
            return "win"
        if value > line:
            return "loss"
        return "push"
    return None


def _combine_halves(first, second):
    """Two half-stakes into one outcome (grading.py quarter rule)."""
    pair = (first, second)
    if pair == ("win", "win"):
        return "win"
    if pair == ("loss", "loss"):
        return "loss"
    if pair in (("win", "push"), ("push", "win")):
        return "half-win"
    if pair in (("loss", "push"), ("push", "loss")):
        return "half-loss"
    if pair == ("push", "push"):
        return "push"
    return None


def grade_over_under(value, line, desc):
    """Over/Under at any line: .5 lines outright, whole lines with a push,
    quarter lines split into two half-stakes (grading.py). Returns the
    outcome, or None if ungradeable. A line that is not a multiple of
    0.25 is a feed bug → None, never guessed.

    NOTE: the split matters even though an integer total can never
    EQUAL a quarter line — Over 2.25 at exactly 2 goals is a HALF-LOSS
    (half Over 2.0 pushes, half Over 2.5 loses), not a full loss. A
    better/worse shortcut before the split would get that wrong.
    """
    if value is None or line is None:
        return None
    if not (desc.startswith("Over") or desc.startswith("Under")):
        return None
    split = quarter_split(line)
    if split is not None:
        lo, hi = split
        return _combine_halves(_ou_half(value, lo, desc),
                               _ou_half(value, hi, desc))
    if abs(line * 2 - round(line * 2)) > 1e-9:
        return None  # not whole, half or quarter: feed bug
    return _ou_half(value, line, desc)


def _ah_half(goal_diff, half_line):
    """One half-stake of an AH line: home covers half-line h iff
    (home_goals + h) > away_goals, i.e. goal_diff > -h."""
    if goal_diff is None or half_line is None:
        return None
    t = -half_line
    if goal_diff > t:
        return "win"
    if goal_diff < t:
        return "loss"
    return "push"


def grade_ah(goal_diff, line):
    """Asian handicap (home side): goal_diff = home_goals - away_goals.

    Standard convention (verified against the corpus: AHh is -1.5 for a
    1.31 home favourite, +1.5 for an 8.6 home underdog — negative means
    home GIVES the handicap): home covers line L iff
    (home_goals + L) > away_goals, i.e. goal_diff > -L. Whole lines
    push on equality; quarter lines split into two half-stakes.
    Returns win/half-win/push/half-loss/loss, or None if ungradeable.
    A line that is not a multiple of 0.25 is a feed bug → None.

    NOTE — discrepancy caught, not inherited: the Phase 2 backtest.py
    grades AH as ``gd > ah_line`` (inverted vs this rule). It never
    fired: AvgAHH/AvgAHA are populated in ZERO of 36,065 rows across
    all five seasons (verified 1 Dec 2026), so no AH leg has ever been
    graded from this corpus. This module follows the standard market
    rule.
    """
    if goal_diff is None or line is None:
        return None
    split = quarter_split(line)
    if split is not None:
        lo, hi = split
        return _combine_halves(_ah_half(goal_diff, lo),
                               _ah_half(goal_diff, hi))
    if abs(line * 2 - round(line * 2)) > 1e-9:
        return None  # not whole, half or quarter: feed bug
    return _ah_half(goal_diff, line)


def grade_leg(market_id, result, line, desc, odds):
    """Grade one leg: (outcome, flat_return) or (None, None).

    Quarter lines are graded through the grading.py rules (see
    ``grade_over_under`` / ``grade_ah``); .5 lines through the
    backtest_v6 ``_over_under`` rule. A line that is not a multiple of
    0.25 is a feed bug → (None, None), never guessed.
    """
    outcome = None
    if market_id == "1":
        t = _tot(result)
        if t is None or desc not in ("Home", "Draw", "Away"):
            return (None, None)
        outcome = "win" if {"Home": t[0] > t[1], "Draw": t[0] == t[1],
                            "Away": t[0] < t[1]}[desc] else "loss"
    elif market_id == "10":
        t = _tot(result)
        if t is None:
            return (None, None)
        won = {"Home or Draw": t[0] >= t[1], "Home or Away": t[0] != t[1],
               "Draw or Away": t[0] <= t[1]}.get(desc)
        if won is None:
            return (None, None)
        outcome = "win" if won else "loss"
    elif market_id in ("18", "19", "20", "68", "90", "166", "900300", "900301"):
        value = {"18": _sum(result, ("home_goals", "away_goals")),
                 "19": result.get("home_goals"),
                 "20": result.get("away_goals"),
                 "68": _sum(result, ("home_goals_ht", "away_goals_ht")),
                 "90": _second_half(result),
                 "166": _total_corners(result),
                 "900300": _corner(result, "home"),
                 "900301": _corner(result, "away")}[market_id]
        outcome = grade_over_under(value, line, desc)
    elif market_id == "29":
        t = _tot(result)
        if t is None or desc not in ("Yes", "No"):
            return (None, None)
        btts = t[0] > 0 and t[1] > 0
        outcome = "win" if (btts if desc == "Yes" else not btts) else "loss"
    elif market_id == "fd_ah":
        t = _tot(result)
        if t is None:
            return (None, None)
        outcome = grade_ah(t[0] - t[1], line)
    else:
        return (None, None)
    if outcome is None:
        return (None, None)
    return (outcome, pnl_units(outcome, odds))


# market id -> family label (ORACLE family_of_mid equivalent, G.O.A.T. names)
MARKET_FAMILY = {"1": "1x2", "10": "double_chance", "18": "totals",
                 "19": "team_goals", "20": "team_goals", "68": "halves",
                 "90": "halves", "166": "corners", "900300": "corners",
                 "900301": "corners", "29": "btts", "fd_ah": "asian_handicap"}

# SportyBet market IDs graded by this module (verbatim MARKETS keys from
# backtest_v6.py, plus the football-data AH pseudo-market).
MARKETS = ("1", "10", "18", "19", "20", "68", "90", "166",
           "900300", "900301", "29")


# ── De-vig (hfpts_devig.py equations; bisection, not scipy brentq) ──

def _implied(odds, k):
    try:
        q = [1.0 / float(x) for x in odds if float(x) > 1.0 and math.isfinite(float(x))]
    except (TypeError, ValueError):
        return None
    if len(q) < 2 or len(q) != len(odds) or sum(q) <= k:
        return None
    return q


def _proportional(q, k):
    s = sum(q)
    return [x / s * k for x in q]


def _bisect(f, lo, hi, tol=1e-12, maxiter=200):
    """Bisection for a decreasing f with f(lo) > 0 >= f(hi). Stdlib
    replacement for scipy.optimize.brentq (same root to ~1e-12)."""
    flo = f(lo)
    if flo <= 0:
        return lo
    for _ in range(maxiter):
        mid = (lo + hi) / 2.0
        if f(mid) > 0:
            lo = mid
        else:
            hi = mid
        if hi - lo < tol:
            break
    return (lo + hi) / 2.0


def _power(q, k):
    f = lambda e: sum(x ** e for x in q) - k  # noqa: E731 - decreasing in e, f(1) > 0
    hi = 2.0
    while f(hi) > 0:
        hi *= 2
        if hi > 1e6:
            return None
    e = _bisect(f, 1.0, hi)
    return [x ** e for x in q]


def _shin_p(q, s, z):
    return [(math.sqrt(z * z + 4 * (1 - z) * x * x / s) - z) / (2 * (1 - z)) for x in q]


def _shin(q, k):
    if k != 1:
        return None
    s = sum(q)
    if len(q) == 2:
        d2 = (q[0] - q[1]) ** 2
        z = (s - 1) * (d2 - s) / (s * (d2 - 1))  # closed form for two outcomes
    else:
        f = lambda z: sum(_shin_p(q, s, z)) - 1  # noqa: E731 - f(0) = sqrt(s) - 1 > 0
        hi = 0.999
        if f(hi) > 0:
            return None
        z = _bisect(f, 0.0, hi)
    if not 0 <= z < 1:
        return None
    return _shin_p(q, s, z)


_DEVIG_FNS = {"proportional": _proportional, "power": _power, "shin": _shin}


def devig(odds, method="proportional", k=1):
    """Fair chances for all outcomes of one market (summing to k), or None
    if unusable. Equations verbatim from tools/hfpts_devig.py."""
    q = _implied(odds, k)
    if q is None or method not in _DEVIG_FNS:
        return None
    try:
        p = _DEVIG_FNS[method](q, k)
    except (ValueError, ZeroDivisionError, OverflowError):
        return None
    if p is None or not all(0 < x < 1 and math.isfinite(x) for x in p):
        return None
    if abs(sum(p) - k) > 1e-6:
        return None
    return p


_DEVIG_CACHE = {}


def _devig_cached(grp, k, method):
    key = (grp, k, method)
    if key not in _DEVIG_CACHE:
        p = devig(grp, method, k)
        _DEVIG_CACHE[key] = None if p is None else tuple(p)
    return _DEVIG_CACHE[key]


def _devig_p(method):
    def fn(leg):
        p = _devig_cached(leg["grp"], leg["k"], method)
        return leg["p"] if p is None else p[leg["i"]]
    return fn


PROB_FNS = {"market": lambda leg: leg["p"], "power": _devig_p("power"),
            "shin": _devig_p("shin")}


# ── Leg building (G.O.A.T. events.json shape) ───────────────────────

def _float(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def event_legs_goat(ev, res):
    """All gradeable legs of one G.O.A.T. event.

    Reads G.O.A.T.'s events.json market shape — ``odds.markets`` is a
    list of ``{id, specifier, outcomes: {desc: odds}}`` — and returns
    the same leg dicts ORACLE's ``event_legs`` returns: ``won`` is
    True/False, or None for a refund (push / half-settle carries no
    binary win/loss; ``ret`` is the flat return either way).
    """
    legs = []
    markets = ((ev.get("odds") or {}).get("markets") or [])
    for m in markets:
        mid = str(m.get("id"))
        if mid not in MARKETS:
            continue
        spec = m.get("specifier")
        line = None
        if spec:
            mt = LINE_RE.search(str(spec))
            line = float(mt.group(1)) if mt else None
        outs = [(desc, _float(odd)) for desc, odd in (m.get("outcomes") or {}).items()]
        if len(outs) < 2 or any(x is None or x <= 1.0 for _, x in outs):
            continue
        k = 2 if mid == "10" else 1
        s = sum(1 / x for _, x in outs)
        if not (1.0 * k < s <= 1.25 * k):
            continue
        grp = tuple(x for _, x in outs)
        for i, (desc, x) in enumerate(outs):
            outcome, ret = grade_leg(mid, res, line, desc, x)
            if outcome is None:
                continue
            legs.append({"eid": ev["eventId"], "mid": mid, "spec": spec,
                         "desc": desc, "odds": x, "p": (1 / x) / s * k,
                         "won": {"win": True, "loss": False}.get(outcome),
                         "outcome": outcome, "ret": ret,
                         "grp": grp, "i": i, "k": k,
                         "fam": MARKET_FAMILY.get(mid, mid)})
    return legs


def _snapshot_time(events, events_path):
    """The snapshot time: the earliest odds retrieved_at in the file
    (conservative — fixtures kicking off after the earliest retrieval
    are priced pre-kickoff), else the file mtime."""
    times = []
    for ev in events:
        ra = ((ev.get("odds") or {}).get("retrieved_at"))
        if ra:
            try:
                times.append(datetime.fromisoformat(
                    str(ra).replace("Z", "+00:00")))
            except ValueError:
                pass
    if times:
        return min(times)
    try:
        return datetime.fromtimestamp(os.path.getmtime(events_path),
                                      tz=timezone.utc)
    except OSError:
        return None


def _parse_kickoff(ev):
    ko = ev.get("kickoff_wat") or ev.get("kickoff_utc") or ev.get("kickoff")
    if not ko:
        return None, None
    try:
        dt = datetime.fromisoformat(str(ko))
    except ValueError:
        return None, None
    return dt, dt.date().isoformat()


def _is_senior(ev):
    """Senior filter (verbatim rule, G.O.A.T. shape): the packet's level
    field says Senior, and the ORACLE SENIOR_EXCLUDE regex finds nothing
    in home/away/league. Junior (U21/U23), women's and reserve fixtures
    are excluded from the v6 replay — they are scored separately by the
    daily review, not here."""
    if (ev.get("level") or "").strip().lower() != "senior":
        return False
    return not SENIOR_EXCLUDE.search(
        f"{ev.get('home')} {ev.get('away')} {ev.get('league')}")


def load_days_goat(archive_root, results_dir=None, d_from=None, d_to=None):
    """({date: [legs]}, {date: graded fixtures}) for days with >=
    MIN_FIXTURES graded senior fixtures.

    Verbatim load_days rules, G.O.A.T. inputs: one events.json per dated
    folder (the day's first — and only — snapshot); results from
    ``results_<date>.json`` in ``results_dir`` (default: the dated
    folder itself). A rescheduled fixture counts on its first date
    only; only fixtures kicking off that date AFTER the snapshot are
    kept. A date with no results file is skipped (never invented).
    """
    results_dir = results_dir or archive_root
    date_dirs = sorted(d for d in os.listdir(archive_root)
                       if os.path.isdir(os.path.join(archive_root, d))
                       and re.match(r"^\d{4}-\d{2}-\d{2}$", d))
    days, counts = {}, {}
    taken = set()
    for date in date_dirs:
        if (d_from and date < d_from) or (d_to and date > d_to):
            continue
        events_path = os.path.join(archive_root, date, "events.json")
        rp = os.path.join(results_dir, date, "results.json")
        if not os.path.exists(rp):
            rp = os.path.join(results_dir, f"results_{date}.json")
        if not os.path.exists(events_path) or not os.path.exists(rp):
            continue
        with open(rp, encoding="utf-8") as f:
            rdoc = json.load(f)
        rrows = rdoc.get("results", rdoc) if isinstance(rdoc, dict) else rdoc
        results = {r["event_id"]: r for r in rrows
                   if r.get("home_goals") is not None
                   and r.get("away_goals") is not None}
        with open(events_path, encoding="utf-8") as f:
            events = json.load(f)
        scraped = _snapshot_time(events, events_path)
        legs, seen = [], set()
        for ev in events:
            eid = ev.get("eventId")
            if eid in seen or eid in taken or eid not in results:
                continue
            ko_dt, ko_date = _parse_kickoff(ev)
            if ko_date != date:
                continue
            if scraped and ko_dt and ko_dt <= scraped:
                continue
            if not _is_senior(ev):
                continue
            seen.add(eid)
            legs += event_legs_goat(ev, results[eid])
        taken |= seen
        if len(seen) >= MIN_FIXTURES:
            days[date], counts[date] = legs, len(seen)
    return days, counts


# ── Scoring (verbatim structure; pushes carry no binary outcome) ───

def _ret(leg):
    if leg.get("ret") is not None:
        return leg["ret"]
    return leg["odds"] - 1 if leg["won"] else -1.0


def _mean(xs):
    return sum(xs) / len(xs) if xs else None


def _decided(legs):
    """Legs with a binary outcome — pushes / half-settles are excluded
    from log-loss and win-rate (they carry no win/loss information),
    but their flat return still counts wherever ``ret`` is read."""
    return [g for g in legs if g.get("won") is not None]


def _leg_ll(p, won):
    p = min(max(p, 1e-9), 1 - 1e-9)
    return -math.log(p) if won else -math.log(1 - p)


def _scores(legs, prob_fn):
    legs = _decided(legs)
    ll = br = 0.0
    for g in legs:
        p = min(max(prob_fn(g), 1e-9), 1 - 1e-9)
        y = 1.0 if g["won"] else 0.0
        ll -= y * math.log(p) + (1 - y) * math.log(1 - p)
        br += (p - y) ** 2
    n = len(legs)
    return {"n": n, "log_loss": ll / n if n else None, "brier": br / n if n else None}


def calibration(legs, prob_fn):
    dec = _decided(legs)
    bands = {}
    for lo, hi in BANDS:
        b = [g for g in dec if lo <= prob_fn(g) < hi]
        bands[f"[{lo},{hi})"] = {
            "n": len(b), "mean_implied": _mean([prob_fn(g) for g in b]),
            "win_rate": _mean([1.0 if g["won"] else 0.0 for g in b]),
            "mean_odds": _mean([g["odds"] for g in b]),
            "flat_return": _mean([_ret(g) for g in b])}
    by_m = defaultdict(list)
    for g in dec:
        by_m[g["mid"]].append(g)
    return {"bands": bands, "overall": _scores(legs, prob_fn),
            "by_market": {m: _scores(v, prob_fn) for m, v in sorted(by_m.items())}}


def _key(prob_fn):
    return lambda g: (-prob_fn(g), -g["odds"], g["eid"], g["mid"], g["spec"] or "", g["desc"])


def top_n(days, prob_fn, floors=(1.0, 1.05, 1.10, 1.15, 1.20, 1.30),
        sizes=(40, 20, 10, 5, 3)):
    """One slip/day from the N most probable legs (≤1 leg/fixture, above
    an odds floor). Verbatim from backtest_v6.py; pushes are excluded
    (a slip leg needs a binary outcome)."""
    key = _key(prob_fn)
    out = {}
    for floor in floors:
        slates = []
        for legs in days.values():
            best = {}
            for g in _decided(legs):
                if g["odds"] >= floor and (g["eid"] not in best or key(g) < key(best[g["eid"]])):
                    best[g["eid"]] = g
            slates.append(sorted(best.values(), key=key))
        for n in sizes:
            slips = [s[:n] for s in slates if len(s) >= n]
            if not slips:
                out[f"{floor}|{n}"] = {"days": 0}
                continue
            allegs = [g for s in slips for g in s]
            payouts = [math.prod(g["odds"] for g in s) for s in slips]
            won = [all(g["won"] for g in s) for s in slips]
            row = {
                "days": len(slips),
                "leg_win_rate": _mean([1.0 if g["won"] else 0.0 for g in allegs]),
                "mean_leg_odds": _mean([g["odds"] for g in allegs]),
                "median_leg_odds": statistics.median(g["odds"] for g in allegs),
                "mean_lost_legs": _mean([sum(not g["won"] for g in s) for s in slips]),
                "slips_won": f"{sum(won)}/{len(slips)}",
                "median_payout": statistics.median(payouts),
                "mean_pred_p_all": _mean([math.prod(prob_fn(g) for g in s) for s in slips]),
                "return": sum(p for p, w in zip(payouts, won) if w) / len(slips) - 1,
            }
            if n == 40 and floor in (1.0, 1.20):
                c = Counter((g["mid"], g["spec"], g["desc"]) for g in allegs)
                top = sorted(c.items(), key=lambda kv: (-kv[1], kv[0][0], kv[0][1] or "", kv[0][2]))[:8]
                row["most_picked"] = [{"market": k[0], "specifier": k[1], "desc": k[2], "count": v}
                                      for k, v in top]
            out[f"{floor}|{n}"] = row
    return out


def _bootstrap_percentile(values, pct):
    """Percentile of a sorted list (nearest-rank, numpy.percentile's
    linear method is unnecessary at n_boot=2000 — the two agree to the
    resolution the report prints)."""
    if not values:
        return None
    s = sorted(values)
    idx = (len(s) - 1) * pct / 100.0
    lo = int(math.floor(idx))
    hi = min(lo + 1, len(s) - 1)
    frac = idx - lo
    return s[lo] * (1 - frac) + s[hi] * frac


def compare_devig(days, methods=("power", "shin"), n_boot=COMPARE_DEVIG_BOOT,
                  seed=COMPARE_DEVIG_SEED):
    """Per family (and overall): proportional log-loss and each method's
    paired difference (method - proportional; negative = method better)
    with a 95% bootstrap interval that resamples WHOLE fixtures,
    n_boot=2000, seed 7; selected = best method whose interval is
    entirely below 0.

    Verbatim algorithm from backtest_v6.py ``compare_devig``; the only
    adaptation is pure Python instead of numpy (same resampling, same
    percentiles). The 2000 here is deliberately NOT the gate's 1000:
    the de-vig comparison resamples thousands of legs across families
    and selects among methods, so it uses the tighter interval; the
    gate bootstraps ~300 paired RPS diffs, where 1000 suffices.
    """
    legs = [g for v in days.values() for g in v]
    legs = _decided(legs)
    groups = defaultdict(list)
    for g in legs:
        groups[g["fam"]].append(g)
    groups["overall"] = legs
    out = {}
    rng = random.Random(seed)
    for fam in sorted(groups):
        gl = groups[fam]
        eids = sorted({g["eid"] for g in gl})
        col = {e: j for j, e in enumerate(eids)}
        idx = [col[g["eid"]] for g in gl]
        base = [_leg_ll(g["p"], g["won"]) for g in gl]
        cnt = [0] * len(eids)
        for j in idx:
            cnt[j] += 1
        row = {"n_legs": len(gl), "n_fixtures": len(eids),
               "log_loss_proportional": sum(base) / len(base) if base else None}
        draws = [[rng.randrange(len(eids)) for _ in range(len(eids))]
                 for _ in range(n_boot)]
        best, best_mean = "proportional", 0.0
        for m in methods:
            fn = PROB_FNS[m]
            d = [_leg_ll(fn(g), g["won"]) - b for g, b in zip(gl, base)]
            fsum = [0.0] * len(eids)
            for j, dj in zip(idx, d):
                fsum[j] += dj
            boots = []
            for dr in draws:
                num = sum(fsum[j] for j in dr)
                den = sum(cnt[j] for j in dr)
                boots.append(num / den if den else 0.0)
            lo = _bootstrap_percentile(boots, 2.5)
            hi = _bootstrap_percentile(boots, 97.5)
            mean = sum(d) / len(d) if d else 0.0
            row[m] = {"diff": mean, "ci95": [lo, hi]}
            if hi is not None and hi < 0 and mean < best_mean:
                best, best_mean = m, mean
        row["selected"] = best
        out[fam] = row
    return out


def run(days, prob="market", floors=(1.0, 1.05, 1.10, 1.15, 1.20, 1.30),
        sizes=(40, 20, 10, 5, 3)):
    """Default report over already-loaded days (verbatim ``run`` shape).

    When legs carry ``sharp_p`` (optional Pinnacle closing 1X2, top
    leagues only — see ``fd_csv_to_days``), the report adds a
    ``sharp_benchmark``: log-loss/Brier of the sharp de-vigged fair vs
    the market probability on the same decided 1X2 legs. Informational
    only — it never changes a leg, a grade or a gate decision, and it
    is absent entirely when no sharp data was supplied.
    """
    prob_fn = PROB_FNS[prob]
    legs = [g for v in days.values() for g in v]
    dates = sorted(days)
    out = {
        "meta": {"days": len(dates), "first_date": dates[0] if dates else None,
                 "last_date": dates[-1] if dates else None,
                 "candidates": len(legs), "prob": prob},
        "flat_return": _mean([_ret(g) for g in legs]),
        "calibration": calibration(legs, prob_fn),
        "top_n": top_n(days, prob_fn, floors, sizes),
    }
    sharp_legs = [g for g in _decided(legs)
                  if g.get("sharp_p") is not None and g.get("mid") == "1"]
    if sharp_legs:
        out["sharp_benchmark"] = {
            "n_legs": len(sharp_legs),
            "note": ("Pinnacle closing 1X2 (top leagues only), "
                     "proportional de-vigged, vs the market probability "
                     "on the same legs. Informational only."),
            "log_loss": {
                "market": _mean([_leg_ll(g["p"], g["won"]) for g in sharp_legs]),
                "sharp": _mean([_leg_ll(g["sharp_p"], g["won"]) for g in sharp_legs]),
            },
            "brier": {
                "market": _mean([(g["p"] - (1.0 if g["won"] else 0.0)) ** 2
                                 for g in sharp_legs]),
                "sharp": _mean([(g["sharp_p"] - (1.0 if g["won"] else 0.0)) ** 2
                                for g in sharp_legs]),
            },
        }
    return out


# ── Walk-forward (run_v6 shape, G.O.A.T. band-map fit) ─────────────

def _fit_band_map(train_legs):
    """Fit the §15 calibration band map on train legs only: per
    implied-probability band, discount = mean implied − observed win
    rate. Returns {band_label: discount} (0.0 for empty bands)."""
    by_band = defaultdict(list)
    for g in _decided(train_legs):
        p = g["p"]
        for lo, hi in BANDS:
            if lo <= p < hi:
                by_band[f"[{lo},{hi})"].append(g)
                break
    gaps = {}
    for lo, hi in BANDS:
        label = f"[{lo},{hi})"
        cell = by_band.get(label, [])
        if not cell:
            gaps[label] = 0.0
        else:
            gaps[label] = (_mean([g["p"] for g in cell])
                           - _mean([1.0 if g["won"] else 0.0 for g in cell]))
    return gaps


def _apply_band_map(p, gaps):
    for lo, hi in BANDS:
        if lo <= p < hi:
            return min(0.98, max(0.02, p - gaps[f"[{lo},{hi})"]))
    return min(0.98, max(0.02, p))


def run_v6_goat(days, min_train_days=7, window_days=120, top_k=40,
                n_boot=COMPARE_DEVIG_BOOT, seed=COMPARE_DEVIG_SEED):
    """Walk-forward replay of the G.O.A.T. board: the calibration band
    map for day D is fitted on earlier days only.

    ORACLE's ``run_v6`` fits ``hfpts_calibration`` maps + costs on
    earlier days and reprices the pool; those modules do not exist in
    G.O.A.T., so the fitted object here is the plan §15 band map
    (band gap = mean implied − observed win rate), applied as p_hat.
    Everything else is the run_v6 shape: ``min_train_days=7`` (a day is
    a test day only with ≥7 earlier days), ``window 120d`` (train dates
    within 120 days before D), per-day report, Top-40 by p_hat (one leg
    per fixture), log-loss/Brier of p_hat vs proportional with a
    whole-fixture bootstrap interval (n_boot=2000, seed 7).

    Days before the warmup are reported as warmup days, never scored.
    """
    dates = sorted(days)
    per_day = {}
    rows = []  # (family, p_proportional, p_hat, won, eid) on test days
    tops = []
    for date in dates:
        d0 = datetime.strptime(date, "%Y-%m-%d").date()
        tdates = [d for d in dates
                  if d < date
                  and (d0 - datetime.strptime(d, "%Y-%m-%d").date()).days <= window_days]
        maps = None
        if len(tdates) >= min_train_days:
            tr = [g for d in tdates for g in days[d]]
            maps = _fit_band_map(tr)
        day_legs = days[date]
        per_day[date] = {"fixtures": len({g["eid"] for g in day_legs}),
                         "legs": len(day_legs),
                         "test_day": maps is not None,
                         "train_days": len(tdates),
                         "band_map": maps}
        if maps is None:
            continue
        for g in _decided(day_legs):
            p_hat = _apply_band_map(g["p"], maps)
            rows.append((g["fam"], g["p"], p_hat, g["won"], g["eid"]))
        best = {}
        for g in _decided(day_legs):
            p_hat = _apply_band_map(g["p"], maps)
            if g["eid"] not in best or p_hat > best[g["eid"]][0]:
                best[g["eid"]] = (p_hat, g)
        top = sorted(best.values(), key=lambda t: -t[0])[:top_k]
        if top:
            tops.append((date,
                         _mean([p for p, _ in top]),
                         _mean([1.0 if g["won"] else 0.0 for _, g in top]),
                         len(top)))
    fams = defaultdict(list)
    for r in rows:
        fams[r[0]].append(r)
    cal = {}
    for fam in sorted(set(["overall"] + list(fams))):
        sub = rows if fam == "overall" else fams[fam]
        if not sub:
            continue
        pm = [r[1] for r in sub]
        ph = [r[2] for r in sub]
        y = [1.0 if r[3] else 0.0 for r in sub]
        eids = sorted({r[4] for r in sub})
        col = {e: j for j, e in enumerate(eids)}
        codes = [col[r[4]] for r in sub]
        ll_m = sum(_leg_ll(p, w) for p, w in zip(pm, y)) / len(y)
        ll_h = sum(_leg_ll(p, w) for p, w in zip(ph, y)) / len(y)
        diffs = [_leg_ll(ph_i, w) - _leg_ll(pm_i, w)
                 for pm_i, ph_i, w in zip(pm, ph, y)]
        fsum = [0.0] * len(eids)
        cnt = [0] * len(eids)
        for c, d in zip(codes, diffs):
            fsum[c] += d
            cnt[c] += 1
        rng = random.Random(seed)
        boots = []
        for _ in range(n_boot):
            dr = [rng.randrange(len(eids)) for _ in range(len(eids))]
            num = sum(fsum[j] for j in dr)
            den = sum(cnt[j] for j in dr)
            boots.append(num / den if den else 0.0)
        cal[fam] = {
            "n_legs": len(y), "n_fixtures": len(eids),
            "log_loss": {"proportional": ll_m, "p_hat": ll_h},
            "paired_p_hat_minus_proportional": {
                "mean": sum(diffs) / len(diffs),
                "ci95": [_bootstrap_percentile(boots, 2.5),
                         _bootstrap_percentile(boots, 97.5)]},
            "mean_pred": {"proportional": _mean(pm), "p_hat": _mean(ph)},
            "win_rate": _mean(y),
        }
    top = {}
    if tops:
        diff = [t[2] - t[1] for t in tops]
        rng = random.Random(seed)
        boots = []
        for _ in range(n_boot):
            dr = [rng.randrange(len(diff)) for _ in range(len(diff))]
            boots.append(sum(diff[j] for j in dr) / len(dr))
        top = {"n_days": len(tops),
               "mean_legs": _mean([t[3] for t in tops]),
               "mean_pred": _mean([t[1] for t in tops]),
               "win_rate": _mean([t[2] for t in tops]),
               "won_minus_pred": sum(diff) / len(diff),
               "ci95": [_bootstrap_percentile(boots, 2.5),
                        _bootstrap_percentile(boots, 97.5)]}
    return {
        "meta": {"prob": "v6-goat", "days": len(dates),
                 "test_days": sum(1 for d in dates if per_day[d]["test_day"]),
                 "warmup_days": [d for d in dates if not per_day[d]["test_day"]],
                 "min_train_days": min_train_days, "window_days": window_days,
                 "first_date": dates[0] if dates else None,
                 "last_date": dates[-1] if dates else None,
                 "note": ("Band map fitted on earlier days only (walk-forward). "
                          "ORACLE's hfpts_calibration maps/costs are NOT used: "
                          "they do not exist in G.O.A.T.; the fitted object is "
                          "the plan §15 band map.")},
        "pool_per_day": per_day,
        "calibration": cal,
        "top40": top,
    }


# ── Football-data adapter: CSV → (events, results), 1X2 / O/U 2.5 / AH ─

def _load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _fd_price(row, close_key, b365_key):
    v = row.get(close_key)
    if v and float(v) > 1.0:
        return float(v)
    v = row.get(b365_key)
    return float(v) if v and float(v) > 1.0 else None


def fd_match_to_legs(row, sharp_odds=None):
    """One football-data match row → legs in the v6 leg shape, for the
    three replayable markets ONLY (1X2 / O/U 2.5 / AH).

    Prices are CLOSING Avg (AvgC) primary, B365C secondary, no Pinnacle
    — the Phase 2 precedent (football_data/backtest.py). A match with
    no usable closing price for a market simply has no leg for it.
    AH uses the closing line (AHCh) and closing odds (AvgCAHH/AvgCAHA,
    B365C fallback); quarter lines grade through the grading rules.
    NOTE: AvgCAHH/AvgCAHA are populated in ZERO of 36,065 rows across
    all five seasons (verified 1 Dec 2026), so on this corpus the AH
    branch yields no legs — the code path is exercised by synthetic
    rows only, and the replay is effectively 1X2 + O/U 2.5 until a
    corpus with AH odds exists.

    ``sharp_odds`` (optional): a Pinnacle closing 1X2 triple
    (home, draw, away) for this match, top leagues only, from item 5's
    sharp capture. When present, 1X2 legs carry ``sharp_odds`` (raw)
    and ``sharp_p`` (proportional de-vigged fair for that outcome).
    Absent by default: the replay works fully with zero keys and no
    sharp data, and sharp data never changes a leg's price or grade —
    it is only a benchmark (see ``run``'s sharp_benchmark).
    """
    res = {"home_goals": row.get("FTHG"), "away_goals": row.get("FTAG"),
           "home_goals_ht": row.get("HTHG"), "away_goals_ht": row.get("HTAG")}
    if res["home_goals"] is None or res["away_goals"] is None:
        return []
    eid = f"fd:{row.get('Div')}:{row.get('Date')}:{row.get('HomeTeam')}-v-{row.get('AwayTeam')}"
    legs = []

    def add(mid, fam, desc, odds, line, k, grp, i):
        if odds is None or odds <= 1.0:
            return None
        s = sum(1 / x for x in grp)
        if not (1.0 * k < s <= 1.25 * k):
            return None
        outcome, ret = grade_leg(mid, res, line, desc, odds)
        if outcome is None:
            return None
        leg = {"eid": eid, "mid": mid, "spec": f"total={line}" if line is not None else None,
               "desc": desc, "odds": odds, "p": (1 / odds) / s * k,
               "won": {"win": True, "loss": False}.get(outcome),
               "outcome": outcome, "ret": ret,
               "grp": tuple(grp), "i": i,
               "k": k, "fam": fam}
        legs.append(leg)
        return leg

    # 1X2 from AvgCH/AvgCD/AvgCA (closing Avg), B365C fallback.
    o1x2 = [_fd_price(row, "AvgCH", "B365CH"), _fd_price(row, "AvgCD", "B365CD"),
            _fd_price(row, "AvgCA", "B365CA")]
    sharp_p = None
    if sharp_odds is not None:
        try:
            sharp_p = devig(tuple(float(x) for x in sharp_odds),
                            "proportional", k=1)
        except (TypeError, ValueError):
            sharp_p = None
    if all(o is not None for o in o1x2):
        for j, (desc, odd) in enumerate(zip(("Home", "Draw", "Away"), o1x2)):
            leg = add("1", "1x2", desc, odd, None, 1, o1x2, j)
            if leg is not None and sharp_p is not None:
                leg["sharp_odds"] = tuple(sharp_odds)
                leg["sharp_p"] = sharp_p[j]
    # O/U 2.5 from AvgC>2.5 / AvgC<2.5, B365C fallback.
    o_ou = [_fd_price(row, "AvgC>2.5", "B365C>2.5"),
            _fd_price(row, "AvgC<2.5", "B365C<2.5")]
    if all(o is not None for o in o_ou):
        add("18", "totals", "Over", o_ou[0], 2.5, 1, o_ou, 0)
        add("18", "totals", "Under", o_ou[1], 2.5, 1, o_ou, 1)
    # AH from the closing line (AHCh) + AvgCAHH/AvgCAHA, B365C fallback.
    ah_line = row.get("AHCh")
    if ah_line is None:
        ah_line = row.get("AHh")
    o_ah = [_fd_price(row, "AvgCAHH", "B365CAHH"),
            _fd_price(row, "AvgCAHA", "B365CAHA")]
    if ah_line is not None and all(o is not None for o in o_ah):
        try:
            line = float(ah_line)
        except (TypeError, ValueError):
            line = None
        if line is not None:
            add("fd_ah", "asian_handicap", "Home", o_ah[0], line, 1, o_ah, 0)
    return legs


def fd_csv_to_days(fd_dir, seasons=("2122", "2223", "2324", "2425", "2526"),
                   sharp_close=None):
    """Football-data CSVs → {match date: [legs]} for 1X2 / O/U 2.5 / AH.

    Reads the raw season CSVs through the module's own ``refresh.py``
    parser (imported, never modified) — the Phase 2 precedent. Groups
    by match Date. There is no snapshot/kickoff filter (closing odds
    are the price; every match of a date is in) and no MIN_FIXTURES
    cut (a historical corpus is not a daily board — per-date counts
    are reported, not gated). No senior filter: all 21 divisions are
    senior league football.

    ``sharp_close`` (optional): Pinnacle closing 1X2 odds, top leagues
    only — a dict keyed ``"Div|Date|HomeTeam|AwayTeam"`` → (home, draw,
    away), or a path to a JSON file of that shape. When present, 1X2
    legs carry ``sharp_odds``/``sharp_p`` for the benchmark in
    ``run``. Absent by default: the replay works fully with zero keys
    and no sharp data (the key-dependent capture lives in item 5).

    Returns (days, counts, meta). Meta stamps the METHOD VALIDATION
    ONLY label on the output.
    """
    sys.path.insert(0, fd_dir)
    import importlib
    refresh = importlib.import_module("refresh")
    if isinstance(sharp_close, str):
        sharp_close = _load_json(sharp_close) or {}
    sharp_close = sharp_close or {}
    days = defaultdict(list)
    counts = Counter()
    matches = 0
    sharp_matches = 0
    for season in seasons:
        for div in refresh.DIVISIONS:
            path = os.path.join(fd_dir, "raw", season, f"{div}.csv")
            if not os.path.exists(path):
                continue
            for row in refresh.parse_csv(path):
                if row.get("FTHG") is None or row.get("FTAG") is None:
                    continue
                date = row.get("Date")
                if not date:
                    continue
                key = "|".join([str(row.get("Div")), str(date),
                                str(row.get("HomeTeam")), str(row.get("AwayTeam"))])
                sharp = sharp_close.get(key)
                legs = fd_match_to_legs(row, sharp_odds=sharp)
                if legs:
                    days[date].extend(legs)
                    counts[date] += 1
                    if sharp is not None:
                        sharp_matches += 1
                matches += 1
    return (dict(days), dict(counts),
            {"corpus": "football-data", "label": FD_LABEL,
             "seasons": list(seasons), "matches": matches,
             "dates": len(days),
             "markets": ["1X2", "O/U 2.5", "AH"],
             "prices": ("Closing Avg (AvgC) primary, B365C secondary; "
                        "no Pinnacle. AH line = closing AHCh."),
             "sharp_matches": sharp_matches,
             "note": ("Only 1X2 / O/U 2.5 / AH replay: BTTS, Both Halves "
                      "and corners have NO odds columns in the CSVs. "
                      "Walkforward CANNOT use this corpus without a second "
                      "adapter to Analysis/Resolution record shape — "
                      "documented limitation, not built.")})


def main(argv=None):
    ap = argparse.ArgumentParser(description="G.O.A.T. backtest v6 (ORACLE skeleton, adapted).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("replay", help="replay the SportyBet snapshot archive")
    p.add_argument("archive_root")
    p.add_argument("--results-dir", default=None)
    p.add_argument("--prob", default="market", choices=sorted(PROB_FNS))
    p.add_argument("--out", default=None)
    p = sub.add_parser("compare-devig", help="de-vig comparison, whole-fixture bootstrap")
    p.add_argument("archive_root")
    p.add_argument("--results-dir", default=None)
    p.add_argument("--methods", default="power,shin")
    p.add_argument("--out", default=None)
    p = sub.add_parser("walkforward", help="walk-forward band-map replay")
    p.add_argument("archive_root")
    p.add_argument("--results-dir", default=None)
    p.add_argument("--min-train-days", type=int, default=7)
    p.add_argument("--window-days", type=int, default=120)
    p.add_argument("--out", default=None)
    p = sub.add_parser("fd-replay",
                       help="football-data adapter replay (1X2 / O/U 2.5 / AH only)")
    p.add_argument("fd_dir")
    p.add_argument("--seasons", default="2122,2223,2324,2425,2526")
    p.add_argument("--prob", default="market", choices=sorted(PROB_FNS))
    p.add_argument("--sharp-close", default=None,
                   help="optional JSON of Pinnacle closing 1X2 odds, "
                        "keyed 'Div|Date|HomeTeam|AwayTeam' -> [h, d, a]")
    p.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    if args.cmd == "replay":
        days, _ = load_days_goat(args.archive_root, args.results_dir)
        result = run(days, prob=args.prob)
        result["meta"]["archive"] = args.archive_root
    elif args.cmd == "compare-devig":
        days, _ = load_days_goat(args.archive_root, args.results_dir)
        result = compare_devig(days, methods=tuple(args.methods.split(",")))
    elif args.cmd == "walkforward":
        days, _ = load_days_goat(args.archive_root, args.results_dir)
        result = run_v6_goat(days, min_train_days=args.min_train_days,
                             window_days=args.window_days)
    else:
        days, counts, meta = fd_csv_to_days(
            args.fd_dir, seasons=tuple(args.seasons.split(",")),
            sharp_close=args.sharp_close)
        result = run(days, prob=args.prob)
        result["meta"].update(meta)
        result["meta"]["per_date_fixtures"] = counts
    print(json.dumps(result, indent=1))
    if args.out:
        with open(args.out, "w") as f:
            json.dump(result, f, indent=1)
        print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
