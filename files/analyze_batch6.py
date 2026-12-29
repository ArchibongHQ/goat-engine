#!/usr/bin/env python3
"""Batch 6 analysis engine — GOAT AI 5 Dec 2026.
Reads analysis_results/batch_6_packets.json, prices every canonical family,
picks the best low-variance selection per fixture (rule 18 pivot when the
best market is Under-direction), writes analysis_results/batch_6.json.
"""
import json, math, re, os, sys
# NE13: staged goat_scoring.py lives next to this driver; prefer it, fall
# back to the live pipeline dir (NE1 lands goat_scoring.py there).
sys.path.insert(0, "/home/hatch/workspace/goals/daily-oracle-report-pipeline/files")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import corners_pricing as _cp  # Batch C F-313 (flag-gated)
import goat_scoring as gs  # v4 (NE1): the single home for gate/score math
import goat_pricing as gp  # D25/A-fix (3 Dec 2026): halves_rate_shrunk is the
# single home for halves-rate shrinkage — the builders must call it, never
# re-implement the split (the old 0.44 constant for matches<5 used no signal).
import draw_rule as _dr  # F9: published draw rule (flagged OFF by default)
import independent_lambda as _il  # F6: independent lambda (flagged OFF by default)
from math import exp, factorial

# NE13: GOAT_RUN_DIR repoints the run folder (scratch re-runs / future
# runs); default is the 2 Dec run this driver was built for.
BASE = os.environ.get("GOAT_RUN_DIR", '/home/hatch/workspace/daily-runs/2026-12-02')
# Hard gate first, Peter 29 Dec 2026: no analysis without AI
# Mode enrichment for all acquired fixtures. Missing or
# pending enrichment fails closed before batch data loads.
from aimode_enrichment_owner import require_hard_gate
try:
    require_hard_gate(BASE, "analysis")
except ValueError as _gate_error:
    print("WITHHELD: %s" % _gate_error)
    sys.exit(2)
P = json.load(open(f'{BASE}/analysis_results/batch_6_packets.json'))
B6 = json.load(open(f'{BASE}/analysis_batches/batch_6.json'))
ORDER = B6['eventIds']
NAMES = {f['eventId']: f for f in B6['fixtures']}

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

# RSS-NEWS (Slice C): enrichment packet for the `news` block (Slice B
# join). Guarded load — a missing/unparseable file degrades every
# fixture to its preview-only News value; the run never blocks on RSS.
try:
    ENR = json.load(open(os.path.join(BASE, "enrichment_v2.json")))
except Exception:
    ENR = {}

def pois(l, k):
    if l <= 0: return 1.0 if k == 0 else 0.0
    return exp(-l) * l**k / factorial(k)

def p_over(l, line):
    """(P(total>line), P(total==line)) — line may be whole (push) or x.5."""
    if abs(line - round(line)) < 1e-9:
        n = int(round(line))
        win = 1 - sum(pois(l, k) for k in range(n+1))
        push = pois(l, n)
        return win, push
    n = int(math.floor(line))
    return 1 - sum(pois(l, k) for k in range(n+1)), 0.0

def grid(lh, la, N=9):
    return [[pois(lh, h)*pois(la, a) for a in range(N)] for h in range(N)]

def p_1x2(lh, la):
    g = grid(lh, la)
    ph = sum(g[h][a] for h in range(9) for a in range(9) if h > a)
    pd = sum(g[h][a] for h in range(9) for a in range(9) if h == a)
    pa = sum(g[h][a] for h in range(9) for a in range(9) if h < a)
    return ph, pd, pa

def margin_dist(lh, la):
    """P(margin=m) for m=-8..8."""
    g = grid(lh, la)
    d = {}
    for h in range(9):
        for a in range(9):
            d[h-a] = d.get(h-a, 0) + g[h][a]
    return d

def band_gap(imp):
    # v4 (NE1): imp arrives as a FRACTION here (unlike the other
    # batches, which pass percent); the SS15 map lives in goat_scoring.
    return gs.band_gap(imp * 100)

def lowvar(raw_pct, engine_lam=None, market_lam=None, thin=False):
    # FIX 5 Dec 2026 (§2(b), D-c/C1): LowVar is estimate-uncertainty
    # from the engine/market lambda disagreement (story lambda not yet
    # threaded — see goat_scoring.lowvar_component); raw_pct is only
    # the legacy fallback when no lambda is available.
    return gs.lowvar_component(raw_pct, engine_lam=engine_lam,
                               market_lam=market_lam, thin=thin)

def score(edge_pts, conf, data, raw_pct, news, engine_lam=None,
          market_lam=None, thin=False):
    """v4 (NE1): edge_pts is the CALIBRATED edge — score_cand passes
    gs.calibrated_edge() / gs.calibrated_ev_edge(), never the raw edge
    (adjudication defect 4). Clip/scale and weights are
    goat_scoring.combined_score's single definition."""
    total, bd = gs.combined_score(edge_pts, conf, data,
                                  lowvar(raw_pct, engine_lam, market_lam, thin), news)
    return {'edge': bd['edge'], 'confidence': bd['confidence'], 'data': data,
            'lowvar': bd['lowvar'], 'news': news, 'total': round(total, 1)}, total

