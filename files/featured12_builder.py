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
    return t.translate(_CONFUSABLES)

_FREE_TEXT_KEYS={"shortfall_reason","shortfallReason","fixture","market",
 "outcome","selection","specifier","league"}
_TOP_IDENTITY_KEYS={"key","category","name","status","type","code",
 "booking_code","shortfall_reason","shortfallReason","row_id","rowId",
 "section","slot","source_key","sourceKey"}
def _identity_region_strings(v,depth=0,top=True,in_leg=False,
                             budget=None,keys=None,at_leg=False,sequence=None):
    """Values in the identity region; keys collected apart.

    A shared budget caps entries and characters during the
    walk, so breadth is refused before it is scanned.
    """
    if budget is None: budget=[80000,0]
    if len(budget)<2: budget.append(0)
    budget[1]+=1
    if budget[1]>3000: return ["feeling"]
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
@lru_cache(maxsize=32768)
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
_HONEST_LONG={"combined","expected","motivation","publicly","available",
 "judgement","calibration","multiplicative","pinnacle","supported",
 "arbiter","guidance","booking","identity","completeness","strength",
 "stronger","defined","parameter","verified","terms","required",
 "otherwise","pending","category","exception","featured","minimum",
 "dashboard","whatsapp","telegram","subscriber","understat",
 "sofascore","football","sportybet","oddspapi","missing","folder",
 "presentation","probability","narrative","summary","literal",
 "signal","method","reason","source","channel","family","level",
 "provider","bookmaker","winner","verdict","evidence","audit",
 "status","sharp","bonus","adjusted","shortfall","goals","proof",
 "support","qualified","promotion","survival","battles","repetitions",
 "title","event","mismatch","specifier","target","partition",
 "incomplete","undeclared","inactive","timestamp","kickoff",
 "after","stale","bookmaker","historical","repetition","relegation","battle",
 "champions","league","race","record","approved","recorded","example","invalid","empty","today","ships","against",
 "shown","eligible","fixture","ambiguous","found","arsenal","chelsea","barcelona","liverpool","tottenham","newcastle","manchester","juventus","leverkusen","marseille","feyenoord","galatasaray","nashville","philadelphia","colorado","earthquakes","portland","percent","stepped","championship","closing","implied","positive","january"}
_FRAGMENT_HONEST={"san","diego","taca","portugal","thai","lyga","nike","persha","liha","canada","gor","mahia","leopards","dimayor","malaysia","singapore","saudi","roshn","persian","gulf","lager","asian","handicap","bayer","leverkusen","dortmund","borussia","date","range","xg","goal","odd","even","throw","fouls","kicks","ins","men","one","season","form","wins","weak","dates","fair","sheets","against","del","copa","rey","de","da","do","dos","das","di","du","des","le","les","la","las","los","el","bin","ibn","van","von","der","den","ter","ten","het","pokal","cup","price","closing","line","value","break","implied","positive","money","strong","both","teams","score","often","january","jan","won","to","is","bratislava","zilina","sheet","rate","draw","loss","last","in","of","gg","division","group","round","not","race","title","sharp","event","after",
 "proof","bonus","terms","empty","today","shown","ships","code",
 "link","invalid","recorded","pool","at","and","live","left","legs","only","three",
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
 "mirren","county","albion","bodo","glimt","molde","young","boys","basel","rapid","wien","salzburg","celta","vigo","girona","brest","reims","paok","aris","brann","paris","laval","jong","man","shots","on","super","lig","hove","saint","gent","koln","ajax","ahli","mainz","genk","sofia","ahly","lech","nassr","zenit","legia","teams","to","time","full","nil","win","miami","new","red","bulls","san","jose","timbers","salt","lake","rapids","union"}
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
_FORBIDDEN_CACHE={}
def _forbidden_text(text):
    if isinstance(text,str) and text in _FORBIDDEN_CACHE:
        return _FORBIDDEN_CACHE[text]
    result=_forbidden_text_inner(text)
    if isinstance(text,str) and len(text)<=20000:
        if len(_FORBIDDEN_CACHE)>4096: _FORBIDDEN_CACHE.clear()
        _FORBIDDEN_CACHE[text]=result
    return result
def _forbidden_text_inner(text):
    """Identity claim within edit distance of a forbidden name.

    Subsequence joins mean an ordinary word between fragments
    does not break the claim: feel today ing lucky refuses.
    """
    if not isinstance(text,str): return False
    if len(text)>20000: return True
    folded=_fold_confusables(text).lower()
    leet={"0":"o","1":"l","3":"e","4":"a","5":"s","6":"g","7":"t",
          "9":"g","@":"a","$":"s","!":"i","+":"t","z":"s"}
    words=[]
    for w in re.split(r"[^a-z0-9@$!+]+",folded):
        if not w: continue
        w=w.replace("ph","f").replace("vv","w")
        w="".join(leet.get(c,c) for c in w)
        w=re.sub(r"[^a-z]","",w)
        if w: words.append(w)
    if len(words)>1200: return True
    slot_words=[w.replace("l","1").replace("z","2").replace("o","0")
                .replace("s","5")
                for w in re.split(r"[^a-z0-9]+",folded) if w]
    _hit_cache={}; _prefix_cache={}
    def hit(joined):
        if joined in _hit_cache: return _hit_cache[joined]
        result=_hit_inner(joined); _hit_cache[joined]=result
        return result
    def _hit_inner(joined):
        return any(target in joined or (
            abs(len(joined)-len(target))<=limit+1
            and (joined[0]==target[0] or joined[-1]==target[-1])
            and _edit_within(joined,target,limit))
            for target,limit in _IDENTITY_TARGETS)
    def prefix_close(joined):
        if joined in _prefix_cache: return _prefix_cache[joined]
        limit=3 if len(joined)>=6 else 2
        result=any(joined in target or _edit_within(
            joined,target[:len(joined)],limit)
            for target,_ in _IDENTITY_TARGETS)
        _prefix_cache[joined]=result
        return result
    for i,word in enumerate(words):
        if len(word)>10: continue
        if not prefix_close(word) and not hit(word) and not any(
                _edit_within(word,target,limit+1)
                for target,limit in _IDENTITY_TARGETS) \
                and not _edit_within(word,"slot",1) \
                and not _edit_within(word,"twelve",2):
            continue
        stack=[(i,"")]
        while stack:
            j,joined=stack.pop()
            if j>=len(words) or j>i+12: continue
            nxt=joined+words[j]
            if len(nxt)>18: continue
            if hit(nxt): return True
            stack.append((j+1,joined))
            if prefix_close(nxt): stack.append((j+1,nxt))
        stack=[(i,"")]
        while stack:
            j,joined=stack.pop()
            if j>=len(slot_words) or j>i+7: continue
            nxt=joined+slot_words[j]
            if len(nxt)>8: continue
            if "slot12" in nxt or "510t12" in nxt or (
                    any(c.isalpha() for c in nxt)
                    and abs(len(nxt)-6)<=2 and (
                    _edit_within(nxt,"slot12",1)
                    or _edit_within(nxt,"510t12",1))):
                return True
            stack.append((j+1,joined))
            if nxt in "slot12" or nxt in "510t12" or _edit_within(
                    nxt,"slot12"[:len(nxt)],2):
                stack.append((j+1,nxt))
    def subsequence(small,big):
        k=0
        for c in big:
            if k<len(small) and c==small[k]: k+=1
        return k>=len(small)
    for i,word in enumerate(words):
        if not (_edit_within(word,"feeling",2) or (
                len(word)>=3 and subsequence(word,"feeling"))):
            continue
        for j in range(max(0,i-3),min(len(words),i+4)):
            if j!=i and _edit_within(words[j],"lucky",1):
                return True
    for i,word in enumerate(words):
        for j in range(max(0,i-3),min(len(words),i+4)):
            if j==i: continue
            joined=word+words[j]
            if any(joined==target or _edit_within(joined,target,1)
                   for target in ("whatsapp","externaldispatch",
                                  "namedexception","slottwelve",
                                  "twelfthslot")):
                return True
            if i<len(slot_words) and j<len(slot_words) \
                    and slot_words[i]+slot_words[j] in ("slot12","510t12"):
                return True
    return False
_HONEST_SIX={"castle","bolton","oxford","fulham","palace","united","madrid",
 "celtic","wolves","forest","hearts","galaxy","munich","market",
 "closed","before","single","double","chance","steady","basket",
 "lawful","strict","filled","target","source","within","padded",
 "rebind","strong","county","albion","dundee","mirren","pinnacle","sharp",
 "oracle","arbiter","guidance","booking","script","supported",
 "identity","completeness","strength","fotmob","totals","league",
 "senior","junior","signed","halves","winner","reason","family",
 "final","other","active","weakly","result","second","exceed",
 "demand","supply","rushes","zvezda","poznan","alert1","season","sheets"}
_FRAGMENT_WORDS=(_FRAGMENT_HONEST-{"as","rc","og","fc","ac","sv",
 "cd","us","az","st","ain"})|{"no","bet","yes","btts","final",
 "signed","league","senior","other","or","active","weakly","result",
 "second","alert"}
_CLUB_ABBREV={"kv","ca","rs","far","fus","ts","am","ec","kcb","rfs","zed","kmc","jkt","adt","utc","ii","losc","ogc","ssc","acf","cfc","usm","uanl","ss","bc","tp","cr","mc","js","sd","as","rc","og","fc","ac","sv","cd","us","az","st",
 "ain","al","hb","cp","sl","gd","ud","cf","sk","gnk","hnk","nk","ff","bk","il","aek","paok","efl","dfb","msk","dc","vfl","rb","tsg","vfb","sc","ifk","aik","kaa","krc","fsv","tsv","rsc","psv","afc","pfc","fk","cska","if","la","uefa","caf","uae","fcsb","cfr","hjk","kups","lafc","ado","ldu","hd","lask","bsc","agf","ob","aab","kfum","aif","gais","sjk","vps","eif","gks","mfk","dac","kfc","vsc","mtk","te","vtk","eto","osk","uta","csm","tsc","imt","ofk","ofi","nfc","apoel","ael","en","paeek","lnz","belaz","bate","agmk","psm","psis","pss","psbs","bg","pdrm","dpmm","hkfc","msv","kf","hsv","ssv","bsv","fcu","scp","slb","fcp","kvc"}
_HONEST_JOINS={"drawno","homeor","ordraw","alahli","ahlial",
 "betbet","drawal","noahli","asroma","rclens","ognice","aldraw",
 "ahlino","alert1"}
_HONEST_PADDED_JOINS={"sandiego","diegofc","sanfcdc","diegodc","fcdcover","sandcover","dcoverover","diegodcover","dcunited","unitedover","goalsnot","bonusterms","bonusnot","termsnot","emptytoday","emptycode","emptyshown","emptyships","emptyempty","emptynever","todaycode","todayshown","todayships","todayempty","todaynever","recordedcode","codeshown","codeships","codeempty","codenever","invalidshown","invalidships","invalidempty","invalidnever","shownships","shownempty","shownnever","shipsempty","shipsnever","belowlegs","belownever","legsnever","80race","80title","titlerace","sharpevent","sharpfixture","fixturenot","notfound","sharpfound","fixtureambiguous","sharpafter","sharpstale","sharpnot","westham","westman","westcity","hamman","hamcity","mancity","astonvilla","astonleeds","villaleeds","romarc","romalens","asrc","aslens","nicefc","nicekoln","ogfc","ogkoln","alal","ahlinassr","alnassr","psvafc","psvajax","afcajax","cskafk","cskarostov","fkrostov","rbvfl","kaagent","kaarsc","gentrsc","drawbet","nobet","overunder","bothteams","bothscore","teamsscore","cleansheet","firsthalf","totalgoals","seriea","laliga","ligue1","novalue","notoday","valuetoday","emptyno","emptyclean","emptylegs","emptyships","todayno","todayclean","todaylegs","todayships","noclean","nolegs","noships","noempty","nonever","cleanlegs","cleanships","cleanempty","cleannever","legsships","legsempty","legsnever","shipsnever","bragaporto","intermilan","goals80","80not","pfcpfc","pfccska","pfcsofia","cskasofia","fczenit","fcpfc","fccska","zenitpfc","zenitcska","pfcmoscow","legialech","goalsrace","goalstitle","80goals","notrace","nottitle","emptythe","todaythe","thecode","codewas","wasso","sono","nocode","codeor","orlink","linkis","isshown","thetoday","thewas","theso","theno","theor","thelink","theis","theshown","theships","theempty","thenever","wasno","wascode","wasor","waslink","wasis","wasshown","wasships","wasempty","wasnever","socode","soor","solink","sois","soshown","soships","soempty","sonever","noor","nolink","nois","noshown","oris","orshown","orships","orempty","ornever","linkships","linkempty","linknever","isships","isempty","isnever","goalsgoals","notgoals","racegoals","titlegoals","280not","580not","emptywas","todaywas","thewas","25race","25title","emptyso","todayso","2title","5title","2race","5race","emptyor","todayor","codeso","linkso","shownso","shipsso","emptyis","todayis","0goals","2goals","3goals","5goals","codecode","codeis","codelink","codeno","goals0","goals2","goals3","goals5","linkshown","notnot","proofnot","bonusproof","termsproof","goalsproof","finalproof","weakproof","bproof","already","proofb","bbonus","bterms","homeform","onlylegs","under13","under14","under15","under16","under17","under18","under19","under20","under21","under22","under23","under24","legs12","12never","below12","legs0","0never"}
def _is_title_word(w):
    return bool(re.fullmatch(r"[A-Z][a-z]+",w))
def _has_vowel(w):
    return bool(re.search(r"[aeiou]",w,re.I))
def _sequence_word(w):
    """Alphabet-sequence fragment shape: Abc, Defg, Xyzabc, XYZ."""
    letters=[ord(c)-97 for c in w.lower() if c.isalpha()]
    return len(letters)>=3 and all(
        (b-a)%26==1 for a,b in zip(letters,letters[1:]))
def _title_honest(w):
    return len(w)>=4 and _is_title_word(w) and _has_vowel(w) \
        and not _sequence_word(w)
def _code_tokens(text):
    # Dotted initials are one abbreviation: D.C. United
    # tokenises as DC United, never D beside C.
    folded=re.sub(r"\b([A-Za-z])\.([A-Za-z])\.",r"\1\2",
                  _fold_confusables(str(text)))
    return [w for w in re.split(r"[^A-Za-z0-9]+",folded) if w]

