#!/usr/bin/env python3
"""Featured 12 strict positive-EV view (Peter approved Items 1-38,
29 Dec 2026). Additive beside adopted 51; Oracle untouched.
Deterministic pre-take admission, devig, coherence, diversification,
overlap cap 2 featured accumulators, lifecycle, rejected audit log.
Probability is judgement until calibration proof; never claim edge proven.
"""
import html
import itertools
import math
from copy import deepcopy
from datetime import datetime, timedelta, timezone

BANNED = ("correct score","multiscore","scorecast","wincast","red card",
 "penalty awarded","exact winning margin","hat-trick",
 "both halves under 1.5 yes","btts no","both teams to score no")
TRUSTED_XG = {"opta","statsbomb","understat","fbref","fotmob","footystats",
 "football-data","gismo","gapfill","backfill","previous_xg","football charts"}
# key,name,type,min,target,max,leglo,leghi,comb_lo,comb_hi,min_ev,min_prob,extra
CATS = [
 ("single_pick","Single Pick (Anchor)","single",1,1,1,1.65,2.15,1.65,2.15,.05,.58,dict(tier=1,signed=True,league=1,family=1.0,rank=("ev","prob"))),
 ("singles_basket","Singles Basket","individual_codes",3,6,8,1.60,2.25,None,None,.035,.55,dict(tier=1,league=2,family=.35,rank=("ev","prob"))),
 ("3_odds","3 Odds (Priority)","accumulator",3,3,3,1.38,1.56,2.85,3.65,.02,.68,dict(tier=1,league=1,family=.67,joint=.31,rank=("prob","ev"),families=("totals over 1.5","double chance","draw no bet","team totals over 0.5"))),
 ("double_pick","Double Pick","accumulator",2,2,2,1.45,1.75,2.10,2.95,.03,.65,dict(tier=1,league=1,family=.50,rank=("prob","ev"),families=("1x2","double chance","draw no bet","totals over","btts yes"))),
 ("steady_5","Steady 5","accumulator",4,5,5,1.45,1.72,5.0,8.50,.025,.60,dict(tier=1,league=2,family=.40,rank=("prob","ev"))),
 ("consensus_8","Consensus 8","accumulator",5,8,8,1.40,1.80,15.0,45.0,.02,.60,dict(league=2,family=.40,rank=("weaker","ev"),exact=True,gap=.08)),
 ("value_six","Value Six (EV+)","accumulator",4,6,6,1.70,2.40,15.0,50.0,.05,.48,dict(tier=1,league=2,family=.35,rank=("ev","prob"))),
 ("goal_rush","Goal Rush","accumulator",4,6,6,1.50,1.95,10.0,28.0,.025,.58,dict(league=2,family=.50,rank=("ev","xg"),min_xg=2.75,families=("totals over 2.5","btts yes","team totals over 1.5"))),
 ("xg_edge_6","xG Edge 6","accumulator",4,6,6,1.55,2.05,8.0,25.0,.03,.55,dict(league=2,family=.40,rank=("ev","prob"),xg_sample=5)),
 ("halves_tempo_6","Halves & Tempo 6","accumulator",4,6,6,1.45,1.85,8.0,22.0,.025,.60,dict(league=2,family=.50,rank=("ev","prob"),families=("1h over 0.5","2h over 0.5","2h over 1.5","both halves over 0.5 yes"))),
 ("lottery_ticket","Lottery Ticket (Priority)","accumulator",12,18,20,1.28,1.75,100.0,1000.0,.015,.60,dict(tier=1,league=3,family=.40,rank=("ev","prob"),supported=True,no_disagree=True)),
 ("feeling_lucky_whatsapp","Feeling Lucky (WhatsApp)","external_dispatch",3,5,5,1.55,2.00,8.0,20.0,.04,.62,dict(signed=True,league=1,family=.40,rank=("ev","prob"),buffer=10)),
]
SPEC={c[0]:c for c in CATS}

def _f(v):
    try:
        x=float(v); return x if math.isfinite(x) else None
    except Exception: return None