# ---------------- preview cross-check (rule 16) ----------------
# previews_found, news score, preview xG (home, away) or None, short note
PV = {
 'sr:match:75949182': (6, 70, (0.99, 0.94), '6 previews; near-even winner — eSureBet/DeepPitch/Betora lean Naft, DailySports/TheyScored lean Newroz; all agree low goals (Under 2.5, ~1.9 expected); xG 0.99-0.94 (eSureBet); weather 13C partly cloudy, 3.8mm rain (Stadiro); Newroz unbeaten in 12; no further previews exist'),
 'sr:match:76462942': (7, 0, (1.03, 1.4), '7 previews; winner unresolved — Clevertips leans Sliema, Pitchside Lab leans Floriana, BettingTips.today/Soccereco call draw 2-2; all agree goals (BTTS/Over 1.5); expected goals 1.03-1.40 (Pitchside Lab); Floriana won 4 of last 5 meetings; no further previews exist'),
 'sr:match:75953976': (6, 100, (2.15, 0.68), '6 previews; all favour Al Arabi win (Pitchside Lab 70%) — TheFootballPredictions, AITipster, BettingTips.today, AccuratePredict, Pitchside Lab, PredictStats; xG 2.15-0.68 (Pitchside Lab); Al Arabi 6th 12 pts, Al Sahel 12th 5 pts; H2H last 10: Al Arabi 8 wins; Al Sahel winless away (AITipster); goals split — AccuratePredict Under 2.5 vs BettingTips.today Over 2.5; no further previews exist'),
 'sr:match:72334464': (7, 100, (1.36, 1.15), '7 previews; Sports Mole/VARStats/Accurena/OddVora/Moneyball favour Akhmat narrowly; TipsBible tips Under 3.5; Soccereco tips draw + Over 2.5; xG 1.36-1.15 (Accurena); both on 17 pts; Akhmat missing 5, Lokomotiv missing 4 (VARStats); 4 of last 5 H2H draws; no further previews exist'),
 'sr:match:75049148': (10, 70, (0.8, 0.9), '10 previews; no winner consensus — Oddsmith/Football-News Africa/Alin draw-lean, MatchPal/Golsinyali ASO lean, Forepitch near-even 33/32/35; strong agreement on low goals/Under 2.5; xG 0.8-0.9 (Oddsmith); ASO 15th 8 pts, Akbou 4th 18 pts; Akbou 3 clean sheets in a row; Over 2.5 in 1 of last 10 combined; no further previews exist'),
 'sr:match:67015510': (6, 100, (1.48, 2.18), "6 previews; all Rosenborg win + Over 2.5/BTTS (SportyTrader, Forepitch, TuringStats, Accurena, TipIQ, Football Fallout); xG 1.48-2.18 (Accurena); Rosenborg unbeaten in 10 (8 wins); Vaalerenga lost 7-2 to Viking last game; Rosenborg's Jonas Svensson suspended; no further previews exist"),
 'sr:match:71913160': (7, 100, (1.09, 2.1), '7 previews; all Hajduk win + Over 2.5/BTTS (Futbol24, xg.football, Soccereco, Accurena, Oddsmith, FootballManager, OddVora); xG 1.09-2.10 (Accurena); Hajduk top 35 pts, Slaven 7th 19 pts; H2H last 5: 3 Hajduk wins, 2 draws; no further previews exist'),
 'sr:match:71945450': (9, 100, None, '9 previews; consensus Inter win + goals (Over 2.5/3.5, BTTS Yes) — LiveScore, Sportskeeda, Sports Mole x2, SportyTrader, ScoreBat, Futbol24, ToffeeWeb, beIN Sports; Frosinone 6 home wins in 7; Inter 10/13 wins, won last 6 H2H incl 5-0; Inter absences per ToffeeWeb: Bastoni, Calhanoglu, Martinez (Sports Mole lineup lists Lautaro Martinez starting); no further previews exist'),
 'sr:match:72042368': (5, 100, (1.87, 1.6), '5 previews; all Zilina win + BTTS/Over 2.5 (OddsBrio, Accurena, KickoffHour, Oracle7, OddVora); xG 1.87-1.60 (Accurena); Zilina 3rd 34 pts (WWWWW), Trnava 4th 31 pts; Zilina won reverse 3-1 in Aug 2026; Zilina score 2.50/game at home; no further previews exist'),
 'sr:match:72176660': (7, 40, (1.38, 1.68), '7 previews; Accurena/OddVora/SteadyPredict/TheFootballPredictions/BettingTips.today favour Yverdon; AccuratePredict dissents (Aarau 46% vs Yverdon 30%, page internally inconsistent); Oddsmith near-even 36/38; all agree BTTS; xG 1.38-1.68 (Accurena); Aarau 7th 18 pts, Yverdon 3rd 26 pts; no further previews exist'),
 'sr:match:72176666': (7, 40, (1.82, 1.21), '7 previews; Accurena/OddVora/SteadyPredict/TheFootballPredictions/BettingTips.today favour SLO home win; Oddsmith near-even (44/29, tip corners); Tipsfame dissents with away win 2; xG 1.82-1.21 (Accurena); SLO 1st 37 pts (unbeaten, W-W-W-W-D), Winterthur 2nd 28 pts; no further previews exist'),
 'sr:match:72506868': (5, 100, (2.0, 0.8), '5 previews; all favour Espanyol B — Oddsmith model 63% (tip 1X, correct score 2-0), AITipster edge, TVEvents 57.8%; InBet tips Under 2.5; TheyScored forecasts 0-0; xG 2.0-0.8 (Oddsmith); Espanyol B 2nd, Tudelano 15th; Espanyol B home form W-W-W-D-D; no further previews exist'),
 'sr:match:72533392': (3, 100, None, '3 previews; all favour Roeselare — MyGoal90 preview (odds 1.44), StatArea (70% home), Scores24 stats; Roeselare 7 wins, 2 draws, 1 loss, 21 scored, 4 conceded in last 10; Cercle Brugge II winless in 5 (0-3-2); H2H last 2: 1 Roeselare win, 1 draw; no further previews exist'),
 'sr:match:72594724': (8, 100, (1.8, 1.4), '8 previews; all lean De Treffers home win — AIBettingTips (BTTS tip, home 49%), Football-Charts model 57%, ScoreBat AI 46%, SportPremi Over 1.5, Scoremates, Stadiro; xG 1.8-1.4 (AIBettingTips); De Treffers winless in 5 but won 4 of last 6 H2H; IJsselmeervogels 2nd 31 pts vs De Treffers 7th 23 pts; no further previews exist'),
 'sr:match:72596284': (5, 100, None, '5 previews; all favour Excelsior Maassluis win — ScoreBat AI 45%, StatArea (away 70%), Today-Predictions odds 1.33, Stadiro preview, Tipster24; UNA 16th 11 pts, lost last 4; Excelsior 3rd 32 pts (10-2-3); no further previews exist'),
 'sr:match:72596286': (6, 40, (2.31, 1.56), '6 previews; AccuratePredict (Dongen 46%, BTTS call; page boilerplate internally inconsistent) and Pitchside Lab (Dongen 55%, score 2-1) favour Dongen; ScoreBat AI dissents (VVSB 39%); MyGoal90 H2H favours VVSB (won last 2, 7.5 goals avg); xG 2.31-1.56 (Pitchside Lab); Dongen 9th 22 pts, VVSB 14th 14 pts; no further previews exist'),
 'sr:match:72796146': (8, 100, (2.0, 1.01), '8 previews; all Sparta win + goals (Over 1.5/2.5, BTTS) — Futbol24, Sports Mole, xg.football, DailySports, Accurena, Oracle7, Pitchside Lab, Oddsmith; xG 2.0-1.01 (xg.football); Sparta 4th 27 pts, Boleslav 3rd 31 pts; Boleslav won reverse 2-0 in Aug 2026; no further previews exist'),
 'sr:match:72884916': (2, 70, None, '2 previews; stat pages only (StatArea, Tipster24) — no editorial preview found; StatArea leans Real Madrid (73% in 15-match view); Real Madrid 1st 31 pts (10-1-0, 36:2 GD), Atletico 2nd 25 pts (8-2-1); H2H: 2 meetings, 1 win each; no further previews exist'),
 'sr:match:73080458': (5, 100, None, '5 previews; all lean St-Pryve home — AccuratePredict 46% (BTTS call; page boilerplate internally inconsistent), MyGoal90 (home unbeaten in 5, H2H 1 win + 1 draw), StatArea, Tips.GG, Tipster24; St-Pryve 1 win, 4 draws in last 5; Biesheim 2 wins, 3 defeats in last 5; no further previews exist'),
 'sr:match:73080470': (5, 100, None, '5 previews; all lean Racing CFF home win — TheyScored 2-1, AccuratePredict 46% (BTTS call), StatArea (home 60%), Stadiro, Scores24; Racing CFF 5th 18 pts, Epinal 8th 12 pts; Epinal unbeaten in last 3; no earlier meeting on record; no further previews exist'),
 'sr:match:73080482': (6, 100, None, '6 previews; all lean Lusitanos win + goals — MyGoal90 (Lusitanos 4 wins in a row, Montlouis 0 wins in 5; Over 2.5 in 90%, BTTS 90%), StatArea, Stadiro, Scoremates, SportyTrader, Tips.GG; Lusitanos 4th 20 pts, unbeaten in 10; Montlouis 13th 9 pts; no further previews exist'),
 'sr:match:73080534': (7, 100, None, '7 previews; all lean Dinan — TheyScored 2-1, Rowdie 41.4% home, Stadiro, AiScore H2H (Dinan 4-2-2), FootyStats H2H (Dinan 4 of 7), Tips.GG, Tipster24; Dinan 6th 16 pts, unbeaten in 3; Saint-Malo 11th 12 pts, winless in 4; no further previews exist'),
 'sr:match:73080550': (8, 100, None, '8 previews; all lean Tarbes/1X — AITipster (clear Tarbes edge; Pontivy winless away 0%), MyGoal90, Stadiro, TipStadium (1X 86%), Rowdie 44.2%, StatArea, Tips.GG, Scoremates; Tarbes 9th 13 pts, Pontivy 16th 5 pts, winless in 10; no further previews exist'),
 'sr:match:73577804': (7, 40, None, '7 previews; AccuratePredict (Europa 46%, BTTS), AITipster (Europa slight edge, 60% home win rate), TVEvents (Europa 52.4% ML, expected 2-1), MyGoal90 goals lean; ScoreBat AI dissents (draw 40% most likely); Europa II 9th 17 pts, Pobla Mafumet 6th 20 pts; no further previews exist'),
 'sr:match:73583664': (4, 100, None, '4 previews; all favour Egabrense win + goals — AccuratePredict 46% (BTTS call), ScoreBat AI 43%, Stadiro, MyGoal90 (Over 2.5 in 80%, BTTS 90%); Egabrense 8th 17 pts, Pozoblanco 10th 16 pts, 1 pt apart; Pozoblanco scored in each of last 12; note: some sources list the fixture on 6 Dec; no further previews exist'),
 'sr:match:73585844': (6, 40, (1.94, 1.14), '6 previews; SupaTips (San Fernando 55%, Over 2.5), Tips.GG/MyGoal90/StatArea/Stadiro favour San Fernando; AccuratePredict dissents (Las Palmas 46%); xG 1.94-1.14 (SupaTips); San Fernando 1st 32 pts, unbeaten in 5; Las Palmas C 5th 22 pts; H2H last 5: San Fernando 3 wins; no further previews exist'),
 'sr:match:73959858': (7, 100, None, "7 previews; all Gaborone United win — Xpect model 70%, FalconScores (GU to win), TheyScored 1-2 (ELO 1690 vs 1456), StatArea, Today-Predictions, Tipster24, Mmegi news (GU favourites; Gunners 'a shadow of their former selves'); H2H: GU won 9 of last 10; GU 2nd 15 pts unbeaten, Gunners 12th 6 pts; no further previews exist"),
 'sr:match:74025212': (3, 100, None, '3 previews; MyGoal90 U21 preview leans Cambuur (won all last 5 H2H; GAE U21 1 win in last 5, conceded 15) plus StatArea U21 page and SoccerPunter odds page; other results were for the senior Eredivisie fixture of 31 Oct and were excluded; no further previews exist'),
 'sr:match:74347982': (5, 40, (1.16, 1.17), '5 previews; AccuratePredict (Frejus 46%, BTTS), AITipster (Frejus edge, 80% home win rate) and MyGoal90 (Frejus H2H 3 wins + 2 draws in last 5) favour Frejus; Pitchside Lab dead even 35/31/35 with a 0-1 Hyeres score call; TheyScored forecasts 1-2 Hyeres; xG 1.16-1.17 (Pitchside Lab); both on 16 pts; no further previews exist'),
 'sr:match:74379786': (5, 100, (1.98, 2.42), "5 previews; all YB win + BTTS/Over 2.5 (Forepitch, OptimaGoal, Accurena, SteadyPredict, Oddsmith); xG 1.98-2.42 (Accurena); YB 2nd 34 pts, Vaduz 11th 12 pts, winless in 5; Essende 6 goals in last 5 for YB; Vaduz's Monsberger suspended, YB's Jenz suspended; venue discrepancy: Accurena/OptimaGoal list Wankdorf Bern, Forepitch lists Rheinpark Stadion; no further previews exist"),
 'sr:match:74379788': (6, 100, (2.05, 1.82), "6 previews; four lean Thun win (OptimaGoal, Accurena, DirectWinPrediction, OddVora); Oddsmith's model marginally favours Luzern (39% vs 37%); all agree BTTS/Over 2.5 (~73-75%); xG 2.05-1.82 (Accurena); both on 17 pts; Thun won last 4 meetings; no injuries reported; no further previews exist"),
 'sr:match:75646778': (3, 100, None, '3 previews; second-leg only — EuropeSays (Stats Zone), TheFootballPredictions, VersusApp; Netherlands won first leg 4-1; tip Netherlands -2 handicap; first-leg (1 Dec) previews excluded; no further previews exist'),
 'sr:match:75811934': (5, 100, None, "5 previews; all Ireland win — NoviBet, ScoreBat AI, BettingTips.today, SportPremi, 7M; Ireland won first leg 1-0 in Gdansk (1 Dec); Poland lost all 4 away qualifiers; Ireland's Chloe Mustaki ACL out (per The Halfway Line first-leg preview, excluded from count); no further previews exist"),
 'sr:match:76708022': (6, 100, None, '6 previews; all point to South Africa win / SA need only a draw — Football-News Africa, MzansiWins, Bona, SportPesa blog, AfricaSoccer, FIFA.com; SA won first two 1-0 (Chinese Taipei, Ecuador), Uzbekistan beat PNG 3-0 then lost 3-0 to Ghana; match at Mohammed VI Football Complex, Rabat; no further previews exist'),
 'sr:match:72522202': (2, 70, None, '2 previews; Sgorio Cymru Premier preview 4-5 Dec gives no explicit pick + OddAlerts odds (Airbus 1.90 favourite); Airbus 8th (W-W-W-L-L), Briton Ferry 10th (L-W-L-W-L); no further previews exist'),
 'sr:match:72522204': (2, 70, None, '2 previews; Sgorio Cymru Premier preview 4-5 Dec gives no directional narrative + OddAlerts odds (Flint 1.50 favourite); Ammanford 14th, Flint 13th; no further previews exist'),
 'sr:match:72522206': (2, 100, None, '2 previews; Sgorio narrative favours Colwyn (4th, won 11 of last 13, won last 3 meetings incl 5-2) + OddAlerts Colwyn 2.20; Barry unbeaten in 5 but 4 draws; no further previews exist'),
 'sr:match:72522208': (2, 100, None, '2 previews; Sgorio (Caernarfon 5th, 2.5 goals/game, Zack Clarke 13 league goals; won last meeting 2-1) + OddAlerts Caernarfon 66%; no further previews exist'),
 'sr:match:72522214': (2, 100, None, '2 previews; Sgorio (TNS unbeaten, 16/18 wins, top-two clash, 5 pts clear) + OddAlerts TNS 1.32; no further previews exist'),
 'sr:match:76511430': (7, 100, None, '7 previews; all Leicester win — Sports Mole x2, Sportskeeda, Futbol24, ToffeeWeb, SportGrill, The Football Faithful; Dover won 4 in a row (National League South), Leicester 7th in League One; Dover RB Trent Rendall injured (long-term knee); Leicester missing Stolarczyk, McFarlane; no further previews exist'),
 'sr:match:72201764': (5, 100, (1.42, 1.96), '5 previews; all Hearts win — TuringStats, Betting.co.uk, Tipnito, Accurena, OptimaGoal; xG 1.42-1.96 (Accurena); Hearts 3rd 29 pts, St Mirren 11th 17 pts; Hearts won reverse fixture 5-0 in Oct 2026; Hearts scored in 23 straight league matches; no further previews exist'),
 'sr:match:72221472': (7, 70, (1.1, 1.2), '7 previews; split — Sports Mole Forest 2-1, Football365 Brighton win, SI 1-1, Sportskeeda Brighton 1-2, LiveScore Forest/DC lean, SportyTrader Under 2.5, NNU Forum model 1-1; xG 1.1-1.2 (NNU); Forest without Liam Delap (suspended, 5th yellow); Brighton Lewis Dunk out (hip), Boscagli back from ban; Gibbs-White 5 goals vs Brighton; no further previews exist'),
 'sr:match:72225466': (6, 0, (1.3, 1.9), '6 previews; winner unresolved — Forepitch/MatchPal/BettingTips.today favour Maccabi; AccuratePredict/TheFootballPredictions lean Hapoel (AccuratePredict page internally inconsistent, 46% home in one section, 62% in another); all agree goals (BTTS/Over 2.5); xG 1.3-1.9 (Forepitch); both sides on long conceding streaks (Hapoel 11, Maccabi 8); Maccabi winless in 5; no further previews exist'),
 'sr:match:72477648': (8, 100, (1.57, 1.39), "8 previews; majority Andorra win (OptimaGoal, KickoffHour, ThePundit, Accurena, BettingWith.AI, Predixsport); Oddsmith near-even 39/38; FootballPredictions calls 1-1 draw; xG 1.57-1.39 (Accurena); Andorra 21st 11 pts, winless in 6; Oviedo 12th 22 pts; Oviedo's Aisar Ahmed ankle injury (FootballPredictions); no further previews exist"),
 'sr:match:72478764': (6, 40, (2.0, 1.1), '6 previews; SportyTrader/Football Whispers/Forepitch/TipIQ/Katka favour Villarreal; TuringStats panel 60% of models lean Sociedad (contradiction, majority resolves to Villarreal); xG 2.0-1.1 (Forepitch); Villarreal won 3 in a row; Sociedad L-L-L-L-W; Sociedad absences: Barrenetxea, Herrera, Odriozola, Oskarsson; no further previews exist'),
 'sr:match:72513354': (7, 100, None, "7 previews; consensus Frankfurt win + BTTS/Over 2.5 — Sportskeeda, Sports Mole x2, SportyTrader, Futbol24, ToffeeWeb, Football Whispers; Sportskeeda dissents (draw 2-2); Frankfurt beat Dortmund 5-2 in DFB-Pokal; Ngankam out, Doan doubt; Werder missing Agu, N'Diaye, Stark doubt, plus Grull, Musah, Njinmah, Topp per ToffeeWeb; no further previews exist"),
 'sr:match:72874702': (6, 100, None, '6 previews; all Benfica U19 win — Today-Predictions odds 1.33, TheyScored 0-2, StatArea (Benfica 70%), Tipster24, GlobalSportsArchive, SoccerPunter H2H (Benfica won 5 of last 7); Benfica 2nd 25 pts, Farense 19th 9 pts; reverse fixture 12 Sep: Benfica 5-1 Farense; no further previews exist'),
 'sr:match:73080502': (5, 100, None, '5 previews; all Creteil win — TheyScored 0-2, StatArea (Creteil 60%), Stadiro, Tipster24, SportyTrader; Creteil 3rd 20 pts, 4 wins in last 5, beat Saint-Pryve 7-0 last game; USLPV 12th 9 pts, winless in 3; no further previews exist'),
 'sr:match:75811930': (3, 100, None, '3 previews; second-leg only — The Stats Zone, The Analyst, SoccerNews; England lead 4-0 from first leg (1 Dec); Opta supercomputer 90.1% England win; Wembley second leg; England missing Lauren James, Alex Greenwood, Chloe Kelly, Niamh Charles, Anna Moorhouse (per SportyTrader first-leg preview, excluded from count); no further previews exist'),
 'sr:match:72041296': (7, 40, (1.6, 1.61), "7 previews; five favour NEC (EuropeSays, ThePundit, SmartMatchData, Betopick, LiveScore44); TuringStats H2H says 10/10 models expect a draw (contradiction, majority resolves to NEC); xG 1.60-1.61 (SmartMatchData); Sparta lost last 2 at home; NEC won 9 of last 17 away; note: Betopick's odds list Sparta 1.40 favourite, an anomaly vs the model consensus; no further previews exist"),
 'sr:match:72559292': (7, 70, None, '7 previews; no clear winner direction — InBet (Under 2.5, home favourite per odds 48.5%), Xpect (home 44%), TipStadium (X2 71%), AITipster (very evenly matched, Ferrol edge on form), NerdyTips, Stadiro, TheyScored (0-0); Ferrol 5th 22 pts, Leonesa 14th 16 pts; H2H last 4: 0 Leonesa wins, 2 draws, 2 Ferrol; no further previews exist'),
 'sr:match:73068268': (8, 100, (1.9, 1.1), '8 previews; all Sant Andreu win — Oddsmith (54%, Over 1.5), NotBet (55%), TheStatBible (Over 1.5, 52%), InBet (Under 2.5), AITipster, Stadiro, TheyScored (2-1), TVEvents (54.8%); xG 1.9-1.1 (Oddsmith); Sant Andreu 11th 19 pts, Algeciras 15th 17 pts; Algeciras won 1 of last 5; no further previews exist'),
 'sr:match:73563072': (8, 100, None, '8 previews; all lean Berceo win + goals — TopFootballApp (Berceo 51%, Over 2.5 64%, BTTS 62%), Tips.GG, OddAlerts (odds 1.6), SportPremi, BetBallers, Betting-insider, Okscores, Namescore; Berceo 9th 22 pts, Casalarreina 17th/18th 6 pts on an 11-match losing streak; Berceo won the only meeting 1-0 (Sep 2023); no further previews exist'),
 'sr:match:72346454': (7, 100, (1.55, 1.04), '7 previews; all Linfield win — SteadyPredict, TheFootballPredictions, MyBets.today, BettingTips.today, Betzoid, Alin, InBet; xG 1.55-1.04 (SteadyPredict); Linfield 1st 45 pts (W5), Larne 3rd 33 pts; Linfield won reverse 2-1 in Oct 2026; Linfield won 16 of last 20; no further previews exist'),
 'sr:match:72388134': (7, 40, (1.21, 1.4), "7 previews; Katka's algorithm leans CFR (44%) vs the market/Rapid; the other six (OddVora, TheFootballPredictions, BettingTips.today, PropickAI, VersusApp, VisionPicks) favour Rapid; xG 1.21-1.40 (OddVora); Rapid 2nd 37 pts, CFR 9th 23 pts; Rapid won reverse 3-1 in Aug 2026; no further previews exist"),
 'sr:match:72507638': (6, 100, (1.21, 1.03), '6 previews; all lean Yeclano + low goals — Pitchside Lab (Yeclano 40%, score 1-0), TVEvents (47.4% ML, expected 1-0), AITipster (Yeclano edge), InBet (Under 2.5), MyGoal90 (Yeclano slight favourites; low-scoring lean), Leon.bet (Yeclano 1.98); xG 1.21-1.03 (Pitchside Lab); Yeclano 11th 18 pts, Castellonense 5th 22 pts; Yeclano 3 clean sheets in a row; no further previews exist'),
 'sr:match:72508630': (7, 40, None, '7 previews; InBet (Recreativo to win, Under 2.5), Football-Charts model (33/28/40 Recreativo), NerdyTips and Tips.GG (H2H Recreativo won both, 6-0 aggregate) favour Recreativo; TheyScored forecasts 0-0; Recreativo 1st 28 pts, Estepona 3rd 24 pts; no further previews exist'),
 'sr:match:72509530': (6, 70, (1.0, 1.0), '6 previews; winner dead even — Oddsmith 34/33/33, NotBet 35.9/28.9/35.2, AITipster evenly matched (Numancia edge on form); strong agreement on low goals (Oddsmith Under 2.5 68%, InBet Under 2.5); xG 1.0-1.0 (Oddsmith); Numancia top 26 pts, Salamanca 4th 22 pts; H2H: 2 Salamanca wins, 2 draws, 0 Numancia; no further previews exist'),
 'sr:match:72531050': (6, 100, (0.98, 1.54), '6 previews; all Porto win — Sportskeeda, ToffeeWeb, The Football Faithful, TipIQ, Accurena, OptimaGoal; xG 0.98-1.54 (Accurena); Porto 12/12 league wins, 8-game winning run; Santa Clara 4th, 24 pts; Porto absences: Gabriel Mec, Vasco Sousa (+William Gomes per ToffeeWeb); Santa Clara: Goncalo Paciencia injured; no further previews exist'),
 'sr:match:72221460': (8, 100, None, '8 previews; goals direction agreed (Sports Mole 2-2, Sportskeeda 1-2 City, LiveScore 3-2/1-2 City, SportyTrader Over 2.5); Brentford 6th, 21 pts, lost only 1 of 7 at home; City 2nd, 26 pts, 3 defeats in last 6; Haaland 11 league goals, scored in 9 of 13; Squawka backs Brentford upset / Brentford-or-draw DC; ScoresAndStats no bet (model has Brentford 57.8% but below its 40% market floor); no further previews exist'),
 'sr:match:72478752': (8, 100, None, '8 previews; comfortable Barca win agreed (3-0 / 4-0 / 3-1; Opta 80% Barca); team news: Lamine Yamal OUT (hamstring, out for rest of 2026, per FC Barcelona via MesGazette/Sports Mole), Frenkie de Jong OUT (calf), Fermin Lopez back from suspension; Barca 14 wins from 15, 58 goals; Celta 15th, 13 pts, no away win, only 2 away league goals; no further previews exist'),
 'sr:match:71945462': (8, 100, (2.05, 0.67), '8 previews; Napoli win agreed 2-0 / 3-1; Lecce winless in 6, lost last 4 vs Napoli; Napoli 8th/9th, 19 pts, Lecce 15th, 10 pts; H2H Napoli unbeaten in 8; xG Forepitch 2.05-0.67 (Footyntel 2.2-0.7, Oddsmith 2.1-0.9 agree); no further previews exist'),
 'sr:match:72041288': (7, 100, (1.7, 1.9), '7 previews; PSV win 1-2, Over 2.5/3.5, BTTS agreed; AZ beat PSV 4-0 in Super Cup but lost to Feyenoord/Twente/Ajax without scoring; AZ Kees Smit out (groin), Lewis Schouten out; PSV Jerdy Schouten out; PSV top, 32 pts, AZ 4th, 27 pts; xG Forepitch 1.7-1.9 (Footyntel 1.4-2.8); no further previews exist'),
 'sr:match:72036334': (8, 100, (2.3, 0.7), '8 previews; Monaco win 2-0 / 3-0 agreed; Monaco 8th, 20 pts; Angers 17th, 8 pts, 4 straight defeats, conceded 28 (2nd-worst defence); injuries: Brunner, Fati, Golovin, Kohn out; Idumbo doubtful (TipIQ/DuckyOdds); xG Forepitch 2.3-0.7 (KickoffMzansi 2.20-0.75); no further previews exist'),
 'sr:match:72036328': (9, 100, (2.2, 0.9), '9 previews; Lens win 2-1 / 3-0 / 3-1, Over 2.5, BTTS agreed; Le Havre 18th, 2 pts, 8 straight defeats; Lens 9th, 17 pts; Abdallah Sima scored 5 in the 5-2 win over Angers; Le Havre absentees: Fofana, Koffi, Mambimbi, Mpasi-Nzau, Mwanga, Pembele, Samatta, Zagadou (DuckyOdds); xG Forepitch 2.2-0.9 (KickoffNaija 2.26-0.94); no further previews exist'),
 'sr:match:72036340': (8, 100, (1.44, 1.27), '8 previews; narrow Strasbourg win 2-1 agreed (most sources; 1-0 also cited); Strasbourg defence depleted: Doukoure, Antwi, Essugo out for 2026; Mitchell and Oso out (Sportskeeda/Sports Mole); Lorient scored only 3 in last 5; xG Accurena 1.44-1.27 (Football Edge Lab 1.68-1.16); no further previews exist'),
 'sr:match:72036336': (7, 100, None, '7 previews; Paris FC win 2-1 / 3-1, BTTS agreed; Paris 2nd, 23 pts, unbeaten in 6 at home (16 goals); Sinayoko 9 goals + 5 assists in 11; only absentee Nhoa Sangui (thigh); Le Mans 13th, 14 pts, Mafouta scored in back-to-back games; no further previews exist'),
 'sr:match:72037486': (7, 100, (1.73, 0.97), '7 previews; top-of-table clash, home win 2-0 / 1-0, Over 1.5 agreed; St Etienne 1st, 31 pts; Nancy 2nd, 28 pts; Nancy 7 straight Ligue 2 wins (OptimaGoal); St Etienne unbeaten in 8 home; xG Accurena 1.73-0.97 (SteadyPredict 1.44-0.95, BravePredict 1.65-0.98); no further previews exist'),
 'sr:match:73093188': (7, 100, (1.3, 1.32), '7 previews; majority lean Benevento away win 1-2 / 0-1 (OptimaGoal, Accurena, SteadyPredict, Predixsport, FootballPredictions); The Pundit dissents (Juve Stabia 45%, 2-1); Oddsmith tips Under 2.5; Juve Stabia 18th, 12 pts; Benevento 8th, 19 pts; Battistella and Bellich banned for Juve Stabia (FootballPredictions); xG Accurena 1.30-1.32 (SteadyPredict 1.19-1.37); no further previews exist'),
 'sr:match:72345606': (5, 100, (2.2, 1.41), '5 previews; Rapid win 2-1, Over 2.5, BTTS agreed; Rapid league leaders, 39 pts, 10-game winning streak / 9 straight Bundesliga wins; LASK 3rd, 29 pts; xG Accurena 2.20-1.41 (Oddsmith 2.2-1.4); no further previews exist'),
 'sr:match:72514018': (7, 100, (1.6, 1.6), '7 previews; close game, lean Hertha narrowly; Hertha leaders, 37 pts, unbeaten in 13; Hannover 8th, 18 pts; Forepitch 35/27/38; Sports Mole Hertha 41.36%; xg.football picks Hertha AH0; BetMines/Forepitch agree Over 2.5 / BTTS; xG Forepitch 1.6-1.6 (xg.football 1.52-1.48); no further previews exist'),
 'sr:match:72041290': (7, 70, (1.6, 1.3), '7 previews; split: Sports Mole says 1-1 draw; Forepitch/Accurena lean Fortuna 2-1; SportsGambler backs PEC AH +0.25; Fortuna 7th, 23 pts; PEC 12th, 16 pts; xG Forepitch 1.6-1.3 (Accurena 1.80-1.14); no further previews exist'),
 'sr:match:72477668': (6, 100, (1.59, 0.97), '6 previews; Tenerife win / 1X, 1-0 / 2-1 agreed; Tenerife beat Eldense 2-1 away on 2 Dec 2026 (Copa del Rey); Alassan out for Tenerife (tendon rupture, The Pundit); xG Accurena 1.59-0.97 (OddVora 1.36-1.11); no further previews exist'),
 'sr:match:72531040': (6, 100, (1.43, 0.86), '6 previews; Braga win 1-0 / 2-0, Under 3.5 agreed; Braga 8th, 18 pts; Arouca 6th, 21 pts; Braga won last 4 meetings; injuries: Tiknaz, Niakate out (Braga); Puche, Galovic out (Arouca); xG Accurena 1.43-0.86 (Football Edge Lab 1.83-0.95); no further previews exist'),
 'sr:match:74379790': (6, 100, (1.37, 2.29), '6 previews; Lugano win 1-2, Over 2.5, BTTS agreed; Lugano 1st, 38 pts, won last 4 meetings (most recently 5-0 in August); Zurich 5th, 23 pts; xG Accurena 1.37-2.29 (Foresportia 1.28-1.56, Oddsmith 1.9-2.2); no further previews exist'),
 'sr:match:72043374': (5, 70, (1.47, 1.41), '5 previews; close/split: Accurena/SportPremi lean Legia narrowly and Over 1.5; DuckyOdds has no qualifying winner (Legia 37.41% vs GKS 35.8%); Oddsmith tips Legia +1.5; GKS 8th, 24 pts; Legia 3rd, 30 pts; xG Accurena 1.47-1.41 (OddVora 1.37-1.35); no further previews exist'),
 'sr:match:76511424': (5, 100, None, '5 previews; Barrow win 1-0 / 2-0 agreed; Barrow won 11 of last 14; Kidderminster beat Doncaster 3-0 in the previous round; H2H Kidderminster unbeaten in 5 (4 draws, 1 win) - note this tension; Scott Smith (Barrow) ACL out; Alex Penny (Kidderminster) out; no further previews exist'),
 'sr:match:77407188': (6, 70, None, '6 previews; narrative previews, no score consensus; Houston, Shell Energy Stadium; USWNT lost 1-0 to Jamaica in the semi; Mexico lost 1-0 to Canada; both already qualified for the 2027 World Cup and 2028 Olympics; third place affects FIFA ranking ahead of the World Cup draw (USWNT dropped 2nd to 4th); USA 41W-2L-1D all-time vs Mexico; Mexico won 2-0 in the 2024 W Gold Cup; odds anomaly to flag, not resolve: sources print USWNT +100, Draw +475, MEX -600 - the -600 on Mexico contradicts the narrative that the USA are favoured; report as printed; no further previews exist'),
 'sr:match:76915778': (11, 100, None, '11 previews; France heavy favourite agreed (odds 1.11); friendly at Stade Auguste Bonal, Sochaux; France ranked 6th, Morocco 64th; France beat Morocco 4-0 at the 2023 World Cup R16; Morocco beat Venezuela 3-1 on 1 Dec 2026 (Ouzraoui 2, Chebbak); Morocco coach Eric Blahic is ex-France staff; Clevertips model: France 50%, Over 1.5 82%; no further previews exist'),
 'sr:match:75646772': (11, 100, None, '11 previews; Italy win / Under 2.5 agreed; Italy won the 1st leg 1-0 in Finland on 1 Dec 2026 and protect a slender lead; Stats Zone tip Under 2.5; BetClan Italy 74%; note several results concern the 1st leg (1 Dec 2026) rather than the 5 Dec return; no further previews exist'),
 'sr:match:72302712': (6, 100, (1.77, 1.44), '6 previews; home win 2-1 + BTTS agreed; both lost 3-2 in their last match; Nyiregyhaza 12th, 12 pts; MTK 10th, 16 pts; MTK won 3 of last 5 H2H; MTK won only 1 of 7 away; xG Accurena 1.77-1.44 (OddVora 1.80-1.66, SteadyPredict 1.78-1.63); no further previews exist'),
 'sr:match:73068258': (9, 70, None, '9 previews; mostly stat pages, little editorial preview; Cartagena 4th, 25 pts, won last 3 league, unbeaten in 6; Hercules 8th, 21 pts; InBet tips Under 2.5; odds Cartagena 1.95; no further previews exist'),
 'sr:match:72939074': (7, 100, (1.7, 0.9), '7 previews; Paredes win, BTTS / Over 2.5 agreed; Paredes top of group, 25 pts (8W-1D-1L), won 4 of last 5 home; Pacos 12 pts; Paredes won the only recent meeting 1-0 away; caution: the AccuratePredict page is internally inconsistent (headline model 46% Paredes, body text cites 62% and wrong league/kickoff) - use only the 46/24/30 headline split; xG Oracle7Prediction 1.7-0.9; no further previews exist'),
 'sr:match:76163382': (6, 100, (1.12, 0.88), "6 previews; goals consensus Under 2.5, 1-0 home win (Brave/Steady/OddVora/Accurena agree); result dissent: SportPremi leans Al Hilal (away 39% vs home 23%) and AfroPredict takes Al Hilal +1 AH at 1.64; MAS lost 0-2 to Pyramids; Al Hilal drew 0-0 with Horoya; match in Meknes (Stade d'Honneur), not Fez; Al Hilal have 9 clean sheets in 12 since September (AfroPredict); xG BravePredict 1.12-0.88 (SteadyPredict 1.17-0.70, Accurena 1.21-0.86, OddVora 1.20-0.68); no further previews exist"),
 'sr:match:76163436': (7, 100, (1.91, 0.82), '7 previews; Al Ahli win 2-1 / 1-0 + Over 1.5 agreed; Al Ahli 5 straight wins, beat Azam 2-1; FAR beat Durban City 3-1 but winless in last 9 away (7D 2L, per Bets.co.za); xG xg.football 1.91-0.82 (Accurena 1.49-1.07, OddVora 1.72-1.01); no further previews exist'),
 'sr:match:75797294': (13, 70, (1.17, 1.24), '13 previews; split: Forepitch (Standard 49%), Bueon (market Standard 46%), FalconScores/TheyScored lean Standard; Sports Mole leans La Louviere 40.14% vs 36.76%; Pitchside Lab Standard 38% vs RAAL 34%; RAAL beat Westerlo 2-0 last; Standard beat Club Brugge 3-1; H2H Standard 2W 1D in 3; xG Pitchside Lab 1.17-1.24; no further previews exist'),
 'sr:match:75797296': (8, 70, (0.8, 2.5), "8 previews; split: Forepitch model Genk 74% (but market only 46%); TheFootballPredictions leans Beerschot home win 3-1; Futbol24 picks Genk but notes Beerschot's 5 straight wins; goals consensus Over 2.5; Beerschot 5 straight wins; Genk winless in last 5 away; xG Forepitch 0.8-2.5; no further previews exist"),
 'sr:match:74735128': (6, 70, (1.15, 1.35), '6 previews; split: OddVora/MatchPal lean IDV 0-1 (39-42%); KickoffHour leans LDU 42% with its AI analyst calling a draw; MyBets leans LDU 51%; rain expected at kickoff (14.9 mm, KickoffHour); IDV 1st, 86 pts; LDU 4th, 57 pts; last meeting IDV 2-0 on 1 Nov 2026; xG OddVora 1.15-1.35; no further previews exist'),
 'sr:match:74735130': (9, 70, (0.99, 1.02), '9 previews; split: AccuratePredict/BettingTips/FootballNation lean Aucas (46% / 2-1 / 38%); MatchPal leans U Catolica 37% (0-1); xGoalsPro near-even; Aucas 3rd/4th (50-60 pts), U Catolica 2nd, 51 pts; H2H 22 meetings: Aucas 9W, U Cat 6W, 7D; last meeting Aucas won 2-1 away on 1 Nov 2026; xG xGoalsPro 0.99-1.02; no further previews exist'),
 'sr:match:77059660': (9, 100, None, '9 previews; Serrano win agreed (AccuratePredict 62%, TheyScored 2-1, SportPremi Over 1.5 78%); Carioca Serie B1 final, leg 2 - Serrano won the 1st leg 2-1 away on 28 Nov; Serrano top, 24 pts, 5 wins in last 5; Niteroiense 2W 3L in last 5; AccuratePredict page is internally inconsistent (says not in live feed, then gives 62% and wrong league) - use only its headline rating; no further previews exist'),
 'sr:match:77317862': (7, 70, None, '7 previews; result split: AccuratePredict favours Sporting JAX (56%), AITipster favours DC Power at home (80% home win rate); goals agreed Under (AccuratePredict Under 2.5 70%, SportPremi Under 3.5 77%); USL Super League semi-final at Audi Field; DC Power 2nd, 24 pts, 6 games unbeaten (5W 1D); JAX 3rd, 21 pts, league-best 28 goals, Puerta Golden Boot 11 (HalakoraPlus); JAX unbeaten at Audi Field (2W 1D), both fall meetings 1-1; no further previews exist'),
 'sr:match:77397394': (6, 70, None, '6 previews; stat pages only, no editorial preview; goals direction agreed Under 2.5 (FootballStatsCentral: ASKO under 2.5 in last 4, CS Bamako under 2.5 in last 2); Korofina 12th, 3 pts, 0W 3D 2L, lost last 3 home; CS Bamako 1W 3D 1L; H2H 7 Sep: AS Korofina 1-1 CSB (LeButeurMali); no further previews exist'),
 'sr:match:72533378': (10, 100, None, '10 previews; Dessel home win lean agreed (AccuratePredict 46%, FalconScores Dessel to win), Over 1.5 / BTTS (SportPremi Over 1.5 78%, combined 3.6 gpg; AccuratePredict BTTS 58%); Dessel 5th, 26 pts; Thes 6th, 25 pts; H2H last 10: Dessel 4W, Thes 2W, 4D'),
 'sr:match:72533384': (8, 70, None, '8 previews; no clear consensus: FalconScores picks Merelbeke to win (H2H 8: Merelbeke 5W), but form favours Zelzate (Merelbeke lose streak 3, Zelzate win streak 1; Tips.GG); Merelbeke 10th, 18 pts; Zelzate 14th, 13 pts; last 2 H2H split 1-1; no further previews exist'),
 'sr:match:72595242': (9, 100, (2.47, 1.04), '9 previews; USG II win agreed (Pitchside Lab 68%, TVEvents odds-implied 69.4%, FalconScores USG to win); USG II 5th/4th, 25 pts; Flenu 12th/13th, 2 pts, 0 wins, lost 5 straight; last meeting USG won 5-2 away (11 Oct); xG Pitchside Lab 2.47-1.04 (score call 2-1); no further previews exist'),
 'sr:match:72596280': (9, 100, None, '9 previews; Noordwijk win agreed (TheyScored 0-2, ScoreBat 42%, odds 1.40); Groene Ster 17th, 9 pts, lost last 5; Noordwijk 2nd, 36 pts, unbeaten in 5, a win takes them top; tension: H2H Groene Ster won last 2 meetings (4-2 in Apr 2026); kick-off 2C and clear (Stadiro); no further previews exist'),
 'sr:match:72883268': (6, 70, None, '6 previews; no editorial preview; ScoreBat leans Santutxu narrowly (42%, draw 35%, Leioa 23%); table level - both 11 pts (Santutxu 10th, Leioa 11th); Santutxu 3W 1D 6L, Leioa 4W 1D 5L (Tipster24); Santutxu beat Leioa 2-1 on 14 Feb 2026 (SportyTrader); no further previews exist'),
 'sr:match:73554798': (7, 70, None, '7 previews; split: AccuratePredict leans Siero 46%; TheyScored (1-2) and AITipster (Llanes better recent record 4/10 vs 2/10) lean Llanes; H2H last 5 favours Siero (3W 1D 1L, MyGoal90); Llanes 11th, 17 pts, WWWWD last 6; Siero 14th, 13 pts, LLLLD last 6 (SportyTrader); goals mixed (SportPremi Over 1.5 78% vs AITipster low-scoring lean); no further previews exist'),
 'sr:match:73556524': (9, 70, None, "9 previews; split: Forebet leans Velarde (41%) but the NotBet market leans Castro (40.9%); form favours Velarde (unbeaten in 4) over Castro (winless in 5); Velarde 13th, 13 pts; Castro 17th, 9 pts; goals split too (MyGoal90: Over 2.5 in Castro's last 5 straight; Forebet trends Velarde Under 2.5); H2H last 6: 2W each, 2D; rain 12C at kick-off (Stadiro); no further previews exist"),
 'sr:match:72533380': (10, 100, None, '10 previews; Heist direction agreed (FalconScores Heist to win, market 2.01, H2H Heist 4-0 in last 4, 11-2 goals); tension: Mandel United are 2nd, 28 pts, 7W in last 10 vs Heist 9th, 18 pts; FootyFerret power ratings also favour Heist (0.85 vs 0.76); SportPremi Over 1.5 78%'),
 'sr:match:72533382': (7, 70, None, '7 previews; result split: FalconScores picks OH Leuven II to win, but H2H favours Hoogstraten (5W 2L 1D in last 8; last 5: 3W 1D 1L); goals agreed (MyGoal90 Over 2.5 in 7/10, SportPremi Over 1.5 78%); Hoogstraten 6th, 22 pts; OH Leuven U23 5W 4D 1L, beat Mandel United 3-2 last; no further previews exist'),
 'sr:match:72595244': (8, 100, (1.87, 0.94), '8 previews; Mons win agreed (Pitchside Lab 59%, TVEvents odds-implied 56.2%, FalconScores Mons to win, TheyScored ELO 1811 vs 1610); Mons 1st, 27 pts; RWDM 6th, 25 pts; Mons won the only meeting (25 Oct, 2-1); xG Pitchside Lab 1.87-0.94 (score call 1-0); no further previews exist'),
 'sr:match:72595248': (9, 100, None, '9 previews; Tubize win agreed (FalconScores Tubize to win; H2H Tubize 5-0 in last 5 vs Standard Liege II); Tubize 2nd, 27 pts; SL16 11th, 11 pts, winless in 5; Tubize won the reverse 1-0 on 30 Aug; no further previews exist'),
 'sr:match:75168780': (10, 70, None, '10 previews; split: AccuratePredict leans Casa de Portugal (46%), but FalconScores and EloFootball lean Penya (45% Elo, 798 vs 609); goals mixed (Casa Over 1.5 in last 11 vs Penya Under 2.5 in last 5, FootballStatsCentral); Penya 5th, 13 pts, undefeated in last 4; Casa 8th, 9 pts; Casa won the reverse 3-0 on 18 Oct (Sportradar)'),
 'sr:match:76966706': (7, 100, (1.37, 1.0), '7 previews; Atenas home win + Over 1.5 agreed (Accurena 43%, OddVora, Oddsmith Over 1.5 68%, NotBet market Atenas 42.9%); TheFootballPredictions dissents (away win 1-2); Atenas 1st, 47 pts; Colon 3rd, 42 pts; H2H 7 meetings: Atenas 3W 3D 1L; xG Accurena 1.37-1.00 (OddVora 1.19-1.00, Oddsmith 1.3-1.0 agree); no further previews exist'),
 'sr:match:77225176': (6, 100, (2.1, 1.4), '6 previews; Universitario de Vinto win agreed (KickoffHour 54%, Alin 59%, TheStatBible 61%, Scorewave lean); goals split: KickoffHour/TheStatBible Over 2.5 (69%) vs AccuratePredict Under 2.5 (54%, near-even 36/37 on result); Vinto 11th, 4 games unbeaten (3W 1D); Oriente 6th, 1W in last 5; xG KickoffHour 2.1-1.4 (Alin 1.93-0.96 agrees); no further previews exist'),
 'sr:match:77124614': (7, 100, (1.16, 0.95), '7 previews; Talleres home win agreed (SteadyPredict 42%, OddVora, Oddsmith 44%, PredictionsForToday 1X 74%, BettingTips.today 1-0); TheFootballPredictions dissents (away/draw, 1-2); Talleres 4th, 71 pts; Camioneros 5th, 70 pts; first leg Camioneros won 1-0 on 29 Nov (BananaGoal); team news: Talleres missing Enrique, Samaniego, Versaci; Camioneros missing Aguirre (BananaGoal); xG SteadyPredict 1.16-0.95 (OddVora 1.15-0.95 agrees); no further previews exist'),
 'sr:match:67682142': (8, 100, None, '8 previews; La Serena home win agreed (AIPrediction 54.7%, MatchPal 49%, BettingTips.today 3-1, Odds-Stake, CornerEdge Over 2.5 60%); La Serena 6th, 41 pts, 6 pts from 6; Audax 12th, 33 pts, winless in 4; last meeting 1-1 Jun 2026; no further previews exist'),
 'sr:match:67682144': (7, 100, (1.7, 1.4), '7 previews; Limache home win lean agreed (KickoffHour 45%, MyBets.today 64%, AITipster, BetMines odds 2.15); goals split: Over 2.5 (KickoffHour 59%, MyBets 66%, BetMines 57%) vs Under 2.5 (AccuratePredict 54%, InBet 2.08); Limache 7th, Concepcion 8th; final round, both chasing Copa Sudamericana qualification (BetMines); referee Piero Maza Gomez; xG KickoffHour 1.7-1.4; no further previews exist'),
 'sr:match:67682146': (7, 70, (1.84, 1.77), '7 previews; near coin-flip, slight Palestino lean (Football Intelligence 39%, EloFoot 41%, MatchPal 39%) vs draw (BettingTips.today 2-2, WMR 1-1); goals lean Over 2.5 (FI 70%, BettingTips, MatchPal 62%) vs AccuratePredict Under 2.5 (54%, near-even 36/37); Palestino 10th, 38 pts, 7 games without a win; Everton 5th, 41 pts, 5 without a win; team news: Palestino missing Glaby (banned) and Meza (banned), Silva out; Everton Opazo rotation risk (BananaGoal); xG Football Intelligence 1.84-1.77; no further previews exist'),
 'sr:match:71704958': (10, 100, None, '10 previews; Nublense away win agreed (NotBet market 45.2%, BettingTips.today 1-2, MyBets.today 58%, Golsinyali 40.9%, Alin 39%); WMR dissents with a 1X tip (1-1); Nublense odds dropped 14.3% since opening - market backing the favourite (Golsinyali); goals agreed Over 2.5 (BettingTips, MyBets 70%, CornerEdge 60%) vs AccuratePredict Under 2.5 (54%); H2H 32 meetings: Huachipato 17W 6D 9L (NotBet)'),
 'sr:match:76244860': (4, 70, None, '4 previews; 2nd leg of the Caribbean Cup 3rd-place series - Violette won the 1st leg (Concacaf); no explicit 2nd-leg winner prediction from 2+ sources; goals lean Under 3.5 (SportPremi 77%); Violette joint-fewest goals conceded in the competition (5), 4 clean sheets; Club Sando on a 5-match winless run (D2 L3); OddVora/FootyMind/GeekInco numbers relate to the 1 Dec 1st leg, not this leg; no further previews exist'),
 'sr:match:77298154': (5, 100, (1.84, 0.72), '5 previews; Xelaju home win agreed (Pitchside Lab 64%, Golsinyali 70.4%, DailySports 67%, TopFootballApp 76%, GarudaLions 65%); quarter-final 2nd leg - Xelaju trail 0-1 from the 1st leg (Guastatoya won 1-0 on 3 Dec, SteadyPredict); Xelaju 3rd, 37 pts; Guastatoya 5th, 37 pts; xG Pitchside Lab 1.84-0.72 (GarudaLions 1.96-0.74 agrees; score call 1-0); no further previews exist'),
 'sr:match:77363084': (8, 100, None, '8 previews; Libertad away win agreed (BettingTips.today 1-2, OddsGPT 39.1%/41%, GolazoScore editorial, Golsinyali 40.3%, Forepitch 49%, BetSuites 45%); goals split: Over 2.5 (BettingTips, CornerEdge 62%) vs Under 2.5 (OddsGPT 48.1%, InBet 2.00); final matchday, Olimpia already champions; Libertad 2nd, 39 pts, 17 pts ahead of Ameliano 9th, 22 pts; H2H Ameliano 4W 12L vs Libertad (InBet); no further previews exist'),
 'sr:match:77363086': (6, 100, (1.0, 1.4), '6 previews; Nacional away win agreed (Forepitch 44%, TipStrike 45%, Verdict.football 41%, KickoffHour 40%, Scorewave, BettingTips.today 1-2); goals lean Under 2.5 (Verdict 56%, KickoffHour 54%, Scorewave) vs BettingTips Over 2.5; Nacional 3rd, 38 pts; 2 de Mayo 7th, 31 pts, 0W in last 5; rain expected at kick-off (14.3 mm, KickoffHour); xG Forepitch 1.0-1.4 (Verdict 1.15-1.32, KickoffHour 1.2-1.3 agree); no further previews exist'),
 'sr:match:77373262': (9, 100, None, '9 previews; Copa Fares Lopes FINAL; Icasa win + Under 2.5 agreed (AccuratePredict Icasa 43%, Under 2.5 67%; Clevertips Icasa 44%, Under 3.5 81%, 1-0 most likely; MyGoal90 low-scoring lean, Over 2.5 in only 2/10); Icasa 8W 2D 0L, 2.2 scored 0.4 conceded; Vila Real 6W 4D 0L, beat Tirol on pens 0-0 in the semi; Icasa topped their group 4W 0D 0L, +11 (SportyTrader); no further previews exist'),
 'sr:match:77435222': (5, 70, None, '5 previews; stat pages only, no editorial preview; Alianza direction agreed (1st, 50 pts vs INCA 4th, 37 pts; Alianza Over 2.5 in 86.4% of matches, ScoreTrend); H2H: Alianza unbeaten in 2 (Tips.GG); SoccerPunter records the 27 Sep meeting as Alianza 1-0 (Tips.GG lists it 1-1 - score discrepancy noted); INCA the form team, 15 pts from last 5 (ScoreTrend); FootyFerret xG 2.37-1.03 is for the 27 Sep meeting, not this fixture, so no xG recorded; no further previews exist'),
 'sr:match:77429788': (5, 100, None, '5 previews; Tachira home win agreed (AITipster Tachira edge, TipStadium 1X 1.33 80%, Alin 51%, Soccereco odds favour Tachira 2.15); Tachira 1st in the Clausura Quadrangular, 18 pts, 6W 0D 0L, 9W in last 10, 100% home win rate; Carabobo 12 pts, 3W 3D 0L; Tachira beat Carabobo 2-1 on 29 Nov and 3-1 on 25 Nov (Soccereco); Alin gives Tachira xG 1.67 only (no away figure), so no xG pair recorded; AccuratePredict page is for the 25 Nov Copa semi, not this fixture, and was not counted; no further previews exist'),
}

