"""Batch 5 analysis for GOAT AI daily pipeline, 5 Dec 2026 (118 fixtures, 16:00-17:30 WAT).
Rules: plan section 6 rules 13, 16-26. Poisson goals model (rule 20 attack/defence
estimator, shrunk to league mean + book-implied lambda); blended 1X2 (Poisson +
margin-removed book); rule-25 EV method for DNB/DC/refund markets; rule-22
combined score; rule-17 NO Under-direction selection ever; rule-18 pivot;
rule-21 every fixture gets a selection. Writes analysis_results/batch_5.json.
"""
import json, math, os, re, sys
# NE13: staged goat_scoring.py lives next to this driver; prefer it, fall
# back to the live pipeline dir (NE1 lands goat_scoring.py there).
sys.path.insert(0, "/home/hatch/workspace/goals/daily-oracle-report-pipeline/files")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import corners_pricing as _cp  # Batch C F-313 (flag-gated)
import goat_scoring as gs  # v4 (NE1): the single home for gate/score math
import goat_pricing as gp  # D25/A-fix (3 Dec 2026): halves_rate_shrunk is the
# single home for halves-rate shrinkage — the builders must call it, never
# re-implement the split.
import draw_rule as _dr  # F9: published draw rule (flagged OFF by default)
import independent_lambda as _il  # F6: independent lambda (flagged OFF by default)

# NE13: GOAT_RUN_DIR repoints the run folder (scratch re-runs / future
# runs); default is the 2 Dec run this driver was built for.
BASE = os.environ.get("GOAT_RUN_DIR", "/home/hatch/workspace/daily-runs/2026-12-02")
# Hard gate first, Peter 29 Dec 2026: no analysis without AI
# Mode enrichment for all acquired fixtures. Missing or
# pending enrichment fails closed before batch data loads.
from aimode_enrichment_owner import require_hard_gate
try:
    require_hard_gate(BASE, "analysis")
except ValueError as _gate_error:
    print("WITHHELD: %s" % _gate_error)
    sys.exit(2)
BATCH = json.load(open(os.path.join(BASE, "analysis_batches", "batch_5.json")))
IDS = BATCH["eventIds"]
FIX = {f["eventId"]: f for f in BATCH["fixtures"]}

EVENTS = json.load(open(os.path.join(BASE, "events.json")))
EV_BY_ID = {e["eventId"]: e for e in EVENTS if e["eventId"] in set(IDS)}
ENR = json.load(open(os.path.join(BASE, "enrichment_v2.json")))
FD = json.load(open(os.path.join(BASE, "football_data.json")))["blocks"]
MS = json.load(open(os.path.join(BASE, "msport_comparison.json")))
COV = json.load(open(os.path.join(BASE, "coverage.json")))

# Amendment A1 (5 Dec 2026): the story selector is part of the ENGINE.
# Its verdicts arrive in story_verdicts.json in the run folder
# (STORY_VERDICTS_PATH override); absent file = engine only, no story
# input. Shape per fixture (handoff contract): {market, outcome,
# confidence, findings: [{finding, evidence, source}], disagrees}.
def _load_story_verdicts():
    path = os.environ.get("STORY_VERDICTS_PATH",
                          os.path.join(BASE, "story_verdicts.json"))
    try:
        with open(path) as f:
            raw = json.load(f)
    except Exception:
        return {}
    if isinstance(raw, dict) and "verdicts" in raw:
        raw = raw["verdicts"]
    if isinstance(raw, list):
        return {v["eventId"]: v.get("story_verdict", v)
                for v in raw if isinstance(v, dict) and "eventId" in v}
    if isinstance(raw, dict):
        return {k: (v.get("story_verdict", v) if isinstance(v, dict) else v)
                for k, v in raw.items()}
    return {}
STORY_VERDICTS = _load_story_verdicts()

def pois(lam, k):
    return math.exp(-lam) * lam ** k / math.factorial(k)

def p_over(lam, line):
    if float(line) == int(float(line)):
        n = int(line)
        return 1 - sum(pois(lam, k) for k in range(n + 1)), pois(lam, n)
    n = int(line) + 1
    return 1 - sum(pois(lam, k) for k in range(n)), 0.0

def p_1x2(lh, la):
    ph = pd = pa = 0.0
    for h in range(0, 13):
        for a in range(0, 13):
            p = pois(lh, h) * pois(la, a)
            if h > a: ph += p
            elif h == a: pd += p
            else: pa += p
    return ph, pd, pa

def p_joint_exact(lh, la, side, line, over=True):
    """Exact P(result side AND total over/under line) from the Poisson
    grid (Fix 1, 3 Dec 2026 audit): sum pois(lh, h) * pois(la, a) over
    scorelines 0-12 each side matching the side and the total line.
    Replaces the independence x factor approximation (batch1-4 x1.05,
    batch5 x0.95, early x1.0), which errs by up to +/-34% with the sign
    depending on side. side may be 'Home'/'Draw'/'Away' or a DC pair
    ('Home/Draw', 'Home/Away', 'Draw/Away'). Same grid range as p_1x2
    above (0-12); cf. batch6 p_combo (0-8 grid)."""
    sides = side.split("/") if "/" in side else [side]
    tot = 0.0
    for h in range(13):
        for a in range(13):
            if not any((s == "Home" and h > a) or (s == "Away" and h < a)
                       or (s == "Draw" and h == a) for s in sides):
                continue
            if over and h + a <= line: continue
            if not over and h + a > line: continue
            tot += pois(lh, h) * pois(la, a)
    return tot

def margin_dist(lh, la):
    d = {}
    for h in range(0, 13):
        for a in range(0, 13):
            d[h - a] = d.get(h - a, 0.0) + pois(lh, h) * pois(la, a)
    return d

def p_half_win(lh1, la1):
    s = 0.0
    for h in range(0, 10):
        for a in range(0, 10):
            if h > a: s += pois(lh1, h) * pois(la1, a)
    return s

def ti(odds_list):
    """v4 (NE1): delegates to goat_scoring — the one margin-removal
    definition in the engine (adjudication defect 2)."""
    return gs.margin_removed_implied(odds_list)

def _is_live(odds):
    """Dead-odds guard (FIX-FIRST, review F4, 5 Dec 2026): a price is
    live only when it is a number > 1.0. Bookie emits 0.0
    (suspended/placeholder) and 1.0 lines; neither is a price and
    neither may enter a de-vig or a candidate — margin_removed_implied
    raises on odds <= 1.0 and 1.0/0.0 raises ZeroDivisionError, and this
    file has no try around the per-fixture loop, so one dead leg killed
    the whole batch. Same guard as analyze_batch6.py (5 Dec 2026)."""
    return odds is not None and odds > 1.0

def band_gap(imp_pct):
    # v4 (NE1): the SS15 interim band map lives in goat_scoring only.
    return gs.band_gap(imp_pct)

def lowvar(raw_pct, engine_lam=None, market_lam=None, thin=False):
    # FIX 5 Dec 2026 (§2(b), D-c/C1): LowVar is estimate-uncertainty
    # from the engine/market lambda disagreement (story lambda not yet
    # threaded — see goat_scoring.lowvar_component); raw_pct is only
    # the legacy fallback when no lambda is available.
    return gs.lowvar_component(raw_pct, engine_lam=engine_lam,
                               market_lam=market_lam, thin=thin)

def score(edge_pts, conf, data, lv, news):
    """v4 (NE1): edge_pts is the CALIBRATED edge — callers pass the
    cand() value_edge (calibrated), never the raw edge (adjudication
    defect 4). Clip/scale and weights are goat_scoring.combined_score's
    single definition."""
    total, bd = gs.combined_score(edge_pts, conf, data, lv, news)
    return total, round(bd["edge"], 1)

def book_lambda_from_over25(imp):
    """lambda whose P(Over 2.5) equals margin-removed implied prob."""
    lo, hi = 0.5, 6.0
    for _ in range(40):
        mid = (lo + hi) / 2
        if p_over(mid, 2.5)[0] < imp: lo = mid
        else: hi = mid
    return (lo + hi) / 2

def get_markets(eid, name):
    out = {}
    for m in EV_BY_ID[eid].get("odds", {}).get("markets", []):
        if m.get("name") == name:
            for k, v in m.get("outcomes", {}).items():
                out[k] = v
    return out

def has_market(eid, name):
    return any(m.get("name") == name for m in EV_BY_ID[eid].get("odds", {}).get("markets", []))

def live_market_id(eid, market_name, outcome):
    for m in EV_BY_ID[eid].get("odds", {}).get("markets", []):
        if m.get("name") == market_name and outcome in m.get("outcomes", {}):
            return m.get("id")
    return None


def best_line_dict(eid, c):
    """NE25: one evaluated family line as a structured record — the
    eligible (in-set, non-Under-direction) candidate with the highest
    combined score. raw_pct / imp_pct are already percents in this
    batch; pick() has already set conf / value_edge / score_breakdown /
    combined_score on the candidate. Returns None when there is no
    eligible line, or when the line's market cannot be resolved to a
    live market id (an unbookable line is not a source — fail-closed).
    The slip builder reads evaluated_families[<family>].best_line from
    this record (never the reason text) to source the three_odds slip."""
    if c is None:
        return None
    mid = live_market_id(eid, c["market"], c["outcome"])
    if mid is None:
        return None
    return {
        "market": c["market"], "market_id": str(mid),
        "specifier": c["specifier"], "outcome": c["outcome"],
        "odds": c["odds"], "raw_prob": c["raw_pct"],
        "implied_prob": c["imp_pct"],
        "combined_score": round(c["combined_score"], 2),
        "confidence": c["conf"], "value_edge": c["value_edge"],
        # D-75 (F-283): record the probability the confidence was
        # computed from (cand() already stores it as conf_basis:
        # P(win) for DC/DNB, raw otherwise), so the evidence audit
        # can re-derive the confidence.
        "conf_basis": c["conf_basis"],
        "raw_edge": c["raw_edge"],
        "score_breakdown": c["score_breakdown"],
    }

def market_entries(eid, name):
    return [m for m in EV_BY_ID[eid].get("odds", {}).get("markets", []) if m.get("name") == name]

def pct(x):
    return round(x * 100, 1)

def val(d, *keys):
    """drill into nested dicts; return .get('value') at the leaf if present."""
    cur = d
    for k in keys:
        if not isinstance(cur, dict) or k not in cur: return None
        cur = cur[k]
    if isinstance(cur, dict) and "value" in cur: return cur["value"]
    return cur

