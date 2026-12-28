#!/usr/bin/env python3
"""P2 joint-slip honesty + xG-fallback/APWin — labelled/shadow (14 Dec 2026).

FINAL-PLAN P2-1/P2-2 as strengthened in s8 (R18/R7). Nothing here
selects, books, rebuilds or removes a leg. It only:
 1. prints/records per slip the naive, dependence-adjusted and
    conservative lower-bound joint hit probability, the Goal Rush vs
    3-odds overlap (Jaccard + leg-sharing vs the <=70% cap, warn
    only — Goal Rush is a sanctioned duplicate of the 3-odds pool
    that accumulates past it, so containment of the smaller slip is
    expected by design and is reported, never silently rebuilt), and
    lottery labelling for sub-1% large accas;
 2. labels xG-fallback picks (xg_kind != real, or a low-coverage day)
    into a separate calibration bucket, provides a shots/corners
    fallback lambda estimator in shadow with widened sd, and APWin
    missingness / IPW / placebo tooling (APWin stays shadow, never
    blended, picks unchanged until validation + owner promotion).

Kill switches (env, 0/off/false/no): GOAT_P2_JOINT_HONESTY,
GOAT_P2_XG_FALLBACK. The day-effect fit is refit nightly from every
settled scores.json by morning_scoring.py (fail-open hook, after the
final morning scores land; the 23:59 scorecard is partial, so it is
not the refit point), or manually: p2_joint_xg.py --refit. A killed slice returns None / writes nothing and
can never block board delivery. Promotion is never automatic.
Stdlib only.
"""
import argparse
import glob
import json
import math
import os
import random
import stat
import tempfile

try:
    import slip_honesty as _sh
except Exception:  # pragma: no cover - partial landing
    _sh = None

JOINT_ENV = "GOAT_P2_JOINT_HONESTY"
XG_ENV = "GOAT_P2_XG_FALLBACK"
INTERIM_RHO = 0.05          # slip_honesty.CORRELATION_RHO, unfitted
INTERIM_DAY_SD = 0.03       # calibration sd until settled residuals fit it
LEG_SHARING_CAP = 0.70      # R18: <=70% leg-sharing between "different" slips
LOTTERY_MAX_JOINT = 0.01    # sub-1% large acca = lottery ticket
LOTTERY_MIN_LEGS = 10
LOW_XG_COVERAGE = 0.20      # real-xG share below this = fallback day
# Interim shots->goals coefficients (shadow, unfitted): ~0.11 goals/shot,
# ~0.30 goals/shot-on-target in top leagues; corners alone are weak
# (~0.03/corner) and get the widest sd. Fit on settled data before use.
GOALS_PER_SHOT = 0.11
GOALS_PER_SOT = 0.30
GOALS_PER_CORNER = 0.03

PROMOTION_BARS = {
    "joint_honesty": {"mode": "labelled print/record only",
                      "copula_upgrade": "only if measured residual "
                                        "correlation materially > 0",
                      "leg_sharing_cap": "warn-only; enforcing it by "
                                         "rebuilding slips needs an "
                                         "explicit owner decision "
                                         "(Goal Rush duplicate sanctioned "
                                         "13 Dec 2026)"},
    "xg_fallback": {"min_n_per_bucket": 300, "min_scored_days": 7,
                    "primary": "fallback bucket Brier/log-loss vs real "
                               "bucket and vs market, day-clustered CI",
                    "doctrine_change": "explicit owner approval"},
    "apwin": {"min_paired_rows": 3000, "min_scored_days": 7,
              "primary": "paired Brier/log-loss vs live, IPW-adjusted, "
                         "placebo must not reproduce the gain",
              "roi": "reported, never the gate",
              "doctrine_change": "explicit owner approval"},
}


def enabled(env_name, env=None):
    val = (os.environ if env is None else env).get(env_name)
    if val is None:
        return True
    return str(val).strip().lower() not in ("0", "off", "false", "no", "")


def _num(v):
    if isinstance(v, bool) or v is None:
        return None
    try:
        out = float(v)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _prob(v):
    v = _num(v)
    if v is None:
        return None
    if v > 1.0:
        v /= 100.0
    return min(0.999, max(0.001, v)) if 0.0 < v < 1.0 or v == 1.0 else None


