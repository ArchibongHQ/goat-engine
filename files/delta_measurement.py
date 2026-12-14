#!/usr/bin/env python3
"""Delta data/measurement items (slice C, 14 Dec 2026) — record-only.

Six measurement tools, none of which may change a selection, a ranking,
a slip, or a gate. Every output carries mode="shadow_record_only" and
doctrine_change=False; promotion past shadow is a Peter decision taken
against the bars stated here, never this module.

  1. draw_prior_diagnostic — is the model's draw probability better
     than a constant draw prior, and where does Draw rank? Diagnostic
     only; the live draw rule (draw_rule.py, D-60) is untouched.
  2. clv_hierarchy_report — CLV references ranked by precedence with
     per-tier and cumulative coverage. Reference-only by standing
     rule: cross-book/consensus prices never become pick inputs.
  3. board_snapshot — data as-of + model/code hashes for the manifest,
     so a board can be tied to the exact inputs that produced it.
  4. voi_ranking — value-of-information ranking of data sources:
     where closing a coverage gap buys the most, per unit cost.
  5. identity_precision_recall — fixture-matching quality against a
     gold set. Identity is the Sportradar eventId; name matching is
     enrichment plumbing and its error rate is measured, not assumed.
  6. odds_age — age of the price a candidate/pick was made on,
     recorded per row. There is no stale-odds gate (standing rule);
     this records the age so its effect can be measured later.

Kill switch: GOAT_DELTA_MEASUREMENT=0 disables every entry point
(they return {"enabled": False, ...} and write nothing).
Missing data is "not_available" / None, never zero-filled.
Stdlib only. No live calls.

CLI:
  python3 delta_measurement.py voi <coverage.json>
  python3 delta_measurement.py snapshot <run-dir> [file ...]
"""
import hashlib
import json
import math
import os
import sys
from datetime import datetime, timezone

FLAG = "GOAT_DELTA_MEASUREMENT"
MODE = "shadow_record_only"

# Promotion bars (shadow -> live is Peter's call against these).
DRAW_BAR_MIN_N = 500          # scored fixtures before any draw claim
DRAW_BAR_MIN_LOGLOSS_GAIN = 0.005  # nats vs constant prior, held-out
IDENTITY_BAR_MIN_PRECISION = 0.99
IDENTITY_BAR_MIN_RECALL = 0.95
IDENTITY_BAR_MIN_GOLD = 200

# CLV reference precedence, best first. Headline stays the SportyBet
# close (clv.py HEADLINE_TIER); lower tiers are coverage, never pooled
# into the headline and never pick inputs.
CLV_PRECEDENCE = ("sportybet_close", "sharp_close",
                  "football_data_consensus", "soft_close",
                  "bookie_close", "other")


def enabled(env=None):
    return (env or os.environ).get(FLAG, "").strip().lower() not in (
        "0", "false", "no", "off")


def _off(what):
    return {"enabled": False, "mode": MODE, "doctrine_change": False,
            "what": what, "note": f"disabled by {FLAG}=0"}


def _base(what):
    return {"enabled": True, "mode": MODE, "doctrine_change": False,
            "what": what}