# ---------------------------------------------------------------- previews
# news scores per direction (100 = >=2 previews agree with that direction,
# 70 = mixed/neutral, 40 = previews lean the other way, 50 = silent).
# xg = preview-model expected goals (home, away) where a named model published them.
PREV = {
 'sr:match:73026162': {'n': 5, 'goals': 100, 'home': 70, 'away': 70, 'low': False, 'news': False, 'note': '5 previews; goals-heavy consensus (InBet, AccuratePredict, AITipster, thefootballpredictions, koralive): Carshalton conceded in 10/10 (koralive); AccuratePredict home 46%, BTTS 58%; thefootballpredictions slightly favours away (48 vs 40 pts) - mixed winner; no further previews exist'},
 'sr:match:73026164': {'n': 5, 'goals': 100, 'home': 100, 'away': 40, 'low': False, 'news': False, 'note': '5 previews; Cray unbeaten in 5 (Stadiro, MyGoal90, AITipster, bettingtips.today, InBet); H2H avg 4.4 goals, Over 2.5 in 4/5 H2H; bettingtips.today 4-2 Cray; no further previews exist'},
 'sr:match:73026166': {'n': 5, 'goals': 100, 'home': 100, 'away': 40, 'low': False, 'news': False, 'note': '5 previews; Borough 12 straight home wins (ebfc.co.uk official preview, AccuratePredict, AITipster, bettingtips.today, InBet); AccuratePredict home 56%, Over 2.5 62%; bettingtips.today 4-1; no further previews exist'},
 'sr:match:73026168': {'n': 6, 'goals': 100, 'home': 100, 'away': 40, 'low': False, 'news': False, 'note': '6 previews; LigaToday models 61.1% home; Wincomparator home 70.14%, Over 2.5 66%; mybets.today 74% home (Stadiro, AITipster, bettingtips.today also lean home); no further previews exist'},
 'sr:match:73026170': {'n': 5, 'goals': 100, 'home': 40, 'away': 100, 'low': False, 'news': True, 'note': '5 previews; Brentwood the form team - 4 straight wins, new manager Brett Munyard, Bradley Sach 10 goals (lewesfc.com official preview, MyGoal90, Stadiro, InBet, thefootballpredictions); thefootballpredictions favours away 64 vs 43; no further previews exist'},
 'sr:match:73026172': {'n': 5, 'goals': 100, 'home': 100, 'away': 40, 'low': False, 'news': False, 'xg': (2.74, 1.25), 'note': '5 previews; Pitchside Lab 69% home, score call 2-1, xG 2.74-1.25; Ramsgate 5th on 34 pts vs Three Bridges 20th on 14 pts (AITipster, Stadiro, InBet, bettingtips.today also lean home); no further previews exist'},
 'sr:match:73026174': {'n': 5, 'goals': 100, 'home': 100, 'away': 40, 'low': False, 'news': False, 'xg': (1.93, 1.32), 'note': '5 previews; Pitchside Lab 52% home, xG 1.93-1.32; mybets.today Over 2.5 71% (Stadiro, InBet, AITipster also lean home/goals); H2H favours Dulwich (won 4 of 6) - mild contradiction to the home lean; no further previews exist'},
 'sr:match:73026176': {'n': 5, 'goals': 40, 'home': 40, 'away': 100, 'low': False, 'news': False, 'note': '5 previews; CONTRADICTION on goals: MyGoal90 Over 2.5 in 9/10 and bettingtips.today Over 2.5 vs thefootballpredictions Under 2.5 tip; all agree Dartford (2nd, 40 pts vs 21st, 10 pts) (AITipster, Stadiro also lean away); no further previews exist'},
 'sr:match:73026178': {'n': 6, 'goals': 40, 'home': 40, 'away': 100, 'low': False, 'news': True, 'note': '6 previews; CONTRADICTION on goals: InBet Under 2.5 (H2H avg 1.65 goals) vs bettipsfootball Over 2.5 main prediction and AITipster high-scoring 3.7 avg; Leatherhead favoured; Whitehawk 22nd on 8 pts, 11 matches winless; theyscored: no missing players either side (Stadiro, prediction.football also lean away); no further previews exist'},
 'sr:match:73026180': {'n': 5, 'goals': 100, 'home': 100, 'away': 40, 'low': False, 'news': False, 'note': '5 previews; bettingtips.today 4-2 home, Over 2.5; Cheshunt lost 4 straight (AITipster, thefootballpredictions, InBet, Stadiro also lean home); no further previews exist'},
 'sr:match:73207488': {'n': 5, 'goals': 70, 'home': 70, 'away': 70, 'low': True, 'news': True, 'xg': (1.25, 1.03), 'note': '5 previews; conflicting totals: MyGoal90 leans low (Over 2.5 in 30% of last 10), NotBet market-derived Under 2.5 58.2%, vs Oracle7Prediction 2.93 total goals and Over 1.5 at 79%; Pitchside Lab xG 1.25-1.03; Oracle7 model 38/38 even on winner; Oracle7: no absences reported either side (Golsinyali also covered); no further previews exist'},
 'sr:match:73557242': {'n': 3, 'goals': 70, 'home': 100, 'away': 40, 'low': False, 'news': False, 'note': '3 previews; ScoreBat AI 68% home; Beasain 4 straight wins; Erandio 2 wins in 13 (Tipster24, Betting-insider also lean home); no further previews exist'},
 'sr:match:73581416': {'n': 4, 'goals': 70, 'home': 40, 'away': 100, 'low': False, 'news': False, 'note': '4 previews; Moscardo 2nd vs Sanse 17th on 8 pts; Statarea gives Moscardo 80%; fixture is UD Sanse B (reserve side) per Rubiscore/Sofascore (Betting-insider, Tipster24 also lean away); no further previews exist'},
 'sr:match:73582236': {'n': 5, 'goals': 70, 'home': 40, 'away': 100, 'low': True, 'news': False, 'note': '5 previews; InBet the only goals call (Under 2.5); Diocesanos 1 win in 13, 7 pts; Arandina won 5 of recent H2H (BananaGoal, Tips.gg, BetBallers, Betting-insider also lean away); no further previews exist'},
 'sr:match:73586712': {'n': 4, 'goals': 70, 'home': 40, 'away': 100, 'low': False, 'news': False, 'note': '4 previews; ScoreBat AI 50% away; Algar 3 straight defeats, conceded in 10 straight home matches (InBet, Tips.gg, Betting-insider also lean away); no further previews exist'},
 'sr:match:73586716': {'n': 5, 'goals': 70, 'home': 70, 'away': 70, 'low': False, 'news': False, 'note': '5 previews; PeakyBet/TopFootballApp give Santomera ~50-51% but PeakyBet notes Bala Azul stronger on form/attack/defence/H2H (unbeaten in last 4 H2H); TopFootballApp Over 2.5 48% vs Under 52% (coin flip); TheyScored forecast 2-1 (AIScore, UnionStat also covered); no further previews exist'},
 'sr:match:74088446': {'n': 5, 'goals': 70, 'home': 70, 'away': 70, 'low': True, 'news': False, 'note': '5 previews; AITipster low-scoring tendency (2.3 avg); Scorestrike leans Under 2.5; TheyScored predicts 1-1; mild winner split - ScoreBat dead even 34/31/35, marginal away, vs AITipster home edge; Lupeni have 10 clean sheets, fewest conceded (8) (Stadiro also covered); no further previews exist'},
 'sr:match:74436844': {'n': 5, 'goals': 70, 'home': 100, 'away': 40, 'low': True, 'news': False, 'xg': (1.21, 0.54), 'note': '5 previews; DeepPitch home 53%, xG 1.21-0.54, Over 2.5 30.9%, most likely score 1-0; MyGoal90 leans low; TheyScored tip 0-0; AccuratePredict BTTS 58% (Stadiro also leans home); no further previews exist'},
 'sr:match:75811932': {'n': 4, 'goals': 70, 'home': 100, 'away': 40, 'low': False, 'news': True, 'note': '4 previews; second leg of the play-off - Sweden lead 2-0 from the first leg on 1 Dec 2026 (Scottish FA, Sky Sports, Verdecto); Sweden won all 6 H2H (16-1 aggregate); Scotland captain Caroline Weir injured/unavailable, Beth Lumsden maiden call-up, Kirsty Maclean a fitness doubt; Scotland need to win by 3, a 2-goal win means extra time (ScoreBat also leans home); no further previews exist'},
 'sr:match:76126302': {'n': 4, 'goals': 40, 'home': 100, 'away': 40, 'low': False, 'news': False, 'xg': (2.0, 1.0), 'note': '4 previews; CONTRADICTION on goals: Forepitch Over 2.5 57% (xG 2.0-1.0) vs SportsGambler Under 2.5 in its bet builder; Walsall 5th on 27 pts vs Crawley 24th on 14 pts; 5 straight H2H draws; Forepitch: no team news yet (Futbol24, UpTheSaddlers forum also lean home); no further previews exist'},
 'sr:match:76161584': {'n': 4, 'goals': 70, 'home': 100, 'away': 40, 'low': True, 'news': False, 'xg': (1.69, 0.83), 'note': '4 previews; SteadyPredict home 60%, xG 1.69-0.83, best tip Under 3.5 (75%); KickoffHour Under 2.5 58%, home 55%; Zeljeznicar lost their last 5, scoring 0.3 goals/game; thefootballpredictions Over 2.5 53% - mild totals disagreement (OddsmithHQ xG 1.6/0.8 agrees); KickoffHour: no team news or injuries read; no further previews exist'},
 'sr:match:76511408': {'n': 5, 'goals': 40, 'home': 100, 'away': 40, 'low': False, 'news': True, 'xg': (2.42, 1.27), 'note': '5 previews; CONTRADICTION on goals: betting.co.uk recommends Under 2.5 vs Accurena Over 2.5 65% (xG 2.42-1.27, 3.7 expected goals), TipIQ O2.5 60%, SportPremi Over 1.5 86%; Chesterfield won 5 straight; Cheltenham lost 4 of 5; FootballPredictions: Alfie Pond picked up a knock vs Exeter, McFadzean the substitute; Freddy Wilcox and Ryan Broom expected back for Cheltenham; no further previews exist'},
 'sr:match:76511412': {'n': 5, 'goals': 100, 'home': 100, 'away': 40, 'low': False, 'news': False, 'xg': (1.7, 1.1), 'note': '5 previews; Forepitch Over 2.5 54%, BTTS 56%, xG 1.7-1.1; Accurena Over 2.5 66%, BTTS 68% (xG 2.03-1.74); TipIQ O2.5 59%; Wigan unbeaten in 5; Barnsley lost 6 away in a row and conceded in 18 straight; Forepitch: no news yet (betting.co.uk, wiganathleticnews also lean home/goals); no further previews exist'},
 'sr:match:76511414': {'n': 4, 'goals': 70, 'home': 70, 'away': 70, 'low': True, 'news': True, 'note': '4 previews; CONTRADICTION on winner: Sports Mole says Exeter 2-1 (its data analysis gives Exeter 41.71%) vs Toffeeweb and betting.co.uk picking Stevenage (win / win to nil); thefootballfaithful picks Exeter or draw, 1-0; goals lean low: Toffeeweb Under 2.5, thefootballfaithful Under 2.5; team news: Exeter without Reece Cole, Jack Fitzwater, Anthony Scully, Gwion Edwards; Stevenage without Luther James-Wildin, Dan Kemp, Jordan Roberts, Chem Campbell; Stevenage captain Carl Piergianni returns from a one-match ban; no further previews exist'},
 'sr:match:76511418': {'n': 4, 'goals': 100, 'home': 100, 'away': 40, 'low': False, 'news': True, 'xg': (1.6, 1.54), 'note': '4 previews; Accurena Over 2.5 63%, BTTS 64%, xG 1.60-1.54, 3.1 expected goals; Sports Mole and Toffeeweb both 2-1 York; York won both meetings last season 5-0 and 3-0; Carlisle had a 7-game winning streak mid-October to late November; York without Craig Hewitt and Morgan Williams (knee); Carlisle missing Bevis Mugabi, Morgan Feeney (hamstring), Leo Duru (hamstring), Micah Obiero (ankle), Junior Luamba (hamstring) (betting.co.uk also covered); no further previews exist'},
 'sr:match:76511426': {'n': 4, 'goals': 70, 'home': 40, 'away': 100, 'low': False, 'news': True, 'note': "4 previews; Toffeeweb and Futbol24 pick Mansfield 1-2; Mansfield unbeaten in last 8 vs Colchester (W3 D5); Mansfield top scorer Michael Smith out with a groin injury, Kyle Knoyle suspended, Luca Akins out since September with a hamstring injury; Colchester's Ben Perry suspended, five Colchester players out per Toffeeweb; goals mixed: BTTS Yes favoured but Mansfield scoreless in their last 2 (Sports Mole, betting.co.uk also covered); no further previews exist"},
 'sr:match:76511428': {'n': 4, 'goals': 100, 'home': 100, 'away': 40, 'low': False, 'news': True, 'note': "4 previews; Sports Mole 3-1 Rochdale; Toffeeweb 2-1 Rochdale (DNB); Futbol24 home win + BTTS Yes; near-tie contradiction: Sports Mole's data analysis narrowly favours Newport 38.53% vs Rochdale 38.07%; Rochdale lengthy absentee list: Sam Beckwith, Dan Moss, Charlie Tasker, Laurence Maguire, Sam Sherring, Nils Ramming, Will Jenkins, Emmanuel Dieseruvwe, Devante Rodney; Newport's Ciaran Brennan unlikely, Aaron Lewis and Kion Etete fitness hopes; Rochdale have no permanent manager - Ian Watson sacked, interim team Carl Magnay/Ben Mangan/Josh Lillis with back-to-back 2-1 wins; Newport won the opening-day meeting 3-0 (betting.co.uk also covered); no further previews exist"},
 'sr:match:76511432': {'n': 4, 'goals': 100, 'home': 70, 'away': 70, 'low': False, 'news': True, 'note': "4 previews; CONTRADICTION on winner: Sports Mole editorial says Orient 1-2 but its own data analysis favours Port Vale 47.53%; Toffeeweb and WhichBookie pick Orient 1-2; goals lean over: WhichBookie Over 2.5; Vale scored 12 in last 5, Orient 15 in last 5, BTTS in 5/5 Orient matches; Vale's Connor Hall injured; Orient's Graham and Dovin miss per Toffeeweb; Isaac Hayden may return; rotation expected on both sides (betting.co.uk also covered); no further previews exist"},
 'sr:match:76511434': {'n': 4, 'goals': 100, 'home': 100, 'away': 40, 'low': False, 'news': True, 'note': "4 previews; Sports Mole 3-1 Grimsby; Toffeeweb Grimsby DNB 2-1, BTTS Yes; betting.co.uk Grimsby win; Grimsby 7 unbeaten in League Two, 4th; Oldham 22nd, winless in 5; Grimsby without Jamie Walker, Edon Pruti, Doug Tharme, Kieran Green; Oldham's Donervon Daniels, Ryan Delaney, Oliver Norburn, Jack Stevens out; Oldham's Kavanagh has 6 league goals (gtfc.co.uk official preview also covered); no further previews exist"},
 'sr:match:76511436': {'n': 4, 'goals': 40, 'home': 70, 'away': 70, 'low': False, 'news': True, 'note': "4 previews; CONTRADICTION on goals: betting.co.uk Under 2.5 vs Toffeeweb/thefootballfaithful 1-2 scorelines (3 goals) and BTTS Yes; Shrewsbury conceded 7 goals in their last 2 and BTTS landed in 5/5 Shrewsbury matches; away lean: Toffeeweb and thefootballfaithful pick Burton DNB, 1-2; Sports Mole says 1-1 with Burton winning on penalties; Shrewsbury's Josh Ruffels an injury doubt; Burton's Raphael Rodrigues and Will Collar knocks, Danny Rowe out; no further previews exist"},
 'sr:match:76511442': {'n': 5, 'goals': 40, 'home': 70, 'away': 70, 'low': False, 'news': True, 'note': "5 previews; CONTRADICTION on winner: Sports Mole and Sportskeeda pick Bristol Rovers 1-2 (BTTS yes, Over 2.5) vs Toffeeweb Rotherham DNB 1-0 and SportsGambler Rotherham +0.25 AH, BTTS No, Under 2.5, 1-0; CONTRADICTION on goals too (Over 2.5 vs Under 2.5); Rotherham without Ewan Otoo, Joe Rafferty, Ossama Ashley, Jamie Jellis, Fabio Tavares; Rovers without Jack Aitchison, Keenan Gough, Riley Harbottle, Ben Purrington; Rovers won September's meeting 1-0 (betting.co.uk also covered); no further previews exist"},
 'sr:match:76511444': {'n': 5, 'goals': 70, 'home': 40, 'away': 100, 'low': False, 'news': True, 'xg': (1.77, 1.6), 'note': '5 previews; Stockport favoured throughout - Sportskeeda, Accurena (xG 1.77-1.60, Over 2.5 63%, BTTS 67%, 1-2), SteadyPredict (xG 1.59-1.58, Over 2.5 61%), TuringStats (8/10 models 1-2, Over 2.5 60%); OptimaGoal dissents on goals (Under 2.5) while still picking Stockport; Stockport won 3-1 at Reading on 14 Nov; OptimaGoal reports no absences on either side; no further previews exist'},
 'sr:match:76661162': {'n': 4, 'goals': 70, 'home': 40, 'away': 100, 'low': True, 'news': True, 'note': "4 previews; Sports Mole 0-2 Oxford (data model Oxford 40.36%); Oxford 3rd, 13 unbeaten, can go top; Peterborough 23rd, 3 wins in 16, winless at home in 6; Peterborough without Tom O'Connor and Danny Ormerod; Oxford's Cameron Brannagan back from suspension; O'Donkor scored in 3 of last 4; goals lean low: Betting.co.uk 1st half Under 0.5; AceFootball notes Peterborough's last 3 all Under 2.5 (oufc.co.uk official preview also covered); no further previews exist"},
 'sr:match:76714880': {'n': 5, 'goals': 70, 'home': 40, 'away': 100, 'low': False, 'news': False, 'xg': (1.2, 1.4), 'note': '5 previews; Salford favoured - Forepitch 39%, xG 1.2-1.4, score 1-2, Over 2.5 50%, BTTS 56%; FootyMath 42%, xG 1.30-1.39; WinnScore 37%, Over 2.5 52%; FootballFallout model slightly leans Tranmere 36.2% vs 34.0% but its external forecast leans Salford 42.7%; Salford 2nd on 33 pts vs Tranmere 9th on 25; Tranmere winless in 4 vs Salford; Forepitch: no news on injuries yet (betting.co.uk also covered); no further previews exist'},
 'sr:match:76937380': {'n': 5, 'goals': 40, 'home': 100, 'away': 40, 'low': False, 'news': False, 'note': "5 previews; CONTRADICTION on goals: bettingtips.today 2-2, Over 2.5, BTTS yes; thefootballpredictions Over 2.5 (57 pts), 2-0; AITipster high-scoring tendency (3.1 avg) vs AccuratePredict Under 2.5 71%; home lean: AITipster Manama advantage, thefootballpredictions home 51 pts, AccuratePredict home 38% vs 30%; bettingtips.today's 2-2 draw call is the winner dissent; Manama lost all 3 home league matches; East Riffa no goal in 4, winless in 4 (Stadiro also covered); no further previews exist"},
 'sr:match:76937382': {'n': 5, 'goals': 70, 'home': 100, 'away': 40, 'low': False, 'news': False, 'xg': (2.5, 0.9), 'note': '5 previews; Oddsmith Muharraq 71%, xG 2.5-0.9, Over 1.5 85%, 2-0; thefootballpredictions Over 2.5 (87 pts), 2-1; InBet Muharraq win 1.21, H2H avg 2.65 goals, Under 2.5 - mild totals disagreement; Muharraq won last 4, unbeaten in 6; H2H Muharraq 3 wins, 1 draw, Aali never won (Stadiro, JadwalLive also covered); no further previews exist'},
 'sr:match:77146784': {'n': 3, 'goals': 70, 'home': 70, 'away': 70, 'low': True, 'news': False, 'xg': (1.02, 0.81), 'note': "3 previews; Pitchside Lab home 38%, xG 1.02-0.81, score 1-0; AccuratePredict home 46%, BTTS 58%; CONTRADICTION: Statarea's form-based 1X2 (10/20/70 to Boujaad) contradicts the home lean; low-scoring: expected total 1.83, goal bands 0-1 30%/2-3 50%; Khenifra 16th on 5 pts vs Boujaad 13th on 8; no further previews exist"},
 'sr:match:77146786': {'n': 4, 'goals': 70, 'home': 100, 'away': 40, 'low': True, 'news': False, 'note': '4 previews; ScoreBat AI home 37%; AITipster home advantage (60% home win rate), low-scoring tendency (2.3 avg); MyGoal90 leans low (Over 2.5 in 30% of last 10), Ben Guerir 3 wins in 5 at home; H2H last 5: 1 win each, 3 draws, BTTS in 5/5; AITipster notes USM Oujda edge on form (FootballStatsCentral Over 2.5 30% also leans low); no further previews exist'},
 'sr:match:77383466': {'n': 3, 'goals': 70, 'home': 70, 'away': 70, 'low': True, 'news': False, 'note': '3 previews; semi-final 2nd leg - Leon won the 1st leg 1-0 on 2 Dec (SportPremi); SportPremi Under 3.5 77%, 2.3 avg goals; ScoreProb 40/29/31 slight home lean; FootballStatsCentral: Chivas won 3 of last 4 H2H, Leon lost last 3 home matches - H2H vs first-leg tension; no further previews exist'},
 'sr:match:77419596': {'n': 5, 'goals': 100, 'home': 70, 'away': 70, 'low': True, 'news': False, 'xg': (0.77, 1.17), 'note': '5 previews; all lean low: Eskape.pro Under 2.5 69%, xG 0.77-1.17, most likely 0-1; AccuratePredict Under 2.5 71%; DeepPitch Over 2.5 27.6%, xG 0.84-0.84, most likely 0-0; winner split: Eskape (away 44%) and ScoreBat (away 40%) lean Medhin, AccuratePredict leans home 38% vs 30%, DeepPitch and AfricaSoccer dead even; Welwalo winless in 8, no goal in last 3 home; Medhin conceded in last 5; no further previews exist'},
 'sr:match:75646776': {'n': 5, 'goals': 70, 'home': 100, 'away': 40, 'low': True, 'news': True, 'note': '5 previews; second leg of the play-off - Austria won the first leg 1-0 on 1 Dec (FIFA.com, Verdecto, Oraclo); a draw sends Austria through, Switzerland need to win by 2 (a 1-goal win means extra time); MyBets.today Austria 68%, Under 2.5 60%, BTTS No 65%, 1-0; EuropeSays: Austria ranked 25th, Switzerland just behind, no clear favourite in the tie; Söndergaard and Campbell quoted; no further previews exist'},
 'sr:match:76998848': {'n': 6, 'goals': 40, 'home': 70, 'away': 70, 'low': False, 'news': True, 'note': '6 previews; CONTRADICTION on winner: NotBet market forecast favours Saham 43.3% (H2H 11 meetings: Saham 7 wins) vs MyGoal90/ScoreBat/JadwalLive favour Musannah (ScoreBat AI 48%; Musannah 3W 2D 0L last 5, H2H last 5: 3 wins 2 draws); CONTRADICTION on goals: NotBet Under 2.5 62.5% vs MyGoal90 Over 2.5 60%, BTTS 80%; Stadiro squad news: no injuries or suspensions reported for Musannah; Musannah 11th on 8 pts, Saham 3rd on 13 (Riyadaty also covered); no further previews exist'},
 'sr:match:72477664': {'n': 4, 'goals': 70, 'home': 70, 'away': 70, 'low': True, 'news': False, 'xg': (1.28, 1.22), 'note': '4 previews; CONTRADICTION on winner: Futbol24 picks Sabadell (unbeaten at home, 3W 4D) and BetMines gives Sabadell 41% vs xg.football (Eibar AH2(0), likely 0-1, xG 1.28-1.22) and SportsGambler (Eibar +0.25 AH, 1-0) lean Eibar; goals lean low: BetMines Under 2.5 60%, Futbol24 BTTS No; Eibar 5th on 27 pts vs Sabadell 13th on 20; no further previews exist'},
 'sr:match:72478760': {'n': 5, 'goals': 40, 'home': 100, 'away': 40, 'low': False, 'news': True, 'note': '5 previews; all pick Rayo - Sportskeeda 1-0, Sports Mole 2-1, Sportytrader 50.42%, Toffeeweb 2-1; CONTRADICTION on goals: Sportskeeda Under 2.5 + BTTS No vs Toffeeweb Over 2.5 + BTTS Yes (Sports Mole 2-1 also over); Rayo without Augusto Batalla, Luiz Felipe (injury), Sergio Camello (suspended), Randy Nteka a major doubt; Levante without Jeremy Toljan, Manu Sanchez, Oriol Rey, Petar Ratkov and Ivan Romero to be assessed; Levante winless in 7 away (Sportmetrics ratings also favour Rayo); no further previews exist'},
 'sr:match:73556526': {'n': 5, 'goals': 70, 'home': 70, 'away': 70, 'low': False, 'news': False, 'note': "5 previews; winner split: MyGoal90 form leans Revilla (4 wins in a row, 3.2 goals/game) and Statarea's Revilla table gives 60%, vs Stadiro H2H (Torina won 6 of last 10 league meetings) and Statarea's Torina table (10/60/30); SportPremi Over 1.5 78%; Revilla 3rd on 27 pts vs Torina 9th on 16, Torina lost last 3; MyGoal90: Over 2.5 in 50% of last 10 (Tips.gg also covered); no further previews exist"},
 'sr:match:75174762': {'n': 5, 'goals': 100, 'home': 40, 'away': 100, 'low': False, 'news': False, 'xg': (1.44, 1.46), 'note': '5 previews; Baniyas favoured throughout - Accurena 1-2, xG 1.44-1.46, Over 2.5 58%, BTTS 61%; SteadyPredict 1-2, xG 1.45-1.55, Over 2.5 59%; BravePredict 0-1; Oddsmith Baniyas +1.5, 1-1; H2H last 14: Baniyas 10 wins; both in the relegation zone, 1 pt apart (Stadiro also covered); no further previews exist'},
 'sr:match:75174764': {'n': 5, 'goals': 100, 'home': 100, 'away': 40, 'low': False, 'news': False, 'xg': (2.14, 1.17), 'note': '5 previews; Sharjah favoured throughout - Accurena 2-1, xG 2.14-1.17, Over 2.5 62%, BTTS 63%, home 63%; SteadyPredict and OddVora identical 2-1/63%; Oddsmith BTTS Yes 69%, xG 2.4-1.4; Sharjah 3rd/4th on 18 pts, won last 3; H2H last 14: Sharjah 10 wins (Stadiro also covered); no further previews exist'},
 'sr:match:71998310': {'n': 5, 'goals': 100, 'home': 100, 'away': 40, 'low': False, 'news': False, 'xg': (2.32, 0.74), 'note': '5 previews; CSKA favoured throughout - Oddsmith 78%, xG 2.6-0.6, 2-0; Accurena 2-0, xG 2.32-0.74, Over 2.5 62%; BravePredict 2-0; SteadyPredict 3-0, Over 2.5 63%; OddVora 2-0; CSKA 2nd on 35 pts (unbeaten) vs Septemvri 12th on 12; H2H 0-3 in August; no further previews exist'},
 'sr:match:72041300': {'n': 5, 'goals': 100, 'home': 40, 'away': 100, 'low': False, 'news': True, 'xg': (0.8, 2.7), 'note': '5 previews; Feyenoord favoured throughout - Forepitch 78%, xG 0.8-2.7, Over 2.5 68%, BTTS 53%, 1-3; Footyntel 88%, 0-4, Over 2.5 87%; Sportskeeda 1-3, Over 2.5; The Pundit 50%, 1-2, Over 2.5 69%; Sportytrader BTTS pick, Feyenoord 67.75%; Willem bottom on 4 pts, winless in 14; Feyenoord winless in 8 but 6th; Forepitch team news: Willem 5 out/doubtful incl. Jari Schuurman, Feyenoord 6 out/doubtful; no further previews exist'},
 'sr:match:72225472': {'n': 5, 'goals': 40, 'home': 70, 'away': 70, 'low': False, 'news': True, 'note': '5 previews; CONTRADICTION on goals: Oddsmith Under 2.5 63% (xG 1.1-1.1, 1-1) vs bettingtips.today 2-2, Over 2.5, BTTS Yes; winner split: SteadyPredict (0-1, xG 1.12-1.26) and Futbol24 (away 2.43) lean Kiryat Shmona, Oddsmith dead even 35/32/34, bettingtips.today a draw; both level on 7 pts; Stadiro squad news: no injuries or suspensions reported either side; no further previews exist'},
 'sr:match:72531046': {'n': 4, 'goals': 100, 'home': 40, 'away': 100, 'low': False, 'news': True, 'note': '4 previews; Benfica favoured throughout - Sportskeeda 1-3, Over 2.5; FootballWhispers 1-3, Over 2.5; Toffeeweb 0-3, Over 2.5; Bueon market consensus Benfica 82%; Nacional winless in 24 H2H (22 losses, 2 draws since Aug 2010); Benfica 2nd on 31 pts, Pavlidis 13 league goals; Barreiro out and Barrenechea doubtful for Benfica; Leo Santos and Ulisses injured for Nacional; no further previews exist'},
 'sr:match:72559284': {'n': 5, 'goals': 70, 'home': 70, 'away': 70, 'low': True, 'news': True, 'xg': (1.31, 1.14), 'note': '5 previews; near coin-flip - Verdict.football 39/29/32, xG 1.31-1.14, Over 2.5 44%, 1-1; AITipster low-scoring (1.9 avg), slight Barakaldo edge (60% home win rate); Stadiro: Barakaldo unbeaten in 7, Bilbao B 3 clean sheets in a row, 1 pt apart (8th 21 vs 4th 22); Oyono suspended/banned for Bilbao Athletic (NerdyTips, BananaGoal); no further previews exist'},
 'sr:match:72680346': {'n': 4, 'goals': 100, 'home': 70, 'away': 70, 'low': False, 'news': False, 'xg': (1.48, 1.51), 'note': '4 previews; essentially even - OddVora 39/24/38, xG 1.48-1.51, Over 2.5 56%, BTTS 60%, 2-1; SteadyPredict 40/24/36, xG 1.49-1.48; Oddsmith 37/26/36, Over 1.5 81%, 1-1; NoFluffPicks gives the form edge to Wehen (2 pts/game vs 1; 1.87 goals/game vs 1.27); goals lean over: Over 2.5 56%, total 3.0; no further previews exist'},
 'sr:match:72882662': {'n': 2, 'goals': 70, 'home': 100, 'away': 40, 'low': False, 'news': False, 'note': '2 previews; stats pages only, no dedicated preview - Statarea: Depor 8W 1D 1L (2.1 scored, 0.6 conceded), Oviedo 6W 2D 2L (2.0/0.8); Statarea 1X2 80/10/10 to Depor; goal bands 0-1 30%, 2-3 50%, 4+ 20% (Tipster24 mirrors the same stats); no further previews exist'},
 'sr:match:72885926': {'n': 2, 'goals': 70, 'home': 100, 'away': 40, 'low': False, 'news': False, 'note': '2 previews; stats pages only, no dedicated preview - Statarea: Castellon 5W 2D 3L (1.9 scored, 1.2 conceded; 7 of 10 matches Over 2.5), San Francisco 3W 1D 6L (0.9/1.4); Statarea 1X2 50/20/30 to Castellon; Castellon home form 4W 0D 1L (2.2/0.6); Footlive H2H: San Francisco lost 0-1 to Elche and 1-3 to Real Murcia, Castellon 0-0 Kelme and 3-0 Academico Murcia; no further previews exist'},
 'sr:match:73068266': {'n': 4, 'goals': 70, 'home': 70, 'away': 70, 'low': True, 'news': True, 'note': '4 previews; MyGoal90 leans low (Over 2.5 in 30% of last 10), Teruel slight favourites at 1.95; InBet picks the draw (3.20); Stadiro: Teruel 20th on 8 pts, Torremolinos 18th on 11, both on winless runs; H2H 0-1-1 to Torremolinos; Teruel 0.36 goals/game; Dioni red-card ban for Torremolinos (BananaGoal); no further previews exist'},
 'sr:match:73553888': {'n': 4, 'goals': 70, 'home': 70, 'away': 70, 'low': True, 'news': False, 'note': '4 previews; CONTRADICTION on winner: AccuratePredict home 46% vs TheyScored 1-2 away vs Statarea 1X2 30/20/50 to Barco; MyGoal90 leans low (Over 2.5 in 30% of last 10; H2H 1.4 avg goals); AccuratePredict BTTS 58%; Barco 3rd on 22 pts vs Viveiro 18th on 11; no further previews exist'},
 'sr:match:73560486': {'n': 7, 'goals': 70, 'home': 100, 'away': 40, 'low': True, 'news': False, 'note': "7 previews; Illescas favoured - MyGoal90 (H2H 4-0-1, 3.4 avg), AccuratePredict home 46%, PeakyBet 49% tip 1X, TipStadium 1X 84%, ExpertFootballTips double chance Illescas or draw, Tips.gg H2H: Illescas won both meetings; OddsGPT dissents as a value lean (Marchamalo 37% model vs 21.4% market, 'No Primary Bet'); goals lean low: MyGoal90 Over 2.5 30%, PeakyBet Over 2.5 46%; Illescas 3W 1D 1L last 5, Marchamalo 0W 1D 4L; no further previews exist"},
 'sr:match:73563070': {'n': 6, 'goals': 70, 'home': 40, 'away': 100, 'low': False, 'news': False, 'xg': (1.2, 1.5), 'note': '6 previews; CONTRADICTION on winner: AccuratePredict home 46% vs MrSuperTips (Vianes 37.7%, xG 1.2-1.5, 1-2), TopFootballApp (Vianes 51%, Over 2.5 55%), TipStadium (X2 79%), OddAlerts (Vianes 52%), Statarea (1X2 0/0/100 to Vianes); Comillas bottom: 0W 1D 9L, 0.5 scored/2.2 conceded; Vianes 2W 2D 9L; no further previews exist'},
 'sr:match:72723362': {'n': 6, 'goals': 100, 'home': 70, 'away': 100, 'low': False, 'news': True, 'xg': (1.43, 2.0), 'note': '6 previews; Fenerbahce win and goals agreed (BTTS yes, Over 2.5); Basaksehir on a 4-match winning run, both level on 23 pts; Fenerbahce best attack with 34 goals in 13 rounds; Basaksehir without Operi and Sari (injury) — Sportsmole, Dailysports, TelecomAsia, OptimaGoal, Pulse, Verdict; no further previews exist'},
 'sr:match:72036330': {'n': 8, 'goals': 70, 'home': 100, 'away': 40, 'low': False, 'news': True, 'xg': (1.84, 0.71), 'note': '8 previews; Lille win agreed (5th, 21 pts vs Auxerre 16th, 11 pts, 5 without a win); goals mixed, Over 2.5 47-58% — Sportytrader, Sportsmole, Forepitch, Tactical-Insights, TipsQuant, Verdict, Dailysports, ThePundit; no further previews exist'},
 'sr:match:71925128': {'n': 6, 'goals': 40, 'home': 100, 'away': 40, 'low': False, 'news': True, 'xg': (1.98, 0.9), 'note': '6 previews; AGF win agreed (3 straight wins) but goals contradict: Sportytrader BTTS and OptimaGoal Over 2.5 vs Oddsmith Under 2.5 (53%) and FootballIntelligence Over 2.5 only 35%; Randers won 4 of last 5 H2H — Sportytrader, OptimaGoal, Oddsmith, OddVora, SteadyPredict, FootballIntelligence; no further previews exist'},
 'sr:match:75646774': {'n': 2, 'goals': 70, 'home': 100, 'away': 40, 'low': False, 'news': False, 'note': '2 previews; Norway win agreed (VersusApp 46% Norway, 30% Wales; BTTS 58%, most likely 2-0); other results covered only the 1 Dec reverse fixture and were excluded — VersusApp, AccuratePredict; no further previews exist'},
 'sr:match:73258906': {'n': 5, 'goals': 100, 'home': 100, 'away': 40, 'low': False, 'news': False, 'xg': (2.45, 0.52), 'note': '5 previews; Sundowns win and goals agreed (74-80% win, Over 2.5 57-62%) — Verdict, Oddsmith, MatchIQ, AccuratePredict, DailyLotto; no further previews exist'},
 'sr:match:73160518': {'n': 6, 'goals': 100, 'home': 100, 'away': 40, 'low': False, 'news': False, 'xg': (2.01, 0.98), 'note': '6 previews; APOEL win and goals agreed (APOEL 2nd, 24 pts vs Olympiakos 11th, 10 pts; APOEL last 5 WW DWW) — Accurena, SteadyPredict, OddVora, TheFootballPredictions, Oddsmith, BettingTips.today; no further previews exist'},
 'sr:match:72302710': {'n': 7, 'goals': 100, 'home': 40, 'away': 40, 'low': False, 'news': True, 'xg': (1.88, 1.49), 'note': '7 previews; goals agreed high (Over 2.5 67-69%, BTTS 66-67%) but winner contradicts: Futbol24, Accurena, OddVora, FootballAN lean Ujpest vs Forebet 50% Paksi and Pitchside Lab Paksi 41% vs Ujpest 35%; injuries per Forebet: Bode (muscle tear), Bevardi (cruciate) — Futbol24, Forebet, Accurena, Dailysports, Pitchside Lab, OddVora, FootballAN; no further previews exist'},
 'sr:match:72345608': {'n': 5, 'goals': 100, 'home': 100, 'away': 40, 'low': False, 'news': True, 'xg': (2.2, 0.9), 'note': '5 previews; Hartberg win and goals agreed (Hartberg 4th, 21 pts vs GAK 11th, 10 pts, 5 straight losses; Hartberg unbeaten in 7 H2H) — Futbol24, SportsGambler, OptimaGoal, Oddsbrio, TipIQ; no further previews exist'},
 'sr:match:73093194': {'n': 7, 'goals': 70, 'home': 100, 'away': 40, 'low': False, 'news': True, 'xg': (1.64, 1.2), 'note': '7 previews; Padova win agreed (15th, 16 pts vs Vicenza 19th, 11 pts; both on winless runs); FootballPredictions calls a 1-1 draw as sole dissent — Forepitch, ThePundit, Accurena, OptimaGoal, Predixsport, FootballPredictions, OddVora; no further previews exist'},
 'sr:match:72043364': {'n': 5, 'goals': 100, 'home': 40, 'away': 100, 'low': False, 'news': False, 'xg': (1.59, 1.89), 'note': '5 previews; Lech win and goals agreed (Lech 1st, 35 pts vs Motor 10th, 20 pts; BTTS 68-69%, Over 2.5 65-67%) — Accurena, DuckyOdds, SteadyPredict, Oddsmith, OddVora; no further previews exist'},
 'sr:match:72225468': {'n': 5, 'goals': 100, 'home': 40, 'away': 40, 'low': False, 'news': True, 'note': '5 previews; goals agreed high but winner contradicts: Futbol24 home win vs AccaPlanner away vs TheyScored 2-2 draw vs PrognosX dead even 37/37; both sides on 9 pts; predicted XIs per NinetyMinutesPlus — Futbol24, NinetyMinutesPlus, AccaPlanner, TheyScored, PrognosX; no further previews exist'},
 'sr:match:72735956': {'n': 6, 'goals': 70, 'home': 40, 'away': 100, 'low': False, 'news': True, 'xg': (1.06, 1.62), 'note': '6 previews; Umraniyespor win agreed (unbeaten in 8; Istanbulspor 19th); Over 1.5 agreed (74%) but Over 2.5 a coin flip; AITipster notes low-scoring tendency — OptimaGoal, OddVora, InBet, AITipster, VersusApp, Futbol24; no further previews exist'},
 'sr:match:73258908': {'n': 6, 'goals': 40, 'home': 100, 'away': 40, 'low': True, 'news': False, 'xg': (1.33, 1.13), 'note': '6 previews; home lean (38-46%) and low-scoring lean (Oddsmith Under 2.5 68%, MatchIQ 3+ only 29%, total about 2.1); DailyLotto and AccuratePredict BTTS-yes dissent — KickoffMzansi, Oddsmith, Foresportia, MatchIQ, DailyLotto, AccuratePredict; no further previews exist'},
 'sr:match:75797286': {'n': 6, 'goals': 100, 'home': 40, 'away': 40, 'low': False, 'news': False, 'xg': (1.4, 1.4), 'note': '6 previews; goals agreed (BTTS 57-62%, Over 2.5 52-61%) but winner contradicts: Forepitch 36/37 even, Bueon home 40%, Futbol24 home, BettipsFootball draw, Clevertips away 49% — Forepitch, Bueon, BettingTips.today, Futbol24, BettipsFootball, Clevertips; no further previews exist'},
 'sr:match:75797290': {'n': 7, 'goals': 100, 'home': 70, 'away': 40, 'low': False, 'news': False, 'xg': (1.4, 1.4), 'note': '7 previews; mostly draw/home-lean (Futbol24, TheFootballPredictions, BetClan, TheyScored call a draw; Forepitch, Bueon, FootballFanager narrow home 36-38%); BTTS yes agreed (57-67%) — Futbol24, Forepitch, Bueon, FootballFanager, TheFootballPredictions, BetClan, TheyScored; no further previews exist'},
 'sr:match:76163328': {'n': 6, 'goals': 40, 'home': 40, 'away': 40, 'low': True, 'news': True, 'xg': (1.13, 1.18), 'note': '6 previews; winner contradicts (Accurena, OddVora, SteadyPredict, FootyPrediction lean home 52-60% vs SportPremi away 48% vs PreviaXI draw most likely 36%) and goals lean low (Under 2.5 62-64%); both level on 0 pts in Group B; team news checked 4 Dec per PreviaXI — Accurena, OddVora, SportPremi, SteadyPredict, FootyPrediction, PreviaXI; no further previews exist'},
 'sr:match:76163414': {'n': 6, 'goals': 70, 'home': 40, 'away': 100, 'low': False, 'news': True, 'xg': (1.14, 1.09), 'note': '6 previews; Raja lean (OddVora 48%, Pitchside Lab 57%; Accurena calls it even 37/37); goals neutral (Over 1.5 67% but Over 2.5 about 40%); predicted line-ups per xg.football; note xg.football publishes a different xG pair (0.98-1.45) — AfroPredict, Accurena, xg.football, OddVora, SteadyPredict, Pitchside Lab; no further previews exist'},
 'sr:match:77397390': {'n': 5, 'goals': 40, 'home': 40, 'away': 40, 'low': True, 'news': False, 'note': '5 previews; winner contradicts (AccuratePredict home 42%, ScoreBat home 36% vs FootballAnt market-implied Djoliba 39%) and goals lean low (Under 2.5 68%, expected total about 1.65) — AccuratePredict, MyGoal90, FootballAnt, FootballStatsCentral, ScoreBat; no further previews exist'},
 'sr:match:76805484': {'n': 6, 'goals': 100, 'home': 40, 'away': 100, 'low': False, 'news': False, 'xg': (1.12, 2.06), 'note': '6 previews; Al-Rayyan win and goals agreed (Al-Rayyan 1st, 25 pts vs Lusail 5th, 15 pts; Over 2.5 63-64%, BTTS 57-65%) — SteadyPredict, OddVora, KickoffHour, TheFootballPredictions, Oddsmith, InBet; no further previews exist'},
 'sr:match:77114602': {'n': 7, 'goals': 40, 'home': 40, 'away': 100, 'low': True, 'news': True, 'xg': (1.02, 1.36), 'note': '7 previews; Wydad Temara win agreed (5 of 6 sources; KickoffHour dissents home 45%) and goals lean low (Under 2.5 63-64%); Hassania 5 without a win — Oddsmith, KickoffHour, Football-News.Africa, MatchPal, PulseLiveScore, AITipster, PreviaXI; no further previews exist'},
 'sr:match:77395974': {'n': 6, 'goals': 40, 'home': 100, 'away': 40, 'low': True, 'news': False, 'xg': (1.27, 0.88), 'note': '6 previews; Ghaz Al-Shamal win agreed (42-56% across sources; most list the fixture reversed as Karbala vs Ghaz Al Shamal) and goals lean low (Under 2.5 57%, Over 2.5 35-43%, DeepPitch total 1.9); TVEvents model contradicts the market (model Karbala 45.5% vs market Ghaz 61.1%); Pitchside Lab xG 1.27 Ghaz / 0.88 Karbala — AccuratePredict, NotBet, Pitchside Lab, TVEvents, Xpect, DeepPitch; no further previews exist'},
 'sr:match:77435292': {'n': 2, 'goals': 70, 'home': 70, 'away': 70, 'low': False, 'news': False, 'note': '2 previews; stats-level sources only (AfootballReport H2H preview, Statarea team stats); Sportbet.one was odds listings only; Zoman 12th (9 pts), Yamoussoukro 6th (11 pts); Statarea 1X2 40/40/20 home-lean — AfootballReport, Statarea; no further previews exist'},
 'sr:match:77397388': {'n': 2, 'goals': 40, 'home': 70, 'away': 40, 'low': True, 'news': False, 'note': '2 previews; stats pages only (Statarea, FootyStats H2H); Diarra won 2 of 3 H2H; goal bands 0-1 in 60%, Under 2.5 about 88% per FootyStats — Statarea, FootyStats; no further previews exist'},
 'sr:match:77397392': {'n': 5, 'goals': 70, 'home': 40, 'away': 40, 'low': False, 'news': False, 'note': '5 previews; winner contradicts: Live2Sport, Tips.GG and Statarea lean Derby (USFAS 0 wins in last 5, 14th on 0 pts; Derby 1st on 10 pts) vs ScoreBat leaning USFAS 36%; goals mixed (MyGoal90 Over 2.5 60% recent; FootballStatsCentral Under 2.5 70-90%; H2H 0-0 twice) — Live2Sport, MyGoal90, FootballStatsCentral, ScoreBat, Tips.GG; no further previews exist'},
 'sr:match:72278560': {'n': 5, 'goals': 70, 'home': 100, 'away': 40, 'low': False, 'news': False, 'xg': (1.48, 1.15), 'note': '5 previews; Nafta win agreed (45-54%; TheFootballPredictions calls a draw); Over 1.5 agreed (74-76%), Over 2.5 split at 50% — Accurena, OddVora, Oddsmith, TheFootballPredictions, TipsAudit; no further previews exist'},
 'sr:match:72440798': {'n': 8, 'goals': 100, 'home': 100, 'away': 40, 'low': False, 'news': False, 'xg': (2.6, 0.75), 'note': '8 previews; BW Linz win and goals agreed (69-78% win, Over 2.5 62-64%; BW Linz 1st, 37 pts, 5 straight wins) — Oddsmith, OddVora, NotBet, TheFootballPredictions, SoccerVista, Alin, MyGoal90, FootballFanager; no further previews exist'},
 'sr:match:73294140': {'n': 7, 'goals': 40, 'home': 40, 'away': 100, 'low': False, 'news': False, 'xg': (0.8, 1.6), 'note': '7 previews; winner contradicts: AccuratePredict rates Forli 46% while Oddsmith (Spezia 53%), TheFootballPredictions, BetMines (Spezia 51%) and MyBets.today (Spezia 64%) lean away; goals contradict too (Oddsmith Under 2.5 57% and AITipster low-scoring vs Over 2.5 from TheFootballPredictions, BettingTips.today, MyBets.today 69%); referee Jues Roland Mbei per BetMines — AccuratePredict, Oddsmith, TheFootballPredictions, BettingTips.today, BetMines, MyBets.today, AITipster; no further previews exist'},
 'sr:match:73294148': {'n': 7, 'goals': 40, 'home': 70, 'away': 40, 'low': True, 'news': False, 'xg': (1.1, 0.9), 'note': '7 previews; home lean but not agreed (Oddsmith 37%, AccuratePredict 46%, NotBet 39%, BetMines 42% home; TheFootballPredictions away; BettingTips.today draw); goals lean low (Oddsmith Under 2.5 68%, BetMines Under 2.5 62%, NotBet Under 2.5 54%); referee Erminio Cerbasi per BetMines — Oddsmith, AccuratePredict, NotBet, TheFootballPredictions, BettingTips.today, BetMines, AITipster; no further previews exist'},
 'sr:match:73294886': {'n': 7, 'goals': 100, 'home': 40, 'away': 40, 'low': False, 'news': False, 'xg': (1.5, 1.6), 'note': '7 previews; winner contradicts (Oddsmith even 36/38, TheFootballPredictions away, NotBet home 40%, BettingTips.today home 4-2, MyBets.today home 65%, AITipster Potenza edge); goals agreed high (Over 1.5 82%, Over 2.5 56-68%, BTTS 61-62%) — Oddsmith, TheFootballPredictions, NotBet, BettingTips.today, TipNito, MyBets.today, AITipster; no further previews exist'},
 'sr:match:73294898': {'n': 7, 'goals': 40, 'home': 70, 'away': 70, 'low': True, 'news': False, 'xg': (1.2, 1.24), 'note': '7 previews; winner near-even (Oddsmith home 37%, Oracle7 away 37% vs home 34%, TheFootballPredictions away, SoccerVista draw); goals lean low (Under 2.5 54-58%, Oracle7 Over 2.5 44%; BettingTips.today Over 2.5 dissents) — Oddsmith, TheFootballPredictions, NotBet, BettingTips.today, SoccerVista, AITipster, Oracle7; no further previews exist'},
 'sr:match:73806162': {'n': 6, 'goals': 40, 'home': 100, 'away': 40, 'low': True, 'news': False, 'xg': (1.39, 0.81), 'note': '6 previews; Rayon Sports win and low goals agreed (Rayon 51-61%, Under 2.5 61-73%, BTTS No 57-70%); Rayon unbeaten in 8, Etincelles lost 4 of last 5; H2H Rayon 8 wins in 14 — DeepPitch, TheyScored, Livestreaming.football, Supatips, TopFootballApp, FootballStatsCentral; no further previews exist'},
 'sr:match:73469136': {'n': 0, 'goals': 70, 'home': 70, 'away': 70, 'low': False, 'news': False, 'note': "No preview found — only fixture listings and standings (Rubiscore: Portugal top of Group A4 on 6 pts, Sweden 2nd on 4); search results were for the 17 Nov men's U19 fixture"},
 'sr:match:73469138': {'n': 3, 'goals': 70, 'home': 40, 'away': 100, 'low': False, 'news': False, 'note': '3 previews; Finland win agreed (ScoreBat AI 51% Finland, 17% Turkiye, 32% draw; Finland won both H2H meetings per ScoreBat, 3 of 4 per AIScore); Turkiye 4th on 0 pts, Finland 3rd on 1 pt; Turkiye on 2 straight losses — ScoreBat, AIScore, Tips.GG; no further previews exist'},
 'sr:match:73080496': {'n': 5, 'goals': 40, 'home': 40, 'away': 100, 'low': True, 'news': False, 'note': '5 previews; Feignies win and low goals agreed (ScoreBat Feignies 40%, draw 31%, Haguenau 29%; TheyScored 1-2; ExpertFootballTips double chance draw or Feignies); MyGoal90 low-scoring (Over 2.5 in 10% of last 10); Feignies 6th on 16 pts, Haguenau 14th on 8 — ScoreBat, MyGoal90, ExpertFootballTips, Stadiro, TheyScored; no further previews exist'},
 'sr:match:72506882': {'n': 6, 'goals': 40, 'home': 100, 'away': 40, 'low': True, 'news': False, 'xg': (1.0, 1.0), 'note': '6 previews; home lean (AccuratePredict Utebo 46%, TVEvents model Utebo 42.4%; Oddsmith dead even 34/33/33) and low goals agreed (Oddsmith Under 2.5 69%, MyGoal90 low-scoring, InBet Under 2.5; AccuratePredict BTTS 58% dissents); Manresa 5th on 23 pts, Utebo 10th on 18 — Oddsmith, AccuratePredict, MyGoal90, InBet, TVEvents, FootballStatsCentral; no further previews exist'},
 'sr:match:72508626': {'n': 6, 'goals': 70, 'home': 40, 'away': 40, 'low': False, 'news': False, 'note': '6 previews; winner contradicts: TVEvents model Central 41.5% and AccuratePredict Central 46% vs Statarea 1X2 giving Mijas 60% vs TheyScored 0-0; goals mixed (InBet Under 2.5, TVEvents Over/Under 2.75, AccuratePredict BTTS 58% vs TVEvents BTTS 40%); Mijas on 0 wins in last 5 — TVEvents, AccuratePredict, InBet, NerdyTips, TheyScored, Statarea; no further previews exist'},
 'sr:match:72508628': {'n': 7, 'goals': 70, 'home': 40, 'away': 100, 'low': False, 'news': False, 'note': '7 previews; Betis Deportivo win agreed (InBet, NerdyTips, TVEvents model 50.6%, BananaGoal; ScoreBat dead even 35/35); goals mixed (InBet Under 2.5 vs SportPremi Over 1.5 78%, combined 2.7 goals per match); Don Benito 3-match winless run, Betis won last outing vs Atletico Central — InBet, NerdyTips, TVEvents, ScoreBat, SportPremi, Statarea, BananaGoal; no further previews exist'},
 'sr:match:73553882': {'n': 5, 'goals': 70, 'home': 100, 'away': 40, 'low': False, 'news': False, 'note': '5 previews; Boiro win agreed (InBet 61.3%, PeakyBet 51%, Statarea 60%); Boiro 1st on 29 pts, Pontevedra II 2nd on 22; goals mixed (InBet Under 2.5 on H2H average 2.8 vs MyGoal90 Over 2.5 40% of last 10) — InBet, PeakyBet, Statarea, MyGoal90, OKScores; no further previews exist'},
 'sr:match:73553880': {'n': 5, 'goals': 40, 'home': 70, 'away': 40, 'low': True, 'news': False, 'note': '5 previews; Celtiga lean with draw dissent (TVEvents model Celtiga 51.2%, ScoreBat Celtiga 38% vs Statarea draw 50% and TheyScored 0-0); goals lean low (TVEvents Over 2.5 30%); both sides 1 win in last 5 — TVEvents, ScoreBat, TheyScored, Statarea, Betting-Insider; no further previews exist'},
 'sr:match:73557238': {'n': 6, 'goals': 40, 'home': 40, 'away': 100, 'low': False, 'news': False, 'note': '6 previews; Real Sociedad C win agreed (InBet away win, PeakyBet X2, AITipster Real Sociedad edge; won both H2H 3-0 and 2-0 per Tips.GG); Real Sociedad 5-match winning run, 17 goals in last 5; goals contradict (InBet Under 2.5 vs AITipster high-scoring and SportPremi Over 1.5 78%) — InBet, AITipster, SportPremi, PeakyBet, Tips.GG, Statarea; no further previews exist'},
 'sr:match:73563078': {'n': 7, 'goals': 70, 'home': 40, 'away': 100, 'low': False, 'news': False, 'note': '7 previews; Haro win agreed (ScoreBat Haro 41%, Statarea 80%, OddAlerts 42%; Haro 1st on 32 pts, unbeaten in 6; San Marcial 10th on 17, 5 without a win); goals mixed (AITipster high-scoring 3.0 avg vs SportPremi Under 3.5 77% vs MyGoal90 Over 2.5 60% of last 10) — AITipster, SportPremi, MyGoal90, ScoreBat, Statarea, Stadiro, OddAlerts; no further previews exist'},
 'sr:match:73577802': {'n': 6, 'goals': 100, 'home': 70, 'away': 40, 'low': False, 'news': False, 'note': '6 previews; Badalona lean (PeakyBet 49%, AccuratePredict 46%; AITipster evenly matched; Statarea leans Cerdanyola 50%); goals lean high (AITipster high-scoring 2.9 avg, MyGoal90 Over 2.5 60% of last 10, AccuratePredict BTTS 58%); Cerdanyola 6th on 19 pts — AITipster, PeakyBet, AccuratePredict, MyGoal90, Statarea, Betting-Insider; no further previews exist'},
 'sr:match:73579028': {'n': 6, 'goals': 40, 'home': 100, 'away': 40, 'low': True, 'news': False, 'note': '6 previews; Jove Espanol lean (ScoreProb 52%, TVEvents model 41.0%; ScoreBat dead even 34/34/32; AITipster evenly matched) and low goals agreed (AITipster low-scoring 2.3 avg, MyGoal90 Over 2.5 30% of last 10, SportPremi Under 3.5 77%; ScoreProb Over 2.5 50.1% is a coin flip) — ScoreProb, AITipster, MyGoal90, TVEvents, SportPremi, ScoreBat; no further previews exist'},
 'sr:match:73579042': {'n': 5, 'goals': 40, 'home': 40, 'away': 40, 'low': True, 'news': False, 'note': '5 previews; winner contradicts (AccuratePredict Acero 46% vs InBet Saguntino favourite 40.7%); goals lean low (InBet Under 2.5, FootyStats Over 2.5 27% average, MyGoal90 mixed); Acero unbeaten in last 5 at home, Saguntino winless in last 5 — AccuratePredict, InBet, MyGoal90, Tipster24, FootyStats; no further previews exist'},
 'sr:match:73581406': {'n': 3, 'goals': 70, 'home': 100, 'away': 40, 'low': False, 'news': False, 'note': '3 previews; Cala Pozuelo win agreed (TVEvents model 56.0%, ScoreBat 39% vs Siello 27%; Cala 11th, Siello 18th); no goals direction published (TVEvents Over/Under 3.00); MyGoal90 and AccuratePredict results were for Cala vs Villanueva Pardillo and were excluded — TVEvents, ScoreBat, Betting-Insider; no further previews exist'},
 'sr:match:73583662': {'n': 7, 'goals': 70, 'home': 70, 'away': 40, 'low': False, 'news': False, 'note': '7 previews; San Roque lean (InBet 62.1%, PeakyBet 58%; Statarea 1X2 leans Utrera 50%); San Roque 4th on 26 pts, 4 straight wins, Utrera 7th on 19 with 3 straight defeats; goals mixed per MyGoal90 (Over 2.5 60% of last 10) — InBet, PeakyBet, MyGoal90, Stadiro, Tipster24, Statarea, Tips.GG; no further previews exist'},
 'sr:match:73584766': {'n': 5, 'goals': 100, 'home': 70, 'away': 40, 'low': False, 'news': False, 'note': '5 previews; Alcudia lean (ScoreBat 59%; Statarea 1X2 gives Migjorn 60%) and goals lean high (SportPremi Over 1.5 78%, combined 4.3 goals per match); Alcudia 11th on 18 pts, Migjorn 16th on 6, 9 without a win; last 2 meetings both Alcudia wins — SportPremi, ScoreBat, OKScores, Statarea, Betting-Insider; no further previews exist'},
 'sr:match:73584772': {'n': 6, 'goals': 70, 'home': 40, 'away': 100, 'low': False, 'news': False, 'note': '6 previews; Manacor lean (NotBet 43.6%, Statarea 67%, Stadiro; OddsGPT leans Llosetense 35.2% on value); Manacor 4th on 24 pts, Llosetense 9th on 20; Manacor won 4 of last 5 H2H; goals mixed (NotBet Under 2.5 53.9% vs OddsGPT Over 2.5 48.2%) — NotBet, MyGoal90, OddsGPT, Stadiro, Tipster24, Statarea; no further previews exist'},
 'sr:match:73585834': {'n': 4, 'goals': 70, 'home': 40, 'away': 40, 'low': False, 'news': False, 'note': '4 previews; winner contradicts: TipStadium X2 (68%) vs Statarea Tenerife C 60%; goals unpriced beyond SportPremi Under 3.5 77%; Tenerife C 10th on 18 pts, Playas 17th on 10 with no away wins — SportPremi, TipStadium, Statarea, Stadiro; no further previews exist'},
 'sr:match:73586724': {'n': 5, 'goals': 70, 'home': 70, 'away': 40, 'low': False, 'news': False, 'note': '5 previews; Olimpico Totana lean (AccuratePredict 46%; Statarea 1X2 leans Mazarron 40%); Totana won last 3 H2H; goals mixed per MyGoal90 (Over 2.5 40% of last 10); Mazarron unbeaten in last 4 — AccuratePredict, MyGoal90, Statarea, Stadiro, Tips.GG; no further previews exist'},
 'sr:match:73581400': {'n': 4, 'goals': 100, 'home': 40, 'away': 100, 'low': False, 'news': False, 'note': '4 previews; Mostoles win and goals agreed (ScoreBat Mostoles 38%, draw 34%, Aranjuez 28%; Mostoles 1st on 29 pts vs Aranjuez 12th on 17; MyGoal90 goals lean, Over 2.5 70% and BTTS 80% of last 10) — MyGoal90, ScoreBat, Tipster24, Betting-Insider; no further previews exist'},
 'sr:match:73581410': {'n': 6, 'goals': 70, 'home': 100, 'away': 40, 'low': False, 'news': False, 'note': '6 previews; Galapagar win agreed (AccuratePredict 46%, AITipster Galapagar edge, PeakyBet 39% with 1X tip; Torrejon winless away); goals mixed (AITipster high-scoring 2.6 avg vs MyGoal90 Over 2.5 40% vs PeakyBet Over 2.5 47%) — AccuratePredict, AITipster, MyGoal90, PeakyBet, Statarea, Betting-Insider; no further previews exist'},
 'sr:match:73586710': {'n': 5, 'goals': 70, 'home': 70, 'away': 40, 'low': False, 'news': False, 'note': '5 previews; Los Garres lean with dissent (TopFootballApp 39%, TheyScored 2-1; InBet draw; Statarea leans Minerva 50%); Los Garres won 3 recent H2H, Minerva 0; goals mixed (TopFootballApp Over 2.5 49% vs InBet Under 2.5, BTTS 53%) — TopFootballApp, InBet, TheyScored, Statarea, Betting-Insider; no further previews exist'},
 'sr:match:73577806': {'n': 4, 'goals': 70, 'home': 40, 'away': 40, 'low': False, 'news': False, 'note': '4 previews; winner contradicts (AccuratePredict Vilassar 46% vs PeakyBet X2, away 39% vs home 34%); goals mixed (AccuratePredict BTTS 58% vs PeakyBet BTTS 40%); both bottom-half (Vilassar 14th on 16 pts, Cornella 15th on 15) — AccuratePredict, Stadiro, PeakyBet, Statarea; no further previews exist'},
 'sr:match:72883262': {'n': 4, 'goals': 70, 'home': 40, 'away': 100, 'low': False, 'news': False, 'note': '4 previews; Leonesa win agreed (ScoreBat 43% vs Betono 20%; Leonesa 3 straight wins incl. Athletic U19, Betono 3 straight losses; Leonesa 17 pts, Betono 9) — ScoreBat, Footlive, Tipster24, Statarea; no further previews exist'},
 'sr:match:72883796': {'n': 4, 'goals': 100, 'home': 100, 'away': 40, 'low': False, 'news': False, 'note': "4 previews; Gimnastic Manresa win and goals agreed (ScoreBat 47%; Manresa 5-2-3 with 2.2 scored per match; Aranguren 9 pts; AFootballReport notes Over 2.5 in Aranguren's last 7) — ScoreBat, AFootballReport, Statarea, Footlive; no further previews exist"},
 'sr:match:72883802': {'n': 4, 'goals': 70, 'home': 40, 'away': 100, 'low': False, 'news': False, 'note': '4 previews; Oberena win agreed (ScoreBat 52% vs Monzon 28%; Monzon 7 straight losses, 1-1-8; Oberena 13 pts, Monzon 4); Statarea 1X2 gives Monzon 60% as a lone dissent — ScoreBat, Footlive, Statarea, Tipster24; no further previews exist'},
 'sr:match:72884910': {'n': 3, 'goals': 70, 'home': 100, 'away': 40, 'low': False, 'news': False, 'note': '3 previews; Hortaleza win agreed (ScoreBat 42% vs Leganes 34%; Statarea 50% Hortaleza); Hortaleza on a roll after wins over Albacete and Union Adarve, Leganes 3 without a win; both on 19 pts — ScoreBat, Statarea, Tipster24; no further previews exist'},
 'sr:match:72885920': {'n': 4, 'goals': 100, 'home': 100, 'away': 40, 'low': False, 'news': True, 'note': '4 previews; Valencia win and goals agreed (ScoreBat 61%; Valencia 7-0-3, 3.0 scored per match; Statarea 70%; goal bands 4+ 70%); SportyTrader lists defender J. Vazquez missing for Valencia; Penya Arrabal 9 pts — ScoreBat, Statarea, SportyTrader, Footlive; no further previews exist'},
}

