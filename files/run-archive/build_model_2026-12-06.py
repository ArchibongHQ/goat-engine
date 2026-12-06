#!/usr/bin/env python3
"""Build the 6 Dec 2026 early-pass MODEL from the acquired enrichment.

Rule-20 estimator (no xG available on this slate — FotMob yielded 0 teams,
so expected goals come from attack/defence strength vs the league mean,
shrunk to the league mean; never from raw goals-per-game averages alone):
  lam_h = league_home_avg * attack_h * defence_a
  lam_a = league_away_avg * attack_a * defence_h
with strengths shrunk toward 1.0 (k=4) by matches played. Neutral-ground
fixtures use overall rates (no home/away split). Halves rates come from
goal_timing_halves (last 10), shrunk toward the 44/56 1H/2H split (k=5).
Corners from last-5 match_statistics rates where present, else season
uniqueteamstats corner averages, shrunk toward 4.75/match (k=5).
ph/pd/pa are the pure Poisson grid (no market blend, no preview blend —
preview consensus can only move the rationale, not the model).
Data score (rule 22): xG 0, Elo 0, weather 10 if present, samples 25/15/5
by season matches, previews +15/+5 and team-news +10 added post-research
by update_model_research.py. thin_data = data < 40.

Reads early_events.json, early_events_enriched.json,
early_enrichment_v2.json, early_msport_comparison.json.
Writes model_2026-12-06.json (MODEL + META + ORDER + notes).
Run: python3 build_model_2026-12-06.py
"""
import json, math, os, sys
from datetime import datetime, timezone

WORK = "/home/hatch/workspace/daily-runs/2026-12-06"
PHANTOM_PREFIX = "sr:match:11111111"
GLOBAL_HOME_AVG = 1.35
GLOBAL_AWAY_AVG = 1.20
GLOBAL_TOTAL = GLOBAL_HOME_AVG + GLOBAL_AWAY_AVG


def pois(lam, k):
    return math.exp(-lam) * lam ** k / math.factorial(k)


def p_1x2(lh, la):
    ph = pd = pa = 0.0
    for h in range(0, 13):
        for a in range(0, 13):
            p = pois(lh, h) * pois(la, a)
            if h > a:
                ph += p
            elif h == a:
                pd += p
            else:
                pa += p
    return ph, pd, pa


def shrink(obs, prior, n, k):
    """Shrink an observed per-match rate toward a prior by sample size."""
    if obs is None:
        return prior
    return (n * obs + k * prior) / (n + k)


def strength(raw_rate, league_avg, n, k=4):
    """Attack/defence strength vs league mean, shrunk toward 1.0."""
    if raw_rate is None or league_avg is None or league_avg <= 0:
        return 1.0
    raw = raw_rate / league_avg
    return 1.0 + (raw - 1.0) * n / (n + k)


def season_matches(ev):
    """Best season doc's played matches (result present, before kickoff)."""
    ko_ms = None
    try:
        ko_ms = int(datetime.strptime(ev["kickoff_wat"][:19], "%Y-%m-%d %H:%M:%S")
                    .replace(tzinfo=timezone.utc).timestamp() * 1000)
    except Exception:
        pass
    docs = ev.get("stats", {}).get("stats_season_fixtures") or []
    best = []
    for doc in docs:
        data = doc.get("data") or {}
        ms = data.get("matches") or []
        played = []
        for m in ms:
            try:
                ft = (m.get("periods") or {}).get("ft") or {}
                if ft.get("home") is None or ft.get("away") is None:
                    continue
                uts = ((m.get("time") or {}).get("uts") or 0) * 1000
                if ko_ms and uts >= ko_ms:
                    continue
                played.append(m)
            except Exception:
                continue
        if len(played) > len(best):
            best = played
            best_neutral = bool((data.get("neutralground")))
    return best, (best_neutral if best else False)