# FIX 5 Dec 2026 (§6 step 2, D-b/B2, Amendments A2/A3): 16
# whitelist keys. Cut: cards_shots_fouls_offsides only (Phase 1 moves
# asian_totals CUT -> WHITELIST and adds anytime_goalscorer,
# shots_on_target and draw_or_btts).
# A2 restored team_totals, btts, handicap_3way and added
# second_half_goals; A3 added excluded_number_of_goals.
# F-226 (7 Dec 2026): the cut family is RECORDED here as
# evaluated-not-selected (F-228 ruling) — never selectable, score 0.0
# unless shots candidates price the cards family (see the loop).
FAMS = ['1x2','double_chance','draw_no_bet','asian_handicap','handicap_3way','totals',
        'team_totals','btts','both_halves','halves','result_and_totals',
        'goal_bounds','to_qualify','corners','second_half_goals',
        'excluded_number_of_goals','asian_totals',
        'anytime_goalscorer','shots_on_target','draw_or_btts',
        'clean_sheet','cards_shots_fouls_offsides']

def spec_for(m, outcome_desc):
    name, desc = m['name'], m['desc']
    if name in ('1X2','Double Chance','Draw No Bet','GG/NG','To Qualify') or \
       'To Win Either Half' in name or 'To Win Both Halves' in name or \
       'To Score In Both Halves' in name or name.startswith('Goal Bounds') or \
       name == 'Both Halves Over 0.5':
        return ''
    if name.startswith('Both Halves'):
        return 'total=' + desc.rsplit(' ', 1)[-1]
    if 'Asian Handicap' in desc:
        return 'hcp=' + desc.split('Asian Handicap', 1)[1].strip()
    if 'Handicap' in desc and ':' in desc:
        return 'hcp=' + desc.split('Handicap', 1)[1].strip()
    # D5 fix: OR-markets ("Home Team or Over 2.5") carry the line in the
    # desc — specifier total=<line> so the booking bind is line-exact.
    if ' or over ' in desc.lower() or ' or under ' in desc.lower():
        mm = re.search(r'(?:Over|Under)\s+(\d+(?:\.\d+)?)', desc)
        if mm: return 'total=' + mm.group(1)
    mm = re.search(r'(\d+(?:\.\d+)?)\s*$', desc)
    if mm and any(t in desc for t in ('Over/Under','Total','Corners','Bookings','Fouls','Shots','Offsides')):
        return 'total=' + mm.group(1)
    mm = re.search(r'(?:Over|Under)\s+(\d+(?:\.\d+)?)', outcome_desc)
    if mm: return 'total=' + mm.group(1)
    return ''