# ---------------------------------------------------------- day effect

def estimate_day_effect(rows):
    """Residual day-effect from settled decisive picks.

    rows: [{date, p (0..1 or %), y (0/1)}]. One-way random-effects ICC
    on residuals r = y - p (ANOVA estimator), clamped [0, 0.5], plus
    the sd of day-mean residuals (calibration sd for the lower
    bound). Insufficient data (<3 days or <30 rows) returns
    status='insufficient' with rho=None — callers must label the
    interim rho as interim, never as measured."""
    by_day = {}
    for r in rows or []:
        p, y = _prob(r.get("p", r.get("confidence"))), _num(r.get("y"))
        if p is None or y not in (0.0, 1.0) or not r.get("date"):
            continue
        by_day.setdefault(str(r["date"])[:10], []).append(y - p)
    days = {d: v for d, v in by_day.items() if v}
    n = sum(len(v) for v in days.values())
    if len(days) < 3 or n < 30:
        return {"status": "insufficient", "rho": None, "day_sd": None,
                "n_rows": n, "n_days": len(days),
                "note": "need >=3 days and >=30 decisive settled picks"}
    grand = sum(sum(v) for v in days.values()) / n
    ss_between = sum(len(v) * (sum(v) / len(v) - grand) ** 2
                     for v in days.values())
    ss_within = sum((x - sum(v) / len(v)) ** 2
                    for v in days.values() for x in v)
    k = len(days)
    msb = ss_between / (k - 1)
    msw = ss_within / (n - k) if n > k else 0.0
    n0 = (n - sum(len(v) ** 2 for v in days.values()) / n) / (k - 1)
    var_day = max(0.0, (msb - msw) / n0) if n0 > 0 else 0.0
    rho = var_day / (var_day + msw) if (var_day + msw) > 0 else 0.0
    means = [sum(v) / len(v) for v in days.values()]
    mean_of_means = sum(means) / k
    day_sd = math.sqrt(sum((m - mean_of_means) ** 2 for m in means) / k)
    return {"status": "measured", "rho": round(min(0.5, rho), 4),
            "day_sd": round(day_sd, 4), "n_rows": n, "n_days": k,
            "mean_residual": round(grand, 4),
            "day_mean_residuals": {d: round(sum(v) / len(v), 4)
                                   for d, v in sorted(days.items())}}


def settled_rows_from_scores(paths):
    """Decisive (date, confidence, y) rows from scores.json files."""
    rows = []
    for path in paths or []:
        try:
            doc = json.load(open(path))
        except Exception:
            continue
        date = str(doc.get("date") or "")[:10]
        for pick in doc.get("picks") or []:
            grade = pick.get("grade")
            word = grade.get("outcome_word") if isinstance(grade, dict) \
                else grade
            if word in ("win", "loss") and pick.get("confidence"):
                rows.append({"date": date, "p": pick["confidence"],
                             "y": 1 if word == "win" else 0})
    return rows


# ---------------------------------------------------------- joint honesty