# 5 Dec 2026 (gate fix): neutral preview data for a fixture with no baked
# PREV entry (the live drivers carry 5 Dec previews; the golden check runs
# them on the 2 Dec folder, and the 6 Dec run-folder sync copies the same
# drivers). n=0 gives no data-score points and no xG blend; the note is
# honest, never invented.
_PREV_MISSING = {'n': 0, 'goals': 50, 'home': 50, 'away': 50,
                 'low': False, 'news': False, 'note': 'No preview entry for this fixture; previews_found=0 recorded; preview-dependent facts are Not publicly available for this fixture.'}

# ------------------------------------------------------------- model build
# FIX 5 Dec 2026 (§6 steps 2-3, D-b/B2, Amendments A2/A3): 16
# whitelist keys. Cut: asian_totals, cards_shots_fouls_offsides only.
# A2 restored team_totals, btts, handicap_3way and added
# second_half_goals; A3 added excluded_number_of_goals.
# F-226 (7 Dec 2026): the two cut families are RECORDED here as
# evaluated-not-selected (F-228 ruling) — never selectable, score 0.0.
FAM_KEYS = ["1x2", "double_chance", "draw_no_bet", "asian_handicap", "handicap_3way",
            "totals", "team_totals", "btts", "both_halves", "halves",
            "result_and_totals", "goal_bounds", "to_qualify", "corners",
            "second_half_goals", "excluded_number_of_goals", "asian_totals",
            "anytime_goalscorer", "shots_on_target", "draw_or_btts",
            "clean_sheet", "cards_shots_fouls_offsides"]