# ---------------------------------------------------------------- 1. draw
def draw_prior_diagnostic(rows, env=None):
    """rows: scored fixtures {ph, pd, pa, result: 'H'|'D'|'A',
    picked: optional market label}. Probabilities are fractions.

    Reports the draw base rate, mean stated pd, calibration gap,
    log-loss of pd vs a constant prior at the base rate, Brier, where
    Draw ranks among H/D/A, and how often Draw was the pick. The bar
    says whether the evidence could even support a doctrine proposal;
    meeting it changes nothing by itself."""
    if not enabled(env):
        return _off("draw_prior_diagnostic")
    scored = [r for r in rows or []
              if isinstance(r.get("pd"), (int, float))
              and r.get("result") in ("H", "D", "A")]
    out = _base("draw_prior_diagnostic")
    n = len(scored)
    out["n"] = n
    if not n:
        out.update(status="not_available",
                   note="no scored rows with pd and result")
        return out
    draws = sum(1 for r in scored if r["result"] == "D")
    base = draws / n
    mean_pd = sum(float(r["pd"]) for r in scored) / n
    eps = 1e-12
    ll_model = ll_prior = brier = 0.0
    rank_counts = {1: 0, 2: 0, 3: 0}
    picked_draw = 0
    for r in scored:
        pd = min(max(float(r["pd"]), eps), 1 - eps)
        y = 1.0 if r["result"] == "D" else 0.0
        ll_model += -(y * math.log(pd) + (1 - y) * math.log(1 - pd))
        p0 = min(max(base, eps), 1 - eps)
        ll_prior += -(y * math.log(p0) + (1 - y) * math.log(1 - p0))
        brier += (pd - y) ** 2
        ph, pa = r.get("ph"), r.get("pa")
        if isinstance(ph, (int, float)) and isinstance(pa, (int, float)):
            rank = 1 + (float(ph) > pd) + (float(pa) > pd)
            rank_counts[rank] += 1
        if str(r.get("picked") or "").strip().lower() == "draw":
            picked_draw += 1
    gain = (ll_prior - ll_model) / n
    out.update(
        status="ok",
        draw_base_rate=round(base, 4),
        mean_stated_pd=round(mean_pd, 4),
        calibration_gap_pts=round(100 * (mean_pd - base), 2),
        logloss_model=round(ll_model / n, 4),
        logloss_constant_prior=round(ll_prior / n, 4),
        logloss_gain_nats=round(gain, 4),
        brier_draw=round(brier / n, 4),
        draw_rank_counts=rank_counts,
        draw_picked=picked_draw,
        draw_pick_rate=round(picked_draw / n, 4),
        promotion_bar={
            "min_n": DRAW_BAR_MIN_N,
            "min_logloss_gain_nats": DRAW_BAR_MIN_LOGLOSS_GAIN,
            "met": n >= DRAW_BAR_MIN_N
                   and gain >= DRAW_BAR_MIN_LOGLOSS_GAIN,
            "note": "bar met only licenses a proposal to Peter; "
                    "the live draw rule is unchanged either way",
        },
    )
    return out


# ----------------------------------------------------------------- 2. CLV
def clv_hierarchy_report(clv_rows, env=None):
    """Rank CLV references by precedence; report per-tier coverage and
    the cumulative coverage the hierarchy would give if each pick took
    its best available reference. Rows: {reference|tier, clv_log,
    usable}. Reference-only: nothing here feeds a pick."""
    if not enabled(env):
        return _off("clv_hierarchy_report")
    rows = list(clv_rows or [])
    out = _base("clv_hierarchy_report")
    if not rows:
        out["n_picks"] = 0
        out.update(status="not_available", note="no CLV rows")
        return out
    # Denominator is picks, not rows: a pick carrying two references
    # is one pick. Rows carry an optional pick_id; without one each
    # row is its own pick. (First-readings fix, 14 Dec 2026: row
    # counting understated coverage whenever a pick had >1 reference
    # or a no-reference denominator row.)
    pick_ids = {r.get("pick_id", ("row", i)) for i, r in enumerate(rows)}
    n = len(pick_ids)
    out["n_picks"] = n
    out["n_rows"] = len(rows)

    def tier_of(r):
        t = r.get("tier") or r.get("reference") or "other"
        return t if t in CLV_PRECEDENCE else "other"

    usable = [r for r in rows if r.get("usable", True)
              and isinstance(r.get("clv_log"), (int, float))]
    tiers = []
    covered = 0
    seen_best = set()
    for tier in CLV_PRECEDENCE:
        vals = [float(r["clv_log"]) for r in usable if tier_of(r) == tier]
        # Picks whose BEST available reference is this tier: a pick is
        # counted once, at the highest tier it has. Rows carry an
        # optional pick_id; without one each row is its own pick.
        best_here = 0
        for i, r in enumerate(usable):
            pid = r.get("pick_id", ("row", i))
            if tier_of(r) == tier and pid not in seen_best:
                # only if no higher tier already claimed this pick;
                # tiers iterate best-first, so first sighting wins.
                seen_best.add(pid)
                best_here += 1
        covered += best_here
        tier_picks = {r.get("pick_id", ("row", i))
                      for i, r in enumerate(usable) if tier_of(r) == tier}
        tiers.append({
            "tier": tier,
            "rank": CLV_PRECEDENCE.index(tier) + 1,
            "n_rows": len(vals),
            "coverage": round(len(tier_picks) / n, 4),
            "mean_clv_log": round(sum(vals) / len(vals), 4) if vals else None,
            "picks_best_at_this_tier": best_here,
            "cumulative_coverage": round(covered / n, 4),
        })
    out.update(status="ok", precedence=list(CLV_PRECEDENCE),
               headline_tier="sportybet_close", tiers=tiers,
               hierarchy_coverage=round(covered / n, 4),
               n_usable=len(usable),
               note="lower tiers are coverage reporting only; headline "
                    "CLV stays the SportyBet close, never pooled")
    return out