def joint_honesty(slip_name, legs, combined_odds=None, day_effect=None,
                  env=None):
    """Naive / dependence-adjusted / conservative lower-bound joint.

    naive: prod(claimed confidence) — independence, as printed before.
    dependence_adjusted: slip_honesty honest estimate (shrink to
      market anchor once, equicorrelated copula at rho, leg-count
      haircut). rho is the measured day-effect ICC when supplied,
      else the interim 0.05, labelled either way. Positive rho raises
      P(all win) for p>0.5 legs; the shrink/haircut are the deflators.
    conservative_lower_bound: prod(max(0.001, p*_i - 1.28*day_sd))
      over shrunk legs p* — a one-sided ~90% calibration-uncertainty
      bound, capped at the dependence-adjusted value.
    lottery: True when >=10 legs and adjusted joint < 1% (or the
      category is lottery_ticket); the label prints the honest rate,
      never a vague ~0%."""
    if not enabled(JOINT_ENV, env):
        return None
    legs = list(legs or [])
    de = day_effect or {}
    measured = de.get("status") == "measured" and de.get("rho") is not None
    rho = float(de["rho"]) if measured else INTERIM_RHO
    day_sd = float(de["day_sd"]) if measured and de.get("day_sd") \
        else INTERIM_DAY_SD
    if _sh is None:
        return {"slip": slip_name, "status": "unavailable",
                "note": "slip_honesty.py not importable"}
    est = _sh.honest_hit_rate(legs, rho=rho)
    naive, adjusted = est["claimed"], est["honest"]
    lower = None
    if naive is not None:
        lower = 1.0
        for leg in legs:
            c = _sh.leg_claimed_prob(leg)
            if c is None:
                continue
            odds = _num(leg.get("odds"))
            anchor = 1.0 / odds if odds and odds > 1.0 else c
            p_star = (1.0 - _sh.SHRINK_TO_MARKET) * c \
                + _sh.SHRINK_TO_MARKET * anchor
            lower *= max(0.001, p_star - 1.28 * day_sd)
        if adjusted is not None:
            lower = min(lower, adjusted)
    lottery = bool(legs) and (slip_name == "lottery_ticket" or (
        len(legs) >= LOTTERY_MIN_LEGS and adjusted is not None
        and adjusted < LOTTERY_MAX_JOINT))
    return {
        "slip": slip_name, "status": est["status"], "n_legs": len(legs),
        "n_priced": est["n_priced"], "n_unpriced": est["n_unpriced"],
        "naive_joint": naive, "dependence_adjusted_joint": adjusted,
        "conservative_lower_bound_joint": lower,
        "rho": rho, "rho_source": "measured_day_effect" if measured
        else "interim_unfitted",
        "day_sd": day_sd, "day_effect_n_rows": de.get("n_rows"),
        "day_effect_n_days": de.get("n_days"),
        "combined_odds": combined_odds,
        "lottery": lottery,
        "lottery_label": ("Lottery ticket, honest joint hit rate %s; "
                          "expect to lose this stake" % fmt_pct(adjusted))
        if lottery else None,
        "promotion_bars": PROMOTION_BARS["joint_honesty"],
    }


def fmt_pct(p):
    if p is None:
        return "not priced"
    pct = p * 100.0
    if pct >= 10:
        return "%.1f%%" % pct
    if pct >= 1:
        return "%.2f%%" % pct
    if pct >= 0.01:
        return "%.3f%%" % pct
    return "%.4f%%" % pct


def joint_line(joint):
    """One board line for a joint_honesty dict ('' when absent)."""
    if not joint or joint.get("naive_joint") is None:
        return ""
    line = ("Joint hit rate: naive %s, dependence adjusted %s "
            "(shrinkage, copula and haircut applied, correlation %.3f, %s), conservative "
            "lower bound %s"
            % (fmt_pct(joint["naive_joint"]),
               fmt_pct(joint["dependence_adjusted_joint"]),
               joint["rho"], joint["rho_source"].replace("_", " "),
               fmt_pct(joint["conservative_lower_bound_joint"])))
    if joint.get("lottery_label"):
        line += " · " + joint["lottery_label"]
    return line


def slip_overlap(legs_a, legs_b, cap=LEG_SHARING_CAP,
                 name_a="goal_rush", name_b="three_odds"):
    """Overlap audit between two slips. Warn-only, never rebuilds.

    Reports Jaccard and leg-sharing (shared / smaller slip). The R18
    <=70% cap is checked on leg-sharing; Goal Rush contains the
    3-odds legs by sanctioned design (13 Dec 2026 duplicate that
    accumulates past the band), so a cap warning there records the
    decision instead of silently rebuilding either slip."""
    def ids(legs):
        return {str(l.get("eventId")) for l in legs or []
                if isinstance(l, dict) and l.get("eventId")}
    a, b = ids(legs_a), ids(legs_b)
    shared = a & b
    union = a | b
    jaccard = len(shared) / len(union) if union else None
    sharing = len(shared) / min(len(a), len(b)) if a and b else None
    over = sharing is not None and sharing > cap
    return {
        "slip_a": name_a, "slip_b": name_b, "n_a": len(a), "n_b": len(b),
        "n_shared": len(shared), "jaccard": None if jaccard is None
        else round(jaccard, 4),
        "leg_sharing": None if sharing is None else round(sharing, 4),
        "leg_sharing_cap": cap, "cap_exceeded": over,
        "action": "warn_only_no_rebuild" if over else "within_cap",
        "decision": ("Goal Rush is a sanctioned duplicate of the "
                     "3-odds pool accumulating past the band (13 Dec "
                     "2026); containment of the smaller slip is by "
                     "design. Enforcing the cap by rebuilding needs "
                     "an explicit owner decision."
                     if {name_a, name_b} == {"goal_rush", "three_odds"}
                     else "warn only; no silent rebuild"),
    }


