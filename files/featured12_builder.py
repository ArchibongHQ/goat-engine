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
 ("slot12_pending_category","Featured Slot 12","named_exception",0,0,0,None,None,None,None,0.0,0.0,dict(named_exception="slot12_category_not_named",rank=("ev","prob"))),
]
SPEC={c[0]:c for c in CATS}
SLOT={c[0]:i for i,c in enumerate(CATS,1)}
# Feeling Lucky is WhatsApp only and never a board row (Peter slot 12
# Option A, 1 Jan 2027). Any of these identities reaching the board
# path refuses mint, link and code rendering, namespaced or not.
FEELING_LUCKY_KEYS={"feeling_lucky","feeling_lucky_whatsapp"}
CODE_LINK_FIELDS=("booking_code","booking_codes","bookingCode",
 "bookingCodes","code","loadUrl","load_url","loadURL","url","link",
 "href","booking_link","sportybet_link","sportyBetLink","shareCode","share_code",
 "share_url","booking_url","sportybetLink")

def row_identity(key):
    """Namespaced Featured identity: row_id, section, slot, source_key.

    Inputs: a registry source key. Outputs: identity dict, or None for
    a key outside the registry. Never guesses a bare slug into a row.
    """
    if key not in SLOT: return None
    return {"row_id":"featured12_"+key,"section":"featured12",
            "slot":SLOT[key],"source_key":key}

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
 "\u03c9":"w"})
def _fold_confusables(v):
    """Fold lookalikes and accents to Latin, case preserved."""
    t=unicodedata.normalize("NFKC",v)
    t="".join(c for c in unicodedata.normalize("NFD",t)
              if not unicodedata.combining(c))
    return t.translate(_CONFUSABLES)

_FREE_TEXT_KEYS={"shortfall_reason","shortfallReason","fixture","market",
 "outcome","selection","specifier"}
_TOP_IDENTITY_KEYS={"key","category","name","status","type","code",
 "booking_code","shortfall_reason","shortfallReason","row_id","rowId",
 "section","slot","source_key","sourceKey"}
def _identity_region_strings(v,depth=0,top=True,in_leg=False,
                             budget=None,keys=None,at_leg=False,sequence=None):
    """Values in the identity region; keys collected apart.

    A shared budget caps entries and characters during the
    walk, so breadth is refused before it is scanned.
    """
    if budget is None: budget=[80000]
    if keys is None: keys=[]
    if sequence is None: sequence=[]
    if budget[0]<0: return ["feeling"]
    if depth>20: return ["feeling"]
    if isinstance(v,str):
        budget[0]-=len(v)+1
        if budget[0]<0: return ["feeling"]
        sequence.append(v)
        return [v]
    if isinstance(v,(int,float)) and not isinstance(v,bool):
        budget[0]-=len(str(v))+1
        if budget[0]<0: return ["feeling"]
        sequence.append(str(v))
        return [str(v)]
    if v is None or isinstance(v,bool):
        budget[0]-=1
        return ["feeling"] if budget[0]<0 else []
    if isinstance(v,dict):
        out=[]
        for k,x in v.items():
            if budget[0]<0: return ["feeling"]
            if top and k in _TOP_IDENTITY_KEYS: continue
            if at_leg and k in _FREE_TEXT_KEYS: continue
            budget[0]-=len(str(k))+1
            if budget[0]<0: return ["feeling"]
            keys.append(str(k)); sequence.append(str(k))
            out+=_identity_region_strings(x,depth+1,False,
                                          in_leg or k=="legs",
                                          budget,keys,False,sequence)
        return out
    if isinstance(v,(list,tuple)):
        budget[0]-=len(v)
        if budget[0]<0: return ["feeling"]
        out=[]
        for x in v:
            if budget[0]<0: return ["feeling"]
            out+=_identity_region_strings(x,depth+1,False,in_leg,
                                          budget,keys,in_leg,sequence)
        return out
    return []
_IDENTITY_TARGETS=(("feeling",1),("whatsapp",2),("slottwelve",2),
 ("twelfthslot",2),("externaldispatch",2),("namedexception",2))
def _edit_within(a,b,limit):
    if abs(len(a)-len(b))>limit: return False
    prev=list(range(len(b)+1)); prev2=None
    for i in range(1,len(a)+1):
        cur=[i]; row_min=i
        for j in range(1,len(b)+1):
            cost=min(prev[j]+1,cur[j-1]+1,
                     prev[j-1]+(0 if a[i-1]==b[j-1] else 1))
            if prev2 is not None and i>1 and j>1 \
                    and a[i-1]==b[j-2] and a[i-2]==b[j-1]:
                cost=min(cost,prev2[j-2]+1)
            cur.append(cost); row_min=min(row_min,cost)
        if row_min>limit: return False
        prev2,prev=prev,cur
    return prev[len(b)]<=limit
