#!/usr/bin/env python3
"""F8 shadow trial — leave-one-out consensus + power de-vig (Phase A).

Design-only instrument (Week 3 F8 Phase A). Shadow mode: computes both arms, changes nothing.
DESIGN ONLY. Shadow mode: computes BOTH the current fair prices/edges
and the leave-one-out + power de-vig fair prices/edges per fixture,
records both, and changes NOTHING in scoring, selection, or any live
output. No repo module is imported; the de-vig solvers below are
self-contained (same mathematics as ladder.devig_power / R2 r2_devig).

ARMS (1X2, per fixture, books = {sportybet_ng, msport}):
  Arm C (CURRENT, control) — the live build_consensus computation:
    each book proportionally de-vigged; consensus = mean of the two
    books' de-vigged probs (median of 2); SportyBet INCLUDED in its
    own consensus.
  Arm T (TRIAL) — leave-one-out + power: the consensus for the betting
    book (SportyBet) uses ONLY the other books, each power de-vigged,
    median across them. With the current 2-book board this degenerates
    to the MSport power de-vig alone — stated plainly, not hidden. The
    design generalises to a true median once a 3rd book (Pinnacle)
    joins.

PRE-REGISTERED BAR (FIX-PLAN F8 / R2 §1): the switch lands ONLY if the
shadow trial reaches n >= 1,500 settled fixtures AND the paired
log-loss difference (trial minus current) is negative with paired
z < -2 (one-sided, trial better). The bar is about the LANDING
decision; a first run below n = 1,500 is reported honestly as
under-powered, whatever its z.

PRIMARY ENDPOINT (stratum A): paired per-fixture 1X2 log-loss of the
fair probs as forecasters, trial vs current, with bootstrap CI
(2,000 resamples, seed 20261208 — the F4/F6/F7 pattern), Brier as the
secondary, sign test as a check.
SECONDARY (stratum A): mean (T - C) fair-prob shift by outcome
(Home/Draw/Away), in points — the plan's expected effect is that
draw/away edges stop being systematically overstated — and, for the
engine's 1X2 picks on those days (verdicts.json), the calibrated-edge
shift and sign-flip count under the trial implied probabilities.
  LIMIT, stated: this trial measures the 1X2 fair-price change only.
  The scoring-path switch would also change every other market's
  implied probability (goat_scoring.margin_removed_implied is the
  single path for all markets); the full-board edge effect needs an
  engine re-run under the trial method, which is Phase B work AFTER
  the primary passes — it is specified in the landing record, not
  claimed here.
STRATUM B (supporting, de-vig half only): power vs proportional on the
B365 closing 1X2 (football-data, n ~ 38,646). Tests the de-vig method
alone at scale; it CANNOT test leave-one-out (only one real book plus
averages exist in that corpus) and is NOT sufficient for landing.
VALIDATION: R2 replication — SB-book power vs proportional on the
2-4 Dec SB books with results (n = 474). R2 published LL prop 0.9728,
power 0.9744, diff +0.0016, z = +0.60. The harness must reproduce
those numbers before its primary result is trusted.
CROSS-CHECK: recomputed Arm C vs the recorded consensus fair_probs
(max |delta| must be ~1e-6, i.e. rounding only).

Inputs are read-only (delivered run folders + live DB mode=ro).
Results are written to the --out path only (default: next to this module). No live writes.
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
import os
import random
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
# Repo-layout defaults for the CLI arguments (overridable with
# --run-root / --db-path). No staging absolute paths remain.
DEFAULT_RUN_ROOT = os.path.expanduser("~/workspace/daily-runs")
DEFAULT_DB_PATH = os.path.expanduser(
    "~/workspace/goals/daily-oracle-report-pipeline/files/"
    "karpathy-loop/c-database/goat_history.db")
OUTCOMES = ("Home", "Draw", "Away")
IDX = {"Home": 0, "Draw": 1, "Away": 2}
BOOTSTRAP_N = 2000
BOOTSTRAP_SEED = 20261208

# ---------------------------------------------------------------- de-vig


def devig_proportional(odds, target=1.0):
    """p_i = q_i / sum(q) * target. The live engine's method."""
    inv = [1.0 / float(o) for o in odds]
    s = sum(inv)
    return [v / s * target for v in inv]


