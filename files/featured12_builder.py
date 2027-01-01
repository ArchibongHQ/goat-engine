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
import unicodedata
from copy import deepcopy
from functools import lru_cache
from datetime import datetime, timedelta, timezone
try:
 import sharp_record as _sharp
except Exception:  # package-style import fallback
 from files import sharp_record as _sharp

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
 # Slot 12 Signed Final 4: coordinator decision under Peter delegation
 # 1 Jan 2027, reversible by Peter in exact words. Feeling Lucky is
 # WhatsApp only and never a board row. The slot12_pending_category
 # placeholder from PR1305 is retired by this lawful twelfth row.
 ("signed_final_4","Signed Final 4","accumulator",3,4,4,1.45,1.85,3.00,11.50,.03,.60,dict(tier=1,signed=True,league=1,family=.25,rank=("prob","ev"))),
]
# One registry table, derived identity, no second opinion, following
# Oracle market_registry: CATS is the single table, SPEC and REGISTRY
# are derived from it once, and IDENTITY views are derived from
# REGISTRY. There is no parallel SLOT table or row_identity system.
SPEC={c[0]:c for c in CATS}
REGISTRY=tuple({"row_id":"featured12_"+c[0],"section":"featured12",
  "slot":i+1,"source_key":c[0],"name":c[1]} for i,c in enumerate(CATS))
IDENTITY={r["source_key"]:r for r in REGISTRY}
IDENTITY_BY_ROW={r["row_id"]:r for r in REGISTRY}
COLLIDING_KEYS=frozenset({"single_pick","singles_basket","steady_5",
  "goal_rush","lottery_ticket"})
# Actual code and link field names from PR1305. A claim in one of
# these fields is judged structurally; free text elsewhere is not.
CODE_LINK_FIELDS=("booking_code","booking_codes","bookingCode",
 "bookingCodes","code","loadUrl","load_url","loadURL","url","link",
 "href","booking_link","sportybet_link","sportyBetLink","shareCode","share_code",
 "share_url","booking_url","sportybetLink")

_CONFUSABLES=str.maketrans({
 "\u0410":"A","\u0412":"B","\u0415":"E","\u041a":"K","\u041c":"M",
 "\u041d":"H","\u041e":"O","\u0420":"P","\u0421":"C","\u0422":"T",
 "\u0425":"X","\u0406":"I","\u0408":"J","\u0405":"S","\u04ba":"H",
 "\u0430":"a","\u0432":"b","\u0435":"e","\u043a":"k","\u043c":"m",
 "\u043d":"h","\u043e":"o","\u0440":"p","\u0441":"c","\u0442":"t",
 "\u0445":"x","\u0443":"y","\u0456":"i","\u0457":"i","\u0458":"j",
 "\u0455":"s","\u04bb":"h","\u0391":"A","\u0392":"B","\u0395":"E",
 "\u0397":"H","\u0399":"I","\u039a":"K","\u039c":"M","\u039d":"N",
 "\u039f":"O","\u03a1":"P","\u03a4":"T","\u03a7":"X","\u0396":"Z",
 "\u03b1":"a","\u03b5":"e","\u03b9":"i","\u03ba":"k","\u03bd":"v",
 "\u03bf":"o","\u03c1":"p","\u03c4":"t","\u03c5":"u","\u03c7":"x",
 "\u03c9":"w","ø":"o","Ø":"O","æ":"ae","Æ":"Ae","å":"a","Å":"A",
 "đ":"d","Đ":"D","ł":"l","Ł":"L","þ":"th","Þ":"Th","ð":"d","Ð":"D",
 "ß":"ss","œ":"oe","Œ":"Oe","ı":"i","İ":"I"})
_SMALL_CAPS=str.maketrans({
 "\u1d00":"A","\u0299":"B","\u1d04":"C","\u1d05":"D","\u1d07":"E",
 "\ua730":"F","\u0262":"G","\u029c":"H","\u026a":"I","\u1d0a":"J",
 "\u1d0b":"K","\u029f":"L","\u1d0d":"M","\u0274":"N","\u1d0f":"O",
 "\u1d18":"P","\ua7af":"Q","\u0280":"R","\ua731":"S","\u1d1b":"T",
 "\u1d1c":"U","\u1d20":"V","\u1d21":"W","\u028f":"Y","\u1d22":"Z"})
def _fold_confusables(v):
    """Fold lookalikes and accents to Latin, case preserved."""
    t="".join(str(unicodedata.digit(c)) if c.isdigit()
              and ord(c)>127 else c for c in v)
    t="".join(chr(65+ord(c)-0x1F1E6)
              if 0x1F1E6<=ord(c)<=0x1F1FF else c for c in t)
    t=t.translate(_SMALL_CAPS)
    t=unicodedata.normalize("NFKC",t)
    t="".join(c for c in unicodedata.normalize("NFD",t)
              if not unicodedata.combining(c))
    # Invisible joiners and soft hyphens inside a code token do
    # not break the claim: fold them out before judging, as the
    # served and admin surfaces already do.
    t="".join(c for c in t
              if unicodedata.category(c)!="Cf"
              and c not in "\u00ad\u115f\u1160\u17b4\u17b5"
              "\u3164\uffa0"
              and not 0xfe00<=ord(c)<=0xfe0f
              and not 0xe0100<=ord(c)<=0xe01ef)
    return t.translate(_CONFUSABLES)
def _canon_identity(v):
    """Fold an identity spelling to snake_case, namespace stripped."""
    if not isinstance(v,str): return ""
    t=_fold_confusables(v.strip())
    t="".join(c for c in t if c not in "\u200b\u200c\u200d\u2060\ufeff\u180e\u00ad")
    t="".join(c for c in unicodedata.normalize("NFD",t) if not unicodedata.combining(c))
    t=re.sub(r"(?<=[a-z0-9])(?=[A-Z])","_",t)
    t=re.sub(r"[^a-zA-Z0-9]+","_",t).strip("_").lower()
    t=t.replace("feelinglucky","feeling_lucky").replace("slot12","slot_12").replace("whats_app","whatsapp")
    if t.startswith("featured12_"): t=t[len("featured12_"):]
    return t