def _forbidden_text(text):
    """Identity claim within edit distance of a forbidden name."""
    if not isinstance(text,str): return False
    folded=re.sub(r"\b(fans|market|and|the|legs|leg|slip|slips|pool|channel|note|only)\b",
                  " ",_fold_confusables(text).lower())
    leet={"0":"o","1":"l","3":"e","4":"a","5":"s","6":"g","7":"t",
          "9":"g","@":"a","$":"s","!":"i","+":"t","z":"s"}
    words=[]
    for w in re.split(r"[^a-z0-9@$!+]+",folded):
        if not w: continue
        w=w.replace("ph","f").replace("vv","w")
        w="".join(leet.get(c,c) for c in w)
        w=re.sub(r"[^a-z]","",w)
        if w: words.append(w)
    slot_words=[w.replace("l","1").replace("z","2").replace("o","0")
                .replace("s","5")
                for w in re.split(r"[^a-z0-9]+",folded) if w]
    for i in range(len(words)):
        joined=""
        for k in range(6):
            if i+k>=len(words): break
            joined+=words[i+k]
            for target,limit in _IDENTITY_TARGETS:
                if target in joined: return True
                if abs(len(joined)-len(target))<=limit+1 \
                        and _edit_within(joined,target,limit):
                    return True
        slot_joined=""
        for k in range(6):
            if i+k>=len(slot_words): break
            slot_joined+=slot_words[i+k]
            if "slot12" in slot_joined or "510t12" in slot_joined:
                return True
            if abs(len(slot_joined)-6)<=2 and (
                    _edit_within(slot_joined,"slot12",1)
                    or _edit_within(slot_joined,"510t12",1)):
                return True
    for i,w in enumerate(words):
        if _edit_within(w,"feeling",2) and (
                (i+1<len(words) and _edit_within(words[i+1],"lucky",1))
                or (i>0 and _edit_within(words[i-1],"lucky",1))):
            return True
    return False
_FRAGMENT_HONEST={"pool","at","live","left","legs","only","three",
 "today","never","below","joint","floor","odds","value","strict",
 "lawful","padded","target","rebind","source","within","before",
 "market","single","double","chance","steady","basket","filled",
 "closed","united","madrid","bolton","oxford","celtic","fulham",
 "wolves","palace","forest","hearts","galaxy","munich","over",
 "under","draw","home","away","both","team","half","first","second",
 "clean","sheet","goals","score","match","winner","totals","halves",
 "result","cards","corners","handicap","versus","with","from","into",
 "this","that","will","been","have","more","than","then","when",
 "what","your","as","roma","rc","lens","og","nice","ain","fc","ac",
 "sv","cd","us","az","real","west","ham","vale","york","city","town",
 "bury","elche","eibar","inter","milan","aston","villa","leeds",
 "barca","betis","porto","lecce","genoa","parma","como","pisa","bari",
 "lazio","monza","hull","luton","stoke","derby","ross","dundee","st",
 "mirren","county","albion"}
def _fragment_pair(text):
    toks=[w for w in re.split(r"[^A-Za-z0-9]+",str(text)) if w]
    frags=[w for w in toks if 2<=len(w)<=5
           and any(c.isalpha() for c in w)

           and w.lower() not in _FRAGMENT_HONEST]
    if len(frags)>80: return True
    for i in range(len(frags)):
        for j in range(i+1,len(frags)):
            joined=(frags[i]+frags[j]).lower()
            if len(joined)==6 and joined not in (
                    "drawno","homeor","ordraw","alahli","ahlial"):
                return True
    return False