def overlap_line(overlap):
    if not overlap or overlap.get("jaccard") is None or \
            overlap.get("leg_sharing") is None or \
            overlap.get("leg_sharing_cap") is None:
        return ""
    line = ("Overlap %s vs %s: Jaccard %.3f · leg-sharing %.1f%% "
            "(cap %.0f%%)%s"
            % (overlap["slip_a"], overlap["slip_b"], overlap["jaccard"],
               100 * overlap["leg_sharing"], 100 * overlap["leg_sharing_cap"],
               ", overlap cap exceeded, warning only, no rebuild (sanctioned "
               "duplicate; see decision record)"
               if overlap["cap_exceeded"] else ""))
    return line


# ---------------------------------------------------------- xG fallback

def xg_bucket(verdict):
    """Calibration bucket for one pick. APWin never counts as real xG:
    it is a separate shadow column, so a pick with only APWin cover is
    still fallback for calibration purposes."""
    kind = str((verdict or {}).get("xg_kind") or "none").strip().lower()
    if kind == "real":
        return "xg_real"
    if kind in ("proxy", "mirrored"):
        return "xg_" + kind
    return "xg_fallback"


def xg_coverage(verdicts):
    rows = [v for v in verdicts or [] if isinstance(v, dict)]
    counts = {}
    for v in rows:
        counts[xg_bucket(v)] = counts.get(xg_bucket(v), 0) + 1
    n = len(rows)
    real_share = counts.get("xg_real", 0) / n if n else None
    return {"n": n, "counts": counts,
            "real_share": None if real_share is None
            else round(real_share, 4),
            "low_coverage": bool(n and real_share < LOW_XG_COVERAGE),
            "low_coverage_threshold": LOW_XG_COVERAGE}


def xg_fallback_label(verdict, coverage=None, env=None):
    """Board label for a fallback pick, None for real-xG picks."""
    if not enabled(XG_ENV, env):
        return None
    bucket = xg_bucket(verdict)
    if bucket == "xg_real":
        return None
    cov = coverage or {}
    share = cov.get("real_share")
    share_txt = ("day real-xG coverage %.1f%%" % (100 * share)
                 if share is not None else "day real-xG coverage unknown")
    return ("xG-fallback pick (%s; %s) — calibrated separately, "
            "never blended with real-xG picks" % (bucket, share_txt))


def separate_calibration(rows, env=None):
    """Per-bucket calibration. rows: [{p, y, bucket|xg_kind}].
    Buckets are never pooled; fallback numbers stand alone."""
    if not enabled(XG_ENV, env):
        return None
    buckets = {}
    for r in rows or []:
        p, y = _prob(r.get("p", r.get("confidence"))), _num(r.get("y"))
        if p is None or y not in (0.0, 1.0):
            continue
        bucket = r.get("bucket") or xg_bucket(r)
        buckets.setdefault(bucket, []).append((p, y))
    out = {}
    for bucket, pairs in sorted(buckets.items()):
        n = len(pairs)
        out[bucket] = {
            "n": n,
            "mean_claimed": round(sum(p for p, _ in pairs) / n, 4),
            "hit_rate": round(sum(y for _, y in pairs) / n, 4),
            "gap_pp": round(100 * (sum(p for p, _ in pairs)
                                   - sum(y for _, y in pairs)) / n, 2),
            "brier": round(sum((p - y) ** 2 for p, y in pairs) / n, 4),
            "log_loss": round(-sum(y * math.log(p)
                                   + (1 - y) * math.log(1 - p)
                                   for p, y in pairs) / n, 4),
            "promotion_ready": n >= PROMOTION_BARS["xg_fallback"]
            ["min_n_per_bucket"],
        }
    return {"buckets": out, "pooled": False,
            "promotion_bars": PROMOTION_BARS["xg_fallback"]}