def devig_power(odds, target=1.0):
    """p_i = q_i ** k, k solved so sum(p_i) == target.

    Same semantics as ladder.devig_power / R2 r2_devig.devig_power:
    bisection on k in [1, 64]; falls back to proportional when the
    booksum is <= target (no margin to remove) or no root brackets.
    Returns (probs, k, fell_back).
    """
    inv = [1.0 / float(o) for o in odds]
    if sum(inv) <= target:
        return devig_proportional(odds, target), 1.0, True

    def total(k):
        return sum(v ** k for v in inv)

    lo, hi = 1.0, 2.0
    while total(hi) > target and hi < 64.0:
        hi *= 2.0
    if total(hi) > target:
        return devig_proportional(odds, target), 1.0, True
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if total(mid) > target:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-12:
            break
    k = 0.5 * (lo + hi)
    out = [v ** k for v in inv]
    s = sum(out)
    return [v / s * target for v in out], k, False


def consensus_current(books):
    """Arm C: mean of proportional de-vig across ALL books (self-included)."""
    dv = [devig_proportional(o) for o in books.values()]
    n = len(dv)
    return [sum(d[i] for d in dv) / n for i in range(3)]


def consensus_trial(books, exclude):
    """Arm T: median of power de-vig across all books EXCEPT `exclude`.

    With 2 books this is the single other book's power de-vig.
    """
    others = [devig_power(o)[0] for name, o in books.items()
              if name != exclude]
    others.sort(key=lambda p: p[0])  # sort per-outcome below instead
    # median per outcome across the other books
    out = []
    for i in range(3):
        vals = sorted(devig_power(o)[0][i] for name, o in books.items()
                      if name != exclude)
        m = len(vals)
        out.append(vals[m // 2] if m % 2 == 1
                   else 0.5 * (vals[m // 2 - 1] + vals[m // 2]))
    return out


# ---------------------------------------------------------------- stats


def paired_stats(diffs):
    """Mean paired difference, SE, z, bootstrap CI, sign test."""
    n = len(diffs)
    mean = sum(diffs) / n
    var = sum((d - mean) ** 2 for d in diffs) / (n - 1) if n > 1 else 0.0
    se = math.sqrt(var / n) if n else 0.0
    z = mean / se if se else 0.0
    rng = random.Random(BOOTSTRAP_SEED)
    means = []
    for _ in range(BOOTSTRAP_N):
        sample = [diffs[rng.randrange(n)] for _ in range(n)]
        means.append(sum(sample) / n)
    means.sort()
    lo = means[int(0.025 * BOOTSTRAP_N)]
    hi = means[int(0.975 * BOOTSTRAP_N) - 1]
    wins = sum(1 for d in diffs if d < 0)
    return {"n": n, "mean": mean, "se": se, "z": z,
            "ci95": [lo, hi], "trial_wins": wins,
            "trial_win_rate": wins / n if n else 0.0}


def logloss(probs, winner):
    return -math.log(max(probs[winner], 1e-9))


def brier(probs, winner):
    return sum((p - (1.0 if i == winner else 0.0)) ** 2
               for i, p in enumerate(probs))


# ---------------------------------------------------------------- load A


def _load_json(path):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    gz = path + ".gz"
    if os.path.exists(gz):
        with gzip.open(gz, "rt", encoding="utf-8") as fh:
            return json.load(fh)
    return None


def _load_results(run_dir):
    """Settled FT results for one run folder: {event_id: outcome}."""
    res = _load_json(os.path.join(run_dir, "results.json")) or {}
    results = {}
    for r in res.get("results") or []:
        hg, ag = r.get("home_goals"), r.get("away_goals")
        if hg is None or ag is None:
            continue
        results[r["event_id"]] = (
            "Home" if hg > ag else "Away" if ag > hg else "Draw")
    return results


def _sb_1x2(ev):
    """SportyBet 1X2 odds [Home, Draw, Away] from an events.json entry
    (market id "1"), or None if the market is absent/incomplete."""
    for m in ((ev.get("odds") or {}).get("markets") or []):
        if str(m.get("id")) == "1":
            outs = m.get("outcomes") or {}
            try:
                return [float(outs[o]) for o in OUTCOMES]
            except (KeyError, TypeError, ValueError):
                return None
    return None


def _load_two_book_day(run_dir):
    """Two-book settled fixtures from one run folder.

    SportyBet 1X2 from events.json market id "1", MSport 1X2 from
    msport_comparison.json "msport_1x2", settled result from
    results.json — the same derivation the staging extraction used.
    """
    day = os.path.basename(os.path.normpath(run_dir))
    events = _load_json(os.path.join(run_dir, "events.json"))
    if isinstance(events, dict):
        events = events.get("events") or []
    msport = _load_json(os.path.join(run_dir, "msport_comparison.json")) or {}
    results = _load_results(run_dir)
    rows = []
    for ev in events or []:
        eid = ev.get("eventId")
        if eid not in results:
            continue
        sb = _sb_1x2(ev)
        ms = (msport.get(eid) or {}).get("msport_1x2") or {}
        try:
            ms_odds = [float(ms[o]) for o in OUTCOMES]
        except (KeyError, TypeError, ValueError):
            ms_odds = None
        if sb is None or ms_odds is None:
            continue
        rows.append({"day": day, "event_id": eid,
                     "books": {"sportybet_ng": sb, "msport": ms_odds},
                     "recorded_fair": None, "result": results[eid]})
    return rows


def load_stratum_a(run_root=None):
    """Two-book settled fixtures, 1-5 Dec 2026.

    2-5 Dec from the delivered consensus files (which record book_odds
    for both books per fixture); 1 Dec from the run folder directly
    (events.json + msport_comparison.json + results.json — no consensus
    file exists for 1 Dec). The staging jq-extracted JSONs are NOT
    shipped inputs: the repo module re-derives them from the run
    folders. Returns a list of dicts with sb/ms odds lists, the
    recorded consensus fair probs where present, the settled result,
    and the day.
    """
    run_root = run_root or DEFAULT_RUN_ROOT
    rows = []
    # 1 Dec (run folder; no consensus file exists for this day)
    rows.extend(_load_two_book_day(os.path.join(run_root, "2026-12-01")))
    # 2-5 Dec (consensus files + results.json)
    for day in ["2026-12-02", "2026-12-03", "2026-12-04", "2026-12-05"]:
        cons = _load_json(os.path.join(run_root, day,
                                       "consensus_%s.json" % day)) or {}
        results = _load_results(os.path.join(run_root, day))
        for eid, fx in (cons.get("fixtures") or {}).items():
            if eid not in results:
                continue
            bo = fx.get("book_odds") or {}
            try:
                books = {
                    "sportybet_ng": [float(bo["sportybet_ng"][o])
                                     for o in OUTCOMES],
                    "msport": [float(bo["msport"][o]) for o in OUTCOMES],
                }
            except (KeyError, TypeError, ValueError):
                continue
            fp = fx.get("fair_probs") or {}
            recorded = ([float(fp[o]) for o in OUTCOMES]
                        if all(o in fp for o in OUTCOMES) else None)
            rows.append({"day": day, "event_id": eid, "books": books,
                         "recorded_fair": recorded,
                         "result": results[eid]})
    return rows


def load_sb_books_2_4_dec(run_root=None):
    """R2 replication corpus: SB 1X2 books with results, 2-4 Dec.

    Read from the run folders (events.json market id "1" +
    results.json) — the staging extraction files are the proof the
    loader works, not shipped inputs.
    """
    run_root = run_root or DEFAULT_RUN_ROOT
    rows = []
    for day in ["2026-12-02", "2026-12-03", "2026-12-04"]:
        run_dir = os.path.join(run_root, day)
        events = _load_json(os.path.join(run_dir, "events.json"))
        if isinstance(events, dict):
            events = events.get("events") or []
        results = _load_results(run_dir)
        for ev in events or []:
            eid = ev.get("eventId")
            if eid not in results:
                continue
            sb = _sb_1x2(ev)
            if sb is None:
                continue
            rows.append({"day": day, "sb": sb, "result": results[eid]})
    return rows


def load_1x2_picks(run_root=None):
    """Engine 1X2 picks per fixture, 1-5 Dec (verdicts.json).

    A pick counts when the verdict's market is the 1X2 market. The
    record shape differs by day, so both the `market` string and the
    `bookAs.market_name` are accepted; the outcome must map to
    Home/Draw/Away. Returns {event_id: (outcome, confidence)}.
    """
    run_root = run_root or DEFAULT_RUN_ROOT
    picks = {}
    for day in ["2026-12-01", "2026-12-02", "2026-12-03",
                "2026-12-04", "2026-12-05"]:
        v = _load_json(os.path.join(run_root, day, "verdicts.json")) or {}
        recs = v.get("verdicts") or []
        for r in recs:
            market = str(r.get("market") or "")
            book_as = r.get("bookAs") or {}
            mname = str(book_as.get("market_name") or "")
            is_1x2 = (market in ("1X2", "1x2", "Full Time Result")
                      or "1X2" in market or "Full Time Result" in mname
                      or mname in ("1X2", "Full Time Result"))
            if not is_1x2:
                continue
            outcome = str(r.get("outcome") or "")
            if outcome in ("1", "Home"):
                outcome = "Home"
            elif outcome in ("X", "Draw"):
                outcome = "Draw"
            elif outcome in ("2", "Away"):
                outcome = "Away"
            else:
                continue
            try:
                conf = float(r.get("confidence"))
            except (TypeError, ValueError):
                continue
            eid = r.get("event_id") or r.get("eventId")
            if eid:
                picks[eid] = (outcome, conf)
    return picks


def load_stratum_b(db_path=None):
    """B365 closing 1X2 + FT result, football-data corpus (read-only DB)."""
    db_path = db_path or DEFAULT_DB_PATH
    conn = sqlite3.connect("file:%s?mode=ro" % db_path, uri=True)
    try:
        rows = conn.execute(
            "SELECT ft_home, ft_away, odds_json FROM external_matches"
            " WHERE source = 'football-data'"
            " AND odds_json IS NOT NULL"
            " AND ft_home IS NOT NULL AND ft_away IS NOT NULL"
            " AND quarantined = 0").fetchall()
    finally:
        conn.close()
    out, skipped = [], 0
    for fh, fa, odds_j in rows:
        try:
            o = json.loads(odds_j)
            b365 = (float(o["B365CH"]), float(o["B365CD"]),
                    float(o["B365CA"]))
        except (KeyError, TypeError, ValueError):
            skipped += 1
            continue
        outcome = 0 if fh > fa else (1 if fh == fa else 2)
        out.append({"b365_close": b365, "outcome": outcome})
    return out, skipped


# ---------------------------------------------------------------- run


def run_stratum_a(rows):
    # cross-check: recomputed Arm C vs recorded consensus fair_probs
    max_delta = 0.0
    n_recorded = 0
    for r in rows:
        if r["recorded_fair"] is None:
            continue
        c = consensus_current(r["books"])
        max_delta = max(max_delta,
                        max(abs(a - b) for a, b in zip(c, r["recorded_fair"])))
        n_recorded += 1
    diffs, brier_diffs = [], []
    shift = {o: [] for o in OUTCOMES}  # trial minus current, points
    # Decomposition arms (mechanism check, same corpus):
    #   LOO-only: proportional de-vig of MSport alone (self-inclusion
    #     removed, de-vig unchanged).
    #   Power-only: mean of power de-vig across BOTH books
    #     (self-inclusion kept, de-vig changed).
    diffs_loo, diffs_pow = [], []
    shift_loo = {o: [] for o in OUTCOMES}
    shift_pow = {o: [] for o in OUTCOMES}
    ll_c = ll_t = 0.0
    for r in rows:
        c = consensus_current(r["books"])
        t = consensus_trial(r["books"], exclude="sportybet_ng")
        loo = devig_proportional(r["books"]["msport"])
        pow_self = [0.5 * (devig_power(r["books"]["sportybet_ng"])[0][i]
                           + devig_power(r["books"]["msport"])[0][i])
                    for i in range(3)]
        w = IDX[r["result"]]
        diffs.append(logloss(t, w) - logloss(c, w))
        brier_diffs.append(brier(t, w) - brier(c, w))
        diffs_loo.append(logloss(loo, w) - logloss(c, w))
        diffs_pow.append(logloss(pow_self, w) - logloss(c, w))
        ll_c += logloss(c, w)
        ll_t += logloss(t, w)
        for i, o in enumerate(OUTCOMES):
            shift[o].append((t[i] - c[i]) * 100.0)
            shift_loo[o].append((loo[i] - c[i]) * 100.0)
            shift_pow[o].append((pow_self[i] - c[i]) * 100.0)
    n = len(rows)
    stats = paired_stats(diffs)
    brier_stats = paired_stats(brier_diffs)
    stats.update({
        "logloss_current": ll_c / n, "logloss_trial": ll_t / n,
        "brier": brier_stats,
        "mean_shift_pts": {o: sum(v) / len(v) for o, v in shift.items()},
        "decomposition": {
            "loo_only_proportional": dict(
                paired_stats(diffs_loo),
                mean_shift_pts={o: sum(v) / len(v)
                                for o, v in shift_loo.items()}),
            "power_only_self_included": dict(
                paired_stats(diffs_pow),
                mean_shift_pts={o: sum(v) / len(v)
                                for o, v in shift_pow.items()}),
        },
        "crosscheck_recorded_fair": {
            "n_recorded": n_recorded, "max_abs_delta": max_delta},
        "bar": {"n_required": 1500, "z_required": -2.0,
                "n_met": n >= 1500,
                "z_met": stats["z"] < -2.0,
                "bar_met": n >= 1500 and stats["z"] < -2.0},
    })
    return stats


def run_edge_shift(rows, picks):
    """1X2-pick calibrated-edge shift under the trial implied probs.

    edge = confidence - implied*100 (points). The model confidence is
    the same under both arms here — the trial changes the implied
    probability only — so the shift is implied_C - implied_T for the
    picked outcome. Sign flips count picks whose edge changes sign.
    """
    shifts, flips, n_pick = [], 0, 0
    by_outcome = {o: [] for o in OUTCOMES}
    for r in rows:
        pick = picks.get(r["event_id"])
        if pick is None:
            continue
        outcome, conf = pick
        c = consensus_current(r["books"])
        t = consensus_trial(r["books"], exclude="sportybet_ng")
        i = IDX[outcome]
        edge_c = conf - c[i] * 100.0
        edge_t = conf - t[i] * 100.0
        shifts.append(edge_t - edge_c)
        by_outcome[outcome].append(edge_t - edge_c)
        if (edge_c >= 0) != (edge_t >= 0):
            flips += 1
        n_pick += 1
    if not shifts:
        return {"n_1x2_picks": 0, "note": "no 1X2 picks found in verdicts"}
    return {"n_1x2_picks": n_pick,
            "mean_edge_shift_pts": sum(shifts) / len(shifts),
            "sign_flips": flips,
            "mean_edge_shift_by_outcome_pts": {
                o: (sum(v) / len(v) if v else None)
                for o, v in by_outcome.items()},
            "n_by_outcome": {o: len(v) for o, v in by_outcome.items()}}


def run_r2_replication(rows):
    """SB-book power vs proportional, 2-4 Dec (R2's exact corpus)."""
    diffs = []
    ll_p = ll_q = 0.0
    for r in rows:
        w = IDX[r["result"]]
        pw = devig_power(r["sb"])[0]
        pq = devig_proportional(r["sb"])
        diffs.append(logloss(pw, w) - logloss(pq, w))
        ll_p += logloss(pw, w)
        ll_q += logloss(pq, w)
    n = len(rows)
    stats = paired_stats(diffs)
    stats.update({"logloss_proportional": ll_q / n,
                  "logloss_power": ll_p / n,
                  "r2_published": {"n": 474, "logloss_proportional": 0.9728,
                                   "logloss_power": 0.9744,
                                   "mean_diff": 0.0016, "z": 0.60}})
    return stats


def run_stratum_b(rows):
    diffs, brier_diffs = [], []
    ll_p = ll_q = 0.0
    for r in rows:
        w = r["outcome"]
        pw = devig_power(list(r["b365_close"]))[0]
        pq = devig_proportional(list(r["b365_close"]))
        diffs.append(logloss(pw, w) - logloss(pq, w))
        brier_diffs.append(brier(pw, w) - brier(pq, w))
        ll_p += logloss(pw, w)
        ll_q += logloss(pq, w)
    n = len(rows)
    stats = paired_stats(diffs)
    stats.update({"logloss_proportional": ll_q / n,
                  "logloss_power": ll_p / n,
                  "brier": paired_stats(brier_diffs)})
    return stats


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="F8 shadow trial — leave-one-out + power vs current "
                    "(design-only instrument; changes nothing).")
    ap.add_argument("which", nargs="?", default="all",
                    choices=["all", "a", "b"],
                    help="strata to run: all, a (stratum A + R2 replication "
                         "+ edge shift), or b (stratum B)")
    ap.add_argument("--run-root", default=DEFAULT_RUN_ROOT,
                    help="daily run folders root (default: %(default)s)")
    ap.add_argument("--db-path", default=DEFAULT_DB_PATH,
                    help="goat_history.db path, opened read-only "
                         "(default: %(default)s)")
    ap.add_argument("--out",
                    default=os.path.join(HERE, "f8_shadow_trial_results.json"),
                    help="where the JSON results are written "
                         "(default: %(default)s)")
    args = ap.parse_args(argv)
    which = args.which
    out = {"trial": "F8 shadow trial (leave-one-out + power vs current)",
           "bar": "n >= 1500 AND paired z < -2 (trial better, one-sided)"}
    if which in ("all", "a"):
        rows_a = load_stratum_a(args.run_root)
        print("stratum A: %d settled two-book fixtures (1-5 Dec)" % len(rows_a))
        out["stratum_a"] = run_stratum_a(rows_a)
        picks = load_1x2_picks(args.run_root)
        print("1X2 picks found in verdicts: %d" % len(picks))
        out["stratum_a_edge_shift"] = run_edge_shift(rows_a, picks)
        rep = load_sb_books_2_4_dec(args.run_root)
        print("R2 replication corpus: %d fixtures" % len(rep))
        out["r2_replication"] = run_r2_replication(rep)
    if which in ("all", "b"):
        rows_b, skipped = load_stratum_b(args.db_path)
        print("stratum B: %d B365-close matches (%d skipped, no B365C)"
              % (len(rows_b), skipped))
        out["stratum_b"] = run_stratum_b(rows_b)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1, sort_keys=True)
    print(json.dumps(out, indent=1, sort_keys=True))


if __name__ == "__main__":
    main()