def avg_rate(per_match, key_for, key_against=None):
    if not per_match: return None
    vals = [m.get(key_for) for m in per_match if isinstance(m.get(key_for), (int, float))]
    if not vals: return None
    return sum(vals) / len(vals)

def build_model(eid):
    fx = FIX[eid]; ev = EV_BY_ID[eid]; en = ENR.get(eid, {})
    enc = en.get("enrichment", {})
    mp = enc.get("match_performance", {})
    h_perf, a_perf = mp.get("home", {}), mp.get("away", {})
    h_att, a_att = enc.get("attacking", {}).get("home", {}), enc.get("attacking", {}).get("away", {})
    h_def, a_def = enc.get("defensive", {}).get("home", {}), enc.get("defensive", {}).get("away", {})
    h_gf = val(h_att, "goals_scored_per_match"); a_gf = val(a_att, "goals_scored_per_match")
    h_ga = val(h_def, "goals_conceded_per_match"); a_ga = val(a_def, "goals_conceded_per_match")
    fd = FD.get(eid, {})
    covered = bool(fd.get("covered"))
    br = fd.get("base_rates", {}) if covered else {}
    lg_total = br.get("avg_goals_per_match") or 2.7
    lg_hx = br.get("avg_home_xg") or lg_total * 0.55
    lg_ax = br.get("avg_away_xg") or lg_total * 0.45
    # season-rate lambdas (attack/defence strength vs league mean, rule 20)
    def lam_side(gf, opp_ga, lg):
        if gf is None or opp_ga is None: return None
        att = gf / (lg_total / 2.0)
        dfn = opp_ga / (lg_total / 2.0)
        return max(0.3, min(3.5, lg * att * dfn))
    lh_s = lam_side(h_gf, a_ga, lg_hx); la_s = lam_side(a_gf, h_ga, lg_ax)
    # half-level lambdas from goal_timing_halves (last 10, goals for AND conceded)
    gh = en.get("goal_timing_halves", {})
    def half_avg(d, key):
        v = d.get(key) if isinstance(d, dict) else None
        return v if isinstance(v, (int, float)) else None
    hh = gh.get("home", {}) if isinstance(gh.get("home"), dict) else {}
    ha = gh.get("away", {}) if isinstance(gh.get("away"), dict) else {}
    h1f = half_avg(hh, "avg_1h_goals_for"); h2f = half_avg(hh, "avg_2h_goals_for")
    a1f = half_avg(ha, "avg_1h_goals_for"); a2f = half_avg(ha, "avg_2h_goals_for")
    h1a = half_avg(hh, "avg_1h_goals_against"); h2a = half_avg(hh, "avg_2h_goals_against")
    a1a = half_avg(ha, "avg_1h_goals_against"); a2a = half_avg(ha, "avg_2h_goals_against")
    def mean2(x, y):
        if x is None and y is None: return None
        if x is None: return y
        if y is None: return x
        return (x + y) / 2.0
    # home goals in H1: home for vs away against
    h1 = mean2(h1f, a1a); h2 = mean2(h2f, a2a)
    a1 = mean2(a1f, h1a); a2 = mean2(a2f, h2a)
    lh_h = (h1 + h2) if (h1 is not None and h2 is not None) else None
    la_h = (a1 + a2) if (a1 is not None and a2 is not None) else None
    # blend season + halves, then blend 50/50 with book-implied lambda
    def blend(*xs):
        vs = [x for x in xs if x is not None]
        return sum(vs) / len(vs) if vs else None
    lh = blend(lh_s, lh_h); la = blend(la_s, la_h)
    halves_n = min((gh.get("home", {}) or {}).get("matches", 0) or 0,
                   (gh.get("away", {}) or {}).get("matches", 0) or 0)
    # book 1X2 margin-removed
    m1x2 = get_markets(eid, "1X2")
    bh, bd, ba = m1x2.get("Home"), m1x2.get("Draw"), m1x2.get("Away")
    book1x2 = None
    if bh and bd and ba:
        book1x2 = ti([float(bh), float(bd), float(ba)])[0]
    # book total lambda from Over 2.5 margin-removed
    ou = get_markets(eid, "Over/Under")
    book_lam = None
    if ou.get("Over 2.5") and ou.get("Under 2.5"):
        o25, u25 = float(ou["Over 2.5"]), float(ou["Under 2.5"])
        imp25 = ti([o25, u25])[0][0]
        book_lam = book_lambda_from_over25(imp25)
    if (lh is None or la is None or lh < 0.5 or la < 0.5):
        # season rates missing / implausible: fall back to book lambda split
        tot = book_lam or lg_total
        if lh is None or lh < 0.5:
            lh = tot * (lg_hx / lg_total) if lg_total else tot * 0.55
        if la is None or la < 0.5:
            la = tot * (lg_ax / lg_total) if lg_total else tot * 0.45
    # thin halves (cup fixtures: halves data is 2 cup matches) and no season
    # rates -> calibrate the split from the margin-removed book 1X2
    if (lh_s is None or la_s is None) and halves_n < 5 and book1x2 is not None and book_lam is not None:
        best = None
        for si in range(30, 71):
            sh = si / 100.0
            lh2 = book_lam * sh; la2 = book_lam * (1 - sh)
            ph2, _, pa2 = p_1x2(lh2, la2)
            err = abs(ph2 - book1x2[0]) + abs(pa2 - book1x2[2])
            if best is None or err < best[0]: best = (err, lh2, la2)
        if best is not None:
            lh, la = best[1], best[2]
    if book_lam is not None:
        tot_m = lh + la
        if tot_m > 0:
            lh = 0.5 * lh + 0.5 * book_lam * (lh / tot_m)
            la = 0.5 * la + 0.5 * book_lam * (la / tot_m)
    # preview-model xG cross-blend (30%) where a named model published it
    pv = PREV.get(eid, _PREV_MISSING)
    if "xg" in pv:
        pxh, pxa = pv["xg"]
        lh = 0.7 * lh + 0.3 * pxh; la = 0.7 * la + 0.3 * pxa
    # Poisson 1X2 blended 50/50 with book
    ph_p, pd_p, pa_p = p_1x2(lh, la)
    # F6 (independent lambda): when the flag is on, replace the
    # data+book (lh, la) with the independent ensemble (DC rates +
    # Elo + xG where available, fitted rho) and take the model 1X2
    # from the fitted Dixon-Coles grid instead of the inline
    # independent Poisson. Flag OFF = the old path exactly.
    _ind = None
    if _il.is_enabled():
        _ind = _il.lambdas_for_fixture(
            fd_block=fd, prev_xg=(pv.get("xg") if isinstance(pv, dict) else None),
            elo=enc.get("elo", {}), league_mean=lg_total,
            division=(fd or {}).get("division"), enrichment=en)
        if not _ind.get("abstained"):
            lh, la = _ind["lambda_home"], _ind["lambda_away"]
            _mp = _il.model_probabilities(lh, la, _ind["rho"])
            ph_p, pd_p, pa_p = _mp["p_home"], _mp["p_draw"], _mp["p_away"]
    if book1x2:
        ph = 0.5 * ph_p + 0.5 * book1x2[0]
        pd = 0.5 * pd_p + 0.5 * book1x2[1]
        pa = 0.5 * pa_p + 0.5 * book1x2[2]
    else:
        ph, pd, pa = ph_p, pd_p, pa_p
    # F-225: AH is priced off the BLENDED basis, not the pure grid.
    # Re-solve the Poisson split whose 1X2 best matches the blended
    # triple at the same total; build_cands builds the AH margin
    # distribution from these lambdas. When no grid reproduces the
    # blend within tolerance, AH is not priced on this fixture at all
    # (the pure grid is what let Al Sadd claim P(home win) 53.6% +
    # P(away not-lose) 62.7% = 116.3%).
    ah_lh, ah_la, ah_dev = gp.resolve_blended_lambdas(ph, pd, pa, lh + la)
    ah_ok = ah_dev <= gp.AH_BLEND_TOLERANCE
    ah_note = ("AH priced off the blended-basis re-solve (λ %.2f–%.2f, invariant dev %.1f pts)."
               % (ah_lh, ah_la, ah_dev * 100) if ah_ok else
               "AH NOT priced: blended 1X2 cannot be inverted to a Poisson grid within %.0f pts "
               "(dev %.1f pts) — no AH line on this fixture."
               % (gp.AH_BLEND_TOLERANCE * 100, ah_dev * 100))
    # halves (shrink toward league half rates; weight by halves sample size)
    # D25/A-fix (3 Dec 2026): the shrinkage is goat_pricing.halves_rate_shrunk
    # (k=6 prior, n<3 quarantined to the season rate) — the old hand-rolled
    # hw=n/(n+3) copy drifted from it.
    def shrink_half(v, team_lam, half_share):
        season = team_lam * half_share
        if v is None: return season
        return gp.halves_rate_shrunk(v, halves_n, season)[0]
    h1s = shrink_half(h1, lh, 0.45); h2s = shrink_half(h2, lh, 0.55)
    a1s = shrink_half(a1, la, 0.45); a2s = shrink_half(a2, la, 0.55)
    halves_quarantined = halves_n < 3  # no halves signal on either side
    # F-335: corners/SoT lambda fallback chain via goat_scoring.
    ng = en.get("non_goal_rates", {})
    _corners, corners_provenance = gs.non_goal_lambda(ng, "corners", 5.0, venue_adjust=True)
    ch, ca = (_corners[0], _corners[1]) if _corners else (None, None)
    _sot_league = 4.5
    try:
        _sot_league = float(fd["shrinkage_targets"]["league_avg_shots_on_target_per_match"]) / 2
    except (KeyError, TypeError, ValueError):
        pass
    _sot, sot_provenance = gs.non_goal_lambda(ng, "shots_on_target", _sot_league)
    sh, sa = (_sot[0], _sot[1]) if _sot else (None, None)
    # cards/shots/fouls/offsides last-5 rates (for pricing only, never selected)
    def rate_pair(side, key):
        r = ng.get(side, {})
        pm = r.get("per_match", [])
        return avg_rate(pm, key), avg_rate(pm, key.replace("_for", "_against")) if "_for" in key else None
    # weather (rule 20: heavy rain / strong wind only ever drops confidence)
    w = val(enc.get("match_context", {}), "weather")
    precip = w.get("precipitation_mm") if isinstance(w, dict) else None
    wind = w.get("wind_speed_kmh") if isinstance(w, dict) else None
    # Audit 14 Dec 2026: provenance timestamps come from the packet
    # cells, never hard-coded (rationales printed a stale 2 Dec
    # retrieved_at over current values).
    _wx_cell = (enc.get("match_context", {}) or {}).get("weather") or {}
    weather_retrieved = _wx_cell.get("retrieved_at")
    weather_source = _wx_cell.get("source")
    _elo_cell = (enc.get("elo", {}) or {}).get("home") or {}
    elo_retrieved = _elo_cell.get("retrieved_at")
    bad_weather = bool((isinstance(precip, (int, float)) and precip >= 4.0) or
                       (isinstance(wind, (int, float)) and wind >= 40))
    elo_h = val(enc.get("elo", {}), "home"); elo_a = val(enc.get("elo", {}), "away")
    # adequate samples: season matches >= 8 for both or halves n>=8
    # (D25: matches from football-data season_rates, NEVER pts/ppg)
    def season_matches(p, fd_side=None):
        m = None
        if isinstance(fd_side, dict):
            m = (fd_side.get("season_rates") or {}).get("matches")
        if isinstance(m, (int, float)):
            return float(m)
        return None
    hm = season_matches(h_perf, (fd.get("teams") or {}).get("home"))
    am = season_matches(a_perf, (fd.get("teams") or {}).get("away"))
    adequate = bool((hm is not None and am is not None and hm >= 8 and am >= 8) or halves_n >= 8)
    # football-data team xG?
    fd_xg = None
    if covered:
        for k in ("home_team", "away_team"):
            pass
        fd_xg = True  # league xG + division rates present; team xG from gismo is FotMob (down)
    # D-18 (10 Dec 2026): the measured Both Halves Under 1.5 "No" rate
    # (football-data season rates first, else goal-timing halves last-10
    # counts, both sides n>=5). None when no source yields a rate for
    # both teams — then the market is unavailable, never Poisson-priced.
    bh_measured = gp.measured_both_halves_no_rate(
        gh, (fd or {}).get("measured_both_halves") if fd and fd.get("covered") else None)
    return dict(eid=eid, lh=lh, la=la, ph=ph, pd=pd, pa=pa, book1x2=book1x2,
                book_lam=book_lam, lg_total=lg_total, lg_hx=lg_hx, lg_ax=lg_ax,
                independent_lambda=_ind,
                bh_measured=bh_measured,
                halves_n=halves_n, halves_quarantined=halves_quarantined,
                ah_lh=ah_lh, ah_la=ah_la, ah_dev=ah_dev, ah_ok=ah_ok, ah_note=ah_note,
                h1=h1s, h2=h2s, a1=a1s, a2=a2s, ch=ch, ca=ca, sh=sh, sa=sa, corners_provenance=corners_provenance, sot_provenance=sot_provenance,
                precip=precip, wind=wind, bad_weather=bad_weather,
                weather_retrieved=weather_retrieved,
                weather_source=weather_source,
                elo_retrieved=elo_retrieved,
                elo_h=elo_h, elo_a=elo_a, covered=covered, adequate=adequate,
                h_gf=h_gf, a_gf=a_gf, h_ga=h_ga, a_ga=a_ga,
                h_ppg=val(h_perf, "ppg"), a_ppg=val(a_perf, "ppg"),
                h_pos=val(h_perf, "league_position"), a_pos=val(a_perf, "league_position"),
                h_form=val(h_perf, "form_last5"), a_form=val(a_perf, "form_last5"),
                h_o25=val(h_perf, "over25_pct"), a_o25=val(a_perf, "over25_pct"),
                h_fts=val(h_perf, "failed_to_score_pct_last10"), a_fts=val(a_perf, "failed_to_score_pct_last10"),
                ng=ng, fd=fd, fd_xg=fd_xg, ms=MS.get(eid))

# ------------------------------------------------------------- candidates
def cal_edge_for(c):
    """v4 (NE1): the calibrated edge for a cand() dict, from its CURRENT
    confidence. Non-EV: conf - margin-removed implied. EV: the EV edge
    with the band-discounted win probability (discount = conf_basis -
    conf, the total actually applied; rule 25: never the not-lose
    edge). A weather adjustment that drops conf by 2 drops the EV edge
    by 2 x book odds, not by 2 — which is why the edge is recomputed
    here, never shifted."""
    if not c["is_ev"]:
        return gs.calibrated_edge(c["conf"], c["imp"] * 100)
    discount = c["conf_basis"] - c["conf"]
    return gs.calibrated_ev_edge(c["ev_p_win"], c["odds"], discount,
                                 p_draw=c.get("ev_p_draw"),
                                 p_push=c.get("ev_p_push", 0.0),
                                 kind=c["ev_kind"])


def cand(family, market, spec, outcome, odds, raw, imp, is_ev, conf_basis=None,
         in_set=True, direction=None, note="", fair_odds=None,
         p_draw=None, p_win=None, p_push=0.0, thin=False, ev_basis=None,
         ev_kind=None, conf_extra=0.0, extra=None):
    """raw: probability of winning (refund-adjusted for whole lines). imp: margin-removed
    implied prob of the outcome. is_ev: edge by EV method (DNB/DC/refund).
    fair_odds: model fair odds for the EV edge (rule 25); defaults to 1/imp (book fair).
    p_draw / p_win / p_push: the win/draw/push probabilities the EV edge
    is built from — carried so cal_edge_for() can calibrate the EV edge
    (v4). p_win defaults to raw (DNB/DC); whole lines pass p_win/p_push.
    thin: data-thin fixture — NE28 (F4): the -5 thin discount is applied
    here, via goat_scoring.confidence_from_raw, the ONE place it lives;
    never subtract 5 inline anywhere else.
    ev_basis: the probability the EV edge is built from; defaults to raw.
    NE28 (F3): DNB passes ev_basis=p_win (the win probability) while
    raw is the push-adjusted win probability, so the EV edge stays the
    rule-25 EV and the recorded raw_prob is push-adjusted.
    ev_kind: overrides the family-derived EV kind (FIX 5 Dec 2026: 2nd
    Half DC lives in family "halves" but is a DC-kind EV market).
    NOTE v4 (NE1): value_edge is the CALIBRATED edge (one definition,
    adjudication defect 3); raw_edge stays the raw (EV) edge and gates."""
    if odds is None or raw is None or imp is None: return None
    odds = float(odds)
    conf_raw = (conf_basis if conf_basis is not None else raw * 100)
    # NE28 (F4): single confidence path — band gap, corner -4 and
    # thin -5 all subtracted here, nowhere else.
    conf = gs.confidence_from_raw(conf_raw, imp * 100,
                                  corner=("Corners" in market), thin=thin,
                                  extra_discount_pts=conf_extra)
    conf = round(min(90.0, max(5.0, conf)), 1)
    if is_ev:
        fair = fair_odds if fair_odds is not None else (1.0 / max(imp, 1e-6) if imp > 0 else None)
        ev_basis_v = ev_basis if ev_basis is not None else raw
        ev_edge = ev_basis_v * (odds - (fair or 0.0)) * 100 if fair else 0.0
        edge_pts = ev_edge
    else:
        edge_pts = (raw - imp) * 100
    lv_pct = conf_basis if is_ev else raw * 100
    c = dict(family=family, market=market, specifier=spec, outcome=outcome, odds=odds,
             raw=raw, raw_pct=round(raw * 100, 1), lv_pct=round(lv_pct, 1), imp=imp, imp_pct=round(imp * 100, 1),
             conf=conf, value_edge=None, raw_edge=round(edge_pts, 1),
             edge_basis="ev" if is_ev else "implied", in_set=in_set,
             direction=direction, note=note,
             is_ev=is_ev, conf_basis=conf_raw,
             ev_kind=(ev_kind if ev_kind is not None else
                      {"draw_no_bet": "dnb", "double_chance": "dc"}.get(family, "ah")),
             ev_p_win=(p_win if p_win is not None else raw),
             ev_p_draw=p_draw, ev_p_push=p_push,
             conf_extra=conf_extra, **(extra or {}))
    c["value_edge"] = round(cal_edge_for(c), 1)
    return c