def _is_feeling_lucky(value):
    """True only for a real Feeling Lucky identity claim.

    A string is judged as an identity value. A slip dict is judged
    on identity fields only, folded through confusables and canon
    spelling, so honest free text in league, fixture, market,
    reason, generation, channel or label never claims the product
    and survives. Feeling Lucky is WhatsApp only, never a board
    row, and refuses mint, link and render on the board path.
    """
    if isinstance(value,dict):
        for field in ("key","category","source_key","sourceKey",
                      "row_id","rowId","id","slug","name","type",
                      "status"):
            canon=_canon_identity(value.get(field))
            if "feeling_lucky" in canon: return True
            if field in ("type","status") and canon in (
                    "whatsapp","external_dispatch"):
                return True
        return False
    if not isinstance(value,str): return False
    return "feeling_lucky" in _canon_identity(value)

def resolve_identity(value,section=None):
    """Resolve a Featured identity or refuse by name.

    Returns (identity, None) or (None, refusal_code). A bare slug
    that also names an adopted row is refused without its section,
    never guessed into either section. Bare double_pick refuses as
    retired; core Double Pick is steady_2 and untouched. Feeling
    Lucky and the retired slot12 placeholder refuse in every form.
    """
    text=str(value or "").strip()
    if _is_feeling_lucky(text): return None,"FEELING_LUCKY_BOARD_REFUSED"
    if text in IDENTITY_BY_ROW:
        if section not in (None,"featured12"):
            return None,"ROW_IDENTITY_MISMATCH_REFUSED"
        return dict(IDENTITY_BY_ROW[text]),None
    if text=="double_pick" and section!="featured12":
        return None,"RETIRED_CATEGORY_REFUSED"
    if text in COLLIDING_KEYS and section!="featured12":
        return None,"BARE_COLLIDING_SLUG_REFUSED"
    if text in IDENTITY:
        if section not in (None,"featured12"):
            return None,"ROW_IDENTITY_MISMATCH_REFUSED"
        return dict(IDENTITY[text]),None
    return None,"UNKNOWN_FEATURED_ROW_REFUSED"

def _booking_codes_refuse(slip,row_code):
    """Basket and row code list agreement, judged structurally.

    Snake and camel lists must agree, every code must be shape
    valid, a basket never carries more codes than legs, and a
    non-basket list never carries a code other than the row code.
    Leg text spelling is not judged here; the reload record binds
    leg identity at render.
    """
    snake=slip.get("booking_codes"); camel=slip.get("bookingCodes")
    if snake is not None and camel is not None and snake!=camel:
        return True
    codes=snake if snake is not None else camel
    if codes is None: return False
    if not isinstance(codes,(list,tuple)) or len(codes)>50:
        return True
    if any(not isinstance(c,str)
           or not re.fullmatch(r"[A-Z0-9]{6}",c) for c in codes):
        return True
    if slip.get("key")=="singles_basket" or \
            slip.get("source_key")=="singles_basket":
        legs=slip.get("legs")
        if len(codes)>(len(legs) if isinstance(legs,list) else 0):
            return True
        return bool(row_code and codes and row_code not in codes)
    return any(c!=row_code for c in codes)

def _identity_conflict(slip,identity=None):
    """Registry validator fold of the PR1305 structural checks.

    Every identity field present must name the same registry row,
    type and status must be lawful for that row, and every actual
    code field present must agree with the one row code. Link
    fields are never trusted: construction rebuilds the canonical
    link from the row code and drops any other link, so a forged
    link cannot ride and cannot refuse an honest row either.
    Unknown and free-text fields are ignored here and dropped or
    escaped by construction at render.
    """
    if not isinstance(slip,dict): return True
    if identity is None:
        key=slip.get("key")
        identity=IDENTITY.get(key) if isinstance(key,str) else None
        if identity is None: return True
    key=identity["source_key"]
    for field in ("key","category","source_key","sourceKey","id","slug"):
        value=slip.get(field)
        if value is not None and value!=key: return True
    for field in ("row_id","rowId"):
        value=slip.get(field)
        if value is not None and value!=identity["row_id"]: return True
    if slip.get("name") is not None and slip.get("name")!=identity["name"]:
        return True
    if slip.get("section") is not None and slip.get("section")!="featured12":
        return True
    slot=slip.get("slot")
    if slot is not None and (isinstance(slot,bool)
            or not isinstance(slot,int) or slot!=identity["slot"]):
        return True
    typ=slip.get("type")
    if typ is not None and typ!="" and typ!=SPEC[key][2]: return True
    status=slip.get("status")
    if status is not None and status not in (
            "BOOKED","SHORT_SHIPPED","EMPTY","UNAVAILABLE",
            "NAMED_EXCEPTION"): return True
    codes=set()
    for field in ("booking_code","bookingCode","code","shareCode",
                  "share_code"):
        value=slip.get(field)
        if value is None or value=="": continue
        if not isinstance(value,str) or not re.fullmatch(
                r"[A-Z0-9]{6}",value):
            return True
        codes.add(value)
    if len(codes)>1: return True
    row_code=next(iter(codes),None)
    return _booking_codes_refuse(slip,row_code)

def _placeholder_claim(slip):
    """True for a retired slot12 placeholder identity claim only.

    Slot 12 itself is lawful Signed Final 4. A claim naming the
    placeholder, or claiming slot 12 with no lawful registry
    identity, is not. Free text mentioning slot 12 does not claim.
    """
    if not isinstance(slip,dict): return False
    fields=("key","category","source_key","sourceKey","row_id",
            "rowId","id","slug","name")
    if any(_canon_identity(slip.get(f)) in (
            "slot_12_pending_category","featured_slot_12")
            for f in fields):
        return True
    lawful={r["source_key"] for r in REGISTRY} | \
        {r["row_id"] for r in REGISTRY}
    if any(slip.get(f) in lawful for f in fields): return False
    return slip.get("slot") in (12,"12")

def _placeholder_forged(slip):
    """Placeholder claim carrying a booked state or code or link.

    Such a forged board claim refuses the whole board path, as in
    PR1305, now bound to the retired placeholder identity rather
    than lawful slot 12.
    """
    if not _placeholder_claim(slip): return False
    if slip.get("status") in ("BOOKED","SHORT_SHIPPED"): return True
    return any(slip.get(f) not in (None,"",[],())
               for f in CODE_LINK_FIELDS)