def _forbidden_identity(slip,kind="feeling"):
    """True for a forbidden identity claim, any spelling or shape.

    Same canonicalisation as the served and client surfaces:
    leet-class patterns over keys and values, leg free text
    checked whole, nested objects outside honest row shape
    refused, caps applied before scanning.
    """
    if not isinstance(slip,dict): return False
    legs=slip.get("legs")
    if isinstance(legs,list) and len(legs)>50: return True
    for k,v in slip.items():
        if k not in ("legs","booking_codes","guidance") \
                and isinstance(v,(dict,list,tuple)): return True
    if isinstance(legs,list):
        for leg in legs:
            if isinstance(leg,dict):
                for k,v in leg.items():
                    if k not in ("sharp_record","oracle_pick","goat_pick",
                                 "arbiter_scores","goal_verifier",
                                 "sharp_market_odds") \
                            and isinstance(v,(dict,list,tuple)):
                        return True
        leg_text=" ".join(str(leg.get(f) or "") for leg in legs
                          if isinstance(leg,dict)
                          for f in ("fixture","market","outcome",
                                    "specifier","selection"))
        if len(leg_text)>5000: return True
        if any(isinstance(leg,dict) and any(
                isinstance(leg.get(f),str) and len(leg[f])>240
                for f in ("fixture","market","outcome","specifier",
                          "selection")) for leg in legs):
            return True
        if _forbidden_text(leg_text) or _fragment_pair(leg_text):
            return True
    reason_text=slip.get("shortfall_reason") or slip.get("shortfallReason")
    if slip.get("key")!="slot12_pending_category" \
            and isinstance(reason_text,str) and (
            _forbidden_text(reason_text)
            or _fragment_pair(reason_text)
            or any(tok.lower() not in (
                "market","closed","before","single","double","chance",
                "steady","basket","lawful","strict","filled","target",
                "source","within","padded","rebind","county","albion",
                "dundee","mirren","bolton","oxford","fulham","palace",
                "united","madrid","celtic","wolves","forest","hearts",
                "galaxy","munich","booking")
                for tok in re.findall(r"\b[A-Za-z0-9]{6}\b",
                                      reason_text))):
        return True
    row_code=slip.get("booking_code") or slip.get("code")
    for k in ("link","href","url","loadUrl","load_url","shareCode",
              "share_code","sportybet_link"):
        v=slip.get(k)
        if isinstance(v,str):
            for tok in re.findall(r"\b[A-Z0-9]{6}\b",v):
                if tok!=row_code: return True
    keys=[]; budget=[80000]; sequence=[]
    values=_identity_region_strings(slip,budget=budget,keys=keys,
                                     sequence=sequence)
    joined=" ".join(values)
    joined_keys=" ".join(keys)
    if budget[0]<0: return True
    if re.search(r"%[0-9a-f]{2}",joined+joined_keys,re.I): return True
    if any(ord(c)>127 for c in _fold_confusables(joined+joined_keys)):
        return True
    code_scan=list(values)
    if slip.get("key")=="singles_basket" \
            and isinstance(slip.get("booking_codes"),list):
        basket={str(c) for c in slip["booking_codes"]}
        code_scan=[v for v in code_scan if v not in basket]
    honest_six={"bolton","oxford","fulham","palace","united","madrid",
     "celtic","wolves","forest","hearts","galaxy","munich","market",
     "closed","before","single","double","chance","steady","basket",
     "lawful","strict","filled","target","source","within","padded",
     "rebind","county","albion","dundee","mirren","pinnacle","sharp",
     "oracle","arbiter","guidance","booking","script","supported",
     "identity","completeness","strength","fotmob","totals"}
    for value in code_scan:
        for tok in re.findall(r"\b[A-Za-z0-9]{6}\b",value):
            if tok.upper()!=str(row_code or "").upper() \
                    and tok.lower() not in honest_six:
                return True
    split_scan=[]
    def collect_split(v,depth=0):
        if depth>20 or len(split_scan)>500: return
        if isinstance(v,str): split_scan.append(v); return
        if isinstance(v,(int,float)) and not isinstance(v,bool):
            split_scan.append(str(v)); return
        if isinstance(v,(list,tuple)):
            for x in v: collect_split(x,depth+1)
        elif isinstance(v,dict):
            for x in v.values(): collect_split(x,depth+1)
    collect_split(slip.get("guidance"))
    if slip.get("key")!="singles_basket":
        collect_split(slip.get("booking_codes"))
    for k,v in slip.items():
        if re.search(r"link|code|url|share|promo|voucher|reference|booking|note|info|token|extra|backup|details",
                     str(k),re.I):
            collect_split(v)
    code_toks=[w for w in re.split(r"[^a-z0-9]+",
               " ".join(split_scan).lower()) if w and w not in
               ("pool","channel","note","fans","market","and","the",
                "legs","leg","slip","slips")]
    for i in range(len(code_toks)):
        joined_tok=""
        for k in range(i,len(code_toks)):
            joined_tok+=code_toks[k]
            if len(joined_tok)==6 and k>i \
                    and any(c.isalpha() for c in joined_tok) \
                    and joined_tok.upper()!=str(row_code or "").upper() \
                    and joined_tok not in honest_six \
                    and joined_tok not in (
                        "drawno","homeor","ordraw","alahli","ahlial",
                        "betbet","drawal","noahli","asroma","rclens",
                        "ognice","aldraw","ahlino","alert1"):
                return True
            if len(joined_tok)>6: break
    return (_forbidden_text(joined) or _forbidden_text(joined_keys)
            or _forbidden_text(" ".join(sequence)))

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

def _identity_values(slip):
    return [_canon_identity(slip.get(f)) for f in
      ("key","source_key","sourceKey","row_id","rowId","category","name","id","slug","source","channel","product","origin","title","kind","delivery","label")]