def build_cands(eid, M):
    lh, la, ph, pd, pa = M["lh"], M["la"], M["ph"], M["pd"], M["pa"]
    md = margin_dist(lh, la)
    # F-225: the AH margin distribution is built from the blended-basis
    # lambdas (build_model), never the pure grid. md_ah is None when the
    # blend cannot be inverted within tolerance — then no AH line is
    # priced on this fixture at all. Other families keep the pure grid
    # (totals/BTTS price goal counts, not the 1X2 split).
    if M.get("ah_ok", True) and "ah_lh" in M and "ah_la" in M:
        md_ah = margin_dist(M["ah_lh"], M["ah_la"])
    else:
        md_ah = None
    tot = lh + la
    # NE28 (F4): the thin flag is computed once here and threaded into
    # every cand() call via the local wrapper below, so no call site
    # needs editing and no candidate can miss the -5. cand() applies it
    # through goat_scoring.confidence_from_raw — the one place it lives.
    # NE31: capture the MODULE-level cand via globals() — the nested
    # `def cand` below makes `cand` a local of build_cands, so a bare
    # `_cand_fn = cand` raises UnboundLocalError (full-suite failure,
    # 5 Dec 2026: build_cands died on its first line).
    _cand_fn = globals()["cand"]
    _thin = data_score(M, PREV.get(eid, _PREV_MISSING)) < 40

    def cand(*args, **kwargs):
        kwargs["thin"] = _thin
        return _cand_fn(*args, **kwargs)

    out = []
    def add(c):
        if c is not None: out.append(c)
    # ---- 1X2
    m = get_markets(eid, "1X2")
    if m.get("Home") and m.get("Draw") and m.get("Away"):
        imp = ti([float(m["Home"]), float(m["Draw"]), float(m["Away"])])[0]
        add(cand("1x2", "1X2", "", "Home", m["Home"], ph, imp[0], False, in_set=True, direction="home"))
        add(cand("1x2", "1X2", "", "Draw", m["Draw"], pd, imp[1], False, in_set=_dr.draw_eligible(ph, pd, pa), direction="draw"))
        add(cand("1x2", "1X2", "", "Away", m["Away"], pa, imp[2], False, in_set=True, direction="away"))
    # ---- DNB (rule 25 EV)
    m = get_markets(eid, "Draw No Bet")
    if m.get("Home") and m.get("Away"):
        imp = ti([float(m["Home"]), float(m["Away"])])[0]
        fair_h = (1 - pd) / max(ph, 1e-6); fair_a = (1 - pd) / max(pa, 1e-6)
        # NE28 (F3): the DNB chance is the PUSH-ADJUSTED win probability
        # p_win/(1-p_draw) — never P(not lose) = p_win+p_draw, which the
        # old conf_basis recorded (and which made Liverpool's raw_prob
        # 69.5% instead of 85.3%). The EV edge still uses P(win) as the
        # win prob (ev_basis); conf_basis and raw are push-adjusted, so
        # the recorded raw_prob and confidence are push-adjusted too.
        # FIX 5 Dec 2026 (§2(c)): the CONFIDENCE basis is P(win) of the
        # favoured side (ph/pa), not the push-adjusted probability —
        # conf_basis below is now the win prob. The recorded raw_prob
        # (push-adjusted, rule 25) and the EV edge are unchanged.
        push_h = ph / (1 - pd) if pd < 1 else ph
        push_a = pa / (1 - pd) if pd < 1 else pa
        add(cand("draw_no_bet", "Draw No Bet", "", "Home", m["Home"], push_h, imp[0], True,
                 conf_basis=ph * 100, in_set=True, direction="home", fair_odds=fair_h,
                 p_draw=pd, p_win=ph, ev_basis=ph))
        add(cand("draw_no_bet", "Draw No Bet", "", "Away", m["Away"], push_a, imp[1], True,
                 conf_basis=pa * 100, in_set=True, direction="away", fair_odds=fair_a,
                 p_draw=pd, p_win=pa, ev_basis=pa))
    # ---- Double Chance (rule 25 EV; DC probs sum to 2, never normalised:
    # book implied de-vigged with the sum-to-2 factor; EV edge vs model fair odds)
    m = get_markets(eid, "Double Chance")
    # FIX-FIRST (review F4): same liveness guard as the 2H DC block
    # below — the pre-existing truthiness check let a 1.0 line through
    # to margin_removed_implied, which raises.
    if m and all(_is_live(m.get(k))
                 for k in ("Home or Draw", "Home or Away", "Draw or Away")):
        o1, o12, o2 = float(m["Home or Draw"]), float(m["Home or Away"]), float(m["Draw or Away"])
        # v4 (NE1): DC outcomes overlap (sum to 2.0) — de-vig via the
        # shared helper, not an inline copy of the sum/2 formula.
        imp, _ = gs.margin_removed_implied([o1, o12, o2], overlap=True)
        # FIX 5 Dec 2026 (§2(c)): the CONFIDENCE basis for DC is P(win)
        # of the favoured side — 1X -> home, X2 -> away, 12 -> the
        # stronger side — not the union probability. The recorded
        # raw_prob (union) and the rule-25 EV edge are unchanged.
        add(cand("double_chance", "Double Chance", "", "Home or Draw", m["Home or Draw"], ph + pd, imp[0], True,
                 conf_basis=ph * 100, in_set=True, direction="home", fair_odds=1.0 / max(ph + pd, 1e-6)))
        add(cand("double_chance", "Double Chance", "", "Home or Away", m["Home or Away"], 1 - pd, imp[1], True,
                 conf_basis=max(ph, pa) * 100, in_set=True, direction="either", fair_odds=1.0 / max(1 - pd, 1e-6)))
        add(cand("double_chance", "Double Chance", "", "Draw or Away", m["Draw or Away"], pa + pd, imp[2], True,
                 conf_basis=pa * 100, in_set=True, direction="away", fair_odds=1.0 / max(pa + pd, 1e-6)))
    # ---- Asian Handicap (rule 25: whole-line refund value)
    # F-225: priced off the blended-basis margin distribution (md_ah);
    # when md_ah is None the blend could not be inverted within
    # tolerance and no AH line is priced on this fixture.
    dom = "home" if ph >= pa else "away"
    for me in (market_entries(eid, "Handicap") if md_ah is not None else []):
        desc = me.get("desc", "")
        if not desc.startswith("Asian Handicap"): continue
        try: hcp = float(desc.split()[-1])
        except Exception: continue
        oc = me.get("outcomes", {})
        for side, outcome in (("home", "Home"), ("away", "Away")):
            # find the outcome key matching this side
            key = None
            for k in oc:
                if k.startswith(outcome): key = k
            if key is None: continue
            odds = float(oc[key])
            # home handicap is hcp; home wins the line if margin > -hcp
            # (home -2.5 needs margin >= 3); away wins if margin < -hcp.
            t = -hcp
            if side == "home":
                p_win = sum(p for d, p in md_ah.items() if d > t)
            else:
                p_win = sum(p for d, p in md_ah.items() if d < t)
            p_push = md_ah.get(int(t), 0.0) if float(t) == int(float(t)) else 0.0
            raw = p_win + 0.5 * p_push
            # margin-removed implied: use the pair (home/away odds of this line)
            other = "Away" if side == "home" else "Home"
            okey = None
            for k in oc:
                if k.startswith(other): okey = k
            if okey is None: continue
            imp = ti([odds, float(oc[okey])])[0][0]
            # side's own handicap: hcp for home, -hcp for away
            line = hcp if side == "home" else -hcp
            in_set = False
            if side != dom and line in (1.0, 1.5): in_set = True   # underdog +1.0/+1.5 only (rule 19)
            if side == dom and line <= 0.0: in_set = True           # dominant-team lines (giving goals / level)
            # D5/AH-EV fix (3 Dec 2026): the AH EV edge is built from the
            # MODEL fair odds 1/val (raw) with the cover win probability
            # as its basis — the old call let fair_odds default to the
            # BOOK fair 1/imp and ev_basis default to raw=val, so the
            # recorded raw_edge (val x (odds - 1/imp)) disagreed with
            # the calibrated value_edge (correct form) in sign and
            # size (Hapoel +1.0: raw_edge -10.1 vs value_edge +21.3).
            add(cand("asian_handicap", "Handicap", f"hcp={hcp:g}", key, odds, raw, imp, True,
                     conf_basis=raw * 100, in_set=in_set, direction=side,
                     fair_odds=1.0 / max(raw, 1e-6), ev_basis=p_win,
                     p_win=p_win, p_push=p_push))
    # ---- Handicap 3-way — RESTORED Amendment A2 (5 Dec 2026): a kept
    # family (priced AND selectable now that in_set is a label, not a
    # gate — FIX 5 Dec 2026 §2(e); same-payoff outcomes priced off the
    # blended 1X2 unions (audit A-F8) — Home (1:0) = DC 1X,
    # Away (0:1) = DC X2 — never a 0.0 placeholder, which a downstream
    # consumer would read as a real 0% probability (audit A-F7))
    for me in market_entries(eid, "Handicap"):
        desc = me.get("desc", "")
        if desc.startswith("Handicap ") and not desc.startswith("Asian Handicap"):
            oc = me.get("outcomes", {})
            if len(oc) == 3:
                odds = [float(v) for v in oc.values()]
                imp = ti(odds)[0]
                try:
                    hx, ax = (int(x) for x in desc.split(" ", 1)[1].split(":"))
                except Exception:
                    continue
                # home wins the handicap iff margin + shift > 0; draw iff == 0
                shift = hx - ax
                p_home = sum(v for k, v in md.items() if k + shift > 0)
                p_draw = md.get(-shift, 0.0)
                p_away = max(0.0, 1.0 - p_home - p_draw)
                if shift == 1:
                    # A-F8: Home (hx:ax) with hx-ax==1 duplicates DC 1X payoff —
                    # price off the blended 1X2 union (ph+pd), the SAME computation
                    # DC 1X reads, not the Poisson margin. Draw/Away split the
                    # remaining blended pa by the margin's relative odds.
                    marg_pa = sum(v for k, v in md.items() if k <= -1)
                    p_home = ph + pd
                    if marg_pa > 0:
                        p_draw = pa * (md.get(-1, 0.0) / marg_pa)
                        p_away = pa * (max(0.0, marg_pa - md.get(-1, 0.0)) / marg_pa)
                    else:
                        p_draw, p_away = 0.0, pa
                elif shift == -1:
                    # A-F8: Away (hx:ax) with hx-ax==-1 duplicates DC X2 payoff —
                    # price off the blended 1X2 union (pd+pa). Home/Draw split the
                    # remaining blended ph by the margin's relative odds.
                    marg_ph = sum(v for k, v in md.items() if k >= 1)
                    p_away = pd + pa
                    if marg_ph > 0:
                        p_home = ph * (sum(v for k, v in md.items() if k >= 2) / marg_ph)
                        p_draw = ph * (md.get(1, 0.0) / marg_ph)
                    else:
                        p_home, p_draw = ph, 0.0
                pmap = {"Home": p_home, "Draw": p_draw, "Away": p_away}
                for (k, v), i in zip(oc.items(), imp):
                    side = k.split(" (")[0]  # keys are "Home (1:0)" / "Draw (1:0)" / "Away (1:0)"
                    if side not in pmap:
                        continue
                    # F-233 recurrence (10 Dec 2026): the specifier is
                    # the market's line, carried from the desc (hx:ax
                    # parsed above) — the E2 form is hcp=X:Y (7 Dec
                    # mapping: "Home (3:0)" -> hcp=3:0). An empty
                    # specifier can never bind exactly (the booker reads
                    # the live specifier), so the candidate carries it.
                    # Back-ported from the live fix by D-71.
                    add(cand("handicap_3way", "Handicap", f"hcp={hx}:{ax}", k, v, pmap[side], i, False,
                             in_set=False, direction="na"))
    # ---- Totals + Asian totals
    ou = get_markets(eid, "Over/Under")
    for line in [0.5, 1.5, 2.5, 3.5, 4.5]:
        for dirc, oc_key in (("Over", f"Over {line:g}"), ("Under", f"Under {line:g}")):
            if oc_key not in ou: continue
            other = f"Under {line:g}" if dirc == "Over" else f"Over {line:g}"
            if other not in ou: continue
            po, _ = p_over(tot, line)
            raw = po if dirc == "Over" else 1 - po
            imp = ti([float(ou[oc_key]), float(ou[other])])[0][0]
            in_set = (dirc == "Over" and line in (1.5, 2.5))
            add(cand("totals", "Over/Under", f"total={line:g}", oc_key, ou[oc_key], raw, imp, False,
                     in_set=in_set, direction="goals" if dirc == "Over" else "under"))
    for line in [1, 2, 3, 4]:
        for dirc, oc_key in (("Over", f"Over {line:g}"), ("Under", f"Under {line:g}")):
            if oc_key not in ou: continue
            other = f"Under {line:g}" if dirc == "Over" else f"Over {line:g}"
            if other not in ou: continue
            po, pp = p_over(tot, line)
            raw = po + 0.5 * pp if dirc == "Over" else (1 - po - pp) + 0.5 * pp
            imp = ti([float(ou[oc_key]), float(ou[other])])[0][0]
            in_set = (dirc == "Over" and line in (2, 3))
            # FIX 5 Dec 2026 (§6 step 3): the asian_totals candidate is
            # cut; the whole-number line is registered ONCE, under
            # "totals" (the old code added the asian_totals cand AND a
            # totals copy of it). Phase 1: the whole-number Over/Under
            # line still registers once under totals; the DISTINCT
            # "Asian Total" market is priced separately under
            # asian_totals below.
            c = cand("totals", "Over/Under", f"total={line:g}", oc_key, ou[oc_key], raw, imp, True,
                     conf_basis=raw * 100, in_set=in_set, direction="goals" if dirc == "Over" else "under",
                     p_win=(po if dirc == "Over" else 1 - po - pp), p_push=pp)
            add(c)
    # ---- Asian Totals (Phase 1): the DISTINCT "Asian Total" market —
    # not the Over/Under whole lines above (those stay under totals).
    # Flag-gated; no such market was offered on 9+10 Dec.
    if gs.phase1_new_families_enabled():
        at = get_markets(eid, "Asian Total")
        if at:
            for line in (1.5, 2.5):
                oc_key = f"Over {line:g}"
                if oc_key not in at: continue
                other = f"Under {line:g}"
                if other not in at: continue
                po, _ = p_over(lh + la, line)
                imp = ti([float(at[oc_key]), float(at[other])])[0][0]
                add(cand("asian_totals", "Asian Total", f"total={line:g}", oc_key, at[oc_key],
                         po, imp, False, in_set=True, direction="goals"))
    # ---- Team totals — RESTORED Amendment A2 (5 Dec 2026): a kept family.
    for side, mname, lam in (("home", "Home O/U", lh), ("away", "Away O/U", la)):
        tm = get_markets(eid, mname)
        for line in [0.5, 1.5, 2.5]:
            for dirc, oc_key in (("Over", f"Over {line:g}"), ("Under", f"Under {line:g}")):
                if oc_key not in tm: continue
                other = f"Under {line:g}" if dirc == "Over" else f"Over {line:g}"
                if other not in tm: continue
                # Dead-odds guard (same _is_live rule as Double
                # Chance above): a suspended 1.0/0.0 pair is not a
                # price, and margin_removed_implied raises on it,
                # which killed the whole batch on the 10 Dec replay.
                if not _is_live(tm[oc_key]) or not _is_live(tm[other]):
                    continue
                po, _ = p_over(lam, line)
                raw = po if dirc == "Over" else 1 - po
                imp = ti([float(tm[oc_key]), float(tm[other])])[0][0]
                in_set = (dirc == "Over" and line in (0.5, 1.5))
                add(cand("team_totals", mname, f"total={line:g}", oc_key, tm[oc_key], raw, imp, False,
                         in_set=in_set, direction=side if dirc == "Over" else "under"))
    # ---- Half-scoped team totals — D-27: the half-twin of the loop
    # above, same lines and directions (Over = side direction, Under =
    # Under-direction, recorded never selected). Flag-gated.
    if gs.d27_new_markets_enabled():
        for side, mname, lam in (("home", "1st Half - Home O/U", M["h1"]),
                                 ("away", "1st Half - Away O/U", M["a1"]),
                                 ("home", "2nd Half - Home Team Total", M["h2"]),
                                 ("away", "2nd Half - Away Team Total", M["a2"])):
            tm = get_markets(eid, mname)
            for line in [0.5, 1.5, 2.5]:
                for dirc, oc_key in (("Over", f"Over {line:g}"), ("Under", f"Under {line:g}")):
                    if oc_key not in tm: continue
                    other = f"Under {line:g}" if dirc == "Over" else f"Over {line:g}"
                    if other not in tm: continue
                    # Dead-odds guard (same _is_live rule as Double
                    # Chance above): a suspended 1.0/0.0 pair is not a
                    # price, and margin_removed_implied raises on it,
                    # which killed the whole batch on the 10 Dec replay.
                    if not _is_live(tm[oc_key]) or not _is_live(tm[other]):
                        continue
                    po, _ = p_over(lam, line)
                    raw = po if dirc == "Over" else 1 - po
                    imp = ti([float(tm[oc_key]), float(tm[other])])[0][0]
                    in_set = (dirc == "Over" and line in (0.5, 1.5))
                    add(cand("team_totals", mname, f"total={line:g}", oc_key, tm[oc_key], raw, imp, False,
                             in_set=in_set, direction=side if dirc == "Over" else "under"))
    # ---- BTTS — RESTORED Amendment A2 (5 Dec 2026): a kept family
    # (market name is GG/NG on Bookie)
    gg = get_markets(eid, "GG/NG")
    if gg.get("Yes") and gg.get("No"):
        pb = (1 - pois(lh, 0)) * (1 - pois(la, 0))
        imp = ti([float(gg["Yes"]), float(gg["No"])])[0][0]
        add(cand("btts", "GG/NG", "", "Yes", gg["Yes"], pb, imp, False,
                 in_set=True, direction="goals"))
        add(cand("btts", "GG/NG", "", "No", gg["No"], 1 - pb, 1 - imp, False,
                 in_set=False, direction="under"))
    # ---- Draw-or-BTTS (Phase 1): "Draw Or GG/NG", Yes only. P(Yes) =
    # P(draw) + P(BTTS) - P(draw AND BTTS), from the one exact Poisson
    # grid — never the independence shortcut. Flag-gated.
    if gs.phase1_new_families_enabled():
        dob = get_markets(eid, "Draw Or GG/NG")
        if dob.get("Yes") and dob.get("No"):
            # pb is recomputed here (the BTTS block's pb is scoped to
            # the GG/NG market; Draw Or GG/NG can be offered alone).
            p_btts = (1 - pois(lh, 0)) * (1 - pois(la, 0))
            p_both = sum(pois(lh, k) * pois(la, k) for k in range(1, 13))
            p_yes = pd + p_btts - p_both
            imp = ti([float(dob["Yes"]), float(dob["No"])])[0][0]
            add(cand("draw_or_btts", "Draw Or GG/NG", "", "Yes", dob["Yes"], p_yes, imp, False,
                     in_set=True, direction="goals"))
    # ---- Both Halves (market name is "Both Halves Under X.5", desc "Both Halves Under 1.5")
    # D-18 (10 Dec 2026): the ONLY rate is the measured one (M["bh_measured"]:
    # football-data season rates first, else goal-timing halves last-10
    # counts, both sides n>=5). When it is None the market is UNAVAILABLE
    # — no candidate, "Not publicly available" — never priced from the
    # Poisson total, which is how 22 picks were made on a rate that was
    # never computed. The Yes side stays Under-direction (banned by rule 17);
    # it is priced from the measured complement (1 - p_no), never selected.
    bh = get_markets(eid, "Both Halves Under X.5")
    if bh.get("Yes") is not None and bh.get("No") is not None and M.get("bh_measured") is not None:
        p_no, _nh, _na, _src = M["bh_measured"]
        imp = ti([float(bh["Yes"]), float(bh["No"])])[0]
        _c = cand("both_halves", "Both Halves Under X.5", "total=1.5", "No", bh["No"], p_no, imp[1], False,
                  in_set=True, direction="goals")
        if _c is not None:
            _c.update({"bh_rate": round(p_no, 4), "bh_n_home": _nh, "bh_n_away": _na, "bh_source": _src})
            add(_c)
        add(cand("both_halves", "Both Halves Under X.5", "total=1.5", "Yes", bh["Yes"], 1 - p_no, imp[0], False,
                 in_set=False, direction="under"))
    # Both Halves Over 1.5 / Over 0.5: priced only, not in the rule-19 set
    bho = get_markets(eid, "Both Halves Over X.5")
    if bho.get("Yes") is not None and bho.get("No") is not None:
        l1, l2 = M["h1"] + M["a1"], M["h2"] + M["a2"]
        p_both_over = (1 - pois(l1, 0) - pois(l1, 1)) * (1 - pois(l2, 0) - pois(l2, 1))
        imp = ti([float(bho["Yes"]), float(bho["No"])])[0]
        add(cand("both_halves", "Both Halves Over X.5", "total=1.5", "Yes", bho["Yes"], p_both_over, imp[0], False,
                 in_set=False, direction="goals"))
        add(cand("both_halves", "Both Halves Over X.5", "total=1.5", "No", bho["No"], 1 - p_both_over, imp[1], False,
                 in_set=False, direction="under"))
    bho05 = get_markets(eid, "Both Halves Over 0.5")
    if bho05.get("Yes") is not None and bho05.get("No") is not None:
        l1, l2 = M["h1"] + M["a1"], M["h2"] + M["a2"]
        p_both05 = (1 - pois(l1, 0)) * (1 - pois(l2, 0))
        imp = ti([float(bho05["Yes"]), float(bho05["No"])])[0]
        add(cand("both_halves", "Both Halves Over 0.5", "total=0.5", "Yes", bho05["Yes"], p_both05, imp[0], False,
                 in_set=False, direction="goals"))
        add(cand("both_halves", "Both Halves Over 0.5", "total=0.5", "No", bho05["No"], 1 - p_both05, imp[1], False,
                 in_set=False, direction="under"))
    # ---- Halves totals — Amendments A2/A3 (5 Dec 2026): H1 Over 0.5
    # stays CUT (H1: only Over 1.5, family "halves"); H2 Over at EVERY
    # offered line prices under the NEW family "second_half_goals"
    # (whole lines: value incl. half-push, EV edge like totals).
    hm1 = get_markets(eid, "1st Half - Over/Under")
    if hm1:
        # 16 Dec 2026: H1 Over 0.5 cut lifted; FH prices at EVERY
        # offered line like SH, family "halves" (no first_half_goals
        # family in the register), whole lines push-aware.
        hlam1 = M["h1"] + M["a1"]
        for oc_key in sorted(hm1.keys()):
            mm = re.match(r'(Over|Under)\s+(\d+(?:\.\d+)?)', oc_key)
            if not mm: continue
            dirc, line = mm.group(1), float(mm.group(2))
            other = f"Under {line:g}" if dirc == "Over" else f"Over {line:g}"
            if other not in hm1: continue
            po, pp = p_over(hlam1, line)
            imp = ti([float(hm1[oc_key]), float(hm1[other])])[0][0]
            if pp > 0:
                raw = po + 0.5 * pp if dirc == "Over" else (1 - po - pp) + 0.5 * pp
                add(cand("halves", "1st Half - Over/Under", f"total={line:g}", oc_key, hm1[oc_key], raw, imp, True,
                         conf_basis=raw * 100, in_set=(dirc == "Over" and line in (1.0, 2.0)),
                         direction="goals" if dirc == "Over" else "under",
                         p_win=(po if dirc == "Over" else 1 - po - pp), p_push=pp))
            else:
                raw = po if dirc == "Over" else 1 - po
                add(cand("halves", "1st Half - Over/Under", f"total={line:g}", oc_key, hm1[oc_key], raw, imp, False,
                         in_set=(dirc == "Over" and line == 0.5), direction="goals" if dirc == "Over" else "under"))
    hm2 = get_markets(eid, "2nd Half - Total")
    if hm2:
        hlam2 = M["h2"] + M["a2"]
        for oc_key in sorted(hm2.keys()):
            mm = re.match(r'(Over|Under)\s+(\d+(?:\.\d+)?)', oc_key)
            if not mm: continue
            dirc, line = mm.group(1), float(mm.group(2))
            other = f"Under {line:g}" if dirc == "Over" else f"Over {line:g}"
            if other not in hm2: continue
            po, pp = p_over(hlam2, line)
            imp = ti([float(hm2[oc_key]), float(hm2[other])])[0][0]
            if pp > 0:
                raw = po + 0.5 * pp if dirc == "Over" else (1 - po - pp) + 0.5 * pp
                add(cand("second_half_goals", "2nd Half - Total", f"total={line:g}", oc_key, hm2[oc_key], raw, imp, True,
                         conf_basis=raw * 100, in_set=(dirc == "Over" and line in (1.0, 2.0)),
                         direction="goals" if dirc == "Over" else "under",
                         p_win=(po if dirc == "Over" else 1 - po - pp), p_push=pp))
            else:
                raw = po if dirc == "Over" else 1 - po
                add(cand("second_half_goals", "2nd Half - Total", f"total={line:g}", oc_key, hm2[oc_key], raw, imp, False,
                         in_set=(dirc == "Over" and line == 0.5), direction="goals" if dirc == "Over" else "under"))
    # ---- Excluded Number of Goals — Amendment A3 (5 Dec 2026): the
    # 17th family, one canonical key for all four variants. Live market
    # name is "Excluded Goals" (alias "Excluded Number of Goals").
    # FIX 1 (6 Dec 2026, family-dominance bug): priced off the BOOK's
    # de-vigged exact-total distribution, NOT the Poisson scoreline
    # matrix. Each variant takes its partition from the corresponding
    # totals market ('Goal Bounds' / '- Home' / '- Away' / '- 1st Half');
    # "N+" outcomes exclude N or more: P(win) = P(goals < N).
    # Fail-closed per variant: no complete partition -> no candidate.
    _GB_FOR_EXCLUDED = {"Excluded Goals": "Goal Bounds",
                        "Excluded Goals - Home": "Goal Bounds - Home",
                        "Excluded Goals - Away": "Goal Bounds - Away",
                        "Excluded Goals - 1st Half": "Goal Bounds - 1st Half"}
    _gb_markets = {v: get_markets(eid, _GB_FOR_EXCLUDED[v])
                   for v in ("Excluded Goals", "Excluded Goals - Home",
                             "Excluded Goals - Away", "Excluded Goals - 1st Half")}
    for _mname in ("Excluded Goals", "Excluded Goals - Home",
                   "Excluded Goals - Away", "Excluded Goals - 1st Half"):
        _m = get_markets(eid, _mname) or get_markets(eid, _mname.replace("Excluded Goals", "Excluded Number of Goals"))
        if not _m: continue
        _keys = [k for k in _m.keys() if re.match(r'^\d+\+?$', k)]
        if not _keys: continue
        # FIX 5 Dec 2026 (Slice 5 Part A, gs): Excluded outcomes
        # overlap, so the implied de-vigs by sum/(K-1) via the shared
        # gs.margin_removed_implied_for_market — NOT ti() (partition
        # de-vig: a 1.03 shot showed 18.7% implied instead of 88.8%
        # and carried a phantom +53pt edge). None = dead odds in the
        # market: skip that outcome, fail-closed.
        _mk = {"name": _mname, "outcomes": {k: float(_m[k]) for k in _m.keys()}}
        for _key in _keys:
            _imp = gs.margin_removed_implied_for_market(_mk, _key)
            if _imp is None: continue
            _p = gs.book_excluded_prob(_gb_markets[_mname], _key)
            if _p is None:
                continue
            add(cand("excluded_number_of_goals", _mname, "", _key, _m[_key], _p, _imp, False,
                     in_set=True, direction="goals"))
    # ---- Clean Sheet / Win to Nil — D-27 (10 Dec 2026): one family
    # for all clean-sheet shapes. Priced off the one exact Poisson
    # grid (same pattern as Draw-or-BTTS): P(team clean sheet) =
    # P(opponent goals = 0); P(win to nil) = P(win AND opponent 0);
    # P(Or Any Clean Sheet) = P(result) + P(any clean sheet) -
    # P(result AND any clean sheet). Yes only (like BTTS Yes only).
    # Flag-gated.
    if gs.d27_new_markets_enabled():
        _ph_s, _pd_s, _pa_s = p_1x2(lh, la)
        _p_cs_h = pois(la, 0); _p_cs_a = pois(lh, 0)
        _p_any_cs = _p_cs_h + _p_cs_a - _p_cs_h * _p_cs_a
        _p_wtn_h = (1 - pois(lh, 0)) * _p_cs_h
        _p_wtn_a = _p_cs_a * (1 - pois(la, 0))
        _p_00 = pois(lh, 0) * pois(la, 0)
        _cs = (
            ("Home Team Clean Sheet", _p_cs_h, "home"),
            ("Away Team Clean Sheet", _p_cs_a, "away"),
            ("Home Team Win To Nil", _p_wtn_h, "home"),
            ("Away Team Win To Nil", _p_wtn_a, "away"),
            ("Home Or Any Clean Sheet", _ph_s + _p_any_cs - _p_wtn_h, "home"),
            ("Away Or Any Clean Sheet", _pa_s + _p_any_cs - _p_wtn_a, "away"),
            ("Draw Or Any Clean Sheet", _pd_s + _p_any_cs - _p_00, "draw"),
        )
        _p_cs_h1 = pois(M["a1"], 0); _p_cs_a1 = pois(M["h1"], 0)
        _p_cs_h2 = pois(M["a2"], 0); _p_cs_a2 = pois(M["h2"], 0)
        _cs_h = (
            ("1st Half - Home Clean Sheet", _p_cs_h1, "home"),
            ("1st Half - Away Clean Sheet", _p_cs_a1, "away"),
            ("2nd Half - Home Clean Sheet", _p_cs_h2, "home"),
            ("2nd Half - Away Clean Sheet", _p_cs_a2, "away"),
            ("HT Home to Win to Nil Yes/No", (1 - pois(M["h1"], 0)) * _p_cs_h1, "home"),
            ("HT Away to Win to Nil Yes/No", _p_cs_a1 * (1 - pois(M["a1"], 0)), "away"),
            ("2nd Half Home to Win to Nil Y/N", (1 - pois(M["h2"], 0)) * _p_cs_h2, "home"),
            ("2nd Half Away to Win to Nil Y/N", _p_cs_a2 * (1 - pois(M["a2"], 0)), "away"),
        )
        for _mname, _p, _dirc in list(_cs) + list(_cs_h):
            _m = get_markets(eid, _mname)
            if not _m or "Yes" not in _m or "No" not in _m: continue
            _imp = ti([float(_m["Yes"]), float(_m["No"])])[0][0]
            add(cand("clean_sheet", _mname, "", "Yes", _m["Yes"], _p, _imp, False,
                     in_set=True, direction=_dirc))
    # ---- Win Either Half
    for side, mname, h1w, h2w in (("home", "Home To Win Either Half", M["h1"], M["h2"]),
                                  ("away", "Away To Win Either Half", M["a1"], M["a2"])):
        we = get_markets(eid, mname)
        if we.get("Yes") is None or we.get("No") is None: continue
        # half win probs: side's half goals vs opponent's half goals
        if side == "home":
            pw1 = p_half_win(M["h1"], M["a1"]); pw2 = p_half_win(M["h2"], M["a2"])
        else:
            pw1 = p_half_win(M["a1"], M["h1"]); pw2 = p_half_win(M["a2"], M["h2"])
        p_we = 1 - (1 - pw1) * (1 - pw2)
        # cross-check: match win implied by half lambdas vs 1X2
        lh_half = (M["h1"] + M["h2"]) if side == "home" else (M["a1"] + M["a2"])
        la_half = (M["a1"] + M["a2"]) if side == "home" else (M["h1"] + M["h2"])
        ph_h, _, pa_h = p_1x2(lh_half, la_half)
        ref = ph_h if side == "home" else pa_h
        one = ph if side == "home" else pa
        ok = abs(ref - one) <= 0.10
        imp = ti([float(we["Yes"]), float(we["No"])])[0]
        c = cand("halves", mname, "", "Yes", we["Yes"], p_we, imp[0], False,
                 in_set=ok, direction=side)
        if c:
            c["p_win_h1"] = round(pw1, 3); c["p_win_h2"] = round(pw2, 3)
            c["p_win_match"] = round(1 - (1 - pw1) * (1 - pw2), 3)
            c["note"] = "" if ok else "cross-check >10pts"
            add(c)
        add(cand("halves", mname, "", "No", we["No"], 1 - p_we, imp[1], False,
                 in_set=False, direction="under"))
    # ---- 2nd Half Double Chance (FIX 5 Dec 2026, D-b/B2 — added in the
    # same landing as the H1/H2 Over 0.5 cut, so Halves 10 has legs to
    # book). Same lambda basis as Win Either Half: 2nd-half win
    # probabilities from the half lambdas. EV method like full-time DC
    # (overlap outcomes, de-vig by sum/2 via margin_removed_implied
    # overlap=True in ti()); family "halves". conf_basis is the
    # 2nd-half win prob of the favoured side (§2(c)).
    h2dc = get_markets(eid, "2nd Half - Double Chance")
    # FIX-FIRST (review F4): liveness, not truthiness — 1.0 is truthy but
    # margin_removed_implied raises on odds <= 1.0.
    if h2dc and all(_is_live(h2dc.get(k))
                   for k in ("Home or Draw", "Home or Away", "Draw or Away")):
        pwh2 = p_half_win(M["h2"], M["a2"]); pwa2 = p_half_win(M["a2"], M["h2"])
        pd2 = max(0.0, 1.0 - pwh2 - pwa2)
        o1, o12, o2 = (float(h2dc["Home or Draw"]), float(h2dc["Home or Away"]),
                      float(h2dc["Draw or Away"]))
        imp2, _ = gs.margin_removed_implied([o1, o12, o2], overlap=True)
        for oc, pr, pwside, dirc in (("Home or Draw", 1 - pwa2, pwh2, "home"),
                                     ("Home or Away", 1 - pd2, max(pwh2, pwa2), "either"),
                                     ("Draw or Away", 1 - pwh2, pwa2, "away")):
            idx = {"Home or Draw": 0, "Home or Away": 1, "Draw or Away": 2}[oc]
            add(cand("halves", "2nd Half - Double Chance", "", oc, h2dc[oc], pr, imp2[idx], True,
                     conf_basis=pwside * 100, in_set=True, direction=dirc,
                     fair_odds=1.0 / max(pr, 1e-6), ev_kind="dc"))
    # ---- Half-scoped 1X2 — D-27: the half-twin of the full-match 1X2
    # block, off the half lambdas (de-vigged like full-match 1X2,
    # in_set=True — the halves norm). Flag-gated.
    if gs.d27_new_markets_enabled():
        for mname, hf, ha in (("1st Half - 1X2", M["h1"], M["a1"]),
                              ("2nd Half - 1X2", M["h2"], M["a2"])):
            hm = get_markets(eid, mname)
            if hm.get("Home") and hm.get("Draw") and hm.get("Away"):
                _ph_h, _pd_h, _pa_h = p_1x2(hf, ha)
                _imp = ti([float(hm["Home"]), float(hm["Draw"]), float(hm["Away"])])[0]
                add(cand("halves", mname, "", "Home", hm["Home"], _ph_h, _imp[0], False,
                         in_set=True, direction="home"))
                add(cand("halves", mname, "", "Draw", hm["Draw"], _pd_h, _imp[1], False,
                         in_set=True, direction="draw"))
                add(cand("halves", mname, "", "Away", hm["Away"], _pa_h, _imp[2], False,
                         in_set=True, direction="away"))
    # ---- 1st Half Double Chance — D-27: the 1H twin of the 2H DC
    # block above (same EV method, same lambda basis). Flag-gated.
    if gs.d27_new_markets_enabled():
        h1dc = get_markets(eid, "1st Half - Double Chance")
        if h1dc and all(_is_live(h1dc.get(k))
                       for k in ("Home or Draw", "Home or Away", "Draw or Away")):
            pwh1 = p_half_win(M["h1"], M["a1"]); pwa1 = p_half_win(M["a1"], M["h1"])
            pd1 = max(0.0, 1.0 - pwh1 - pwa1)
            o1, o12, o2 = (float(h1dc["Home or Draw"]), float(h1dc["Home or Away"]),
                          float(h1dc["Draw or Away"]))
            imp1, _ = gs.margin_removed_implied([o1, o12, o2], overlap=True)
            for oc, pr, pwside, dirc in (("Home or Draw", 1 - pwa1, pwh1, "home"),
                                         ("Home or Away", 1 - pd1, max(pwh1, pwa1), "either"),
                                         ("Draw or Away", 1 - pwh1, pwa1, "away")):
                idx = {"Home or Draw": 0, "Home or Away": 1, "Draw or Away": 2}[oc]
                add(cand("halves", "1st Half - Double Chance", "", oc, h1dc[oc], pr, imp1[idx], True,
                         conf_basis=pwside * 100, in_set=True, direction=dirc,
                         fair_odds=1.0 / max(pr, 1e-6), ev_kind="dc"))
    # ---- Result & Totals combos (Over-side only in set); de-vig within each line's entry
    for me in market_entries(eid, "1X2 & Over/Under"):
        desc = me.get("desc", "")
        try: line = float(desc.split()[-1])
        except Exception: continue
        rt = me.get("outcomes", {})
        vals = [float(x) for x in rt.values()]
        t = sum(1.0 / x for x in vals)
        for k, v in rt.items():
            parts = k.split(" & ")
            if len(parts) != 2: continue
            res, tot_dir = parts
            is_over = tot_dir.startswith("Over")
            p_res = {"Home": ph, "Draw": pd, "Away": pa}.get(res)
            if p_res is None: continue
            po, _ = p_over(tot, line)
            p_tot = po if is_over else 1 - po
            raw = p_joint_exact(lh, la, res, line, over=is_over)
            imp = (1.0 / float(v)) / t
            add(cand("result_and_totals", "1X2 & Over/Under", f"total={line:g}", k, v, raw, imp, False,
                     in_set=is_over, direction="goals" if is_over else "under"))
    # ---- OR-markets 854-859 (D5 fix, 3 Dec 2026): "Home/Away/Draw Team Or
    # Over/Under X.5" (Yes/No) were never priced by any builder, though
    # offered on 77/125 fixtures. Priced here into result_and_totals:
    # P(side OR total-line) = P(side) + P(line) - P(side AND line), with
    # the joint from the exact Poisson grid (Fix 1) and the side marginal
    # from the same grid (Skellam p_1x2) — never the blended 1X2, so all
    # three terms share one distribution. Over-side Yes is in-set;
    # Under-side Yes and every No are priced but out-of-set
    # (Under-direction / complement, banned by rule 17, never selected).
    # Pure-grid side marginals (Skellam from the model lambdas).
    ph_s, pd_s, pa_s = p_1x2(lh, la)
    for me in EV_BY_ID[eid].get("odds", {}).get("markets", []):
        mname = me.get("name") or ""
        if " Or Over " not in mname and " Or Under " not in mname: continue
        mdesc = str(me.get("desc") or "")
        mm = re.search(r"(Over|Under)\s+(\d+(?:\.\d+)?)", mdesc)
        if not mm: continue
        over = mm.group(1) == "Over"
        line = float(mm.group(2))
        if mname.startswith("Home"): p_side, side = ph_s, "home"
        elif mname.startswith("Away"): p_side, side = pa_s, "away"
        elif mname.startswith("Draw"): p_side, side = pd_s, "draw"
        else: continue
        outs = me.get("outcomes", {})
        if "Yes" not in outs or "No" not in outs: continue
        po, _ = p_over(tot, line)
        p_line = po if over else 1 - po
        p_joint = p_joint_exact(lh, la, side.capitalize(), line, over)
        p_yes = p_side + p_line - p_joint
        imp_o = ti([float(outs["Yes"]), float(outs["No"])])[0]
        spec = f"total={line:g}"
        add(cand("result_and_totals", mname, spec, "Yes", outs["Yes"], p_yes, imp_o[0], False,
                 in_set=over, direction="goals" if over else "under"))
        add(cand("result_and_totals", mname, spec, "No", outs["No"], 1 - p_yes, imp_o[1], False,
                 in_set=False, direction="under" if over else "goals"))
    # ---- Goal Bounds (exact-total partition de-vig)
    gb = get_markets(eid, "Goal Bounds")
    if gb:
        # FIX 1 (6 Dec 2026, family-dominance bug): the range model
        # probability is the BOOK's de-vigged exact-total probability
        # (gs.book_range_prob), NOT the Poisson tot_probs distribution
        # below (removed) — the thin-tailed Poisson overstates P(1-3)
        # by ~4pts on every fixture. No complete book partition ->
        # the range is skipped (fail closed, never Poisson).
        # de-vig using exact totals if offered
        exact_keys = [k for k in ("0", "1", "2", "3", "4", "5+") if k in gb]
        imp_map = {}
        if len(exact_keys) >= 4:
            t = sum(1.0 / float(gb[k]) for k in exact_keys)
            for k in exact_keys: imp_map[k] = (1.0 / float(gb[k])) / t
        def range_prob(r):
            return gs.book_range_prob(gb, r)
        def range_imp(r):
            if r in imp_map: return imp_map[r]
            if "-" in r:
                a, b = r.split("-")
                if b.endswith("+"):
                    return sum(imp_map.get(str(k), 0.0) for k in range(int(a), 5)) + imp_map.get("5+", 0.0)
                return sum(imp_map.get(str(k), 0.0) for k in range(int(a), int(b) + 1))
            return 0.0
        for k, v in gb.items():
            if k in exact_keys: continue
            if k.endswith("+"): continue  # open-ended ranges (1-5+, 2-5+, 5+) are not bookable selections
            raw = range_prob(k)
            if raw is None: continue
            imp = range_imp(k)
            if imp <= 0: continue
            in_set = (not k.startswith("0")) and ("-" in k or k in ("1", "2", "3", "4"))
            add(cand("goal_bounds", "Goal Bounds", "", k, v, raw, imp, False,
                     in_set=in_set, direction="goals"))
    # ---- To Qualify (single-leg cups only; DBU Pokalen QF is 2-legged -> skip pricing)
    league = FIX[eid]["league"]
    if has_market(eid, "To Qualify") and "DBU Pokalen" not in league:
        tq = get_markets(eid, "To Qualify")
        if tq.get("Home") and tq.get("Away"):
            imp = ti([float(tq["Home"]), float(tq["Away"])])[0]
            qh = ph + 0.5 * pd; qa = pa + 0.5 * pd
            add(cand("to_qualify", "To Qualify", "", "Home", tq["Home"], qh, imp[0], False,
                     in_set=(ph >= pa), direction="home"))
            add(cand("to_qualify", "To Qualify", "", "Away", tq["Away"], qa, imp[1], False,
                     in_set=(pa > ph), direction="away"))
    # ---- Corners
    if M["ch"] is not None and M["ca"] is not None:
        for side, mname, lam in (("home", "Home Team Total Corners", M["ch"]),
                                 ("away", "Away Team Total Corners", M["ca"])):
            cm = get_markets(eid, mname)
            for line in [2.5, 3.5, 4.5, 5.5]:
                for dirc, oc_key in (("Over", f"Over {line:g}"), ("Under", f"Under {line:g}")):
                    if oc_key not in cm: continue
                    other = f"Under {line:g}" if dirc == "Over" else f"Over {line:g}"
                    if other not in cm: continue
                    po, _ = (_cp.nb_over_prob(lam, line) if _cp.enabled() else p_over(lam, line))
                    raw = po if dirc == "Over" else 1 - po
                    imp = ti([float(cm[oc_key]), float(cm[other])])[0][0]
                    _pen = _cp.low_line_penalty_pts(
                        lam, line, (2.5, 3.5, 4.5, 5.5)) if dirc == "Over" else 0.0
                    add(cand("corners", mname, f"total={line:g}", oc_key, cm[oc_key], raw, imp, False,
                             in_set=(dirc == "Over" and line in (2.5, 3.5, 4.5)
                                     and _cp.distance_selectable(
                                         lam, line, (2.5, 3.5, 4.5, 5.5))),
                             direction=side if dirc == "Over" else "under",
                             conf_extra=_pen,
                             extra={"low_line_penalty_pts": _pen,
                                    "distance_line": _cp.distance_line(
                                        lam, (2.5, 3.5, 4.5, 5.5)),
                                    "corners_lambda": round(lam, 3)}))
        tcm = get_markets(eid, "Corners - Over/Under")
        for line in [7.5, 8.5, 9.5, 10.5]:
            for dirc, oc_key in (("Over", f"Over {line:g}"), ("Under", f"Under {line:g}")):
                if oc_key not in tcm: continue
                other = f"Under {line:g}" if dirc == "Over" else f"Over {line:g}"
                if other not in tcm: continue
                po, _ = (_cp.nb_over_prob(M["ch"] + M["ca"], line) if _cp.enabled() else p_over(M["ch"] + M["ca"], line))
                raw = po if dirc == "Over" else 1 - po
                imp = ti([float(tcm[oc_key]), float(tcm[other])])[0][0]
                # F2: total corners in-set for Over lines (Under stays
                # out, rule 17).
                _tpen = _cp.low_line_penalty_pts(
                    M["ch"] + M["ca"], line,
                    (7.5, 8.5, 9.5, 10.5)) if dirc == "Over" else 0.0
                add(cand("corners", "Corners - Over/Under", f"total={line:g}", oc_key, tcm[oc_key],
                         raw, imp, False,
                         in_set=(dirc == "Over" and _cp.distance_selectable(
                             M["ch"] + M["ca"], line, (7.5, 8.5, 9.5, 10.5))),
                         direction="goals" if dirc == "Over" else "under",
                         conf_extra=_tpen,
                         extra={"low_line_penalty_pts": _tpen,
                                "distance_line": _cp.distance_line(
                                    M["ch"] + M["ca"], (7.5, 8.5, 9.5, 10.5)),
                                "corners_lambda": round(M["ch"] + M["ca"], 3)}))
    # ---- Shots on Target (Phase 1): team + match Over lines off the
    # offered market, priced off the SoT lambdas (M["sh"]/M["sa"]) —
    # the corners block above is the template, except lines are read
    # off the offered market (the book offers 0.5-9.5 team, 4.5-15.5
    # match) and only Over lines are priced (Under is rule-17 banned).
    # Whole lines carry push value like the totals whole lines.
    # Flag-gated. No confidence discount: the corners -4 is
    # corners-only.
    # .get: with the flag default ON (Slice C, 16 Dec 2026) a model
    # dict without SoT lambdas must skip, not KeyError.
    if gs.phase1_new_families_enabled() and M.get("sh") is not None and M.get("sa") is not None:
        for mname, lam in (("Home Team Shots on Target O/U", M["sh"]),
                           ("Away Team Shots on Target O/U", M["sa"]),
                           ("Shots on Target Over/Under", M["sh"] + M["sa"])):
            sm = get_markets(eid, mname)
            if not sm: continue
            for oc_key in sorted(sm):
                _mm = re.match(r'Over\s+(\d+(?:\.\d+)?)', oc_key)
                if not _mm: continue
                line = float(_mm.group(1))
                other = f"Under {_mm.group(1)}"
                if other not in sm: continue
                # Dead-odds guard (same _is_live rule as above): a
                # suspended SoT line at 0.0/1.0 is not a price and
                # must not enter the de-vig, or ti() raises and the
                # whole batch dies on one dead leg.
                if not _is_live(sm[oc_key]) or not _is_live(sm[other]):
                    continue
                po, pp = p_over(lam, line)
                imp = ti([float(sm[oc_key]), float(sm[other])])[0][0]
                if pp > 0:
                    raw = po + 0.5 * pp
                    add(cand("shots_on_target", mname, f"total={line:g}", oc_key, sm[oc_key],
                             raw, imp, True, conf_basis=raw * 100, in_set=True, direction="goals",
                             p_win=po, p_push=pp))
                else:
                    add(cand("shots_on_target", mname, f"total={line:g}", oc_key, sm[oc_key],
                             po, imp, False, in_set=True, direction="goals"))
    # ---- Cards / shots / fouls / offsides: CUT 5 Dec 2026 (§6 step 3,
    # D-b/B2) — no longer priced as candidates.
    return out