def _strip_code_link(slip,nested=False):
    """Strip actual code and link fields; free text stays untouched.

    With nested, unknown nested containers on a refused row are
    also cleared, because they have no allowlisted field to ride
    in and a nested code cannot survive a refusal.
    """
    for field in CODE_LINK_FIELDS:
        slip[field]=[] if field in ("booking_codes","bookingCodes") else None
    if nested:
        for field in list(slip):
            if field in CODE_LINK_FIELDS or field in (
                    "legs","guidance","subentries"):
                continue
            if isinstance(slip[field],(dict,list,tuple)):
                slip[field]=None
    return slip

def _code_shaped_text(v,reason=False,leg=False):
    """True only for an actual link or standalone board code.

    A six character token mixing letters and digits is a board
    code shape; ordinary words, glued league names, channel
    words and split fragments are free text and serve.
    """
    if not isinstance(v,str): return False
    folded=_fold_confusables(v)
    if re.search(r"https?://|www\.|shareCode=",folded): return True
    return any(any(c.isdigit() for c in tok)
               and any(c.isalpha() for c in tok)
               for tok in re.findall(
                   r"(?<![A-Za-z0-9])[A-Z0-9]{6}(?![A-Za-z0-9])",
                   folded))
def validate_identity_rows(rows):
    """Refuse duplicate or mismatched Featured identities by name."""
    seen=set()
    if not isinstance(rows,list) or len(rows)>32:
        return "ROW_IDENTITY_MISMATCH_REFUSED"
    for row in rows:
        if not isinstance(row,dict): return "ROW_IDENTITY_MISMATCH_REFUSED"
        if _is_feeling_lucky(row):
            return "FEELING_LUCKY_BOARD_REFUSED"
        for field in ("row_id","rowId","source_key","sourceKey","key",
                      "category","name","section","id","slug","type",
                      "status"):
            if row.get(field) is not None and not isinstance(
                    row.get(field),str):
                return "ROW_IDENTITY_MISMATCH_REFUSED"
        if row.get("slot") is not None and (
                isinstance(row.get("slot"),bool)
                or not isinstance(row.get("slot"),int)):
            return "ROW_IDENTITY_MISMATCH_REFUSED"
        row_id=row.get("row_id") or row.get("rowId")
        if not row_id:
            key=(row.get("source_key") or row.get("sourceKey")
                 or row.get("key") or row.get("category")
                 or row.get("id") or row.get("slug"))
            if key in COLLIDING_KEYS: return "BARE_COLLIDING_SLUG_REFUSED"
            if key=="double_pick": return "RETIRED_CATEGORY_REFUSED"
            return "ROW_IDENTITY_MISMATCH_REFUSED"
        if row_id in seen: return "DUPLICATE_ROW_ID_REFUSED"
        seen.add(row_id)
        identity=IDENTITY_BY_ROW.get(row_id)
        if identity is None: return "UNKNOWN_FEATURED_ROW_REFUSED"
        if _identity_conflict(row,identity):
            return "ROW_IDENTITY_MISMATCH_REFUSED"
    return None

def _identity_fields(source_key):
    identity=IDENTITY[source_key]
    return {"row_id":identity["row_id"],"section":identity["section"],
      "slot":identity["slot"],"source_key":identity["source_key"]}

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
    if typ=="accumulator" and usage.get(leg.get("event_id"),0)>=2: return "OVERLAP_CAP_2"
    if leg.get("bookie_odds") is None or not (lo<=leg.get("bookie_odds")<=hi): return "LEG_ODDS_BAND"
    if leg.get("calibrated_ev") is None or leg.get("calibrated_ev")<min_ev: return "MIN_EV"
    prob=_f(leg.get("model_prob"))
    if prob is None or not (0<prob<1) or prob<min_prob: return "MIN_PROB"
    if "tier" in x and not (isinstance(leg.get("data_tier"),int) and not isinstance(leg.get("data_tier"),bool) and 1<=leg["data_tier"]<=x["tier"]): return "DATA_TIER"
    if x.get("signed") and leg.get("is_signed_arbiter") is not True: return "SIGNED_ARBITER_REQUIRED"
    if x.get("literal_tier") and not leg.get("literal_tier"):
        return "LITERAL_TIER_A_B_REQUIRED"
    fams=x.get("families")
    if fams:
        text=" ".join((str(leg.get("family") or ""),str(leg.get("market") or "").lower(),str(leg.get("outcome") or "").lower()))
        if not any(f in text for f in fams): return "FAMILY_NOT_ALLOWED"
    if key=="3_odds":
        text=" ".join((str(leg.get("family") or ""),str(leg.get("market") or "").lower(),str(leg.get("outcome") or "").lower()))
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
    if x.get("supported") and leg.get("audit_status")!="SUPPORTED": return "AUDIT_SUPPORTED_REQUIRED"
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