def fallback_lambda(stats, env=None):
    """Shots/corners fallback expected-goals estimator — SHADOW ONLY.

    stats: {shots_for, sot_for, corners_for} per match (any subset).
    Prefers shots-on-target, then shots, then corners (weakest).
    sd is widened vs Poisson (factor 1.5 shots-based, 2.0 corners)
    because the coefficients are interim and unfitted (R7). Returns
    None when no usable input — never invents a lambda."""
    if not enabled(XG_ENV, env):
        return None
    stats = stats or {}
    sot, shots, corners = (_num(stats.get("sot_for")),
                           _num(stats.get("shots_for")),
                           _num(stats.get("corners_for")))
    if sot is not None and sot >= 0:
        lam, basis, widen = sot * GOALS_PER_SOT, "shots_on_target", 1.5
    elif shots is not None and shots >= 0:
        lam, basis, widen = shots * GOALS_PER_SHOT, "shots", 1.5
    elif corners is not None and corners >= 0:
        lam, basis, widen = corners * GOALS_PER_CORNER, "corners", 2.0
    else:
        return None
    lam = max(0.05, lam)
    return {"lambda": round(lam, 3), "basis": basis, "shadow": True,
            "affects_selections": False,
            "sd": round(math.sqrt(lam) * widen, 3),
            "sd_widening_factor": widen,
            "note": "interim unfitted coefficients; shadow only until "
                    "settled-data fit clears the promotion bar"}


# ---------------------------------------------------------- APWin tooling

def apwin_rows(fixtures, apwin_doc):
    """Join fixture list to an apwin_xg_shadow doc. One row per
    fixture: present only when BOTH teams carry APWin xG (the usable
    pair), plus level/league strata and shadow lambdas when present."""
    shadow = (apwin_doc or {}).get("fixtures") or {}
    rows = []
    for fx in fixtures or []:
        entry = shadow.get(str(fx.get("eventId"))) or {}
        home, away = entry.get("home") or {}, entry.get("away") or {}
        present = home.get("apwin_xg") is not None \
            and away.get("apwin_xg") is not None
        rows.append({
            "eventId": fx.get("eventId"), "league": fx.get("league"),
            "level": fx.get("level") or "Senior",
            "apwin_present": present,
            "apwin_any": home.get("apwin_xg") is not None
            or away.get("apwin_xg") is not None,
            "shadow_lambda_home": entry.get("shadow_lambda_home"),
            "shadow_lambda_away": entry.get("shadow_lambda_away"),
        })
    return rows


def apwin_missingness(rows, env=None):
    """Coverage + missingness by level and league. Missingness that
    tracks level/league is not random: unadjusted APWin comparisons
    would compare different fixture populations."""
    if not enabled(XG_ENV, env):
        return None
    rows = list(rows or [])
    def cov(sub):
        n = len(sub)
        present = sum(1 for r in sub if r.get("apwin_present"))
        return {"n": n, "present": present,
                "coverage": round(present / n, 4) if n else None}
    by_level, by_league = {}, {}
    for r in rows:
        by_level.setdefault(str(r.get("level") or "Senior"), []).append(r)
        by_league.setdefault(str(r.get("league") or "unknown"),
                             []).append(r)
    league_cov = {k: cov(v) for k, v in by_league.items() if len(v) >= 3}
    return {"overall": cov(rows),
            "by_level": {k: cov(v) for k, v in sorted(by_level.items())},
            "by_league_min3": dict(sorted(
                league_cov.items(),
                key=lambda kv: (kv[1]["coverage"] is None,
                                kv[1]["coverage"]))),
            "note": "present = both teams carry APWin xG; shadow only"}