# ------------------------------------------------------------- scoring / selection
# --- RSS-NEWS (Slice C, RSS adapt, 5 Dec 2026; PACKET-CONTRACT.md §5) ---
# Complement to the rule-16 preview News component. Reads the `news`
# block attached to the fixture's enrichment packet by enrich_v2.py
# (Slice B) from the already-fetched rss_news_<date>.json — never a
# fetch, never a price/pick change. Rules (contract §5):
#   * status "no_news" (or block missing) -> preview value unchanged.
#   * conflicts > 0 either side -> cap at 40 (contradiction band).
#   * supports_recommendation either side, 0 conflicts both sides,
#     preview value == 50 -> lift to 70 (one step only).
# RSS never lifts 70 -> 100 and never moves News by more than the
# contract's one step; the News component keeps its 0.10 weight in
# goat_scoring.combined_score, so the max RSS move is +2.0 combined
# points. Returns (adjusted_news, rss_note_or_None).
def rss_adjust_news(preview_news, rss_block):
    if not isinstance(preview_news, (int, float)):
        return preview_news, None
    if not isinstance(rss_block, dict) or rss_block.get("status") != "has_news":
        return preview_news, None
    home = rss_block.get("home") or {}
    away = rss_block.get("away") or {}
    if (home.get("conflicts") or 0) > 0 or (away.get("conflicts") or 0) > 0:
        ents = sorted(set((home.get("conflict_entities") or [])
                          + (away.get("conflict_entities") or [])))
        note = ("RSS news conflict (%s)" % ", ".join(ents)) if ents else "RSS news conflict"
        return min(preview_news, 40), note
    if (home.get("supports_recommendation") or away.get("supports_recommendation")) and preview_news == 50:
        return 70, "RSS news supports recommendation (2+ fresh rows, no conflict)"
    return preview_news, None


