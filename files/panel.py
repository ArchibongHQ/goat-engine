#!/usr/bin/env python3
"""Results-tally panel for G.O.A.T. boards (ORACLE import item 5b).

Thin adapter over ORACLE `tools/settlement/panel.py`, copied VERBATIM
into oracle_panel.py in this directory (HEAD 184ce80d). The ORACLE module
is DISPLAY ONLY: nothing in it changes a weight, a gate or a threshold.
This adapter converts G.O.A.T. scoring rows (from scoring.py) into the
ledger vocabulary oracle_panel reads and re-exports its Brier / log-loss
/ Brier-skill arithmetic.

PRIMARY GATE METRIC (D15, Phase 1, 3 Dec 2026 — Wheatcroft 2019,
arXiv:1908.08980, Q1): LOG-LOSS (the ignorance score). Log-loss decides
whether a candidate model beats the market, whether a calibration map
ships, and whether a weight changes. Brier stays as the co-required
check for calibration-map shipping (calibration_gate.dual_score_gate
requires BOTH Brier and log-loss to improve — Foster & Hart 2026:
a Brier-only win does not guarantee a log-loss win). RPS is demoted to
a REPORTING SECONDARY, kept for cross-paper comparison only (the
literature reports it; the P4 benchmark band is stated in RPS) — it
decides nothing. ``headline_metrics`` below prints log-loss first.

RPS TARGETS KEPT (D15 rule): no RPS target is deleted until a backtest
on G.O.A.T.'s own picks confirms log-loss separates the engine from a
placebo better than RPS does (Q1's "What it needs"). Only 1 scored day
exists, so that backtest CANNOT run yet — ``discrimination_backtest``
returns "insufficient_data" with the TODO below min_n=300, and the RPS
targets in significance_gate.py stay, with the TODO recorded. See
PATCHES.md.

G.O.A.T. ADAPTATIONS:
  * `fair` is the raw implied probability of the price actually taken
    (1/odds), NOT a de-vigged fair -- a pick row carries only its own
    odds, not the full 1X2 ladder, so the market bar is "the price we
    took". Beating it is the honest bar. (ORACLE's panel uses the
    de-vigged fair; the difference is documented here and in the
    evidence doc, and the calibration loop never mixes the two.)
  * `p` is the board's raw_prob / 100 (the stated chance the selection
    wins). Pushes and half results (P/V/U) are excluded from the
    probability scores exactly as in ORACLE (p is the NO-PUSH
    conditional win probability); ROI uses every settled row.
  * MIN_SHOW_N stays 20 (a per-family hit rate below n=20 shows "too
    few"). MIN_REWEIGHT_N is 300 for G.O.A.T. -- the significance gate
    from the ORACLE import review (minN 300 blocks any weight move;
    ~263 scored rows at the 2 Dec 06:30 review are measurement-only).
    The panel still never acts on it; it is a flag a human reads.
"""

import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import oracle_panel as op

# D15 gate-metric constants (Q1, Wheatcroft 2019, arXiv:1908.08980).
PRIMARY_GATE_METRIC = "log_loss"
PRIMARY_GATE_METRIC_NAME = "log-loss (ignorance score)"
SECONDARY_GATE_METRIC = "brier"
SECONDARY_GATE_METRIC_NAME = "Brier score (co-required for map shipping)"
REPORTING_METRIC = "rps"
REPORTING_METRIC_NAME = "RPS (reporting secondary only — decides nothing)"
GATE_METRIC_MIN_N = 300  # same bar as MIN_REWEIGHT_N / the RPS gate
GATE_METRIC_SEED = 7

# Re-export ORACLE's verbatim arithmetic (single source of truth).
brier = op.brier
log_loss = op.log_loss
hit_rate_label = op.hit_rate_label
calibration_block = op.calibration_block
clv_block = op.clv_block
weekly_headline = op.weekly_headline
counts = op.counts
singles_phrase = op.singles_phrase

MIN_SHOW_N = 20
#: Below this many decisive rows no weight may ever be changed on the
#: evidence (G.O.A.T. significance gate, import review minN 300).
MIN_REWEIGHT_N = 300