def apwin_ipw(rows, value_key="shadow_lambda_home", env=None):
    """Inverse-propensity-weighted mean of a shadow value.

    Propensity = APWin coverage within the row's level stratum
    (stabilised, clipped weights [0.1, 10]). Compares the naive
    covered-only mean with the IPW mean over all fixtures: a large
    gap means coverage selection, not APWin signal, drives the naive
    number. Rows need apwin_present, level and the value."""
    if not enabled(XG_ENV, env):
        return None
    rows = list(rows or [])
    strata = {}
    for r in rows:
        strata.setdefault(str(r.get("level") or "Senior"), []).append(r)
    propensity = {}
    for level, sub in strata.items():
        propensity[level] = (sum(1 for r in sub if r.get("apwin_present"))
                             / len(sub)) if sub else 0.0
    overall_p = (sum(1 for r in rows if r.get("apwin_present"))
                 / len(rows)) if rows else 0.0
    covered = [(r, _num(r.get(value_key))) for r in rows
               if r.get("apwin_present")]
    covered = [(r, v) for r, v in covered if v is not None]
    if not covered or overall_p == 0:
        return {"status": "insufficient", "n_covered": len(covered),
                "propensity_by_level": propensity}
    naive = sum(v for _, v in covered) / len(covered)
    weights = []
    for r, _v in covered:
        p = propensity.get(str(r.get("level") or "Senior"), 0.0)
        w = overall_p / p if p > 0 else 10.0
        weights.append(min(10.0, max(0.1, w)))
    ipw = (sum(w * v for w, (_, v) in zip(weights, covered))
           / sum(weights))
    return {"status": "ok", "value_key": value_key,
            "n": len(rows), "n_covered": len(covered),
            "propensity_by_level": {k: round(v, 4)
                                    for k, v in propensity.items()},
            "naive_covered_mean": round(naive, 4),
            "ipw_mean": round(ipw, 4),
            "selection_gap": round(naive - ipw, 4),
            "weight_range": [round(min(weights), 3),
                             round(max(weights), 3)]}


def apwin_placebo(rows, n_perm=200, seed=20261214, env=None):
    """Placebo test: does APWin add paired log-loss signal, or would
    shuffled APWin do as well?

    rows: [{p_base, p_apwin, y}] decisive settled rows where both
    probabilities exist. Actual gain = mean log-loss(p_base) -
    log-loss(p_apwin). Placebo permutes p_apwin across rows (seeded,
    deterministic). p_value = share of placebo gains >= actual.
    Without settled rows this returns insufficient — it never
    fabricates an outcome test."""
    if not enabled(XG_ENV, env):
        return None
    clean = []
    for r in rows or []:
        pb, pa, y = _prob(r.get("p_base")), _prob(r.get("p_apwin")), \
            _num(r.get("y"))
        if pb is not None and pa is not None and y in (0.0, 1.0):
            clean.append((pb, pa, y))
    if len(clean) < 30:
        return {"status": "insufficient", "n": len(clean),
                "note": "need >=30 decisive settled rows with base and "
                        "APWin probabilities; APWin shadow has no "
                        "settled outcomes yet"}
    def gain(pairs):
        return sum((-y * math.log(pb) - (1 - y) * math.log(1 - pb))
                   - (-y * math.log(pa) - (1 - y) * math.log(1 - pa))
                   for pb, pa, y in pairs) / len(pairs)
    actual = gain(clean)
    rng = random.Random(seed)
    apwin_ps = [pa for _, pa, _ in clean]
    placebo = []
    for _ in range(n_perm):
        shuffled = apwin_ps[:]
        rng.shuffle(shuffled)
        placebo.append(gain([(pb, pa, y) for (pb, _, y), pa
                             in zip(clean, shuffled)]))
    p_value = (1 + sum(1 for g in placebo if g >= actual)) / (n_perm + 1)
    return {"status": "ok", "n": len(clean), "n_perm": n_perm,
            "actual_logloss_gain": round(actual, 5),
            "placebo_mean_gain": round(sum(placebo) / len(placebo), 5),
            "placebo_p95_gain": round(sorted(placebo)
                                      [int(0.95 * n_perm) - 1], 5),
            "p_value": round(p_value, 4),
            "promotion_bars": PROMOTION_BARS["apwin"]}