def news_for(c, pv):
    d = c["direction"]
    if d in ("home", "away"): return pv.get(d, 70)
    if d == "goals": return pv.get("goals", 70)
    if d == "either": return 70
    if d == "under": return 40 if pv.get("low") else 70
    return 70

def data_score(M, pv):
    s = 0
    if M["covered"]: s += 25          # football-data xG / division base rates
    if M["elo_h"] is not None and M["elo_a"] is not None: s += 15
    if M["precip"] is not None or M["wind"] is not None: s += 10
    if M["adequate"]: s += 25
    if pv["n"] >= 5: s += 15
    if pv.get("news"): s += 10
    return s

def p_win_for_pick(pick_c, M):
    """D3 fix (3 Dec 2026): the verdict's p_win is ALWAYS the SELECTED
    side's 1X2 win probability — the audit's NE7 convention (see
    goal_verifier_evidence._oriented_model_probs). The old code recorded
    the home win probability for every pick, so every Away-side DC/DNB
    leg was audited and merged on the wrong side (Wales v Spain X2:
    rule-25 EV -86.4 instead of ~-1.7). DC 12 has no single side;
    _selected_side resolves it to home, so p_win=ph keeps the
    orientation consistent."""
    if pick_c is None: return round(M["ph"], 3)
    fam = pick_c.get("family")
    out = (pick_c.get("outcome") or "")
    if fam == "double_chance":
        if out.startswith("Draw or Away"): return round(M["pa"], 3)
        return round(M["ph"], 3)  # 1X and 12 (12 resolves to home)
    text = (out + " " + (pick_c.get("market") or "")).lower()
    if out.startswith("Away") or "away team or" in text or "away or" in text:
        return round(M["pa"], 3)
    if out.startswith("Home") or "home team or" in text or "home or" in text:
        return round(M["ph"], 3)
    return round(M["ph"], 3)

def pick(eid, M, cands):
    fx = FIX[eid]; pv = PREV.get(eid, _PREV_MISSING)
    data = data_score(M, pv)
    scored = []
    _rss_block = (ENR.get(eid) or {}).get("news") or {}
    for c in cands:
        news = news_for(c, pv)
        # RSS news (Slice C): adjust the preview-only News value per
        # the contract (lift 50 -> 70 only on supports_recommendation,
        # cap at 40 on conflicts, zero rows = unchanged). The note
        # rides on the candidate so rationale_text can record it.
        news, _rss_note = rss_adjust_news(news, _rss_block)
        # FIX 5 Dec 2026 (§2(b)): LowVar is estimate-uncertainty from
        # the engine/market lambda disagreement; thin = data score < 40
        # (the same thin definition build_cands uses).
        lv = lowvar(c["lv_pct"], engine_lam=M["lh"] + M["la"],
                    market_lam=M.get("book_lam"), thin=data < 40)
        tot_s, e_s = score(c["value_edge"], c["conf"], data, lv, news)
        cc = dict(c); cc["news"] = news; cc["data"] = data; cc["lv"] = lv
        cc["rss_news_note"] = _rss_note
        cc["score_breakdown"] = {"edge": e_s, "confidence": c["conf"], "data": data,
                                 "lowvar": lv, "news": news, "total": tot_s}
        cc["combined_score"] = tot_s
        scored.append(cc)
    # NE31: no odds floor on the selection pool. The 1.10 filter is
    # removed entirely — a 1.05 pick the data supports is selectable
    # on the same footing as any other.
    sel = list(scored)
    # NE31: the NE28 F5 halves-shippable exclusion is gone with the
    # 65% bar (a halves candidate on a small sample no longer needs
    # a shrunk rate >= 65% to ship; the shrinkage itself stays).
    # best Under-direction candidate (for rule-18 pivot detection)
    unders = [c for c in sel if c["direction"] == "under"]
    # Phase 7 (10 Dec 2026): the combined score is reporting-only —
    # the strongest Under is the max-calibrated-edge one, not the
    # max-combined-score one. Flag OFF: as before.
    best_under = max(unders, key=lambda c: ((c["value_edge"], c["raw_pct"])
                                            if gs.phase7_objective() else
                                            c["combined_score"])) if unders else None
    # FIX 5 Dec 2026 (§2(b)+(e), D-c/C1 + A1): the final decision —
    # max calibrated Edge among raw_prob >= 50% and non-Under, with
    # the story verdict breaking value-near-ties (within 5 pts).
    # in_set is now a LABEL, not eligibility. Tier keeps its old
    # meaning as a provenance marker: 1 = pick in the low-variance
    # set, 5 = pick out of it (or the rule-21 fallback pool).
    # See goat_scoring.decide_pick (the handoff contract lives there).
    # Phase 7 (10 Dec 2026, GOAT_PHASE7_OBJECTIVE=ON): the 50%
    # raw-probability floor is gone — eligible is non-Under and
    # not-OR-"No" only (the Phase 3 edge gate replaces the floor).
    # Flag OFF: the 50.0 term applies exactly as before.
    decision = gs.decide_pick(
        [dict(key=i, edge=c["value_edge"], raw_prob=c["raw_pct"],
              eligible=((gs.phase7_objective() or c["raw_pct"] >= 50.0)
                        and c["direction"] != "under"
                        and not (" Or " in (c.get("market") or "")
                                 and c.get("outcome") == "No")),
              market=c.get("market"), outcome=c.get("outcome"),
              label="%s %s" % (c.get("market"), c.get("outcome")), ref=c)
         for i, c in enumerate(scored)],
        STORY_VERDICTS.get(eid))
    if decision["pick"] is None:
        return None, None, scored, data, 5, decision
    pick_c = decision["pick"]["ref"]
    tier = 1 if pick_c["in_set"] else 5
    # rule 18: if the best Under-direction candidate outscores the pick, pivot.
    pivoted = False; orig_under = None
    # Phase 7 (10 Dec 2026): the trigger compares calibrated edge,
    # not combined score — "the Under outscores the pick by more than
    # 2" is now "its calibrated edge beats the pick's by more than 2
    # points". Flag OFF: the combined-score comparison, as before.
    # No Under candidates means no trigger: best_under is None, so
    # the comparison must not be evaluated (it used to crash here).
    _under_beats = (best_under is not None and
                    ((best_under["value_edge"] > pick_c["value_edge"] + 2)
                     if gs.phase7_objective() else
                     (best_under["combined_score"] > pick_c["combined_score"] + 2)))
    if best_under is not None and _under_beats:
        # pivot: dominant-team AH line clearing raw edge >= +3
        dom = "home" if M["ph"] >= M["pa"] else "away"
        # NE28 (F6): record every dominant-side AH line considered and
        # why it did or did not qualify, so the pivot target is
        # auditable (the old code recorded nothing — pivot_record {}).
        ah_all = [c for c in sel if c["family"] == "asian_handicap"
                  and c["direction"] == dom]
        ah = [c for c in ah_all
              # FIX (review F2, 5 Dec 2026): the AH gate reads the
              # CALIBRATED value edge, not the raw edge — the old
              # raw-edge test let a line qualify on raw value the
              # calibration had already discounted away. Same +3 bar,
              # new basis.
              if gs.value_gate_passes(c["value_edge"]) and c["lv_pct"] >= 60]
        if ah:
            # Phase 7 (10 Dec 2026): reporting-only — the pivot
            # target is the max-calibrated-edge AH line. Flag OFF:
            # as before.
            ah.sort(key=lambda c: ((c["value_edge"], c["raw_pct"])
                                   if gs.phase7_objective() else
                                   c["combined_score"]),
                    reverse=True)
            pick_c = ah[0]; pivoted = True
        else:
            # next strongly-supported market by combined score.
            # NE31: no 1.55 ceiling, no 65% bar on the fallback pool.
            # D4 fix (3 Dec 2026): the fallback sorts by COMBINED SCORE,
            # not lv_pct (raw probability) — the old sort landed every
            # pivot on the highest-probability short line even when
            # another market outscored it.
            # FIX (review F2, 5 Dec 2026): in_set is a label now, not
            # eligibility (§2(e)) — the fallback pool is the
            # pick-eligible pool (raw_prob >= 50% with the Phase 7
            # flag OFF; floor-free with it ON — the same floor
            # decide_pick uses), non-Under, not an OR-market "No".
            alt = [c for c in sel
                   if c["direction"] != "under"
                   and (gs.phase7_objective() or c["raw_pct"] >= 50.0)
                   and not (" Or " in (c.get("market") or "")
                            and c.get("outcome") == "No")]
            # FIX (review G1a, 5 Dec 2026): the fallback landing must
            # clear the D-a slip value floor on its CALIBRATED edge
            # (gs.PIVOT_FALLBACK_VALUE_FLOOR = -5.0). The widened
            # pool admits near-certain 1.01-1.05 "free squares" whose
            # combined score wins on raw probability despite deeply
            # negative value (run 2: 7 pivot landings at 1.01-1.05
            # with edges -5.6 to -14.9). Keep the combined-score sort
            # WITHIN the filtered pool; if nothing clears the floor,
            # do NOT pivot — the decide_pick pick stands, and the
            # blocked attempt is recorded below.
            alt_ok = [c for c in alt
                      if c["value_edge"] >= gs.PIVOT_FALLBACK_VALUE_FLOOR]
            if alt_ok:
                # Phase 7 (10 Dec 2026): reporting-only — the
                # fallback landing is the max-calibrated-edge line.
                # Flag OFF: as before.
                alt_ok.sort(key=lambda c: ((c["value_edge"], c["raw_pct"])
                                           if gs.phase7_objective() else
                                           c["combined_score"]),
                            reverse=True)
                pick_c = alt_ok[0]; pivoted = True
            elif alt:
                # Nothing clears the floor: do NOT pivot. Record the
                # blocked attempt (best blocked candidate by combined
                # score) on the pick via pivot_record; pivoted stays
                # False and the decide_pick pick stands.
                _blocked = max(alt, key=lambda c: ((c["value_edge"], c["raw_pct"])
                                                        if gs.phase7_objective() else
                                                        c["combined_score"]))
                pick_c = dict(pick_c)
                pick_c["pivot_record"] = {
                    "original_under_market":
                        f"{best_under['market']} {best_under['outcome']}",
                    "dominant_team": dom,
                    "ah_considered": [
                        {"label": c["market"] + " " + str(c["specifier"]),
                         "outcome": c["outcome"], "odds": c["odds"],
                         "raw_edge": c["raw_edge"], "lv_pct": c["lv_pct"]}
                        for c in ah_all],
                    "pivot_target": None,
                    "pivot_target_family": None,
                    "pivot_blocked": True,
                    "blocked_reason": "fallback_below_floor",
                    "blocked_candidate": {
                        "label": "%s %s" % (_blocked["market"],
                                            _blocked["outcome"]),
                        "odds": _blocked["odds"],
                        "value_edge": round(_blocked["value_edge"], 1),
                    },
                }
        if pivoted:
            orig_under = f"{best_under['market']} {best_under['outcome']}"
            pick_c = dict(pick_c)
            pick_c["pivot_record"] = {
                "original_under_market": orig_under,
                "dominant_team": dom,
                "ah_considered": [
                    {"label": c["market"] + " " + str(c["specifier"]),
                     "outcome": c["outcome"], "odds": c["odds"],
                     "raw_edge": c["raw_edge"], "lv_pct": c["lv_pct"]}
                    for c in ah_all],
                "pivot_target": "%s %s @%s" % (
                    pick_c["market"], pick_c["outcome"], pick_c["odds"]),
                "pivot_target_family": pick_c["family"],
            }
    # confidence weather adjustment (rule 20: only ever drops confidence)
    if M["bad_weather"] and pick_c is not None:
        pick_c = dict(pick_c)
        pick_c["conf"] = round(max(5.0, pick_c["conf"] - 2), 1)
        # v4: the weather drop lowers the calibrated edge too — recompute
        # it from the adjusted confidence (cal_edge_for), never shift it:
        # for EV picks the edge moves by 2 x book odds, not by 2.
        pick_c["value_edge"] = round(cal_edge_for(pick_c), 1)
        tot_s, e_s = score(pick_c["value_edge"], pick_c["conf"], data, pick_c["lv"], pick_c["news"])
        pick_c["score_breakdown"] = dict(pick_c["score_breakdown"], confidence=pick_c["conf"],
                                         edge=e_s, total=tot_s)
        pick_c["combined_score"] = tot_s
    # FIX (review F2, 5 Dec 2026): the rule-18 pivot above can replace
    # decide_pick's pick, so the story flags must describe the FINAL
    # pick — recomputed here from the final pick's market
    # (goat_scoring.final_story_flags). The tier is recomputed too:
    # it marks the final pick's low-variance-set membership, not the
    # pre-pivot pick's.
    if pivoted:
        tier = 1 if pick_c["in_set"] else 5
        _sa, _sd, _sab = gs.final_story_flags(
            {"market": pick_c["market"], "outcome": pick_c["outcome"],
             "label": "%s %s" % (pick_c["market"], pick_c["outcome"])},
            STORY_VERDICTS.get(eid),
            story_applied_before=bool(decision["story_applied"]),
            pivoted=True)
        decision = dict(decision, story_applied=_sa, story_disagrees=_sd,
                        story_abstains=_sab)
    return pick_c, (orig_under if pivoted else None), scored, data, tier, decision

FAM_MARKETS = {
    "1x2": ["1X2"], "double_chance": ["Double Chance"], "draw_no_bet": ["Draw No Bet"],
    "asian_handicap": ["Handicap"], "handicap_3way": ["Handicap"],
    "totals": ["Over/Under"], "team_totals": ["Home O/U", "Away O/U", "1st Half - Home O/U",
               "1st Half - Away O/U", "2nd Half - Home Team Total",
               "2nd Half - Away Team Total"], "btts": ["GG/NG"],
    "both_halves": ["Both Halves Under X.5", "Both Halves Over X.5", "Both Halves Over 0.5"],
    "halves": ["1st Half - Over/Under", "Home To Win Either Half", "Away To Win Either Half",
               "2nd Half - Double Chance", "1st Half - 1X2", "2nd Half - 1X2",
               "1st Half - Double Chance"],
    "clean_sheet": ["Home Team Clean Sheet", "Away Team Clean Sheet",
                    "Home Team Win To Nil", "Away Team Win To Nil",
                    "Home Or Any Clean Sheet", "Draw Or Any Clean Sheet",
                    "Away Or Any Clean Sheet", "1st Half - Home Clean Sheet",
                    "1st Half - Away Clean Sheet", "2nd Half - Home Clean Sheet",
                    "2nd Half - Away Clean Sheet", "HT Home to Win to Nil Yes/No",
                    "HT Away to Win to Nil Yes/No",
                    "2nd Half Home to Win to Nil Y/N",
                    "2nd Half Away to Win to Nil Y/N"],
    "second_half_goals": ["2nd Half - Total"],
    "excluded_number_of_goals": ["Excluded Goals", "Excluded Number of Goals",
                                 "Excluded Goals - Home", "Excluded Number of Goals - Home",
                                 "Excluded Goals - Away", "Excluded Number of Goals - Away",
                                 "Excluded Goals - 1st Half", "Excluded Number of Goals - First Half"],
    "result_and_totals": ["1X2 & Over/Under", "Home Team Or Over X.5", "Home Team Or Under X.5",
                          "Draw Or Over X.5", "Draw Or Under X.5", "Away Team Or Over X.5",
                          "Away Team Or Under X.5"], "goal_bounds": ["Goal Bounds"],
    "to_qualify": ["To Qualify"],
    "corners": ["Home Team Total Corners", "Away Team Total Corners", "Corners - Over/Under"],
    "asian_totals": ["Asian Total"],
    "anytime_goalscorer": ["Anytime Goalscorer"],
    "shots_on_target": ["Home Team Shots on Target O/U", "Away Team Shots on Target O/U",
                        "Shots on Target Over/Under"],
    "draw_or_btts": ["Draw Or GG/NG"],
}