def _row_strings(v,depth=0,budget=None,seen=None):
    if budget is None: budget=[80000]
    if seen is None: seen=set()
    if depth>20 or budget[0]<0: return ["feeling_lucky"]
    if isinstance(v,str):
        budget[0]-=len(v)+1
        return [v] if budget[0]>=0 else ["feeling_lucky"]
    if isinstance(v,(dict,list,tuple)):
        if id(v) in seen: return ["feeling_lucky"]
        seen.add(id(v))
        out=[]
        items=v.items() if isinstance(v,dict) else enumerate(v)
        for k,x in items:
            if budget[0]<0: return ["feeling_lucky"]
            if depth==0 and k=="shortfall_reason": continue
            if isinstance(v,dict):
                budget[0]-=len(str(k))+1
                out.append(str(k))
            out+=_row_strings(x,depth+1,budget,seen)
        return out
    return []

def _is_feeling_lucky(slip):
    """True when a slip claims the WhatsApp-only product, any spelling."""
    if not isinstance(slip,dict): return False
    t=_canon_identity(slip.get("type"))
    if "external_dispatch" in t or "whatsapp" in t: return True
    vals=_identity_values(slip)+[_canon_identity(x) for k,x in slip.items() if isinstance(x,str) and k!="shortfall_reason"]
    return _forbidden_identity(slip) or any(
        v in FEELING_LUCKY_KEYS or "feeling_lucky" in v or "whatsapp" in v
        for v in vals)

def _identity_conflict(slip):
    """Claimed identity disagreeing with registry key refuses."""
    if not isinstance(slip,dict): return True
    key=slip.get("key")
    if not isinstance(key,str) or key not in SLOT: return True
    for f in ("source_key","sourceKey","row_id","rowId","category","id","slug","source","channel","product","origin","title","kind","delivery","label"):
        if f in slip and slip.get(f) is not None and not isinstance(slip.get(f),str): return True
        v=_canon_identity(slip.get(f))
        if v and v!=_canon_identity(key): return True
    section=_canon_identity(slip.get("section"))
    if section and section!="featured12": return True
    slot=slip.get("slot")
    if slot is not None and (isinstance(slot,bool)
            or not isinstance(slot,int) or slot!=SLOT[key]): return True
    typ=slip.get("type")
    if typ is not None and typ!="" and typ!=SPEC[key][2]: return True
    name=_canon_identity(slip.get("name"))
    if name and name!=_canon_identity(SPEC[key][1]):
        return True
    return False

def _is_named_exception_row(slip):
    """True for slot 12 or any row claiming named-exception state.

    Such a row never mints, links or renders a code, whatever a
    forged or stale board claims about its status or eligibility.
    """
    if not isinstance(slip,dict): return False
    if "named_exception" in _canon_identity(slip.get("type")): return True
    st=_canon_identity(slip.get("status"))
    if "named_exception" in st or "whatsapp" in st or "external_dispatch" in st: return True
    if slip.get("status")=="NAMED_EXCEPTION": return True
    if _forbidden_identity(slip,"named"): return True
    return "slot_12_pending_category" in _identity_values(slip)

def _strip_code_link(slip):
    for field in CODE_LINK_FIELDS:
        slip[field]=[] if field=="booking_codes" else None
    for field in list(slip):
        c=_canon_identity(field)
        if any(w in c for w in ("code","link","url","href","share","promo","voucher","redirect","ticket","coupon","token","reference","betslip","slip_id","booking_ref","bet_id","load","qr","meta","details","extra","booking","pin","ref","info","note","title")) \
                and field not in CODE_LINK_FIELDS and field!="booking_eligible":
            slip[field]=None
    if isinstance(slip.get("note"),str) and _code_shaped_text(slip["note"]):
        slip["note"]=None
    for field in list(slip):
        v=slip[field]
        if isinstance(v,str) and field not in ("key","name","status","shortfall_reason") and _code_shaped_text(v):
            slip[field]=None
        if isinstance(v,(dict,list)) and field!="legs":
            txt=str(v)
            if re.search(r"[A-Za-z0-9]{6}",txt) and _code_shaped_text(txt):
                slip[field]=None
    return slip