def _compile(spec,pool,usage,rejected):
    key,name,typ,mn,target,mx,lo,hi,clo,chi,_,_,x=spec
    cand=[]
    for leg in pool:
        r=_cat_reject(leg,spec,usage)
        if r: rejected.append({"event_id":leg["event_id"],"fixture":leg["fixture"],"market":leg["market"],"category":IDENTITY[key]["row_id"],"rejection_code":r,"detail":r})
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
                rejected.append({"event_id":leg["event_id"],"fixture":leg["fixture"],"market":leg["market"],"category":IDENTITY[key]["row_id"],"rejection_code":"DUPLICATE_EVENT","detail":"DUPLICATE_EVENT"})
                continue
            if leagues.get(leg.get("league"),0)>=x.get("league",99):
                rejected.append({"event_id":leg["event_id"],"fixture":leg["fixture"],"market":leg["market"],"category":IDENTITY[key]["row_id"],"rejection_code":"LEAGUE_CAP","detail":x.get("league",99)})
                continue
            if families.get(leg["family"],0)>=fam_cap:
                rejected.append({"event_id":leg["event_id"],"fixture":leg["fixture"],"market":leg["market"],"category":IDENTITY[key]["row_id"],"rejection_code":"FAMILY_CAP","detail":fam_cap})
                continue
            trial=selected+[leg]; _,comb,_=_metrics(trial)
            if chi is not None and comb>chi and typ in ("accumulator","external_dispatch","single"):
                rejected.append({"event_id":leg["event_id"],"fixture":leg["fixture"],"market":leg["market"],"category":IDENTITY[key]["row_id"],"rejection_code":"COMBINED_ODDS_CEILING","detail":chi})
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
        return {"key":key,**_identity_fields(key),"name":name,"type":typ,"status":"EMPTY","primary_state":"lawful_empty","alias_of":None,"legs":[],"legs_count":0,
          "target_legs":target,"combined_odds":0,"joint_hit_prob":0,"slip_ev":None,
          "shortfall_reason":reason,"booking_code":None,"booking_eligible":False}
    status="BOOKED" if len(selected)>=target else "SHORT_SHIPPED"
    if typ=="accumulator":
        for l in selected: usage[l["event_id"]]=usage.get(l["event_id"],0)+1
    return {"key":key,**_identity_fields(key),"name":name,"type":typ,"status":status,
      "primary_state":"bookable","alias_of":None,"legs":selected,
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
                rejected.append({"event_id":l["event_id"],"fixture":l["fixture"],"market":l["market"],"category":IDENTITY[key]["row_id"],"rejection_code":r,"detail":r})
            else: cat_pool.append(l)
        slips.append(_compile(spec,cat_pool,usage,rejected))
    booked=sum(1 for s in slips if s["status"] in ("BOOKED","SHORT_SHIPPED"))
    board={"schema_version":"2.0.0","engine":"OddxG_EV_Board_Compiler",
      "build_timestamp_wat":now.astimezone(timezone(timedelta(hours=1))).isoformat(),
      "board_status":"ACTIVE" if booked>=4 else "PARTIAL",
      "pool_audit":{"total_evaluated":len(legs),"admitted_count":len(pool),"rejected_count":len(rejected)},
      "slips":slips,"rejected_audit_log":rejected,"overlap_usage":usage,
      "presentation_order":[s["row_id"] for s in slips],
      "probability_label":"judgement, calibration proof pending"}
    board["presentation_html"]=render_featured12_html(board)
    return board

def _slip_identity(slip):
    """Identity for a slip, or a named refusal.

    Every identity field present must agree with the one registry
    row, folded through the PR1305 structural validator. A Feeling
    Lucky claim in an identity field, in any spelling, refuses by
    name. Honest free text in any other field never claims a row
    and survives; actual code fields must agree with the row code.
    """
    if not isinstance(slip,dict):
        return None,"ROW_IDENTITY_MISMATCH_REFUSED"
    for field in ("row_id","rowId","source_key","sourceKey","key",
                  "name","category","section","id","slug","type",
                  "status"):
        if slip.get(field) is not None and not isinstance(
                slip.get(field),str):
            return None,"ROW_IDENTITY_MISMATCH_REFUSED"
    if _is_feeling_lucky(slip):
        return None,"FEELING_LUCKY_BOARD_REFUSED"
    row_id=slip.get("row_id") or slip.get("rowId")
    if row_id:
        identity,refusal=resolve_identity(row_id,
                                          section=slip.get("section"))
        if refusal: return None,refusal
    else:
        identity,refusal=resolve_identity(
            slip.get("source_key") or slip.get("sourceKey")
            or slip.get("key") or slip.get("category")
            or slip.get("id") or slip.get("slug"),
            section=slip.get("section"))
        if refusal: return None,refusal
    if _identity_conflict(slip,identity):
        return None,"ROW_IDENTITY_MISMATCH_REFUSED"
    return identity,None

def rebind_featured(slip,live,now=None):
    """Featured drift at booking prices.

    Drops kickoff inside 10 minutes, suspended, missing live odds,
    invalid sharp record and non-positive expected value, then
    re-runs the full category fences at the live price: leg odds
    band, expected value floor, probability floor, data tier,
    signed stamp, literal tier, family allowance, league cap and
    family cap. A leg that drifts outside its row definition drops
    by that fence, for every Featured row, not only slot 12.
    """
    now=_parse_dt(now) or datetime.now(timezone.utc)
    if not isinstance(slip,dict): slip={}
    identity,refusal=_slip_identity(slip)
    if not refusal and slip.get("status")=="NAMED_EXCEPTION":
        refusal="NAMED_EXCEPTION_REFUSED"
    if refusal:
        return _strip_code_link({**slip,"status":"EMPTY","primary_state":"named_exception",
                "alias_of":None,"legs":[],"legs_count":0,"combined_odds":0,
                "joint_hit_prob":0,"slip_ev":None,"booking_code":None,
                "booking_codes":[],"subentries":[],"sportybet_link":None,"code":None,"booking_reload_exact":False,
                "booking_eligible":False,"shortfall_reason":refusal},nested=True)
    spec=SPEC[identity["source_key"]]
    kept=[]; leagues={}; families={}; seen_events=set()
    fam_cap=max(1,math.floor(spec[4]*spec[-1].get("family",1)))
    raw_legs=slip.get("legs") if isinstance(slip.get("legs"),list) else []
    for leg in raw_legs[:50]:
        if not isinstance(leg,dict): continue
        if not isinstance(leg.get("event_id"),str): continue
        if any(leg.get(field) is not None and not isinstance(
                leg.get(field),str)
               for field in ("league","family","market","outcome")):
            continue
        if leg.get("event_id") in seen_events: continue
        info=(live or {}).get(leg.get("event_id")) or {}
        if not isinstance(info,dict): info={}
        ko=_parse_dt(leg.get("kickoff_iso") or leg.get("kickoff_wat") or leg.get("kickoff"))
        if ko is None or ko<now+timedelta(minutes=10): continue
        if info.get("suspended"): continue
        odds=_f(info.get("odds"))
        if odds is None or odds<=1: continue
        _ok,_reason=_sharp.revalidate_for_booking(leg.get("sharp_record"),leg)
        if not _ok: continue
        prob=_f(leg.get("model_prob"))
        if prob is None or not (0<prob<1) or ev(prob,odds)<=0: continue
        x=deepcopy(leg); x["bookie_odds"]=odds; x["calibrated_ev"]=ev(prob,odds)
        x["literal_tier"]=literal_tier(prob,odds)
        # Overlap usage belongs to compile; empty usage here means
        # every other category fence is rechecked at live price.
        if _cat_reject(x,spec,{}): continue
        if leagues.get(x.get("league"),0)>=spec[-1].get("league",99): continue
        if families.get(x.get("family"),0)>=fam_cap: continue
        if len(kept)>=spec[5]: continue
        kept.append(x); seen_events.add(x.get("event_id"))
        leagues[x.get("league")]=leagues.get(x.get("league"),0)+1
        families[x.get("family")]=families.get(x.get("family"),0)+1
    joint,comb,sev=_metrics(kept)
    x=spec[-1]
    reason=None
    if len(kept)<spec[3]: reason="live rebind below minimum legs %d/%d"%(len(kept),spec[3])
    elif spec[8] is not None and comb<spec[8]: reason="live rebind combined odds below minimum"
    elif spec[9] is not None and comb>spec[9]: reason="live rebind combined odds above maximum"
    elif x.get("joint") and joint<x["joint"]: reason="live rebind joint probability below floor"
    base={**slip,**_identity_fields(identity["source_key"]),"key":identity["source_key"],"name":identity["name"]}
    if reason:
        return _strip_code_link({**base,"status":"EMPTY","primary_state":"lawful_empty",
                "alias_of":None,"legs":[],"legs_count":0,"combined_odds":0,
                "joint_hit_prob":0,"slip_ev":None,"booking_code":None,
                "booking_codes":[],"subentries":[],"sportybet_link":None,"code":None,"booking_reload_exact":False,
                "booking_eligible":False,"shortfall_reason":reason})
    status="BOOKED" if len(kept)>=spec[4] else "SHORT_SHIPPED"
    return _strip_code_link({**base,"booking_code":None,"booking_codes":[],
            "subentries":[],"sportybet_link":None,"legs":kept,"legs_count":len(kept),"combined_odds":comb,
            "joint_hit_prob":joint,"slip_ev":sev,"booking_eligible":True,
            "status":status,"primary_state":"bookable","alias_of":None,
            "shortfall_reason":None if status=="BOOKED" else "live rebind left %d lawful legs below target %d"%(len(kept),spec[4])})

def _esc(v):
    if isinstance(v,str): text=v[:240]
    elif isinstance(v,(int,float)) and not isinstance(v,bool):
        text=str(v)[:240]
    else: text=""
    return html.escape(text)

def _specifier_complete(leg):
    """True when a line market carries a parsed line or a lawful
    numeric specifier. Bare Over, 1st Half Over, Team 1 outcome,
    banana, NaN, boolean and non-positive total lines refuse."""
    text=(leg.get("market") or "")+" "+(leg.get("outcome") or "")
    spec=leg.get("specifier")
    text_spec="" if spec is None or isinstance(spec,bool) else str(spec).strip()
    spec_ok=bool(re.fullmatch(r"[+-]?[0-9]+(\.[0-9]+)?",text_spec)) \
        and (not re.search(r"\b(over|under|total)\b",text,re.I)
             or float(text_spec)>0)
    if spec is not None and spec!="" and not spec_ok:
        return False
    if not re.search(r"\b(over|under|total|handicap|spread)\b",text,re.I):
        return True
    parsed=re.search(
        r"\b(over|under|total|handicap|spread)\s*([+-]?[0-9]+(\.[0-9]+)?)(?![A-Za-z0-9.])",
        text,re.I)
    if parsed and (not re.search(r"over|under|total",parsed.group(1),re.I)
                   or float(parsed.group(2))>0):
        if text_spec and spec_ok \
                and re.search(r"over|under|total",parsed.group(1),re.I) \
                and float(text_spec)!=float(parsed.group(2)):
            return False
        return True
    return spec_ok

def _leg_text_clean(leg):
    """Leg identity text is bound, not shape judged.

    Fixture, market and outcome are identity fields: a code prints
    only when the reload record proves the exact leg tuple
    (fixture, market, outcome, specifier, event_id) for that code,
    so spelling a club name like a code token proves nothing and
    refusing it breaks lawful boards. What this fence checks is
    identity shape only: the fixture names two sides around a
    v or vs separator, and the event identity matches the
    Sportradar grammar. A single-token fixture is not a fixture
    identity and refuses."""
    fixture=leg.get("fixture")
    if not isinstance(fixture,str):
        return False
    sides=re.split(r"\s+(?:v|vs\.?)\s+",fixture.strip(),
                   maxsplit=1,flags=re.I)
    if len(sides)!=2 or not all(
            re.search(r"[A-Za-z0-9]",side) for side in sides):
        return False
    return bool(re.fullmatch(r"(sr:match:[0-9]+|[0-9]+)",
                             str(leg.get("event_id") or "")))

def _duplicate_disagree_row_ids(slips):
    """Row ids whose duplicate rows disagree; identical dedupe."""
    first={}; dup=set()
    for slip in slips or []:
        identity,refusal=_slip_identity(slip)
        if refusal: continue
        row_id=identity["row_id"]
        if row_id in first:
            try:
                identical=first[row_id]==slip
            except Exception:
                identical=False
            if not identical: dup.add(row_id)
        else:
            first[row_id]=slip
    return dup


def render_featured12_html(board):
    """Featured-first presentation, all dynamic text escaped.

    A refused slip renders no row at all: no name, code, link or
    legs, and no placeholder article beyond the twelve rows. The
    SportyBet link is rebuilt from a shape-valid code, never
    trusted from the slip.
    """
    if isinstance(board,dict):
        records=board.get("reload_records") or board.get("booking_reload_records")
        if records:
            apply_reload_proof(board,records)
        else:
            for slip in board.get("slips") or []:
                if isinstance(slip,dict):
                    slip["booking_reload_exact"]=False
                    for sub in slip.get("subentries") or []:
                        if isinstance(sub,dict):
                            sub["booking_reload_exact"]=False
                            sub["reload_code"]=None
    slips=(board or {}).get("slips") if isinstance(board,dict) else []
    if not isinstance(slips,list): slips=[]
    forged_board=any(_placeholder_forged(x) for x in slips[:32])
    dup_disagree=_duplicate_disagree_row_ids(slips[:32])
    out=['<section class="featured12"><h2>Featured 12</h2>']
    seen=set()
    # Code integrity: duplicate code on different legs, unlawful
    # leg count and alias without earliest owner render no code.
    def _leg_set(slip):
        legs=slip.get("legs") if isinstance(slip,dict) and isinstance(
            slip.get("legs"),list) else []
        def _t(v): return v if isinstance(v,str) else "" if v is None else type(v).__name__+":"+str(v)
        return tuple(sorted((_t(l.get("fixture")),_t(l.get("market")),
          _t(l.get("specifier")),_t(l.get("outcome")),
          _t(l.get("event_id")))
          for l in legs if isinstance(l,dict)))
    def _bound_set(slip):
        legs=_leg_set(slip)
        identity,_r=_slip_identity(slip)
        if identity and identity["source_key"]=="singles_basket" and legs:
            raw=slip.get("legs") if isinstance(slip.get("legs"),list) else []
            first=raw[0] if raw and isinstance(raw[0],dict) else {}
            def _t(v): return v if isinstance(v,str) else "" if v is None else type(v).__name__+":"+str(v)
            return ((_t(first.get("fixture")),_t(first.get("market")),
              _t(first.get("specifier")),_t(first.get("outcome")),
              _t(first.get("event_id"))),)
        return legs
    code_sets={}
    for slip in slips[:32]:
        if isinstance(slip,dict) and isinstance(
                slip.get("booking_code"),str) \
                and slip.get("status") in ("BOOKED","SHORT_SHIPPED") \
                and slip.get("booking_reload_exact") is True \
                and slip.get("primary_state") in ("bookable","alias"):
            code_sets.setdefault(slip["booking_code"],set()).add(
                _bound_set(slip))
    conflict_codes={c for c,sets in code_sets.items() if len(sets)>1}
    code_owners={}
    for slip in slips[:32]:
        if isinstance(slip,dict) and isinstance(slip.get("booking_code"),str):
            code_owners.setdefault(slip["booking_code"],[]).append(slip)
    by_row={}
    for slip in slips[:32]:
        identity,_refusal=_slip_identity(slip)
        if identity: by_row[identity["row_id"]]=slip
    for slip in slips[:32]:
        identity,refusal=_slip_identity(slip)
        if forged_board or refusal or identity["row_id"] in seen \
                or identity["row_id"] in dup_disagree: continue
        seen.add(identity["row_id"])
        title=identity["name"]
        legs_count=slip.get("legs_count")
        legs_count=legs_count if isinstance(legs_count,int) \
            and not isinstance(legs_count,bool) and 0<=legs_count<=50 else 0
        if slip.get("status")=="SHORT_SHIPPED":
            target=slip.get("target_legs")
            target=target if isinstance(target,int) else 0
            title += " (%d/%d legs shipped)"%(legs_count,target)
        out.append('<article class="featured-slip" data-row-id="%s"><h3>%s</h3>'%(
          _esc(identity["row_id"]),_esc(title)))
        out.append('<p>Status %s | legs %d | combined %s | joint %s | slip EV %s</p>'%(
          _esc(slip.get("status")),legs_count,
          _esc(slip.get("combined_odds")),_esc(slip.get("joint_hit_prob")),_esc(slip.get("slip_ev"))))
        if slip.get("shortfall_reason") and not _code_shaped_text(
                str(slip["shortfall_reason"]),reason=True):
            out.append('<p>%s</p>'%_esc(slip["shortfall_reason"]))
        code=slip.get("booking_code")
        spec=SPEC[identity["source_key"]]
        raw_count=len(slip.get("legs")) if isinstance(
            slip.get("legs"),list) else 0
        alias_ok=True
        owners=sorted([x for x in (code_owners.get(code) or [])
          if x.get("status") in ("BOOKED","SHORT_SHIPPED")
          and x.get("booking_reload_exact") is True
          and x.get("primary_state") in ("bookable","alias")],
          key=lambda x: (_slip_identity(x)[0] or {}).get("slot",99))
        if len(owners)>1 and slip.get("primary_state")=="bookable" \
                and owners[0] is not slip:
            alias_ok=False
        if slip.get("primary_state")=="alias":
            target=by_row.get(slip.get("alias_of") or "")
            target_identity,_tr=_slip_identity(target) if target else (None,None)
            alias_ok=bool(target) and target.get("booking_code")==code \
                and target.get("primary_state")=="bookable" \
                and target.get("status") in ("BOOKED","SHORT_SHIPPED") \
                and target.get("booking_reload_exact") is True \
                and target_identity and target_identity["slot"]<identity["slot"] \
                and _bound_set(target)==_bound_set(slip)
        code=code if isinstance(code,str) and re.fullmatch(r"[A-Z0-9]{6}",code) \
            and code not in conflict_codes and alias_ok \
            and spec[3]<=raw_count<=spec[5] \
            and slip.get("status") in ("BOOKED","SHORT_SHIPPED") \
            and slip.get("booking_reload_exact") is True \
            and len(set(_leg_set(slip)))==raw_count \
            and all(isinstance(l,dict)
                    and isinstance(l.get("fixture"),str) and l["fixture"].strip()
                    and isinstance(l.get("market"),str) and l["market"].strip()
                    and isinstance(l.get("outcome"),str) and l["outcome"].strip()
                    and isinstance(l.get("event_id"),str) and l["event_id"].strip()
                    and isinstance(l.get("bookie_odds",l.get("odds")),(int,float))
                    and not isinstance(l.get("bookie_odds",l.get("odds")),bool)
                    and l.get("bookie_odds",l.get("odds"))>1
                    and _specifier_complete(l) and _leg_text_clean(l)
                    for l in (slip.get("legs") or [])) \
            and slip.get("primary_state") in ("bookable","alias") else None
        if code:
            out.append('<p>Code %s</p>'%_esc(code))
            link="https://www.sportybet.com/ng/?shareCode="+code
            out.append('<p><a href="%s" rel="noopener noreferrer">SportyBet slip</a></p>'%html.escape(link,quote=True))
            if identity["source_key"]=="singles_basket":
                subs=slip.get("subentries") if isinstance(
                    slip.get("subentries"),list) else []
                sub_codes=[sub.get("code") if isinstance(sub,dict) else None
                           for sub in subs]
                other_codes={x.get("booking_code") for x in slips[:32]
                             if isinstance(x,dict) and x is not slip}
                if len(subs)!=raw_count or not sub_codes \
                        or sub_codes[0]!=code \
                        or len(set(sub_codes))!=len(sub_codes) \
                        or any(c in other_codes for c in sub_codes[1:]) \
                        or not all(isinstance(sub,dict)
                                   and sub.get("booking_reload_exact") is True
                                   and sub.get("reload_code")==sub.get("code")
                                   for sub in subs):
                    subs=[]
                for sub in subs[:8]:
                    sub_code=sub.get("code") if isinstance(sub,dict) else None
                    if isinstance(sub_code,str) and re.fullmatch(
                            r"[A-Z0-9]{6}",sub_code):
                        sub_link=("https://www.sportybet.com/ng/"
                            "?shareCode="+sub_code)
                        out.append('<p>Subentry code %s <a href="%s" '
                          'rel="noopener noreferrer">SportyBet slip</a></p>'
                          %(_esc(sub_code),html.escape(sub_link,quote=True)))
        out.append('<table><thead><tr><th>Fixture</th><th>Market</th><th>Odds</th><th>Devig</th><th>Model</th><th>EV</th><th>Sharp source</th><th>Sharp captured</th></tr></thead><tbody>')
        raw_legs=slip.get("legs") if code and isinstance(slip.get("legs"),list) else []
        for leg in raw_legs[:50]:
            if not isinstance(leg,dict): continue
            out.append('<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>'%(
              _esc(leg.get("fixture")),_esc(leg.get("market")),
              _esc(leg.get("bookie_odds")),_esc(leg.get("devig_prob")),
              _esc(leg.get("model_prob")),_esc(leg.get("calibrated_ev")),_esc(leg.get("sharp_source")),_esc(leg.get("sharp_captured_at"))))
        out.append('</tbody></table></article>')
    rejected=(board or {}).get("rejected_audit_log") if isinstance(board,dict) else []
    out.append('<p>Rejected audit log: %d entries</p></section>'%(
      len(rejected) if isinstance(rejected,list) else 0))
    return "".join(out)

def book_featured12(board,live_lookup,mint_code,now=None,link_builder=None,reload_records=None):
    """Book eligible featured slips via injected seams; alias identical sets.

    Rows process in slot order whatever order the caller passed, so
    an identical leg set always aliases the earliest inventory row
    with one shared code and zero extra mint calls. Duplicate row
    identity, mint failure and mint code reuse across different leg
    sets refuse by name as a named exception with no code. Singles
    basket mints per leg, sub-entries keyed by row_id plus index.
    Empty and refused rows mint nothing. Feeling Lucky mints, links
    and renders nothing here. No stakes.
    """
    result=deepcopy(board) if isinstance(board,dict) else {}
    slips=result.get("slips") if isinstance(result.get("slips"),list) else []
    result["slips"]=slips
    minted={}; code_owner={}; codes=[]; seen_rows=set()
    forged_board=any(_placeholder_forged(x) for x in slips[:32])
    dup_disagree=_duplicate_disagree_row_ids(slips[:32])
    def slot_of(slip):
        identity,_refusal=_slip_identity(slip)
        return identity["slot"] if identity else 99
    for slip in slips[32:]:
        if isinstance(slip,dict):
            slip.update(status="EMPTY",primary_state="named_exception",
              alias_of=None,booking_code=None,booking_codes=[],
              sportybet_link=None,booking_eligible=False,legs=[],subentries=[],
              legs_count=0,shortfall_reason="ROW_CAP_REFUSED")
            _strip_code_link(slip,nested=True)
    for slip in sorted(slips[:32],key=slot_of):
        if not isinstance(slip,dict): continue
        identity,refusal=_slip_identity(slip)
        if forged_board and not refusal:
            refusal="FORGED_FEATURED_ROW_REFUSED"
        if not refusal and identity["row_id"] in dup_disagree:
            refusal="DUPLICATE_ROW_ID_REFUSED"
        if not refusal and identity["row_id"] in seen_rows:
            refusal="DUPLICATE_ROW_ID_REFUSED"
        if refusal:
            slip.update(status="EMPTY",primary_state="named_exception",
              alias_of=None,booking_code=None,booking_codes=[],
              subentries=[],sportybet_link=None,booking_eligible=False,
              code=None,booking_reload_exact=False,
              legs=[],legs_count=0,shortfall_reason=refusal)
            _strip_code_link(slip,nested=True)
            continue
        seen_rows.add(identity["row_id"])
        slip.update(_identity_fields(identity["source_key"]))
        slip.update(key=identity["source_key"],name=identity["name"])
        if not slip.get("booking_eligible") or slip.get("status") not in ("BOOKED","SHORT_SHIPPED"):
            slip.update(booking_code=None,booking_codes=[],subentries=[],
              sportybet_link=None,legs=[],legs_count=0,alias_of=None,
              primary_state="lawful_empty" if slip.get("status")=="EMPTY"
                else "named_exception")
            _strip_code_link(slip)
            continue
        raw_legs=slip.get("legs") if isinstance(slip.get("legs"),list) else []
        live={}
        for leg in raw_legs[:50]:
            if not isinstance(leg,dict) or not isinstance(
                    leg.get("event_id"),str):
                continue
            try:
                live[leg["event_id"]]=live_lookup(leg) or {}
            except Exception:
                live[leg["event_id"]]={}
        rebound=rebind_featured(slip,live,now=now)
        slip.update(rebound)
        if not slip.get("booking_eligible") or slip.get("status") not in ("BOOKED","SHORT_SHIPPED"):
            slip.update(booking_code=None,booking_codes=[],subentries=[],
              sportybet_link=None,legs=[],legs_count=0,alias_of=None)
            _strip_code_link(slip)
            continue
        is_basket=slip["source_key"]=="singles_basket"
        chunks=[[l] for l in slip["legs"]] if is_basket else [slip["legs"]]
        slip_codes=[]; subentries=[]; alias_of=None; mint_refusal=None
        fresh_codes=[]
        for index,chunk in enumerate(chunks):
            leg_identity=tuple(sorted((str(l.get("event_id") or ""),str(l.get("market") or ""),str(l.get("specifier") or ""),str(l.get("outcome") or "")) for l in chunk))
            prior=minted.get(leg_identity)
            if prior is None:
                try:
                    code=mint_code(deepcopy(chunk))
                except Exception:
                    mint_refusal="MINT_FAILED_REFUSED"; break
                if not isinstance(code,str) or not re.fullmatch(
                        r"[A-Z0-9]{6}",code):
                    mint_refusal="MINT_FAILED_REFUSED"; break
                if code in code_owner and code_owner[code]!=leg_identity:
                    mint_refusal="MINT_CODE_REUSE_REFUSED"; break
                minted[leg_identity]=(code,slip["row_id"])
                code_owner[code]=leg_identity
                codes.append(code); fresh_codes.append(code)
                chunk_alias=None
            else:
                code,chunk_alias=prior
                if chunk_alias==slip["row_id"]: chunk_alias=None
            slip_codes.append(code)
            if is_basket:
                subentries.append({"subentry_id":"%s#%d"%(slip["row_id"],index),
                  "row_id":slip["row_id"],"index":index,"code":code,
                  "alias_of":chunk_alias})
            elif chunk_alias:
                alias_of=chunk_alias
        if mint_refusal:
            for code in fresh_codes:
                if code in codes: codes.remove(code)
                owner=code_owner.pop(code,None)
                if owner is not None and minted.get(owner,(None,))[0]==code:
                    del minted[owner]
            slip.update(status="EMPTY",primary_state="named_exception",
              alias_of=None,booking_code=None,booking_codes=[],
              subentries=[],sportybet_link=None,booking_eligible=False,
              code=None,booking_reload_exact=False,
              legs=[],legs_count=0,shortfall_reason=mint_refusal)
            _strip_code_link(slip,nested=True)
            continue
        _strip_code_link(slip)
        slip["booking_codes"]=slip_codes
        if is_basket: slip["subentries"]=subentries
        slip["booking_code"]=next((c for c in slip_codes if c),None)
        slip["alias_of"]=alias_of
        slip["primary_state"]="alias" if alias_of and slip["booking_code"] else "bookable"
        slip["booking_reload_exact"]=False
        if link_builder and slip["booking_code"]:
            try:
                built=link_builder(slip["booking_code"])
                slip["sportybet_link"]=built if isinstance(built,str) \
                    and re.fullmatch(
                      r"https://www\.sportybet\.com/[^\s<>]*",built) \
                    and slip["booking_code"] in built else None
            except Exception: slip["sportybet_link"]=None
        else:
            slip["sportybet_link"]=None
    result["booking_codes"]=codes
    if reload_records:
        apply_reload_proof(result,reload_records)
    result["presentation_html"]=render_featured12_html(result)
    return result


def apply_reload_proof(board,records):
    """Set booking_reload_exact only from a reload record naming
    the row identity, the code and exact reload. A bare boolean
    claim on a row is never proof at emit time."""
    proof={}
    for record in records or []:
        if not isinstance(record,dict): continue
        exact_a=record.get("booking_reload_exact")
        exact_b=record.get("reload_exact")
        if exact_a is not None and exact_b is not None \
                and exact_a is not exact_b:
            continue
        if exact_a is not True and exact_b is not True:
            continue
        category=record.get("category"); code=record.get("code")
        def _gen(obj):
            a=obj.get("generation_id"); b=obj.get("generationId")
            if a is not None and b is not None \
                    and str(a).strip()!=str(b).strip():
                return None
            value=a if a is not None else b
            if value is None or isinstance(value,bool):
                return None
            text=str(value).strip()
            return text if text and len(text)<=256 else None
        generation=_gen(record)
        board_generation=_gen(board or {})
        if not board_generation or generation!=board_generation: continue
        if isinstance(category,str) and isinstance(code,str):
            proof[category]=None if category in proof else (code,record.get("legs"))
    for slip in (board or {}).get("slips") or []:
        if not isinstance(slip,dict): continue
        entry=proof.get(slip.get("row_id"))
        if not entry and slip.get("alias_of"):
            target=proof.get(slip.get("alias_of"))
            if target and target[0]==slip.get("booking_code"):
                entry=target
        def _tag(v):
            return "" if v is None or v=="" else "str:"+v if isinstance(v,str) else type(v).__name__+":"+str(v)
        def _leg_key(l):
            return (_tag(l.get("fixture")),_tag(l.get("market")),
                    _tag(l.get("outcome") if l.get("outcome") is not None else l.get("selection")),
                    _tag(l.get("specifier")),_tag(l.get("event_id")))
        slip["booking_reload_exact"]=bool(
            slip.get("booking_code") and entry
            and entry[0]==slip.get("booking_code")
            and isinstance(entry[1],list)
            and sorted(_leg_key(l) for l in slip.get("legs") or [] if isinstance(l,dict))
                ==sorted(_leg_key(l) for l in entry[1] if isinstance(l,dict))
            and len(slip.get("legs") or [])==len(entry[1]))
    for slip in (board or {}).get("slips") or []:
        if not isinstance(slip,dict): continue
        for index,sub in enumerate(slip.get("subentries") or []):
            if not isinstance(sub,dict): continue
            entry=proof.get("%s#%d"%(slip.get("row_id"),index))
            leg=(slip.get("legs") or [None]*99)[index] \
                if index < len(slip.get("legs") or []) else None
            def _tag(v):
                return "" if v is None or v=="" else "str:"+v if isinstance(v,str) else type(v).__name__+":"+str(v)
            def _leg_key(l):
                return (_tag(l.get("fixture")),_tag(l.get("market")),
                        _tag(l.get("outcome") if l.get("outcome") is not None else l.get("selection")),
                        _tag(l.get("specifier")),_tag(l.get("event_id")))
            sub["booking_reload_exact"]=bool(entry and leg
                and entry[0]==sub.get("code")
                and isinstance(entry[1],list) and len(entry[1])==1
                and isinstance(entry[1][0],dict)
                and _leg_key(entry[1][0])==_leg_key(leg))
            sub["reload_code"]=sub.get("code") if sub["booking_reload_exact"] else None
    return board


def attach_reload_records(board,receipts):
    """Attach receipts as reload records onto a board for emit."""
    records=[]
    for r in receipts or []:
        if not isinstance(r,dict): continue
        categories=r.get("categories")
        if isinstance(categories,str):
            categories=[categories.strip()] if categories.strip() else []
        elif isinstance(categories,(list,tuple)):
            categories=[c.strip() for c in categories
                        if isinstance(c,str) and c.strip()]
        else:
            categories=[]
        if not categories:
            raw_category=r.get("category")
            categories=[raw_category.strip()
                        if isinstance(raw_category,str) else raw_category]
        gen_a=r.get("generation_id"); gen_b=r.get("generationId")
        raw_generation=gen_a if gen_a is not None else gen_b
        generation=None if gen_a is not None and gen_b is not None \
            and str(gen_a).strip()!=str(gen_b).strip() \
            else (str(raw_generation).strip()
                  if raw_generation is not None
                  and not isinstance(raw_generation,bool)
                  and 0<len(str(raw_generation).strip())<=256 else None)
        exact_a=r.get("booking_reload_exact"); exact_b=r.get("reload_exact")
        exact=False if exact_a is not None and exact_b is not None \
            and exact_a is not exact_b else exact_a is True or exact_b is True
        for category in categories:
            records.append({"category":category,"code":r.get("code"),
              "generation_id":generation,
              "booking_reload_exact":exact,
              "legs":r.get("legs")})
    board=dict(board or {})
    board["booking_reload_records"]=records
    board["reload_records"]=records
    return board