def team_rates(matches, uid):
    """GF/GA per match overall + home/away splits for one team uid."""
    n = gf = ga = 0
    nh = gfh = gah = 0
    na = gfa = gaa = 0
    for m in matches:
        teams = m.get("teams") or {}
        ft = (m.get("periods") or {}).get("ft") or {}
        h = teams.get("home") or {}
        a = teams.get("away") or {}
        if h.get("uid") == uid:
            n += 1
            gf += ft.get("home", 0)
            ga += ft.get("away", 0)
            nh += 1
            gfh += ft.get("home", 0)
            gah += ft.get("away", 0)
        elif a.get("uid") == uid:
            n += 1
            gf += ft.get("away", 0)
            ga += ft.get("home", 0)
            na += 1
            gfa += ft.get("away", 0)
            gaa += ft.get("home", 0)
    def avg(x, d):
        return (x / d) if d else None
    return {"n": n, "gf": avg(gf, n), "ga": avg(ga, n),
            "n_home": nh, "gf_home": avg(gfh, nh), "ga_home": avg(gah, nh),
            "n_away": na, "gf_away": avg(gfa, na), "ga_away": avg(gaa, na)}


def league_avgs(matches):
    n = gh = ga = 0
    for m in matches:
        ft = (m.get("periods") or {}).get("ft") or {}
        if ft.get("home") is None or ft.get("away") is None:
            continue
        n += 1
        gh += ft.get("home", 0)
        ga += ft.get("away", 0)
    if n == 0:
        return None, None, 0
    return gh / n, ga / n, n


def mean_corner(rates_block):
    """Mean corners_for from a non_goal_rates home/away block."""
    if not rates_block:
        return None, 0
    pm = rates_block.get("per_match") or []
    vals = [p.get("corners_for") for p in pm
            if p.get("usable") and p.get("corners_for") is not None]
    if not vals:
        return None, 0
    return sum(vals) / len(vals), len(vals)


