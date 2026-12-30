"""3.0 Odds Enhanced live method (Peter, 18 Dec 2026; live label
fixed 20 Dec 2026, no shadow).

This A-D method ships live and booked as the 3.0 Odds Enhanced slip
beside the live three_odds slip, and also orders the Goal Rush pool.
It books with a code through slip_builder like every live slip.
The paired rows written here are live measurement only: they score
the enhanced legs against the plain three_odds legs so the keep
both or replace choice rests on settled proof, not on a label.
Keep both vs replace is decided later on the proof bar: 14+ paired
days, enhanced leg hit beats live by >=3 points on 60+ legs, slip
hit not worse, and Peter approval. Live three_odds parameters are
unchanged by this module.

A blend ranking 65% market probability, 35% c_hat.
B soft boosts: BTTS implied >=50, first-half Over 0.5 implied >=65.
C band-fit swap cap: swapped-in leg must rank in top half of pool,
  else ship short honestly named.
D demote model-over-market disagreement >5 points.
F record weather, lineups, closing odds per pool leg (None when
  not publicly available, never invented).

Data files: paired rows now write to
three_odds_enhanced_paired_pending.jsonl and the report to
three_odds_enhanced_paired_report.json. The old
three_odds_shadow_pending.jsonl and three_odds_shadow_report.json
names are still read, so rows recorded before the rename settle
with no migration step and no lost history. Row keys such as
in_shadow stay as recorded, for the same reason.
"""
import json
import os

PENDING_NAME = "three_odds_enhanced_paired_pending.jsonl"
LEGACY_PENDING_NAME = "three_odds_shadow_pending.jsonl"
REPORT_NAME = "three_odds_enhanced_paired_report.json"
LEGACY_REPORT_NAME = "three_odds_shadow_report.json"
BOOST_PTS = 2.0
PROOF_MIN_DAYS = 14
PROOF_MIN_LEGS = 60
PROOF_MIN_EDGE_PTS = 3.0


def _implied_pair(event, names, outcome):
    for m in ((event or {}).get("odds") or {}).get("markets") or []:
        if m.get("name") in names and outcome in (m.get("outcomes") or {}):
            inv = {k: 1.0 / v for k, v in m["outcomes"].items() if v}
            tot = sum(inv.values())
            if tot > 0:
                return round(100.0 * inv[outcome] / tot, 1)
    return None


def enrich_pool(ranked, events_by_id, enrichment=None):
    """Attach BTTS/FH implied, weather, lineups to rated pool legs."""
    enrichment = enrichment if isinstance(enrichment, dict) else {}
    out = []
    for r in ranked or []:
        ev = (events_by_id or {}).get(r.get("eventId")) or {}
        btts = _implied_pair(
            ev, {"GG/NG", "Both Teams To Score", "BTTS"}, "Yes")
        fh = None
        for m in ((ev.get("odds") or {}).get("markets") or []):
            name = str(m.get("name") or "")
            if "1st Half" in name and "Over/Under" in name:
                fh = _implied_pair(ev, {name}, "Over 0.5")
                if fh is not None:
                    break
        enr = enrichment.get(r.get("eventId")) or {}
        weather = enr.get("weather") or (enr.get("fam") or {}).get("weather")
        lineups = (enr.get("lineups") or enr.get("lineup_status")
                   or (enr.get("fam") or {}).get("lineups"))
        out.append(dict(r, btts_implied=btts, fh_over05_implied=fh,
                        weather=weather, lineups=lineups,
                        closing_odds=None))
    return out