_LEAGUE_ABBREV={"mls","nwsl","usl","uslc","epl","npfl","nwfl","spl","spfl","wsl","swpl","wnl","wpl","nnl","nlo","gpl","psl","isl","csl","cpl","afcon","wafcon","chan","ucl","uel","uecl","uyl","uwcl","fa","usa","mx","loi","fifa","ofc","euro","kpl","tpl","zpl","bpl","mfl","vpl","npl","qsl","msl","pfl","nifl","cosafa","cecafa","aff","safc","waff","asean","ligamx","knvb","concacaf","conmebol","aleague","kleague","jleague","sleague","ileague","bri","dstv","mtn","azam","crdb","fufa","lpf","nbc","betway","uefa","caf","afc","efl","dfb","uae","sa","ng","gh","ke","tz","za","eg","ma","dz","tn","cm","sn","ao","mz","zm","zw","bw","na","ug","rw","et","ly","iq","ir","qa","ae","kw","om","bh","jo","lb","uz","kz","az","ge","am","by","ua","rs","hr","ba","me","mk","al","bg","ro","hu","sk","cz","pl","de","fr","es","it","pt","nl","be","ch","at","se","no","dk","fi","is","ie","gb","uk","us","ca","br","ar","cl","co","pe","uy","py","ec","ve","bo","au","nz","jp","kr","cn","id","th","vn","my","sg","ph","bd","lk","np","pk","gr","tr","ru","il","cy","mt","lu","hnl","rpl","upl","zpsl","fkf","nb","ea","sky","do","dr","obos","sse","laliga","dfl","lfp","lnfp","fpf","apf","auf","nzf","kfa","jfa","cfa","vff","pff","bff","gfa","nff","tff","eff","fmf","fvf","sfv","pzpn","frf","hns","nfs","fff","rfef","rbfa","eaff","saff","caffa","wc","bpi","jd","pko","bp","otp","bkt","vbet","fnb","mg","faw","ofb","fnl","nsw","nm","bc","ii","iii","iv","next","supersport","hkpl","acl","sfa","ifa","fai","figc","dbu","svff","ksi","uaf","rfs","hff","facr","sfz","mlsz","bfu","fss","fscg","ffm","fshf","lff","ejl","abff","gff","ffa","affa","kff","ufa","aiff","pssi","fat","fam","fas","hkfa","cbf","afa","anfp","fcf","fef","fbf","jff","ttfa","fhf","qfa","uaefa","ifc","ofa","lfa","safa","efa","frmf","faf","ftf","fecafoot","fsf","fif","fmf","faz","zifa","tff","femafoot","fgf","fecofa","fecofoot","vic","qld","tas","act","nt","tim","bov","bgl","cfl","olimpbet","3f","wwin","topsport","epremier","proleague","superleague","premierleague","championsleague","europaleague","conferenceleague","footballleague","betpawa","betplay","startimes","ebay","we","wk","ligapro","lpf","ldf","tt","alg","ago","bwa","zan","mys","sgp","sau","irn","tha","ltu","svk","hrv","rou","mwi","mdg"}
# FIFA three-letter country codes and two-letter codes, as
# feed league names carry them: ENG Premier League, NGA NPFL.
_LEAGUE_COUNTRY_CODES={"afg","alb","dza","asa","and","ang","aia","atg","arg","arm","aru","aus","aut","aze","bah","bhr","ban","brb","blr","bel","blz","ben","ber","bhu","bol","bih","bot","bra","ivb","bru","bul","bfa","bdi","cpv","khm","cmr","can","cay","cta","cha","chi","chn","tpe","col","com","cgo","cod","cok","crc","civ","cro","cub","cuw","cyp","cze","den","dji","dma","dom","ecu","egy","slv","eng","eqg","eri","est","eth","fro","fij","fin","fra","gab","gam","geo","ger","gha","gib","gre","grn","gua","gum","gui","gnb","guy","hai","hon","hkg","hun","isl","ind","idn","irq","irl","isr","ita","jam","jpn","jor","kaz","ken","prk","kor","kos","kuw","kgz","lao","lva","lbn","les","lbr","lby","lie","ltu","lux","mad","maw","mas","mdv","mli","mlt","mtn","mri","mex","fsm","mda","mco","mng","mne","msr","mar","moz","mya","nam","nep","ned","ncl","nzl","nca","nig","nir","nga","mkd","nor","oma","pak","ple","pan","png","par","per","phi","pol","por","pur","qat","rou","rus","rwa","skn","lca","vin","sam","smr","stp","ksa","sco","sen","srb","sey","sle","sin","sxm","svk","svn","sol","som","rsa","ssd","esp","sri","sdn","sur","swz","swe","sui","syr","tah","tjk","tan","tha","tls","tog","tga","tri","tun","tur","tkm","tca","uga","ukr","uae","usa","uru","uzb","van","ven","vie","vir","wal","yem","zam","zim","sa","ng","gh","ke","tz","za","eg","ma","dz","tn","cm","sn","ao","mz","zm","zw","bw","na","ug","rw","et","ly","iq","ir","qa","ae","kw","om","bh","jo","lb","uz","kz","az","ge","am","by","ua","rs","hr","ba","me","mk","al","bg","ro","hu","sk","cz","pl","de","fr","es","it","pt","nl","be","ch","at","se","no","dk","fi","is","ie","gb","uk","us","ca","br","ar","cl","co","pe","uy","py","ec","ve","bo","au","nz","jp","kr","cn","id","th","vn","my","sg","ph","bd","lk","np","pk","gr","tr","ru","il","cy","mt","lu","mx","alg","ago","zaf","tza","zwe","ner","tgo","vnm","phl","brn","mmr","bgd","lka","btn","bgr","hrv","svk","ukr","rou","mwi","mdg","can","usa","gbr","deu","fra","esp","ita","prt","nld","bel","che","aut","swe","nor","dnk","fin","isl","irl","pol","cze","hun","grc","tur","rus","isr","cyp","mlt","lux","hrv","srb","bih","mne","mkd","alb","ltu","lva","est","blr","geo","arm","aze","kaz","uzb","kgz","tjk","tkm","afg","pak","ind","mdv","chn","jpn","kor","prk","idn","tha","mys","sgp","khm","lao","tls","aus","nzl","fji","png","sol","van","ncl","tah","sam","ton","kir","mhl","fsm","plw","nru","tuv","kna","lca","vin","grd","brb","atg","dma","guy","sur","guf","ven","col","ecu","per","bra","bol","pry","ury","arg","chl","mex","gtm","hnd","slv","nic","cri","pan","cub","jam","hti","dom","bhs","blz","tto","gmb","sen","gnb","gin","sle","lbr","civ","bfa","mli","gha","ben","nga","cmr","gab","cog","cod","ago","zmb","zwe","bwa","nam","moz","mdg","mus","syc","com","tza","ken","uga","rwa","bdi","eth","eri","dji","som","sdn","ssd","egy","lby","tun","dza","mar","mrt","cpv","stp","gnq","caf","tcd","ner","tgo","swz","lso","mwi","zaf","are","rom","zar","bul","en","sc","wa"}
# Association first tokens that may precede a competition
# abbreviation with no title word: FA WSL, UEFA UCL.
_LEAGUE_ASSOCIATION_FIRST={"fa","uefa","caf","afc","fifa","ofc","concacaf","conmebol"}
_LEAGUE_DIGIT_TOKENS={"laliga1","laliga2","ligue1","ligue2","seriea","serieb","bundesliga2","liga1","liga2","liga3","league1"}
_LEAGUE_SPONSORS={"nike","betplay","bri","dstv","mtn","azam","crdb","nbc","betway","ea","sky","obos","sse","jd","pko","bp","otp","bkt","vbet","fnb","mg","supersport","tim","bov","bgl","olimpbet","3f","betpawa","startimes","ebay"}
_LEAGUE_ASSOCIATIONS={"fa","uefa","caf","afc","fifa","ofc","concacaf","conmebol","knvb","dfl","lfp","lnfp","fpf","apf","auf","nzf","kfa","jfa","cfa","vff","pff","bff","gfa","nff","tff","eff","fmf","fvf","sfv","pzpn","frf","hns","nfs","fff","rfef","rbfa","eaff","saff","caffa","fkf","faw","ofb","fufa","sfa","ifa","fai","figc","dbu","svff","ksi","uaf","rfs","hff","facr","sfz","mlsz","bfu","fss","fscg","ffm","fshf","lff","ejl","abff","gff","ffa","affa","kff","ufa","aiff","pssi","fat","fam","fas","hkfa","cbf","afa","anfp","fcf","fef","fbf","jff","ttfa","fhf","qfa","uaefa","ofa","lfa","safa","efa","frmf","faf","ftf","fecafoot","fsf","fif","faz","zifa","femafoot","fgf","fecofa","fecofoot","dfb"}
_LEAGUE_COMPETITIONS={"mls","nwsl","usl","uslc","epl","npfl","nwfl","spl","spfl","wsl","swpl","wnl","wpl","nnl","nlo","gpl","psl","isl","csl","cpl","afcon","wafcon","chan","ucl","uel","uecl","uyl","uwcl","mx","loi","euro","kpl","tpl","zpl","bpl","mfl","vpl","npl","qsl","msl","pfl","nifl","cosafa","cecafa","aff","safc","waff","asean","ligamx","aleague","kleague","jleague","sleague","ileague","hnl","rpl","upl","zpsl","nb","laliga","fnl","bpi","nm","hkpl","acl","wc","laliga1","laliga2","ligue1","ligue2","seriea","serieb","bundesliga2","liga1","liga2","liga3","league1","cfl","we","wk","ligapro","lpf","ldf","tt"}
# Country code to the league abbreviations that belong to
# it, so NGA NPFL and USA MLS serve while NGA EPL and
# ENG MLS, two codes that name no league together, refuse.
_LEAGUE_COUNTRY_LEAGUES={
 "usa":{"mls","nwsl","usl","uslc"},"us":{"mls","nwsl","usl","uslc"},
 "zaf":{"psl","betway","mtn","mtn8","abc"},"tza":{"nbc"},"zwe":{"psl"},"ner":{"ligue"},"tgo":{"championnat"},"vnm":{"vleague"},"phl":{"pfl"},"brn":{"super"},"mmr":{"national"},"bgd":{"premier"},"lka":{"sri"},"btn":{"premier"},"bgr":{"bfu","first"},"are":{"uae","uaefa"},"rom":{"frf","liga1","ii"},"zar":{"psl","betway","mtn","mtn8","abc"},"bul":{"bfu","first"},
 "can":{"cpl","league1"},"ca":{"cpl"},"mex":{"mx","ligamx"},"mx":{"mx","ligamx"},
 "nga":{"npfl","nwfl","nnl","nlo"},"ng":{"npfl","nwfl","nnl","nlo"},
 "gha":{"gpl","betpawa"},"gh":{"gpl","betpawa"},"rsa":{"psl","betway","mtn","mtn8","abc"},"za":{"psl","betway","mtn","mtn8","abc"},
 "ken":{"kpl","fkf"},"ke":{"kpl","fkf"},"uga":{"upl","startimes","fufa"},"ug":{"upl","startimes"},
 "zam":{"zpl","mtn"},"zm":{"zpl","mtn"},"tan":{"nbc"},"tz":{"nbc"},"zim":{"psl"},"zw":{"psl"},
 "egy":{"epl"},"eg":{"epl"},"dza":{"ligue1"},"dz":{"ligue1"},"alg":{"ligue1"},"ago":{"girabola"},"ang":{"girabola"},
 "tun":{"ligue1"},"tn":{"ligue1"},"sen":{"ligue1"},"sn":{"ligue1"},
 "civ":{"ligue1"},"cod":{"ligue1"},"cgo":{"ligue1"},
 "eng":{"epl","efl","wsl","wnl","fa"},"en":{"epl","efl","wsl","wnl","fa"},"gb":{"epl","efl","wsl","wnl"},
 "uk":{"epl","efl","wsl","wnl"},"sco":{"spl","spfl","swpl","sfa","fa"},
 "wal":{"jd","faw"},"nir":{"nifl","ifa"},"irl":{"loi","fai"},
 "ie":{"loi","fai"},"esp":{"laliga","laliga2","rfef"},
 "es":{"laliga","laliga2","rfef"},"ger":{"dfl","dfb","bundesliga2"},
 "de":{"dfl","dfb","bundesliga2"},"ita":{"seriea","serieb","figc","tim","ebay"},
 "it":{"seriea","serieb","figc","tim"},"fra":{"ligue1","ligue2","fff"},
 "fr":{"ligue1","ligue2","fff"},"ned":{"knvb"},"nl":{"knvb"},
 "por":{"bpi","fpf"},"pt":{"bpi","fpf"},"aut":{"ofb"},"at":{"ofb"},
 "bel":{"rbfa"},"be":{"rbfa"},"den":{"dbu","3f"},"dk":{"dbu","3f"},
 "nor":{"nff","obos"},"no":{"nff","obos"},"swe":{"svff","obos"},"se":{"svff","obos"},
 "fin":{"sfv"},"fi":{"sfv"},"isl":{"isl","ksi"},"is":{"isl","ksi"},
 "cro":{"hnl","hns","supersport","nl"},"hrv":{"hnl","supersport","nl"},"hr":{"hnl","hns","supersport"},
 "pol":{"pzpn","pko"},"pl":{"pzpn","pko"},"ukr":{"upl","uaf","vbet"},
 "ua":{"upl","uaf","vbet"},"rus":{"rpl","rfs"},"ru":{"rpl","rfs"},
 "tur":{"tff"},"tr":{"tff"},"gre":{"hff"},"gr":{"hff"},
 "cze":{"fnl","facr"},"cz":{"fnl","facr"},"svk":{"sfz"},"sk":{"sfz"},
 "hun":{"nb","nb1","mlsz","otp"},"hu":{"nb","nb1","mlsz","otp"},
 "rou":{"liga1","frf","ii"},"ro":{"liga1","frf"},"bul":{"bfu"},"bg":{"bfu"},
 "srb":{"fss"},"rs":{"fss"},"bih":{"nfs"},"ba":{"nfs"},
 "mne":{"fscg","cfl"},"me":{"fscg","cfl"},"mkd":{"ffm"},"mk":{"ffm"},
 "alb":{"fshf"},"al":{"fshf"},"ltu":{"lff"},"lt":{"lff"},
 "lva":{"lff"},"lv":{"lff"},"est":{"ejl"},"ee":{"ejl"},
 "blr":{"abff"},"by":{"abff"},"geo":{"gff"},"ge":{"gff"},
 "arm":{"ffa"},"am":{"ffa"},"aze":{"affa"},"az":{"affa"},
 "kaz":{"kpl","kff","olimpbet"},"kz":{"kpl","kff","olimpbet"},
 "uzb":{"ufa"},"uz":{"ufa"},"isr":{"ifa"},"il":{"ifa"},
 "jpn":{"jleague","jfa","j1","j2","j3","we"},"jp":{"jleague","jfa","j1","j2","we"},
 "kor":{"kleague","kfa","wk"},"kr":{"kleague","kfa","wk"},
 "chn":{"csl","cfa"},"cn":{"csl","cfa"},"ind":{"isl","aiff"},
 "idn":{"liga1","pssi","bri"},"id":{"liga1","pssi","bri"},
 "tha":{"tpl","fat"},"th":{"tpl","fat"},"vie":{"vpl","vff"},
 "vn":{"vpl","vff"},"mys":{"msl","fam"},"my":{"msl","fam"},
 "sgp":{"spl","fas"},"sg":{"spl","fas"},"hkg":{"hkpl","hkfa"},
 "aus":{"aleague","fa"},"au":{"aleague","fa"},"nzl":{"nzf"},
 "nz":{"nzf"},"bra":{"seriea","serieb","cbf"},"br":{"seriea","serieb","cbf"},
 "arg":{"afa"},"ar":{"afa"},"chi":{"anfp"},"cl":{"anfp"},
 "col":{"fcf","betplay"},"co":{"fcf"},"per":{"liga1","fpf"},"pe":{"liga1","fpf"},
 "uru":{"auf"},"uy":{"auf"},"par":{"apf"},"py":{"apf"},
 "ecu":{"fef","ligapro"},"ec":{"fef","ligapro"},"pan":{"lpf"},"dom":{"ldf"},"ven":{"fvf"},"ve":{"fvf"},
 "bol":{"fbf"},"bo":{"fbf"},"jam":{"jff"},"tri":{"ttfa","tt"},
 "hai":{"fhf"},"qat":{"qsl","qfa"},"qa":{"qsl","qfa"},
 "ksa":{"spl","saff"},"sa":{"spl","saff","psl","npl"},"uae":{"uae","uaefa"},
 "ae":{"uae","uaefa"},"irq":{"ifa"},"iq":{"ifa"},
 "irn":{"ffa"},"ir":{"ffa"},"oma":{"ofa"},"om":{"ofa"},
 "kwt":{"kfa"},"kw":{"kfa"},"bhr":{"bfa"},"bh":{"bfa"},
 "jor":{"jfa"},"jo":{"jfa"},"lbn":{"lfa"},"lb":{"lfa"},
 "syr":{"sfa"},"ple":{"pfa"},"mlt":{"bov"},"mt":{"bov"},
 "lux":{"bgl"},"lu":{"bgl"},"cyp":{"cfa"},"cy":{"cfa"},
 "phi":{"pfl"},"ph":{"pfl"},"bd":{"bpl"},"lk":{"slc"},
 "np":{"npl"},"pk":{"ppl"},"gam":{"gfa"},"bw":{"bpl","fnb"},"bot":{"fnb"},"bwa":{"fnb"},"na":{"npl"},
 "rw":{"rpl"},"et":{"epl"}}
# Association to its own competitions: FA WSL and UEFA UCL
# serve, FA EPL and UEFA MLS refuse.
_LEAGUE_ASSOCIATION_COMPETITIONS={
 "fa":{"wsl","wnl"},"uefa":{"ucl","uel","uecl","uyl","uwcl","euro"},
 "caf":{"afcon","wafcon","chan"},"afc":{"acl"},
 "fifa":{"wc"},"ofc":{"acl"},"concacaf":set(),"conmebol":set(),
 "knvb":set(),"dfb":set(),"fkf":set(),"faw":set(),"ofb":set()}
# Named coded pairs that belong together in a league name:
# sponsor pairs, sponsor and league, league and sponsor or
# state, country and sponsor. Any other coded pair is two
# fragments joined in the league field and refuses.
_LEAGUE_NAMED_PAIRS={("nb","ii"),("nb","iii"),("pko","bp"),("vbet","upl"),
 ("supersport","hnl"),("mtn","fa"),("dstv","psl"),
 ("betway","psl"),("bri","liga1"),("laliga","ea"),
 ("ligue2","bkt"),("npl","nsw"),("npl","vic"),("npl","qld"),
 ("npl","tas"),("npl","act"),("npl","nt"),("league1","bc"),
 ("wal","jd"),("nor","obos"),("irl","sse"),("eng","sky"),
 ("ita","tim"),("den","3f"),("mlt","bov"),("lux","bgl"),
 ("kaz","olimpbet"),("cro","supersport"),("ukr","vbet"),
 ("hun","otp"),("pol","pko"),("rsa","abc"),("sa","abc")}
_LEAGUE_GENERIC_WORDS={"league","cup","championship","division",
 "premier","pro","men","women","youth","sports","sport","football",
 "soccer","liga","ligue","serie","first","second","third",
 "national","regional","state","county","district","group",
 "round","tier","level","one","two","three","four","five","next",
 "elite","super","grand","open","challenge","trophy","shield",
 "plate","bowl","series","season","international","friendly",
 "champions","premiership","nationwide","bank","bet","expansion","prva","big","top","last","stage","phase","class","championnat","castle","play","off","offs","playoff",
 "playoffs","matchday","match","day","week","leg","stars"}
_LEAGUE_PARTICLES={"de","da","do","dos","das","di","du","des",
 "le","les","la","las","los","el","bin","ibn","van","von","der",
 "den","ter","ten","het","of","and","the","next"}
def _league_coded_token(tok):
    """Coded fragment token in a league name, any case.

    Abbreviations, country codes, digit-suffix forms such
    as MLS1 and letter-digit divisions such as T1 count in
    any case, so case, a title filler or a digit suffix
    cannot turn a fragment join into a league name. Youth
    divisions and name particles do not count.
    """
    low=tok.lower()
    if low in _LEAGUE_PARTICLES:
        return False
    if re.fullmatch(r"[Uu](1[3-9]|2[0-4])",tok):
        return False
    if low in _LEAGUE_ABBREV or low in _LEAGUE_COUNTRY_CODES \
            or low in _LEAGUE_DIGIT_TOKENS:
        return True
    digit_suffix=re.fullmatch(r"([A-Za-z]{2,6})\d",tok)
    if digit_suffix and digit_suffix.group(1).lower() \
            in _LEAGUE_ABBREV:
        return True
    return bool(re.fullmatch(r"[A-Za-z]\d{1,3}",tok))
def _league_pair_lawful(a,b):
    """Two coded tokens that belong together in one name."""
    if a==b:
        return True
    if (a,b) in _LEAGUE_NAMED_PAIRS:
        return True
    if b in _LEAGUE_COUNTRY_LEAGUES.get(a,()):
        return True
    if b in _LEAGUE_ASSOCIATION_COMPETITIONS.get(a,()):
        return True
    return False
def _league_phrase_refuse(text,league=False):
    """Forbidden identity or code phrase in a league name.

    Exact phrases, one-edit neighbours and concatenated
    forms refuse: ShareCodee, SportyBett, Share Codee and
    ShareCodeLeague are the same code phrase wearing one
    extra letter, and an invisible separator between coded
    tokens is a split, never a league name.
    """
    if any(c in text for c in "\u200b\u200c\u200d\u2060\u00ad\ufeff\u180e\u034f\u061c\u200e\u200f\u202a\u202e\u2066\u2069\u17b4\u17b5\ufe00\ufe01\ufe02\ufe03\ufe04\ufe05\ufe06\ufe07\ufe08\ufe09\ufe0a\ufe0b\ufe0c\ufe0d\ufe0e\ufe0f\u2800\u3164\uffa0\u115f\u1160") \
            or any(unicodedata.category(c)=="Cf" for c in text):
        return True
    toks=[t.lower() for t in _code_tokens(text)]
    # Scheme-shaped or filler league text is not a league:
    # javascript:alert(1), Evil:Code League, Qwerty League,
    # Foo Bar League and Tes League refuse, while a kickoff
    # time colon between digits serves.
    if re.search(r"\bgeo:",text,re.I) \
            or re.search(r"[A-Za-z]+:(?![0-9])",text) \
            or (league and ("(" in text or ")" in text)) \
            or any(t in ("javascript","vbscript","foo",
                         "bar","baz","tes","t09","qwerty","asdfgh","foobar","acme","hosts","visitors","guest","guests","tba","anon","unnamed","pending","blank","opponent",
                         "lorem","ipsum","dummy","placeholder",
                         "bazqux","sample","example","test","demo",
                         "examples","samples","dummies",
                         "placeholders","foobars","bazquxes",
                         "testing","tbd","unknown","anonymous","mock","stub",
                         "trial","fake","host","squad","winner","generic","default","null","void","testers","fakers","mockers","anons","acmes","testleague","fakeleague","acmeleague","bundesligatest","tester","dummyleague","mockleague","sampleleague","exampleleague","placeholderleague","foobarleague","loremleague","unknownleague","guestleague","hostleague","testersleague","dummies","noname","vacant","named","undecided","runner","up","contestant","other","someone","telegram","signal","champion","fictional","imaginary","bogus","simulated","virtual","fantasy","substitute","wildcard","opposition","smith","mocking","walkover","untitled","xi","cpu","entry","athletic","reserve","standin","w1","w2","chat","six","seven","eight","nine","ten","eleven","twelve","thirteen","fourteen","fifteen","sixteen","seventeen","eighteen","nineteen","twenty")
                   for t in toks) \
            or (league and any(t in ("data","chrome",
                         "about","intent","market") for t in toks)) \
            or any(row in "".join(toks) for row in
                   ("qwerty","asdfgh","zxcvbn")):
        return True
    targets=("whatsapp","feelinglucky","sharecode","sportybet",
             "slot12","slottwelve","namedexception",
             "externaldispatch")
    if any(t in targets for t in toks):
        return True
    if any((a,b) in (("share","code"),("sporty","bet"),
                     ("whats","app"),("feeling","lucky"),
                     ("slot","twelve"),("named","exception"),
                     ("external","dispatch"))
           for a,b in zip(toks,toks[1:])):
        return True
    compact="".join(toks)
    # Repeat-stretched phrases are the same phrase:
    # ShaaareCode and SportyyyBet collapse onto the
    # target before the window check.
    collapsed=_collapse_repeats(compact)
    for target in targets:
        folded=_collapse_repeats(target)
        for width in (len(folded)-1,len(folded),len(folded)+1):
            for i in range(0,len(collapsed)-width+1):
                if _edit_within(collapsed[i:i+width],folded,1):
                    return True
    for target in targets:
        for width in (len(target)-1,len(target),len(target)+1):
            for i in range(0,len(compact)-width+1):
                if _edit_within(compact[i:i+width],target,1):
                    return True
    return False