def main():
    events = json.load(open(os.path.join(WORK, "early_events.json")))
    enriched = json.load(open(os.path.join(WORK, "early_events_enriched.json")))
    enr = json.load(open(os.path.join(WORK, "early_enrichment_v2.json")))
    try:
        msport = json.load(open(os.path.join(WORK, "early_msport_comparison.json")))
    except OSError:
        msport = {}
    ev_by_id = {e["eventId"]: e for e in enriched}
    model, meta, notes, order = {}, {}, {}, []
    skipped = []
    for ev in sorted(events, key=lambda x: x["kickoff_wat"]):
        eid = ev["eventId"]
        if eid.startswith(PHANTOM_PREFIX):
            continue
        ee = ev_by_id.get(eid)
        if ee is None:
            skipped.append((eid, "no enriched record"))
            continue
        rec = enr.get(eid) or {}
        ids = (ee.get("stats") or {}).get("ids") or {}
        h_uid, a_uid = ids.get("home_uid"), ids.get("away_uid")
        matches, neutral = season_matches(ee)
        lh_avg, la_avg, n_league = league_avgs(matches)
        if n_league < 10 or lh_avg is None:
            lh_avg, la_avg = GLOBAL_HOME_AVG, GLOBAL_AWAY_AVG
        hr = team_rates(matches, h_uid) if h_uid else {"n": 0}
        ar = team_rates(matches, a_uid) if a_uid else {"n": 0}
        # --- lambdas (rule 20) ---
        if neutral:
            tot_avg = lh_avg + la_avg
            att_h = strength(hr.get("gf"), tot_avg / 2, hr["n"])
            def_a = strength(ar.get("ga"), tot_avg / 2, ar["n"])
            att_a = strength(ar.get("gf"), tot_avg / 2, ar["n"])
            def_h = strength(hr.get("ga"), tot_avg / 2, hr["n"])
            lam_h = (tot_avg / 2) * att_h * def_a
            lam_a = (tot_avg / 2) * att_a * def_h
        else:
            att_h = strength(hr.get("gf_home"), lh_avg, hr["n_home"])
            def_a = strength(ar.get("ga_away"), la_avg, ar["n_away"])
            att_a = strength(ar.get("gf_away"), la_avg, ar["n_away"])
            def_h = strength(hr.get("ga_home"), lh_avg, hr["n_home"])
            lam_h = lh_avg * att_h * def_a
            lam_a = la_avg * att_a * def_h
        lam_h = min(max(lam_h, 0.25), 3.5)
        lam_a = min(max(lam_a, 0.25), 3.5)
        ph, pd, pa = p_1x2(lam_h, lam_a)
        # --- halves (goal_timing_halves, shrunk to the 44/56 split) ---
        gth = (rec.get("goal_timing_halves") or {})
        gh, ga_ = gth.get("home") or {}, gth.get("away") or {}
        nh = gh.get("matches") or 0
        na = ga_.get("matches") or 0
        gf_h = hr.get("gf") if hr.get("gf") is not None else lam_h
        ga_h = hr.get("ga") if hr.get("ga") is not None else lam_a
        gf_a = ar.get("gf") if ar.get("gf") is not None else lam_a
        ga_a = ar.get("ga") if ar.get("ga") is not None else lam_h
        h1f = shrink(gh.get("avg_1h_goals_for"), 0.44 * gf_h, nh, 5)
        h1a = shrink(gh.get("avg_1h_goals_against"), 0.44 * ga_h, nh, 5)
        h2f = shrink(gh.get("avg_2h_goals_for"), 0.56 * gf_h, nh, 5)
        h2a = shrink(gh.get("avg_2h_goals_against"), 0.56 * ga_h, nh, 5)
        a1f = shrink(ga_.get("avg_1h_goals_for"), 0.44 * gf_a, na, 5)
        a1a = shrink(ga_.get("avg_1h_goals_against"), 0.44 * ga_a, na, 5)
        a2f = shrink(ga_.get("avg_2h_goals_for"), 0.56 * gf_a, na, 5)
        a2a = shrink(ga_.get("avg_2h_goals_against"), 0.56 * ga_a, na, 5)
        l1 = h1f + a1f
        l2 = h2f + a2f
        bhu = 1 - (pois(l1, 0) + pois(l1, 1)) * (pois(l2, 0) + pois(l2, 1))
        # --- corners ---
        names = {m.get("name") for m in ev.get("odds", {}).get("markets", [])}
        corners = None
        if names & {"Home Team Total Corners", "Away Team Total Corners",
                    "Corners - Over/Under"}:
            ngr = rec.get("non_goal_rates") or {}
            hcl, hcn = mean_corner(ngr.get("home"))
            acl, acn = mean_corner(ngr.get("away"))
            if hcl is None:
                hcl = (((rec.get("distill_additions") or {})
                        .get("uniqueteamstats_extra") or {}).get("home") or {}) \
                    .get("crosscheck_season_avg", {}).get("corner_kicks", {}).get("avg")
                hcn = 2
            if acl is None:
                acl = (((rec.get("distill_additions") or {})
                        .get("uniqueteamstats_extra") or {}).get("away") or {}) \
                    .get("crosscheck_season_avg", {}).get("corner_kicks", {}).get("avg")
                acn = 2
            if hcl is not None and acl is not None:
                hcl = shrink(hcl, 4.75, hcn, 5)
                acl = shrink(acl, 4.75, acn, 5)
                corners = [round(hcl, 2), round(acl, 2), round(hcl + acl, 2)]
        # --- data score (pre-research; previews/news added later) ---
        ext = ee.get("external") or {}
        weather_ok = bool((ext.get("weather") or {}).get("value"))
        n_min = min(hr["n"], ar["n"])
        samples = 25 if n_min >= 5 else (15 if n_min >= 3 else 5)
        data = (10 if weather_ok else 0) + samples
        thin = data < 40
        model[eid] = {
            "lh": round(lam_h, 2), "la": round(lam_a, 2),
            "ph": round(ph, 3), "pd": round(pd, 3), "pa": round(pa, 3),
            "h1f": round(h1f, 2), "h1a": round(h1a, 2),
            "h2f": round(h2f, 2), "h2a": round(h2a, 2),
            "a1f": round(a1f, 2), "a1a": round(a1a, 2),
            "a2f": round(a2f, 2), "a2a": round(a2a, 2),
            "p1_o05": None, "p2_o05": None,
            "bhu_no_direct": round(bhu, 3),
            "corners": corners, "data": data,
            "news_note": "0 previews; research pending",
        }
        meta[eid] = {
            "home": ev["home"], "away": ev["away"], "league": ev["league"],
            "kickoff": ev["kickoff_wat"][11:16], "previews": 0, "thin": thin,
        }
        # --- notes for rationale writers ---
        mp = ((rec.get("enrichment") or {}).get("match_performance") or {})
        h2h_n = 0
        h2h_rec = ""
        try:
            hm = (((ee.get("stats") or {}).get("h2h") or [{}])[0].get("data") or {}) \
                .get("matches") or []
            h2h_n = len(hm)
            if hm:
                hw = hd = aw = 0
                for m in hm:
                    ft = (m.get("periods") or {}).get("ft") or {}
                    t = (m.get("teams") or {})
                    hh = (t.get("home") or {}).get("uid")
                    if ft.get("home") is None:
                        continue
                    home_won = ft["home"] > ft["away"]
                    if hh == h_uid:
                        if home_won:
                            hw += 1
                        elif ft["home"] == ft["away"]:
                            hd += 1
                        else:
                            aw += 1
                    else:
                        if home_won:
                            aw += 1
                        elif ft["home"] == ft["away"]:
                            hd += 1
                        else:
                            hw += 1
                h2h_rec = f"{hw}W-{hd}D-{aw}L (home perspective, n={h2h_n})"
        except Exception:
            pass
        notes[eid] = {
            "n_home_season": hr["n"], "n_away_season": ar["n"],
            "n_league_matches": n_league,
            "league_home_avg": round(lh_avg, 2), "league_away_avg": round(la_avg, 2),
            "neutral_ground": neutral,
            "form_home": ((mp.get("home") or {}).get("form_last5") or {}).get("value"),
            "form_away": ((mp.get("away") or {}).get("form_last5") or {}).get("value"),
            "over15_home": ((mp.get("home") or {}).get("over15_pct") or {}).get("value"),
            "over25_home": ((mp.get("home") or {}).get("over25_pct") or {}).get("value"),
            "over15_away": ((mp.get("away") or {}).get("over15_pct") or {}).get("value"),
            "over25_away": ((mp.get("away") or {}).get("over25_pct") or {}).get("value"),
            "h2h": h2h_rec,
            "weather": (ext.get("weather") or {}).get("value"),
            "msport_1x2": ((msport.get(eid) or {}).get("msport_1x2")),
            "market_count": ev.get("odds", {}).get("market_count"),
            "halves_n": (nh, na),
        }
        order.append(eid)
    out = {"date": "2026-12-06", "run": "early_pass",
           "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "model": model, "meta": meta, "order": order, "notes": notes,
           "skipped": skipped}
    with open(os.path.join(WORK, "model_2026-12-06.json"), "w") as f:
        json.dump(out, f, indent=1)
    print(f"MODEL: {len(model)} fixtures, {len(skipped)} skipped")
    for eid in order:
        m = model[eid]
        print(f"  {meta[eid]['kickoff']} {meta[eid]['home'][:20]:20s} v {meta[eid]['away'][:20]:20s} "
              f"lam {m['lh']:.2f}/{m['la']:.2f} 1X2 {m['ph']:.0%}/{m['pd']:.0%}/{m['pa']:.0%} "
              f"data {m['data']} thin={meta[eid]['thin']} corners={m['corners']}")
    for s in skipped:
        print("  SKIPPED:", s)
    return 0


if __name__ == "__main__":
    sys.exit(main())
