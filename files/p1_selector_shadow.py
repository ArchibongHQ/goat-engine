#!/usr/bin/env python3
"""P1 selector/calibration slices B — SHADOW ONLY (14 Dec 2026, slice 5/7).

Nothing here selects, books, or changes a live pick. Every function is
record-only: it ranks/scores copies of candidates and returns a log row
to compare against the live pick at settlement. Kill switches (env,
0/off/false/no) make each slice return None / write nothing, so a killed
shadow can never block board delivery. Promotion is never automatic:
clearing a bar only makes a slice eligible for owner review.

(a) Lower-bound selector: rank by chance - z*sd after shrinking chance
    toward the de-vigged market price; EV lower bound reported; thin
    data is a ranking penalty only, never an exclusion. Under-direction
    candidates are excluded from the shadow pick and recorded (never
    Under), matching live doctrine.
(b) Weights experiment: task weights 0.30/0.30/0.15/0.15/0.10 vs equal
    vs shrunk-halfway-to-equal, shadow ranking only. NOTE: live combined
    score weights in goat_scoring are 0.40/0.20/0.15/(0.15|0)/0.10 and
    reporting-only; this experiment does not touch them.
(c) Calibration ladder: <100/family identity only; 100-299 Beta shrunk
    toward identity; >=300/family Beta/Platt eligible; Venn-Abers
    comparison only at >=300 settled per occupied bin (FINAL-PLAN s8),
    bins frozen 14 Dec 2026 in venn_abers_bins / hypothesis registry
    H-2026-12-14-CAL (the old ad-hoc deciles were not a definition).
    Shadow compare reports log-loss/Brier; in-sample unless the caller
    passes a frozen holdout split (see hypothesis_registry).
"""
import json
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import venn_abers_bins as _vb  # noqa: E402

LB_ENV = "GOAT_P1_LB_SELECTOR"
WEIGHTS_ENV = "GOAT_P1_WEIGHTS_EXP"
CAL_ENV = "GOAT_P1_CAL_LADDER"

PROMOTION_BARS = {
    "lower_bound": {"min_paired_rows": 3000, "min_scored_days": 7,
                    "primary": "paired log-loss/Brier vs live and vs "
                               "de-vigged market, day-clustered CI < 0",
                    "roi": "reported, never the gate",
                    "doctrine_change": "explicit owner approval"},
    "weights": {"min_paired_rows": 3000, "min_scored_days": 7,
                "primary": "shadow top-1 log-loss/Brier vs current "
                           "weights, Holm-adjusted across schemes",
                "doctrine_change": "explicit owner approval"},
    "calibration": {"min_n_per_family": 300,
                    "venn_abers_min_n_per_bin": 300,
                    "primary": "frozen-holdout log-loss beats identity "
                               "and market, per family",
                    "doctrine_change": "explicit owner approval"},
}

WEIGHT_SCHEMES = {
    "current": (0.30, 0.30, 0.15, 0.15, 0.10),
    "equal": (0.20, 0.20, 0.20, 0.20, 0.20),
    # current shrunk halfway toward equal
    "shrunk": (0.25, 0.25, 0.175, 0.175, 0.15),
}
COMPONENTS = ("edge", "confidence", "data", "lowvar", "news")

_UNDER = re.compile(r"(?i)\bunder\s*\d|win either half\s*no\b|both halves under")


def enabled(env_name, env=None):
    """Record-only flag, default ON; 0/off/false/no is the kill switch."""
    val = (os.environ if env is None else env).get(env_name)
    if val is None:
        return True
    return str(val).strip().lower() not in ("0", "off", "false", "no", "")


def is_under_direction(cand):
    if cand.get("is_under") or cand.get("under_direction"):
        return True
    text = "%s %s" % (cand.get("market", ""), cand.get("outcome", ""))
    return bool(_UNDER.search(text))


def _prob(v):
    """Accept 0..1 or percent 0..100; return 0..1 or None."""
    if v is None:
        return None
    v = float(v)
    if v > 1.0:
        v /= 100.0
    return min(0.999, max(0.001, v))


# ---- (a) lower-bound selector -------------------------------------------

def score_candidate(cand, z=1.0, shrink_k=50.0, thin_penalty=0.03):
    p = _prob(cand.get("chance", cand.get("p", cand.get("raw_prob"))))
    if p is None:
        return None
    market = _prob(cand.get("fair_prob", cand.get("market_prob")))
    n = cand.get("n")
    if market is not None:
        w = (float(n) / (float(n) + shrink_k)) if n else 0.7
        p_shrunk = w * p + (1.0 - w) * market
    else:
        w, p_shrunk = 1.0, p
    sd = cand.get("sd")
    # Issue 454: sd from chance, same as leg_parity.compute_lb.
    sd = (float(sd) / 100.0 if sd is not None and float(sd) > 1 else
          float(sd)) if sd is not None else math.sqrt(p * (1 - p) / 30.0)
    lb = max(0.0, p_shrunk - z * sd)
    odds = cand.get("odds")
    thin = bool(cand.get("thin")) or (
        cand.get("data_score") is not None and float(cand["data_score"]) < 40)
    return {
        "market": cand.get("market"), "outcome": cand.get("outcome"),
        "family": cand.get("family"), "odds": odds,
        "chance": round(p, 4), "market_prob": market,
        "shrink_weight": round(w, 4), "chance_shrunk": round(p_shrunk, 4),
        "sd": round(sd, 4), "z": z, "chance_lb": round(lb, 4),
        "ev_point": round(p_shrunk * float(odds)
                          + (_prob(cand.get("p_push")) or 0.0) - 1, 4)
        if odds else None,
        # Push included (issue 454), same basis as ev_value.
        "ev_lb": round(lb * float(odds)
                       + (_prob(cand.get("p_push")) or 0.0) - 1, 4)
        if odds else None,
        "thin": thin, "thin_penalty": thin_penalty if thin else 0.0,
        "rank_score": round(lb - (thin_penalty if thin else 0.0), 4),
        "under_direction": is_under_direction(cand),
    }