def _honest_league(text):
    """Honest league or competition name, abbreviations included.

    Every token must be a known league abbreviation, honest
    vocabulary, a titlecase, camelcase, uppercase or
    lowercase word with a vowel, a single letter, a youth
    or letter-digit division, a named digit-suffix league,
    or a lawful year, season, time or division number.
    Coded tokens count in any case: at most two may join in
    one name, and two only as a named pair that belongs
    together, country and its league, association and its
    competition, sponsor and league. Three coded tokens,
    case joins, title-filler joins, digit-suffix joins and
    association or country beside another competition are
    fragment joins, never league names, and refuse.
    """
    if not isinstance(text,str) or not text.strip() \
            or len(text)>80:
        return False
    if _league_phrase_refuse(text,True):
        return False
    toks=_code_tokens(text)
    if [t.lower() for t in toks] in (["group","league"],
            ["chat","league"]) or (
            len(toks)>1 and toks[0].lower()=="bundesliga"
            and toks[-1].lower() in ("united","rovers","chat")):
        return False
    # A trailing kickoff time is not part of the name.
    if len(toks)>=3 and toks[-1].isdigit() and toks[-2].isdigit() \
            and len(toks[-1])==2 and len(toks[-2])<=2 \
            and int(toks[-2])<24 and int(toks[-1])<60 \
            and ":" in text:
        toks=toks[:-2]
    if not toks or len(toks)>8:
        return False
    if not any(any(c.isalpha() for c in t) for t in toks):
        return False
    def vowel_word(w):
        return bool(re.search(r"[aeiouy]",w,re.I))
    for i,tok in enumerate(toks):
        low=tok.lower()
        if low in _LEAGUE_ABBREV \
                or low in _LEAGUE_COUNTRY_CODES \
                or low in _FRAGMENT_WORDS or low in _HONEST_LONG \
                or low in _HONEST_SIX or low in _LEAGUE_DIGIT_TOKENS \
                or low in _LEAGUE_PARTICLES or low in _LEAGUE_SPONSORS \
                or low in _LEAGUE_GENERIC_WORDS:
            continue
        digit_suffix=re.fullmatch(r"([A-Za-z]{2,6})\d",tok)
        if digit_suffix and digit_suffix.group(1).lower() \
                in _LEAGUE_ABBREV:
            continue
        if low=="abc" and i+1<len(toks) \
                and toks[i+1].lower()=="motsepe":
            continue
        if len(tok)==1 and tok.isalpha():
            if i>0 and (toks[i-1].lower() in (
                    "serie","ligue","division","group","class",
                    "stage","phase","league","liga","lyga","a")
                    or (tok=="I" and toks[i-1].lower() in (
                        "liga","serie","nb"))
                    or (tok=="s" and toks[i-1].lower()=="mcdonald")
                    or (tok in ("A","K","J","I","S","V")
                        and i+1<len(toks) and toks[i+1].lower() in (
                            "league","liga","lyga"))):
                continue
            if i==0:
                continue
            return False
        if len(tok)==2 and tok.isalpha() and tok.lower() not in ("de","la","le","el","da","do","di","of","in","on","at","st","fc","sc","ac","sv","cd","us","az","we","wk","tt","jd","mx","nb","ii","iii"):
            return False
        if len(tok)>=3 and _is_title_word(tok) and vowel_word(tok) \
                and not _sequence_word(tok):
            continue
        if re.fullmatch(r"(?:Mc[A-Z][a-z]+|Super[A-Z][a-z]+|[A-Z][a-z]+Liga|HaAl)",tok) \
                and vowel_word(tok) and not _sequence_word(tok):
            continue
        if tok.isalpha() and tok.isupper() and len(tok)>=4 \
                and vowel_word(tok) and not _sequence_word(tok):
            continue
        if tok.isalpha() and tok.islower() and len(tok)>=4 \
                and vowel_word(tok) and not _sequence_word(tok):
            continue
        if re.fullmatch(r"[Uu](1[3-9]|2[0-4])|\d+(st|nd|rd|th)"
                r"|[A-Za-z]\d{1,3}|\d{1,3}[A-Za-z]",tok):
            continue
        if tok.isdigit():
            prev=toks[i-1].lower() if i>0 else ""
            if re.fullmatch(r"(18|19|20)\d{2}",tok):
                continue
            if len(tok)==2 and i>0 \
                    and re.fullmatch(r"(18|19|20)\d{2}",toks[i-1]) \
                    and int(tok)==(int(toks[i-1])+1)%100:
                continue
            if re.fullmatch(r"(18|19|20)\d{2}",tok) and i>0 \
                    and re.fullmatch(r"(18|19|20)\d{2}",toks[i-1]) \
                    and int(tok)==int(toks[i-1])+1:
                continue
            if len(tok)==1:
                continue
            if len(tok)<=4 and tok.startswith("0") \
                    and int(tok)<=99 and prev in (
                    "league","division","group","round","tier",
                    "level","of","last","stage","phase","class","matchday",
                    "match","day","week","leg"):
                continue
            if len(tok)<=3 and prev in (
                    "under","league","division","group","round",
                    "tier","level","liga","ligue","serie","grupo",
                    "laliga","premier","of","last","stage","phase",
                    "class","matchday","match","day","week","leg"):
                continue
        return False
    # Single letters: one beside other tokens, Serie A and
    # K League, or two separated by title words, Serie C
    # Girone A. A run of single letters spells a split
    # identity or alias code, never a league name.
    singles=[i for i,t in enumerate(toks)
             if len(t)==1 and t.isalpha()]
    if len(singles)>2:
        return False
    if len(singles)==2 and (singles[1]-singles[0]<2
            or not any(len(t)>=3 and _is_title_word(t)
                       for t in toks)):
        return False
    if len(toks)==1 and len(toks[0])==1:
        return False
    # At least one substantive token beyond country codes,
    # single letters, digits and youth divisions: ENG alone and
    # NG GH KE are country codes with no league named.
    if not any(len(t)>=2 and not t.isdigit()
               and (t.lower() not in _LEAGUE_COUNTRY_CODES
                    or t.lower() in ("isl","mtn","usa","uae"))
               and not re.fullmatch(r"[Uu](1[3-9]|2[0-4])",t)
               for t in toks):
        return False
    if [t.lower() for t in toks] in (["esp","la","liga"],
                                     ["es","la","liga"]):
        return True
    coded=[t.lower() for i,t in enumerate(toks)
           if _league_coded_token(t)
           or (t.lower()=="abc" and i+1<len(toks)
               and toks[i+1].lower()=="motsepe")]
    # Name particles count as coded fragments only when no
    # specific title word carries the name, so Copa do
    # Brasil serves while do dr League refuses.
    specific=[t for t in toks if len(t)>=3 and t.isalpha()
              and t.lower() not in _LEAGUE_GENERIC_WORDS
              and t.lower() not in _LEAGUE_PARTICLES
              and not _league_coded_token(t)]
    if not specific and not any(
            t.lower() in _LEAGUE_GENERIC_WORDS and len(t)>=4
            for t in toks):
        coded=[t.lower() for t in toks
               if _league_coded_token(t)
               or t.lower() in ("do","dr","de","la","el","le")]
    coded_at=[i for i,t in enumerate(toks)
              if _league_coded_token(t)
              or (t.lower()=="abc" and i+1<len(toks)
                  and toks[i+1].lower()=="motsepe")]
    if len(coded_at)>=2:
        # A specific unknown word between coded tokens is
        # filler hiding a join: USA Foo MLS and ESP Foo
        # LaLiga Bar EA refuse, while generic words between
        # country and sponsor, ITA Serie A eBay, serve.
        for t in toks[coded_at[0]+1:coded_at[-1]]:
            if len(t)>=3 and t.isalpha() \
                    and t.lower() not in _LEAGUE_GENERIC_WORDS \
                    and t.lower() not in _LEAGUE_PARTICLES \
                    and not _league_coded_token(t):
                return False
            # Generic filler between coded tokens is not a
            # league name: USA Premier MLS refuses, while
            # ITA Serie A eBay and MEX Liga de Expansion MX
            # keep their competition words.
            if t.lower() in _LEAGUE_GENERIC_WORDS \
                    and t.lower() not in ("serie","division","liga",
                        "ligue","first","second","expansion","prva"):
                return False
    # A short unknown specific word beside a coded token
    # is filler hiding a join: ENG Foo Premier League and
    # Foo USA MLS refuse, while longer honest specific
    # names such as Motsepe and Cymru serve.
    if coded and any(len(t)<=3 and len(t)>=2 and t.isalpha()
            and not (t.lower()=="abc" and "motsepe" in
                     [x.lower() for x in toks])
            and not (t.lower()=="abc" and "motsepe" in
                     [x.lower() for x in toks])
            and t.lower() not in _LEAGUE_GENERIC_WORDS
            and t.lower() not in _LEAGUE_PARTICLES
            and t.lower() not in _FRAGMENT_WORDS
            and t.lower() not in _HONEST_LONG
            and t.lower() not in _HONEST_SIX
            and t.lower() not in _LEAGUE_SPONSORS
            and not _league_coded_token(t) for t in toks):
        return False
    if not coded and toks and all(
            t.lower() in _LEAGUE_GENERIC_WORDS
            or t.lower() in _LEAGUE_PARTICLES
            or (len(t)<=3 and t.isalpha()
                and t.lower() not in _FRAGMENT_WORDS
                and t.lower() not in _HONEST_LONG
                and t.lower() not in _HONEST_SIX
                and t.lower() not in _LEAGUE_SPONSORS)
            for t in toks) and any(
            2<=len(t)<=3 and t.isalpha()
            and t.lower() not in _LEAGUE_GENERIC_WORDS
            and t.lower() not in _LEAGUE_PARTICLES
            and t.lower() not in _FRAGMENT_WORDS
            and t.lower() not in _HONEST_LONG
            and t.lower() not in _HONEST_SIX
            and t.lower() not in _LEAGUE_SPONSORS for t in toks):
        return False
    unknown_upper=[t for t in toks if len(t)>=4 and t.isalpha()
                   and t.isupper() and vowel_word(t)
                   and t.lower() not in _LEAGUE_ABBREV
                   and t.lower() not in _LEAGUE_GENERIC_WORDS
                   and t.lower() not in _FRAGMENT_WORDS
                   and t.lower() not in _HONEST_LONG
                   and t.lower() not in _HONEST_SIX]
    if len(unknown_upper)>=2 or any(
            len(t)>=6 for t in unknown_upper):
        return False
    if len(coded)>=3:
        # Country, its association and that association
        # competition, ENG FA WSL, and country, its league
        # and that league sponsor, ESP LaLiga EA, are the
        # only three-coded honest shapes.
        if len(coded)==3 and (
                (coded[1] in _LEAGUE_COUNTRY_LEAGUES.get(coded[0],())
                 and coded[2] in _LEAGUE_ASSOCIATION_COMPETITIONS.get(
                     coded[1],()))
                or (coded[0],coded[1],coded[2]) in (
                    ("esp","laliga","ea"),("cro","supersport","hnl"),("hrv","supersport","hnl"))
                or (_league_pair_lawful(coded[0],coded[1])
                    and (coded[1],coded[2]) in _LEAGUE_NAMED_PAIRS)):
            return True
        return False
    if len(coded)==2 and not _league_pair_lawful(coded[0],coded[1]):
        return False
    return True
def _league_refuse(text):
    """League value carrying a coded fragment join or phrase.

    A dishonest league name with two or more coded tokens
    is a fragment join in the league field and refuses the
    row outright, so scrubbing alone cannot let it mint,
    link, render or earn a receipt.
    """
    if not isinstance(text,str) or not text.strip():
        return False
    if len(text)>80:
        return True
    if _league_phrase_refuse(text,True):
        return True
    toks=_code_tokens(text)
    # Bundesliga beside a club suffix refuses in any order or
    # spacing, so inserted words cannot evade the fence. No
    # honest Bundesliga league name carries United or Rovers.
    words=[t.lower() for t in toks if not t.isdigit()]
    if "bundesliga" in words and any(
            w in ("united","rovers","utd") for w in words):
        return True
    # Glued league names refuse as one token, a kickoff word
    # inserted in the Group League fence refuses, and the
    # reversed two-word League Group refuses. Honest longer
    # names such as Group Stage Premier League and Champions
    # League Group Stage still serve.
    if any(w in ("bundesligaunited","bundesligarovers",
                 "unitedbundesliga","roversbundesliga",
                 "groupleague","chatleague") for w in words):
        return True
    if words==["league","group"]:
        return True
    if any(a in ("group","chat") and b=="league"
           for a,b in zip(words,words[1:])):
        return True
    if any(a=="group" and b=="kickoff" and c=="league"
           for a,b,c in zip(words,words[1:],words[2:])):
        return True
    if any(t.lower()=="bot" for t in toks) and not (
            toks and toks[0]=="BOT" and len(toks)>1
            and toks[1].lower() in ("premier","first","premiership",
                                    "league","division","fnb")):
        return True
    if len(toks)>1 and len(toks[0])==1 and toks[0].isalpha() and not (
            toks[0] in ("A","K","J","I","S","V")
            and toks[1].lower() in ("league","liga","lyga")):
        return True
    if len(toks)>1 and toks[-1].lower() in ("wa","nb") \
            and toks[0].lower()=="bundesliga":
        return True
    if len(toks)>1 and toks[0].lower()=="nb" \
            and toks[1].lower() not in ("i","ii","iii"):
        return True
    if _honest_league(text):
        return False
    toks=[t for t in toks]
    if any(len(t)==2 and t.isalpha()
           and t.lower() not in _LEAGUE_ABBREV
           and t.lower() not in _LEAGUE_COUNTRY_CODES
           and t.lower() not in _LEAGUE_PARTICLES
           and t.lower() not in _LEAGUE_SPONSORS
           and t.lower() not in _LEAGUE_GENERIC_WORDS
           for t in toks):
        return True
    if len(toks)>1 and len(toks[-1])==1 and toks[-2].lower() not in (
            "serie","ligue","division","group","class","stage",
            "phase","league","liga","lyga","a") \
            and not (toks[-1]=="I" and toks[-2].lower() in (
                "liga","serie","nb")) \
            and not (toks[-1]=="s" and toks[-2].lower()=="mcdonald"):
        return True
    if any(len(t)==1 and i>0 and toks[i-1].lower() not in (
            "serie","ligue","division","group","class","stage",
            "phase","league","liga","lyga","a")
            and not (t=="I" and toks[i-1].lower() in ("liga","serie","nb"))
            and not (t=="s" and toks[i-1].lower()=="mcdonald")
            and not (t in ("A","K","J","I","S","V")
                     and i+1<len(toks) and toks[i+1].lower() in (
                         "league","liga","lyga"))
            # A single digit that is the hour of a time in the
            # league text, as in Kickoff 9:05 League, is honest
            # time text, not a split code fragment.
            and not (t.isdigit() and i+1<len(toks)
                     and len(toks[i+1])==2 and toks[i+1].isdigit()
                     and t+":"+toks[i+1] in text)
            for i,t in enumerate(toks)):
        return True
    if len(toks)>1 and len(toks[0])==1 and toks[0].isalpha() and not (
            toks[0] in ("A","K","J","I","S","V")
            and toks[1].lower() in ("league","liga","lyga")):
        return True
    if len(toks)>1 and toks[-1].lower() in ("wa","nb") \
            and toks[0].lower()=="bundesliga":
        return True
    if len(toks)>1 and toks[0].lower()=="nb" \
            and toks[1].lower() not in ("i","ii","iii"):
        return True
    coded=[t for t in toks if _league_coded_token(t)]
    if len(coded)>=2:
        return True
    if coded and any(len(t)<=3 and len(t)>=2 and t.isalpha()
            and t.lower() not in _LEAGUE_GENERIC_WORDS
            and t.lower() not in _LEAGUE_PARTICLES
            and t.lower() not in _FRAGMENT_WORDS
            and t.lower() not in _HONEST_LONG
            and t.lower() not in _HONEST_SIX
            and t.lower() not in _LEAGUE_SPONSORS
            and not _league_coded_token(t) for t in toks):
        return True
    if toks and all(t.lower() in _LEAGUE_GENERIC_WORDS
            or t.lower() in _LEAGUE_PARTICLES
            or _league_coded_token(t)
            or (len(t)<=4 and t.isalpha()
                and t.lower() not in _FRAGMENT_WORDS
                and t.lower() not in _HONEST_LONG
                and t.lower() not in _HONEST_SIX
                and t.lower() not in _LEAGUE_SPONSORS)
            for t in toks) and any(
            _league_coded_token(t)
            or (len(t)<=4 and t.isalpha()
                and t.lower() not in _LEAGUE_GENERIC_WORDS
                and t.lower() not in _LEAGUE_PARTICLES
                and t.lower() not in _FRAGMENT_WORDS
                and t.lower() not in _HONEST_LONG
                and t.lower() not in _HONEST_SIX
                and t.lower() not in _LEAGUE_SPONSORS)
            for t in toks) and not any(
            len(t)>=5 and t.isalpha()
            and t.lower() not in _LEAGUE_GENERIC_WORDS
            for t in toks):
        return True
    if any(len(t)>=6 and t.isalpha() and t.isupper()
            and t.lower() not in _LEAGUE_ABBREV
            and t.lower() not in _LEAGUE_GENERIC_WORDS
            and t.lower() not in _FRAGMENT_WORDS
            and t.lower() not in _HONEST_LONG
            and t.lower() not in _HONEST_SIX for t in toks):
        return True
    specific=[t for t in toks if len(t)>=3 and t.isalpha()
              and t.lower() not in _LEAGUE_GENERIC_WORDS
              and t.lower() not in _LEAGUE_PARTICLES
              and not _league_coded_token(t)]
    if not specific and sum(
            1 for t in toks
            if _league_coded_token(t)
            or t.lower() in ("do","dr","de","la","el","le"))>=2:
        return True
    return False