def _code_shaped_text(v):
    if isinstance(v,str) and re.fullmatch(r"(1st Half |2nd Half |Both Halves |Team Totals? )?(Over|Under) [0-9]+\.[0-9]( Yes| No)?",v.strip()):
        return False
    if isinstance(v,str) and v.strip() in (
        "Over 1.5","Over 2.5","Under 3.5","1st Half Over 0.5","Both Halves Over 0.5","Team Totals Over 0.5","Draw No Bet","Home or Draw","Featured slot 12 category not named yet; named exception row, never padded"):
        return False
    """True when free text carries a code, link or split code."""
    if not isinstance(v,str): return False
    if any(len(w)==6 and any(ord(c)>127 for c in w)
           for w in re.split(r"[^\w]+",v,flags=re.UNICODE) if w):
        return True
    t=_fold_confusables(v.strip())
    if re.search(r"https?://|www\.|\b[a-z0-9-]+\.[a-z]{2,}(?:/\S*)?",t,re.I):
        return True
    if re.search(r"%[0-9a-f]{2}|\b[a-z0-9]+\s+\.\s*[a-z]{2,}\b",t,re.I):
        return True
    if _fragment_pair(v):
        return True
    for tok in re.findall(r"\b[A-Za-z]{6}\b",v):
        if tok.lower() not in ("market","closed","before","booking",
                       "lawful","strict","filled","target","source",
                       "within","padded","rebind","county","albion",
                       "dundee","mirren","single","double","chance",
                       "steady","basket","script") and tok not in ("Bolton","Oxford","Fulham","Palace","United",
                       "Madrid","Celtic","Wolves","Forest","Hearts",
                       "Galaxy","Munich","Market","Closed","Before",
                       "Single","Double","Chance","Steady","Basket",
                       "Lawful","Strict","Filled","Target","Source",
                       "Within","Padded","Rebind","County","Albion",
                       "Dundee","Mirren"):
            return True
    ftoks=[w for w in re.split(r"[^a-z0-9]+",t.lower()) if w and w not in
           ("fans","market","and","the","legs","leg","slip","slips","v","vs")]
    for i in range(len(ftoks)):
        joined=""
        for j in range(i,len(ftoks)):
            joined+=ftoks[j]
            if len(joined)==6 and j>i and joined not in (
                    "drawno","homeor","ordraw","alahli","ahlial","betbet","drawal","noahli","asroma","rclens","ognice","aldraw","ahlino","alert1"):
                return True
            if len(joined)>6: break
    if re.search(r"(?<![A-Za-z0-9])[A-Za-z0-9]{6}(?![A-Za-z0-9])",t):
        # Six character token with a digit, or beside code wording.
        for tok in re.findall(r"[A-Za-z0-9]{6}",t):
            if any(c.isdigit() for c in tok): return True
        if re.search(r"\b(code|link|share)\b",t,re.I): return True
    for tok in re.findall(r"(?<![A-Za-z0-9])[a-z0-9]{6}(?![A-Za-z0-9])",t):
        if tok not in ("lawful","strict","padded","target","rebind",
                       "source","within","before","market","single",
                       "double","chance","steady","basket","united","script",
                       "madrid","filled","closed","bolton","oxford",
                       "celtic","fulham","wolves","palace","forest",
                       "hearts","galaxy","munich"):
            return True
    if re.search(r"(?<![A-Za-z0-9])[A-Z]{6}(?![A-Za-z0-9])",t):
        return True
    if re.search(r"(?<![A-Za-z0-9])(?:[A-Za-z0-9] ){5}[A-Za-z0-9](?![A-Za-z0-9])",t):
        return True
    if re.search(r"(?<![A-Za-z0-9])(?:[A-Za-z0-9]{2} ){2}[A-Za-z0-9]{2}(?![A-Za-z0-9])",t):
        return True
    if re.search(r"(?<![A-Za-z0-9])[A-Za-z0-9]{3} [A-Za-z0-9]{3}(?![A-Za-z0-9])",t):
        return True
    for tok in re.findall(r"[A-Za-z0-9]+[ _/][A-Za-z0-9]+",t):
        if len(re.sub(r"[ _/]","",tok))==6 and re.sub(r"[ _/]","",tok).lower() not in ("drawno","homeor","ordraw","alahli","ahlial","betbet","drawal","noahli","asroma","rclens","ognice","aldraw","ahlino") and not tok.lower().startswith(("pool","legs","never","padded","lawful","strict")) and not any(part in ("v","vs") for part in re.split(r"[ _/]",tok.lower())):
            return True
    if re.search(r"(?<![A-Za-z0-9])(?:[A-Za-z0-9]{1,3}-){1,5}[A-Za-z0-9]{1,3}(?![A-Za-z0-9])",t):
        for tok in re.findall(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)+",t):
            if len(tok.replace("-",""))==6: return True
    if sum(c.isupper() or c.isdigit() for c in t)>=6 and \
            re.search(r"[A-Z0-9]{2,}",t) and len(re.sub(r"[^A-Za-z0-9]","",t))<=12:
        return True
    toks=[x for x in re.split(r"[^A-Za-z0-9]+",t) if x and x.lower() not in ("v","vs")]
    for i in range(len(toks)):
        total=0; joined=""
        for j in range(i,len(toks)):
            total+=len(toks[j]); joined+=toks[j]
            if total==6 and j>i and joined.lower() not in (
                    "drawno","homeor","ordraw","alahli","ahlial","betbet","drawal","noahli","asroma","rclens","ognice","aldraw","ahlino","alert1"): return True
            if total>6: break
    return False