def shadow_score(leg):
    pm, ch = leg.get("p_market_pct"), leg.get("c_hat")
    # rule-map: D28 effect=reject lines=4
    if not isinstance(pm, (int, float)) or isinstance(pm, bool) \
            or not isinstance(ch, (int, float)) \
            or isinstance(ch, bool) \
            or not 0 < pm <= 100 or not 0 < ch < 100:
        return None
    # rule-map: D31 effect=rank
    blend = 0.65 * pm + 0.35 * ch
    # rule-map: D31 effect=rank
    boost = ((BOOST_PTS if (leg.get("btts_implied") or 0) >= 50 else 0.0)
             + (BOOST_PTS if (leg.get("fh_over05_implied") or 0) >= 65
                else 0.0))
    pmod = leg.get("p_model_pct")
    excess = (pmod - pm) if pmod is not None else 0.0
    # rule-map: D31 effect=demotion
    demoted = excess > 5.0
    score = blend + boost - (excess - 5.0 if demoted else 0.0)
    return {"blend": round(blend, 2), "boost": boost,
            "disagree_excess": round(excess, 1), "demoted": demoted,
            "shadow_score": round(score, 2)}


def rank_shadow(pool):
    """Blend-rank the pool without dropping any leg.

    A leg whose blend cannot be computed (market probability or
    c_hat missing) stays in the pool after the scored legs with
    blend and shadow_score None, so the Enhanced pool mirrors
    the plain pool and the optimizer guard, not this ranking,
    decides whether the leg may enter a slip.
    """
    scored = []
    unscored = []
    for leg in pool or []:
        s = shadow_score(leg)
        if s is None:
            unscored.append(dict(
                leg, blend=None, boost=0.0, disagree_excess=None,
                # rule-map: D28 effect=rank
                demoted=False, shadow_score=None))
            continue
        scored.append(dict(leg, **s))
    scored.sort(key=lambda x: (1 if x["demoted"] else 0,
                               -x["shadow_score"],
                               str(x.get("kickoff_wat") or "")))
    ranked = scored + unscored
    for i, leg in enumerate(ranked):
        leg["blend_rank"] = i + 1
    return ranked


