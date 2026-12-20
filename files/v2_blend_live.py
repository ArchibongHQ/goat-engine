"""GOAT v2 blend, live best-evidence arm plus logged measurement.

The live arm is consumed in the decision: adaptive weight when
source strength is present, else the 20/80 model/fair blend.
Other arms are logged and scored. That scoring is measurement,
not a shadow deployment: no logged arm changes a pick, and the
live arm is the one in use today. Promotion of a different arm
to live still needs the full bar in evaluate_promotion plus
owner approval. No wording here claims proven accuracy.
"""
import math

EPS = 1e-9
MIN_ROWS = 300
MIN_DAYS = 30
MIN_COVERAGE = 0.90


def _clip(p):
    return min(1 - EPS, max(EPS, float(p)))


def arms(model_p, fair_p, source_strength=None):
    """Return every arm chance for one pick, paired on one row.

    Adaptive weight moves with source strength in [0, 1] and stays
    inside [0.05, 0.50], so neither input is ever ignored. A
    missing strength marks the adaptive arm not scoreable (None).
    It never fills a default that makes the arm look stronger.
    """
    m, f = _clip(model_p), _clip(fair_p)
    out = {
        "model": m,
        "live_20_80": 0.20 * m + 0.80 * f,
        "logged_35_65": 0.35 * m + 0.65 * f,
        "fair": f,
        "adaptive": None,
        "adaptive_weight": None,
    }
    if source_strength is not None:
        s = min(1.0, max(0.0, float(source_strength)))
        w = 0.05 + 0.45 * s
        out["adaptive_weight"] = w
        out["adaptive"] = w * m + (1 - w) * f
    return out


def live_chance(model_p, fair_p, source_strength=None):
    """Best-evidence live chance consumed by the decision today."""
    a = arms(model_p, fair_p, source_strength)
    if a["adaptive"] is not None:
        return a["adaptive"], "adaptive"
    return a["live_20_80"], "live_20_80"


def live_pick(pick, model_p, fair_p, source_strength=None):
    """Apply the live arm to a pick; log other arms for scoring."""
    chance, arm = live_chance(model_p, fair_p, source_strength)
    out = dict(pick)
    out["chance"] = chance
    out["blend_arm"] = arm
    return {"live_pick": out, "arms": arms(model_p, fair_p, source_strength),
            "live_arm": arm, "live_changed": True,
            "logged_arms_are_measurement_only": True}


def brier(rows, arm):
    vals = [(_clip(r[arm]) - r["outcome"]) ** 2 for r in rows if r.get(arm) is not None]
    return sum(vals) / len(vals) if vals else None


def log_loss(rows, arm):
    vals = []
    for r in rows:
        if r.get(arm) is None:
            continue
        p = _clip(r[arm])
        vals.append(-(r["outcome"] * math.log(p) + (1 - r["outcome"]) * math.log(1 - p)))
    return sum(vals) / len(vals) if vals else None


def clv(rows):
    """Mean taken odds over closing odds minus one, rows with closing only."""
    vals = [r["taken_odds"] / r["closing_odds"] - 1.0
            for r in rows if r.get("closing_odds")]
    return sum(vals) / len(vals) if vals else None


def score(rows):
    """Paired scoring. Rows missing any arm are excluded and counted."""
    decided = [r for r in rows if r.get("outcome") in (0, 1)]
    paired = [r for r in decided
              if all(r.get(a) is not None for a in ("model", "live_20_80", "fair", "adaptive"))]
    missing = len(decided) - len(paired)
    days = sorted({r["date"] for r in paired if r.get("date")})
    with_closing = [r for r in paired if r.get("closing_odds")]
    result = {"paired_rows": len(paired), "missing_rows": missing,
              "scored_days": len(days), "dates": days,
              "closing_coverage": (len(with_closing) / len(paired)) if paired else 0.0}
    for arm in ("model", "live_20_80", "logged_35_65", "fair", "adaptive"):
        result[arm] = {"brier": brier(paired, arm), "log_loss": log_loss(paired, arm)}
    result["clv"] = clv(paired)
    return result


def _logit(p):
    p = _clip(p)
    return math.log(p / (1 - p))


def fit_beta_correction(past_rows, min_rows=50):
    """Fit logit(outcome) = a*logit(claim) + b on past rows only.

    Deterministic Newton steps with light shrinkage toward a=1, b=0.
    Refuses below min_rows instead of guessing.
    """
    rows = [r for r in past_rows if r.get("outcome") in (0, 1) and r.get("claim") is not None]
    if len(rows) < min_rows:
        return {"ok": False, "reason": "too_few_rows", "rows": len(rows)}
    a, b = 1.0, 0.0
    for _ in range(50):
        ga = gb = haa = hab = hbb = 0.0
        for r in rows:
            x, y = _logit(r["claim"]), r["outcome"]
            p = 1.0 / (1.0 + math.exp(-(a * x + b)))
            d, w = p - y, max(p * (1 - p), EPS)
            ga += d * x; gb += d; haa += w * x * x; hab += w * x; hbb += w
        ga += 0.01 * (a - 1.0); gb += 0.01 * b; haa += 0.01; hbb += 0.01
        det = haa * hbb - hab * hab
        if abs(det) < EPS:
            break
        da = (ga * hbb - gb * hab) / det
        db = (haa * gb - hab * ga) / det
        a -= da; b -= db
        if abs(da) < 1e-10 and abs(db) < 1e-10:
            break
    return {"ok": True, "a": a, "b": b, "rows": len(rows)}


def apply_beta_correction(fit, claim):
    if not fit.get("ok"):
        return None
    z = fit["a"] * _logit(claim) + fit["b"]
    return _clip(1.0 / (1.0 + math.exp(-z)))


def walk_forward(rows, min_rows=50):
    """Score each date with a fit from earlier dates only. No leakage."""
    out = []
    dates = sorted({r["date"] for r in rows})
    for day in dates:
        past = [r for r in rows if r["date"] < day]
        fit = fit_beta_correction(past, min_rows=min_rows)
        for r in [x for x in rows if x["date"] == day]:
            row = dict(r)
            row["beta"] = apply_beta_correction(fit, r["claim"]) if r.get("claim") is not None else None
            row["fit_rows"] = fit.get("rows", 0)
            out.append(row)
    return out


def evaluate_promotion(rows, candidate="adaptive", live_clv=None,
                       rollback_drill_passed=False, owner_approved=False):
    """Full Phase 3 bar. Every part must pass. Nothing auto-promotes."""
    s = score(rows)
    reasons = []
    if s["paired_rows"] < MIN_ROWS:
        reasons.append("rows_below_300")
    if s["scored_days"] < MIN_DAYS:
        reasons.append("days_below_30")
    cand, live, fair = s.get(candidate, {}), s["live_20_80"], s["fair"]
    for metric in ("brier", "log_loss"):
        if cand.get(metric) is None or live.get(metric) is None or fair.get(metric) is None:
            reasons.append(metric + "_missing")
        elif not (cand[metric] < live[metric] and cand[metric] < fair[metric]):
            reasons.append(metric + "_does_not_beat_live_and_fair")
    if s["closing_coverage"] < MIN_COVERAGE:
        reasons.append("closing_coverage_below_90")
    if s["clv"] is None or live_clv is None:
        reasons.append("clv_missing")
    elif s["clv"] < live_clv:
        reasons.append("clv_worse")
    if not rollback_drill_passed:
        reasons.append("rollback_drill_not_passed")
    if not owner_approved:
        reasons.append("owner_approval_missing")
    return {"promote": not reasons, "reasons": reasons, "score": s}