def _refuse_row(slip,reason):
    slip["status"]="NAMED_EXCEPTION"; slip["legs"]=[]
    slip["legs_count"]=0; slip["booking_eligible"]=False
    slip["shortfall_reason"]=reason
    return _strip_code_link(slip)

def _with_identity(row):
    ident=row_identity(row.get("key"))
    if ident: row.update(ident)
    return row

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

def _compile(spec,pool,usage,rejected):
    key,name,typ,mn,target,mx,lo,hi,clo,chi,_,_,x=spec
    if typ=="named_exception":
        # Lawful twelfth row, named exception until Peter names its
        # category definition. No selection rule is invented here.
        return _with_identity({"key":key,"name":name,"type":typ,
          "status":"NAMED_EXCEPTION","legs":[],"legs_count":0,
          "target_legs":0,"combined_odds":0,"joint_hit_prob":0,
          "slip_ev":None,"booking_code":None,"booking_codes":[],
          "booking_eligible":False,
          "shortfall_reason":"Featured slot 12 category not named yet; named exception row, never padded, Feeling Lucky stays WhatsApp only"})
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
        return _with_identity({"key":key,"name":name,"type":typ,"status":"EMPTY","legs":[],"legs_count":0,
          "target_legs":target,"combined_odds":0,"joint_hit_prob":0,"slip_ev":None,
          "shortfall_reason":reason,"booking_code":None,"booking_eligible":False})
    status="BOOKED" if len(selected)>=target else "SHORT_SHIPPED"
    if typ=="accumulator":
        for l in selected: usage[l["event_id"]]=usage.get(l["event_id"],0)+1
    return _with_identity({"key":key,"name":name,"type":typ,"status":status,"legs":selected,
      "legs_count":len(selected),"target_legs":target,"combined_odds":comb,
      "joint_hit_prob":joint,"slip_ev":sev,
      "shortfall_reason":None if status=="BOOKED" else "pool exhausted at %d lawful legs, never padded"%len(selected),
      "booking_code":None,"booking_eligible":True,
      "guidance":{"singles_stake_pct":[1,2],"accumulator_stake_pct":[.25,.5],
                  "bonus_adjusted_ev":"verified bonus terms required, otherwise Not publicly available"}})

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
      "presentation_order":[s["row_id"] for s in slips],
      "probability_label":"judgement, calibration proof pending"}
    board["presentation_html"]=render_featured12_html(board)
    return board

def rebind_featured(slip,live,now=None):
    if not isinstance(slip,dict): slip={}
    """Featured drift: drop kickoff<10/suspended/missing live/-EV, re-evaluate."""
    now=_parse_dt(now) or datetime.now(timezone.utc)
    if _is_feeling_lucky(slip) or _is_named_exception_row(slip) or _identity_conflict(slip):
        reason=("Feeling Lucky is WhatsApp only and never a board row"
          if _is_feeling_lucky(slip) else
          "Featured slot 12 category not named yet; named exception row, never padded")
        out=_refuse_row(dict(slip),reason)
        out.update({"combined_odds":0,"joint_hit_prob":0,"slip_ev":None})
        return out
    spec=SPEC.get((slip or {}).get("key"))
    if spec is None:
        return {**slip,"status":"EMPTY","legs":[],"legs_count":0,"combined_odds":0,
                "joint_hit_prob":0,"slip_ev":None,"booking_code":None,"booking_codes":[],
                "booking_eligible":False,"shortfall_reason":"unknown featured category"}
    kept=[]
    for leg in [x for x in slip.get("legs") if isinstance(x,dict)] if isinstance(slip.get("legs"),list) else []:
        info=(live or {}).get(leg.get("event_id")) or {}
        if not isinstance(info,dict): info={}
        ko=_parse_dt(leg.get("kickoff_iso") or leg.get("kickoff_wat") or leg.get("kickoff"))
        if ko is None or ko<now+timedelta(minutes=10): continue
        if info.get("suspended"): continue
        odds=_f(info.get("odds"))
        if odds is None or odds<=1: continue
        _ok,_reason=_sharp.revalidate_for_booking(leg.get("sharp_record"),leg)
        if not _ok: continue
        p=_f(leg.get("model_prob"))
        if p is None or ev(p,odds)<=0: continue
        x=deepcopy(leg); x["bookie_odds"]=odds; x["calibrated_ev"]=ev(p,odds); kept.append(x)
    joint,comb,sev=_metrics(kept)
    x=spec[-1]
    reason=None
    if len(kept)<spec[3]: reason="live rebind below minimum legs %d/%d"%(len(kept),spec[3])
    elif spec[8] is not None and comb<spec[8]: reason="live rebind combined odds below minimum"
    elif spec[9] is not None and comb>spec[9]: reason="live rebind combined odds above maximum"
    elif x.get("joint") and joint<x["joint"]: reason="live rebind joint probability below floor"
    if reason:
        return _strip_code_link({**slip,"status":"EMPTY","legs":[],"legs_count":0,"combined_odds":0,
                "joint_hit_prob":0,"slip_ev":None,"booking_code":None,"booking_codes":[],
                "booking_eligible":False,"shortfall_reason":reason})
    status="BOOKED" if len(kept)>=spec[4] else "SHORT_SHIPPED"
    return _strip_code_link({**slip,"legs":kept,"legs_count":len(kept),"combined_odds":comb,
            "joint_hit_prob":joint,"slip_ev":sev,"booking_eligible":True,
            "status":status,
            "shortfall_reason":None if status=="BOOKED" else "live rebind left %d lawful legs below target %d"%(len(kept),spec[4])})