def devig(target, odds_list, method=None):
    """Return (prob,valid,method). Power for 3-way, multiplicative else.
    Missing/invalid/overround<=1 fail closed."""
    odds=[_f(x) for x in (odds_list or [])]; t=_f(target)
    if t is None or t<=1 or not odds or any(x is None or x<=1 for x in odds):
        return None,False,method or "unavailable"
    raw=[1/x for x in odds]
    if sum(raw)<=1.0: return None,False,method or "unavailable"
    method=method or ("power" if len(odds)==3 else "multiplicative")
    if method=="power":
        lo,hi=0.01,5.0
        for _ in range(80):
            k=(lo+hi)/2
            if sum(r**k for r in raw)>1: lo=k
            else: hi=k
        return (1/t)**((lo+hi)/2),True,method
    return (1/t)/sum(raw),True,"multiplicative"

def ev(prob,odds):
    p,o=_f(prob),_f(odds)
    return None if p is None or o is None else p*o-1

def goat_tier_preference(prob,odds):
    """Ranking bonus only, never deletion (Item9)."""
    p,o=_f(prob),_f(odds); e=ev(p,o)
    if p is None or o is None or e is None: return 0.0
    bonus=0.0
    if .52<=p<=.60 and 1.67<=o<=2.05 and e>=.03: bonus+=10
    if .65<=p<=.80 and 1.25<=o<=1.54 and e>0: bonus+=10
    if e<=0: bonus-=10
    return bonus

def support_score(pick):
    """Arbiter defined-parameter support (Item10), auditable parts."""
    if not pick or pick.get("no_bet"): return -1e9,{}
    parts={}
    parts["data"]=20*max(0,min(1,_f(pick.get("data_completeness")) or 0))
    parts["audit"]={"SUPPORTED":20,"WEAK":5,"UNVERIFIABLE":0,"NOT_SUPPORTED":-20}.get(str(pick.get("audit_status") or "").upper(),0)
    gap=_f(pick.get("coherence_gap")); parts["coherence"]=0 if gap is None else max(-20,20-100*gap)
    e=_f(pick.get("calibrated_ev")); parts["ev"]=0 if e is None else max(-20,min(20,200*e))
    parts["story"]=10*max(0,min(1,_f(pick.get("story_strength")) or 0))
    parts["identity"]=10 if pick.get("exact_identity") else 0
    parts["prob"]=10*max(0,min(1,_f(pick.get("model_prob")) or 0))
    return sum(parts.values()),parts

def arbiter_choose(oracle,goat):
    """Pick stronger supported engine selection; never third/reject both.
    Oracle No bet + GOAT pick signs GOAT (and vice versa)."""
    if (not oracle or oracle.get("no_bet")) and goat and not goat.get("no_bet"):
        return {"winner":"GOAT","pick":deepcopy(goat),"reason":"Oracle No bet, GOAT selection signed","scores":{}}
    if (not goat or goat.get("no_bet")) and oracle and not oracle.get("no_bet"):
        return {"winner":"Oracle","pick":deepcopy(oracle),"reason":"GOAT No bet, Oracle selection signed","scores":{}}
    if (not oracle or oracle.get("no_bet")) and (not goat or goat.get("no_bet")): return {"winner":None,"pick":None,"reason":"both No bet","scores":{}}
    os_,op=support_score(oracle); gs,gp=support_score(goat)
    winner="Oracle" if os_>=gs else "GOAT"
    return {"winner":winner,"pick":deepcopy(oracle if winner=="Oracle" else goat),
      "reason":"stronger defined-parameter support","scores":{"Oracle":os_,"GOAT":gs},
      "parts":{"Oracle":op,"GOAT":gp}}