def refit_day_effect(runs_root, out_path, env=None, now=None):
    """Nightly refit of the day-effect into p2_day_effect.json.

    Reads every <runs_root>/*/scores.json (final morning scores),
    re-estimates rho/day_sd, and merges the result into the existing
    document at out_path, preserving its other sections (promotion
    bars, xG coverage, APWin). An insufficient refit never clobbers a
    previous measured fit: the old fit stays and the attempt is
    recorded under "refit". Atomic write through an exclusive
    mkstemp inode in the target folder, so a planted link at the old
    fixed temp name or at the target is never written through.
    Existing permission bits are preserved with special bits masked,
    a new file gets 0o644, and a failed write removes only its own
    temp, keeps the old target, and re-raises. The parent folder is
    not created. Fail-open: returns a summary dict, raises only on a
    write error the caller is expected to swallow (morning_scoring
    does). Kill switch GOAT_P2_JOINT_HONESTY=0 writes nothing.
    """
    if not enabled(JOINT_ENV, env):
        return {"enabled": False, "status": "disabled"}
    paths = sorted(glob.glob(os.path.join(runs_root, "*", "scores.json")))
    fit = estimate_day_effect(settled_rows_from_scores(paths))
    doc = {}
    try:
        with open(out_path) as fh:
            loaded = json.load(fh)
        if isinstance(loaded, dict):
            doc = loaded
    except Exception:
        doc = {}
    doc.setdefault("promotion_bars", PROMOTION_BARS)
    prev = doc.get("day_effect") or {}
    if now is None:
        try:
            from datetime import datetime
            from zoneinfo import ZoneInfo
            now = datetime.now(ZoneInfo("Africa/Lagos")).isoformat(
                timespec="seconds")
        except Exception:
            now = None
    kept = fit.get("status") != "measured" \
        and prev.get("status") == "measured"
    if not kept:
        doc["day_effect"] = fit
    doc["refit"] = {"fitted_at": now, "runs_root": runs_root,
                    "scores_files": len(paths),
                    "status": "kept_previous" if kept else fit["status"],
                    "n_rows": fit.get("n_rows"),
                    "n_days": fit.get("n_days")}
    folder = os.path.dirname(os.path.abspath(out_path))
    try:
        st = os.lstat(out_path)
        mode = st.st_mode & 0o777 if stat.S_ISREG(st.st_mode) else 0o644
    except OSError:
        mode = 0o644
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".p2-day-effect-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(doc, indent=1) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, out_path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return {"enabled": True, "status": doc["refit"]["status"],
            "rho": (doc.get("day_effect") or {}).get("rho"),
            "day_sd": (doc.get("day_effect") or {}).get("day_sd"),
            "n_rows": (doc.get("day_effect") or {}).get("n_rows"),
            "n_days": (doc.get("day_effect") or {}).get("n_days"),
            "scores_files": len(paths), "out": out_path}



def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--scores", nargs="*", default=[],
                    help="scores.json paths for the day-effect fit")
    ap.add_argument("--verdicts", help="verdicts.json for xG coverage")
    ap.add_argument("--apwin", help="apwin_xg_shadow.json")
    ap.add_argument("--out", help="write JSON report here")
    ap.add_argument("--refit", action="store_true",
                    help="nightly day-effect refit from --runs-root "
                         "into --out (default p2_day_effect.json "
                         "beside this script); fail-open, exit 0")
    ap.add_argument("--runs-root",
                    default=os.path.expanduser("~/workspace/daily-runs"),
                    help="daily-runs root holding */scores.json")
    args = ap.parse_args(argv)
    if args.refit:
        out = args.out or os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "p2_day_effect.json")
        print(json.dumps(refit_day_effect(args.runs_root, out),
                         indent=1))
        return 0
    report = {"promotion_bars": PROMOTION_BARS}
    if args.scores:
        report["day_effect"] = estimate_day_effect(
            settled_rows_from_scores(args.scores))
    verdicts = []
    if args.verdicts:
        doc = json.load(open(args.verdicts))
        verdicts = doc.get("verdicts") if isinstance(doc, dict) else doc
        report["xg_coverage"] = xg_coverage(verdicts)
    if args.apwin:
        rows = apwin_rows(verdicts, json.load(open(args.apwin)))
        report["apwin_missingness"] = apwin_missingness(rows)
        report["apwin_ipw_lambda_home"] = apwin_ipw(rows)
        report["apwin_placebo"] = apwin_placebo([])
    text = json.dumps(report, indent=1)
    if args.out:
        with open(args.out, "w") as fh:
            fh.write(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
