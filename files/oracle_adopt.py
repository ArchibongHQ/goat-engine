"""Oracle adopt items, live 17 Dec 2026, no shadow.
Market anchored confidence cap, unique pick scoreboard,
eventId paired grading, tier and corroboration per pick."""
import math
from collections import defaultdict

def market_anchored_cap(conf_adj, p_fair, data_100=0):
    """Cap claimed chance toward de-vigged market chance.
    Strong data (70+) allows +5 points over market, else +2.
    50-60 band is where GOAT was overconfident, cap bites hardest there."""
    if p_fair is None:
        return conf_adj
    allowance = 0.05 if (data_100 or 0) >= 70 else 0.02
    return min(conf_adj, float(p_fair) + allowance)

def data_tier(data_100):
    d = data_100 or 0
    return "A" if d >= 70 else "B" if d >= 40 else "C"

def corroboration_count(feats):
    feats = feats or {}
    n = 0
    if feats.get("previews_found") or feats.get("previews"): n += 1
    if feats.get("fd_covered"): n += 1
    if feats.get("livescore", {}).get("present") if isinstance(feats.get("livescore"), dict) else False: n += 1
    if feats.get("elo_present") or feats.get("elo_home") is not None: n += 1
    if feats.get("xg_present"): n += 1
    return n

def _ci(p, n):
    if not n: return [None, None]
    se = math.sqrt(max(p*(1-p),0)/n)
    return [round(max(0,p-1.96*se),4), round(min(1,p+1.96*se),4)]

def unique_pick_scoreboard(picks):
    """picks: dicts eventId, market, odds, result win/loss/push, confidence.
    Dedupe by eventId+market+outcome, grade once."""
    seen={}
    for p in picks:
        key=(p.get("eventId"),p.get("market"),p.get("outcome"))
        seen.setdefault(key,p)
    rows=list(seen.values())
    def agg(rs):
        graded=[r for r in rs if r.get("result") in ("win","loss")]
        wins=sum(1 for r in graded if r["result"]=="win")
        roi=sum((r["odds"]-1) if r["result"]=="win" else -1 for r in graded)/len(graded) if graded else None
        hit=wins/len(graded) if graded else None
        return {"n":len(rs),"graded":len(graded),"wins":wins,
                "hit_rate":round(hit,4) if hit is not None else None,
                "hit_ci95":_ci(hit,len(graded)) if hit is not None else [None,None],
                "roi":round(roi,4) if roi is not None else None}
    by_market=defaultdict(list); by_odds=defaultdict(list)
    for r in rows:
        by_market[str(r.get("market"))].append(r)
        o=r.get("odds") or 0
        band="<1.5" if o<1.5 else "1.5-2.0" if o<2 else "2.0-3.0" if o<3 else "3.0+"
        by_odds[band].append(r)
    return {"total":agg(rows),
            "by_market":{k:agg(v) for k,v in sorted(by_market.items())},
            "by_odds_band":{k:agg(v) for k,v in sorted(by_odds.items())}}

def paired_grading(oracle_picks, goat_picks):
    """Join on eventId, four buckets plus paired ROI."""
    o={p["eventId"]:p for p in oracle_picks if p.get("eventId")}
    g={p["eventId"]:p for p in goat_picks if p.get("eventId")}
    both=sorted(set(o)&set(g))
    buckets={"both_hit":0,"both_loss":0,"oracle_hit_goat_loss":0,"goat_hit_oracle_loss":0,"ungraded":0}
    for eid in both:
        ow, gw = o[eid].get("result"), g[eid].get("result")
        if ow not in ("win","loss") or gw not in ("win","loss"):
            buckets["ungraded"]+=1; continue
        if ow=="win" and gw=="win": buckets["both_hit"]+=1
        elif ow=="loss" and gw=="loss": buckets["both_loss"]+=1
        elif ow=="win": buckets["oracle_hit_goat_loss"]+=1
        else: buckets["goat_hit_oracle_loss"]+=1
    return {"overlap":len(both),"buckets":buckets,
            "oracle":unique_pick_scoreboard([o[e] for e in both])["total"],
            "goat":unique_pick_scoreboard([g[e] for e in both])["total"]}