def accumulate_shadow(ranked, build=None):
    """Same band/cap shape as live, swap capped to top half (C)."""
    build = build or {}
    cap = int(build.get("cap") or 5)
    ceiling = build.get("ceiling") or 4.0
    target = build.get("target") or 3.0
    fifth_min = build.get("fifth_min") or 70.0
    # rule-map: D31 effect=cap
    top_half = max(1, len(ranked) // 2)
    legs, prod, i = [], 1.0, 0
    while i < len(ranked) and len(legs) < cap:
        if len(legs) >= 4 and prod >= target:
            break
        cand = ranked[i]
        i += 1
        odds = cand.get("ft_over15_odds")
        if not odds:
            continue
        if len(legs) == 4 and (cand.get("p_model_pct") or 0) < fifth_min:
            continue
        if prod * odds >= ceiling:
            fitted = None
            for j in range(i, min(len(ranked), top_half)):
                o2 = ranked[j].get("ft_over15_odds")
                if o2 and prod * o2 < ceiling and (
                        len(legs) < 4
                        or (ranked[j].get("p_model_pct") or 0) >= fifth_min):
                    fitted, i = ranked[j], j + 1
                    break
            if fitted is None:
                break
            cand, odds = fitted, fitted["ft_over15_odds"]
        legs.append(cand)
        prod *= odds
    joint = 1.0
    for leg in legs:
        joint *= (leg.get("p_model_pct") or 0) / 100.0
    return {"legs": legs, "product": round(prod, 4) if legs else None,
            "joint": round(joint, 4) if legs else None,
            "band_reached": bool(legs and target <= prod < ceiling),
            "ships_short": bool(legs and prod < target)}


def _leg_row(date, leg, in_live, in_shadow):
    keys = ("eventId", "home", "away", "league", "kickoff_wat",
            "ft_over15_odds", "c_hat", "p_market_pct", "p_model_pct",
            "blend", "blend_rank", "shadow_score", "btts_implied",
            "fh_over05_implied", "demoted", "weather", "lineups",
            "closing_odds")
    row = {k: leg.get(k) for k in keys}
    row.update(date=str(date), market="Over/Under", outcome="Over 1.5",
               in_live=bool(in_live), in_shadow=bool(in_shadow),
               result=None)
    return row


def record_shadow(run_dir, date, ranked_pool, live_legs, build=None,
                  events_by_id=None, enrichment=None):
    """Write/replace this date's pending paired rows (measurement)."""
    if not run_dir or (os.path.basename(os.path.normpath(run_dir))
                       == "files" and os.path.exists(
                           os.path.join(run_dir, "slip_builder.py"))):
        return None  # never write measurement rows into the repo tree
    pool = rank_shadow(enrich_pool(ranked_pool, events_by_id, enrichment))
    acc = accumulate_shadow(pool, build)
    live_ids = {l.get("eventId") for l in live_legs or []}
    shadow_ids = {l.get("eventId") for l in acc["legs"]}
    rows = [_leg_row(date, leg, leg.get("eventId") in live_ids,
                     leg.get("eventId") in shadow_ids) for leg in pool]
    # Live legs outside the rated pool still pair.
    seen = {r["eventId"] for r in rows}
    for leg in live_legs or []:
        if leg.get("eventId") not in seen:
            rows.append(_leg_row(date, leg, True, False))
    path = os.path.join(run_dir, PENDING_NAME)
    # Legacy rows recorded before the rename carry forward; the new
    # file wins on a duplicate (date, eventId).
    kept_by_key = {}
    for name in (LEGACY_PENDING_NAME, PENDING_NAME):
        legacy_path = os.path.join(run_dir, name)
        if not os.path.exists(legacy_path):
            continue
        with open(legacy_path, encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("date") != str(date):
                    kept_by_key[(r.get("date"),
                                 r.get("eventId"))] = r
    kept = list(kept_by_key.values())
    with open(path, "w", encoding="utf-8") as f:
        for r in kept + rows:
            f.write(json.dumps(r) + "\n")
    return {"pool": len(pool), "shadow_legs": len(acc["legs"]),
            "live_legs": len(live_ids), "product": acc["product"],
            "band_reached": acc["band_reached"], "path": path}


def paired_report(rows):
    """Settled rows (result W/L) to paired verdict + proof bar."""
    settled = [r for r in rows or [] if r.get("result") in ("W", "L")]
    days = sorted({r.get("date") for r in settled})
    def hit(sel):
        legs = [r for r in settled if sel(r)]
        won = sum(1 for r in legs if r["result"] == "W")
        return {"legs": len(legs), "won": won,
                "hit_pct": round(100.0 * won / len(legs), 1) if legs else None}
    live, shadow = hit(lambda r: r.get("in_live")), hit(
        lambda r: r.get("in_shadow"))
    def slip_hit(key):
        by_day = {}
        for r in settled:
            if r.get(key):
                by_day.setdefault(r["date"], []).append(r["result"])
        slips = [v for v in by_day.values() if v]
        won = sum(1 for v in slips if all(x == "W" for x in v))
        return {"slips": len(slips), "won": won}
    live_slip, shadow_slip = slip_hit("in_live"), slip_hit("in_shadow")
    edge = (round(shadow["hit_pct"] - live["hit_pct"], 1)
            if live["hit_pct"] is not None
            and shadow["hit_pct"] is not None else None)
    proof = bool(len(days) >= PROOF_MIN_DAYS
                 and shadow["legs"] >= PROOF_MIN_LEGS
                 and live["legs"] >= PROOF_MIN_LEGS
                 and edge is not None and edge >= PROOF_MIN_EDGE_PTS
                 and shadow_slip["won"] >= live_slip["won"])
    # Hit rate against claimed joint by leg count (optimizer
    # proof, 20 Dec 2026): fewer legs must prove they hit more.
    def _slip_rows(key):
        by_day = {}
        for r in settled:
            if r.get(key):
                by_day.setdefault(r["date"], []).append(r)
        rows = []
        for day_rows in by_day.values():
            claimed = 1.0
            for r in day_rows:
                claimed *= (r.get("p_model_pct")
                            or r.get("c_hat") or 0) / 100.0
            rows.append({
                "leg_count": len(day_rows),
                "claimed_joint": claimed,
                "result": "W" if all(r["result"] == "W"
                                     for r in day_rows) else "L"})
        return rows
    try:
        import three_odds_optimizer as _opt
        by_leg_count = {
            "live": _opt.score_by_leg_count(_slip_rows("in_live")),
            "shadow": _opt.score_by_leg_count(
                _slip_rows("in_shadow"))}
    except Exception:  # noqa: BLE001 measurement only
        by_leg_count = {}
    return {"days": len(days), "live": live, "shadow": shadow,
            "by_leg_count": by_leg_count,
            "edge_pts": edge, "live_slip": live_slip,
            "shadow_slip": shadow_slip, "proof_bar_met": proof,
            "promotion": ("eligible for Peter approval" if proof
                          else "enhanced paired measurement continues, both slips live")}


def settle_rows(rows, results_by_id):
    """Fill result W/L from final scores. Over 1.5 wins at 2+ goals."""
    out = []
    for r in rows or []:
        row = dict(r)
        res = (results_by_id or {}).get(row.get("eventId")) or {}
        hs, as_ = res.get("home_score"), res.get("away_score")
        if isinstance(hs, (int, float)) and isinstance(as_, (int, float)):
            row["result"] = "W" if hs + as_ >= 2 else "L"
            row["final_score"] = "%s-%s" % (hs, as_)
        out.append(row)
    return out


def write_report(run_dir):
    """Settle pending rows from results.json, write paired report."""
    rows_by_key = {}
    for name in (LEGACY_PENDING_NAME, PENDING_NAME):
        pending = os.path.join(run_dir, name)
        if not os.path.exists(pending):
            continue
        with open(pending, encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                rows_by_key[(r.get("date"), r.get("eventId"))] = r
    rows = list(rows_by_key.values())
    results = {}
    rpath = os.path.join(run_dir, "results.json")
    if os.path.exists(rpath):
        with open(rpath, encoding="utf-8") as f:
            doc = json.load(f)
        for fx in doc.get("fixtures") or []:
            if fx.get("eventId"):
                results[fx["eventId"]] = fx
    settled = settle_rows(rows, results)
    report = paired_report(settled)
    report["pending_rows"] = len(rows)
    with open(os.path.join(run_dir, REPORT_NAME), "w",
              encoding="utf-8") as f:
        json.dump(report, f, indent=1)
    return report


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--date", default=None)
    args = ap.parse_args()
    print(json.dumps(write_report(args.run_dir)))


def rank_eligible(legs):
    """Enhanced ordering for eligible-pool slips (Goal Rush).

    Blend 65% market implied, 35% c_hat, BTTS/FH boosts when the
    leg carries them, disagreement over 5 points demoted. Legs
    without market or c_hat keep relative order at the back.
    """
    scored, unscored = [], []
    for leg in legs or []:
        pm = leg.get("p_market_pct")
        if pm is None:
            imp = leg.get("implied_prob")
            if isinstance(imp, (int, float)):
                pm = imp * 100.0 if imp <= 1 else imp
        probe = dict(leg, p_market_pct=pm,
                     p_model_pct=leg.get("p_model_pct")
                     or leg.get("raw_prob"))
        s = shadow_score(probe)
        if s is None:
            unscored.append(leg)
        else:
            scored.append(dict(leg, **s))
    scored.sort(key=lambda x: (1 if x["demoted"] else 0,
                               -x["shadow_score"]))
    return scored + unscored


# Live names for the same functions. The shadow names above stay as
# compatibility aliases for older callers and recorded rows.
enhanced_score = shadow_score
rank_enhanced = rank_shadow
accumulate_enhanced = accumulate_shadow
record_paired = record_shadow