def ledger_row_for_pick(pick):
    """One oracle_panel ledger row from one scoring pick row."""
    grade = pick.get("grade") or {}
    letter = grade.get("outcome")
    raw = pick.get("raw_prob")
    odds = pick.get("odds")
    clv = pick.get("clv") or {}
    return {
        "date": pick.get("date"),
        "eventId": pick.get("eventId"),
        "result": letter if letter in ("W", "L", "P", "V", "U") else None,
        "p": (float(raw) / 100.0) if raw is not None else None,
        "fair": (1.0 / float(odds)) if odds else None,
        "odds": odds,
        "pnl": grade.get("profit_units"),
        "closing_odds": clv.get("closing_odds") if clv.get("clv") == "available" else None,
        "clv": clv.get("clv_linear") if clv.get("clv") == "available" else None,
        "clv_suspect": (clv.get("clv") == "available" and not clv.get("usable", True)),
        "family": pick.get("market_family"),
    }


def calibration_block_for_picks(picks):
    """Brier / log-loss of p vs the taken price, claimed vs realised edge.

    Returns oracle_panel.calibration_block output over the pick rows,
    plus G.O.A.T. threshold notes. `fair` here is 1/odds (see the module
    docstring) -- the verdict text still reads "ORACLE" inside
    oracle_panel; the wrapper rewrites it to "G.O.A.T.".
    """
    rows = [ledger_row_for_pick(p) for p in picks]
    block = op.calibration_block(rows)
    block["thresholds"] = {"min_show_n": MIN_SHOW_N,
                           "min_reweight_n": MIN_REWEIGHT_N,
                           "note": "display only - nothing is re-weighted automatically; "
                                   "weight moves need n >= 300 decisive rows"}
    block["fair_definition"] = ("raw implied probability of the price taken "
                                "(1/odds), not a de-vigged fair -- a pick row "
                                "carries only its own odds")
    if block.get("verdict"):
        block["verdict"] = block["verdict"].replace("ORACLE", "G.O.A.T.")
    return block


def brier_skill_for_picks(picks):
    """(brier, brier_market, brier_skill, n) for a list of pick rows."""
    block = calibration_block_for_picks(picks)
    return (block.get("brier_oracle"), block.get("brier_market"),
            block.get("brier_skill"), block.get("n"))


# ── D15: log-loss as the primary gate metric (Q1) ────────────────────
# Wheatcroft 2019 (arXiv:1908.08980): in two football-forecasting
# simulation experiments the ignorance (log) score outperforms both RPS
# and Brier at identifying the better forecaster; RPS's
# distance-sensitivity adds nothing to the aims of using a scoring rule.
# The P1 pool-weight test already uses log-loss, so D15 aligns the gate,
# the calibration fit and the model comparison on one metric instead of
# three. Discrimination is not calibration: the reliability term (the P5
# triptych) still needs its own report, and a model can win on log-loss
# while being badly calibrated.

def rps_1x2(probs, outcome):
    """Ranked Probability Score for one 1X2 forecast — REPORTING ONLY.

    ``probs``: (p_home, p_draw, p_away); ``outcome``: "home"/"draw"/
    "away". RPS = mean over the two cumulative thresholds of (cum_p -
    cum_actual)^2. Lower is better. Kept for cross-paper comparison
    (the literature reports RPS; the P4 band 0.1925–0.21 is stated in
    RPS). It DECIDES nothing under D15 — do not gate on it. (Same
    arithmetic as significance_gate.rps; duplicated here so this module
    stays independent of the gate module.)
    """
    outcomes = ("home", "draw", "away")
    if outcome not in outcomes:
        raise ValueError("rps_1x2: unknown outcome %r" % (outcome,))
    p = [float(x) for x in probs]
    if len(p) != 3 or abs(sum(p) - 1.0) > 0.02:
        raise ValueError("rps_1x2: probs must be a 1X2 triple, got %r" % (probs,))
    actual = [1.0 if o == outcome else 0.0 for o in outcomes]
    cum_p = [sum(p[:i + 1]) for i in range(3)]
    cum_a = [sum(actual[:i + 1]) for i in range(3)]
    return sum((cp - ca) ** 2 for cp, ca in zip(cum_p, cum_a)) / 2.0


def _clip(p, eps=1e-12):
    return min(max(float(p), eps), 1.0 - eps)