def p_win_for_pick(pick, ph, pd, pa):
    """D3 fix (3 Dec 2026): the verdict's p_win is ALWAYS the SELECTED
    side's 1X2 win probability — the audit's NE7 convention (see
    goal_verifier_evidence._oriented_model_probs). The old code recorded
    the home win probability for every pick (DC candidates carry no
    p_win at all), so every Away-side DC leg was audited and merged on
    the wrong side (Wales v Spain X2: rule-25 EV -86.4 instead of
    ~-1.7). DC 12 has no single side; _selected_side resolves it to
    home, so p_win=ph keeps the orientation consistent."""
    if pick is None: return round(ph, 3)
    fam = pick.get('family')
    out = (pick.get('outcome') or '')
    if fam == 'double_chance':
        if out.startswith('Draw or Away'): return round(pa, 3)
        return round(ph, 3)  # 1X and 12 (12 resolves to home)
    text = (out + ' ' + (pick.get('market') or '')).lower()
    if out.startswith('Away') or 'away team or' in text or 'away or' in text:
        return round(pa, 3)
    if out.startswith('Home') or 'home team or' in text or 'home or' in text:
        return round(ph, 3)
    return round(ph, 3)

def fam_of(m):
    n, d = m['name'], m['desc']
    if n == '1X2': return '1x2'
    if n == 'Double Chance': return 'double_chance'
    if n == 'Draw No Bet': return 'draw_no_bet'
    # Phase 1: "Home/Away No Bet" is DNB-shaped (one side + Draw, the
    # other side void) — the DNB family is priced from the Draw No Bet
    # market, so this is a map-only fix (mirrors the merge).
    if 'No Bet' in n: return 'draw_no_bet'
    if n == 'Handicap' and 'Asian Handicap' in d: return 'asian_handicap'
    if n == 'Handicap': return 'handicap_3way'
    if n == 'Over/Under': return 'totals'
    # Phase 1: the distinct "Asian Total" market is its own family
    # (mirrors the merge) — not the Over/Under whole lines, which
    # stay under totals.
    if 'Asian Total' in n: return 'asian_totals'
    if n in ('Home O/U','Away O/U'): return 'team_totals'
    if n == 'GG/NG': return 'btts'
    # Phase 1: "Draw Or GG/NG" is a draw-AND-BTTS joint — its own
    # family, not btts and not result_and_totals (the Or-arm below
    # would claim it). Must precede the Or-arm.
    if 'Draw Or GG' in n or 'Draw Or BTTS' in n: return 'draw_or_btts'
    # Phase 1: "Which Team To Score" is a BTTS proxy ("Both teams" is
    # the BTTS Yes) — mirrors the merge.
    if n == 'Which Team To Score': return 'btts'
    if n == '2nd Half - Total': return 'second_half_goals'
    if n.startswith('Excluded Goals') or n.startswith('Excluded Number of Goals'): return 'excluded_number_of_goals'
    # D-27: clean-sheet shapes file under the new family — before the
    # half arm (half clean sheets / win-to-nil) and before the D5
    # ' Or ' arm (Or-Any Clean Sheet), or they would file elsewhere.
    if 'Clean Sheet' in n or 'Win to Nil' in n or 'Win To Nil' in n: return 'clean_sheet'
    # D-27: half-scoped team totals file under team_totals — before
    # the half arm, which would otherwise claim them as 'halves'.
    if n in ('1st Half - Home O/U', '1st Half - Away O/U',
             '2nd Half - Home Team Total', '2nd Half - Away Team Total'): return 'team_totals'
    # Phase 1: player markets route here, before any other arm can
    # swallow them — "Player to score in both halves" used to land in
    # both_halves, "Player 1st half shots on target" in halves
    # (mirrors the merge). Goalscorer markets file under
    # anytime_goalscorer; every other player prop stays cut.
    if 'Player' in n:
        if 'Score' in n or 'Goals' in n or 'Goalscorer' in n:
            return 'anytime_goalscorer'
        return 'cards_shots_fouls_offsides'
    if 'Goalscorer' in n or n.startswith('First to Score'): return 'anytime_goalscorer'
    if n.startswith('Both Halves'): return 'both_halves'
    # Phase 1: team/match Shots on Target is its own family — placed
    # before the halves arm, which used to swallow the 1st-half SoT
    # markets (mirrors the merge). Player SoT was routed to the cut
    # family by the player arm above.
    if 'Shots on Target' in n: return 'shots_on_target'
    # Phase 1: half-split bookings/cards markets are cut, not halves
    # (mirrors the merge's halves-arm guard).
    if n.startswith(('1st Half', '2nd Half')) and any(t in n for t in ('Booking', 'Card')):
        return 'cards_shots_fouls_offsides'
    if n.startswith(('1st Half','2nd Half')) or 'Either Half' in n or 'Both Halves' in n and 'To Win' in n or 'To Score In Both Halves' in n:
        return 'halves' if 'Both Halves' not in n or 'To Win' in n or 'To Score' in n else 'both_halves'
    if 'To Score In Both Halves' in n or 'To Win Both Halves' in n: return 'halves'
    if '&' in n: return 'result_and_totals'
    # D5 fix (3 Dec 2026): the OR-markets ("Home/Away/Draw Team Or
    # Over/Under X.5", "Or GG", "Or Any Clean Sheet") are result-or-X
    # combos — they map to result_and_totals, never None.
    if ' Or ' in n and ('Over' in n or 'Under' in n or 'GG' in n or 'Clean Sheet' in n):
        return 'result_and_totals'
    if n.startswith('Goal Bounds'): return 'goal_bounds'
    if n == 'To Qualify': return 'to_qualify'
    if 'Corner' in n: return 'corners'
    # Phase 1: singular 'Card' added for parity with the merge's cut
    # catch-all ('Card' is a substring of 'Cards', so this changes no
    # current filing — it catches a singular "Card" market if offered).
    if any(t in n for t in ('Booking','Fouls','Shots','Offsides','Cards','Card')): return 'cards_shots_fouls_offsides'
    return None

def best_line_dict(c):
    """NE25: one evaluated family line as a structured record — the
    eligible (in-set, non-Under-direction) candidate with the highest
    combined score. This batch stores raw as a PERCENT and imp as a
    fraction; score_cand() has already set conf / value_edge /
    score_breakdown / combined on the candidate. None when there is no
    eligible line. The slip builder reads
    evaluated_families[<family>].best_line from this record (never the
    reason text) to source the three_odds slip."""
    if c is None:
        return None
    return {
        "market": c["market"], "market_id": str(c["market_id"]),
        "specifier": c["specifier"], "outcome": c["outcome"],
        "odds": c["odds"], "raw_prob": round(c["raw"], 1),
        "implied_prob": round(c["imp"] * 100, 1),
        "combined_score": round(c["combined"], 2),
        "confidence": c["conf"], "value_edge": c["value_edge"],
        # D-75 (F-283): the probability the confidence was computed
        # from (P(win) for DC/DNB, raw otherwise) — see score_cand.
        "conf_basis": c.get("conf_basis"),
        "raw_edge": round(c["edge"], 1),
        "score_breakdown": c["score_breakdown"],
    }


def find_markets(p, name, desc_pred=None):
    out = []
    # No-market guard (5 Dec 2026): tolerate a missing/empty markets
    # list — every caller handles an empty result (see line ~287).
    for m in (p.get('markets') or []):
        if m['name'] != name: continue
        if desc_pred and not desc_pred(m['desc']): continue
        out.append(m)
    return out

def _is_live(odds):
    """Dead-odds guard (5 Dec 2026): a price is live only when it is a
    number > 1.0. Bookie emits 0.0 (suspended/placeholder) and 1.0
    lines; neither is a price and neither may enter a de-vig or a
    candidate. None is dead too."""
    return odds is not None and odds > 1.0

def margin_removed(outcomes):
    """v4 (NE1): delegates to goat_scoring — the one margin-removal
    definition in the engine (adjudication defect 2). Same return
    shape ({outcome: margin-removed prob}, booksum).
    Dead-odds guard (5 Dec 2026): dead outcomes (odds <= 1.0 or
    None) are EXCLUDED from the de-vig input — a suspended line is
    not a live price. The returned dict therefore contains live
    outcomes only; callers must not index a dead outcome out of it
    (every pricing loop skips dead outcomes before any margin call)."""
    keys = [k for k in outcomes.keys() if _is_live(outcomes[k])]
    if not keys:
        return {}, 0.0
    probs, s = gs.margin_removed_implied([outcomes[k] for k in keys])
    return dict(zip(keys, probs)), s


def _gb_range_keys(outcome):
    """Exact-total keys covered by a Goal Bounds range outcome.
    v4 (NE1): delegates to goat_scoring (single definition)."""
    return gs.goal_bounds_range_keys(outcome)


def _gb_imp(outcomes, outcome):
    """Goal Bounds range implied prob via the exact-total partition
    (v4 / adjudication defect 2): ranges overlap, so de-vigging over
    the market's own odds double-counts the margin. FIX 1 (6 Dec 2026):
    the partition is read off the market itself (gs.book_range_prob),
    so team markets ('Goal Bounds - Home' / '- Away', partition
    0,1,2,3+) de-vig over their own partition instead of falling back
    to raw 1/odds as the old match-only 6-key check made them do —
    otherwise the model prob (de-vigged) and the implied
    (margin-loaded) would disagree by the full book margin on every
    team range. Falls back to raw 1/odds only when no complete
    partition is offered. A dead exact-total leg breaks the partition
    (the helper returns None) — fall back exactly like the missing-key
    case, never de-vig over a dead price."""
    val = gs.book_range_prob(outcomes, outcome)
    if val is not None:
        return val
    return 1.0 / outcomes[outcome]

def invert_over(p_target, line):
    """find total lambda with P(total>line)=p_target (Poisson)."""
    lo, hi = 0.05, 8.0
    for _ in range(60):
        mid = (lo+hi)/2
        if p_over(mid, line)[0] < p_target: lo = mid
        else: hi = mid
    return (lo+hi)/2

def solve_ratio(lam_tot, ph_t, pa_t):
    best, bestr = 1e9, 1.0
    for i in range(30, 301):
        r = i/100.0
        lh = lam_tot*r/(1+r); la = lam_tot/(1+r)
        ph, pd, pa = p_1x2(lh, la)
        err = abs(ph-ph_t)+abs(pa-pa_t)
        if err < best: best, bestr = err, r
    return bestr

def clip(x, lo, hi): return max(lo, min(hi, x))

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


ALL_CANDS = {}
VERDICTS = []