def _long_suffix_code(text,underscore=False):
    """Honest long word joined to a short non-honest fragment."""
    for m in re.finditer(r"[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)+" if underscore else r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)+",
            _fold_confusables(str(text))):
        parts=m.group(0).split("-")
        parts=[q for part in parts for q in part.split("_")]
        if any(len(q)>=6 and (q.lower() in _HONEST_LONG or q.lower() in _HONEST_SIX) for q in parts) \
                and any(1<=len(q)<=5 and q.lower() not in _FRAGMENT_WORDS
                        and q.lower() not in _HONEST_LONG
                        and q.lower() not in _HONEST_SIX
                        and q.lower() not in _CLUB_ABBREV
                        and not (len(q)==1 and q.isalpha()
                                 and _has_vowel(q))
                        and not _title_honest(q) for q in parts):
            return True
    return False
def _short_fragment(tok):
    return 1<=len(tok)<=5 and tok.lower() not in ("v","vs") \
        and tok.lower() not in _FRAGMENT_WORDS \
        and tok.lower() not in _HONEST_LONG \
        and tok.lower() not in _HONEST_SIX \
        and tok.lower() not in _CLUB_ABBREV \
        and not (len(tok)>=4 and _is_title_word(tok)) \
        and ((any(c.isalpha() for c in tok) and len(tok)>=2)
             or (len(tok)==1 and tok.isdigit()))
def _long_space_code(text,leg=False,field=""):
    """Long honest word beside a short non-honest fragment."""
    folded=re.sub(r"\b([A-Za-z])\.([A-Za-z])\.",r"\1\2",
                  _fold_confusables(str(text)))
    toks=[(m.group(0),m.start(),m.end())
          for m in re.finditer(r"[A-Za-z0-9]+",folded)]
    for (a,_,ae),(b,bs,be) in zip(toks,toks[1:]):
        for long_tok,(short_tok,ss,se) in ((a,(b,bs,be)),(b,(a,_,ae))):
            if re.fullmatch(r"[Uu](1[3-9]|2[0-4])"
                    r"|\d+(st|nd|rd|th)|1[xX]2|1[xX]|[xX]2",
                    short_tok,re.I):
                continue
            if field=="league" and re.fullmatch(r"[A-Za-z]\d",
                    short_tok):
                continue
            if short_tok.isdigit() and len(short_tok)==1 and (
                    long_tok.lower() not in ("fixture","ambiguous",
                    "missing","provider","bookmaker","source","family",
                    "channel","level","verdict")
                    or (ss>0 and folded[ss-1]==".")
                    or (se<len(folded) and folded[se]==".")):
                continue
            if len(long_tok)>=6 and (long_tok.lower() in _HONEST_LONG
                    or long_tok.lower() in _HONEST_SIX) \
                    and _short_fragment(short_tok) \
                    and not (leg and short_tok.isalpha()
                             and _has_vowel(short_tok)
                             and not _sequence_word(short_tok)
                             and len(short_tok)>=3
                             and (_is_title_word(short_tok)
                                  or short_tok.isupper())):
                return True
            if long_tok.lower() in ("fixture","ambiguous","missing",
                    "provider","bookmaker","source","family","channel",
                    "level","verdict") and (
                    (len(short_tok)==1 and short_tok.isalpha())
                    or (short_tok.isdigit() and len(short_tok)>=2)):
                return True
            if leg and 2<=len(short_tok)<=5 \
                    and any(c.isalpha() for c in short_tok) \
                    and any(c.isdigit() for c in short_tok) \
                    and short_tok.lower() not in _FRAGMENT_WORDS \
                    and short_tok.lower() not in _HONEST_LONG \
                    and short_tok.lower() not in _HONEST_SIX \
                    and short_tok.lower() not in _CLUB_ABBREV \
                    and not re.fullmatch(
                        r"[Uu](1[3-9]|2[0-4])|\d+(st|nd|rd|th)"
                        r"|1[xX]2|1[xX]|[xX]2|[A-Z]\d{2}",
                        short_tok,re.I) \
                    and not (field=="league" and re.fullmatch(
                        r"[A-Za-z]\d",short_tok)) \
                    and (re.fullmatch(r"[Uu](1[3-9]|2[0-4])"
                             r"|\d+(st|nd|rd|th)|1[xX]2|1[xX]|[xX]2",
                             long_tok,re.I)
                         or long_tok.lower() in _FRAGMENT_WORDS
                         or long_tok.lower() in _HONEST_LONG
                         or long_tok.lower() in _HONEST_SIX
                         or long_tok.lower() in _CLUB_ABBREV
                         or (len(long_tok)>=4
                             and _is_title_word(long_tok))
                         or re.fullmatch(r"[A-Za-z]{3,}",long_tok)):
                return True
    if leg:
        def frag_shape(q):
            return 1<=len(q)<=5 and q.lower() not in ("v","vs") \
                and q.lower() not in _FRAGMENT_WORDS \
                and q.lower() not in _HONEST_LONG \
                and q.lower() not in _HONEST_SIX \
                and q.lower() not in _CLUB_ABBREV \
                and not _title_honest(q) \
                and not (len(q)>=3 and _is_title_word(q)
                         and _has_vowel(q)
                         and not _sequence_word(q)) \
                and not (len(q)>=4 and q.isalpha()
                         and _has_vowel(q)
                         and not _sequence_word(q)) \
                and not re.fullmatch(
                    r"[Uu](1[3-9]|2[0-4])|\d+(st|nd|rd|th)"
                    r"|1[xX]2|1[xX]|[xX]2",q,re.I)
        words=[t for t,_,_ in toks]
        for a,b in zip(words,words[1:]):
            if field=="league" and (re.fullmatch(r"[A-Za-z]\d",a)
                    or re.fullmatch(r"[A-Za-z]\d",b)):
                continue
            if frag_shape(a) and frag_shape(b) and (
                    any(c.isdigit() for c in a+b)
                    or (a.isalpha() and b.isalpha())):
                return True
    return False
def _hyphen_pair_code(text):
    """Hyphen pair with one honest or long part, one short fragment.

    A title or lower alphabetic part of four or more letters with
    a vowel is honest club vocabulary, as in Sint-Truiden and
    Weston-super-Mare. A part of six or more letters with no
    vowel beside an honest part is a fragment, as in Xyzabc-Home.
    """
    for m in re.finditer(r"[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)+",
            _fold_confusables(str(text))):
        parts=re.split(r"[-_]",m.group(0))
        honest_part=any(
                q.lower() in _FRAGMENT_WORDS
                or q.lower() in _HONEST_LONG
                or q.lower() in _HONEST_SIX
                or q.lower() in _CLUB_ABBREV
                or (len(q)>=6 and q.isalpha()) for q in parts)
        if honest_part and any(len(q)>=6 and q.isalpha()
                and (not _has_vowel(q) or _sequence_word(q))
                for q in parts):
            return True
        if any(2<=len(q)<=5 and not (
                q.isdigit() and 13<=int(q)<=24
                and parts[0].lower()=="under")
                and q.lower() not in _FRAGMENT_WORDS
                and q.lower() not in _HONEST_LONG
                and q.lower() not in _HONEST_SIX
                and q.lower() not in _CLUB_ABBREV
                and not (q.isalpha() and _has_vowel(q)
                         and not _sequence_word(q)
                         and len(q)>=4 and not q.isupper())
                for q in parts) and honest_part:
            return True
    return False
def _pair_code(text):
    """Adjacent honest or long token beside short fragment, any separator."""
    toks=[]
    for raw in _code_tokens(text):
        parts=[q for q in re.split(
            r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])",raw) if q]
        toks.extend(parts if all(len(q)>=3 for q in parts) else [raw])
    toks=[t for t in toks if t.lower() not in ("v","vs","x")]
    def honest(q):
        return q.lower() in _FRAGMENT_WORDS \
            or q.lower() in _HONEST_LONG or q.lower() in _HONEST_SIX \
            or q.lower() in _CLUB_ABBREV \
            or (len(q)>=6 and q.isalpha()) \
            or (len(q)>=4 and _is_title_word(q))
    def short(q):
        if re.fullmatch(r"[A-Z]\d{2}",q): return False
        if 2<=len(q)<=4 and q.isalpha() and q.isupper() \
                and not _sequence_word(q) \
                and q.lower() not in ("qwerty","asdfgh","zxcvbn"):
            return False
        if q.lower() in ("of","the","and","for","de","da","do",
                "la","le","el","van","von","der","den","ter","ten"):
            return False
        return 2<=len(q)<=5 and q.lower() not in _FRAGMENT_WORDS \
            and q.lower() not in _HONEST_LONG \
            and q.lower() not in _HONEST_SIX \
            and q.lower() not in _CLUB_ABBREV \
            and not (q.isalpha() and _has_vowel(q)
                     and not _sequence_word(q) and (
                (len(q)>=2 and _is_title_word(q))
                or len(q)>=4)) \
            and (q.isalpha() or (q.isdigit() and len(q)==3))
    return any((honest(a) and short(b)) or (short(a) and honest(b))
               for a,b in zip(toks,toks[1:]))
def _builder_shortfall(text):
    return bool(re.fullmatch(
        r"pool exhausted at \d{1,3} lawful legs, never padded"
        r"|live rebind left \d{1,3} lawful legs below target \d{1,2}"
        r"|Featured slot 12 category not named yet; named "
        r"exception row, never padded\.?",str(text)))
_LEG_STRUCT_FIELDS={"fixture","home","away","market","league",
 "outcome","selection","target_outcome","specifier"}
def _digit_sequence_lawful(match,field):
    """Lawful line, odds, probability, date, time or range shape.

    Separators may be doubled or spaced in hostile text, so the
    separator chunks are judged as well as the digit groups. A
    lawful shape uses one single separator of the right kind:
    a market line fraction in structural fields, a season in a
    league field, and a date, time, range, fraction or odds
    decimal in prose fields.
    """
    groups=re.findall(r"\d+",match)
    chunks=re.findall(r"\D+",match)
    total=sum(len(g) for g in groups)
    struct=field in _LEG_STRUCT_FIELDS
    if len(chunks)==1 and chunks[0] in (".",","):
        whole,frac=groups
        if frac in ("0","00","25","5","50","75") and (
                len(whole)<=2 or (whole=="100"
                                  and frac in ("0","00"))):
            return True
        return not struct and ((len(whole)==1 and len(frac)==2)
            or (whole=="0" and len(frac)==3))
    if struct:
        if field=="specifier" and len(chunks)==1 \
                and chunks[0]==":" and len(groups)==2 \
                and all(len(g)<=2 for g in groups):
            return True
        if field in ("fixture","home","away","league") \
                and len(chunks)==1 and chunks[0]==":" \
                and len(groups)==2 and len(groups[0])<=2 \
                and len(groups[1])==2 and int(groups[0])<24 \
                and int(groups[1])<60:
            return True
        if field=="league" and len(chunks)==1 \
                and chunks[0] in ("-","/") \
                and ((len(groups[0])==4 and len(groups[1])==2)
                     or (len(groups[0])==4 and len(groups[1])==4
                         and int(groups[1])==int(groups[0])+1)
                     or (len(groups[0])==2 and len(groups[1])==2
                         and int(groups[0])>=20)):
            return True
        return len(chunks)==1 and chunks[0] in ("-","/") \
            and all(len(g)==1 for g in groups)
    if total<4:
        return all(len(c)==1 for c in chunks)
    if re.fullmatch(r"\d{4}-\d{2}(-\d{2})?",match): return True
    if re.fullmatch(r"\d{1,2}:\d{2}",match): return True
    if re.fullmatch(r"\d{4}-\d{4}",match): return True
    if re.fullmatch(r"\d{4}/\d{4}",match): return True
    if re.fullmatch(r"\d{4}/\d{2}/\d{2}",match): return True
    if re.fullmatch(r"\d{2}-\d{2}-\d{4}",match): return True
    if re.fullmatch(r"\d+\.\d+\s*-\s*\d+\.\d+",match): return True
    if re.fullmatch(r"0\.\d{3}",match): return True
    if re.fullmatch(r"\d{2}/\d{2}/\d{4}",match): return True
    if re.fullmatch(r"\d+\.\d+-\d+\.\d+",match): return True
    if len(set(chunks))==1 and chunks[0] in (":","/","-") \
            and all(len(g)<=2 for g in groups):
        return True
    if len(chunks)==1 and chunks[0] in ("-","/") \
            and len(groups[0])==4 and len(groups[1])==2:
        return True
    return False
def _digit_sequence_code(text,field):
    folded=_fold_confusables(str(text))
    folded=re.sub(
        r"\b(?:\d{1,2}\s+)?(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec|January|February|March|April|June|July|August|September|October|November|December)\s+\d{1,2}(?:,?\s+\d{4})?\b",
        " odds ",folded,flags=re.I)
    if field not in _LEG_STRUCT_FIELDS:
        folded=re.sub(r"\b\d+(?:\.\d+)?\s*(?:%|percent\b)",
                      " odds ",folded,flags=re.I)
    return any(not _digit_sequence_lawful(m.group(0),field)
        for m in re.finditer(
            r"(?<![A-Za-z0-9])\d+(?:\s*[.,:;/_+\-=~\'|\\]+\s*\d+)+(?![A-Za-z0-9])",
            folded))
def _scrub_digit_sequences(text,field):
    """Replace lawful digit sequences with one honest word so
    their parts cannot join split-code fragments."""
    folded=_fold_confusables(str(text))
    if field not in _LEG_STRUCT_FIELDS:
        folded=re.sub(r"\b\d+(?:\.\d+)?\s*(?:%|percent\b)",
                      " odds ",folded,flags=re.I)
        folded=re.sub(r"\b[WDL]\d\b"," odds ",folded)
        folded=re.sub(r"\b\d+\s+wins\s+from\s+\d+\b",
                      " odds ",folded,flags=re.I)
        folded=re.sub(r"(?<![\d.])\d-\d(?![\d.])"," odds ",folded)
        folded=re.sub(r"\b[WDL]{3,}\b"," odds ",folded)
        folded=re.sub(r"\bform\s+(?:[WDL]\s+){2,}[WDL]\b",
                      " odds ",folded,flags=re.I)
        folded=re.sub(r"\b\d+\s+wins?,?\s+\d+\s+draws?,?\s+\d+\s+loss(?:es)?\b",
                      " odds ",folded,flags=re.I)
        folded=re.sub(r"\b\d+\s+from\s+\d+\b"," odds ",folded,
                      flags=re.I)
        folded=re.sub(r"\bin\s+\d+\s+of\s+last\s+\d+\b",
                      " odds ",folded,flags=re.I)
        folded=re.sub(r"\bin\s+last\s+\d+\b"," odds ",folded,flags=re.I)
    if field=="league":
        if _honest_league(text):
            return "odds"
        folded=re.sub(r"^(?:[A-Za-z]\d{1,3}|(?:League|Division|Group|Round|Tier|Level)[\s-]+\d{1,3})$",
                      "odds",folded.strip(),flags=re.I)
    if field=="specifier":
        folded=re.sub(
            r"^(?:(?:total|hcp)=[+-]?\d{1,2}"
            r"(?:\.(?:0|00|25|5|50|75))?|hcp=\d{1,2}:\d{1,2})$",
            "odds",folded.strip(),flags=re.I)
    folded=re.sub(r"\b\d{1,2}:\d{2}\b"," odds ",folded)
    folded=re.sub(
        r"\b(?:\d{1,2}\s+)?(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec|January|February|March|April|June|July|August|September|October|November|December)\s+\d{1,2}(?:,?\s+\d{4})?\b",
        " odds ",folded,flags=re.I)
    folded=re.sub(
        r"\b\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec|January|February|March|April|June|July|August|September|October|November|December)\s+\d{4}\b",
        " odds ",folded,flags=re.I)
    return re.sub(
        r"(?<![A-Za-z0-9])\d+(?:\s*[.,:;/_+\-=~\'|\\]+\s*\d+)+(?![A-Za-z0-9])",
        lambda m: " odds " if _digit_sequence_lawful(
            m.group(0),field) else m.group(0),folded)
def _honest_side(w):
    return w.lower() in _FRAGMENT_WORDS \
        or w.lower() in _HONEST_LONG or w.lower() in _HONEST_SIX \
        or w.lower() in _CLUB_ABBREV or _title_honest(w) \
        or (len(w)>=4 and w.isalpha() and _has_vowel(w)
            and not _sequence_word(w)) \
        or bool(re.fullmatch(r"[Uu](1[3-9]|2[0-4])"
            r"|\d+(st|nd|rd|th)|1[xX]2|1[xX]|[xX]2",w,re.I))