def lower_bound_shadow(candidates, live_pick=None, env=None, **kw):
    """Shadow-log row vs live pick, or None if killed. Never mutates input."""
    if not enabled(LB_ENV, env):
        return None
    scored = [s for s in (score_candidate(dict(c), **kw)
                          for c in candidates) if s]
    excluded = [s for s in scored if s["under_direction"]]
    ranked = sorted((s for s in scored if not s["under_direction"]),
                    key=lambda s: (s["rank_score"],
                                   s["ev_lb"] if s["ev_lb"] is not None else -9),
                    reverse=True)
    pick = ranked[0] if ranked else None
    agrees = None
    if live_pick and pick:
        agrees = (pick["market"] == live_pick.get("market")
                  and pick["outcome"] == live_pick.get("outcome"))
    return {"track": "shadow", "slice": "p1_lower_bound",
            "shadow_pick": pick, "ranking": ranked,
            "excluded_under": excluded, "live_pick": live_pick,
            "agrees_with_live": agrees,
            "promotion_bar": PROMOTION_BARS["lower_bound"]}


# ---- (b) weights experiment ----------------------------------------------

def _component(cand, name):
    v = cand.get(name)
    if v is None:
        return 0.0
    v = float(v)
    return v / 100.0 if abs(v) > 1.0 else v


def weights_shadow(candidates, live_pick=None, env=None):
    if not enabled(WEIGHTS_ENV, env):
        return None
    rows = []
    for cand in candidates:
        if is_under_direction(cand):
            continue
        comps = {c: _component(cand, c) for c in COMPONENTS}
        scores = {name: round(sum(w * comps[c] for w, c in
                                  zip(weights, COMPONENTS)), 4)
                  for name, weights in WEIGHT_SCHEMES.items()}
        rows.append({"market": cand.get("market"),
                     "outcome": cand.get("outcome"),
                     "family": cand.get("family"),
                     "components": comps, "scores": scores})
    rankings, top = {}, {}
    for name in WEIGHT_SCHEMES:
        ordered = sorted(rows, key=lambda r: r["scores"][name], reverse=True)
        rankings[name] = ["%s|%s" % (r["market"], r["outcome"])
                          for r in ordered]
        top[name] = rankings[name][0] if ordered else None
    return {"track": "shadow", "slice": "p1_weights_experiment",
            "schemes": {k: list(v) for k, v in WEIGHT_SCHEMES.items()},
            "rows": rows, "rankings": rankings, "top": top,
            "all_agree_top": len(set(top.values())) <= 1,
            "live_pick": live_pick,
            "promotion_bar": PROMOTION_BARS["weights"]}


# ---- (c) calibration ladder ----------------------------------------------

def _logit(p):
    p = min(0.999, max(0.001, p))
    return math.log(p / (1 - p))


def _sigmoid(x):
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, x))))


def _fit_logistic(features, ys, ridge=1.0, iters=50):
    """Tiny IRLS logistic fit; ridge shrinks toward 0 (identity-ish)."""
    d = len(features[0])
    beta = [0.0] * d
    for _ in range(iters):
        grad = [0.0] * d
        hess = [[0.0] * d for _ in range(d)]
        for x, y in zip(features, ys):
            mu = _sigmoid(sum(b * xi for b, xi in zip(beta, x)))
            w = max(mu * (1 - mu), 1e-9)
            for i in range(d):
                grad[i] += x[i] * (y - mu)
                for j in range(d):
                    hess[i][j] += w * x[i] * x[j]
        for i in range(d):
            grad[i] -= ridge * beta[i]
            hess[i][i] += ridge
        # solve hess * step = grad (Gaussian elimination, d <= 3)
        aug = [row[:] + [grad[i]] for i, row in enumerate(hess)]
        for col in range(d):
            piv = max(range(col, d), key=lambda r: abs(aug[r][col]))
            aug[col], aug[piv] = aug[piv], aug[col]
            for r in range(d):
                if r != col and aug[col][col]:
                    f = aug[r][col] / aug[col][col]
                    aug[r] = [a - f * b for a, b in zip(aug[r], aug[col])]
        step = [aug[i][d] / aug[i][i] if aug[i][i] else 0.0
                for i in range(d)]
        beta = [b + s for b, s in zip(beta, step)]
        if max(abs(s) for s in step) < 1e-8:
            break
    return beta