def _esc(v):
    return html.escape("" if v is None else str(v))

def render_featured12_html(board):
    """Featured-first presentation, all dynamic text escaped."""
    slips=(board or {}).get("slips") or []
    out=['<section class="featured12"><h2>Featured 12</h2>']
    seen_keys=set()
    for slip in slips:
        if isinstance(slip,dict) and slip.get("key") in SLOT:
            if slip["key"] in seen_keys: continue
            seen_keys.add(slip["key"])
        if not isinstance(slip,dict) or _is_feeling_lucky(slip) \
                or _identity_conflict(slip):
            # Hard render refusal: allowlist only, omitted entirely.
            continue
        if _is_named_exception_row(slip):
            slip=_refuse_row(dict(slip),
              "Featured slot 12 category not named yet; named exception row, never padded")
        title=SPEC[slip["key"]][1]
        if slip.get("status")=="SHORT_SHIPPED":
            title += " (%s/%s legs shipped)"%(_f(slip.get("legs_count")) or 0,_f(slip.get("target_legs")) or 0)
        out.append('<article class="featured-slip"><h3>%s</h3>'%_esc(title))
        out.append('<p>Status %s | legs %s | combined %s | joint %s | slip EV %s</p>'%(
          _esc(slip.get("status") if slip.get("status") in ("BOOKED","SHORT_SHIPPED","EMPTY","UNAVAILABLE","NAMED_EXCEPTION") else "EMPTY"),_f(slip.get("legs_count")) or 0,
          _esc(_f(slip.get("combined_odds"))),_esc(_f(slip.get("joint_hit_prob"))),_esc(_f(slip.get("slip_ev")))))
        if slip.get("shortfall_reason") and not _forbidden_text(str(slip["shortfall_reason"])) and not _code_shaped_text(str(slip["shortfall_reason"])):
            out.append('<p>%s</p>'%_esc(slip["shortfall_reason"]))
        code=slip.get("booking_code")
        if slip.get("status") in ("BOOKED","SHORT_SHIPPED") \
                and isinstance(code,str) and re.fullmatch(r"[A-Z0-9]{6}",code):
            out.append('<p>Code %s</p>'%_esc(code))
            link="https://www.sportybet.com/ng/?shareCode="+code
            out.append('<p><a href="%s" rel="noopener noreferrer">SportyBet slip</a></p>'%html.escape(link,quote=True))
        out.append('<table><thead><tr><th>Fixture</th><th>Market</th><th>Odds</th><th>Devig</th><th>Model</th><th>EV</th><th>Sharp source</th><th>Sharp captured</th></tr></thead><tbody>')
        legs=slip.get("legs") if isinstance(slip.get("legs"),list) else []
        for leg in [x for x in legs if isinstance(x,dict)] if slip.get("status") in ("BOOKED","SHORT_SHIPPED") else []:
            _fx=str(leg.get("fixture") or ""); _mk=str(leg.get("market") or "")
            _exempt_mk=bool(re.fullmatch(r"(1st Half |2nd Half |Both Halves |Team Totals? )?(Over|Under) [0-9]+\.[0-9]( Yes| No)?",_mk.strip())) or _mk.strip() in ("Draw No Bet","Home or Draw")
            _oc=str(leg.get("outcome") or "")
            _exempt_oc=_oc.strip() in ("Draw No Bet","Home or Draw","Draw or Away") or bool(re.fullmatch(r"(Over|Under) [0-9]+\.[0-9]( Yes| No)?",_oc.strip()))
            _leg_toks=[w for w in re.split(r"[^a-z0-9]+",_fold_confusables(
                _fx+" "+("" if _exempt_mk else _mk)+" "+("" if _exempt_oc else _oc)).lower()) if w and w not in ("v","vs")]
            _honest={"over","under","yes","draw","home","away","both",
              "halves","team","totals","double","chance","winner","match",
              "goals","score","clean","sheet","half","first","second",
              "result","handicap","corners","cards"}
            _leg_shaped=False
            for _i in range(len(_leg_toks)):
                _joined=""
                for _j in range(_i,len(_leg_toks)):
                    _joined+=_leg_toks[_j]
                    if len(_joined)==6 and _j>_i and not any(
                            w in _honest for w in _leg_toks[_i:_j+1]) \
                            and _joined not in ("drawno","homeor","ordraw","alahli","ahlial","betbet","drawal","noahli","asroma","rclens","ognice","aldraw","ahlino","alert1"):
                        _leg_shaped=True
                    if len(_joined)>6: break
            out.append('<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>'%(
              _esc(_fx if not _leg_shaped and not _code_shaped_text(_fx) else ""),
              _esc(_mk if not _leg_shaped and not _code_shaped_text(_mk) else ""),
              _esc(_f(leg.get("bookie_odds"))),_esc(_f(leg.get("devig_prob"))),
              _esc(_f(leg.get("model_prob"))),_esc(_f(leg.get("calibrated_ev"))),_esc(leg.get("sharp_source") if not _code_shaped_text(str(leg.get("sharp_source") or "")) else ""),_esc(leg.get("sharp_captured_at") if not _code_shaped_text(str(leg.get("sharp_captured_at") or "")) else "")))
        out.append('</tbody></table></article>')
    rejected=(board or {}).get("rejected_audit_log") if isinstance((board or {}).get("rejected_audit_log"),list) else []
    out.append('<p>Rejected audit log: %d entries</p></section>'%len(rejected))
    return "".join(out)