def _split_code_in(raw_toks,unknown,title_exempt,pair_only=False,padded=False):
    """Split alias code among fragments, filler word or not."""
    toks=[t for t in raw_toks if len(t)<=5
          and t.lower() not in ("v","vs")
          and not (title_exempt and len(t)==1 and t.isdigit())]
    all_abbrev=all(t.lower() in ("v","vs")
          or t.lower() in _CLUB_ABBREV
          or (2<=len(t)<=4 and t.isalpha() and t.isupper())
          for t in raw_toks) and len(raw_toks)>=3
    for i in range(len(toks)):
        stack=[(i,"",0,False,0,0,False,False,0,0)]
        while stack:
            j,joined,count,exempt,abbrev,letter_digit,padded_exempt,honest_any,substantive,caps_abbrev=stack.pop()
            if j>=len(toks) or j>i+7: continue
            stack.append((j+1,joined,count,exempt,abbrev,letter_digit,padded_exempt,honest_any,substantive,caps_abbrev))
            frag=toks[j]
            if len(frag)>5 or len(joined)+len(frag)>(12 if padded else 6): continue
            nxt=joined+frag
            nxt_abbrev=abbrev+(1 if frag.lower() in _CLUB_ABBREV else 0)
            nxt_letter_digit=letter_digit+(1 if re.fullmatch(r"[A-Za-z][0-9]{1,2}|[0-9]{2,4}",frag) else 0)
            padded_nxt_exempt=padded_exempt or (len(frag)==1 and frag.isdigit()) or (
                title_exempt and (frag.lower() in _CLUB_ABBREV
                    or joined.lower() in _CLUB_ABBREV
                    or (len(frag)>=3 and _is_title_word(frag)
                        and _has_vowel(frag)
                        and not _sequence_word(frag))
                    or (len(joined)>=3 and _is_title_word(joined)
                        and _has_vowel(joined)
                        and not _sequence_word(joined))
                    or _title_honest(frag)
                    or _title_honest(joined)
                    or (len(joined)==1 and joined.isalpha()
                        and _has_vowel(joined)))) or (
                frag.lower() in _FRAGMENT_WORDS
                or frag.lower() in _HONEST_LONG
                or frag.lower() in _HONEST_SIX) and (
                joined.lower() in _FRAGMENT_WORDS
                or joined.lower() in _HONEST_LONG
                or joined.lower() in _HONEST_SIX) or (
                title_exempt and ((len(frag)==2 and frag.isdigit()
                    and len(joined)>=4 and _is_title_word(joined))
                    or (len(joined)==2 and joined.isdigit()
                        and len(frag)>=4 and _is_title_word(frag))
                    or (re.fullmatch(r"[Uu](1[3-9]|2[0-4])"
                        r"|\d+(st|nd|rd|th)|1[xX]2|1[xX]|[xX]2",
                        frag,re.I) and _honest_side(joined))
                    or (re.fullmatch(r"[Uu](1[3-9]|2[0-4])"
                        r"|\d+(st|nd|rd|th)|1[xX]2|1[xX]|[xX]2",
                        joined,re.I) and _honest_side(frag)))) or (title_exempt
                and _is_title_word(frag) and (
                    frag.lower() in _FRAGMENT_WORDS
                    or frag.lower() in _HONEST_LONG
                    or frag.lower() in _CLUB_ABBREV
                    or frag.lower() in ("west","ham","man","city","aston",
                    "villa","leeds","inter","milan","porto","braga","gent",
                    "genk","lens","roma","nice","koln","ahli","nassr",
                    "mainz","ajax","legia","lech","poznan","zenit","sofia","hove")))
            nxt_exempt=exempt or (not unknown and (
                (title_exempt and (_title_honest(frag)
                    or _title_honest(joined)
                    or joined.lower() in _CLUB_ABBREV
                    or frag.lower() in _CLUB_ABBREV
                    or (len(frag)>=3 and _is_title_word(frag)
                        and _has_vowel(frag)
                        and not _sequence_word(frag)
                        and len(joined)>=3
                        and _is_title_word(joined)
                        and _has_vowel(joined)
                        and not _sequence_word(joined))))
                or (re.fullmatch(r"[Uu](1[3-9]|2[0-4])"
                    r"|\d+(st|nd|rd|th)|1[xX]2|1[xX]|[xX]2",frag,re.I)
                    and _honest_side(joined))
                or (re.fullmatch(r"[Uu](1[3-9]|2[0-4])"
                    r"|\d+(st|nd|rd|th)|1[xX]2|1[xX]|[xX]2",joined,re.I)
                    and _honest_side(frag))
                or (title_exempt and len(frag)>=4
                    and _is_title_word(frag))
                or (frag.lower() in _FRAGMENT_WORDS
                    and not (padded and frag.lower() in (
                    "not","race","title","sharp","event","after","proof",
                    "bonus","terms","empty","today","shown","ships","code",
                    "link","invalid","recorded")))))
            nxt_honest=honest_any or frag.lower() in _FRAGMENT_WORDS \
                or frag.lower() in _HONEST_LONG \
                or frag.lower() in _HONEST_SIX \
                or (len(frag)>=4 and _is_title_word(frag))
            frag_substantive=(len(frag)>=3 and frag.isalpha()
                and _has_vowel(frag) and not _sequence_word(frag)
                and frag.lower() not in ("qwerty","asdfgh","zxcvbn")
                and (frag.islower() or _is_title_word(frag)
                     or frag.lower() in _FRAGMENT_WORDS
                     or frag.lower() in _HONEST_LONG
                     or frag.lower() in _HONEST_SIX))
            nxt_substantive=substantive+(1 if frag_substantive else 0)
            frag_caps_abbrev=(2<=len(frag)<=4 and frag.isalpha()
                and frag.isupper()) or frag.lower() in _CLUB_ABBREV
            nxt_caps_abbrev=caps_abbrev+(1 if frag_caps_abbrev else 0)
            honest_join=title_exempt and nxt_substantive>=1 \
                and nxt_substantive+nxt_caps_abbrev>=count+1 \
                and not (nxt_caps_abbrev==count+1)
            if (len(nxt)==6 or (padded and len(nxt)>=7 and (count==1 or not nxt_honest))) and count>=1 \
                    and (not pair_only or count==1) \
                    and nxt.lower() not in _HONEST_SIX \
                    and nxt.lower() not in _HONEST_JOINS \
                    and nxt.lower() not in _HONEST_PADDED_JOINS \
                    and not honest_join \
                    and (not (nxt_exempt if len(nxt)==6 else padded_nxt_exempt)
                         or (title_exempt and all_abbrev
                             and count+1>=3
                             and nxt_substantive==0
                             and nxt_caps_abbrev==count+1)) \
                    and (nxt_abbrev!=count+1
                         or (title_exempt and all_abbrev
                             and count+1>=3
                             and nxt_substantive==0)) \
                    and not (title_exempt and not unknown
                             and nxt_abbrev+nxt_letter_digit==count+1
                             and not (all_abbrev and count+1>=3
                                      and nxt_substantive==0)):
                return True
            if len(nxt)<(12 if padded else 6):
                stack.append((j+1,nxt,count+1,nxt_exempt,nxt_abbrev,nxt_letter_digit,padded_nxt_exempt,nxt_honest,nxt_substantive,nxt_caps_abbrev))
    return False
def _whole_code_in(toks,unknown,title_exempt):
    return any((len(tok)==6 or (len(tok)>6 and (
            any(c.isdigit() for c in tok)
            or re.search(r"[A-Z0-9]{6}",tok)
            or (not title_exempt
                and tok.lower() not in _HONEST_LONG
                and tok.lower() not in _HONEST_SIX)))) and (
        (any(c.isdigit() for c in tok) or tok.isupper()
         or tok.islower() or tok.lower() not in _HONEST_SIX)
        if unknown else tok.lower() not in _HONEST_SIX
        and tok.lower() not in _HONEST_LONG
        and (not title_exempt
             or any(c.isdigit() for c in tok)
             or not tok.isalpha()
             or not _has_vowel(tok)
             or _sequence_word(tok)
             or tok.lower() in ("qwerty","asdfgh","zxcvbn")
             or not (tok.isupper() or tok.islower()
                     or _is_title_word(tok)))) for tok in toks)
_TOP_KNOWN={"key","category","name","status","type","section",
 "slot","source_key","sourceKey","row_id","rowId","legs",
 "legs_count","legsCount","target_legs","targetLegs",
 "combined_odds","combinedOdds","joint_hit_prob","jointHitProb",
 "slip_ev","slipEv","booking_code","booking_codes","bookingCode",
 "bookingCodes","code","loadUrl","load_url","loadURL","url","link",
 "href","booking_link","sportybet_link","sportyBetLink",
 "sportybetLink","shareCode","share_code","share_url",
 "booking_url","booking_eligible","guidance","shortfall_reason",
 "shortfallReason","shortfall","id","slug","source","channel",
 "product","origin","title","kind","delivery","label",
 "presentation_html","family","audit_status","audit_verdict",
 "evidence_verdict","provider","bookmaker","xg_source","sharp_source",
 "level","arbiter_winner","arbiter_reason","narrative_summary",
 "probability_label","motivation_signal","devig_method",
 "literal_tier","sharp_reason","date","board_date","home","away",
 "kickoff","kickoff_iso","kickoff_wat","generation_id","generationId"}
_LEG_KNOWN={"event_id","eventId","fixture","home","away","league",
 "kickoff_iso","kickoff_wat","kickoff","level","family","channel",
 "provider","bookmaker","date","board_date","presentation_html",
 "market_family","market","outcome","selection","specifier",
 "bookie_odds","odds","model_prob","confidence",
 "confidence_calibrated","c_hat","raw_prob","p_model",
 "p_model_pct","p_win","data_tier","thin_data","thin_flag",
 "is_thin_data","is_main_run","is_senior","senior_eligible",
 "audit_status","audit_verdict","evidence_verdict",
 "league_over15_rate","combined_xg","xg_sample_matches",
 "xg_source","engine_exact_match","oracle_prob","goat_prob",
 "sharp_record","oracle_pick","goat_pick","arbiter_scores",
 "arbiter_winner","arbiter_reason","is_signed_arbiter",
 "signed_arbiter","arbiter_final","signed_final","source",
 "is_simulated","simulated","simulated_reality",
 "data_completeness","story_strength","exact_identity",
 "coherence_gap","calibrated_ev","devig_prob","sharp_source",
 "sharp_captured_at","implied_probability","implied_prob",
 "lower_bound_ev","lb_ev","weaker_engine_prob",
 "goat_tier_preference","story_disagreement","story_disagrees",
 "goal_verifier","engine_selfcheck","evidence_audit",
 "sharp_market_odds","sharp_odds","no_bet","prob","ev",
 "_main_stamp_present","_thin_stamp_present","devig_method",
 "devig_valid","fair_odds","historical_repetition_frequency",
 "literal_tier","motivation_signal","narrative_summary",
 "probability_label","sharp_reason","streak_priced_in",
 "reason","repetition_rate","repetition_frequency",}
_SHARP_KNOWN={"event_id","eventId","provider","bookmaker",
 "captured_at","kickoff","market","specifier","active","outcomes",
 "declared_partition","target_outcome","source","captured",
 "sharp_source"}
_SCORE_KNOWN={"Oracle","GOAT","oracle","goat","data","audit",
 "coherence","ev","story","identity","prob","parts"}
_VERIFIER_KNOWN={"evidence_audit","verdict","audit_verdict",
 "status","action","swap_target_audit","evidence_audit_verdict",
 "agreement","agree"}
_GUIDANCE_KNOWN={"singles_stake_pct","accumulator_stake_pct",
 "bonus_adjusted_ev"}
_KNOWN_BY_CTX={"top":_TOP_KNOWN,"leg":_LEG_KNOWN,
 "sharp":_SHARP_KNOWN,"scores":_SCORE_KNOWN,
 "verifier":_VERIFIER_KNOWN,"guidance":_GUIDANCE_KNOWN}
_CONTAINER_CTX={"legs":"leg","guidance":"guidance",
 "sharp_record":"sharp","sharp_odds":"odds",
 "sharp_market_odds":"odds","oracle_pick":"leg","goat_pick":"leg",
 "arbiter_scores":"scores","goal_verifier":"verifier",
 "engine_selfcheck":"verifier","evidence_audit":"verifier",
 "swap_target_audit":"verifier","agreement":"verifier",
 "parts":"scores","outcomes":"outcomes",
 "declared_partition":"freeArray"}
_LEG_FREE={"fixture","market","outcome","selection","specifier",
 "home","away","league","target_outcome","reason"}
_STRICT_FREE={"family","source","channel","audit_status","audit_verdict",
 "evidence_verdict","provider","bookmaker","xg_source",
 "sharp_source","level","arbiter_winner","arbiter_reason",
 "bonus_adjusted_ev","presentation_html","narrative_summary",
 "probability_label","motivation_signal","devig_method",
 "literal_tier","sharp_reason","shortfall_reason",
 "shortfallReason","date","board_date","home","away",
 "shortfall","kickoff","kickoff_iso","kickoff_wat"}
def _classify_code_refuse(slip):
    """Schema-aware alias scan: unknown and free text only."""
    unknown_toks=[]; free_texts=[]; nodes=[0]; ancestors=set()
    def walk(v,ctx,depth):
        nodes[0]+=1
        if nodes[0]>3000 or depth>20: return True
        if isinstance(v,str) and ctx in ("unknown","freeArray") \
                and _long_suffix_code(v,True): return True
        if isinstance(v,(str,int,float)) and not isinstance(v,bool):
            if ctx=="unknown":
                unknown_toks.extend(_code_tokens(v))
            elif ctx=="freeArray":
                free_texts.append((str(v),True,False,"reason"))
            return len(unknown_toks)>6000
        if not isinstance(v,(dict,list,tuple)): return False
        if id(v) in ancestors: return True
        ancestors.add(id(v))
        try:
            if isinstance(v,(list,tuple)):
                if len(v)>3000: return True
                if ctx=="freeArray" and any(
                        isinstance(x,bool) for x in v):
                    return True
                return any(walk(x,ctx,depth+1) for x in v)
            for k,x in v.items():
                nodes[0]+=1
                if nodes[0]>3000: return True
                k=str(k)
                if k in ("generation_id","generationId") and (
                        isinstance(x,bool) or (isinstance(x,str)
                        and not re.fullmatch(
                            r"g1|\d{4}-\d{2}-\d{2}-(?:early|main|late)"
                            r"-\d{6}-[0-9a-f]{8}"
                            r"|[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}"
                            r"-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
                            r"|[0-9A-HJKMNP-TV-Z]{26}",x) and (
                        re.search(r"(?<![A-Za-z])(?:(?:signal|telegram|"
                                  r"whatsapp|feeling|lucky|viber|skype|"
                                  r"imo|discord|messenger)(?:only|channel|"
                                  r"app|s|signal|telegram|whatsapp|feeling|"
                                  r"lucky|viber|skype|imo|discord|"
                                  r"messenger)?|(?:only|via|channel|app)"
                                  r"(?:signal|telegram|whatsapp|feeling|"
                                  r"lucky|viber|skype|imo|discord|"
                                  r"messenger))(?![A-Za-z])",x,re.I)
                        or _hyphen_pair_code(x) or any(
                        len(tok)>=3 and tok.isalpha()
                        and any(c.isupper() for c in tok)
                        for tok in _code_tokens(x)) or any(
                        len(tok)>=6 and any(c.isdigit() for c in tok)
                        and any(c.isupper() for c in tok)
                        for tok in _code_tokens(x))
                        or any(any(c.isalpha() for c in tok)
                               and any(c.isdigit() for c in tok)
                               and not re.fullmatch(
                                   r"[0-9a-f]{8}",tok)
                               and tok not in ("g1",)
                               for tok in _code_tokens(x))
                        or any(
                               (a.isalpha() and len(a)>=2
                                and a.lower() not in (
                                    "gen","early","main","late",
                                    "board","date")
                                and b.isdigit() and len(b)>=2)
                               or (a.isdigit() and len(a)>=2
                                   and b.isalpha() and len(b)>=2
                                   and b.lower() not in (
                                       "gen","early","main","late",
                                       "board","date"))
                               for a,b in zip(
                                   [t for t in _code_tokens(x)
                                    if len(t)>=2 and t.lower() not in (
                                        "v","vs","x","versus","at",
                                        "and","the","against","gen","g1",
                                        "early","main","late","board",
                                        "date")],
                                   [t for t in _code_tokens(x)
                                    if len(t)>=2 and t.lower() not in (
                                        "v","vs","x","versus","at",
                                        "and","the","against","gen","g1",
                                        "early","main","late","board",
                                        "date")][1:]))))):
                    return True
                _known0=_KNOWN_BY_CTX.get(ctx)
                _short_val=isinstance(x,bool) and (
                        k in _STRICT_FREE
                        or _known0 is None or k not in _known0) or (
                        isinstance(x,(list,tuple)) and any(
                        isinstance(el,bool)
                        or isinstance(el,(list,tuple))
                        or (isinstance(el,(int,float))
                         and not isinstance(el,bool))
                        or (isinstance(el,str)
                            and len(_code_tokens(el))==1
                            and 1<=len(_code_tokens(el)[0])<=5
                            and _code_tokens(el)[0].lower()
                                not in _FRAGMENT_WORDS
                            and _code_tokens(el)[0].lower()
                                not in _HONEST_LONG
                            and _code_tokens(el)[0].lower()
                                not in _HONEST_SIX
                            and _code_tokens(el)[0].lower()
                                not in _CLUB_ABBREV
                            and not _title_honest(
                                _code_tokens(el)[0]))
                        for el in x)) or (
                        isinstance(x,(int,float))
                        and not isinstance(x,bool)) or (
                        isinstance(x,str)
                        and len(_code_tokens(x))==1
                        and 1<=len(_code_tokens(x)[0])<=5
                        and _code_tokens(x)[0].lower()
                            not in _FRAGMENT_WORDS
                        and _code_tokens(x)[0].lower()
                            not in _HONEST_LONG
                        and _code_tokens(x)[0].lower()
                            not in _HONEST_SIX
                        and _code_tokens(x)[0].lower()
                            not in _CLUB_ABBREV
                        and not _title_honest(_code_tokens(x)[0])
                        and not re.fullmatch(
                            r"[Uu](1[3-9]|2[0-4])|\d+(st|nd|rd|th)"
                            r"|1[xX]2|1[xX]|[xX]2|alert1",
                            _code_tokens(x)[0],re.I))
                if _short_val and not (
                        k=="literal_tier" and x in ("A","B")) and (
                        k in _STRICT_FREE
                        or k in ("fixture","market","outcome",
                              "selection","target_outcome",
                              "home","away")
                        or (isinstance(x,bool) and ctx=="outcomes")
                        or (ctx not in ("structural","outcomes",
                                         "odds")
                            and (_known0 is None
                                 or k not in _known0)
                            and k not in ("booking_code","code",
                                "shareCode","share_code"))):
                    return True
                if isinstance(x,(int,float)) \
                        and not isinstance(x,bool) and (
                        k in _STRICT_FREE
                        or k in ("fixture","market","outcome",
                                 "selection","target_outcome",
                                 "home","away","league")):
                    return True
                if _fold_confusables(k).lower() in _HONEST_LONG \
                        and (_known0 is None or k not in _known0) \
                        and ((isinstance(x,(int,float))
                              and not isinstance(x,bool))
                             or (isinstance(x,str) and any(
                                 _short_fragment(tok) or (
                                     1<=len(tok)<=5
                                     and tok.lower() not in _FRAGMENT_WORDS
                                     and tok.lower() not in _HONEST_LONG
                                     and tok.lower() not in _HONEST_SIX
                                     and tok.lower() not in _CLUB_ABBREV
                                     and not (len(tok)>=4
                                              and _is_title_word(tok)))
                                 for tok in _code_tokens(x)))
                             or (isinstance(x,(list,tuple)) and any(
                                 isinstance(el,(int,float))
                                 and not isinstance(el,bool)
                                 or isinstance(el,str) and any(
                                     1<=len(tok)<=5
                                     and tok.lower() not in _FRAGMENT_WORDS
                                     and tok.lower() not in _HONEST_LONG
                                     and tok.lower() not in _HONEST_SIX
                                     and tok.lower() not in _CLUB_ABBREV
                                     for tok in _code_tokens(el))
                                 for el in x))):
                    return True
                if _long_suffix_code(k, _known0 is None
                        or k not in _known0) or (isinstance(x,str)
                        and not (k=="league" and _honest_league(x))
                        and _long_suffix_code(x,True)
                        and (ctx=="unknown" or _known0 is None
                             or k not in _known0 or k in _LEG_FREE
                             or k in _STRICT_FREE
                             or any(s in k.lower() for s in
                                    ("link","url","href","share")))):
                    return True
                if ctx=="unknown":
                    unknown_toks.extend(_code_tokens(k))
                    if walk(x,"unknown",depth+1): return True
                    continue
                if ctx in ("outcomes","odds"):
                    free_texts.append((k,True,False,"reason"))
                    if walk(x,"structural",depth+1): return True
                    continue
                if k in _CONTAINER_CTX and isinstance(
                        x,(dict,list,tuple)):
                    if walk(x,_CONTAINER_CTX[k],depth+1):
                        return True
                    continue
                known=_KNOWN_BY_CTX.get(ctx)
                if known is not None and isinstance(x,str) \
                        and (k in _LEG_FREE or k in _STRICT_FREE):
                    if k in _LEG_FREE:
                        free_texts.append((x,True,False,k))
                    else:
                        free_texts.append((x,False,k.startswith("shortfall"),k))
                    continue
                if known is not None and k in known:
                    if isinstance(x,str) and k in _LEG_FREE:
                        free_texts.append((x,True,False,k))
                    elif isinstance(x,str) and k in _STRICT_FREE:
                        free_texts.append((x,False,k.startswith("shortfall"),k))
                    elif isinstance(x,(dict,list,tuple)) and walk(
                            x,"structural" if k in (
                            "booking_codes","bookingCodes",
                            "singles_stake_pct",
                            "accumulator_stake_pct") else "unknown",
                            depth+1):
                        return True
                    continue
                unknown_toks.extend(_code_tokens(k))
                if walk(x,"unknown",depth+1): return True
            return False
        finally:
            ancestors.discard(id(v))
    if walk(slip,"top",0): return True
    _unknown_digits=[t for t in unknown_toks if t.isdigit()]
    if len(_unknown_digits)>=2 and sum(
            len(t) for t in _unknown_digits)>=4:
        return True
    if _whole_code_in(unknown_toks,True,False) \
            or _split_code_in(unknown_toks,True,False,False,True):
        return True
    leg_toks=[]; strict_toks=[]
    for text,is_leg,is_reason,field in free_texts:
        if is_reason and _builder_shortfall(text):
            continue
        if is_reason and len(text)>500: return True
        if len(text)>2000: return True
        if not is_leg and re.fullmatch(
                r"\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?([+-]\d{2}:?\d{2}|Z)?)?",
                text):
            continue
        if _digit_sequence_code(text,field):
            return True
        text=_scrub_digit_sequences(text,field)
        if _long_space_code(text,is_leg,field) or _hyphen_pair_code(text):
            return True
        if field in ("fixture","home","away","market","league",
                "outcome","selection","target_outcome","reason") \
                and _pair_code(text):
            return True
        toks=_code_tokens(text)
        if len(toks)>200: return True
        for _i,tok in enumerate(toks):
            if field=="specifier" and tok.isalpha() and tok!="odds":
                return True
            if re.fullmatch(r"0(st|nd|rd|th)",tok,re.I):
                return True
            if field in _LEG_STRUCT_FIELDS and re.fullmatch(
                    r"(\d+)(st|nd|rd|th)",tok,re.I) and int(
                    re.fullmatch(r"(\d+)(st|nd|rd|th)",tok,re.I)
                    .group(1))>4:
                return True
            if any(c.isalpha() for c in tok) \
                    and any(c.isdigit() for c in tok) \
                    and tok.lower()!="alert1" \
                    and not (not is_leg and re.fullmatch(
                        r"[WDL]\d",tok)) \
                    and not re.fullmatch(
                        r"[Uu](1[3-9]|2[0-4])|\d+(st|nd|rd|th)"
                        r"|1[xX]2|1[xX]|[xX]2",tok,re.I) \
                    and not (field=="league" and re.fullmatch(
                        r"[A-Za-z]\d{1,3}|\d{1,3}[A-Za-z]",tok)) \
                    and not (field in ("fixture","home","away")
                        and re.fullmatch(r"[A-Z]\d{2}",tok)) \
                    and not (field in ("fixture","home","away",
                                       "league")
                        and re.fullmatch(r"[A-Za-z]\d",tok)):
                return True
            if tok.isdigit() and field in (
                    "market","outcome","selection",
                    "target_outcome") and int(tok)>20:
                return True
            if tok.isdigit() and field in (
                    "fixture","home","away") \
                    and len(tok)>=2 \
                    and not re.fullmatch(
                        r"0\d|96|(18|19|20)\d{2}",tok) \
                    and not (13<=int(tok)<=24 and _i>0
                             and toks[_i-1].lower()=="under"):
                return True
            if tok.isdigit() and field=="league" \
                    and len(tok)>=2 \
                    and not re.fullmatch(r"(18|19|20)\d{2}",tok) \
                    and not (_i>0 and (len(tok)<=3
                        or (len(tok)<=4 and tok.startswith("0")
                            and int(tok)<=99))
                        and toks[_i-1].lower() in (
                        "under","league","division","group","round",
                        "tier","level","of","last","stage","phase",
                        "class")):
                return True
        if len(toks)==1 and not (
                field=="specifier" and (toks[0].isdigit()
                                       or toks[0]=="odds")) \
                and 1<=len(toks[0])<=5 \
                and toks[0].lower() not in _FRAGMENT_WORDS \
                and toks[0].lower() not in _HONEST_LONG \
                and toks[0].lower() not in _HONEST_SIX \
                and toks[0].lower() not in _CLUB_ABBREV \
                and not _title_honest(toks[0]) \
                and not re.fullmatch(
                    r"[Uu](1[3-9]|2[0-4])|\d+(st|nd|rd|th)"
                    r"|1[xX]2|1[xX]|[xX]2|alert1",toks[0],re.I) \
                and not (field=="literal_tier"
                         and toks[0] in ("A","B")) \
                and not (field in ("fixture","home","away",
                                   "league")
                         and re.fullmatch(r"[A-Za-z]\d|[A-Z]\d{2}",
                                          toks[0])):
            return True
        if not is_leg or field=="reason":
            digit_toks=[t for t in toks if t.isdigit()]
            if len(digit_toks)>=2 and sum(
                    len(t) for t in digit_toks)>=4:
                return True
        if _whole_code_in(toks,False,is_leg) \
                or _split_code_in(toks,False,is_leg,False,True):
            return True
        if is_leg: leg_toks.extend(toks)
        else: strict_toks.extend(t for t in toks if 2<=len(t)<=5 and not t.isdigit()
            and t.lower() not in _FRAGMENT_WORDS
            and t.lower() not in _HONEST_LONG
            and t.lower() not in _HONEST_SIX)
    if _split_code_in(strict_toks,False,False,False,True):
        return True
    return _split_code_in([t for t in unknown_toks+leg_toks+[t for text,is_leg,is_reason,field in free_texts if not is_leg and not (is_reason and _builder_shortfall(text)) and not re.fullmatch(r"\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?([+-]\d{2}:?\d{2}|Z)?)?",text) for t in _code_tokens(_scrub_digit_sequences(text,field))] if not (len(t)==1 and t.isdigit()) and t.lower() not in ("v","vs")],False,True)