def build_families(eid, scored, pick_c, halves_quarantined=False, ah_note=None):
    fams = {}
    for k in FAM_KEYS:
        # D-27: while the rollout flag is off, an offered Clean Sheet
        # market is recorded evaluated-not-selected with the flag
        # reason (never priced); un-offered falls through to the
        # generic "Not offered" record below.
        if k == "clean_sheet" and not gs.d27_new_markets_enabled():
            if any(has_market(eid, mn) for mn in FAM_MARKETS["clean_sheet"]):
                fams[k] = {"selected": False,
                           "reason": "Clean Sheet offered but not priced: D-27 rollout flag off (GOAT_D27_NEW_MARKETS unset). Not selected."}
                continue
        # F-226: the ONE cut family is RECORDED evaluated-not-selected
        # (F-228 ruling), never priced or selected in this driver. The
        # cards record mirrors the batch 1-3 text (last-5 rates from the
        # enrichment). Phase 1: asian_totals moved CUT -> WHITELIST, so
        # it no longer has a special case here — the generic path below
        # handles it (selected when picked, else offered/not-offered).
        # The NE13 score loop below records 0.0 for the cut family
        # (no candidates carry it).
        # Phase 1: anytime_goalscorer has no candidate builder anywhere
        # (no player-level data exists — team-level enrichment only),
        # so it is always evaluated-not-selected with the honest reason.
        if k == "anytime_goalscorer":
            fams[k] = {"selected": False,
                       "reason": "No player-level pricing model (team-level enrichment only); offered but evaluated, not selected."}
            continue
        if k == "cards_shots_fouls_offsides":
            enr = ENR.get(eid, {})
            ngr = enr.get("non_goal_rates", {}) if isinstance(enr, dict) else {}
            if ngr.get("home") and ngr.get("away"):
                def _avg(side, key):
                    pm = (ngr.get(side) or {}).get("per_match") or []
                    if not pm:
                        return None
                    return sum(x.get(key) or 0 for x in pm) / len(pm)
                fams[k] = {"selected": False,
                           "reason": (f"Last-5 rates (min sample 5, shrunk to league mean below that; n=2 quarantined): cards H {_avg('home', 'yellow_cards_for')} / A {_avg('away', 'yellow_cards_for')}; shots on target H {_avg('home', 'shots_on_target_for')} / A {_avg('away', 'shots_on_target_for')}; fouls H {_avg('home', 'fouls_for')} / A {_avg('away', 'fouls_for')}; offsides H {_avg('home', 'offsides_for')} / A {_avg('away', 'offsides_for')}. No cards/shots/fouls/offsides line is in the rule-19 low-variance set; evaluated, not selected.")}
            else:
                fams[k] = {"selected": False,
                           "reason": "No last-5 cards/shots/fouls/offsides data (fixture offers no such market); rates Not publicly available - evaluated, not selected."}
            continue
        cs = [c for c in scored if c["family"] == k]
        if pick_c is not None and pick_c["family"] == k:
            pc = pick_c
            fams[k] = {"selected": True, "reason": f"Selected: {pc['market']} {pc['outcome']} @ {pc['odds']} (raw {pc['raw_pct']}%, edge {pc['raw_edge']:+.1f}, score {pc['combined_score']})"}
        elif not cs:
            # Phase 1: when the rollout flag is off, the new families
            # have no candidates by design — say so, instead of blaming
            # the packet.
            if k in ("shots_on_target", "draw_or_btts", "asian_totals") and not gs.phase1_new_families_enabled():
                fams[k] = {"selected": False, "reason": "Not priced: Phase 1 rollout flag off (GOAT_PHASE1_NEW_FAMILIES kill switch)"}
            else:
                offered = any(has_market(eid, mn) for mn in FAM_MARKETS[k])
                if offered:
                    fams[k] = {"selected": False, "reason": "Offered but not priceable from the packet (sample quarantined / rates unavailable)"}
                else:
                    fams[k] = {"selected": False, "reason": "Not offered on the live book"}
        else:
            # FIX 5 Dec 2026 (§10 open item, RTG/WEH representative
            # line — CONFIRMED in this driver): the family was judged
            # on its max-RAW line over ALL candidates, including
            # Under-direction lines — so an Under combo ("Away & Under
            # 7.5") or a WEH "No" could stand as the family's
            # representative and rule 17 then banned the whole family,
            # even though an Over/Yes line existed (a21 on 2 Dec: RTG
            # recorded 0.0 with exactly that reason). The family is now
            # judged on its best NON-Under line — the OR line ("Home or
            # Over 2.5") / "Win Either Half Yes". Under lines are still
            # priced and recorded, never selected.
            non_under = [c for c in cs if c["direction"] != "under"]
            if not non_under:
                fams[k] = {"selected": False, "reason": "All priced lines are Under-direction — banned by rule 17"}
            else:
                best = max(non_under, key=lambda c: c["raw_pct"])
                if not best["in_set"]:
                    fams[k] = {"selected": False, "reason": f"Not in low-variance set (best non-Under {best['market']} {best['outcome']} raw {best['raw_pct']}%)"}
                else:
                    fams[k] = {"selected": False, "reason": f"Outscored by the pick (best non-Under {best['market']} {best['outcome']} raw {best['raw_pct']}%, score {best['combined_score']})"}
    # NE13 (fix 9): every evaluated family records its numeric
    # combined_score — the same score() this driver already computed for
    # each candidate (calibrated edge, v4). FIX 5 Dec 2026 (§2(b)+(e),
    # D-c/C1 + A1): the family's representative line is now its
    # MAX-EDGE pick-eligible line (raw_prob >= 50%, non-Under, not an
    # OR-market "No"), and combined_score is THAT line's combined
    # score. in_set is a label now, not eligibility. The selected
    # family records the pick's own score (== the verdict's
    # combined_score, weather adjustment included). A family with no
    # eligible line records 0.0 (numeric, never top). No score is
    # recomputed here — values are copied from the candidates'
    # combined_score, which pick() set via score().
    # Phase 7 (10 Dec 2026): the 50% floor is gone with
    # GOAT_PHASE7_OBJECTIVE=ON — the rep pool is the floor-free
    # eligible set. Flag OFF: as before.
    def _pick_pool(k):
        return [c for c in scored if c["family"] == k
                and (gs.phase7_objective() or c["raw_pct"] >= 50.0)
                and c["direction"] != "under"
                and not (" Or " in (c.get("market") or "")
                         and c.get("outcome") == "No")]
    for k, d in fams.items():
        if pick_c is not None and pick_c["family"] == k:
            d["combined_score"] = round(pick_c["combined_score"], 2)
        else:
            cs = _pick_pool(k)
            # FIX 5 Dec 2026: tie-break by combined score (see
            # analyse_batch4 — two lines can tie on calibrated edge).
            # Phase 7 (10 Dec 2026): the combined score is
            # reporting-only, so with GOAT_PHASE7_OBJECTIVE=ON the
            # tie-break is raw probability (raw_pct) instead — still
            # order-independent, never the combined score.
            d["combined_score"] = (round(max(cs, key=lambda c: (c["value_edge"],
                                                              (c["raw_pct"]
                                                               if gs.phase7_objective() else
                                                               c["combined_score"])))["combined_score"], 2)
                                   if cs else 0.0)
        # NE25: the family's best line — the max-EDGE eligible line,
        # the line whose combined score the family records (for the
        # selected family, the pick itself). The reason text above
        # names the max-RAW non-Under line instead, which is a
        # different line — never parse it for sourcing.
        elig = _pick_pool(k)
        d["best_line"] = (best_line_dict(
            eid, max(elig, key=lambda c: (c["value_edge"],
                                          (c["raw_pct"]
                                           if gs.phase7_objective() else
                                           c["combined_score"]))))
            if elig else None)
    # D25/A-fix + D5 (3 Dec 2026): record what was NOT priceable, never
    # silently skip it — halves rates quarantined to the season split
    # (n<3), and Or-GG / Or-Clean-Sheet markets with no joint model.
    if halves_quarantined and "halves" in fams:
        fams["halves"]["reason"] += (" Halves quarantined — n<3, rates are "
                                     "the 45/55 season split, no halves signal.")
    # F-225: the AH basis is recorded on the family so the audit trail
    # shows whether AH was priced off the blended re-solve or skipped
    # for an un-invertible blend.
    if ah_note and "asian_handicap" in fams:
        fams["asian_handicap"]["reason"] += " " + ah_note
    or_unpriced = [nm for nm in ("Home Team Or GG/NG", "Draw Or GG/NG", "Away Team Or GG/NG")
                   if has_market(eid, nm)]
    if or_unpriced and "result_and_totals" in fams:
        fams["result_and_totals"]["reason"] += (" Or-GG markets offered but "
                                                "not priced (no joint model for "
                                                "BTTS OR combos) — evaluated, not selected.")
    return fams

def level_of(league, home="", away=""):
    # F-227: team-name-aware. "Premier League Cup" carries no U21 marker
    # in the league name, so a U21 team name must count as well.
    L = (league or "").lower()
    text = " ".join([league or "", home or "", away or ""]).lower()
    if re.search(r"\bu21\b", text): return "U21"
    if re.search(r"\bu23\b", text): return "U23"
    if "women" in L or "wom" in L: return "Women's"
    return "Senior"

def rationale_text(eid, M, pick_c, pivoted, orig_under, tier):
    fx = FIX[eid]; pv = PREV.get(eid, _PREV_MISSING)
    ms = M["ms"]
    ms_txt = ""
    if ms and ms.get("msport_1x2"):
        m1 = ms["msport_1x2"]
        ms_txt = f" MSport comparison 1X2 {m1.get('Home')}/{m1.get('Draw')}/{m1.get('Away')} (retrieved {ms.get('retrieved_at','')})."
    fd_txt = ""
    if M["covered"]:
        # A covered division can still carry a missing Over 2.5 base
        # rate (None, seen 30 Dec 2026). Name the gap in the rationale
        # instead of crashing the whole batch or inventing a rate.
        _over25 = (M['fd'].get('base_rates') or {}).get('over_2_5_pct')
        _over25_txt = ("%.0f%%" % (_over25 * 100)
                       if isinstance(_over25, (int, float))
                       else "Not publicly available")
        fd_txt = f" Football-data.co.uk {M['fd'].get('division_label','')} (through {M['fd'].get('data_through','')}): league avg {M['lg_total']:.2f} goals/game, Over 2.5 {_over25_txt}."
    else:
        fd_txt = " football-data.co.uk: not covered for this fixture."
    w_txt = ""
    if M["precip"] is not None:
        w_txt = f" Weather ({M.get('weather_source') or 'source not recorded'}, retrieved {M.get('weather_retrieved') or 'not recorded'}): {M['precip']}mm rain, {M['wind']}km/h wind at kickoff; zero weight (1 Dec ruling)."
        if M["bad_weather"]: w_txt += " Heavy rain/wind drops confidence only (rule 20)."
    elo_txt = ""
    if M["elo_h"] is not None and M["elo_a"] is not None:
        elo_txt = f" BeyondElo (retrieved {M.get('elo_retrieved') or 'not recorded'}): {M['elo_h']} vs {M['elo_a']}."
    core = (f"Model λ {M['lh']:.2f}–{M['la']:.2f} from season attack/defence vs league mean (gismo "
            f"stats_season_uniqueteamstats), blended with the "
            f"margin-removed Bookie book λ and a 50/50 Poisson/book 1X2 "
            f"({pct(M['ph'])}/{pct(M['pd'])}/{pct(M['pa'])}). "
            f"Pick {pick_c['market']} {pick_c['outcome']} @ {pick_c['odds']}: raw probability "
            f"{pick_c['raw_pct']}% (confidence {pick_c['conf']}% after the band-gap calibration), "
            f"raw edge {pick_c['raw_edge']:+.1f} pts, combined score {pick_c['combined_score']} (tier {tier}).")
    if pivoted:
        if pick_c["family"] == "asian_handicap":
            core += (f" PIVOT (rule 18): the best market was {orig_under}, banned by rule 17, so the pick "
                     f"pivots to the dominant team's AH line.")
        else:
            core += (f" PIVOT (rule 18): the best market was {orig_under}, banned by rule 17, so the pick "
                     f"pivots to the next strongly-supported low-variance market by combined score.")
    core += (f" Previews ({pv['n']} found, 5 Dec 2026): {pv['note']}.{fd_txt}{elo_txt}{w_txt}{ms_txt}")
    if M.get("ah_note"):
        core += " " + M["ah_note"]
    _rss_note = pick_c.get("rss_news_note")
    if _rss_note:
        core += " RSS news: %s." % _rss_note
    return core

# ------------------------------------------------------------- main
# Story at merge time (Option A, 8 Dec 2026): persist the full scored
# candidate list per fixture so the merge can run decide_pick's near-tie
# rule over it. The merge CANNOT reconstruct candidates from
# evaluated_families best_lines (measured on the 8 Dec board: the
# best_line pool misses 12/23 story candidates on the batch-6 oracle).
# This is data plumbing, NOT a story-logic change: this driver still
# loads story_verdicts.json only at its own batch time (when the file
# does not exist yet) and the merge-time application is the single point.
def _snapshot_candidates(model, cands):
    """JSON round-trip snapshot: deep-copies + proves serialisability.
    Returns the payload dict, or None (fail-open: the fixture is
    skipped at merge time, counted — never fails the batch)."""
    try:
        return json.loads(json.dumps({"model": model, "cands": cands}))
    except (TypeError, ValueError):
        return None


def _write_candidates(batch_no, all_cands):
    """Guarded atomic write of batch_N_candidates.json — a dump
    failure must never fail the batch (the verdicts are already
    written by then)."""
    try:
        path = os.path.join(BASE, "analysis_results",
                            "batch_%d_candidates.json" % batch_no)
        tmp = path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(all_cands, f, indent=1)
        os.replace(tmp, path)
        print("candidates: %d fixtures -> %s" % (len(all_cands), path))
    except Exception as e:  # noqa: BLE001
        print("WARNING: candidates dump failed (%s) — batch verdicts unaffected" % e)



def validate_batch_counts(ids, verdicts):
    """Count/order self-validation against the actual batch id list.

    The expected count is len(ids) from the batch input, never a
    hardcoded batch size: batch sizes vary by day (14 Dec 2026 batch 5
    had 18 ids, all SELECTION, and a hardcoded 30 printed a false
    "count 18 != 30" error plus 12 phantom NO_BET). SELECTION/NO_BET
    counts come from the actual verdicts, never by subtraction from an
    assumed total, so no verdict is invented. Returns
    (errs, n_selection, n_no_bet); count errors name expected vs
    actual and the missing/extra ids.
    """
    errs = []
    expected_ids = list(ids)
    actual_ids = [v["eventId"] for v in verdicts]
    if len(actual_ids) != len(expected_ids):
        missing = [eid for eid in expected_ids if eid not in actual_ids]
        extra = [eid for eid in actual_ids if eid not in expected_ids]
        errs.append(
            "count %d != expected %d (missing ids: %s; extra ids: %s)"
            % (len(actual_ids), len(expected_ids), missing, extra))
    seen = set()
    for eid in actual_ids:
        if eid in seen:
            errs.append("duplicate verdict id: %s" % eid)
        seen.add(eid)
    for i, eid in enumerate(actual_ids):
        if i < len(expected_ids) and eid != expected_ids[i]:
            errs.append("order mismatch at %d: %s (expected %s)"
                        % (i, eid, expected_ids[i]))
    n_sel = sum(1 for v in verdicts if v["verdict"] == "SELECTION")
    n_no_bet = sum(1 for v in verdicts if v["verdict"] == "NO_BET")
    return errs, n_sel, n_no_bet


def main():
    verdicts = []
    diag = []
    ALL_CANDS = {}
    for eid in IDS:
        fx = FIX[eid]
        M = build_model(eid)
        cands = build_cands(eid, M)
        pick_c, orig_under, scored, data, tier, decision = pick(eid, M, cands)
        # Story at merge time (Option A): snapshot the full scored list
        # now (pick() has attached breakdown+combined to every scored
        # candidate) so the merge has every candidate with its
        # calibrated edge. Captured before the NO_BET branch so a
        # data-void fixture still records its (empty) candidate list.
        _snap = _snapshot_candidates(
            {"ph": M["ph"], "pd": M["pd"], "pa": M["pa"], "lh": M["lh"], "la": M["la"]}, scored)
        if _snap is not None:
            ALL_CANDS[eid] = _snap
        else:
            print("WARNING: candidates snapshot failed for %s — merge-time story skipped" % eid)
        pivoted = orig_under is not None
        pv = PREV.get(eid, _PREV_MISSING)
        thin = data < 40
        if pick_c is None:
            # data-void no-bet (rule 21: only for the five codes).
            # Phase 3 flag ON: decide_pick returned None because the
            # gate emptied the pool — the reason is the gate, not
            # missing data. decision carries no_bet_reason_code.
            _nb_code = decision.get("no_bet_reason_code") or "data_void"
            _nb_rat = ((decision.get("reason") + " ")
                       if _nb_code == "no_positive_edge" else
                       "No market could be priced from the live inventory for this fixture. ")
            verdicts.append(dict(
                eventId=eid, home=fx["home"], away=fx["away"], league=fx["league"],
                kickoff_wat=fx["kickoff_wat"], level=level_of(fx["league"], fx["home"], fx["away"]),
                verdict="NO_BET", no_bet_reason_code=_nb_code,
                market=None, market_id=None, specifier="", outcome=None, odds=None,
                confidence=None, implied_prob=None, raw_prob=None, value_edge=None,
                raw_edge=None, edge_basis=None,
                rationale=f"{_nb_rat}"
                          f"Model λ {M['lh']:.2f}–{M['la']:.2f}; Bookie event-odds retrieved 2026-12-02. "
                          f"Previews ({pv['n']} found, 5 Dec 2026): {pv['note']}.",
                bookAs=None, flag_for_oddsportal=False,
                evaluated_families={k: {"selected": False, "reason": "Not offered on the live book",
                                         # NE13 (fix 9): no line priced, so the
                                         # family scores 0.0 (numeric, never top).
                                         "combined_score": 0.0} for k in FAM_KEYS},
                score_breakdown={"edge": 0, "confidence": 0, "data": data, "lowvar": 0, "news": 0, "total": 0},
                combined_score=0, p_win=round(M["ph"], 3), p_draw=round(M["pd"], 3),
                pivoted=False, thin_data=thin, previews_found=pv["n"],
                market_family=None, original_under_market=None))
            diag.append((eid, "NO_BET %s" % _nb_code, None, None))
            continue
        sb = pick_c["score_breakdown"]
        if thin:
            # discounted confidence already applied via data score; flag only
            pass
        v = dict(
            eventId=eid, home=fx["home"], away=fx["away"], league=fx["league"],
            kickoff_wat=fx["kickoff_wat"], level=level_of(fx["league"], fx["home"], fx["away"]),
            verdict="SELECTION", market=pick_c["market"], market_id=live_market_id(eid, pick_c["market"], pick_c["outcome"]),
            specifier=pick_c["specifier"], outcome=pick_c["outcome"], odds=pick_c["odds"],
            confidence=pick_c["conf"], implied_prob=pick_c["imp_pct"], raw_prob=pick_c["raw_pct"],
            value_edge=pick_c["value_edge"], raw_edge=pick_c["raw_edge"],
            edge_basis=pick_c["edge_basis"],
            rationale=rationale_text(eid, M, pick_c, pivoted, orig_under, tier),
            bookAs={"market_name": pick_c["market"], "specifier": pick_c["specifier"],
                    "selection_desc": pick_c["outcome"],
                    "market_id": live_market_id(eid, pick_c["market"], pick_c["outcome"])},
            flag_for_oddsportal=bool(abs(pick_c["value_edge"]) > 10),
            evaluated_families=build_families(eid, scored, pick_c, M.get("halves_quarantined", False),
                                              ah_note=M.get("ah_note")),
            score_breakdown=sb, combined_score=pick_c["combined_score"],
            p_win=p_win_for_pick(pick_c, M), p_draw=round(M["pd"], 3),
            pivoted=pivoted, thin_data=thin, previews_found=pv["n"],
            market_family=pick_c["family"],
            original_under_market=orig_under if pivoted else None,
            pivot_record=pick_c.get("pivot_record"),
            # FIX 5 Dec 2026 (§2(e) + A1): in_set is a label, and the
            # story handoff is recorded per fixture so the staging
            # proof can measure how often the story changes the pick.
            in_low_variance_set=bool(pick_c["in_set"]),
            pre_story_pick=(dict(label="%s %s" % (decision["pre_story_pick"]["ref"]["market"],
                                                 decision["pre_story_pick"]["ref"]["outcome"]),
                                 market=decision["pre_story_pick"]["ref"]["market"],
                                 outcome=decision["pre_story_pick"]["ref"]["outcome"],
                                 odds=decision["pre_story_pick"]["ref"]["odds"],
                                 value_edge=decision["pre_story_pick"]["ref"]["value_edge"])
                            if decision.get("pre_story_pick") is not None else None),
            story_applied=bool(decision["story_applied"]),
            story_disagrees=bool(decision["story_disagrees"]),
            # FIX (fix round 3, F3): corners abstention — the story has
            # no view on corners, so a corners pick vs a non-corners
            # story market is recorded as abstaining, not disagreeing.
            story_abstains=bool(decision["story_abstains"]),
            # FIX (review F13, 5 Dec 2026): record whether the story
            # market was even an eligible candidate, so "not a
            # candidate" can be told apart from "a candidate but too
            # far behind on value".
            story_candidate_found=bool(decision["story_candidate_found"]),
            decision_reason=decision["reason"])
        if "p_win_h1" in pick_c:
            v["p_win_h1"] = pick_c["p_win_h1"]; v["p_win_h2"] = pick_c["p_win_h2"]
            v["p_win_match"] = pick_c["p_win_match"]
        if pick_c["family"] == "both_halves" and pick_c.get("bh_rate") is not None:
            # D-18: the measured rate rides on the verdict so the board can
            # print it with its sample size (build_report.py).
            v["both_halves_rate"] = pick_c["bh_rate"]
            v["both_halves_n_home"] = pick_c["bh_n_home"]
            v["both_halves_n_away"] = pick_c["bh_n_away"]
            v["both_halves_source"] = pick_c["bh_source"]
        # D-18: when the market is offered but no half-time rate exists,
        # the family record says so plainly (the generic text only says
        # "rates unavailable").
        if M.get("bh_measured") is None and has_market(eid, "Both Halves Under X.5"):
            v["evaluated_families"]["both_halves"]["reason"] = (
                "Both Halves Under 1.5 unavailable — no half-time rate "
                "(Not publicly available). Offered but not priceable from the packet.")
        if pick_c["family"] == "asian_handicap" and pick_c.get("ev_p_push") is not None:
            # D2/AH audit: the verifier recomputes the AH EV edge from
            # raw + odds + p_push, so the push probability rides on the
            # verdict (the candidate already carries it as ev_p_push).
            v["p_push"] = round(pick_c["ev_p_push"], 3)
        verdicts.append(v)
        diag.append((eid, pick_c["market"] + " " + pick_c["outcome"], pick_c["odds"],
                     pick_c["combined_score"], pick_c["raw_pct"], pick_c["conf"], pivoted, thin, tier, M["lh"], M["la"],
                     "hn=" + str(M["halves_n"]), "ch=" + str(round(M["ch"], 2)) if M["ch"] is not None else "ch=None",
                     "ca=" + str(round(M["ca"], 2)) if M["ca"] is not None else "ca=None"))
    # ---------------- self-validation
    errs, n_sel, n_no_bet = validate_batch_counts(IDS, verdicts)
    for v in verdicts:
        if v["verdict"] == "SELECTION":
            mid = live_market_id(v["eventId"], v["market"], v["outcome"])
            if v["bookAs"]["market_id"] != mid: errs.append(f"{v['eventId']}: market_id bind fail")
            oc = get_markets(v["eventId"], v["market"])
            if oc.get(v["outcome"]) != v["odds"]: errs.append(f"{v['eventId']}: odds mismatch {oc.get(v['outcome'])} vs {v['odds']}")
            if v["specifier"] is None: errs.append(f"{v['eventId']}: specifier null")
            if list(v["evaluated_families"].keys()) != FAM_KEYS: errs.append(f"{v['eventId']}: family keys")
            if v["market_family"] not in FAM_KEYS: errs.append(f"{v['eventId']}: market_family bad")
            # NE31: the self-check "non-pivot raw < 65" is gone with the
            # 65% bar (a sub-65% selection is no longer an error).
            if v["outcome"] and v["outcome"].startswith("Under"): errs.append(f"{v['eventId']}: UNDER SELECTED {v['outcome']}")
            if v["market"] == "Draw No Bet" or v["market"] == "Double Chance":
                if "p_win" not in v or "p_draw" not in v: errs.append(f"{v['eventId']}: DNB/DC missing p_win/p_draw")
            if "Win Either Half" in v["market"]:
                if not all(k in v for k in ("p_win_h1", "p_win_h2", "p_win_match")):
                    errs.append(f"{v['eventId']}: WEH missing half fields")
        else:
            if v["market_family"] is not None: errs.append(f"{v['eventId']}: NO_BET market_family not null")
    print("=== DIAGNOSTIC ===")
    for d in diag: print(d)
    print("=== VALIDATION ===")
    if errs:
        for e in errs: print("ERR:", e)
    else:
        print("ALL CHECKS PASSED")
    print(f"SELECTION {n_sel} / NO_BET {n_no_bet}")
    print("pivoted:", [v["eventId"] for v in verdicts if v.get("pivoted")])
    top3 = sorted([v for v in verdicts if v["verdict"] == "SELECTION"],
                  key=lambda v: v["combined_score"], reverse=True)[:3]
    print("top3:", [(v["home"] + " v " + v["away"], v["market"], v["outcome"], v["combined_score"]) for v in top3])
    out = {"batch": 5, "verdicts": verdicts}
    os.makedirs(os.path.join(BASE, "analysis_results"), exist_ok=True)
    tmp = os.path.join(BASE, "analysis_results", "batch_5.json.tmp")
    fin = os.path.join(BASE, "analysis_results", "batch_5.json")
    with open(tmp, "w") as f: json.dump(out, f, indent=2)
    os.replace(tmp, fin)
    print("WROTE", fin)
    _write_candidates(5, ALL_CANDS)

if __name__ == "__main__":
    main()
