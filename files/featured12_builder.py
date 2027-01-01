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
import re
from copy import deepcopy
from datetime import datetime, timedelta, timezone
try:
 import sharp_record as _sharp
 import basket_contract as _basket
except Exception:  # package-style import fallback
 from files import sharp_record as _sharp
 from files import basket_contract as _basket

BANNED = ("correct score","exact score","multiscore","scorecast","wincast","red card",
 "sending off","penalty awarded","exact winning margin","hat trick",
 "both halves under 1.5 yes","btts no","both teams to score no","gg no")
TRUSTED_XG = {"opta","statsbomb","understat","fbref","fotmob"}
# key,name,type,min,target,max,leglo,leghi,comb_lo,comb_hi,min_ev,min_prob,extra
CATS = [
 ("single_pick","Single Pick (Anchor)","single",1,1,1,1.25,2.05,1.25,2.05,0.0,.52,dict(tier=1,signed=True,league=1,family=1.0,literal_tier=True,rank=("ev","prob"))),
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
    if isinstance(v,bool): return None
    try:
        x=float(v); return x if math.isfinite(x) else None
    except Exception: return None

def _b(v):
    if isinstance(v,bool): return v
    if isinstance(v,(int,float)):
        x=_f(v); return bool(x) if x is not None else False
    if isinstance(v,str): return v.strip().lower() in ("1","true","yes","y","t")
    return bool(v) if v is not None else False

def _prob(v):
    p=_f(v)
    if p is None: return None
    if p>1:
        if p<=100: p/=100
        else: return None
    return p if 0<=p<=1 else None

def devig(target, odds_list, method=None):
    """Return (prob,valid,method). Power for 3-way, multiplicative else.
    Missing/invalid/overround<=1 fail closed."""
    odds=[_f(x) for x in (odds_list or [])]; t=_f(target)
    if t is None or t<=1 or len(odds) not in (2,3) or any(x is None or x<=1 for x in odds):
        return None,False,method or "unavailable"
    if not any(abs(t-x)<=1e-9 for x in odds):
        return None,False,method or "unavailable"
    raw=[1/x for x in odds]
    if sum(raw)<=1.0: return None,False,method or "unavailable"
    # PRD: 3-way sharp bench uses power, 2-way uses multiplicative.
    m="power" if len(odds)==3 else "multiplicative"
    if m=="power":
        lo,hi=0.01,5.0
        for _ in range(80):
            k=(lo+hi)/2
            if sum(r**k for r in raw)>1: lo=k
            else: hi=k
        p=(1/t)**((lo+hi)/2)
    else:
        p=(1/t)/sum(raw)
    if _f(p) is None or not (0<p<1):
        return None,False,m
    return p,True,m

def ev(prob,odds):
    p,o=_f(prob),_f(odds)
    return None if p is None or o is None else p*o-1

def literal_tier(prob,odds):
    """Peter literal framework 30 Dec 2026, Featured single pick only.

    Option A balanced value: probability 52 to 60 percent, odds 1.67 to
    2.05, positive expected value. Option B high-confidence anchor:
    probability 65 to 80 percent, odds 1.25 to 1.54, positive expected
    value. Returns "A", "B" or None. Adopted 51 never uses this gate.
    """
    p,o=_f(prob),_f(odds); e=ev(p,o)
    if p is None or o is None or e is None or e<=0: return None
    if .52<=p<=.60 and 1.67<=o<=2.05: return "A"
    if .65<=p<=.80 and 1.25<=o<=1.54: return "B"
    return None

def goat_tier_preference(prob,odds):
    """Ranking bonus for literal tiers; hard gate is single_pick only."""
    p,o=_f(prob),_f(odds); e=ev(p,o)
    if p is None or o is None or e is None: return 0.0
    bonus=10.0 if literal_tier(p,o) else 0.0
    if e<=0: bonus-=10
    return bonus

def support_score(pick):
    """Arbiter defined-parameter support (Item10), auditable parts."""
    if not isinstance(pick,dict) or not pick or pick.get("no_bet"): return -1e9,{}
    parts={}
    dc=_f(pick.get("data_completeness"))
    if dc is not None and 1<dc<=100: dc/=100
    parts["data"]=20*max(0,min(1,dc or 0))
    audit=_audit_status(pick)
    parts["audit"]={"SUPPORTED":20,"WEAK":5,"WEAKLY_SUPPORTED":5,"UNVERIFIABLE":0,"NOT_SUPPORTED":-20}.get(audit,0)
    gap=_f(pick.get("coherence_gap")); parts["coherence"]=0 if gap is None else max(-20,20-100*abs(gap))
    e=_f(pick.get("calibrated_ev")); parts["ev"]=0 if e is None else max(-20,min(20,200*e))
    parts["story"]=10*max(0,min(1,_f(pick.get("story_strength")) or 0))
    parts["identity"]=10 if pick.get("exact_identity") else 0
    parts["prob"]=10*max(0,min(1,_prob(pick.get("model_prob")) or 0))
    return sum(parts.values()),parts

def arbiter_choose(oracle,goat):
    """Pick stronger supported engine selection; never third/reject both.
    Oracle No bet + GOAT pick signs GOAT (and vice versa)."""
    o=oracle if isinstance(oracle,dict) else {}
    g=goat if isinstance(goat,dict) else {}
    o_nb=(not o) or bool(o.get("no_bet"))
    g_nb=(not g) or bool(g.get("no_bet"))
    if o_nb and g_nb: return {"winner":None,"pick":None,"reason":"both No bet","scores":{}}
    if o_nb: return {"winner":"GOAT","pick":deepcopy(g),"reason":"Oracle No bet, GOAT selection signed","scores":{}}
    if g_nb: return {"winner":"Oracle","pick":deepcopy(o),"reason":"GOAT No bet, Oracle selection signed","scores":{}}
    os_,op=support_score(o); gs,gp=support_score(g)
    winner="Oracle" if os_>=gs else "GOAT"
    return {"winner":winner,"pick":deepcopy(o if winner=="Oracle" else g),
      "reason":"stronger defined-parameter support","scores":{"Oracle":os_,"GOAT":gs},
      "parts":{"Oracle":op,"GOAT":gp}}

def _parse_dt(v):
    if isinstance(v,datetime): return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
    if not v: return None
    try:
        d=datetime.fromisoformat(str(v).replace("Z","+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except Exception: return None

def _audit_status(leg):
    """One label truth, fail closed: NOT_SUPPORTED in any stamp wins."""
    if not isinstance(leg,dict): return "UNVERIFIABLE"
    labels=[]
    for k in ("audit_status","audit_verdict","evidence_verdict"):
        v=leg.get(k)
        if v: labels.append(str(v).strip().upper())
    for block_name in ("goal_verifier","engine_selfcheck"):
        block=leg.get(block_name)
        if isinstance(block,dict):
            if block_name=="goal_verifier" and block.get("action")=="SWAP":
                ea=block.get("swap_target_audit")
            else:
                ea=block.get("evidence_audit")
            if isinstance(ea,dict):
                for k in ("verdict","audit_verdict","status"):
                    if ea.get(k): labels.append(str(ea[k]).strip().upper())
            for k in ("evidence_audit_verdict","evidence_verdict"):
                if block.get(k): labels.append(str(block[k]).strip().upper())
    ea=leg.get("evidence_audit")
    if isinstance(ea,dict):
        for k in ("verdict","audit_verdict","status"):
            if ea.get(k): labels.append(str(ea[k]).strip().upper())
    if "NOT_SUPPORTED" in labels: return "NOT_SUPPORTED"
    for lab in labels:
        if lab: return lab
    return "UNVERIFIABLE"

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
    prob=_prob(leg.get("model_prob"))
    if prob is None:
        for k in ("confidence_calibrated","confidence","c_hat","raw_prob","p_model","p_model_pct","p_win"):
            prob=_prob(leg.get(k))
            if prob is not None: break
    leg["model_prob"]=prob
    leg["event_id"]=str(leg.get("event_id") or leg.get("eventId") or "")
    leg["fixture"]=leg.get("fixture") or ((leg.get("home") or "")+" v "+(leg.get("away") or "")).strip()
    leg["bookie_odds"]=_f(leg.get("bookie_odds") if leg.get("bookie_odds") is not None else leg.get("odds"))
    leg["market"]=str(leg.get("market") or "")
    fam=str(leg.get("family") or leg.get("market_family") or "").strip().lower()
    if not fam:
        mt=leg["market"].lower(); oc=str(leg.get("outcome") or "").strip().lower()
        if "over/under" in mt or "total" in mt:
            pre=""
            if "1st half" in mt or "1h" in mt or "half 1" in mt: pre="1h "
            elif "2nd half" in mt or "2h" in mt or "half 2" in mt: pre="2h "
            elif "team" in mt: pre="team totals "
            else: pre="totals "
            fam=(pre+oc).strip()
        elif "double chance" in mt: fam="double chance"
        elif "draw no bet" in mt: fam="draw no bet"
        elif "both teams" in mt or "btts" in mt: fam="btts "+oc
        elif "1x2" in mt or "match winner" in mt or "home/draw/away" in mt: fam="1x2"
    leg["family"]=fam
    leg["audit_status"]=_audit_status(leg)
    # Real verdict adapter: thin/full tier and Senior level stamps.
    if isinstance(leg.get("data_tier"),str):
        t=leg["data_tier"].strip().lower()
        if "thin_data" not in leg: leg["thin_data"]=(t=="thin")
        leg["data_tier"]=2 if t=="thin" else 1 if t=="full" else 2
    leg["_thin_stamp_present"]=any(k in leg for k in ("thin_data","thin_flag","is_thin_data"))
    leg["_main_stamp_present"]=("is_main_run" in leg)
    thin=_b(leg.get("thin_data")) or _b(leg.get("thin_flag")) or _b(leg.get("is_thin_data"))
    leg["thin_data"]=thin
    if "thin_flag" not in leg: leg["thin_flag"]=thin
    if "audit_verdict" not in leg: leg["audit_verdict"]=leg["audit_status"]
    if "implied_probability" not in leg and "implied_prob" in leg:
        leg["implied_probability"]=leg.get("implied_prob")
    if "lower_bound_ev" not in leg and "lb_ev" in leg:
        leg["lower_bound_ev"]=leg.get("lb_ev")
    raw_senior=leg.get("is_senior")
    if raw_senior is None: raw_senior=leg.get("senior_eligible")
    if raw_senior is None:
        lvl=leg.get("level")
        senior=bool(isinstance(lvl,str) and lvl.strip().lower()=="senior")
    else:
        senior=_b(raw_senior)
    leg["is_senior"]=senior
    raw_main=leg.get("is_main_run")
    leg["is_main_run"]=False if raw_main is None else _b(raw_main)
    league_txt=str(leg.get("league") or "").lower()
    market_txt=str(leg.get("market") or "").lower()
    leg["is_simulated"]=bool(_b(leg.get("is_simulated")) or _b(leg.get("simulated"))
                             or _b(leg.get("simulated_reality"))
                             or "simulated reality" in league_txt or "simulated reality" in market_txt)
    leg["is_signed_arbiter"]=bool(_b(leg.get("is_signed_arbiter")) or _b(leg.get("signed_arbiter"))
                                 or _b(leg.get("arbiter_final")) or _b(leg.get("signed_final"))
                                 or str(leg.get("source") or "").strip().lower()=="arbiter_final")
    tier=leg.get("data_tier")
    if tier is None: tier=2
    try:
        tier=int(tier)
        if tier<0 or tier>2: tier=2
    except Exception: tier=2
    leg["data_tier"]=tier
    story_dis=_b(leg.get("story_disagreement")) or _b(leg.get("story_disagrees"))
    if not story_dis and isinstance(leg.get("goal_verifier"),dict):
        agree=(leg["goal_verifier"].get("agreement") or {}).get("agree")
        if agree is False: story_dis=True
    leg["story_disagreement"]=story_dis
    # Canonical sharp binding only: bare lists / free-text source refuse.
    _ok,_reason,_norm=_sharp.validate_sharp_record(leg.get("sharp_record"),leg)
    leg["sharp_reason"]=_reason
    if _ok:
        p,valid,method=devig(_norm["target_odds"],_norm["odds_list"],leg.get("devig_method"))
        leg["sharp_source"]=_norm["source"]
        leg["sharp_captured_at"]=_norm["captured_at"]
        leg["sharp_record"]={**leg["sharp_record"],"source":_norm["source"]}
    else:
        p,valid,method=None,False,"unavailable"
        leg["sharp_source"]="Not publicly available"
        leg["sharp_captured_at"]=None
    leg["devig_prob"]=p; leg["devig_valid"]=valid; leg["devig_method"]=method
    leg["calibrated_ev"]=ev(prob,leg["bookie_odds"])
    leg["fair_odds"]=(1/prob if prob else None)
    leg["coherence_gap"]=(abs(prob-p) if prob is not None and p is not None else None)
    leg["goat_tier_preference"]=goat_tier_preference(prob,leg["bookie_odds"])
    leg["literal_tier"]=literal_tier(prob,leg["bookie_odds"])
    mot=leg.get("motivation_signal") or leg.get("motivation")
    leg["motivation_signal"]=str(mot) if mot else "Not publicly available"
    rep=None
    for k in ("historical_repetition_frequency","repetition_frequency","repetition_rate"):
        rep=_prob(leg.get(k))
        if rep is not None: break
    leg["historical_repetition_frequency"]=rep
    leg["streak_priced_in"]=bool(_b(leg.get("streak_priced_in"))
        or _b(leg.get("public_bias_streak_priced_in"))
        or _b(leg.get("priced_in_streak")))
    leg["probability_label"]="judgement, calibration proof pending"
    narr=leg.get("narrative_summary")
    if not narr:
        gv=leg.get("goal_verifier") if isinstance(leg.get("goal_verifier"),dict) else {}
        narr=leg.get("reason") or gv.get("reason") or ""
    if not narr:
        bits=[]
        if leg.get("combined_xg") is not None: bits.append("combined expected goals %s"%leg["combined_xg"])
        if leg.get("xg_source"): bits.append("expected goals source %s"%leg["xg_source"])
        if rep is not None: bits.append("historical repetition %.0f%%"%(rep*100))
        bits.append("motivation %s"%leg["motivation_signal"])
        narr="; ".join(bits)
    leg["narrative_summary"]=str(narr)
    return leg

def _global_reject(leg,now,buffer=30):
    if not leg["is_senior"] or not leg["is_main_run"] or leg["is_simulated"]: return "FIXTURE_FENCE"
    ko=_parse_dt(leg.get("kickoff_iso") or leg.get("kickoff_wat") or leg.get("kickoff"))
    if ko is None or ko < now+timedelta(minutes=buffer): return "KICKOFF_BUFFER"
    m=re.sub(r"[^a-z0-9.]+"," ",(leg["market"]+" "+str(leg.get("outcome") or "")+" "+leg["family"]).lower()).strip()
    if any(b in m for b in BANNED): return "BANNED_MARKET"
    oc=re.sub(r"[^a-z0-9.]+"," ",(str(leg.get("outcome") or "")+" "+leg["family"]).lower()).strip()
    if " under " in " "+oc+" " or oc.startswith("under"): return "BANNED_UNDER"
    if not leg.get("_thin_stamp_present"): return "THIN_STAMP_MISSING"
    if leg["thin_data"]: return "THIN_DATA"
    if leg["audit_status"]=="NOT_SUPPORTED": return "NOT_SUPPORTED"
    if leg["audit_status"] in ("UNVERIFIABLE",""): return "AUDIT_UNVERIFIABLE"
    if leg.get("sharp_source") in (None,"","Not publicly available"): return leg.get("sharp_reason") or "SHARP_SOURCE_MISSING"
    if not leg["devig_valid"]: return "DEVIG_INVALID"
    if leg["calibrated_ev"] is None or leg["calibrated_ev"]<=0: return "NEGATIVE_EV"
    if leg["coherence_gap"] is None or leg["coherence_gap"]>.12: return "COHERENCE_QUARANTINE"
    if leg.get("streak_priced_in"): return "STREAK_PRICED_IN"
    return None

def _cat_reject(leg,spec,usage):
    key,_,typ,_,_,_,lo,hi,_,_,min_ev,min_prob,x=spec
    if typ=="accumulator" and usage.get(leg["event_id"],0)>=2: return "OVERLAP_CAP_2"
    if leg["bookie_odds"] is None or not (lo<=leg["bookie_odds"]<=hi): return "LEG_ODDS_BAND"
    if leg["calibrated_ev"] is None or leg["calibrated_ev"]<min_ev: return "MIN_EV"
    if leg["model_prob"] is None or leg["model_prob"]<min_prob: return "MIN_PROB"
    if "tier" in x and leg["data_tier"]>x["tier"]: return "DATA_TIER"
    if x.get("signed") and not leg["is_signed_arbiter"]: return "SIGNED_ARBITER_REQUIRED"
    if x.get("literal_tier") and not leg.get("literal_tier"):
        return "LITERAL_TIER_A_B_REQUIRED"
    fams=x.get("families")
    if fams:
        text=" ".join((leg["family"],leg["market"].lower(),str(leg.get("outcome") or "").lower()))
        if not any(f in text for f in fams): return "FAMILY_NOT_ALLOWED"
    if key=="3_odds":
        text=" ".join((leg["family"],leg["market"].lower(),str(leg.get("outcome") or "").lower()))
        if "over 1.5" in text:
            if (_f(leg.get("league_over15_rate")) or 0)<.70: return "LEAGUE_OVER15_BASE_RATE"
    if "min_xg" in x and (_f(leg.get("combined_xg")) or 0)<x["min_xg"]: return "COMBINED_XG"
    if "xg_sample" in x:
        if (_f(leg.get("xg_sample_matches")) or 0)<x["xg_sample"]: return "XG_SAMPLE"
        if str(leg.get("xg_source") or "").strip().lower() not in TRUSTED_XG: return "XG_SOURCE"
    if x.get("exact"):
        op,gp=_prob(leg.get("oracle_prob")),_prob(leg.get("goat_prob"))
        if not _b(leg.get("engine_exact_match")) or op is None or gp is None or abs(op-gp)>x["gap"]:
            return "EXACT_AGREEMENT"
        leg["weaker_engine_prob"]=min(op,gp)
    if x.get("supported") and leg["audit_status"]!="SUPPORTED": return "AUDIT_SUPPORTED_REQUIRED"
    if x.get("no_disagree") and leg.get("story_disagreement"): return "STORY_DISAGREEMENT"
    return None

def _rank(legs,spec):
    fields=spec[-1]["rank"]
    def val(l,f):
        if f=="ev": return _f(l.get("calibrated_ev")) or 0.0
        if f=="prob": return _f(l.get("model_prob")) or 0.0
        if f=="xg": return _f(l.get("combined_xg")) or 0.0
        if f=="weaker":
            w=_f(l.get("weaker_engine_prob"))
            if w is None:
                op,gp=_prob(l.get("oracle_prob")),_prob(l.get("goat_prob"))
                w=min(op,gp) if op is not None and gp is not None else 0.0
            return w
        return 0.0
    def pref(l): return _f(l.get("goat_tier_preference")) or 0.0
    def ko(l):
        return (_parse_dt(l.get("kickoff_iso") or l.get("kickoff_wat") or l.get("kickoff"))
                or datetime.max.replace(tzinfo=timezone.utc))
    return sorted(legs,key=lambda l:tuple(-val(l,f) for f in fields)+
        (-pref(l),ko(l),l["event_id"],l["market"],str(l.get("outcome") or "")))

def _metrics(legs):
    joint=1.0; comb=1.0
    for l in legs: joint*=_f(l["model_prob"]) if _f(l["model_prob"]) is not None else 0.0
    for l in legs: comb*=_f(l["bookie_odds"]) if _f(l["bookie_odds"]) is not None else 0.0
    return joint,comb,(joint*comb-1 if legs else None)

def _basket_fields(key,legs,state="bookable"):
    """Basket subentries for Featured row, empty list for others.

    Purpose: emit identity at compile. Input row key and legs.
    Output subentries, discarded and dropped fields. Cap refusal
    propagates from basket_contract naming the row.
    """
    if key!="singles_basket":
        return {"subentries":[],"discarded_legs":[],"discarded_count":0,
                "dropped_legs":[],"dropped_count":0}
    return {"subentries":_basket.subentries(
                _basket.FEATURED_BASKET_ROW,legs,_basket.FEATURED_CAP,state),
            "discarded_legs":[],"discarded_count":0,
            "dropped_legs":[],"dropped_count":0}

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
        fam_cap=max(1,math.floor(target*x.get("family",1)))
        best=None
        for combo in itertools.combinations(cand[:20],3):
            if len({l["event_id"] for l in combo})<3: continue
            if len({l.get("league") for l in combo})<3: continue
            fcounts={}
            for l in combo: fcounts[l["family"]]=fcounts.get(l["family"],0)+1
            if any(n>fam_cap for n in fcounts.values()): continue
            j,c,_=_metrics(combo)
            if clo<=c<=chi and j>=x["joint"]:
                pscore=sum((_f(l.get("goat_tier_preference")) or 0.0) for l in combo)
                if best is None or (round(j,12),round(pscore,12))>(best[0],best[1]):
                    best=(round(j,12),round(pscore,12),list(combo))
        selected=best[2] if best else []
    else:
        seen=set(); leagues={}; families={}
        fam_cap=max(1,math.floor(target*x.get("family",1)))
        for leg in cand:
            if len(selected)>=mx: break
            if leg["event_id"] in seen:
                rejected.append({"event_id":leg["event_id"],"fixture":leg["fixture"],"market":leg["market"],"category":key,"rejection_code":"DUPLICATE_EVENT","detail":"DUPLICATE_EVENT"})
                continue
            if leagues.get(leg.get("league"),0)>=x.get("league",99):
                rejected.append({"event_id":leg["event_id"],"fixture":leg["fixture"],"market":leg["market"],"category":key,"rejection_code":"LEAGUE_CAP","detail":x.get("league",99)})
                continue
            if families.get(leg["family"],0)>=fam_cap:
                rejected.append({"event_id":leg["event_id"],"fixture":leg["fixture"],"market":leg["market"],"category":key,"rejection_code":"FAMILY_CAP","detail":fam_cap})
                continue
            trial=selected+[leg]; _,comb,_=_metrics(trial)
            if chi is not None and comb>chi and typ in ("accumulator","external_dispatch","single"):
                rejected.append({"event_id":leg["event_id"],"fixture":leg["fixture"],"market":leg["market"],"category":key,"rejection_code":"COMBINED_ODDS_CEILING","detail":chi})
                continue
            selected=trial; seen.add(leg["event_id"])
            leagues[leg.get("league")]=leagues.get(leg.get("league"),0)+1
            families[leg["family"]]=families.get(leg["family"],0)+1
    joint,comb,sev=_metrics(selected)
    reason=None
    if len(selected)<mn: reason="below minimum legs %d/%d, never padded"%(len(selected),mn)
    elif clo is not None and comb<clo: reason="combined odds below minimum"
    elif chi is not None and comb>chi: reason="combined odds above maximum"
    elif x.get("joint") and joint<x["joint"]: reason="joint probability below floor"
    if reason:
        fields=_basket_fields(key,[],"lawful_empty")
        if key=="singles_basket":
            fields["discarded_legs"]=[{"leg_identity":list(_basket.leg_identity(l)),
                "fixture":l.get("fixture"),"reason":reason} for l in selected]
            fields["discarded_count"]=len(selected)
        return {"key":key,"name":name,"type":typ,"status":"EMPTY","legs":[],"legs_count":0,
          "target_legs":target,"combined_odds":0,"joint_hit_prob":0,"slip_ev":None,
          "shortfall_reason":reason,"booking_code":None,"booking_codes":[],
          "sportybet_link":None,"booking_eligible":False,**fields}
    status="BOOKED" if len(selected)>=target else "SHORT_SHIPPED"
    if typ=="accumulator":
        for l in selected: usage[l["event_id"]]=usage.get(l["event_id"],0)+1
    return {"key":key,"name":name,"type":typ,"status":status,"legs":selected,
      "legs_count":len(selected),"target_legs":target,"combined_odds":comb,
      "joint_hit_prob":joint,"slip_ev":sev,
      "shortfall_reason":None if status=="BOOKED" else "pool exhausted at %d lawful legs, never padded"%len(selected),
      "booking_code":None,"booking_codes":[],"sportybet_link":None,
      "booking_eligible":True,**_basket_fields(key,selected),
      "guidance":{"singles_stake_pct":[1,2],"accumulator_stake_pct":[.25,.5],
                  "bonus_adjusted_ev":"verified bonus terms required, otherwise Not publicly available"}}

def build_featured12(raw_legs,now=None):
    """Build featured12 only; caller keeps adopted51 unchanged."""
    now=_parse_dt(now) or datetime.now(timezone.utc)
    legs=[normalize(x) for x in (raw_legs or [])]
    rejected=[]; pool=[]
    for leg in legs:
        r=_global_reject(leg,now,10)
        if r:
            rejected.append({"event_id":leg["event_id"],"fixture":leg["fixture"],"market":leg["market"],"category":"global","rejection_code":r,"detail":r})
        else: pool.append(leg)
    usage={}; slips=[]
    for spec in CATS:
        key=spec[0]; buf=spec[-1].get("buffer",30); cat_pool=[]
        for l in pool:
            r=_global_reject(l,now,buf)
            if r:
                rejected.append({"event_id":l["event_id"],"fixture":l["fixture"],"market":l["market"],"category":key,"rejection_code":r,"detail":r})
            else: cat_pool.append(l)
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
    """Featured drift rebind with named dropped legs.

    Purpose: drop only kickoff inside buffer, suspended, missing
    live odds, sharp failure or non-positive value, naming each
    dropped leg and cause. Stale code and link clear on every
    transition. Live lookup accepts full identity key or event id
    for caller compatibility, identity key wins.
    """
    now=_parse_dt(now) or datetime.now(timezone.utc); spec=SPEC.get((slip or {}).get("key"))
    base={**(slip or {}),"booking_code":None,"booking_codes":[],
          "sportybet_link":None}
    if spec is None:
        dropped=[{"leg_identity":list(_basket.leg_identity(l)),
                  "fixture":l.get("fixture"),"reason":"unknown_featured_category"}
                 for l in (slip or {}).get("legs",[])]
        return {**base,"status":"EMPTY","legs":[],"legs_count":0,"combined_odds":0,
                "joint_hit_prob":0,"slip_ev":None,"booking_eligible":False,
                "shortfall_reason":"unknown featured category",
                "subentries":[],"dropped_legs":dropped,
                "dropped_count":len(dropped)}
    kept=[]; dropped=[]
    for leg_pos,leg in enumerate(slip.get("legs",[]),1):
        idx=leg.get("subentry_index")
        if idx is None: idx=leg.get("subentryIndex")
        if idx is None: idx=leg_pos
        leg={**leg,"subentry_index":idx}
        ident=_basket.leg_identity(leg)
        info=(live or {}).get(ident) or (live or {}).get(str(ident)) or (live or {}).get(leg.get("event_id")) or {}
        if not isinstance(info,dict): info={}
        ko=_parse_dt(leg.get("kickoff_iso") or leg.get("kickoff_wat") or leg.get("kickoff"))
        cause=None
        if ko is None or ko<now+timedelta(minutes=10): cause="kickoff_missing_or_inside_buffer"
        elif info.get("suspended"): cause="suspended"
        odds=_f(info.get("odds"))
        if cause is None and (odds is None or odds<=1): cause="live_odds_missing"
        if cause is None:
            _ok,_reason=_sharp.revalidate_for_booking(leg.get("sharp_record"),leg)
            if not _ok: cause="sharp_revalidation_failed:%s"%_reason
        p=_f(leg.get("model_prob"))
        if cause is None and (p is None or ev(p,odds)<=0): cause="model_probability_missing_or_ev_not_positive"
        if cause:
            dropped.append({"leg_identity":list(ident),
                            "subentry_index":leg["subentry_index"],
                            "fixture":leg.get("fixture"),"reason":cause})
            continue
        x=deepcopy(leg); x["bookie_odds"]=odds; x["calibrated_ev"]=ev(p,odds); kept.append(x)
    joint,comb,sev=_metrics(kept); x=spec[-1]; reason=None
    if len(kept)<spec[3]: reason="live rebind below minimum legs %d/%d"%(len(kept),spec[3])
    elif spec[8] is not None and comb<spec[8]: reason="live rebind combined odds below minimum"
    elif spec[9] is not None and comb>spec[9]: reason="live rebind combined odds above maximum"
    elif x.get("joint") and joint<x["joint"]: reason="live rebind joint probability below floor"
    fields=_basket_fields(spec[0],kept if not reason else [],
                          "bookable" if not reason else "lawful_empty")
    fields["dropped_legs"]=dropped; fields["dropped_count"]=len(dropped)
    if reason:
        if spec[0]=="singles_basket":
            fields["discarded_legs"]=[{"leg_identity":list(_basket.leg_identity(l)),
                "fixture":l.get("fixture"),"reason":reason} for l in kept]
            fields["discarded_count"]=len(kept)
        return {**base,"status":"EMPTY","legs":[],"legs_count":0,"combined_odds":0,
                "joint_hit_prob":0,"slip_ev":None,"booking_eligible":False,
                "shortfall_reason":reason,**fields}
    status="BOOKED" if len(kept)>=spec[4] else "SHORT_SHIPPED"
    return {**base,"legs":kept,"legs_count":len(kept),"combined_odds":comb,
            "joint_hit_prob":joint,"slip_ev":sev,"booking_eligible":True,
            "status":status,
            "shortfall_reason":None if status=="BOOKED" else "live rebind left %d lawful legs below target %d"%(len(kept),spec[4]),
            **fields}

def _esc(v):
    return html.escape("" if v is None else str(v))

def render_featured12_html(board):
    """Featured-first presentation, all dynamic text escaped.

    Basket subentry codes render only under canonical identity,
    parent agreement, duplicate and leg identity gates. A gated
    basket never falls back to a parent code.
    """
    slips=(board or {}).get("slips") or []
    out=['<section class="featured12"><h2>Featured 12</h2>']; seen=set()
    for slip in slips:
        if not isinstance(slip,dict): continue
        legs=[l for l in slip.get("legs") if isinstance(l,dict)] if isinstance(slip.get("legs"),list) else []
        title=str(slip.get("name") or slip.get("displayName") or slip.get("display_name") or "")
        if slip.get("status")=="SHORT_SHIPPED":
            target=slip.get("target_legs")
            target=target if isinstance(target,int) and not isinstance(target,bool) and 0<=target<=50 else len(legs)
            title += " (%d/%d legs shipped)"%(len(legs),target)
        out.append('<article class="featured-slip"><h3>%s</h3>'%_esc(title))
        out.append('<p>Status %s | legs %d | combined %s | joint %s | slip EV %s</p>'%(
          _esc(slip.get("status")),len(legs),
          _esc(slip.get("combined_odds")),_esc(slip.get("joint_hit_prob")),_esc(slip.get("slip_ev"))))
        if slip.get("shortfall_reason"): out.append('<p>%s</p>'%_esc(slip["shortfall_reason"]))
        had_subs=slip.get("subentries") is not None
        subentries=slip.get("subentries") if isinstance(slip.get("subentries"),list) else []
        if slip.get("status") not in ("BOOKED","SHORT_SHIPPED"): subentries=[]
        if subentries:
            nums=set()
            for f in ("category","key","slip_key","slipKey","row_id","rowId","name","display_name","displayName","id","slip_id","slipId","subentry_id","subentryId"):
                v=slip.get(f)
                if isinstance(v,str):
                    norm=re.sub(r"[^a-z0-9]+","_",v.strip().lower()).strip("_")
                    m=re.fullmatch(r"(?:featured12_?)?singles_?basket_?(\d+)",norm) or re.fullmatch(r"(?:featured12_)?singles_basket_(?:separate_codes_|no_)?(\d+)(?:_of_\d+)?",norm) or re.fullmatch(r"featured12_singles_basket_(\d+)",norm)
                    if m: nums.add(int(m.group(1)))
            pa=slip.get("subentry_index"); pb=slip.get("subentryIndex")
            bad=pa is not None and pb is not None and pa!=pb
            pidx=pa if pa is not None else pb
            if pidx is not None:
                if isinstance(pidx,int) and not isinstance(pidx,bool): nums.add(pidx)
                else: bad=True
            ids=[]; idxs=[]; codes=[]; legids=[]
            parent_legids=set()
            for leg in legs:
                if isinstance(leg,dict):
                    try: parent_legids.add(tuple(str(y).strip().lower() for y in _basket.leg_identity(leg)))
                    except Exception: pass
            for x in subentries:
                if not isinstance(x,dict): bad=True; continue
                if x.get("subentry_id") is not None and x.get("subentryId") is not None and x.get("subentry_id")!=x.get("subentryId"): bad=True
                if x.get("subentry_index") is not None and x.get("subentryIndex") is not None and x.get("subentry_index")!=x.get("subentryIndex"): bad=True
                ids.append(x.get("subentry_id") or x.get("subentryId"))
                idxs.append(x.get("subentry_index") if x.get("subentry_index") is not None else x.get("subentryIndex"))
                if x.get("code") is not None:
                    if not isinstance(x.get("code"),str) or not re.fullmatch(r"[A-Z0-9]{6}",x["code"]): bad=True
                    else: codes.append(x["code"])
                xlegs=x.get("legs") if isinstance(x.get("legs"),list) else []
                lid=None
                if len(xlegs)==1 and isinstance(xlegs[0],dict):
                    try: lid=tuple(str(y).strip().lower() for y in _basket.leg_identity(xlegs[0]))
                    except Exception: lid=None
                if x.get("code") and (not lid or len(lid)!=4 or not lid[0] or not lid[1] or not lid[3] or (lid not in parent_legids)): bad=True
                supplied=x.get("leg_identity")
                if supplied is not None:
                    if not isinstance(supplied,(list,tuple)) or _basket.canonical_identity_tuple(supplied)!=lid: bad=True
                for f in ("name","display_name","displayName"):
                    v=x.get(f)
                    if isinstance(v,str):
                        norm=re.sub(r"[^a-z0-9]+","_",v.strip().lower()).strip("_")
                        m=re.fullmatch(r"(?:featured12_?)?singles_?basket_?(\d+)",norm)
                        if m and int(m.group(1))!=(x.get("subentry_index") if x.get("subentry_index") is not None else x.get("subentryIndex")): bad=True
                if x.get("state")=="alias":
                    t=x.get("alias_target") or x.get("aliasTarget") or x.get("alias_of") or x.get("aliasOf")
                    if not isinstance(t,str) or not re.fullmatch(r"(singles_basket:(0[1-9]|10)|featured12_singles_basket:0[1-8])",t): bad=True
                legids.append(lid)
            bad=bad or len(ids)!=len(subentries) or len(set(map(repr,ids)))!=len(ids) or len(set(map(repr,idxs)))!=len(idxs) or len(set(codes))!=len(codes) or len(set([l for l in legids if l]))!=len([l for l in legids if l]) or any(v in seen for v in ids+codes+[l for l in legids if l]) or any(not isinstance(i,int) or isinstance(i,bool) or i<1 or i>8 or sid!="featured12_singles_basket:%02d"%i for sid,i in zip(ids,idxs)) or (nums and (len(nums)!=1 or len(subentries)!=1 or idxs[0] not in nums))
            if bad: subentries=[]
            else: seen.update(ids+codes+[l for l in legids if l])
        if subentries:
            for sub in subentries:
                sid=sub.get("subentry_id") or sub.get("subentryId")
                if sub.get("state") in ("bookable","alias") and isinstance(sub.get("code"),str) and re.fullmatch(r"[A-Z0-9]{6}",sub["code"]):
                    out.append('<p>%s Code %s</p>'%(_esc(sid),_esc(sub["code"])))
                    link="https://www.sportybet.com/ng/?shareCode="+sub["code"]
                    out.append('<p><a href="%s" rel="noopener noreferrer">SportyBet slip</a></p>'%html.escape(link,quote=True))
                elif sub.get("reason"):
                    out.append('<p>%s %s</p>'%(_esc(sid),_esc(sub["reason"])))
        elif not had_subs and slip.get("status") in ("BOOKED","SHORT_SHIPPED") and not any("singlesbasket" in re.sub(r"[^a-z0-9]","",str(slip.get(f) or "").lower()) for f in ("category","key","slip_key","slipKey","row_id","rowId","name","display_name","displayName","id","slip_id","slipId","subentry_id","subentryId")):
            code=slip.get("booking_code"); alt=slip.get("bookingCode")
            actual=[l for l in legs if any(isinstance(l.get(f),str) and l.get(f).strip() for f in ("fixture","event_id","eventId","market","market_name","outcome","selection"))]
            if 1<=len(actual)<=50 and len(actual)==len(legs) and isinstance(code,str) and re.fullmatch(r"[A-Z0-9]{6}",code) and (alt is None or alt==code) and code not in seen:
                seen.add(code)
                out.append('<p>Code %s</p>'%_esc(code))
                link="https://www.sportybet.com/ng/?shareCode="+code
                out.append('<p><a href="%s" rel="noopener noreferrer">SportyBet slip</a></p>'%html.escape(link,quote=True))
        out.append('<table><thead><tr><th>Fixture</th><th>Market</th><th>Odds</th><th>Devig</th><th>Model</th><th>EV</th><th>Sharp source</th><th>Sharp captured</th></tr></thead><tbody>')
        for leg in legs:
            if not isinstance(leg,dict): continue
            out.append('<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>'%(
              _esc(leg.get("fixture")),_esc(leg.get("market")),
              _esc(leg.get("bookie_odds")),_esc(leg.get("devig_prob")),
              _esc(leg.get("model_prob")),_esc(leg.get("calibrated_ev")),_esc(leg.get("sharp_source")),_esc(leg.get("sharp_captured_at"))))
        out.append('</tbody></table></article>')
    rejected=(board or {}).get("rejected_audit_log") or []
    out.append('<p>Rejected audit log: %d entries</p></section>'%len(rejected))
    return "".join(out)

def book_featured12(board,live_lookup,mint_code,now=None,link_builder=None,reload_code=None):
    """Book eligible featured slips via injected seams.

    Purpose: one code and link per basket subentry, alias identical
    sets to earliest claim with zero extra mint, partial mint as
    named exception, stale pair cleared. Code and link expose only
    after exact reload when reload seam is supplied. Inputs board,
    live lookup, mint seam. Output copied board with subentries.
    """
    if reload_code is None:
        raise ValueError("featured reload seam required: zero codes minted")
    result=deepcopy(board or {}); minted={}; codes=[]
    if sum(len(s.get("legs") or []) for s in result.get("slips") or []
           if s.get("key")=="singles_basket" and s.get("booking_eligible"))>_basket.FEATURED_CAP:
        raise ValueError("featured basket cap 8 exceeded: aggregate subentries")
    for slip in result.get("slips") or []:
        slip["sportybet_link"]=None
        if not slip.get("booking_eligible") or slip.get("status") not in ("BOOKED","SHORT_SHIPPED"):
            slip["booking_code"]=None; slip["booking_codes"]=[]
            if slip.get("key")=="singles_basket": slip["subentries"]=[]
            continue
        rebound=rebind_featured(slip,{_basket.leg_identity(l):(live_lookup(l) or {}) for l in slip.get("legs") or []},now=now)
        slip.update(rebound); slip["sportybet_link"]=None
        if not slip.get("booking_eligible") or slip.get("status") not in ("BOOKED","SHORT_SHIPPED"):
            slip["booking_code"]=None; slip["booking_codes"]=[]
            if slip.get("key")=="singles_basket": slip["subentries"]=[]
            continue
        is_basket=slip["key"]=="singles_basket"
        chunks=[[l] for l in slip["legs"]] if is_basket else [slip["legs"]]
        slip_codes=[]; subentries=[]
        for pos,chunk in enumerate(chunks,1):
            index=chunk[0].get("subentry_index") or pos
            identity=tuple(sorted(_basket.leg_identity(l) for l in chunk))
            prior=minted.get(identity); code=None; state="bookable"; alias_target=None; reason=None; failed_code=None
            if prior:
                code,alias_target=prior; state="alias"
            else:
                code=mint_code(deepcopy(chunk))
                if not isinstance(code,str) or not re.fullmatch(r"[A-Z0-9]{6}",code):
                    code=None
                if code:
                    if reload_code is not None:
                        try:
                            reloaded=[_basket.canonical_identity_tuple(x) for x in reload_code(code)]
                        except Exception:
                            reloaded=[]
                        if sorted(reloaded)!=sorted(identity):
                            state="named_exception"; reason="exact_reload_mismatch"; failed_code=code; code=None
                    if code and any(c==code for c,_t in minted.values()):
                        state="named_exception"; reason="duplicate_minted_code"; failed_code=code; code=None
                    if code:
                        target=("%s:%02d"%(_basket.FEATURED_BASKET_ROW,index)
                                if is_basket else slip["key"])
                        minted[identity]=(code,target); codes.append(code)
                else:
                    state="named_exception"; reason="mint_returned_no_valid_code"
            slip_codes.append(code)
            link=None
            if code and link_builder:
                try: link=link_builder(code)
                except Exception: link=None
            if is_basket:
                subentries.append({"row_id":_basket.FEATURED_BASKET_ROW,
                    "subentry_id":"%s:%02d"%(_basket.FEATURED_BASKET_ROW,index),
                    "subentry_index":index,"state":state,"legs":deepcopy(chunk),
                    "leg_identity":list(identity[0]),"code":code,
                    "sportybet_link":link,"alias_target":alias_target,
                    "failed_code":failed_code,"reason":reason})
            elif code:
                slip["sportybet_link"]=link
            elif not is_basket:
                slip["status"]="EMPTY"; slip["booking_eligible"]=False
                slip["shortfall_reason"]="mint_returned_no_valid_code"
        slip["booking_codes"]=slip_codes
        slip["booking_code"]=None if is_basket else next((c for c in slip_codes if c),None)
        if is_basket: slip["subentries"]=subentries
    result["booking_codes"]=codes
    result["presentation_html"]=render_featured12_html(result)
    return result