# ------------------------------------------------------------- 3. snapshot
def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def board_snapshot(run_dir, code_files=(), data_files=(), as_of=None,
                   env=None):
    """As-of + hashes for one board: when the data was as of, and the
    sha256 of every code/model and data file named. Missing files are
    recorded as not_available, never skipped silently. The combined
    model_hash covers code files only, in sorted-name order, so two
    boards are comparable at a glance."""
    if not enabled(env):
        return _off("board_snapshot")
    out = _base("board_snapshot")
    out["run_dir"] = str(run_dir)
    out["data_as_of"] = as_of or datetime.now(timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")

    def entries(files):
        got = {}
        for name in files or ():
            path = name if os.path.isabs(name) else os.path.join(
                str(run_dir), name)
            if os.path.isfile(path):
                got[os.path.basename(name)] = {
                    "sha256": _sha256_file(path),
                    "bytes": os.path.getsize(path),
                    "mtime_utc": datetime.fromtimestamp(
                        os.path.getmtime(path), timezone.utc).strftime(
                        "%Y-%m-%dT%H:%M:%SZ"),
                }
            else:
                got[os.path.basename(name)] = "not_available"
        return got

    out["code_files"] = entries(code_files)
    out["data_files"] = entries(data_files)
    digests = [f"{k}:{v['sha256']}" for k, v in
               sorted(out["code_files"].items()) if isinstance(v, dict)]
    out["model_hash"] = (hashlib.sha256(
        "\n".join(digests).encode()).hexdigest() if digests
        else "not_available")
    out["status"] = "ok"
    return out


# ------------------------------------------------------------------ 4. VOI
def voi_ranking(sources, env=None):
    """sources: {name: {covered, total} or {share}, optional weight
    (decision impact, default 1), optional cost (default 1)}.
    Score = uncovered_share * weight / cost: the expected gain from
    closing the whole gap, per unit cost. Ranking only — buying or
    wiring a source stays a Peter decision, shadow first."""
    if not enabled(env):
        return _off("voi_ranking")
    ranked = []
    for name, s in (sources or {}).items():
        if not isinstance(s, dict):
            continue
        if isinstance(s.get("share"), (int, float)):
            share = float(s["share"])
            covered = total = None
        elif s.get("total"):
            covered, total = s.get("covered"), s["total"]
            share = (covered or 0) / total
        else:
            continue
        weight = float(s.get("weight", 1.0))
        cost = float(s.get("cost", 1.0)) or 1.0
        gap = max(0.0, 1.0 - share)
        ranked.append({
            "source": name, "coverage_share": round(share, 4),
            "covered": covered, "total": total,
            "gap_share": round(gap, 4), "weight": weight, "cost": cost,
            "voi_score": round(gap * weight / cost, 4),
        })
    ranked.sort(key=lambda r: (-r["voi_score"], r["source"]))
    for i, r in enumerate(ranked, 1):
        r["rank"] = i
    out = _base("voi_ranking")
    out.update(status="ok" if ranked else "not_available",
               ranking=ranked,
               note="score = uncovered share x weight / cost; "
                    "ranking only, no purchase or wiring implied")
    return out


def voi_from_coverage(coverage, weights=None, env=None):
    """Adapt a run coverage.json: *_share fields become sources."""
    sources = {}
    total = coverage.get("events_after_filters")
    for key, val in (coverage or {}).items():
        if key.endswith("_share") and isinstance(val, (int, float)):
            name = key[:-len("_share")]
            sources[name] = {"share": val,
                             "weight": (weights or {}).get(name, 1.0)}
    report = voi_ranking(sources, env=env)
    report["events_after_filters"] = total
    report["coverage_date"] = coverage.get("date")
    return report


# --------------------------------------------------------------- 5. identity
def identity_precision_recall(predicted, gold, env=None):
    """predicted/gold: iterables of (external_id, event_id) pairs the
    matcher asserted / the gold set asserts. Precision = asserted
    pairs that are right; recall = gold pairs found. A wrong match is
    worse than a miss (it poisons enrichment), hence the higher
    precision bar."""
    if not enabled(env):
        return _off("identity_precision_recall")
    pred = {tuple(p) for p in predicted or ()}
    gold_set = {tuple(g) for g in gold or ()}
    out = _base("identity_precision_recall")
    tp = len(pred & gold_set)
    fp, fn = len(pred - gold_set), len(gold_set - pred)
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    out.update(
        status="ok" if gold_set else "not_available",
        tp=tp, fp=fp, fn=fn,
        precision=round(precision, 4) if precision is not None else None,
        recall=round(recall, 4) if recall is not None else None,
        f1=(round(2 * precision * recall / (precision + recall), 4)
            if precision and recall else None),
        promotion_bar={
            "min_precision": IDENTITY_BAR_MIN_PRECISION,
            "min_recall": IDENTITY_BAR_MIN_RECALL,
            "min_gold": IDENTITY_BAR_MIN_GOLD,
            "met": bool(precision is not None and recall is not None
                        and precision >= IDENTITY_BAR_MIN_PRECISION
                        and recall >= IDENTITY_BAR_MIN_RECALL
                        and len(gold_set) >= IDENTITY_BAR_MIN_GOLD),
            "note": "below bar, name-matched enrichment stays tagged "
                    "and down-weighted; eventId identity is unaffected",
        },
    )
    return out


# --------------------------------------------------------------- 6. odds age
def _parse_ts(value):
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, timezone.utc)
    if isinstance(value, str) and value:
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