for eid in ORDER:
    p = P[eid]
    home, away = p['home'], p['away']
    # 5 Dec 2026 (gate fix): a fixture with no baked preview entry must
    # not crash — neutral preview data (0 previews, neutral news 50, no
    # xG), never an invented note. The live drivers carry 5 Dec previews;
    # the golden check runs them on the 2 Dec folder.
    pv_n, news, pv_xg, pv_note = PV.get(eid, (0, 50, None, 'No preview entry for this fixture; previews_found=0 recorded; preview-dependent facts are Not publicly available for this fixture.'))
    # RSS news (Slice C): adjust the preview-only News value per the
    # contract (lift 50 -> 70 only on supports_recommendation, cap at
    # 40 on conflicts, zero rows = unchanged). _rss_note is appended
    # to the rationale below; pv_note itself is NOT mutated here —
    # the data-score injury check later in this loop reads pv_note by substring.
    news, _rss_note = rss_adjust_news(news, (ENR.get(eid) or {}).get("news") or {})
    # ---- 1X2 margin-removed ----
    # No-market guard (5 Dec 2026): a packet with no 1X2 market (empty
    # markets list) must NOT crash — m1 is None, the book probs stay
    # None, and the fixture falls through to the NO_BET (data_void)
    # verdict below via the empty-candidates path. Pricing is unchanged
    # whenever a 1X2 market exists.
    _m1 = find_markets(p, '1X2')
    m1 = _m1[0] if _m1 else None
    # Dead-odds guard (5 Dec 2026): a 1X2 market with any dead leg
    # (odds <= 1.0) is suspended, not a live price — de-vigging the
    # live subset would misstate the book blend, so treat it exactly
    # like no 1X2 market (model-only fallback below).
    if m1 is not None and any(not _is_live(o) for o in m1['outcomes'].values()):
        m1 = None
    if m1 is not None:
        ti, marg = margin_removed(m1['outcomes'])
        ph_b, pd_b, pa_b = ti['Home'], ti['Draw'], ti['Away']
    else:
        ti = None
        ph_b = pd_b = pa_b = None
    # ---- total lambda from OU ----
    lam_tot_book = None; ou_line_used = None
    for line in (2.5, 1.5, 3.5):
        ms = find_markets(p, 'Over/Under')
        for m in ms:
            # Dead-odds guard (5 Dec 2026): the line is usable only
            # when BOTH legs are live prices.
            if (f'Over {line}' in m['outcomes'] and f'Under {line}' in m['outcomes']
                    and _is_live(m['outcomes'][f'Over {line}'])
                    and _is_live(m['outcomes'][f'Under {line}'])):
                t2, _ = margin_removed(m['outcomes'])
                lam_tot_book = invert_over(t2[f'Over {line}'], line)
                ou_line_used = line
                break
        if lam_tot_book: break
    # ---- data lambda from halves + season ga ----
    hh, ha = p.get('halves_home') or {}, p.get('halves_away') or {}
    lam_data = None
    if hh.get('matches', 0) >= 5 and ha.get('matches', 0) >= 5:
        gf_h = (hh['avg_1h_goals_for'] or 0) + (hh['avg_2h_goals_for'] or 0)
        gf_a = (ha['avg_1h_goals_for'] or 0) + (ha['avg_2h_goals_for'] or 0)
        ga_h = home.get('ga'); ga_a = away.get('ga')
        lh_d = 0.5*gf_h + (0.5*ga_a if ga_a is not None else 0.5*gf_h)
        la_d = 0.5*gf_a + (0.5*ga_h if ga_h is not None else 0.5*gf_a)
        lam_data = (lh_d, la_d)
    # ---- blend ----
    # No-book-1X2 fallback (5 Dec 2026): when the packet has no 1X2
    # market ph_b is None and solve_ratio cannot run — split the book
    # total evenly (r=1.0). Only reachable when m1 is None.
    if lam_data and lam_tot_book:
        r = solve_ratio(lam_tot_book, ph_b, pa_b) if ph_b is not None else 1.0
        lh_b = lam_tot_book*r/(1+r); la_b = lam_tot_book/(1+r)
        lh = 0.6*lam_data[0] + 0.4*lh_b
        la = 0.6*lam_data[1] + 0.4*la_b
    elif lam_data:
        lh, la = lam_data
    elif lam_tot_book:
        r = solve_ratio(lam_tot_book, ph_b, pa_b) if ph_b is not None else 1.0
        lh = lam_tot_book*r/(1+r); la = lam_tot_book/(1+r)
    else:
        lh, la = 1.35, 1.25
    if pv_xg:
        lh = 0.7*lh + 0.3*pv_xg[0]
        la = 0.7*la + 0.3*pv_xg[1]
    lh = clip(lh, 0.3, 4.0); la = clip(la, 0.3, 4.0)
    lam_tot = lh + la
    # ---- half lambdas ----
    # D25/A-fix (3 Dec 2026): half shares come from the shared
    # halves_rate_shrunk (k=6 prior, n<3 quarantined to the season
    # rate) applied to each half rate — the old half_share returned the
    # observed share only for matches>=5 and the constant 0.44 below
    # that, using no halves signal at all on thin fixtures.
    def half_share(hh, team_lam):
        n = hh.get('matches', 0) or 0
        a = hh.get('avg_1h_goals_for'); b = hh.get('avg_2h_goals_for')
        s1 = (gp.halves_rate_shrunk(a, n, team_lam * 0.44)[0]
              if isinstance(a, (int, float)) else team_lam * 0.44)
        s2 = (gp.halves_rate_shrunk(b, n, team_lam * 0.56)[0]
              if isinstance(b, (int, float)) else team_lam * 0.56)
        return s1 / (s1 + s2) if (s1 + s2) > 0 else 0.44
    s_h1 = half_share(hh, lh)
    s_a1 = half_share(ha, la)
    lh1, lh2 = lh*s_h1, lh*(1-s_h1)
    la1, la2 = la*s_a1, la*(1-s_a1)
    l1, l2 = lh1+la1, lh2+la2
    halves_quarantined = min(hh.get('matches', 0) or 0, ha.get('matches', 0) or 0) < 3
    # ---- blended 1X2 ----
    ph_p, pd_p, pa_p = p_1x2(lh, la)
    # F6: when the flag is on, the model 1X2 comes from the fitted
    # Dixon-Coles grid (pooled rho — batch 6 holds no division) instead
    # of the inline independent Poisson. Lambdas are unchanged here:
    # batch 6 holds no fd block (its packets carry football_data=None),
    # so the lambda substitution is a follow-up once fd is loaded into
    # its packets; the F3-verified exact joint grid below is untouched.
    if _il.is_enabled():
        _mp = _il.model_probabilities(lh, la, _il.rho_for(None)[0])
        ph_p, pd_p, pa_p = _mp["p_home"], _mp["p_draw"], _mp["p_away"]
    if ph_b is not None:
        ph = 0.5*ph_p + 0.5*ph_b
        pd = 0.5*pd_p + 0.5*pd_b
        pa = 0.5*pa_p + 0.5*pa_b
    else:
        # No book 1X2 (no-market guard): pure model probabilities,
        # no book blend. Only reachable when m1 is None.
        ph, pd, pa = ph_p, pd_p, pa_p
    s = ph+pd+pa; ph, pd, pa = ph/s, pd/s, pa/s
    # F-225: AH is priced off the BLENDED basis, not the pure grid.
    # Re-solve the Poisson split whose 1X2 best matches the blended
    # triple at the same total; the AH margin distribution below is
    # built from these lambdas. When no grid reproduces the blend
    # within tolerance, AH is not priced on this fixture at all (the
    # pure grid is what let Al Sadd claim P(home win) 53.6% +
    # P(away not-lose) 62.7% = 116.3%).
    ah_lh, ah_la, ah_dev = gp.resolve_blended_lambdas(ph, pd, pa, lam_tot)
    ah_ok = ah_dev <= gp.AH_BLEND_TOLERANCE
    ah_note = ("AH priced off the blended-basis re-solve (λ %.2f–%.2f, invariant dev %.1f pts)."
               % (ah_lh, ah_la, ah_dev * 100) if ah_ok else
               "AH NOT priced: blended 1X2 cannot be inverted to a Poisson grid within %.0f pts "
               "(dev %.1f pts) — no AH line on this fixture."
               % (gp.AH_BLEND_TOLERANCE * 100, ah_dev * 100))
    # ---- weather penalty ----
    w = p.get('weather') or {}
    wx_pen = 0
    if w:
        if (w.get('precipitation_mm') or 0) > 5 or (w.get('wind_speed_kmh') or 0) > 30:
            wx_pen = 3
    # ---- data score ----
    data = 0
    if pv_xg: data += 25
    if home.get('elo') is not None or away.get('elo') is not None: data += 15
    if w: data += 10
    if hh.get('matches', 0) >= 5 and ha.get('matches', 0) >= 5: data += 25
    data += 15 if pv_n >= 5 else (5 if pv_n >= 1 else 0)
    if home.get('inj') or away.get('inj') or 'injured' in pv_note or 'missing' in pv_note or 'out' in pv_note:
        data += 10
    data = min(100, data)
    thin = data < 40
    # ---- corners ----
    ng_h, ng_a = p.get('ng_home') or {}, p.get('ng_away') or {}
    corn = {}
    if ng_h.get('corners') and ng_a.get('corners'):
        ch = ng_h['corners']; ca = ng_a['corners']
        # F3 (rule 23): quarantined when either team's corner sample is
        # < 3 matches. The packet carries the raw rates + n; batch6 used
        # to recompute its own lambda with no n-check, so the n=1 Real
        # Zaragoza pick slipped through. An unknown n (None) also
        # quarantines — fail closed, never price on an unknown sample.
        n_corn = min(ch.get('n') or 0, ca.get('n') or 0)
        if n_corn >= gs.CORNER_MIN_SAMPLE:
            prior = ((ng_h.get('combined_expected_corners') or 11) + (ng_a.get('combined_expected_corners') or 11)) / 4.0
            lam_ch = 0.7*(0.5*(ch['for'] + ca['against'])) + 0.3*prior
            lam_ca = 0.7*(0.5*(ca['for'] + ch['against'])) + 0.3*prior
            # F1: move the split by the empirical home advantage; the
            # total is unchanged.
            lam_ch, lam_ca = gs.corner_venue_adjust(lam_ch, lam_ca)
            corn = {'home': lam_ch, 'away': lam_ca, 'total': lam_ch + lam_ca}
    # ---- shots on target (Phase 1) ----
    # Same shape as the corners block above: the packet carries
    # shots_on_target {for, against, n} per side. Same n>=3 gate
    # (rule 23); shrunk with weight n/(n+5) toward the league mean
    # per team — the enrichment's league_mean_prior where the packet
    # carries it, else 4.5 (midpoint of the 10 Dec league range
    # 7.35-10.63 per match, i.e. 3.7-5.3 per team). No venue
    # adjustment and no confidence discount — neither has been
    # measured for SoT.
    sot = {}
    if ng_h.get('shots_on_target') and ng_a.get('shots_on_target'):
        sh = ng_h['shots_on_target']; sa = ng_a['shots_on_target']
        n_sot = min(sh.get('n') or 0, sa.get('n') or 0)
        if n_sot >= 3:
            _prior = 4.5
            try:
                _ngr = (ENR.get(eid) or {}).get('non_goal_rates') or {}
                _priors = [((_ngr.get(side) or {}).get('shots_on_target') or {}).get('league_mean_prior')
                           for side in ('home', 'away')]
                _priors = [v for v in _priors if isinstance(v, (int, float))]
                if _priors: _prior = sum(_priors) / len(_priors)
            except (KeyError, TypeError, AttributeError):
                pass
            _w = n_sot / (n_sot + 5.0)
            lam_sh = _w * (0.5 * (sh['for'] + sa['against'])) + (1 - _w) * _prior
            lam_sa = _w * (0.5 * (sa['for'] + sh['against'])) + (1 - _w) * _prior
            sot = {'home': lam_sh, 'away': lam_sa, 'total': lam_sh + lam_sa}
    # ---- candidate assembly ----
    cands = []  # dicts: fam, market(name), market_id, spec, outcome, odds, imp, raw, edge, ev, under, lowvar_set, label
    def add(fam, m, outcome, raw, edge, ev=False, under=False, inset=True, extra=None, overlap=False):
        if outcome not in m['outcomes']: return
        odds = m['outcomes'][outcome]
        if odds is None or odds <= 1.0: return
        # v4 / adjudication defect 2: overlap outcomes are NOT priced
        # at raw 1/odds. DC outcomes de-vig by sum/2 (they sum to 2);
        # the DNB pair partitions (plain de-vig); Goal Bounds ranges
        # de-vig over the exact-total partition (_gb_imp); DC-combo
        # markets (overlap=True) de-vig by sum/2 — each result is
        # counted twice. margin_removed_implied is the one definition.
        # Non-EV edge is recomputed here from the corrected imp, so
        # imp and edge can never disagree (the caller's edge was built
        # on the old imp); EV edge is the caller's rule-25 edge.
        if fam == 'goal_bounds':
            imp = _gb_imp(m['outcomes'], outcome)
        elif fam == 'excluded_number_of_goals':
            # FIX 5 Dec 2026 (Slice 5 Part A, gs): Excluded outcomes
            # overlap, so the implied de-vigs by sum/(K-1) via the
            # shared gs.margin_removed_implied_for_market — NOT the
            # partition de-vig below (a 1.03 shot showed 18.7% implied
            # instead of 88.8% and carried a phantom +53pt edge).
            # None = dead odds in the market: skip the candidate.
            imp = gs.margin_removed_implied_for_market(m, outcome)
            if imp is None: return
        elif fam == 'draw_no_bet':
            # DNB partitions (plain de-vig). DNB must be checked BEFORE
            # the overlap branch: the old order let the DNB call's
            # overlap=True fall through to the sum/2 de-vig, so imp was
            # recorded >100% on 17/61 DNB best-lines (max 186.0).
            # overlap=True is DC-only (and the genuinely overlapping
            # totals/BTTS multi-line markets that pass it explicitly).
            # Dead-odds guard (5 Dec 2026): de-vig over the LIVE
            # outcomes only — a dead leg in the pair must never enter
            # margin_removed_implied (it raises on odds <= 1.0).
            live = [(k, v) for k, v in m['outcomes'].items() if _is_live(v)]
            imp = gs.margin_removed_implied_for_outcome(
                [v for _, v in live],
                [k for k, _ in live].index(outcome))
        elif fam == 'double_chance' or overlap:
            # Dead-odds guard (5 Dec 2026): same live-only de-vig.
            live = [(k, v) for k, v in m['outcomes'].items() if _is_live(v)]
            imp = gs.margin_removed_implied_for_outcome(
                [v for _, v in live],
                [k for k, _ in live].index(outcome), overlap=True)
        else:
            tim, _ = margin_removed(m['outcomes'])
            imp = tim[outcome]
        if not ev:
            edge = (raw - imp) * 100
        c = {'family': fam, 'market': m['name'], 'market_id': m['id'],
             'specifier': spec_for(m, outcome), 'outcome': outcome, 'odds': odds,
             'imp': imp, 'raw': raw*100.0, 'edge': edge, 'ev': ev,
             'under': under, 'inset': inset}
        if extra: c.update(extra)
        cands.append(c)
    def score_cand(c):
        # NE28 (F4): the thin-data -5 lives in exactly one place —
        # goat_scoring.confidence_from_raw — called here with thin=...;
        # never subtract 5 inline. Band gap, corner -4 and the weather
        # penalty (wx_pen) go through the same call.
        # FIX 5 Dec 2026 (§2(c)): for the EV families (DC, DNB) the
        # Confidence basis is P(win) of the favoured side — DC via
        # c['p_win_side'] (set at pricing time), DNB via c['p_win'] —
        # NOT the union/push-adjusted probability (c['raw']). DNB's own
        # probability (raw, push-adjusted per rule 25) and the EV edge
        # are unchanged; only the confidence basis changes. The
        # discount for the calibrated EV edge is the total actually
        # applied to THAT confidence basis.
        if c.get('p_win_side') is not None:
            # DC (full-time) and 2nd Half DC: P(win) of the favoured
            # side — the 2nd-half win prob for H2DC.
            conf_raw = c['p_win_side'] * 100.0
        elif c['family'] == 'draw_no_bet':
            conf_raw = c['p_win'] * 100.0
        else:
            conf_raw = c['raw']
        conf = gs.confidence_from_raw(
            conf_raw, c['imp'] * 100,
            corner=(c['family'] == 'corners'),
            extra_discount_pts=wx_pen + c.get('conf_extra', 0.0),
            thin=thin)
        conf = max(1.0, conf)
        # v4 (NE1): value_edge is the CALIBRATED edge — one definition
        # (adjudication defect 3). Non-EV: confidence - margin-removed
        # implied. EV (DNB/DC only in this batch): the EV edge with the
        # band-discounted win probability (rule 25: never the not-lose
        # edge). Discount = the total actually applied to the
        # confidence (band + corners -4 + thin -5 + weather), applied once.
        if c['ev']:
            discount = conf_raw - conf
            if c['family'] == 'draw_no_bet':
                ce = gs.calibrated_ev_edge(c['p_win'], c['odds'], discount,
                                          p_draw=c['p_draw'], kind='dnb')
            elif c['family'] == 'asian_handicap':
                # AH (D1 fix): the calibrated EV edge from the cover win
                # probability with the push held fixed (kind 'ah').
                ce = gs.calibrated_ev_edge(c['p_win'], c['odds'], discount,
                                          p_push=c.get('p_push', 0.0), kind='ah')
            else:  # double_chance: c['raw'] is P(DC outcome) in points
                ce = gs.calibrated_ev_edge(c['raw'] / 100.0, c['odds'],
                                          discount, kind='dc')
        else:
            ce = gs.calibrated_edge(conf, c['imp'] * 100)
        ve = round(ce, 1)
        # FIX 5 Dec 2026 (§2(b)): LowVar is estimate-uncertainty from
        # the engine/market lambda disagreement (lam_tot is the blended
        # engine total lambda, lam_tot_book the book-implied one). The
        # raw_pct argument is only the legacy fallback basis when fewer
        # than two lambdas are available: pass conf_raw (P(win) for
        # DC/DNB, §2(c)) as batch4/batch5 do, not c['raw'] (the DC
        # union / DNB push-adjusted probability).
        sb, tot = score(ce, conf, data, conf_raw, news,
                        engine_lam=lam_tot, market_lam=lam_tot_book, thin=thin)
        c['conf'] = round(conf); c['value_edge'] = ve; c['score_breakdown'] = sb; c['combined'] = tot
        # D-75 (F-283): record the probability the confidence was
        # computed from (conf_raw: P(win) for DC/DNB, raw otherwise),
        # so the evidence audit can re-derive the confidence.
        c['conf_basis'] = round(conf_raw, 1)
        return c
    # 1X2 (home/away only in set; draw priced) — skipped when the
    # packet has no 1X2 market (no-market guard: m1 is None).
    if m1 is not None:
        add('1x2', m1, 'Home', ph, (ph - ti['Home'])*100, inset=True)
        add('1x2', m1, 'Away', pa, (pa - ti['Away'])*100, inset=True)
        add('1x2', m1, 'Draw', pd, (pd - ti['Draw'])*100, inset=_dr.draw_eligible(ph, pd, pa))
    # Double Chance
    for m in find_markets(p, 'Double Chance'):
        # Dead-odds guard (5 Dec 2026): the old `t, _ =
        # margin_removed(...)` line was dead (t unused) and crashed on
        # a dead DC leg — removed; add() de-vigs live-only itself.
        # FIX 5 Dec 2026 (§2(c)): p_win_side is P(win) of the favoured
        # side — the Confidence basis for DC (the union stays the
        # recorded raw prob and the EV edge basis).
        for oc, pr, pwside in (('Home or Draw', ph+pd, ph), ('Draw or Away', pa+pd, pa),
                               ('Home or Away', 1-pd, max(ph, pa))):
            if oc in m['outcomes']:
                fair = 1.0/pr
                add('double_chance', m, oc, pr, pr*(m['outcomes'][oc]-fair)*100, ev=True, overlap=True,
                    extra={'p_win_side': pwside})
    # DNB. NE28 (F3): the DNB chance is the PUSH-ADJUSTED win
    # probability p_win/(1-p_draw) (rule 25) — never P(not lose) =
    # p_win+p_draw, which the old `pr` recorded as raw. The EV edge
    # still uses P(win) (`pw`) as the win prob; the `p_win` extra
    # carries it for the calibrated EV edge.
    for m in find_markets(p, 'Draw No Bet'):
        for oc, pr, pw in (('Home', ph/(1-pd) if pd < 1 else ph, ph),
                           ('Away', pa/(1-pd) if pd < 1 else pa, pa)):
            if oc in m['outcomes']:
                fair = (1-pd)/pw
                add('draw_no_bet', m, oc, pr, pw*(m['outcomes'][oc]-fair)*100, ev=True,
                    extra={'p_win': pw, 'p_draw': pd})
    # AH (F-225: priced off the blended-basis margin distribution;
    # md_ah is None when the blend cannot be inverted within tolerance,
    # and then no AH line is priced on this fixture at all).
    md_ah = margin_dist(ah_lh, ah_la) if ah_ok else None
    for m in (find_markets(p, 'Handicap') if md_ah is not None else []):
        if 'Asian Handicap' not in m['desc']: continue
        try: hcp = float(m['desc'].split('Asian Handicap', 1)[1].strip())
        except ValueError: continue
        # D1 fix (3 Dec 2026): the book's outcome keys carry the line
        # ("Home (-0.5)" / "Away (+0.5)") — bare "Home"/"Away" never
        # occur, so the old loop skipped every AH market. Match by side
        # prefix and record the FULL outcome key (the merge's
        # find_market_entry binds on it). AH is an EV family here now
        # (it was priced non-EV, edge = raw-implied): the edge is the
        # rule-25 EV edge P(cover) x (odds - 1/value), with p_win/push
        # carried for the calibrated edge and the verifier's AH EV
        # recompute.
        for oc in list(m['outcomes'].keys()):
            if oc.startswith('Home'): side = 'Home'
            elif oc.startswith('Away'): side = 'Away'
            else: continue
            if side == 'Home':
                pw = sum(v for m_, v in md_ah.items() if m_ + hcp > 0)
                side_fav = ph >= pa
            else:
                pw = sum(v for m_, v in md_ah.items() if m_ + hcp < 0)
                side_fav = pa > ph
            pp = sum(v for m_, v in md_ah.items() if abs(m_ + hcp) < 1e-9)
            val = pw + 0.5 * pp
            fair = 1.0 / val if val > 0 else 999
            edge = pw * (m['outcomes'][oc] - fair) * 100
            # inset: underdog +1.0/+1.5, or dominant-team (favourite) lines
            is_underdog_line = (side == 'Home' and hcp >= 1.0) or (side == 'Away' and hcp <= -1.0)
            inset = is_underdog_line or side_fav
            add('asian_handicap', m, oc, val, edge, ev=True, inset=inset,
                extra={'p_win': pw, 'p_draw': pd, 'p_push': pp})
    # Totals
    for m in find_markets(p, 'Over/Under'):
        for oc in list(m['outcomes'].keys()):
            mm = re.match(r'(Over|Under)\s+(\d+(?:\.\d+)?)', oc)
            if not mm: continue
            # Dead-odds guard (5 Dec 2026): skip the dead outcome
            # before any add()/margin call for it.
            if not _is_live(m['outcomes'][oc]): continue
            line = float(mm.group(2)); over = mm.group(1) == 'Over'
            win, push = p_over(lam_tot, line)
            val = win + 0.5*push if over else (1 - win - push) + 0.5*push
            inset = over and line in (1.5, 2.0, 2.5, 3.0)
            add('totals', m, oc, val, (val - margin_removed(m['outcomes'])[0][oc])*100,
                under=not over, inset=inset)
    # Asian Totals (Phase 1): the DISTINCT "Asian Total" market —
    # not the Over/Under lines above (those stay under totals).
    # Over 1.5/2.5 only, like batches 1-3. Flag-gated; no such market
    # was offered on 9+10 Dec.
    if gs.phase1_new_families_enabled():
        for m in find_markets(p, 'Asian Total'):
            for oc in list(m['outcomes'].keys()):
                mm = re.match(r'(Over|Under)\s+(\d+(?:\.\d+)?)', oc)
                if not mm: continue
                if not _is_live(m['outcomes'][oc]): continue
                line = float(mm.group(2)); over = mm.group(1) == 'Over'
                if not over: continue
                if line not in (1.5, 2.5): continue
                win, push = p_over(lam_tot, line)
                val = win + 0.5*push
                add('asian_totals', m, oc, val, (val - margin_removed(m['outcomes'])[0][oc])*100,
                    inset=True)
    # Team totals — RESTORED Amendment A2 (5 Dec 2026): a kept family.
    for nm, lamx in (('Home O/U', lh), ('Away O/U', la)):
        for m in find_markets(p, nm):
            for oc in list(m['outcomes'].keys()):
                mm = re.match(r'(Over|Under)\s+(\d+(?:\.\d+)?)', oc)
                if not mm: continue
                # Dead-odds guard (5 Dec 2026): skip the dead outcome
                # before any add()/margin call for it.
                if not _is_live(m['outcomes'][oc]): continue
                line = float(mm.group(2)); over = mm.group(1) == 'Over'
                win, push = p_over(lamx, line)
                val = win + 0.5*push if over else (1 - win - push) + 0.5*push
                inset = over and line in (0.5, 1.5)
                add('team_totals', m, oc, val, (val - margin_removed(m['outcomes'])[0][oc])*100,
                    under=not over, inset=inset)
    # Half-scoped team totals — D-27: the half-twin of the loop above,
    # same lines (Over and Under; Under-direction recorded, never
    # selected). Flag-gated.
    if gs.d27_new_markets_enabled():
        for nm, lamx in (('1st Half - Home O/U', lh1), ('1st Half - Away O/U', la1),
                         ('2nd Half - Home Team Total', lh2), ('2nd Half - Away Team Total', la2)):
            for m in find_markets(p, nm):
                for oc in list(m['outcomes'].keys()):
                    mm = re.match(r'(Over|Under)\s+(\d+(?:\.\d+)?)', oc)
                    if not mm: continue
                    # Dead-odds guard (5 Dec 2026).
                    if not _is_live(m['outcomes'][oc]): continue
                    line = float(mm.group(2)); over = mm.group(1) == 'Over'
                    win, push = p_over(lamx, line)
                    val = win + 0.5*push if over else (1 - win - push) + 0.5*push
                    inset = over and line in (0.5, 1.5)
                    add('team_totals', m, oc, val, (val - margin_removed(m['outcomes'])[0][oc])*100,
                        under=not over, inset=inset)
    # BTTS — RESTORED Amendment A2 (5 Dec 2026): a kept family.
    for m in find_markets(p, 'GG/NG'):
        btts_p = (1-pois(lh, 0))*(1-pois(la, 0))
        # Dead-odds guard (5 Dec 2026): price each leg only when live
        # — the margin expression is evaluated before add()'s guard.
        if _is_live(m['outcomes'].get('Yes')):
            add('btts', m, 'Yes', btts_p, (btts_p - margin_removed(m['outcomes'])[0]['Yes'])*100, inset=True)
        if _is_live(m['outcomes'].get('No')):
            add('btts', m, 'No', 1-btts_p, ((1-btts_p) - margin_removed(m['outcomes'])[0]['No'])*100, under=True, inset=False)
    # Draw-or-BTTS (Phase 1): "Draw Or GG/NG", Yes only. P(Yes) =
    # P(draw) + P(BTTS) - P(draw AND BTTS), from the one exact Poisson
    # grid — never the independence shortcut. Flag-gated.
    if gs.phase1_new_families_enabled():
        for m in find_markets(p, 'Draw Or GG/NG'):
            if not _is_live(m['outcomes'].get('Yes')) or not _is_live(m['outcomes'].get('No')): continue
            p_btts = (1-pois(lh, 0))*(1-pois(la, 0))
            p_both = sum(pois(lh, k)*pois(la, k) for k in range(1, 13))
            p_yes = pd + p_btts - p_both
            add('draw_or_btts', m, 'Yes', p_yes, (p_yes - margin_removed(m['outcomes'])[0]['Yes'])*100, inset=True)
    # Both Halves (D-18, 10 Dec 2026): the ONLY rate is the measured one
    # — the mean of the two teams' empirical rates of 2+-goal halves,
    # counted from half-time scores (goal-timing halves last-10 counts,
    # both sides n>=5; batch 6 holds no football-data block). When no
    # rate exists the market is UNAVAILABLE — no candidate, "Not publicly
    # available" — never priced from the Poisson total, which is how 22
    # picks were made on a rate that was never computed. The Yes side
    # stays Under-direction (banned by rule 17); it is priced from the
    # measured complement (1 - p_no), never selected.
    _bh6 = gp.measured_both_halves_no_rate(
        (ENR.get(eid) or {}).get("goal_timing_halves", {}))
    for m in find_markets(p, 'Both Halves Under X.5'):
        line = float(m['desc'].rsplit(' ', 1)[-1])
        if _bh6 is None:
            continue
        p_u15_no, _nh, _na, _src = _bh6
        p_u15_yes = 1 - p_u15_no
        if _is_live(m['outcomes'].get('No')):
            add('both_halves', m, 'No', p_u15_no, (p_u15_no - margin_removed(m['outcomes'])[0]['No'])*100, inset=True,
                extra={'bh_rate': round(p_u15_no, 4), 'bh_n_home': _nh, 'bh_n_away': _na, 'bh_source': _src})
        if _is_live(m['outcomes'].get('Yes')):
            add('both_halves', m, 'Yes', p_u15_yes, (p_u15_yes - margin_removed(m['outcomes'])[0]['Yes'])*100, under=True, inset=False)
    for m in find_markets(p, 'Both Halves Over X.5'):
        line = float(m['desc'].rsplit(' ', 1)[-1])
        p_o = (1-pois(l1, 0)-pois(l1, 1)) * (1-pois(l2, 0)-pois(l2, 1)) if line == 1.5 else None
        if p_o is not None:
            if _is_live(m['outcomes'].get('Yes')):
                add('both_halves', m, 'Yes', p_o, (p_o - margin_removed(m['outcomes'])[0]['Yes'])*100, inset=False)
            if _is_live(m['outcomes'].get('No')):
                add('both_halves', m, 'No', 1-p_o, ((1-p_o) - margin_removed(m['outcomes'])[0]['No'])*100, under=True, inset=False)
    for m in find_markets(p, 'Both Halves Over 0.5'):
        p_bh = (1-pois(l1, 0)) * (1-pois(l2, 0))
        if _is_live(m['outcomes'].get('Yes')):
            add('both_halves', m, 'Yes', p_bh, (p_bh - margin_removed(m['outcomes'])[0]['Yes'])*100, inset=True)
        if _is_live(m['outcomes'].get('No')):
            add('both_halves', m, 'No', 1-p_bh, ((1-p_bh) - margin_removed(m['outcomes'])[0]['No'])*100, under=True, inset=False)
    # Halves: 1H/2H totals + WEH + win/score both halves
    def p_half_win(lhx, lax):
        g = grid(lhx, lax)
        return sum(g[h][a] for h in range(9) for a in range(9) if h > a)
    pwh1, pwa1 = p_half_win(lh1, la1), p_half_win(la1, lh1)
    pwh2, pwa2 = p_half_win(lh2, la2), p_half_win(la2, lh2)
    # Halves totals — Amendments A2/A3 (5 Dec 2026): H1 Over 0.5 stays
    # CUT (family "halves": only Over 1.5); H2 Over at EVERY line prices
    # under the NEW family "second_half_goals" (whole lines: value
    # incl. half-push, as the totals whole lines do).
    for nm, lx, fam in (('1st Half - Over/Under', l1, 'halves'), ('2nd Half - Total', l2, 'second_half_goals')):
        for m in find_markets(p, nm):
            for oc in list(m['outcomes'].keys()):
                mm = re.match(r'(Over|Under)\s+(\d+(?:\.\d+)?)', oc)
                if not mm: continue
                # Dead-odds guard (5 Dec 2026).
                if not _is_live(m['outcomes'][oc]): continue
                line = float(mm.group(2)); over = mm.group(1) == 'Over'
                # 16 Dec 2026: H1 Over 0.5 cut lifted, competes on merit.
                win, push = p_over(lx, line)
                val = win + 0.5*push if over else (1 - win - push) + 0.5*push
                inset = over and line in (0.5, 1.0, 1.5, 2.0)
                add(fam, m, oc, val, (val - margin_removed(m['outcomes'])[0][oc])*100,
                    under=not over, inset=inset)
    # Excluded Number of Goals — Amendment A3 (5 Dec 2026): the 17th
    # family, one canonical key for all four variants. Live market
    # name is "Excluded Goals" (alias "Excluded Number of Goals").
    # FIX 1 (6 Dec 2026, family-dominance bug): priced off the BOOK's
    # de-vigged exact-total distribution, NOT the Poisson scoreline
    # matrix — the thin-tailed Poisson overstates P(total != 0) by
    # ~2.6pts on average (measured 6 Dec: +2.64 all batch-6 fixtures,
    # +3.08 on the picked fixtures; the gap grows with lam). Each
    # variant takes its partition from
    # the corresponding totals market ('Goal Bounds' / '- Home' /
    # '- Away' / '- 1st Half'). A "5+"/"3+" outcome excludes N or
    # more: P(win) = P(goals < N). Fail-closed per variant: a variant
    # whose totals market offers no complete partition is simply not
    # a candidate — never invented, never Poisson.
    _GB_FOR_EXCLUDED = {'Excluded Goals': 'Goal Bounds',
                        'Excluded Goals - Home': 'Goal Bounds - Home',
                        'Excluded Goals - Away': 'Goal Bounds - Away',
                        'Excluded Goals - 1st Half': 'Goal Bounds - 1st Half'}
    _gb_m = {}
    for _nm in ('Excluded Goals', 'Excluded Goals - Home',
                'Excluded Goals - Away', 'Excluded Goals - 1st Half'):
        _g = find_markets(p, _GB_FOR_EXCLUDED[_nm])
        _gb_m[_nm] = _g[0]['outcomes'] if _g else None
    for _nm in ('Excluded Goals', 'Excluded Goals - Home',
                'Excluded Goals - Away', 'Excluded Goals - 1st Half'):
        for m in find_markets(p, _nm) or find_markets(p, _nm.replace('Excluded Goals', 'Excluded Number of Goals')):
            for oc in list(m['outcomes'].keys()):
                if not re.match(r'^\d+\+?$', oc): continue
                # Dead-odds guard (5 Dec 2026): skip the dead outcome
                # BEFORE the margin_removed() call in the add() edge
                # below (the guard in add() alone is too late — the
                # edge expression is evaluated first).
                if not _is_live(m['outcomes'][oc]): continue
                _p = gs.book_excluded_prob(_gb_m[_nm], oc)
                if _p is None:
                    continue
                add('excluded_number_of_goals', m, oc, _p, (_p - margin_removed(m['outcomes'])[0][oc])*100, inset=True)
    # Clean Sheet / Win to Nil — D-27 (10 Dec 2026): one family for
    # all clean-sheet shapes. Priced off the one exact Poisson grid
    # (same pattern as Draw-or-BTTS): P(team clean sheet) =
    # P(opponent goals = 0); P(win to nil) = P(win AND opponent 0);
    # P(Or Any Clean Sheet) = P(result) + P(any clean sheet) -
    # P(result AND any clean sheet). Yes only (like BTTS Yes only).
    # Flag-gated.
    if gs.d27_new_markets_enabled():
        _p_cs_h = pois(la, 0); _p_cs_a = pois(lh, 0)
        _p_any_cs = _p_cs_h + _p_cs_a - _p_cs_h * _p_cs_a
        _p_wtn_h = (1 - pois(lh, 0)) * _p_cs_h
        _p_wtn_a = _p_cs_a * (1 - pois(la, 0))
        _p_00 = pois(lh, 0) * pois(la, 0)
        _cs = (
            ('Home Team Clean Sheet', _p_cs_h),
            ('Away Team Clean Sheet', _p_cs_a),
            ('Home Team Win To Nil', _p_wtn_h),
            ('Away Team Win To Nil', _p_wtn_a),
            ('Home Or Any Clean Sheet', ph + _p_any_cs - _p_wtn_h),
            ('Away Or Any Clean Sheet', pa + _p_any_cs - _p_wtn_a),
            ('Draw Or Any Clean Sheet', pd + _p_any_cs - _p_00),
        )
        _p_cs_h1 = pois(la1, 0); _p_cs_a1 = pois(lh1, 0)
        _p_cs_h2 = pois(la2, 0); _p_cs_a2 = pois(lh2, 0)
        _cs_h = (
            ('1st Half - Home Clean Sheet', _p_cs_h1),
            ('1st Half - Away Clean Sheet', _p_cs_a1),
            ('2nd Half - Home Clean Sheet', _p_cs_h2),
            ('2nd Half - Away Clean Sheet', _p_cs_a2),
            ('HT Home to Win to Nil Yes/No', (1 - pois(lh1, 0)) * _p_cs_h1),
            ('HT Away to Win to Nil Yes/No', _p_cs_a1 * (1 - pois(la1, 0))),
            ('2nd Half Home to Win to Nil Y/N', (1 - pois(lh2, 0)) * _p_cs_h2),
            ('2nd Half Away to Win to Nil Y/N', _p_cs_a2 * (1 - pois(la2, 0))),
        )
        for _nm, _p in list(_cs) + list(_cs_h):
            for m in find_markets(p, _nm):
                if _is_live(m['outcomes'].get('Yes')):
                    add('clean_sheet', m, 'Yes', _p, (_p - margin_removed(m['outcomes'])[0]['Yes'])*100,
                        inset=True)
    for nm, pwh, pwa, pw_match in (('Home To Win Either Half', pwh1, pwh2, ph_p),
                                    ('Away To Win Either Half', pwa1, pwa2, pa_p)):
        for m in find_markets(p, nm):
            weh = 1 - (1-pwh)*(1-pwa)
            # Dead-odds guard (5 Dec 2026): the margin expression runs
            # before add()'s own guard, so check liveness first.
            if _is_live(m['outcomes'].get('Yes')):
                add('halves', m, 'Yes', weh, (weh - margin_removed(m['outcomes'])[0]['Yes'])*100,
                    inset=True, extra={'p_win_h1': round(pwh, 3), 'p_win_h2': round(pwa, 3),
                                       'p_win_match': round(pw_match, 3)})
    # 2nd Half Double Chance (FIX 5 Dec 2026, D-b/B2 — added in the
    # same landing as the H1/H2 Over 0.5 cut, so Halves 10 has legs to
    # book). Same lambda basis as Win Either Half: 2nd-half win
    # probabilities (pwh2/pwa2). EV method like full-time DC (overlap
    # outcomes); family "halves". p_win_side is the 2nd-half win prob
    # of the favoured side (§2(c) conf basis).
    for m in find_markets(p, '2nd Half - Double Chance'):
        pd2 = max(0.0, 1.0 - pwh2 - pwa2)
        for oc, pr, pwside in (('Home or Draw', 1 - pwa2, pwh2),
                               ('Home or Away', 1 - pd2, max(pwh2, pwa2)),
                               ('Draw or Away', 1 - pwh2, pwa2)):
            if oc in m['outcomes'] and _is_live(m['outcomes'][oc]):
                fair = 1.0 / pr if pr > 0 else 999
                add('halves', m, oc, pr, pr * (m['outcomes'][oc] - fair) * 100,
                    ev=True, overlap=True, inset=True,
                    extra={'p_win_side': pwside})
    # Half-scoped 1X2 — D-27: the half-twin of the full-match 1X2
    # block, off the half lambdas (de-vigged like full-match 1X2,
    # inset=True — the halves norm). Flag-gated.
    if gs.d27_new_markets_enabled():
        for nm, pwh, pwa in (('1st Half - 1X2', pwh1, pwa1), ('2nd Half - 1X2', pwh2, pwa2)):
            for m in find_markets(p, nm):
                pd_h = max(0.0, 1.0 - pwh - pwa)
                for oc, pr in (('Home', pwh), ('Draw', pd_h), ('Away', pwa)):
                    if oc in m['outcomes'] and _is_live(m['outcomes'][oc]):
                        add('halves', m, oc, pr, (pr - margin_removed(m['outcomes'])[0][oc])*100,
                            inset=True)
    # 1st Half Double Chance — D-27: the 1H twin of the 2H DC block
    # above (same EV method, same lambda basis). Flag-gated.
    if gs.d27_new_markets_enabled():
        for m in find_markets(p, '1st Half - Double Chance'):
            pd1 = max(0.0, 1.0 - pwh1 - pwa1)
            for oc, pr, pwside in (('Home or Draw', 1 - pwa1, pwh1),
                                   ('Home or Away', 1 - pd1, max(pwh1, pwa1)),
                                   ('Draw or Away', 1 - pwh1, pwa1)):
                if oc in m['outcomes'] and _is_live(m['outcomes'][oc]):
                    fair = 1.0 / pr if pr > 0 else 999
                    add('halves', m, oc, pr, pr * (m['outcomes'][oc] - fair) * 100,
                        ev=True, overlap=True, inset=True,
                        extra={'p_win_side': pwside})
    for nm, lamx in (('Home To Win Both Halves', None), ('Away To Win Both Halves', None)):
        for m in find_markets(p, nm):
            if nm.startswith('Home'):
                val = pwh1*pwh2
            else:
                val = pwa1*pwa2
            # Dead-odds guard (5 Dec 2026).
            if _is_live(m['outcomes'].get('Yes')):
                add('halves', m, 'Yes', val, (val - margin_removed(m['outcomes'])[0]['Yes'])*100, inset=False)
    for nm, lamx in (('Home To Score In Both Halves', None), ('Away To Score In Both Halves', None)):
        for m in find_markets(p, nm):
            if nm.startswith('Home'):
                val = (1-pois(lh1, 0))*(1-pois(lh2, 0))
            else:
                val = (1-pois(la1, 0))*(1-pois(la2, 0))
            # Dead-odds guard (5 Dec 2026).
            if _is_live(m['outcomes'].get('Yes')):
                add('halves', m, 'Yes', val, (val - margin_removed(m['outcomes'])[0]['Yes'])*100, inset=False)
    # Result & totals
    g = grid(lh, la)
    def p_combo(win_side, total_line, over=True, btts=None):
        tot = 0.0
        for h in range(9):
            for a in range(9):
                if win_side == 'Home' and not h > a: continue
                if win_side == 'Away' and not h < a: continue
                if win_side == 'Draw' and not h == a: continue
                if total_line is not None:
                    if over and h+a <= total_line: continue
                    if not over and h+a > total_line: continue
                if btts is True and not (h >= 1 and a >= 1): continue
                if btts is False and (h >= 1 and a >= 1): continue
                tot += g[h][a]
        return tot
    for m in find_markets(p, '1X2 & Over/Under'):
        mm = re.search(r'(\d+(?:\.\d+)?)\s*$', m['desc'])
        if not mm: continue
        line = float(mm.group(1))
        for oc in list(m['outcomes'].keys()):
            mm2 = re.match(r'(Home|Draw|Away) & (Over|Under)', oc)
            if not mm2: continue
            # Dead-odds guard (5 Dec 2026).
            if not _is_live(m['outcomes'][oc]): continue
            over = mm2.group(2) == 'Over'
            val = p_combo(mm2.group(1), line, over)
            add('result_and_totals', m, oc, val, (val - margin_removed(m['outcomes'])[0][oc])*100,
                under=not over, inset=over and line in (1.5, 2.5))
    for m in find_markets(p, '1X2 & GG/NG'):
        for oc in list(m['outcomes'].keys()):
            mm2 = re.match(r'(Home|Draw|Away) & (yes|no)', oc)
            if not mm2: continue
            # Dead-odds guard (5 Dec 2026).
            if not _is_live(m['outcomes'][oc]): continue
            yes = mm2.group(2) == 'yes'
            val = p_combo(mm2.group(1), None, btts=yes)
            add('result_and_totals', m, oc, val, (val - margin_removed(m['outcomes'])[0][oc])*100,
                under=not yes, inset=yes)
    for m in find_markets(p, 'Double Chance & Total'):
        mm = re.search(r'(\d+(?:\.\d+)?)\s*$', m['desc'])
        if not mm: continue
        line = float(mm.group(1))
        for oc in list(m['outcomes'].keys()):
            mm2 = re.match(r'(Home/Draw|Home/Away|Draw/Away) & (Over|Under)', oc)
            if not mm2: continue
            # Dead-odds guard (5 Dec 2026).
            if not _is_live(m['outcomes'][oc]): continue
            over = mm2.group(2) == 'Over'
            sides = mm2.group(1).split('/')
            val = sum(p_combo('Home' if s == 'Home' else ('Away' if s == 'Away' else 'Draw'), line, over) for s in sides)
            add('result_and_totals', m, oc, val, (val - margin_removed(m['outcomes'])[0][oc])*100,
                under=not over, inset=over and line in (1.5, 2.5), overlap=True)
    for m in find_markets(p, 'Double Chance & GG/NG'):
        for oc in list(m['outcomes'].keys()):
            mm2 = re.match(r'(Home/Draw|Home/Away|Draw/Away) & (Yes|No|yes|no)', oc)
            if not mm2: continue
            # Dead-odds guard (5 Dec 2026).
            if not _is_live(m['outcomes'][oc]): continue
            yes = mm2.group(2).lower() == 'yes'
            sides = mm2.group(1).split('/')
            val = sum(p_combo('Home' if s == 'Home' else ('Away' if s == 'Away' else 'Draw'), None, btts=yes) for s in sides)
            add('result_and_totals', m, oc, val, (val - margin_removed(m['outcomes'])[0][oc])*100,
                under=not yes, inset=yes, overlap=True)
    # OR-markets 854-859 (D5 fix, 3 Dec 2026): "Home/Away/Draw Team Or
    # Over/Under X.5" (Yes/No) were never priced by any builder, though
    # offered on 77/125 fixtures. Priced here into result_and_totals:
    # P(side OR total-line) = P(side) + P(line) - P(side AND line),
    # with the joint from this builder's grid (p_combo) and the side
    # marginal from the same grid (Skellam ph_p/pd_p/pa_p) — pure-grid
    # union (Fix 1), never the blended 1X2. Over-side Yes is in-set;
    # Under-side Yes and every No are priced but out-of-set
    # (Under-direction, banned by rule 17, never selected).
    for m in p['markets']:
        mname = m['name']
        if ' Or Over ' not in mname and ' Or Under ' not in mname: continue
        mm = re.search(r'(Over|Under)\s+(\d+(?:\.\d+)?)', m['desc'])
        if not mm: continue
        over = mm.group(1) == 'Over'
        line = float(mm.group(2))
        if mname.startswith('Home'): side, p_side = 'Home', ph_p
        elif mname.startswith('Away'): side, p_side = 'Away', pa_p
        elif mname.startswith('Draw'): side, p_side = 'Draw', pd_p
        else: continue
        p_line = p_over(lam_tot, line)[0] if over else 1 - p_over(lam_tot, line)[0]
        p_joint = p_combo(side, line, over)
        p_yes = p_side + p_line - p_joint
        add('result_and_totals', m, 'Yes', p_yes, 0, under=not over, inset=over)
        add('result_and_totals', m, 'No', 1 - p_yes, 0, under=over, inset=False)
    # Goal Bounds — FIX 1 (6 Dec 2026, family-dominance bug): ranges
    # are priced off the BOOK's de-vigged exact-total distribution
    # (gs.book_range_prob on the market's own outcomes), NOT Poisson
    # p_gb_range (removed) — the thin-tailed Poisson overstates P(1-3)
    # by ~4pts on every fixture. parse_gb is kept for the under/inset
    # flags only. A range the book partition cannot resolve (no complete
    # partition, or a range cutting the open tail) is skipped — fail
    # closed, never Poisson. A dead exact-total leg breaks the whole
    # market's partition, so all its ranges are skipped, not priced.
    def parse_gb(oc):
        oc = oc.strip()
        if oc.endswith('+') and '-' not in oc:
            return (int(oc[:-1]), None)
        if '-' in oc:
            a, b = oc.split('-', 1)
            hi = None if b.endswith('+') else int(b)
            return (int(a), hi)
        return (int(oc), int(oc))
    for nm in ('Goal Bounds', 'Goal Bounds - Home', 'Goal Bounds - Away'):
        for m in find_markets(p, nm):
            for oc in list(m['outcomes'].keys()):
                lo, hi = parse_gb(oc)
                val = gs.book_range_prob(m['outcomes'], oc)
                if val is None: continue
                under = (hi is not None and hi <= 2) or (lo == 0)
                # "1-5+" / "1-3+" etc. are near-certain >=1-goal free squares
                # at 1.01-1.05 with negative edge — priced, never selected.
                # Dead-odds guard (5 Dec 2026): a 0.0 Goal Bounds leg
                # ("1-5+" at 0.0 in the packets) must be skipped BEFORE
                # the margin_removed() call in the add() edge below.
                if not _is_live(m['outcomes'][oc]): continue
                inset = lo >= 1 and not (lo == 1 and hi is None)
                add('goal_bounds', m, oc, val, (val - margin_removed(m['outcomes'])[0][oc])*100,
                    under=under, inset=inset)
    # To Qualify
    for m in find_markets(p, 'To Qualify'):
        for oc, pw, pd_ in (('Home', ph, pd), ('Away', pa, pd)):
            # Dead-odds guard (5 Dec 2026): the margin expression runs
            # before add()'s own guard — check liveness (and presence)
            # first.
            if _is_live(m['outcomes'].get(oc)):
                pa_adv = pw + 0.5*pd_
                fav = (oc == 'Home' and ph >= pa) or (oc == 'Away' and pa > ph)
                add('to_qualify', m, oc, pa_adv, (pa_adv - margin_removed(m['outcomes'])[0][oc])*100,
                    inset=fav)
    # Corners
    if corn:
        for nm, lamx in (('Home Team Total Corners', corn['home']), ('Away Team Total Corners', corn['away'])):
            for m in find_markets(p, nm):
                for oc in list(m['outcomes'].keys()):
                    mm = re.match(r'(Over|Under)\s+(\d+(?:\.\d+)?)', oc)
                    if not mm: continue
                    # Dead-odds guard (5 Dec 2026).
                    if not _is_live(m['outcomes'][oc]): continue
                    line = float(mm.group(2)); over = mm.group(1) == 'Over'
                    win, push = (_cp.nb_over_prob(lamx, line) if _cp.enabled() else p_over(lamx, line))
                    val = win + 0.5*push if over else (1 - win - push) + 0.5*push
                    _offered = sorted({float(re.match(
                        r'(?:Over|Under)\s+(\d+(?:\.\d+)?)', o).group(1))
                        for o in m['outcomes']
                        if re.match(r'(?:Over|Under)\s+\d', o)})
                    _pen = _cp.low_line_penalty_pts(
                        lamx, line, _offered) if over else 0.0
                    inset = (over and line in (2.5, 3.5, 4.5)
                             and _cp.distance_selectable(
                                 lamx, line, _offered))
                    add('corners', m, oc, val, (val - margin_removed(m['outcomes'])[0][oc])*100,
                        under=not over, inset=inset,
                        extra={'conf_extra': _pen,
                               'low_line_penalty_pts': _pen,
                               'distance_line': _cp.distance_line(
                                   lamx, _offered),
                               'corners_lambda': round(lamx, 3)})
        for m in find_markets(p, 'Corners - Over/Under'):
            for oc in list(m['outcomes'].keys()):
                mm = re.match(r'(Over|Under)\s+(\d+(?:\.\d+)?)', oc)
                if not mm: continue
                # Dead-odds guard (5 Dec 2026).
                if not _is_live(m['outcomes'][oc]): continue
                line = float(mm.group(2)); over = mm.group(1) == 'Over'
                win, push = (_cp.nb_over_prob(corn['total'], line) if _cp.enabled() else p_over(corn['total'], line))
                val = win + 0.5*push if over else (1 - win - push) + 0.5*push
                # F2: total corners in-set for Over lines (Under stays
                # out, rule 17 — same pattern as the team-total lines).
                _toffered = sorted({float(re.match(
                    r'(?:Over|Under)\s+(\d+(?:\.\d+)?)', o).group(1))
                    for o in m['outcomes']
                    if re.match(r'(?:Over|Under)\s+\d', o)})
                _tpen = _cp.low_line_penalty_pts(
                    corn['total'], line, _toffered) if over else 0.0
                add('corners', m, oc, val, (val - margin_removed(m['outcomes'])[0][oc])*100,
                    under=not over,
                    inset=(over and _cp.distance_selectable(
                        corn['total'], line, _toffered)),
                    extra={'conf_extra': _tpen,
                           'low_line_penalty_pts': _tpen,
                           'distance_line': _cp.distance_line(
                               corn['total'], _toffered),
                           'corners_lambda': round(corn['total'], 3)})
    # Shots on Target (Phase 1): team + match Over lines off the
    # offered market, priced off the SoT lambdas — the corners block
    # above is the template, except lines are read off the offered
    # market (the book offers 0.5-9.5 team, 4.5-15.5 match) and only
    # Over lines are priced (Under is rule-17 banned). Flag-gated.
    # No confidence discount: the corners -4 is corners-only.
    if gs.phase1_new_families_enabled() and sot:
        for nm, lamx in (('Home Team Shots on Target O/U', sot['home']), ('Away Team Shots on Target O/U', sot['away'])):
            for m in find_markets(p, nm):
                for oc in list(m['outcomes'].keys()):
                    mm = re.match(r'(Over|Under)\s+(\d+(?:\.\d+)?)', oc)
                    if not mm: continue
                    if not _is_live(m['outcomes'][oc]): continue
                    line = float(mm.group(2)); over = mm.group(1) == 'Over'
                    if not over: continue
                    win, push = p_over(lamx, line)
                    val = win + 0.5*push
                    add('shots_on_target', m, oc, val, (val - margin_removed(m['outcomes'])[0][oc])*100,
                        inset=True)
        for m in find_markets(p, 'Shots on Target Over/Under'):
            for oc in list(m['outcomes'].keys()):
                mm = re.match(r'(Over|Under)\s+(\d+(?:\.\d+)?)', oc)
                if not mm: continue
                if not _is_live(m['outcomes'][oc]): continue
                line = float(mm.group(2)); over = mm.group(1) == 'Over'
                if not over: continue
                win, push = p_over(sot['total'], line)
                val = win + 0.5*push
                add('shots_on_target', m, oc, val, (val - margin_removed(m['outcomes'])[0][oc])*100,
                    inset=True)
    # ---- score all candidates ----
    for c in cands: score_cand(c)
    ALL_CANDS[eid] = {'lam': (round(lh,2), round(la,2)), 'ph': round(ph,3), 'pd': round(pd,3),
                      'pa': round(pa,3), 'data': data, 'thin': thin,
                      'halves_quarantined': halves_quarantined,
                      'cands': sorted(cands, key=lambda x: -x['combined'])}
    # ---- selection ----
    # NE31: the NE28 F5 halves-shippable exclusion is gone with the 65%
    # bar. The half lambdas here are already prior-anchored (half_share
    # defaults to 0.44 when matches<5) — that shrinkage stays; only the
    # hard 65% floor on the pools is removed.
    halves_n = min(hh.get('matches', 0) or 0, ha.get('matches', 0) or 0)
    # (review F2, 5 Dec 2026: the old inset_cands pivot-fallback pool
    # is deleted — in_set is a label now, not eligibility (§2(e)); the
    # fallback pool is built inline at the pivot from the pick-eligible
    # pool, raw >= 50%, non-Under.)
    # Phase 7 (10 Dec 2026): the combined score is reporting-only —
    # the strongest market overall is the max-calibrated-edge one, not
    # the max-combined-score one. Flag OFF: as before.
    best_overall = max(cands, key=lambda x: ((x['value_edge'], x['raw'])
                                             if gs.phase7_objective() else
                                             x['combined'])) if cands else None
    pivoted = False; orig_under = None; pivot_record = None
    # FIX 5 Dec 2026 (§2(b)+(e), D-c/C1 + A1): the final decision —
    # max calibrated Edge among raw_prob >= 50% and non-Under, with
    # the story verdict breaking value-near-ties (within 5 pts).
    # in_set is now a LABEL, not eligibility. See
    # goat_scoring.decide_pick (the handoff contract lives there).
    # decision["pick"] is the driver's own candidate dict (via ref).
    decision = gs.decide_pick(
        [dict(key=i, edge=c['value_edge'], raw_prob=c['raw'],
              # Phase 7 (10 Dec 2026, GOAT_PHASE7_OBJECTIVE=ON): the
              # 50% raw-probability floor is gone — eligible is
              # non-Under and not-OR-"No" only (the Phase 3 edge gate
              # replaces the floor). Flag OFF: the 50.0 term applies
              # exactly as before.
              eligible=((gs.phase7_objective() or c['raw'] >= 50.0)
                        and not c['under']
                        and not (' Or ' in (c.get('market') or '')
                                 and c.get('outcome') == 'No')),
              market=c.get('market'), outcome=c.get('outcome'),
              label="%s %s" % (c.get('market'), c.get('outcome')), ref=c)
         for i, c in enumerate(cands)],
        STORY_VERDICTS.get(eid))
    pre_story_pick = decision['pre_story_pick']['ref'] if decision['pre_story_pick'] else None
    pick = decision['pick']['ref'] if decision['pick'] is not None else None
    if best_overall and best_overall['under']:
        # pivot: dominant team's highest-prob AH line clearing calibrated edge >= +3
        dom = 'Home' if ph >= pa else 'Away'
        # FIX (review F2, 5 Dec 2026): in_set is a label now, not
        # eligibility (§2(e)) — the AH pool is every dominant-side AH
        # line, not only low-variance-set ones; the calibrated value
        # gate below is the qualifier.
        ah_all = [c for c in cands if c['family'] == 'asian_handicap' and c['outcome'].startswith(dom)]
        # FIX (review F2, 5 Dec 2026): the AH gate reads the CALIBRATED
        # value edge, not the raw edge. Same +3 bar, new basis.
        ah = [c for c in ah_all if gs.value_gate_passes(c['value_edge'])]
        if ah:
            # D4 fix (3 Dec 2026): the AH pivot target is chosen by
            # COMBINED SCORE, not raw probability (the old max-raw
            # picked the shortest AH line). Phase 7 (10 Dec 2026):
            # the combined score is reporting-only — with
            # GOAT_PHASE7_OBJECTIVE=ON the target is the
            # max-calibrated-edge AH line. Flag OFF: as before.
            pick = max(ah, key=lambda x: ((x['value_edge'], x['raw'])
                                          if gs.phase7_objective() else
                                          x['combined']))
            pivoted = True; orig_under = f"{best_overall['market']} {best_overall['outcome']}"
        else:
            # FIX (review F2, 5 Dec 2026): in_set is a label now, not
            # eligibility (§2(e)) — the fallback pool is the
            # pick-eligible pool (raw_prob >= 50% with the Phase 7
            # flag OFF; floor-free with it ON — the same floor
            # decide_pick uses), non-Under, not an OR-market "No".
            _fb = [c for c in cands
                   if not c['under']
                   and (gs.phase7_objective() or c['raw'] >= 50.0)
                   and not (' Or ' in (c.get('market') or '')
                            and c.get('outcome') == 'No')]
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
            _fb_ok = [c for c in _fb
                      if c['value_edge'] >= gs.PIVOT_FALLBACK_VALUE_FLOOR]
            if _fb_ok:
                # Phase 7 (10 Dec 2026): reporting-only — the
                # fallback landing is the max-calibrated-edge line.
                # Flag OFF: as before.
                pick = max(_fb_ok, key=lambda x: ((x['value_edge'], x['raw'])
                                                  if gs.phase7_objective() else
                                                  x['combined']))
                pivoted = True; orig_under = f"{best_overall['market']} {best_overall['outcome']}"
            elif _fb:
                # Nothing clears the floor: do NOT pivot. Record the
                # blocked attempt (best blocked candidate by combined
                # score) on the verdict via pivot_record; pivoted
                # stays False.
                _blocked = max(_fb, key=lambda x: ((x['value_edge'], x['raw'])
                                                        if gs.phase7_objective() else
                                                        x['combined']))
                pivot_record = {
                    "original_under_market":
                        f"{best_overall['market']} {best_overall['outcome']}",
                    "dominant_team": dom,
                    "ah_considered": [
                        {"label": c['market'] + " " + str(c['specifier']),
                         "outcome": c['outcome'], "odds": c['odds'],
                         "raw_edge": round(c['edge'], 1),
                         "raw_prob": round(c['raw'], 1)}
                        for c in ah_all],
                    "pivot_target": None,
                    "pivot_target_family": None,
                    "pivot_blocked": True,
                    "blocked_reason": "fallback_below_floor",
                    "blocked_candidate": {
                        "label": "%s %s" % (_blocked['market'],
                                            _blocked['outcome']),
                        "odds": _blocked['odds'],
                        "value_edge": round(_blocked['value_edge'], 1),
                    },
                }
        if pivoted:
            # NE28 (F6): record the pivot target and the AH lines
            # considered, so the pivot is auditable.
            pivot_record = {
                "original_under_market": orig_under,
                "dominant_team": dom,
                "ah_considered": [
                    {"label": c['market'] + " " + str(c['specifier']),
                     "outcome": c['outcome'], "odds": c['odds'],
                     "raw_edge": round(c['edge'], 1),
                     "raw_prob": round(c['raw'], 1)}
                    for c in ah_all],
                "pivot_target": "%s %s @%s" % (pick['market'], pick['outcome'], pick['odds']),
                "pivot_target_family": pick['family'],
            }
    # decide_pick already fell back to max-EDGE over all candidates
    # when none cleared the 50% floor (rule 21); pick is None only
    # when no candidate was priced at all — the NO_BET path below.
    # Phase 3 flag ON: pick is ALSO None when the edge gate emptied
    # the pool — the NO_BET path then uses the gate reason (below).
    # FIX (review F2, 5 Dec 2026): the rule-18 pivot above can replace
    # decide_pick's pick, so the story flags below describe the FINAL
    # pick, not the pre-pivot decision — recomputed here from the final
    # pick's market (goat_scoring.final_story_flags).
    if pick is not None:
        story_applied, story_disagrees, story_abstains = gs.final_story_flags(
            {"market": pick["market"], "outcome": pick["outcome"],
             "label": "%s %s" % (pick["market"], pick["outcome"])},
            STORY_VERDICTS.get(eid),
            story_applied_before=bool(decision["story_applied"]),
            pivoted=pivoted)
    else:
        story_applied, story_disagrees, story_abstains = False, False, False
    # ---- evaluated families ----
    fams = {}
    offered = set()
    for m in p['markets']:
        f = fam_of(m)
        if f: offered.add(f)
    for f in FAMS:
        fc = [c for c in cands if c['family'] == f]
        if f not in offered:
            # NE13 (fix 9): no line offered, so the family scores 0.0
            # (numeric, never top).
            fams[f] = {'selected': False, 'reason': 'Not offered by the book',
                       'combined_score': 0.0, 'best_line': None}
        elif not fc:
            fams[f] = {'selected': False, 'reason': 'Offered but no priceable line in the kept inventory',
                       'combined_score': 0.0, 'best_line': None}
        else:
            # NE13 (fix 9): the selected family is the PICK's family.
            # The selected family records the pick's own combined score
            # (== the verdict's combined_score). FIX 5 Dec 2026
            # (§2(b)+(e), D-c/C1 + A1): every other family records its
            # MAX-EDGE pick-eligible line's combined score — eligible
            # = raw_prob >= 50%, non-Under, not an OR-market "No";
            # in_set is a label now, not eligibility. 0.0 when it has
            # none. No score is recomputed here — values are the same
            # score() this driver already computed (calibrated edge).
            # FIX 5 Dec 2026 (§10 open item, RTG/WEH representative
            # line — CONFIRMED in this driver): bc, the reason-text
            # reference, used to be the max-COMBINED line over ALL
            # candidates including Under-direction ones — so an Under
            # combo could stand as the family's representative and the
            # reason read "Best in family is Under-direction — banned
            # by rule 17" even though an Over/Yes line existed. The
            # reason now names the best NON-Under line (the OR line /
            # "Win Either Half Yes"); Under lines are still priced and
            # recorded, never selected.
            sel = pick is not None and pick['family'] == f
            # Phase 7 (10 Dec 2026): the 50% floor is gone with
            # GOAT_PHASE7_OBJECTIVE=ON — the rep pool is the
            # floor-free eligible set. Flag OFF: as before.
            elig = [c for c in fc
                    if (gs.phase7_objective() or c['raw'] >= 50.0)
                    and not c['under']
                    and not (' Or ' in (c.get('market') or '')
                             and c.get('outcome') == 'No')]
            # Phase 7 (10 Dec 2026): the combined-score tie-break
            # is raw probability under the flag — still
            # order-independent, never the combined score.
            rep = max(elig, key=lambda x: (x['value_edge'],
                                           (x['raw'] if gs.phase7_objective() else
                                            x['combined']))) if elig else None
            fam_score = round(rep['combined'], 2) if rep else 0.0
            # NE25: the family's best line is the max-EDGE eligible
            # line (the line whose combined score the family records).
            bl = best_line_dict(rep)
            bc = max([c for c in fc if not c['under']],
                     key=lambda x: ((x['value_edge'], x['raw'])
                                    if gs.phase7_objective() else
                                    x['combined']), default=None)
            if sel:
                fams[f] = {'selected': True, 'combined_score': round(pick['combined'], 2),
                           'reason': f"Selected: {pick['market']} {pick['outcome']} @ {pick['odds']} (raw {pick['raw']:.1f}%, edge {pick['edge']:+.1f}pp, score {pick['combined']:.1f})",
                           'best_line': bl}
            elif bc is None:
                fams[f] = {'selected': False, 'combined_score': fam_score, 'reason': "All priced lines are Under-direction — banned by rule 17",
                           'best_line': bl}
            elif not bc['inset']:
                fams[f] = {'selected': False, 'combined_score': fam_score, 'reason': f"Best non-Under in family not in the rule-19 low-variance set ({bc['market']} {bc['outcome']} @ {bc['odds']}, raw {bc['raw']:.1f}%)",
                           'best_line': bl}
            else:
                fams[f] = {'selected': False, 'combined_score': fam_score, 'reason': f"Best non-Under in family ({bc['market']} {bc['outcome']} @ {bc['odds']}, raw {bc['raw']:.1f}%, edge {bc['edge']:+.1f}pp, score {bc['combined']:.1f}) scores below the selected market",
                           'best_line': bl}
    # D-27: while the rollout flag is off, an offered Clean Sheet
    # market is recorded with the flag reason (never priced).
    if 'clean_sheet' in fams and not gs.d27_new_markets_enabled() and 'clean_sheet' in offered:
        fams['clean_sheet']['reason'] = ("Clean Sheet offered but not priced: D-27 rollout flag off "
                                         "(GOAT_D27_NEW_MARKETS unset). Not selected.")
    # cards/shots/fouls/offsides: CUT 5 Dec 2026 (§6 step 3, D-b/B2) —
    # but RECORDED evaluated-not-selected (F-226 / F-228 ruling): the
    # loop above writes the entry from the priced shots candidates
    # when they exist, else the offered / not-offered text.
    # asian_totals: Phase 1 (10 Dec 2026) moved it CUT -> WHITELIST —
    # the distinct "Asian Total" market is now priced under its own
    # family (see the candidate block). The D6 labelling note below
    # applies ONLY when no Asian Total market was offered (the loop
    # above then wrote "Not offered by the book"); when the market IS
    # offered the loop's entry stands (selected, or the best-line
    # reason with its score).
    if 'asian_totals' in fams and 'asian_totals' not in offered:
        fams['asian_totals']['reason'] = (
            "No distinct Asian Totals market offered (Over/Under covers "
            "the lines). Not selected."
            if 'totals' in offered else
            "No Over/Under market offered; no Asian Totals lines. "
            "Not selected.")
    # Phase 1: honest reasons for the new families when they have no
    # candidates — the rollout flag when it is off (no builder ran),
    # and the missing player model for Anytime Goalscorer (no builder
    # exists anywhere: team-level enrichment only). The loop above
    # writes "Offered but no priceable line in the kept inventory"
    # for these cases; that reason belongs to quarantined packets,
    # not to a flag-off or a missing model.
    if 'anytime_goalscorer' in fams and 'anytime_goalscorer' in offered:
        fams['anytime_goalscorer']['reason'] = (
            "No player-level pricing model (team-level enrichment only); "
            "offered but evaluated, not selected.")
    if not gs.phase1_new_families_enabled():
        for _f in ('shots_on_target', 'draw_or_btts', 'asian_totals'):
            if _f in fams and fams[_f]['reason'] == 'Offered but no priceable line in the kept inventory':
                fams[_f]['reason'] = 'Not priced: Phase 1 rollout flag off (GOAT_PHASE1_NEW_FAMILIES kill switch).'
    # D5 (3 Dec 2026): Or-GG / Or-Clean-Sheet markets (860-865) are
    # offered but have no joint model in this driver — recorded
    # evaluated-not-selected, never silently skipped. "Draw Or GG/NG"
    # is NOT in this list any more: Phase 1 prices it under its own
    # family, draw_or_btts.
    # The Or-Clean-Sheet names are not in this list either:
    # D-27 prices them under clean_sheet.
    _or_unpriced = [nm for nm in ('Home Team Or GG/NG', 'Away Team Or GG/NG')
                    if any(m['name'] == nm for m in p['markets'])]
    if _or_unpriced and 'result_and_totals' in fams:
        fams['result_and_totals']['reason'] += (' Or-GG markets offered but '
                                                'not priced (no joint model for '
                                                'BTTS OR combos) — evaluated, not selected.')
    # F-225: the AH basis is recorded on the family so the audit trail
    # shows whether AH was priced off the blended re-solve or skipped
    # for an un-invertible blend.
    if 'asian_handicap' in fams:
        fams['asian_handicap']['reason'] += ' ' + ah_note
    # ---- level ----
    # F-227: team-name-aware -- a U21 team name counts when the league
    # name (e.g. "Premier League Cup") carries no age marker.
    lg = NAMES[eid]['league']
    _level_text = " ".join([lg, NAMES[eid]['home'], NAMES[eid]['away']])
    level = "Women's" if ('Women' in lg or 'women' in lg) else ('U21' if re.search(r"\bu21\b", _level_text, re.IGNORECASE) else ('U23' if re.search(r"\bu23\b", _level_text, re.IGNORECASE) else 'Senior'))
    home_nm, away_nm = NAMES[eid]['home'], NAMES[eid]['away']
    # ---- verdict ----
    if pick is None:
        # Phase 3 flag ON: decide_pick returned None because the
        # gate emptied the pool — the reason is the gate, not a
        # missing market. decision carries no_bet_reason_code.
        _nb_code = decision.get("no_bet_reason_code") or "data_void"
        _nb_rat = (decision.get("reason")
                   if _nb_code == "no_positive_edge" else
                   ('No markets offered by the book for this fixture; data-void.'
                    if not p.get('markets') else
                    'No priceable low-variance selection in the kept inventory; data-void.'))
        v = {'eventId': eid, 'home': home_nm,
             'away': away_nm,
             'league': lg, 'kickoff_wat': NAMES[eid]['kickoff_wat'], 'verdict': 'NO_BET',
             'market': None, 'market_id': None, 'specifier': '', 'outcome': None,
             'odds': None, 'confidence': None, 'implied_prob': None, 'raw_prob': None,
             'value_edge': None, 'raw_edge': None, 'edge_basis': None,
             'rationale': _nb_rat,
             'bookAs': None, 'flag_for_oddsportal': False, 'evaluated_families': fams,
             'score_breakdown': {'edge': 0, 'confidence': 0, 'data': data, 'lowvar': 0, 'news': news, 'total': 0},
             'combined_score': 0, 'p_win': round(ph, 3), 'p_draw': round(pd, 3),
             'pivoted': False, 'thin_data': thin, 'previews_found': pv_n, 'level': level,
             'market_family': None, 'original_under_market': None, 'no_bet_reason_code': _nb_code}
        VERDICTS.append(v)
        continue
    # rationale
    src_ts = 'Bookie NG odds + gismo halves (n=10) retrieved 5 Dec 2026 ~03:58Z; MSport comparison retrieved ~03:24Z; previews searched 5 Dec 2026 ~05:30 WAT'
    r1 = (f"Model λ {lh:.2f}-{la:.2f} (halves + season ga blended with Bookie margin-removed 1X2/OU"
          + (f", preview xG {pv_xg[0]}-{pv_xg[1]}" if pv_xg else "")
          + f"); {pick['market']} {pick['outcome']} @ {pick['odds']} carries raw {pick['raw']:.1f}% vs implied {pick['imp']*100:.1f}% (edge {pick['edge']:+.1f}pp, confidence {pick['conf']}%).")
    r2 = f"Previews ({pv_n} found): {pv_note}."
    if _rss_note:
        r2 += " RSS news: %s." % _rss_note
    r3 = ''
    if pivoted:
        # NE28 (F6): the rationale names the actual pivot target —
        # the old text always claimed "the dominant team's AH line"
        # even when the pivot landed on the next-best market instead.
        _pt_fam = (pivot_record or {}).get("pivot_target_family") or ""
        if _pt_fam == "asian_handicap":
            _pt_txt = "the dominant team's AH line"
        else:
            _pt_txt = "the next-best supported market (%s)" % (pivot_record or {}).get("pivot_target", "")
        r3 = f" Pivot (rule 18): the best market was Under-direction ({orig_under}), banned by rule 17, so pivoted to {_pt_txt}."
    if thin:
        r3 += " Data-thin fixture (data score %d/100) — confidence discounted, best low-variance market taken." % data
    r3 += " " + ah_note  # F-225: AH basis (blended re-solve, or the skip)
    if story_applied:
        r3 += (" The story selector's market (%s %s) was within 5 "
               "calibrated-edge points of the max-Edge line, so it won "
               "the pick (near-tie)." % (pick['market'], pick['outcome']))
    rationale = ' '.join(x for x in [r1, r2, r3.strip(), f"Sources: {src_ts}."] if x)
    v = {'eventId': eid, 'home': home_nm, 'away': away_nm, 'league': lg,
         'kickoff_wat': NAMES[eid]['kickoff_wat'], 'verdict': 'SELECTION',
         'market': pick['market'], 'market_id': pick['market_id'],
         'specifier': pick['specifier'], 'outcome': pick['outcome'],
         'odds': pick['odds'], 'confidence': pick['conf'],
         'implied_prob': round(pick['imp'] * 100, 1), 'raw_prob': round(pick['raw'], 1),
         'value_edge': pick['value_edge'], 'raw_edge': round(pick['edge'], 1),
         'edge_basis': 'EV' if pick['ev'] else 'probability',
         'rationale': rationale,
         'bookAs': {'market_name': pick['market'], 'specifier': pick['specifier'],
                    'selection_desc': pick['outcome'], 'market_id': pick['market_id']},
         'flag_for_oddsportal': abs(pick['edge']) >= 10,
         'evaluated_families': fams,
         'score_breakdown': pick['score_breakdown'],
         'combined_score': pick['combined'],
         'p_win': p_win_for_pick(pick, ph, pd, pa), 'p_draw': round(pd, 3),
         'pivoted': pivoted, 'thin_data': thin, 'previews_found': pv_n, 'level': level,
         'market_family': pick['family'],
         'original_under_market': orig_under if pivoted else None,
         'pivot_record': pivot_record,
         # FIX 5 Dec 2026 (§2(e) + A1): in_set is a label; the
         # pre-story max-EDGE pick is recorded for the staging proof.
         'in_low_variance_set': bool(pick['inset']),
         'pre_story_pick': ({'label': "%s %s" % (pre_story_pick['market'], pre_story_pick['outcome']),
                             'market': pre_story_pick['market'],
                             'outcome': pre_story_pick['outcome'],
                             'odds': pre_story_pick['odds'],
                             'value_edge': pre_story_pick['value_edge']}
                            if pre_story_pick is not None else None),
         'story_applied': story_applied,
         'story_disagrees': story_disagrees,
         # FIX (fix round 3, F3): corners abstention — the story has no
         # view on corners, so a corners pick vs a non-corners story
         # market is recorded as abstaining, not disagreeing.
         'story_abstains': story_abstains,
         # FIX (review F13, 5 Dec 2026): record whether the story market
         # was even an eligible candidate, so "not a candidate" can be
         # told apart from "a candidate but too far behind on value".
         'story_candidate_found': bool(decision['story_candidate_found']),
         'decision_reason': decision['reason']}
    if 'p_win_h1' in pick:
        v['p_win_h1'] = pick['p_win_h1']; v['p_win_h2'] = pick['p_win_h2']
        v['p_win_match'] = pick['p_win_match']
    if pick['family'] == 'both_halves' and pick.get('bh_rate') is not None:
        # D-18: the measured rate rides on the verdict so the board can
        # print it with its sample size (build_report.py).
        v['both_halves_rate'] = pick['bh_rate']
        v['both_halves_n_home'] = pick['bh_n_home']
        v['both_halves_n_away'] = pick['bh_n_away']
        v['both_halves_source'] = pick['bh_source']
    # D-18: when the market is offered but no half-time rate exists,
    # the family record says so plainly.
    if _bh6 is None and find_markets(p, 'Both Halves Under X.5'):
        v['evaluated_families']['both_halves']['reason'] = (
            'Both Halves Under 1.5 unavailable — no half-time rate '
            '(Not publicly available). Offered but no priceable line in the kept inventory.')
    if pick['family'] == 'asian_handicap' and 'p_push' in pick:
        # D2/AH audit: the verifier recomputes the AH EV edge from raw
        # + odds + p_push, so the push probability rides on the verdict.
        v['p_push'] = round(pick['p_push'], 3)
    VERDICTS.append(v)

out = {'batch': 6, 'verdicts': VERDICTS}
tmp = f'{BASE}/analysis_results/batch_6.json.tmp'
with open(tmp, 'w') as f: json.dump(out, f, indent=1)
os.replace(tmp, f'{BASE}/analysis_results/batch_6.json')
json.dump(ALL_CANDS, open(f'{BASE}/analysis_results/batch_6_candidates.json', 'w'), indent=1)
print('verdicts:', len(VERDICTS), 'SELECTION:', sum(1 for v in VERDICTS if v['verdict']=='SELECTION'),
      'NO_BET:', sum(1 for v in VERDICTS if v['verdict']=='NO_BET'),
      'pivoted:', sum(1 for v in VERDICTS if v.get('pivoted')))
for v in VERDICTS:
    print(v['eventId'][:12], v['home'][:18], 'v', v['away'][:14], '|', v['verdict'],
          v.get('market'), v.get('outcome'), v.get('odds'), 'conf', v.get('confidence'),
          'raw', v.get('raw_prob'), 'edge', v.get('raw_edge'), 'score', v.get('combined_score'),
          'piv', v.get('pivoted'), 'thin', v.get('thin_data'), 'fam', v.get('market_family'))