def _parse_dt(v):
    if isinstance(v,datetime): return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
    if not v: return None
    try:
        d=datetime.fromisoformat(str(v).replace("Z","+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except Exception: return None

def normalize(raw):
    """Preserve all fields, add canonical featured fields (Item8/28)."""
    leg=deepcopy(raw or {}) if isinstance(raw,dict) else {}
    # Arbiter wiring: nested engine picks -> stronger supported signed final.
    if isinstance(leg.get("oracle_pick"),dict) or isinstance(leg.get("goat_pick"),dict):
        chosen=arbiter_choose(leg.get("oracle_pick"),leg.get("goat_pick"))
        if chosen.get("pick"):
            keep={k:leg.get(k) for k in ("event_id","eventId","fixture","home","away","league","kickoff_iso","kickoff_wat","kickoff","level")}
            leg.update(deepcopy(chosen["pick"])); leg.update({k:v for k,v in keep.items() if v is not None})
            leg["arbiter_winner"]=chosen["winner"]; leg["arbiter_scores"]=chosen.get("scores")
            leg["arbiter_reason"]=chosen.get("reason"); leg["is_signed_arbiter"]=True
            leg["source"]="arbiter_final"
    prob=_f(leg.get("model_prob"))
    if prob is not None and prob>1: prob=prob/100 if prob<=100 else None
    if prob is not None and not (0<=prob<=1): prob=None
    if prob is None:
        for k in ("confidence_calibrated","confidence","c_hat","raw_prob"):
            prob=_f(leg.get(k))
            if prob is not None:
                if prob>1: prob/=100
                break
    leg["model_prob"]=prob
    leg["event_id"]=str(leg.get("event_id") or leg.get("eventId") or "")
    leg["fixture"]=leg.get("fixture") or ((leg.get("home") or "")+" v "+(leg.get("away") or "")).strip()
    leg["bookie_odds"]=_f(leg.get("bookie_odds") or leg.get("odds"))
    leg["family"]=str(leg.get("family") or leg.get("market_family") or "").lower()
    leg["market"]=str(leg.get("market") or "")
    audit=leg.get("audit_status")
    if not audit:
        audit=(((leg.get("goal_verifier") or {}).get("evidence_audit") or {}).get("verdict"))
    leg["audit_status"]=str(audit or "UNVERIFIABLE").upper()
    leg["thin_data"]=bool(leg.get("thin_data"))
    tier=leg.get("data_tier")
    if tier is None: tier=0 if leg.get("level")=="Senior" and not leg["thin_data"] else 2
    try: leg["data_tier"]=int(tier)
    except Exception: leg["data_tier"]=2
    leg["is_senior"]=leg.get("is_senior") is True or (leg.get("is_senior") is None and leg.get("level","Senior")=="Senior")
    leg["is_main_run"]=leg.get("is_main_run") is not False
    leg["is_simulated"]=bool(leg.get("is_simulated") or leg.get("simulated"))
    leg["is_signed_arbiter"]=bool(leg.get("is_signed_arbiter") or leg.get("signed_arbiter") or leg.get("arbiter_final"))
    sharp=leg.get("sharp_market_odds") or leg.get("sharp_odds_list")
    target=leg.get("sharp_odds") or leg.get("sharp_target_odds")
    if isinstance(sharp,(int,float)): sharp=[sharp]
    p,valid,method=devig(target,sharp,leg.get("devig_method"))
    leg["devig_prob"]=p; leg["devig_valid"]=valid; leg["devig_method"]=method
    leg["sharp_source"]=str(leg.get("sharp_source") or "Not publicly available")
    leg["calibrated_ev"]=ev(prob,leg["bookie_odds"])
    leg["fair_odds"]=(1/prob if prob else None)
    leg["coherence_gap"]=(abs(prob-p) if prob is not None and p is not None else None)
    leg["goat_tier_preference"]=goat_tier_preference(prob,leg["bookie_odds"])
    leg["probability_label"]="judgement, calibration proof pending"
    return leg

def _global_reject(leg,now,buffer=30):
    m=(leg["market"]+" "+str(leg.get("outcome") or "")+" "+leg["family"]).lower()
    if any(b in m for b in BANNED): return "BANNED_MARKET"
    if " under " in " "+m+" " or m.startswith("under"): return "BANNED_UNDER"
    if not leg["is_senior"] or not leg["is_main_run"] or leg["is_simulated"]: return "FIXTURE_FENCE"
    ko=_parse_dt(leg.get("kickoff_iso") or leg.get("kickoff_wat") or leg.get("kickoff"))
    if ko is None or ko < now+timedelta(minutes=buffer): return "KICKOFF_BUFFER"
    if leg["thin_data"]: return "THIN_DATA"
    if leg["audit_status"]=="NOT_SUPPORTED": return "NOT_SUPPORTED"
    if not leg["devig_valid"]: return "DEVIG_INVALID"
    if leg["calibrated_ev"] is None or leg["calibrated_ev"]<=0: return "NEGATIVE_EV"
    if leg["coherence_gap"] is None or leg["coherence_gap"]>.12: return "COHERENCE_QUARANTINE"
    return None

def _cat_reject(leg,spec,usage):
    key,_,typ,_,_,_,lo,hi,_,_,min_ev,min_prob,x=spec
    if typ=="accumulator" and usage.get(leg["event_id"],0)>=2: return "OVERLAP_CAP_2"
    if not (lo<=leg["bookie_odds"]<=hi): return "LEG_ODDS_BAND"
    if leg["calibrated_ev"]<min_ev: return "MIN_EV"
    if leg["model_prob"] is None or leg["model_prob"]<min_prob: return "MIN_PROB"
    if "tier" in x and leg["data_tier"]>x["tier"]: return "DATA_TIER"
    if x.get("signed") and not leg["is_signed_arbiter"]: return "SIGNED_ARBITER_REQUIRED"
    fams=x.get("families")
    if fams and not any(f in leg["family"] or f in leg["market"].lower() for f in fams): return "FAMILY_NOT_ALLOWED"
    if key=="3_odds" and ("over 1.5" in leg["family"] or "over 1.5" in leg["market"].lower()):
        if (_f(leg.get("league_over15_rate")) or 0)<.70: return "LEAGUE_OVER15_BASE_RATE"
    if "min_xg" in x and (_f(leg.get("combined_xg")) or 0)<x["min_xg"]: return "COMBINED_XG"
    if "xg_sample" in x:
        if (_f(leg.get("xg_sample_matches")) or 0)<x["xg_sample"]: return "XG_SAMPLE"
        if str(leg.get("xg_source") or "").lower() not in TRUSTED_XG: return "XG_SOURCE"
    if x.get("exact"):
        op,gp=_f(leg.get("oracle_prob")),_f(leg.get("goat_prob"))
        if not leg.get("engine_exact_match") or op is None or gp is None or abs(op-gp)>x["gap"]: return "EXACT_AGREEMENT"
        leg["weaker_engine_prob"]=min(op,gp)
    if x.get("supported") and leg["audit_status"]!="SUPPORTED": return "AUDIT_SUPPORTED_REQUIRED"
    if x.get("no_disagree") and leg.get("story_disagreement"): return "STORY_DISAGREEMENT"
    return None

def _rank(legs,spec):
    fields=spec[-1]["rank"]
    def val(l,f):
        return {"ev":l["calibrated_ev"],"prob":l["model_prob"],"xg":_f(l.get("combined_xg")) or 0,
                "weaker":l.get("weaker_engine_prob") or 0}[f] or 0
    return sorted(legs,key=lambda l:tuple(-val(l,f) for f in fields)+
        ((_parse_dt(l.get("kickoff_iso") or l.get("kickoff_wat")) or datetime.max.replace(tzinfo=timezone.utc)),l["event_id"]))

def _metrics(legs):
    joint=1.0; comb=1.0
    for l in legs: joint*=l["model_prob"]; comb*=l["bookie_odds"]
    return joint,comb,(joint*comb-1 if legs else None)

def _compile(spec,pool,usage,rejected):
    key,name,typ,mn,target,mx,lo,hi,clo,chi,_,_,x=spec
    cand=[]
    for leg in pool:
        r=_cat_reject(leg,spec,usage)
        if r: rejected.append({"event_id":leg["event_id"],"fixture":leg["fixture"],"market":leg["market"],"category":key,"rejection_code":r,"detail":r})
        else: cand.append(leg)
    cand=_rank(cand,spec)
    selected=[]
    if key=="3_odds":
        best=None
        for combo in itertools.combinations(cand[:20],3):
            if len({l["event_id"] for l in combo})<3: continue
            if len({l.get("league") for l in combo})<3: continue
            j,c,_=_metrics(combo)
            if clo<=c<=chi and j>=x["joint"] and (best is None or j>best[0]): best=(j,list(combo))
        selected=best[1] if best else []
    else:
        seen=set(); leagues={}; families={}
        fam_cap=max(1,math.floor(target*x.get("family",1)))
        for leg in cand:
            if len(selected)>=mx: break
            if leg["event_id"] in seen: continue
            if leagues.get(leg.get("league"),0)>=x.get("league",99): continue
            if families.get(leg["family"],0)>=fam_cap: continue
            trial=selected+[leg]; _,comb,_=_metrics(trial)
            if chi is not None and comb>chi and typ=="accumulator": continue
            selected=trial; seen.add(leg["event_id"])
            leagues[leg.get("league")]=leagues.get(leg.get("league"),0)+1
            families[leg["family"]]=families.get(leg["family"],0)+1
    joint,comb,sev=_metrics(selected)
    reason=None
    if len(selected)<mn: reason="below minimum legs %d/%d, never padded"%(len(selected),mn)
    elif clo is not None and comb<clo: reason="combined odds below minimum"
    elif x.get("joint") and joint<x["joint"]: reason="joint probability below floor"
    if reason:
        return {"key":key,"name":name,"type":typ,"status":"EMPTY","legs":[],"legs_count":0,
          "target_legs":target,"combined_odds":0,"joint_hit_prob":0,"slip_ev":None,
          "shortfall_reason":reason,"booking_code":None,"booking_eligible":False}
    status="BOOKED" if len(selected)>=target else "SHORT_SHIPPED"
    if typ=="accumulator":
        for l in selected: usage[l["event_id"]]=usage.get(l["event_id"],0)+1
    return {"key":key,"name":name,"type":typ,"status":status,"legs":selected,
      "legs_count":len(selected),"target_legs":target,"combined_odds":comb,
      "joint_hit_prob":joint,"slip_ev":sev,
      "shortfall_reason":None if status=="BOOKED" else "pool exhausted at %d lawful legs, never padded"%len(selected),
      "booking_code":None,"booking_eligible":True,
      "guidance":{"singles_stake_pct":[1,2],"accumulator_stake_pct":[.25,.5],
                  "bonus_adjusted_ev":"verified bonus terms required, otherwise Not publicly available"}}

def build_featured12(raw_legs,now=None):
    """Build featured12 only; caller keeps adopted51 unchanged."""
    now=_parse_dt(now) or datetime.now(timezone.utc)
    legs=[normalize(x) for x in (raw_legs or [])]
    rejected=[]; pool=[]
    for leg in legs:
        r=_global_reject(leg,now,30)
        # Feeling Lucky 10-min exception handled by category pool below.
        if r and r!="KICKOFF_BUFFER":
            rejected.append({"event_id":leg["event_id"],"fixture":leg["fixture"],"market":leg["market"],"category":"global","rejection_code":r,"detail":r})
        elif r=="KICKOFF_BUFFER" and _global_reject(leg,now,10):
            rejected.append({"event_id":leg["event_id"],"fixture":leg["fixture"],"market":leg["market"],"category":"global","rejection_code":r,"detail":r})
        else: pool.append(leg)
    usage={}; slips=[]
    for spec in CATS:
        cat_pool=[l for l in pool if not _global_reject(l,now,spec[-1].get("buffer",30))]
        slips.append(_compile(spec,cat_pool,usage,rejected))
    booked=sum(1 for s in slips if s["status"] in ("BOOKED","SHORT_SHIPPED"))
    board={"schema_version":"2.0.0","engine":"OddxG_EV_Board_Compiler",
      "build_timestamp_wat":now.astimezone(timezone(timedelta(hours=1))).isoformat(),
      "board_status":"ACTIVE" if booked>=4 else "PARTIAL",
      "pool_audit":{"total_evaluated":len(legs),"admitted_count":len(pool),"rejected_count":len(rejected)},
      "slips":slips,"rejected_audit_log":rejected,"overlap_usage":usage,
      "presentation_order":[s["key"] for s in slips],
      "probability_label":"judgement, calibration proof pending"}
    board["presentation_html"]=render_featured12_html(board)
    return board

def rebind_featured(slip,live,now=None):
    """Featured drift: drop kickoff<10/suspended/live EV<=0, re-evaluate."""
    now=_parse_dt(now) or datetime.now(timezone.utc); spec=SPEC[slip["key"]]; kept=[]
    for leg in slip.get("legs",[]):
        info=(live or {}).get(leg["event_id"],{})
        ko=_parse_dt(leg.get("kickoff_iso") or leg.get("kickoff_wat"))
        if info.get("suspended") or (ko and ko<now+timedelta(minutes=10)): continue
        odds=_f(info.get("odds")) or leg["bookie_odds"]
        if ev(leg["model_prob"],odds)<=0: continue
        x=deepcopy(leg); x["bookie_odds"]=odds; x["calibrated_ev"]=ev(x["model_prob"],odds); kept.append(x)
    joint,comb,sev=_metrics(kept)
    if len(kept)<spec[3] or (spec[8] is not None and comb<spec[8]):
        return {**slip,"status":"EMPTY","legs":[],"legs_count":0,"booking_code":None,
                "booking_eligible":False,"shortfall_reason":"live rebind failed minimum gates"}
    return {**slip,"legs":kept,"legs_count":len(kept),"combined_odds":comb,
            "joint_hit_prob":joint,"slip_ev":sev,
            "status":"BOOKED" if len(kept)>=spec[4] else "SHORT_SHIPPED"}

def render_featured12_html(board):
    """Featured-first presentation, all dynamic text escaped."""
    slips=(board or {}).get("slips") or []
    out=['<section class="featured12"><h2>Featured 12</h2>']
    for slip in slips:
        out.append('<article class="featured-slip"><h3>%s</h3>'%html.escape(str(slip.get("name") or "")))
        out.append('<p>Status %s | legs %s | combined %s | joint %s | slip EV %s</p>'%(
          html.escape(str(slip.get("status") or "")),slip.get("legs_count",0),
          slip.get("combined_odds"),slip.get("joint_hit_prob"),slip.get("slip_ev")))
        if slip.get("shortfall_reason"): out.append('<p>%s</p>'%html.escape(str(slip["shortfall_reason"])))
        if slip.get("booking_code"): out.append('<p>Code %s</p>'%html.escape(str(slip["booking_code"])))
        if slip.get("sportybet_link"): out.append('<p><a href="%s">SportyBet slip</a></p>'%html.escape(str(slip["sportybet_link"]),quote=True))
        out.append('<table><thead><tr><th>Fixture</th><th>Market</th><th>Odds</th><th>Devig</th><th>Model</th><th>EV</th></tr></thead><tbody>')
        for leg in slip.get("legs") or []:
            out.append('<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>'%(
              html.escape(str(leg.get("fixture") or "")),html.escape(str(leg.get("market") or "")),
              leg.get("bookie_odds"),leg.get("devig_prob"),leg.get("model_prob"),leg.get("calibrated_ev")))
        out.append('</tbody></table></article>')
    rejected=(board or {}).get("rejected_audit_log") or []
    out.append('<p>Rejected audit log: %d entries</p></section>'%len(rejected))
    return "".join(out)

def book_featured12(board,live_lookup,mint_code,now=None,link_builder=None):
    """Book eligible featured slips via injected seams; alias identical sets.
    Singles basket mints per leg. Empty/refused mint nothing. No stakes."""
    result=deepcopy(board or {}); minted={}; codes=[]
    for slip in result.get("slips") or []:
        if not slip.get("booking_eligible") or slip.get("status") not in ("BOOKED","SHORT_SHIPPED"):
            slip["booking_code"]=None; continue
        rebound=rebind_featured(slip,{l["event_id"]:(live_lookup(l) or {}) for l in slip.get("legs") or []},now=now)
        slip.update(rebound)
        if not slip.get("booking_eligible"): continue
        chunks=[[l] for l in slip["legs"]] if slip["key"]=="singles_basket" else [slip["legs"]]
        slip_codes=[]
        for chunk in chunks:
            identity=tuple(sorted((l.get("event_id"),l.get("market"),str(l.get("outcome") or "")) for l in chunk))
            if identity in minted:
                code=minted[identity]
            else:
                code=mint_code(deepcopy(chunk)); minted[identity]=code; codes.append(code)
            slip_codes.append(code)
        slip["booking_codes"]=slip_codes
        slip["booking_code"]=slip_codes[0] if slip_codes else None
        if link_builder and slip["booking_code"]:
            try: slip["sportybet_link"]=link_builder(slip["booking_code"])
            except Exception: slip["sportybet_link"]=None
    result["booking_codes"]=codes
    result["presentation_html"]=render_featured12_html(result)
    return result