def logloss_1x2(probs, outcome):
    """Log-loss (ignorance score, nats) for one 1X2 forecast — PRIMARY.

    ``probs``: (p_home, p_draw, p_away); ``outcome``: "home"/"draw"/
    "away". Lower is better. The primary gate metric (D15/Q1).
    """
    outcomes = ("home", "draw", "away")
    if outcome not in outcomes:
        raise ValueError("logloss_1x2: unknown outcome %r" % (outcome,))
    p = [float(x) for x in probs]
    if len(p) != 3:
        raise ValueError("logloss_1x2: probs must be a 1X2 triple, got %r" % (probs,))
    return -math.log(_clip(p[outcomes.index(outcome)]))


def headline_metrics(picks):
    """06:30 review headline numbers, log-loss first (D15).

    Wraps ``calibration_block_for_picks`` and re-orders the headline:
    log-loss (ours vs market) is the PRIMARY gate metric; Brier is the
    co-required secondary; RPS is not computable from pick rows (no 1X2
    triple on a pick row) and is reported as None with the reason.
    Returns the calibration block plus {"primary_metric": "log_loss",
    "headline": {"logloss_ours", "logloss_market", "logloss_skill",
    "brier_ours", "brier_market", "brier_skill", "rps": None,
    "rps_note": ...}, "n"}. Display only — nothing here changes a
    weight, a gate or a threshold.
    """
    block = calibration_block_for_picks(picks)
    l_o, l_m = block.get("logloss_oracle"), block.get("logloss_market")
    b_o, b_m = block.get("brier_oracle"), block.get("brier_market")
    logloss_skill = (1.0 - l_o / l_m) if (l_o is not None and l_m) else None
    block["primary_metric"] = PRIMARY_GATE_METRIC
    block["primary_metric_name"] = PRIMARY_GATE_METRIC_NAME
    block["secondary_metric"] = SECONDARY_GATE_METRIC
    block["reporting_metric"] = REPORTING_METRIC
    block["headline"] = {
        "logloss_ours": l_o, "logloss_market": l_m,
        "logloss_skill": (round(logloss_skill, 4)
                          if logloss_skill is not None else None),
        "brier_ours": b_o, "brier_market": b_m,
        "brier_skill": block.get("brier_skill"),
        "rps": None,
        "rps_note": ("RPS is a reporting secondary (D15): it is not "
                     "computable from pick rows (no 1X2 triple on a pick "
                     "row) and it decides nothing. Use rps_1x2 on scored "
                     "1X2 rows for cross-paper comparison."),
    }
    return block


def logloss_skill_for_picks(picks):
    """(logloss_ours, logloss_market, logloss_skill, n) for pick rows.

    The D15 mirror of ``brier_skill_for_picks`` — log-loss is now the
    primary headline, so it gets the same one-line accessor.
    """
    block = headline_metrics(picks)
    h = block["headline"]
    return (h["logloss_ours"], h["logloss_market"],
            h["logloss_skill"], block.get("n"))