def _leg_text_valid(v):
    """A served leg text: non-blank, bounded, no link or code shape."""
    if not isinstance(v,str) or not v.strip() or len(v)>240:
        return False
    folded=re.sub(r"\b([A-Za-z])\.([A-Za-z])\.",r"\1\2",
                  _fold_confusables(v))
    folded=re.sub(r"\b(st|f|dc)\.",r"\1",folded,flags=re.I)
    if re.search(r"https?:|www\.|sharecode|%[0-9a-f]{2}|[a-z][a-z0-9-]*\s*\.\s*[a-z]{2,}(?:[/?#=\s]|$)",
                 folded,re.I):
        return False
    return True
def _valid_leg_count(slip):
    legs=slip.get("legs") if isinstance(slip,dict) else None
    if not isinstance(legs,list): return 0
    count=0
    for leg in legs:
        if not isinstance(leg,dict): continue
        odds=leg.get("bookie_odds",leg.get("odds"))
        if _leg_text_valid(leg.get("fixture")) \
                and _leg_text_valid(leg.get("market")) \
                and isinstance(odds,(int,float)) \
                and not isinstance(odds,bool) and odds>1:
            count+=1
    return count
def _booking_codes_refuse(slip,row_code):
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
    if slip.get("key")=="singles_basket":
        leg_count=_valid_leg_count(slip)
        if len(codes)>leg_count: return True
        return bool(row_code and codes and row_code not in codes)
    return any(c!=row_code for c in codes)
def _structural_refuse(slip):
    """Stake bounds, container shape, numeric bounds, event and
    stamp shapes, code-shaped strings and lookalike script refuse.
    Known fields hide no alias code."""
    try:
        g=slip.get("guidance") if isinstance(slip,dict) else None
        if isinstance(g,dict):
            for k in ("singles_stake_pct","accumulator_stake_pct"):
                v=g.get(k)
                vals=v if isinstance(v,(list,tuple)) else [v]
                if v is not None and any(
                        isinstance(x,bool)
                        or not isinstance(x,(int,float))
                        or x<0 or x>100 for x in vals):
                    return True
        containers={"guidance","sharp_record","oracle_pick",
            "goat_pick","arbiter_scores","goal_verifier",
            "engine_selfcheck","evidence_audit"}
        code_keys={"booking_code","code","booking_codes",
            "bookingCodes","key","category","name","status","type",
            "section","source_key","sourceKey","row_id","rowId"}
        honest_upper={"SUPPORTED","WEAKLY","STRONG","BOLTON",
            "OXFORD","FULHAM","PALACE","UNITED","MADRID","CELTIC",
            "WOLVES","FOREST","HEARTS","GALAXY","MUNICH","FOTMOB","ORACLE",
            "SENIOR","JUNIOR","TOTALS"}
        seen=set()
        def walk(v,depth,parent=None):
            if not isinstance(v,(dict,list,tuple)) or depth>20 \
                    or id(v) in seen:
                return False
            seen.add(id(v))
            items=v.items() if isinstance(v,dict) else enumerate(v)
            for k,x in items:
                if k in containers and x is not None \
                        and not isinstance(x,dict):
                    return True
                if isinstance(x,str) and len(x)>5000 and k not in (
                        "presentation_html","presentationHtml"):
                    return True
                if k in ("generation_id","generationId") \
                        and isinstance(x,str) and x and not re.fullmatch(
                        r"g1|\d{4}-\d{2}-\d{2}-(?:early|main|late)"
                        r"-\d{6}-[0-9a-f]{8}"
                        r"|[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}"
                        r"-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
                        r"|[0-9A-HJKMNP-TV-Z]{26}",x) and (
                        len(x)>64 or len(x.split())>8):
                    return True
                if isinstance(x,str) and k not in code_keys \
                        and parent not in code_keys \
                        and not (k=="league" and _honest_league(x)):
                    folded=_fold_confusables(x).upper()
                    if re.fullmatch(r"[A-Z0-9]{6}",folded) and (
                            any(c.isdigit() for c in folded)
                            or folded not in honest_upper) and not (
                            k in ("fixture","home","away","league",
                                  "market","outcome","selection")
                            and x.isalpha() and _has_vowel(x)
                            and not _sequence_word(x)
                            and x.lower() not in (
                                "qwerty","asdfgh","zxcvbn")):
                        return True
                    compact=re.sub(r"[^A-Z0-9]","",folded)
                    if len(compact)>=6 and (
                            any(c.isdigit() for c in compact)
                            and any(c.isalpha() for c in compact)
                            or compact.isdigit() and len(compact)==6
                            or re.search(r"[A-Z]{6}",compact)
                            and compact not in honest_upper) \
                            and parent not in (
                            "declared_partition","partition","outcomes","markets") and k not in (
                            "fixture","market","outcome","selection",
                            "shortfall_reason","shortfallReason",
                            "presentation_html","home","away","league",
                            "reason","target_outcome","target_market",
                            "family","source","channel","audit_status",
                            "audit_verdict","evidence_verdict","provider",
                            "bookmaker","xg_source","sharp_source","level",
                            "arbiter_winner","arbiter_reason",
                            "bonus_adjusted_ev","narrative_summary",
                            "probability_label","motivation_signal",
                            "devig_method","literal_tier","sharp_reason","sportybet_link",
                            "sportyBetLink","sportybetLink","booking_link",
                            "loadUrl","load_url","loadURL","url","link",
                            "href","share_url","booking_url","shareCode",
                            "share_code",
                            "event_id","eventId","sharp_captured_at","kickoff",
                            "captured_at","kickoff_iso","kickoff_wat",
                            "board_date","date","generation_id","generationId","specifier","target_legs","joint_hit_prob",
                                "slip_ev","bookingCode","bookingCodes",
                                "loadURL","booking_link","sportybet_link",
                                "sportyBetLink","share_url","booking_url",
                                "sportybetLink","targetLegs","jointHitProb",
                                "slipEv"):
                        return True
                if depth==0 and k in ("id","slug","source","channel",
                        "product","origin","title","kind","delivery",
                        "label","name","category","key","status","type",
                        "section","source_key","sourceKey","row_id",
                        "rowId") and x is not None \
                        and not isinstance(x,str):
                    return True
                if k in ("presentation_html","presentationHtml",
                        "presentation","html","render_html","markup",
                        "display_html") and x is not None and (
                        not isinstance(x,str)
                        or re.search(r"&#x?[0-9a-f]+;?",x,re.I)):
                    return True
                if x is not None and not isinstance(
                        x,(str,int,float,bool,list,tuple,dict)):
                    return True
                if k=="specifier" and x is not None \
                        and not isinstance(x,str):
                    return True
                if k=="section" and x is not None and (
                        not isinstance(x,str) or x!=x.strip()):
                    return True
                if depth==0 and k in ("key","category","row_id",
                        "rowId","source_key","sourceKey") \
                        and isinstance(x,str) and x!=x.strip():
                    return True
                if k in ("event_id","eventId") and x is not None \
                        and not isinstance(x,str):
                    return True
                if k in ("event_id","eventId") and isinstance(x,str) \
                        and x and not re.fullmatch(r"sr:match:\d+",x) \
                        and not re.fullmatch(
                            r"[a-z]\d+|[a-z]{2,3}\d{3,}",x):
                    return True
                if k in ("sharp_captured_at","captured_at",
                         "kickoff_iso","kickoff_wat") \
                        and isinstance(x,str) and x and not re.fullmatch(
                            r"\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}"
                            r"(:\d{2}(\.\d+)?)?([+-]\d{2}:?\d{2}|Z)?)?",x):
                    return True
                if k in ("fixture","market","outcome","selection") \
                        and isinstance(x,str) and re.search(
                            r"[\u0530-\u058f\u10a0-\u10ff\u13a0-\u13ff"
                            r"\uab70-\uabbf\u1400-\u167f\u2fff-\uffff]",x):
                    return True
                if isinstance(x,(int,float)) and not isinstance(x,bool):
                    if x!=x or abs(x)>=100000: return True
                    if k in ("p_win","raw_prob","implied_probability",
                             "confidence_calibrated","p_model_pct",
                             "weaker_engine_prob","coherence_gap",
                             "story_strength","data_completeness",
                             "league_over15_rate","repetition_rate",
                             "historical_repetition_frequency") \
                            and (x<0 or x>100): return True
                    if k=="fair_odds" and (x<0 or x>1000): return True
                    if isinstance(k,str) and k.endswith("_ev") \
                            and abs(x)>10: return True
                    if k in ("combined_odds","combinedOdds") \
                            and x>10000: return True
                    if k in ("odds","bookie_odds") and x>1000:
                        return True
                    if k in ("legs_count","legsCount","target_legs",
                             "targetLegs") and (
                            int(x)!=x or x<0 or x>50): return True
                    if k in ("slip_ev","slipEv","ev","calibrated_ev",
                             "lower_bound_ev","lb_ev") and abs(x)>10:
                        return True
                    if k in ("joint_hit_prob","jointHitProb") \
                            and (x<0 or x>100): return True
                    if k=="combined_xg" and (x<0 or x>20):
                        return True
                    if k in ("confidence","c_hat","oracle_prob",
                             "goat_prob","model_prob","devig_prob",
                             "prob","oracle","goat") \
                            and (x<0 or x>100): return True
                    if k in ("specifier","outcome") and x>1000:
                        return True
                if k in ("confidence","c_hat","oracle_prob",
                         "combined_odds","combinedOdds","legs_count",
                         "legsCount","target_legs","targetLegs",
                         "slip_ev","slipEv","joint_hit_prob",
                         "jointHitProb","combined_xg","ev","p_win",
                         "raw_prob","fair_odds","model_prob","odds",
                         "bookie_odds") and x is not None and (
                        isinstance(x,bool)
                        or not isinstance(x,(int,float))):
                    return True
                if walk(x,depth+1,k): return True
            return False
        if isinstance(slip,dict) and slip.get("code") \
                and slip.get("booking_code") \
                and slip["code"]!=slip["booking_code"]:
            return True
        return walk(slip,0)
    except Exception:
        return True

_IDENTITY_FRAGMENT_PAIRS=(("whats","app"),("what","sapp"),
    ("slot","twelve"),("named","exception"),
    ("external","dispatch"),("feeling","lucky"),
    ("share","code"),("sporty","bet"))
def _fragment_matches(word,part):
    """Fragment word claiming one half of a forbidden identity.

    Exact half, a shortened prefix of at least three letters, or
    the two-letter shortening of app. A fragment between the pair
    does not break the claim, so pairs are matched anywhere in
    the fragment sequence, not only adjacently.
    """
    return word==part or (len(word)>=3 and part.startswith(word)) \
        or (part=="app" and word=="ap") \
        or (len(word)>=3 and _edit_within(word,part,1))
_IDENTITY_TARGETS_JOINED=("whatsapp","slottwelve","slot12","namedexception",
    "externaldispatch","feelinglucky","sharecode","sportybet")
def _collapse_repeats(word):
    """Collapse repeated letters: whaaaats and appp read as
    whats and ap, so extra repeats cannot break a fragment.
    Iterative, so one very long word cannot stall or throw
    in a backtracking repeat pattern."""
    out=[]
    for c in word:
        if not out or out[-1]!=c:
            out.append(c)
    return "".join(out)
_IDENTITY_TARGETS_COLLAPSED=tuple(
    _collapse_repeats(t) for t in _IDENTITY_TARGETS_JOINED)
_IDENTITY_PAIRS_COLLAPSED=tuple(
    (_collapse_repeats(a),_collapse_repeats(b))
    for a,b in _IDENTITY_FRAGMENT_PAIRS)
def _is_identity_fragment(word):
    """Candidate fragment of a forbidden identity.

    A word is collected when it matches a pair half, when it is
    any substring of a joined target of at least two letters
    (one and two letter split points and middle pieces such as
    fe, eling and on), when it is a single letter at either end
    of a target, or when its repeat-collapsed form does any of
    these. Collection alone refuses nothing; a pair or triple
    must still join to a target within one edit.
    """
    collapsed=_collapse_repeats(word)
    return word=="ing" or any(
        _fragment_matches(word,part)
        for pair in _IDENTITY_FRAGMENT_PAIRS for part in pair) \
        or any(_fragment_matches(collapsed,part)
               for pair in _IDENTITY_PAIRS_COLLAPSED
               for part in pair) \
        or any((len(word)>=2 and word in target)
               or (len(collapsed)>=2
                   and collapsed in collapsed_target)
               or (len(word)==1 and word in target)
               for target,collapsed_target in zip(
                   _IDENTITY_TARGETS_JOINED,
                   _IDENTITY_TARGETS_COLLAPSED))