def odds_age_minutes(acquired_at, used_at):
    """Age of a price when it was used, in minutes. None when either
    timestamp is missing/unparseable — recorded, never invented.
    Negative ages (clock skew) are returned as-is and counted in the
    summary, not clamped away."""
    a, u = _parse_ts(acquired_at), _parse_ts(used_at)
    if a is None or u is None:
        return None
    if a.tzinfo is None:
        a = a.replace(tzinfo=timezone.utc)
    if u.tzinfo is None:
        u = u.replace(tzinfo=timezone.utc)
    return round((u - a).total_seconds() / 60.0, 2)


def annotate_odds_age(rows, acquired_key="odds_acquired_at",
                      used_key="odds_used_at", env=None):
    """Stamp odds_age_min on each candidate/pick row in place (record
    only; no gate reads it) and return a summary. Kill switch off =
    rows untouched."""
    if not enabled(env):
        return _off("odds_age")
    ages, missing, negative = [], 0, 0
    for r in rows or []:
        age = odds_age_minutes(r.get(acquired_key), r.get(used_key))
        r["odds_age_min"] = age
        if age is None:
            missing += 1
        else:
            ages.append(age)
            negative += age < 0
    ages.sort()
    out = _base("odds_age")
    out.update(
        status="ok" if ages else "not_available",
        n_rows=len(rows or []), n_measured=len(ages), n_missing=missing,
        n_negative_clock_skew=negative,
        median_age_min=ages[len(ages) // 2] if ages else None,
        p90_age_min=(ages[min(len(ages) - 1, int(0.9 * len(ages)))]
                     if ages else None),
        max_age_min=ages[-1] if ages else None,
        share_over_6h=(round(sum(a > 360 for a in ages) / len(ages), 4)
                       if ages else None),
        note="recorded per candidate/pick; no stale-odds gate reads "
             "this (standing rule) — it exists so age effects can be "
             "measured against outcomes",
    )
    return out


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) >= 2 and argv[0] == "voi":
        with open(argv[1]) as f:
            print(json.dumps(voi_from_coverage(json.load(f)), indent=2))
        return 0
    if len(argv) >= 2 and argv[0] == "snapshot":
        print(json.dumps(board_snapshot(argv[1], code_files=argv[2:]),
                         indent=2))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