def discrimination_backtest(model_probs, market_probs, placebo_probs,
                            outcomes, min_n=GATE_METRIC_MIN_N,
                            n_bootstrap=1000, seed=GATE_METRIC_SEED):
    """Backtest: does log-loss separate the engine from a placebo better
    than RPS does, on G.O.A.T.'s own picks? (D15/Q1 "What it needs".)

    ``model_probs`` / ``market_probs`` / ``placebo_probs``: parallel
    lists of 1X2 triples; ``outcomes``: parallel "home"/"draw"/"away".
    The placebo is a model known to add nothing (e.g. last season's
    ratings, or the market triple itself). For each metric (log-loss,
    RPS) the separation is the mean score difference (placebo minus
    model — positive = the model beats the placebo), with a paired 95%
    bootstrap CI, standardised by the bootstrap SE so the two metrics
    (different scales) can be compared. Returns {"status", "n",
    "min_n", "logloss": {...}, "rps": {...}, "verdict", "todo"}.

    Below min_n the backtest CANNOT run — status "insufficient_data",
    no separation is claimed, and the TODO is explicit: RPS targets
    MUST NOT be deleted until this backtest runs at n >= min_n. Only 1
    scored day exists today, so "insufficient_data" is the expected
    live outcome, recorded honestly — not a failure.
    """
    n = len(outcomes)
    result = {"backtest": ("D15 discrimination backtest — log-loss vs RPS "
                           "(Wheatcroft 2019, arXiv:1908.08980)"),
              "status": "ok", "n": n, "min_n": min_n,
              "logloss": {}, "rps": {}, "verdict": "",
              "todo": None}
    if n < min_n:
        result["status"] = "insufficient_data"
        result["verdict"] = (
            "Backtest cannot run yet: n=%d < min_n=%d scored 1X2 rows. "
            "No claim is made about log-loss vs RPS on G.O.A.T.'s own "
            "picks." % (n, min_n))
        result["todo"] = (
            "TODO (D15): do NOT delete any RPS target until this backtest "
            "runs at n >= %d and confirms log-loss separates the engine "
            "from a placebo better than RPS does. RPS targets in "
            "significance_gate.py stay until then (see PATCHES.md)." % min_n)
        return result
    if not (len(model_probs) == len(market_probs) == len(placebo_probs) == n):
        result["status"] = "refused"
        result["verdict"] = "REFUSED — model/market/placebo/outcome lists mismatch."
        return result

    def _sep(score_fn):
        diffs = [score_fn(pb, o) - score_fn(mo, o)
                 for mo, pb, o in zip(model_probs, placebo_probs, outcomes)]
        mean = sum(diffs) / n
        rng = random.Random(seed)
        means = []
        for _ in range(n_bootstrap):
            means.append(sum(diffs[rng.randrange(n)] for _ in range(n)) / n)
        means.sort()
        lo = means[int(n_bootstrap * 0.025)]
        hi = means[min(int(n_bootstrap * 0.975), n_bootstrap - 1)]
        var = sum((d - mean) ** 2 for d in diffs) / (n - 1) if n > 1 else 0.0
        se = math.sqrt(var / n) if var > 0 else 0.0
        return {"mean_separation": round(mean, 6),
                "ci95": [round(lo, 6), round(hi, 6)],
                "ci_excludes_zero": bool(lo > 0),
                "standardised_separation": (round(mean / se, 4)
                                            if se > 0 else None)}

    result["logloss"] = _sep(logloss_1x2)
    result["rps"] = _sep(rps_1x2)
    ll, rp = result["logloss"], result["rps"]
    if ll["standardised_separation"] is not None and rp["standardised_separation"] is not None:
        if ll["standardised_separation"] > rp["standardised_separation"]:
            result["verdict"] = (
                "CONFIRMED on G.O.A.T.'s own picks (n=%d): log-loss "
                "separates the engine from the placebo better than RPS "
                "(standardised separation %.2f vs %.2f). RPS targets may "
                "now be deleted, by human decision." % (
                    n, ll["standardised_separation"],
                    rp["standardised_separation"]))
        else:
            result["verdict"] = (
                "NOT CONFIRMED on G.O.A.T.'s own picks (n=%d): RPS "
                "separates at least as well as log-loss (standardised "
                "%.2f vs %.2f). RPS targets STAY; Wheatcroft's claim "
                "does not reproduce here — record the negative result." % (
                    n, rp["standardised_separation"],
                    ll["standardised_separation"]))
    else:
        result["verdict"] = (
            "Inconclusive: zero bootstrap SE on at least one metric "
            "(degenerate separation). RPS targets stay.")
    return result


# ── D21: predictability trend (Q12) ───────────────────────────────────
# Maimone & Yasseri 2019 (arXiv:1908.08991): over 26 years in 11 major
# leagues, football has become more predictable — games more predictable,
# inequality between teams up, home advantage vanishing. The review
# therefore reports a ROLLING predictability trend (Q12's "What it would
# change"): the hit rate of the market-implied favourite over a trailing
# window, beside the market's own mean log-loss on the same window.
# Two caveats, printed on every report: (1) "more predictable" is NOT
# "more edge" — predictability rising means strong teams win more, which
# the market already prices; if anything it means LESS edge is available.
# (2) The paper covers 11 MAJOR leagues only — do not extrapolate the
# trend to SportyBet's lower leagues. The trend is a regime-drift
# premise for the rolling re-fit (learning.rolling_windows), not a
# selection input: it never changes a pick.