def _fragment_pair_claim(a,b):
    # Shortened halves: fe beside lucky, f beside lucky,
    # named beside ex and external beside di spell the same
    # forbidden identity as the exact halves.
    for p1,p2 in _IDENTITY_FRAGMENT_PAIRS:
        for x,y in ((a,b),(b,a)):
            if len(x)+len(y)>=3 and p1.startswith(x) \
                    and p2.startswith(y):
                return True
    if any(
        (_fragment_matches(a,p1) and _fragment_matches(b,p2))
        or (_fragment_matches(a,p2) and _fragment_matches(b,p1))
        for p1,p2 in _IDENTITY_FRAGMENT_PAIRS):
        return True
    ca,cb=_collapse_repeats(a),_collapse_repeats(b)
    if any(
        (_fragment_matches(ca,p1) and _fragment_matches(cb,p2))
        or (_fragment_matches(ca,p2) and _fragment_matches(cb,p1))
        for p1,p2 in _IDENTITY_PAIRS_COLLAPSED):
        return True
    # A single letter piece must join exactly: x beside a whole
    # whatsapp target is an honest initial, not a split claim,
    # while f beside eelinglucky joins exactly and refuses.
    if min(len(ca),len(cb))==1:
        return ca+cb in _IDENTITY_TARGETS_COLLAPSED \
            or cb+ca in _IDENTITY_TARGETS_COLLAPSED
    return any(abs(len(joined)-len(target))<=1
               and _edit_within(joined,target,1)
               for joined in (a+b,b+a)
               for target in _IDENTITY_TARGETS_JOINED) \
        or any(abs(len(joined)-len(target))<=1
               and _edit_within(joined,target,1)
               for joined in (ca+cb,cb+ca)
               for target in _IDENTITY_TARGETS_COLLAPSED)
def _fragment_sequence_claim_ordered(fragments):
    """Any number of fragments, in collected order, joining to
    a target repeat-collapsed within one edit.

    Bounded dynamic programming over target position, edits
    used and pieces used, so four-way, six-way and filler
    separated splits refuse the same way pairs and triples do,
    and a long fragment list cannot make the check slow.
    """
    collapsed=[_collapse_repeats(f) for f in fragments]
    for target in _IDENTITY_TARGETS_COLLAPSED:
        states={(0,0,0)}
        for frag in collapsed:
            nxt=set(states)
            for pos,edits,pieces in states:
                for k in (len(frag)-1,len(frag),len(frag)+1):
                    if k<0 or pos+k>len(target):
                        continue
                    sub=target[pos:pos+k]
                    if sub==frag:
                        cost=0
                    elif edits==0 and len(frag)>=2 \
                            and _edit_within(frag,sub,1):
                        cost=1
                    else:
                        continue
                    nxt.add((pos+k,edits+cost,min(2,pieces+1)))
            states=nxt
            if any(pieces>=2 and edits+(len(target)-pos)<=1
                   for pos,edits,pieces in states):
                return True
    return False
def _fragment_sequence_claim(fragments):
    """Sequence claim in collected or reversed order.

    A split read backwards across rows spells the same
    forbidden identity on the board, so the reversed
    fragment list is checked with the same bounded claim.
    """
    return _fragment_sequence_claim_ordered(fragments) \
        or _fragment_sequence_claim_ordered(
            list(reversed(fragments)))
def _fragment_sequence_rows_ordered(fragments):
    """Row indexes whose fragments join to a target in order.

    Same bounded programming as the within-row claim, carrying
    the union of rows in every witness reaching each state, so
    every row carrying a piece of a cross-row split is marked.
    """
    marked=set()
    for target in _IDENTITY_TARGETS_COLLAPSED:
        states={(0,0,0):set()}
        for word,index in fragments:
            frag=_collapse_repeats(word)
            nxt={state:set(rows) for state,rows in states.items()}
            for (pos,edits,pieces),rows in states.items():
                for k in (len(frag)-1,len(frag),len(frag)+1):
                    if k<0 or pos+k>len(target):
                        continue
                    sub=target[pos:pos+k]
                    if sub==frag:
                        cost=0
                    elif edits==0 and len(frag)>=2 \
                            and _edit_within(frag,sub,1):
                        cost=1
                    else:
                        continue
                    state=(pos+k,edits+cost,min(2,pieces+1))
                    nxt.setdefault(state,set()).update(rows)
                    nxt[state].add(index)
            states=nxt
            for (pos,edits,pieces),rows in states.items():
                if pieces>=2 and edits+(len(target)-pos)<=1:
                    marked.update(rows)
    return marked
def _fragment_sequence_rows(fragments):
    """Cross-row sequence claim in either reading order."""
    return _fragment_sequence_rows_ordered(fragments) | \
        _fragment_sequence_rows_ordered(
            list(reversed(fragments)))
def _shuffled_dp(words):
    """Polynomial shuffled partition check.

    States are target position, edits used and pieces used.
    Transitions are every fragment matching the target at a
    position within one edit total, single letters exact.
    Returns (claim, witness word sets reaching a claim).
    """
    claim=False; witnesses=set()
    for target in _IDENTITY_TARGETS_COLLAPSED:
        transitions={}
        for word in words:
            if len(word)>len(target)+1:
                continue
            for pos in range(len(target)):
                for k in (len(word)-1,len(word),len(word)+1):
                    if k<1 or pos+k>len(target):
                        continue
                    sub=target[pos:pos+k]
                    if sub==word:
                        cost=0
                    elif len(word)>=2 and _edit_within(word,sub,1):
                        cost=1
                    else:
                        continue
                    transitions.setdefault(pos,[]).append(
                        (k,word,cost))
        states={(0,0,0):{frozenset()}}
        for pos in range(len(target)+1):
            for (p,edits,pieces),wits in list(states.items()):
                if p!=pos:
                    continue
                if pieces>=2 and edits+(len(target)-pos)<=1:
                    claim=True; witnesses.update(wits)
                for k,word,cost in transitions.get(pos,()):
                    if edits+cost>1:
                        continue
                    state=(pos+k,edits+cost,min(2,pieces+1))
                    bucket=states.setdefault(state,set())
                    for wit in wits:
                        if len(bucket)<64:
                            bucket.add(wit|{word})
        for (p,edits,pieces),wits in states.items():
            if pieces>=2 and edits+(len(target)-p)<=1:
                claim=True; witnesses.update(wits)
    return claim,witnesses
def _fragment_shuffled_claim(fragments):
    counts={}
    for frag in fragments:
        word=_collapse_repeats(frag)
        counts[word]=counts.get(word,0)+1
    claim,witnesses=_shuffled_dp(list(counts))
    if not claim:
        return False
    # A witness spending one fragment more times than it
    # appears is not a claim; exact pieces in a partition
    # are distinct substrings, so a counted witness exists
    # whenever the pieces were really carried.
    return any(all(counts.get(w,0)>=1 for w in wit)
               for wit in witnesses)
def _fragment_shuffled_rows(fragments):
    counts={}; rows_by_word={}
    for word,index in fragments:
        collapsed=_collapse_repeats(word)
        counts[collapsed]=counts.get(collapsed,0)+1
        rows_by_word.setdefault(collapsed,set()).add(index)
    claim,witnesses=_shuffled_dp(list(counts))
    marked=set()
    if claim:
        for wit in witnesses:
            for word in wit:
                marked.update(rows_by_word.get(word,()))
    return marked

def _forbidden_identity(slip,kind="feeling"):
    """True for a forbidden identity claim, any spelling or shape.

    Same canonicalisation as the served and client surfaces:
    leet-class patterns over keys and values, leg free text
    checked whole, nested objects outside honest row shape
    refused, caps applied before scanning.
    """
    if not isinstance(slip,dict): return False
    if _structural_refuse(slip): return True
    legs=slip.get("legs")
    if isinstance(legs,list) and len(legs)>50: return True
    if isinstance(legs,list) and any(
            not isinstance(leg,dict) for leg in legs):
        return True
    for k,v in slip.items():
        if k not in ("legs","booking_codes","bookingCodes",
                     "guidance") \
                and isinstance(v,(dict,list,tuple)): return True
    if isinstance(legs,list):
        for leg in legs:
            if isinstance(leg,dict):
                for k,v in leg.items():
                    if k not in ("sharp_record","oracle_pick","goat_pick",
                                 "arbiter_scores","goal_verifier",
                                 "sharp_market_odds","sharp_odds",
                                 "evidence_audit","engine_selfcheck") \
                            and isinstance(v,(dict,list,tuple)):
                        return True
        league_toks=[]
        for leg in legs:
            if isinstance(leg,dict) \
                    and isinstance(leg.get("league"),str):
                if _league_refuse(leg["league"]):
                    return True
                league_toks.extend(
                    t.lower() for t in _code_tokens(leg["league"]))
        if any((a,b) in (("share","code"),("sporty","bet"))
               for a,b in zip(league_toks,league_toks[1:])):
            return True
        leg_text=" ".join(str(leg.get(f) or "") for leg in legs
                          if isinstance(leg,dict)
                          for f in ("fixture","home","away","league",
                                    "market","outcome",
                                    "specifier","selection"))
        if len(leg_text)>5000: return True
        if any(isinstance(leg,dict) and any(
                isinstance(leg.get(f),str) and len(leg[f])>240
                for f in ("fixture","home","away","league","market",
                          "outcome","specifier","selection",
                          "target_outcome"))
               for leg in legs):
            return True
        _filler_sides={"test","demo","mock","stub","trial","fake",
            "team a","team b","team 1","team 2","home","away",
            "club","player","name","unknown","anonymous",
            "placeholder","sample","example","dummy","foobar",
            "lorem","ipsum","testing","tbd","x","y","acme","tbc",
            "unnamed","pending","opponent","host","visitor",
            "none","blank","mocks","stubs","tests","demos"}
        _generic_side={"team","side","player","club","home","away",
            "host","visitor","opponent","acme","tbc","unnamed",
            "pending","none","blank","to","be","confirmed","mock",
            "stub","test","demo","mocks","stubs","tests","demos",
            "trial","fake","unknown","anonymous","placeholder",
            "sample","example","dummy","foobar","lorem","ipsum","acme","hosts","visitors","guest","guests","tba","anon","unnamed","pending","blank","opponent",
            "testing","name","squad","three","four","five","first","second","opponents","bye","nobody","winner","loser","qualifier","finalist","null","void","empty","generic","default","seed","entrant","unknowns","nameless","awaiting","decided","yet","na","alpha","beta","gamma","delta","red","blue","green","doe","john","jane","hosts","visitors","guest","guests","tba","announced","no","rovers","town","city","tester","fl","wa","s12","dummies","noname","vacant","named","undecided","runner","up","contestant","other","someone","telegram","signal","champion","fictional","imaginary","bogus","simulated","virtual","fantasy","substitute","wildcard","opposition","smith","mocking","walkover","untitled","xi","cpu","bot","group","entry","athletic","reserve","standin","w1","w2","chat","determined","anon","one","two","fc","united"}
        def _stem(t):
            cands=[t]
            for suf in ("fc","united","city","league","rovers","town"):
                if t.endswith(suf) and len(t)>len(suf)+2:
                    cands.append(t[:-len(suf)])
            base=cands[-1]
            for suf in ("s","es","ed","er","ers"):
                if base.endswith(suf) and len(base)>len(suf)+2:
                    cands.append(base[:-len(suf)])
            for c in cands:
                if c in _generic_side:
                    return c
            return cands[-1]
        def _filler_side(side):
            side=side.strip()
            if side in _filler_sides:
                return True
            toks=side.split()
            return bool(toks) and all(
                t in _generic_side or _stem(t) in _generic_side
                or len(t)==1 or re.fullmatch(r'0\d',t) for t in toks) \
                and any(t in _generic_side or _stem(t) in _generic_side
                        for t in toks)
        for leg in legs:
            if not isinstance(leg,dict):
                continue
            for field in ("home","away"):
                if isinstance(leg.get(field),str) and _filler_side(
                        leg[field].strip().lower()):
                    return True
            if isinstance(leg.get("fixture"),str):
                sides=re.split(r"\s+(?:v|vs)\.?\s+",
                               leg["fixture"].strip().lower())
                if len(sides)>=2 and any(
                        _filler_side(side) for side in sides):
                    return True
        if _league_phrase_refuse(leg_text):
            return True
        if _forbidden_text(leg_text):
            return True
    for _f in ("name","title","label","status","type","key",
               "category","source_key","sourceKey","row_id","rowId",
               "slug","id","channel","source","origin","product",
               "kind","delivery","generation_id","generationId",
               "reason","narrative_summary","summary","note"):
        if isinstance(slip.get(_f),str) and len(slip[_f])>500:
            return True
    reason_text=slip.get("shortfall_reason") or slip.get("shortfallReason")
    if isinstance(reason_text,str) and (len(reason_text)>500
            or (slip.get("key")!="slot12_pending_category"
                and _forbidden_text(reason_text))):
        return True
    row_code=slip.get("booking_code") or slip.get("code")
    for k in ("bookingCode","booking_code_alias","alias_code"):
        if k in slip and slip.get(k) not in (None,"",row_code):
            return True
    for k in ("link","href","url","loadUrl","load_url","loadURL",
              "shareCode","share_code","sportybet_link",
              "sportyBetLink","sportybetLink","booking_link",
              "share_url","booking_url"):
        v=slip.get(k)
        if isinstance(v,(int,float)) and not isinstance(v,bool):
            return True
        if isinstance(v,bool):
            return True
        if isinstance(v,str):
            if not re.fullmatch(
                    r"https://www\.sportybet\.com/ng/\?shareCode="
                    r"[A-Z0-9]{6}",v) and re.search(
                    r"(?<![A-Za-z0-9])[A-Za-z0-9]{1,5}/"
                    r"[A-Za-z0-9]{1,5}(?![A-Za-z0-9])",v):
                return True
            for tok in re.findall(r"[A-Za-z0-9]{6,}",_fold_confusables(v)):
                if tok.upper()!=str(row_code or "").upper() \
                        and tok.lower() not in _HONEST_SIX \
                        and tok.lower() not in ("sportybet","sharecode") \
                        and tok.lower() not in _HONEST_LONG:
                    return True
            if any(any(c.isalpha() for c in tok)
                    and any(c.isdigit() for c in tok)
                    and tok.upper()!=str(row_code or "").upper()
                    for tok in _code_tokens(v)) \
                    or _digit_sequence_code(v,"market"):
                return True
            if _split_code_in([t for t in _code_tokens(v)
                    if t.lower() not in ("https","www","com","ng",
                    "sportybet","sharecode","example","evil","dashboard",
                    "featured","booking","load","href","url")],False,False,False,True):
                return True
    budget=[80000,0]
    segments=[{k:v for k,v in slip.items() if k!="legs"}]
    if isinstance(legs,list):
        segments+=[leg for leg in legs if isinstance(leg,dict)]
    for segment in segments:
        keys=[]; sequence=[]
        values=_identity_region_strings(
            segment,budget=budget,keys=keys,sequence=sequence)
        joined=" ".join(values)
        joined_keys=" ".join(keys)
        if budget[0]<0: return True
        if re.search(r"%[0-9a-f]{2}",joined+joined_keys,re.I):
            return True
        if any(ord(c)>127
               for c in _fold_confusables(joined+joined_keys)):
            return True
        if (_forbidden_text(joined)
                or _forbidden_text(joined_keys)
                or _forbidden_text(" ".join(sequence))):
            return True
    if _booking_codes_refuse(slip,row_code) \
            or _classify_code_refuse(slip):
        return True
    if slip.get("key")=="slot12_pending_category":
        return False
    fragments=[]; over_cap=[False]; words_seen=[0]
    unique_fragments=set()
    def collect(v,depth=0,parent=None):
        if depth>20 or over_cap[0]: return
        if isinstance(v,str):
            if len(v)>20000:
                over_cap[0]=True; return
            if parent in ("narrative_summary","shortfall_reason",
                    "shortfallReason","reason","name","title","label"):
                for d in re.findall(r"(?<![A-Za-z0-9])(?:12|[12])(?![A-Za-z0-9])",v):
                    fragments.append(d)
            for w in re.findall(r"[A-Za-z]+[0-9]*|[0-9]+[A-Za-z]+",_fold_confusables(v)):
                words_seen[0]+=1
                if words_seen[0]>10000:
                    over_cap[0]=True; return
                if len(w)==1 and parent not in (
                        "narrative_summary","shortfall_reason",
                        "shortfallReason","reason","name","title",
                        "label","fixture","home","away","league",
                        "market","outcome","selection"):
                    continue
                if _is_identity_fragment(w.lower()):
                    # Distinct fragments bound the pair claim:
                    # honest boards carry a handful, while
                    # one-letter substitutions of every half
                    # make over a thousand distinct fragments
                    # and a quadratic pair loop.
                    unique_fragments.add(w.lower())
                    if len(fragments)>=200 \
                            or len(unique_fragments)>64:
                        over_cap[0]=True; return
                    fragments.append(w.lower())
        elif isinstance(v,dict):
            for k,x in v.items():
                if parent in ("outcomes","declared_partition",
                            "sharp_odds","sharp_market_odds") \
                        or str(k).lower() in ("whats","app","feeling",
                            "lucky","named","exception","external",
                            "dispatch","twelve"):
                    collect(str(k),depth+1)
                collect(x,depth+1,str(k))
        elif isinstance(v,(list,tuple)):
            for x in v: collect(x,depth+1,parent)
    collect(slip)
    if over_cap[0]:
        return True
    # A whole or one-edit forbidden phrase as a sharp
    # dictionary key is the same claim as the split keys:
    # sharp_odds ShareCode refuses like Share beside Code.
    def _key_claim(v,parent=None,depth=0):
        if depth>20:
            return False
        if isinstance(v,dict):
            for k,x in v.items():
                if parent in ("outcomes","declared_partition",
                        "sharp_odds","sharp_market_odds"):
                    compact="".join(re.findall(
                        r"[a-z0-9]+",_fold_confusables(str(k)).lower()))
                    folded=_collapse_repeats(compact)
                    if compact in ("code","link","url","href",
                            "bookingcode","bookingcodes","loadurl",
                            "sharecode","shareurl","bookinglink",
                            "sportybetlink","codeshare") \
                            or any(alias in compact for alias in
                                ("sharecode","sportybet",
                                 "bookingcode","loadurl",
                                 "bookinglink","shareurl")):
                        return True
                    if any(abs(len(compact)-len(target))<=1
                            and _edit_within(compact,target,1)
                            or abs(len(folded)-len(ctarget))<=1
                            and _edit_within(folded,ctarget,1)
                            for target,ctarget in zip(
                                _IDENTITY_TARGETS_JOINED,
                                _IDENTITY_TARGETS_COLLAPSED)):
                        return True
                if _key_claim(x,str(k),depth+1):
                    return True
        elif isinstance(v,(list,tuple)):
            return any(_key_claim(x,parent,depth+1) for x in v)
        return False
    if _key_claim(slip):
        return True
    unique=list(dict.fromkeys(fragments))
    if any(fragments.count(w)>1
           and _fragment_pair_claim(w,w) for w in unique):
        return True
    if any(_fragment_pair_claim(unique[i],unique[j])
           for i in range(len(unique))
           for j in range(i+1,len(unique))):
        return True
    if _fragment_sequence_claim(fragments):
        return True
    if _fragment_shuffled_claim(fragments):
        return True
    return False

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
    if budget is None: budget=[80000,0]
    if len(budget)<2: budget.append(0)
    budget[1]+=1
    if budget[1]>3000: return ["feeling"]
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