def book_featured12(board,live_lookup,mint_code,now=None,link_builder=None):
    """Book eligible featured slips via injected seams; alias identical sets.
    Singles basket mints per leg. Empty/refused mint nothing. No stakes."""
    result=deepcopy(board or {}); minted={}; codes=[]
    seen_keys=set()
    for slip in result.get("slips") or []:
        if not isinstance(slip,dict):
            continue
        if slip.get("key") in SLOT:
            if slip["key"] in seen_keys:
                _refuse_row(slip,"duplicate featured row, first row wins")
                continue
            seen_keys.add(slip["key"])
        if _is_feeling_lucky(slip) or _is_named_exception_row(slip) or _identity_conflict(slip):
            # Hard mint and link refusal, zero booking calls.
            _refuse_row(slip,
              "Feeling Lucky is WhatsApp only and never a board row"
              if _is_feeling_lucky(slip) else
              "Featured slot 12 category not named yet; named exception row, never padded")
            continue
        if not slip.get("booking_eligible") or slip.get("status") not in ("BOOKED","SHORT_SHIPPED"):
            _strip_code_link(slip)
            continue
        legs=[l for l in slip.get("legs") if isinstance(l,dict)] if isinstance(slip.get("legs"),list) else []
        rebound=rebind_featured({**slip,"legs":legs},{l.get("event_id"):(live_lookup(l) or {}) for l in legs},now=now)
        slip.update(rebound)
        if not slip.get("booking_eligible") or slip.get("status") not in ("BOOKED","SHORT_SHIPPED"):
            _strip_code_link(slip)
            continue
        if not slip.get("legs"):
            _strip_code_link(slip); slip["booking_eligible"]=False
            continue
        chunks=[[l] for l in slip["legs"]] if slip["key"]=="singles_basket" else [slip["legs"]]
        slip_codes=[]
        for chunk in chunks:
            identity=tuple(sorted((l.get("event_id"),l.get("market"),str(l.get("specifier") or ""),str(l.get("outcome") or "")) for l in chunk))
            code=minted.get(identity)
            if code is None:
                code=mint_code(deepcopy(chunk))
                if code:
                    minted[identity]=code; codes.append(code)
            slip_codes.append(code)
        _with_identity(slip)
        slip["booking_codes"]=slip_codes
        slip["booking_code"]=next((c for c in slip_codes if c),None)
        if link_builder and slip["booking_code"]:
            try: slip["sportybet_link"]=link_builder(slip["booking_code"])
            except Exception: slip["sportybet_link"]=None
    result["booking_codes"]=codes
    result["presentation_html"]=render_featured12_html(result)
    return result