def predictability_trend(triple_rows, window_days=30, step_days=7,
                         min_n=100):
    """Rolling predictability trend over scored 1X2 rows (D21/Q12).

    ``triple_rows``: dicts with "date" (ISO), "market_probs"
    (p_home, p_draw, p_away — the de-vigged market fair triple) and
    "outcome" ("home"/"draw"/"away"). Windows are the trailing windows
    from learning.rolling_windows (imported lazily so this module stays
    importable without learning.py). Per window: n, the market-favourite
    hit rate (fraction of rows where the highest-probability market
    outcome was the realised one; ties count as no favourite and are
    reported), the market mean log-loss, and the mean favourite
    probability (how strong the favourites were). Windows below min_n
    report "measurement_only". Returns {"windows": [...],
    "trend": {"first_window_favourite_hit_rate",
    "last_window_favourite_hit_rate", "delta_pts", "direction",
    "note": ...}, "caveats": [...]}. Rows without a usable triple or
    outcome are counted as skipped, never scored.
    """
    try:
        import learning as _learning
        _windows = _learning.rolling_windows
    except Exception:
        _windows = None
    dates = [str((r or {}).get("date") or "")[:10] for r in (triple_rows or [])
             if (r or {}).get("date")]
    if _windows is None:
        # Fallback: a single window over the whole span (no learning.py).
        windows = ([{"window_start": min(dates), "window_end": max(dates),
                     "window_days": window_days, "label": "current"}]
                   if dates else [])
    else:
        windows = _windows(dates, window_days=window_days, step_days=step_days)
    out = []
    skipped = 0
    for w in windows:
        fav_hits = fav_n = tie_n = 0
        ll_total = ll_n = 0
        fav_p_sum = 0.0
        n = 0
        for r in triple_rows or []:
            d = str((r or {}).get("date") or "")[:10]
            if not (w["window_start"] <= d <= w["window_end"]):
                continue
            probs = (r or {}).get("market_probs")
            outcome = (r or {}).get("outcome")
            try:
                p = [float(x) for x in probs]
                if len(p) != 3 or abs(sum(p) - 1.0) > 0.02:
                    raise ValueError("bad triple")
                oi = ("home", "draw", "away").index(outcome)
            except (TypeError, ValueError):
                skipped += 1
                continue
            n += 1
            fav = max(range(3), key=lambda i: p[i])
            if sum(1 for x in p if x == p[fav]) > 1:
                tie_n += 1
            else:
                fav_n += 1
                if fav == oi:
                    fav_hits += 1
            fav_p_sum += p[fav]
            ll_total += logloss_1x2(p, outcome)
            ll_n += 1
        out.append({
            "window_start": w["window_start"], "window_end": w["window_end"],
            "label": w.get("label", ""),
            "n": n,
            "favourite_hit_rate": (round(fav_hits / fav_n, 4)
                                   if fav_n else None),
            "favourite_n": fav_n, "favourite_hits": fav_hits,
            "favourite_ties": tie_n,
            "mean_favourite_probability": (round(fav_p_sum / n, 4)
                                           if n else None),
            "market_mean_logloss": (round(ll_total / ll_n, 4)
                                    if ll_n else None),
            "status": "ok" if n >= min_n else "measurement_only",
        })
    trend = {"first_window_favourite_hit_rate": None,
             "last_window_favourite_hit_rate": None,
             "delta_pts": None, "direction": "not measurable"}
    rated = [w for w in out if w["favourite_hit_rate"] is not None]
    # Windows list newest-first ("current" first); a trend runs oldest
    # -> newest, so the FIRST window is the oldest rated one.
    if len(rated) >= 2:
        first, last = rated[-1]["favourite_hit_rate"], rated[0]["favourite_hit_rate"]
        trend.update({
            "first_window_favourite_hit_rate": first,
            "last_window_favourite_hit_rate": last,
            "delta_pts": round((last - first) * 100.0, 2),
            "direction": ("rising" if last > first else
                          "falling" if last < first else "flat"),
        })
    elif len(rated) == 1:
        trend["first_window_favourite_hit_rate"] = rated[0]["favourite_hit_rate"]
        trend["last_window_favourite_hit_rate"] = rated[0]["favourite_hit_rate"]
        trend["delta_pts"] = 0.0
        trend["direction"] = "single window — no trend yet"
    return {
        "windows": out,
        "rows_skipped": skipped,
        "trend": trend,
        "min_n": min_n,
        "caveats": [
            "Rising predictability is NOT rising edge: strong teams "
            "winning more is already priced by the market; if anything "
            "it means LESS edge is available (Q12).",
            "Maimone & Yasseri cover 11 MAJOR leagues over 26 years — "
            "do not extrapolate this trend to SportyBet's lower leagues.",
            "This trend is a regime-drift premise for the rolling re-fit "
            "(D21); it never changes a pick.",
        ],
    }