def _metrics(ps, ys):
    n = len(ys)
    if not n:
        return {"n": 0, "logloss": None, "brier": None}
    ll = -sum(y * math.log(max(p, 1e-9)) + (1 - y) * math.log(max(1 - p, 1e-9))
              for p, y in zip(ps, ys)) / n
    br = sum((p - y) ** 2 for p, y in zip(ps, ys)) / n
    return {"n": n, "logloss": round(ll, 4), "brier": round(br, 4)}


def ladder_rung(n):
    if n < 100:
        return "identity_only"
    if n < 300:
        return "beta_shrunk"
    return "beta_platt_eligible"


def calibration_shadow(rows, env=None):
    """rows: [{family, p, y}] settled. Shadow compare per family.
    Bin counts use the frozen Venn-Abers bins (venn_abers_bins); the
    authoritative eligibility count, with its post-freeze window, is
    venn_abers_bins.eligibility_counter over dated settled rows."""
    if not enabled(CAL_ENV, env):
        return None
    by_family = {}
    for r in rows:
        p, y = _prob(r.get("p")), r.get("y")
        if p is None or y is None:
            continue
        by_family.setdefault(r.get("family") or "unknown", []).append((p, float(y)))
    out = {}
    for family, pairs in sorted(by_family.items()):
        ps, ys = [p for p, _ in pairs], [y for _, y in pairs]
        n = len(pairs)
        counts = [0] * len(_vb.LABELS)
        for p in ps:
            idx = _vb.bin_index(p)
            if idx is not None:
                counts[idx] += 1
        entry = {"n": n, "rung": ladder_rung(n),
                 "identity": _metrics(ps, ys),
                 "bin_counts": counts, "bin_labels": _vb.LABELS,
                 "venn_abers_eligible": False, "beta": None, "platt": None}
        entry["venn_abers_eligible"] = all(
            c >= _vb.MIN_PER_BIN for c in counts if c > 0) and n >= 300
        entry["venn_abers_shortfall"] = sum(
            max(0, _vb.MIN_PER_BIN - c) for c in counts if c > 0)
        if n >= 100 and 0 < sum(ys) < n:
            # Beta calibration: logit(q)=a+b*log(p)-c*log(1-p); ridge
            # stronger below 300 so the fit shrinks toward identity.
            ridge = 10.0 if n < 300 else 1.0
            feats = [[1.0, math.log(p), -math.log(1 - p)] for p in ps]
            beta = _fit_logistic(feats, ys, ridge=ridge)
            entry["beta"] = {"coef": [round(b, 4) for b in beta],
                             **_metrics([_sigmoid(sum(b * x for b, x in
                                                       zip(beta, f)))
                                         for f in feats], ys)}
        if n >= 300 and 0 < sum(ys) < n:
            feats = [[1.0, _logit(p)] for p in ps]
            coef = _fit_logistic(feats, ys, ridge=1.0)
            entry["platt"] = {"coef": [round(c, 4) for c in coef],
                              **_metrics([_sigmoid(coef[0] + coef[1] * f[1])
                                          for f in feats], ys)}
        out[family] = entry
    return {"track": "shadow", "slice": "p1_calibration_ladder",
            "families": out, "in_sample": True,
            "venn_abers_bin_definition": _vb.BIN_DEFINITION,
            "note": "in-sample shadow compare; promotion needs frozen "
                    "holdout (hypothesis_registry)",
            "promotion_bar": PROMOTION_BARS["calibration"]}


def sample_size_report(rows):
    """Printable per-family sample sizes vs ladder/Venn-Abers bars."""
    result = calibration_shadow(rows, env={})
    lines = ["family                 n  rung                  "
             "to300  min_bin  venn_abers(>=300/bin)"]
    for family, e in result["families"].items():
        occupied = [c for c in e["bin_counts"] if c > 0]
        lines.append("%-20s %5d  %-20s %5d  %7d  %s" % (
            family, e["n"], e["rung"], max(0, 300 - e["n"]),
            min(occupied) if occupied else 0,
            "ELIGIBLE" if e["venn_abers_eligible"] else "not yet"))
    return "\n".join(lines)


def shadow_log_for_board(fixtures, env=None):
    """fixtures: [{eventId, candidates, live_pick}]. Record-only rows;
    killed slices are omitted. Safe to call beside board building."""
    rows = []
    for fx in fixtures:
        row = {"eventId": fx.get("eventId"), "track": "shadow"}
        lb = lower_bound_shadow(fx.get("candidates") or [],
                                fx.get("live_pick"), env=env)
        if lb:
            row["lower_bound"] = lb
        wt = weights_shadow(fx.get("candidates") or [],
                            fx.get("live_pick"), env=env)
        if wt:
            row["weights"] = wt
        if len(row) > 2:
            rows.append(row)
    return rows


def write_jsonl(rows, path):
    with open(path, "a", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, sort_keys=True) + "\n")
    return len(rows)