def _code_shaped_text(v,reason=False,leg=False):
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
    _toks=[w for w in _code_tokens(v)
           if w.lower() not in ("v","vs")]
    if _whole_code_in(_toks,False,leg) \
            or _split_code_in(_toks,False,leg):
        return True
    if any(len(w)>=6 and ((any(c.isdigit() for c in w)
            and not _is_title_word(w))
            or w==w.upper()) for w in _toks):
        return True
    for tok in re.findall(r"\b[A-Za-z]{6}\b",v) if not leg else []:
        if tok.lower() not in ("market","closed","before","booking",
                       "lawful","strict","filled","target","source",
                       "within","padded","rebind","strong","county","albion",
                       "dundee","mirren","single","double","chance",
                       "steady","basket","script") and tok not in ("Bolton","Oxford","Fulham","Palace","United",
                       "Madrid","Celtic","Wolves","Forest","Hearts",
                       "Galaxy","Munich","Market","Closed","Before",
                       "Single","Double","Chance","Steady","Basket",
                       "Lawful","Strict","Filled","Target","Source",
                       "Within","Padded","Rebind","County","Albion",
                       "Dundee","Mirren"):
            return True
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
        if len(re.sub(r"[ _/]","",tok))==6 and re.sub(r"[ _/]","",tok).lower() not in ("drawno","homeor","ordraw","alahli","ahlial","betbet","drawal","noahli","asroma","rclens","ognice","aldraw","ahlino","fckoln") and not tok.lower().startswith(("pool","legs","never","padded","lawful","strict")) and not any(part in ("v","vs") for part in re.split(r"[ _/]",tok.lower())):
            return True
    if re.search(r"(?<![A-Za-z0-9])(?:[A-Za-z0-9]{1,3}-){1,5}[A-Za-z0-9]{1,3}(?![A-Za-z0-9])",t):
        for tok in re.findall(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)+",t):
            if len(tok.replace("-",""))==6: return True
    if sum(c.isupper() or c.isdigit() for c in t)>=6 and \
            re.search(r"[A-Z0-9]{2,}",t) and len(re.sub(r"[^A-Za-z0-9]","",t))<=12:
        return True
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
          "shortfall_reason":"Featured slot 12 category not named yet; named exception row, never padded"})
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

def _duplicate_disagree_keys(slips):
    """Keys whose duplicate rows disagree; identical dedupe."""
    first={}; dup=set()
    for slip in slips or []:
        if not isinstance(slip,dict): continue
        name_key=next((k for k,v in SPEC.items()
                       if v[1]==slip.get("name")),None)
        raw=(slip.get("key") or slip.get("category")
             or slip.get("row_id") or slip.get("rowId")
             or slip.get("source_key") or slip.get("sourceKey")
             or slip.get("id") or name_key)
        key=(re.sub(r"^featured12[:_]","",raw.lower())
             if isinstance(raw,str) else raw)
        if key not in SLOT: continue
        if key in first:
            try:
                identical=first[key]==slip
            except Exception:
                identical=False
            if not identical: dup.add(key)
        else:
            first[key]=slip
    return dup

def _cross_row_fragment_indexes(slips):
    """Row indexes whose identity fragments pair across rows.

    Round 40 refused fragments split inside one row. The same
    fragments split across neighbouring cards still spell the
    forbidden identity on the rendered board, so both rows lose
    their code. The lawful slot 12 named-exception row is exempt.
    """
    fragments=[]; over_cap=[False]; words_seen=[0]
    def _slot12_like(x):
        if not isinstance(x,dict):
            return False
        for f in ("key","category","source_key","sourceKey",
                  "row_id","rowId","name","id","slug"):
            v=x.get(f)
            if isinstance(v,str):
                canon=re.sub(r"[^a-z0-9]+","_",
                             _fold_confusables(v).lower())
                if "slot12_pending_category" in canon \
                        or "featured_slot_12" in canon:
                    return True
        return False
    if len(slips or [])>64:
        return {x.get("key") for x in slips if isinstance(x,dict)}
    slot12_indexes={i for i,x in enumerate(slips or [])
                    if _slot12_like(x)}
    slot12_whole=[False]
    for i in slot12_indexes:
        x=slips[i]
        if (isinstance(x.get("legs"),(list,tuple)) and x["legs"]) \
                or any(x.get(f) for f in (
                    "code","booking_code","bookingCode","shareCode",
                    "share_code","link","loadUrl","load_url","href",
                    "url","booking_codes","bookingCodes")):
            slot12_whole[0]=True
    unique_fragments=set()
    for index,slip in enumerate(slips or []):
        if not isinstance(slip,dict): continue
        def collect(v,depth=0,parent=None):
            if depth>20 or over_cap[0]: return
            if isinstance(v,str):
                if parent in ("shortfall_reason","shortfallReason") \
                        and _builder_shortfall(v):
                    return
                if len(v)>20000:
                    over_cap[0]=True; return
                if index in slot12_indexes and v not in (
                        "slot12_pending_category",
                        "featured12_slot12_pending_category",
                        "featured12","named_exception",
                        "NAMED_EXCEPTION","Featured Slot 12","g1") \
                        and not re.fullmatch(
                            r"\d{4}-\d{2}-\d{2}-(early|main|late)-generation"
                            r"|[0-9a-fA-F-]{36}|[0-9A-Z]{26}",v):
                    if len(v)>500:
                        slot12_whole[0]=True
                    _folded=_fold_confusables(v)
                    _norm=re.sub(r"[-_:.#]+"," ",_folded.lower())
                    _norm=re.sub(r"\s+"," ",_norm)
                    _compact=re.sub(r"[^a-z0-9]","",_folded.lower())
                    if len(v)>500 or re.search(
                            r"\b(?:s12|sl ?12|slot ?12|twelfth|12th|"
                            r"watsap\w*|whatsap\w*|wapp|wa only|wa|"
                            r"extern\w*|mint\w*|dispatch\w*|"
                            r"booking codes?|codes? only|links? only|"
                            r"chats? only|lucky( only)?|feeling|"
                            r"off ?board|offsite|never booked|not booked|"
                            r"unbook\w*|non ?bookable|no booking|"
                            r"without( a)? code|code ?free|codeless\w*|"
                            r"chat( only)?|message only|messaging only|"
                            r"dm only|text only|telegram only|"
                            r"sms only|email only|channel only|"
                            r"broadcast only|share only|send only|"
                            r"sent only|outside board|private chat|"
                            r"pending code|exception code|"
                            r"code elsewhere|hidden code|"
                            r"sent elsewhere|messenger( only)?|signal only|discord only|instagram only|url only|href only|dms only|message me|text me|luck only|telegram( only)?|inbox only|via chat|group chat|outside the board|not on board|sent separately|off platform|elsewhere( only)?|phone only|mobile only|texted only|sent by text|private channel|slot dozen|direct message( only)?|telegrams only|signals only|inboxes only|dms|chat apps only|messages only|mail only|call( only| me)?|private( only| group| message| channel)?|members only|never on board|not bookable|off site|by chat|community only|broadcast( channel)?|no link|in chat|group only|signal|discord|instagram|facebook only|dm me|bonus code|secret( slip| code)?|row 12|slot xii|dozen|channel|status only|sent privately|t\.me|t me|wa me|slot (?:no|number) 12|signal group|chat group|off the board|delivered separately|hidden chat|vip chat|backchannel|unnamed slot|viber only|skype only|imo only|bot only|in the group|position 12)\b",
                            _norm) or any(x in _compact for x in (
                            "whatsapp","feelinglucky","sharecode",
                            "sportybet","externaldispatch","luckyonly",
                            "chatonly","nocode","linkonly","offboard",
                            "neverbooked","mintonly","bookingcode",
                            "slot12","sl12","s12only","namedexception",
                            "slottwelve")):
                        slot12_whole[0]=True
                if parent in ("narrative_summary","shortfall_reason",
                        "shortfallReason","reason") and not (
                        parent.startswith("shortfall")
                        and _builder_shortfall(v)):
                    for d in re.findall(
                            r"(?<![A-Za-z0-9])(?:12|[12])(?![A-Za-z0-9])",v):
                        fragments.append((d,index))
                for w in re.findall(r"[A-Za-z]+[0-9]*|[0-9]+[A-Za-z]+",
                                    _fold_confusables(v)):
                    words_seen[0]+=1
                    if words_seen[0]>20000:
                        over_cap[0]=True; return
                    if len(w)==1 and parent not in (
                            "narrative_summary","shortfall_reason",
                            "shortfallReason","reason","name","title",
                            "label","fixture","home","away","league",
                            "market","outcome","selection"):
                        continue
                    if w.lower() in (
                            "whatsapp","feelinglucky","sharecode",
                            "sportybet","externaldispatch") and (
                            index in slot12_indexes or parent in (
                                "shortfall_reason","shortfallReason")):
                        slot12_whole[0]=True
                    if index in slot12_indexes and parent in (
                            "narrative_summary","shortfall_reason",
                            "shortfallReason","reason") and re.fullmatch(
                            r"[A-Za-z0-9]{6}",w) and any(
                            c.isalpha() for c in w) and any(
                            c.isdigit() for c in w):
                        slot12_whole[0]=True
                    if index in slot12_indexes and w.lower()=="twelve":
                        slot12_whole[0]=True
                    if index in slot12_indexes and w.lower() in (
                            "slot","pending","category","named",
                            "exception"):
                        continue
                    if _is_identity_fragment(w.lower()):
                        unique_fragments.add(w.lower())
                        if len(fragments)>=2000 \
                                or len(unique_fragments)>64:
                            over_cap[0]=True; return
                        fragments.append((w.lower(),index))
            elif isinstance(v,dict):
                if index in slot12_indexes:
                    for k in v:
                        if isinstance(k,str) and k not in (
                                "key","name","row_id","rowId","section",
                                "slot","source_key","sourceKey","type",
                                "status","booking_eligible","legs",
                                "legs_count","legsCount","booking_code",
                                "code","shortfall_reason",
                                "shortfallReason","generation_id",
                                "generationId","category","id","slug",
                                "combined_odds","combinedOdds","loadUrl",
                                "load_url","link","href","url",
                                "booking_codes","bookingCodes","shareCode",
                                "share_code","narrative_summary","reason",
                                "note","fixture","market","outcome","odds",
                                "bookie_odds","league","home","away",
                                "specifier","target_legs","joint_hit_prob","slip_ev","bookingCode","bookingCodes","loadURL","booking_link","sportybet_link","sportyBetLink","share_url","booking_url","sportybetLink","targetLegs","jointHitProb","slipEv"):
                            collect(k,depth+1,"__key")
                for k,x in v.items():
                    if parent in ("outcomes","declared_partition",
                            "sharp_odds","sharp_market_odds") \
                            or str(k).lower() in ("whats","app",
                                "feeling","lucky","named","exception",
                                "external","dispatch","twelve"):
                        collect(str(k),depth+1)
                    collect(x,depth+1,str(k))
            elif isinstance(v,(list,tuple)):
                for x in v: collect(x,depth+1,parent)
        collect(slip)
    if over_cap[0]:
        return {index for index,slip in enumerate(slips or [])
                if isinstance(slip,dict)}
    marked=set()
    rows_by_word={}
    for word,index in fragments:
        rows_by_word.setdefault(word,set()).add(index)
    unique=list(rows_by_word)
    for word in unique:
        if len(rows_by_word[word])>1 \
                and _fragment_pair_claim(word,word):
            marked.update(rows_by_word[word])
    for n in range(len(unique)):
        for m in range(n+1,len(unique)):
            a,b=unique[n],unique[m]
            if _fragment_pair_claim(a,b):
                marked.update(rows_by_word[a])
                marked.update(rows_by_word[b])
    marked.update(_fragment_sequence_rows(fragments))
    marked.update(_fragment_shuffled_rows(fragments))
    slot12_words={w for w,i in fragments if i in slot12_indexes}
    slot12_frags=[w for w,i in fragments if i in slot12_indexes]
    if slot12_whole[0] or any(pair<=slot12_words for pair in (
            {"feeling","lucky"},{"share","code"},{"sporty","bet"},
            {"whats","app"},{"external","dispatch"})) or any(
            _fragment_pair_claim(a,b)
            for a in slot12_words for b in slot12_words) or (
            slot12_frags and (
                _fragment_sequence_claim(slot12_frags)
                or _fragment_shuffled_claim(slot12_frags))):
        marked.update(i for i,x in enumerate(slips or [])
                      if isinstance(x,dict))
    return marked

def render_featured12_html(board):
    """Featured-first presentation, all dynamic text escaped."""
    slips=(board or {}).get("slips") or []
    if not isinstance(slips,list) or len(slips)>256:
        return ('<section class="featured12"><h2>Featured 12</h2>'
                '<p>Unavailable. No code.</p></section>')
    out=['<section class="featured12"><h2>Featured 12</h2>']
    seen_keys=set(); dup_keys=_duplicate_disagree_keys(slips)
    cross_rows=_cross_row_fragment_indexes(slips)
    forged_board=any(isinstance(x,dict) and (
            x.get("key")=="slot12_pending_category" and (
                x.get("booking_code") or x.get("code")
                or x.get("status") in ("BOOKED","SHORT_SHIPPED")))
        for x in slips)
    for index,slip in enumerate(slips):
        if isinstance(slip,dict) and slip.get("key") in SLOT:
            if slip["key"] in seen_keys: continue
            seen_keys.add(slip["key"])
        if not isinstance(slip,dict) or _is_feeling_lucky(slip) \
                or _identity_conflict(slip):
            # Hard render refusal: allowlist only, omitted entirely.
            continue
        if forged_board:
            slip=_refuse_row(dict(slip),
              "forged featured row, refused")
        elif slip.get("key") in dup_keys or index in cross_rows:
            slip=_refuse_row(dict(slip),
              "duplicate featured row, refused")
        elif _is_named_exception_row(slip):
            slip=_refuse_row(dict(slip),
              "Featured slot 12 category not named yet; named exception row, never padded")
        title=SPEC[slip["key"]][1]
        if slip.get("status")=="SHORT_SHIPPED":
            title += " (%s/%s legs shipped)"%(_f(slip.get("legs_count")) or 0,_f(slip.get("target_legs")) or 0)
        out.append('<article class="featured-slip"><h3>%s</h3>'%_esc(title))
        out.append('<p>Status %s | legs %s | combined %s | joint %s | slip EV %s</p>'%(
          _esc(slip.get("status") if slip.get("status") in ("BOOKED","SHORT_SHIPPED","EMPTY","UNAVAILABLE","NAMED_EXCEPTION") else "EMPTY"),_f(slip.get("legs_count")) or 0,
          _esc(_f(slip.get("combined_odds"))),_esc(_f(slip.get("joint_hit_prob"))),_esc(_f(slip.get("slip_ev")))))
        if slip.get("shortfall_reason") and not _forbidden_text(str(slip["shortfall_reason"])) and not _code_shaped_text(str(slip["shortfall_reason"]),reason=True):
            out.append('<p>%s</p>'%_esc(slip["shortfall_reason"]))
        code=slip.get("booking_code")
        if slip.get("status") in ("BOOKED","SHORT_SHIPPED") \
                and _valid_leg_count(slip)>=1 \
                and isinstance(code,str) and re.fullmatch(r"[A-Z0-9]{6}",code):
            out.append('<p>Code %s</p>'%_esc(code))
            link="https://www.sportybet.com/ng/?shareCode="+code
            out.append('<p><a href="%s" rel="noopener noreferrer">SportyBet slip</a></p>'%html.escape(link,quote=True))
            if slip.get("key")=="singles_basket":
                for extra in (slip.get("booking_codes")
                        or slip.get("bookingCodes") or []):
                    if isinstance(extra,str) and extra!=code \
                            and re.fullmatch(r"[A-Z0-9]{6}",extra):
                        out.append('<p>Code %s</p>'%_esc(extra))
                        extra_link=("https://www.sportybet.com/ng/"
                                    "?shareCode="+extra)
                        out.append('<p><a href="%s" rel="noopener noreferrer">SportyBet slip</a></p>'%html.escape(extra_link,quote=True))
        out.append('<table><thead><tr><th>Fixture</th><th>Market</th><th>Odds</th><th>Devig</th><th>Model</th><th>EV</th><th>Sharp source</th><th>Sharp captured</th></tr></thead><tbody>')
        legs=slip.get("legs") if isinstance(slip.get("legs"),list) else []
        for leg in [x for x in legs if isinstance(x,dict)] if slip.get("status") in ("BOOKED","SHORT_SHIPPED") else []:
            _fx=str(leg.get("fixture") or ""); _mk=str(leg.get("market") or "")
            _exempt_mk=bool(re.fullmatch(r"(1st Half |2nd Half |Both Halves |Team Totals? )?(Over|Under) [0-9]+\.[0-9]( Yes| No)?",_mk.strip())) or _mk.strip() in ("Draw No Bet","Home or Draw")
            _oc=str(leg.get("outcome") or "")
            _exempt_oc=_oc.strip() in ("Draw No Bet","Home or Draw","Draw or Away") or bool(re.fullmatch(r"(Over|Under) [0-9]+\.[0-9]( Yes| No)?",_oc.strip()))
            _leg_toks=[w for w in _code_tokens(
                _fx+" "+("" if _exempt_mk else _mk)+" "
                +("" if _exempt_oc else _oc))
                if w.lower() not in ("v","vs")]
            _leg_shaped=_split_code_in(_leg_toks,False,True)
            out.append('<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>'%(
              _esc(_fx if not _leg_shaped and not _code_shaped_text(_fx,leg=True) else ""),
              _esc(_mk if not _leg_shaped and not _code_shaped_text(_mk,leg=True) else ""),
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
    forged_board=any(isinstance(x,dict) and (
            x.get("key")=="slot12_pending_category" and (
                x.get("booking_code") or x.get("code")
                or x.get("status") in ("BOOKED","SHORT_SHIPPED")))
        for x in result.get("slips") or [])
    dup_keys=_duplicate_disagree_keys(result.get("slips") or [])
    cross_rows=_cross_row_fragment_indexes(result.get("slips") or [])
    for index,slip in enumerate(result.get("slips") or []):
        if not isinstance(slip,dict):
            continue
        if slip.get("key") in SLOT:
            if slip["key"] in seen_keys:
                _refuse_row(slip,"duplicate featured row, first row wins")
                continue
            seen_keys.add(slip["key"])
        if forged_board:
            _refuse_row(slip,"forged featured row, refused")
            continue
        if slip.get("key") in dup_keys or index in cross_rows:
            _refuse_row(slip,"duplicate featured row, refused")
            continue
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
