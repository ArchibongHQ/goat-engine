"""Batch 1 analysis for G.O.A.T. 5 Dec 2026 (119 fixtures, 06:00-12:45 WAT).
Rules: plan section 6 rules 13, 16-26. Poisson goals model (rule 20) from
book-implied totals + preview xG + enrichment; margin removal per market
group; rule-25 EV method for DNB/DC/refund markets; rule-22 combined score.
No Under-direction selection ever (rule 17). Writes batch_1.json.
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
# re-implement the split (the old w=n/(n+3) copy drifted from it).
import draw_rule as _dr  # F9: published draw rule (flagged OFF by default)
import independent_lambda as _il  # F6: independent lambda (flagged OFF by default)

# NE13: GOAT_RUN_DIR repoints the run folder (scratch re-runs / future
# runs); default is the 2 Dec run this driver was built for.
BASE = os.environ.get("GOAT_RUN_DIR", "/home/hatch/workspace/daily-runs/2026-12-02")
BATCH = json.load(open(os.path.join(BASE, "analysis_batches/batch_1.json")))
IDS = BATCH["eventIds"]
FIX = {f["eventId"]: f for f in BATCH["fixtures"]}

EVENTS = json.load(open(os.path.join(BASE, "events.json")))
EV_BY_ID = {e["eventId"]: e for e in EVENTS}
ENR = json.load(open(os.path.join(BASE, "enrichment_v2.json")))
FD = json.load(open(os.path.join(BASE, "football_data.json")))
FD_BLOCKS = FD.get("blocks", {})
MS = json.load(open(os.path.join(BASE, "msport_comparison.json")))

# ---------------- helpers (from build_early_analysis.py) ----------------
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

def lowvar(raw_pct):
    # v4 (NE1): LowVar bands live in goat_scoring only.
    return gs.lowvar_component(raw_pct)

def score(edge_pts, conf, data, lv, news):
    """v4 (NE1): edge_pts is the CALIBRATED edge — score_cand passes
    gs.calibrated_edge() / gs.calibrated_ev_edge(), never the raw edge
    (adjudication defect 4). Clip/scale and weights are
    goat_scoring.combined_score's single definition."""
    total, bd = gs.combined_score(edge_pts, conf, data, lv, news)
    return total, round(bd["edge"], 1)

# ---------------- preview cross-check (rule 16, searched 5 Dec 2026 ~04:45-05:05 WAT) ----------------
# previews_found, news component, note. News: 100 agree / 70 silent-neutral / 50 none / 40 contradiction resolved.
PREV = {
 'sr:match:72149950': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:76045130': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:76045132': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:76045134': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72151438': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72151428': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72152280': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72152274': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72152278': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72152272': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72152276': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72665148': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:74459162': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:74459160': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:77068360': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72149946': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72897448': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72151444': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72149940': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72149944': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:75448434': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:75448436': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73576772': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72578480': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72440806': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:77500048': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:77500362': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73086804': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:74672940': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72837974': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72837396': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72837388': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72837976': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72837968': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72837386': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72837384': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:76463338': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:75168782': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73219016': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73111930': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73436958': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:75448438': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:74038990': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72723374': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73492988': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72507634': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72735962': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72735954': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:74172582': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73579036': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73579032': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73581412': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73409366': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:74079822': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73111858': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:75448440': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72883266': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73497140': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:71998304': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73577792': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:77006966': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72410082': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72509518': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72509520': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73760504': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72508640': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72509524': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72505336': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72505350': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72507628': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72507632': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72505340': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72506880': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72507636': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73208354': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72531710': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72559288': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73068264': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73107796': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72230912': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72939256': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73553878': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73553876': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73553884': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73586720': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73564456': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73562272': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73560496': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73555432': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73555636': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73555430': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73556520': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73577798': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73577800': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73577796': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73582242': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73582238': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73582244': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:74090542': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:74090540': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72045864': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:74672954': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
}# Preview xG (independent model xG, where a preview published it) -> feeds rule-20 lambda
PREV_XG = {
 'sr:match:72149936': (1.69, 1.37),
 'sr:match:72149942': (1.23, 1.31),
 'sr:match:72151426': (1.6, 1.13),
 'sr:match:72151432': (1.12, 1.86),
 'sr:match:72151434': (1.93, 0.73),
 'sr:match:72151436': (0.9, 1.65),
 'sr:match:72151440': (1.27, 1.02),
 'sr:match:72151442': (1.04, 1.12),
 'sr:match:72152264': (2.22, 0.73),
 'sr:match:72152266': (1.51, 0.9),
 'sr:match:72152270': (1.81, 0.82),
 'sr:match:72152282': (1.2, 1.4),
 'sr:match:76045184': (1.67, 0.95),
 'sr:match:76045186': (1.71, 1.17),
 'sr:match:76045188': (1.31, 1.04),
 'sr:match:72149948': (1.91, 0.99),
 'sr:match:72149952': (1.43, 1.01),
 'sr:match:77435866': (1.22, 1.22),
 'sr:match:73576766': (1.34, 1.61),
 'sr:match:75395144': (1.77, 1.67),
 'sr:match:75395146': (3.72, 0.74),
 'sr:match:72897446': (1.94, 1.16),
 'sr:match:73062452': (1.53, 1.47),
 'sr:match:73062454': (1.7, 1.5),
 'sr:match:73086786': (1.22, 1.71),
 'sr:match:73086790': (1.94, 1.11),
 'sr:match:73086792': (2.49, 0.99),
 'sr:match:73086794': (1.79, 0.94),
 'sr:match:73086796': (0.85, 1.66),
 'sr:match:73086800': (1.72, 1.01),
 'sr:match:72440032': (2.02, 1.22),
 'sr:match:72334468': (1.22, 1.37),
 'sr:match:72507624': (1.71, 1.04),
 'sr:match:73323818': (1.74, 0.76),
 'sr:match:67912908': (1.96, 1.01),
 'sr:match:67912910': (1.29, 0.89),
 'sr:match:67912912': (1.79, 1.49),
 'sr:match:72466680': (2.4, 1.3),
 'sr:match:72723368': (1.37, 1.07),
 'sr:match:74056986': (1.31, 0.85),
 'sr:match:75881486': (1.72, 1.18),
 'sr:match:72398874': (2.12, 1.13),
 'sr:match:72409824': (1.44, 0.82),
 'sr:match:72409838': (1.94, 0.79),
 'sr:match:72410084': (1.85, 0.66),
 'sr:match:72531708': (1.17, 1.56),
 'sr:match:72531712': (1.46, 1.1),
 'sr:match:72942588': (2.17, 1.05),
 'sr:match:73583668': (1.23, 1.69),
 'sr:match:73760266': (1.3, 0.69),
 'sr:match:73866654': (2.2, 0.7),
 'sr:match:73866658': (1.4, 1.91),
 'sr:match:73866660': (1.27, 1.21),
 'sr:match:74172580': (1.71, 0.82),
 'sr:match:72841224': (1.75, 1.11),
 'sr:match:72942590': (1.52, 1.57),
 'sr:match:75110536': (1.41, 1.05),
 'sr:match:73070246': (1.49, 1.02),
}
def gv(d, *keys):
    """get nested value from enrichment dict-of-{value,source,...}"""
    cur = d
    for k in keys:
        if not isinstance(cur, dict) or k not in cur: return None
        cur = cur[k]
    if isinstance(cur, dict) and "value" in cur: return cur["value"]
    return cur

def get_markets(eid, name):
    out = {}
    for m in EV_BY_ID[eid].get("odds", {}).get("markets", []):
        if m.get("name") == name:
            for k, v in m.get("outcomes", {}).items():
                out[k] = v
    return out

def market_id(eid, name):
    for m in EV_BY_ID[eid].get("odds", {}).get("markets", []):
        if m.get("name") == name:
            return str(m.get("id"))
    return None


def best_line_dict(eid, c):
    """NE25: one evaluated family line as a structured record — the
    in-set candidate with the highest combined score. raw is a
    fraction in this batch (not_lose is the refund-adjusted win
    probability); imp is a fraction; score_cand() has already set
    conf / value_edge / total / breakdown on c["score"]. Returns None
    when there is no in-set line, or when the line's market cannot be
    resolved to a live market id (an unbookable line is not a source —
    fail-closed). The slip builder reads
    evaluated_families[<family>].best_line from this record (never the
    reason text) to source the three_odds slip."""
    if c is None:
        return None
    # D1: an AH candidate carries its own market id (_mid) — the first
    # "Handicap" market in the sweep may be a 3-way or a different AH
    # line, so market_id(eid, "Handicap") can bind the wrong line.
    mid = c.get("_mid") or market_id(eid, c["market"])
    if mid is None:
        return None
    return {
        "market": c["market"], "market_id": str(mid),
        "specifier": c["specifier"], "outcome": c["outcome"],
        "odds": c["odds"], "raw_prob": round(c["not_lose"] * 100, 1),
        "implied_prob": round(c["imp"] * 100, 1),
        "combined_score": round(c["score"]["total"], 2),
        "confidence": c["score"]["conf"],
        "conf_basis": c["score"]["conf_basis"],
        "value_edge": c["score"]["value_edge"],
        "raw_edge": round(c["edge"], 1),
        "score_breakdown": c["score"]["breakdown"],
    }

def market_entry(eid, name, desc_contains=None):
    """first market entry with name (and optional desc substring)"""
    for m in EV_BY_ID[eid].get("odds", {}).get("markets", []):
        if m.get("name") == name and (desc_contains is None or desc_contains in str(m.get("desc"))):
            return m
    return None

def has_market(eid, name, desc_contains=None):
    return market_entry(eid, name, desc_contains) is not None

def spec_total(line):
    return "total=%s" % (int(line) if float(line) == int(float(line)) else line)

# ---------------- per-fixture model ----------------
def build_model(eid):
    ev = EV_BY_ID[eid]
    enr = ENR.get(eid, {})
    enc = enr.get("enrichment", {}) if isinstance(enr, dict) else {}
    fd = FD_BLOCKS.get(eid)
    # 1X2 de-vigged
    o1x2 = get_markets(eid, "1X2")
    ph0 = pd0 = pa0 = 0.34
    if o1x2 and all(k in o1x2 for k in ("Home", "Draw", "Away")):
        tis, _ = ti([o1x2["Home"], o1x2["Draw"], o1x2["Away"]])
        ph0, pd0, pa0 = tis
    # book-implied total lambda from Over/Under 2.5
    tot = get_markets(eid, "Over/Under")
    lam_book = None
    if tot and "Over 2.5" in tot and "Under 2.5" in tot:
        tis, _ = ti([tot["Over 2.5"], tot["Under 2.5"]])
        target = tis[0]
        lo, hi = 0.5, 6.0
        for _ in range(40):
            mid = (lo + hi) / 2
            if p_over(mid, 2.5)[0] < target: lo = mid
            else: hi = mid
        lam_book = (lo + hi) / 2
    # league mean total
    league_lam = 2.6
    if fd and fd.get("covered"):
        # FIX (5 Dec 2026): avg_goals_per_match can be None even when
        # covered=True — fall back to the 2.6 default instead of
        # propagating None into lam (grid search) and the :.2f formats.
        league_lam = (fd.get("base_rates") or {}).get("avg_goals_per_match") or 2.6
    # preview xG
    pxg = PREV_XG.get(eid)
    if pxg:
        lam_prev = pxg[0] + pxg[1]
        lam = 0.5 * (lam_book if lam_book else lam_prev) + 0.5 * lam_prev
    elif lam_book:
        lam = lam_book
    else:
        lam = league_lam
    # split lam into lh/la matching 1X2: grid search lh
    best = None
    for i in range(1, 200):
        lh = 0.1 + (lam - 0.2) * i / 200.0
        la = lam - lh
        if la < 0.1: continue
        ph, pd, pa = p_1x2(lh, la)
        err = (ph - ph0) ** 2 + (pd - pd0) ** 2 + (pa - pa0) ** 2
        if best is None or err < best[0]: best = (err, lh, la)
    _, lh, la = best
    if pxg:
        # blend split toward preview xG split
        lh = 0.6 * lh + 0.4 * pxg[0]
        la = 0.6 * la + 0.4 * pxg[1]
        lam = lh + la
    ph_p, pd_p, pa_p = p_1x2(lh, la)
    # F6 (independent lambda): when the flag is on, replace the
    # book-derived (lh, la) with the independent ensemble (DC rates +
    # Elo + xG where available, fitted rho) and take the model 1X2
    # from the fitted Dixon-Coles grid instead of the inline
    # independent Poisson. Flag OFF = the old path exactly.
    _ind = None
    if _il.is_enabled():
        _ind = _il.lambdas_for_fixture(
            fd_block=fd, prev_xg=pxg, elo=enc.get("elo", {}), league_mean=league_lam,
            division=(fd or {}).get("division"), enrichment=enr)
        if not _ind.get("abstained"):
            lh, la = _ind["lambda_home"], _ind["lambda_away"]
            lam = lh + la
            _mp = _il.model_probabilities(lh, la, _ind["rho"])
            ph_p, pd_p, pa_p = _mp["p_home"], _mp["p_draw"], _mp["p_away"]
    # blend model 1X2: 60% Poisson + 40% book
    ph = 0.6 * ph_p + 0.4 * ph0
    pd = 0.6 * pd_p + 0.4 * pd0
    pa = 0.6 * pa_p + 0.4 * pa0
    s = ph + pd + pa
    ph, pd, pa = ph / s, pd / s, pa / s
    # F-225: AH is priced off the BLENDED basis, not the pure grid.
    # Re-solve the Poisson split whose 1X2 best matches the blended
    # triple at the same total; build_cands builds the AH margin
    # distribution from these lambdas. When no grid reproduces the
    # blend within tolerance, AH is not priced on this fixture at all
    # (the pure grid is what let Al Sadd claim P(home win) 53.6% +
    # P(away not-lose) 62.7% = 116.3%).
    ah_lh, ah_la, ah_dev = gp.resolve_blended_lambdas(ph, pd, pa, lam)
    ah_ok = ah_dev <= gp.AH_BLEND_TOLERANCE
    ah_note = ("AH priced off the blended-basis re-solve (λ %.2f–%.2f, invariant dev %.1f pts)."
               % (ah_lh, ah_la, ah_dev * 100) if ah_ok else
               "AH NOT priced: blended 1X2 cannot be inverted to a Poisson grid within %.0f pts "
               "(dev %.1f pts) — no AH line on this fixture."
               % (gp.AH_BLEND_TOLERANCE * 100, ah_dev * 100))
    mdg = margin_dist(lh, la)
    # halves from goal_timing_halves (shrunk to lam/2 split 45/55)
    gth = enr.get("goal_timing_halves", {}) if isinstance(enr, dict) else {}
    # D-18 (10 Dec 2026): the measured Both Halves Under 1.5 "No" rate
    # (football-data season rates first, else goal-timing halves last-10
    # counts, both sides n>=5). None when no source yields a rate for
    # both teams — then the market is unavailable, never Poisson-priced.
    bh_measured = gp.measured_both_halves_no_rate(
        gth, (fd or {}).get("measured_both_halves") if fd and fd.get("covered") else None)
    def half_rates(side, own_lam, opp_lam):
        """Half-level goal rates via goat_pricing.halves_rate_shrunk —
        the single home for halves shrinkage (D25/A-fix, 3 Dec 2026).
        Returns (f1, a1, f2, a2, n, quarantined): the 1H/2H for- and
        against-rates, shrunk toward the season prior (own lambda x
        0.45/0.55 for goals for, opponent lambda x 0.45/0.55 for goals
        against). n<3 quarantines the observed rates outright — the
        season prior is used and quarantined=True (a 1-2 match sample
        can carry 4.5-5.0 goals/half and poison every halves-derived
        probability — Ouchy, 2 Dec — so no halves signal is invented
        from it; this mirrors the evidence audit's recompute_halves,
        which uses the season rate for n<3)."""
        h = gth.get(side, {}) if isinstance(gth, dict) else {}
        n = h.get("matches") or 0
        def shrunk(key, season):
            v = h.get(key)
            if not isinstance(v, (int, float)):
                return season, (n < 3)
            return gp.halves_rate_shrunk(v, n, season)
        f1, _ = shrunk("avg_1h_goals_for", own_lam * 0.45)
        a1, _ = shrunk("avg_1h_goals_against", opp_lam * 0.45)
        f2, _ = shrunk("avg_2h_goals_for", own_lam * 0.55)
        a2, _ = shrunk("avg_2h_goals_against", opp_lam * 0.55)
        return (f1, a1, f2, a2, n, n < 3)
    wh = half_rates("home", lh, la); wa = half_rates("away", la, lh)
    # 1H home goals for = home 1H for-rate; 1H away goals for = away 1H for-rate
    h1f, h1a, h2f, h2a = wh[0], wh[1], wh[2], wh[3]
    a1f, a1a, a2f, a2a = wa[0], wa[1], wa[2], wa[3]
    halves_quarantined = bool(wh[5] and wa[5])  # n<3 on BOTH sides: no halves signal
    l1 = h1f + a1f; l2 = h2f + a2f
    # anchor halves to the match total: goal_timing_halves samples can sum above lam
    if l1 + l2 > 0:
        s1 = (lam * l1 / (l1 + l2)) / l1 if l1 > 0 else 0
        s2 = (lam * l2 / (l1 + l2)) / l2 if l2 > 0 else 0
        h1f *= s1; a1f *= s1; h2f *= s2; a2f *= s2
        l1 = h1f + a1f; l2 = h2f + a2f
    # corners from last-5 non_goal_rates, shrunk to league mean 4.75/team
    ngr = enr.get("non_goal_rates", {}) if isinstance(enr, dict) else {}
    def corner_lam(side):
        d = ngr.get(side) if isinstance(ngr, dict) else None
        if not d: return None, 0
        n = d.get("matches_with_data") or 0
        pm = d.get("per_match") or []
        if not pm: return None, 0
        cf = sum(x.get("corners_for") or 0 for x in pm) / len(pm)
        return cf, n
    hc_for, hn = corner_lam("home")
    ac_for, an = corner_lam("away")
    # corners against: need opponent's conceded; use per_match corners_against
    def corner_against(side):
        d = ngr.get(side) if isinstance(ngr, dict) else None
        if not d: return None
        pm = d.get("per_match") or []
        if not pm: return None
        return sum(x.get("corners_against") or 0 for x in pm) / len(pm)
    hc_ag = corner_against("home"); ac_ag = corner_against("away")
    corners = None
    if hc_for is not None and ac_for is not None:
        # rule 23: min sample 5, shrunk to league mean below that; n=2 quarantined -
        # corner rates are NOT priced at all when n<3 (the cup-only 'season' sample is the same matches)
        nh = min(hn, an)
        if nh >= 3:
            w = nh / (nh + 5.0)
            hcl = w * 0.5 * (hc_for + (ac_ag or hc_for)) + (1 - w) * 4.75
            acl = w * 0.5 * (ac_for + (hc_ag or ac_for)) + (1 - w) * 4.75
            # F1: move the split by the empirical home advantage; the
            # total is unchanged. (F3 is already enforced by the nh>=3
            # gate above; F2 is already satisfied — total corners are
            # in-set in this driver.)
            hcl, acl = gs.corner_venue_adjust(hcl, acl)
            corners = (hcl, acl, hcl + acl, nh)
    # Shots on target from last-5 non_goal_rates, shrunk to the league
    # mean (Phase 1, 10 Dec 2026 — mirrors the corners construction
    # above). The shrinkage target is the football-data league mean
    # (per-match total / 2 = per team) when covered, else 4.5 — the
    # midpoint of the 10 Dec derived.json league range (7.35-10.63 per
    # match, i.e. 3.7-5.3 per team). Same n>=3 gate as corners (rule
    # 23): no SoT candidates at all when either team's sample is < 3.
    # No venue adjustment: no SoT home advantage has been measured
    # (the corners +0.95 is measured); the split uses the raw blended
    # rates. No confidence discount either: the corners -4 is
    # corners-only, and no SoT discount exists yet.
    def sot_lam(side):
        d = ngr.get(side) if isinstance(ngr, dict) else None
        if not d: return None, 0
        n = d.get("matches_with_data") or 0
        pm = d.get("per_match") or []
        if not pm: return None, 0
        sf = sum(x.get("shots_on_target_for") or 0 for x in pm) / len(pm)
        return sf, n
    hs_for, hsn = sot_lam("home")
    as_for, asn = sot_lam("away")
    def sot_against(side):
        d = ngr.get(side) if isinstance(ngr, dict) else None
        if not d: return None
        pm = d.get("per_match") or []
        if not pm: return None
        return sum(x.get("shots_on_target_against") or 0 for x in pm) / len(pm)
    hs_ag = sot_against("home"); as_ag = sot_against("away")
    sot = None
    if hs_for is not None and as_for is not None:
        ns = min(hsn, asn)
        if ns >= 3:
            _sot_league = None
            _st = (fd or {}).get("shrinkage_targets") or {}
            _lg = _st.get("league_avg_shots_on_target_per_match")
            if isinstance(_lg, (int, float)) and _lg > 0:
                _sot_league = _lg / 2.0
            if _sot_league is None:
                _sot_league = 4.5
            w = ns / (ns + 5.0)
            hsl = w * 0.5 * (hs_for + (as_ag or hs_for)) + (1 - w) * _sot_league
            asl = w * 0.5 * (as_for + (hs_ag or as_for)) + (1 - w) * _sot_league
            sot = (hsl, asl, hsl + asl, ns)
    # season over rates (for rationale)
    mp = enc.get("match_performance", {})
    over25_h = gv(mp, "home", "over25_pct"); over25_a = gv(mp, "away", "over25_pct")
    form_h = gv(mp, "home", "form_last5"); form_a = gv(mp, "away", "form_last5")
    ppg_h = gv(mp, "home", "ppg"); ppg_a = gv(mp, "away", "ppg")
    pos_h = gv(mp, "home", "league_position"); pos_a = gv(mp, "away", "league_position")
    h2h = gv(mp, "h2h")
    # weather
    mc = enc.get("match_context", {})
    weather = gv(mc, "weather") or gv(mc, "weather_at_kickoff")
    elo = enc.get("elo", {})
    elo_h = gv(elo, "home") if isinstance(elo, dict) else None
    # data component
    data = 0
    xg_ok = bool(fd and fd.get("covered")) or eid in PREV_XG
    if xg_ok: data += 25
    if elo_h is not None: data += 15
    if weather is not None: data += 10
    samples_ok = (wh[4] >= 5)
    if samples_ok: data += 25
    elif wh[4] >= 2: data += 10
    pv = PREV[eid]
    if pv["n"] >= 5: data += 15
    elif pv["n"] >= 1: data += 5
    if pv["n"] >= 5: data += 10  # team news/lineups present in deep previews
    thin = data < 40
    return dict(lh=lh, la=la, lam=lam, ph=ph, pd=pd, pa=pa, ph0=ph0, pd0=pd0, pa0=pa0,
                margin=mdg, h1f=h1f, h1a=h1a, h2f=h2f, h2a=h2a, a1f=a1f, a1a=a1a, a2f=a2f, a2a=a2a,
                l1=l1, l2=l2, corners=corners, sot=sot, over25_h=over25_h, over25_a=over25_a,
                form_h=form_h, form_a=form_a, ppg_h=ppg_h, ppg_a=ppg_a, pos_h=pos_h, pos_a=pos_a,
                h2h=h2h, weather=weather, data=data, thin=thin, fd_covered=bool(fd and fd.get("covered")),
                fd=fd, halves_n=wh[4], halves_quarantined=halves_quarantined,
                bh_measured=bh_measured,
                lam_book=lam_book, league_lam=league_lam,
                independent_lambda=_ind,
                ah_margin=(margin_dist(ah_lh, ah_la) if ah_ok else None),
                ah_lh=ah_lh, ah_la=ah_la, ah_dev=ah_dev, ah_ok=ah_ok, ah_note=ah_note)

# ---------------- candidates ----------------
def build_cands(eid, md):
    lam = md["lam"]; ph, pd, pa = md["ph"], md["pd"], md["pa"]
    mdg = md["margin"]
    # F-225: the AH margin distribution is the blended-basis one
    # (build_model), never the pure grid. md.get("ah_margin") is None
    # exactly when the blend cannot be inverted within tolerance — then
    # no AH line is priced on this fixture. The .get default keeps
    # pre-fix md dicts (hand-built in tests) on the old behaviour.
    mdg_ah = md.get("ah_margin", mdg)
    cands = []
    def add(label, family, market, specifier, outcome, raw, odds_list, idx, ev=False, fair=None,
            conf_extra=0, in_set=True, not_lose=None, market_name=None, outcome_id=None,
            extra=None):
        if odds_list is None or idx >= len(odds_list) or odds_list[idx] is None: return
        tis, _ = ti(odds_list)
        imp = tis[idx]
        if ev:
            edge = (not_lose if not_lose is not None else raw) * 0 + raw * (odds_list[idx] - fair) * 100
            # edge = P(win) x (book - fair) ; raw here = P(win)
            edge = raw * (odds_list[idx] - fair) * 100
        else:
            edge = (raw - imp) * 100
        cands.append(dict(label=label, family=family, market=market, specifier=specifier,
                          outcome=outcome, raw=raw, odds=odds_list[idx], imp=imp, edge=edge,
                          ev=ev, conf_extra=conf_extra, in_set=in_set,
                          not_lose=(not_lose if not_lose is not None else raw),
                          market_name=market_name or market,
                          **(extra or {})))
    # 1X2
    o = get_markets(eid, "1X2")
    if o and all(k in o for k in ("Home", "Draw", "Away")):
        ol = [o["Home"], o["Draw"], o["Away"]]
        add("1X2 Home", "1x2", "1X2", "", "Home", ph, ol, 0, in_set=(ph >= 0.55))
        add("1X2 Away", "1x2", "1X2", "", "Away", pa, ol, 2, in_set=(pa >= 0.55))
        add("1X2 Draw", "1x2", "1X2", "", "Draw", pd, ol, 1, in_set=_dr.draw_eligible(ph, pd, pa))
    # DNB (EV). NE28 (F3): the DNB chance is the PUSH-ADJUSTED win
    # probability p_win/(1-p_draw) (rule 25) — never P(not lose) =
    # p_win + p_draw, which the old code recorded as raw_prob and
    # confidence. The EV edge below already used p_win (correct); only
    # the not_lose basis was wrong.
    dnb = get_markets(eid, "Draw No Bet")
    if dnb and "Home" in dnb and "Away" in dnb:
        for side, pwin in (("Home", ph), ("Away", pa)):
            fair = (1 - pd) / pwin if pwin > 0 else 999
            not_lose_dnb = (pwin / (1 - pd)) if pd < 1 else pwin
            add(f"DNB {side}", "draw_no_bet", "Draw No Bet", "", side, pwin,
                [dnb["Home"], dnb["Away"]], 0 if side == "Home" else 1, ev=True, fair=fair,
                in_set=(pwin >= 0.55), not_lose=not_lose_dnb)
    # DC (EV)
    dc = get_markets(eid, "Double Chance")
    if dc and all(k in dc for k in ("Home or Draw", "Home or Away", "Draw or Away")):
        dc_odds = [dc["Home or Draw"], dc["Home or Away"], dc["Draw or Away"]]
        dc_tis, _ = ti(dc_odds)
        dc_tis = [t * 2.0 for t in dc_tis]
        for lbl, pout, out in (("DC 1X", ph + pd, "Home or Draw"), ("DC 12", 1 - pd, "Home or Away"),
                               ("DC X2", pd + pa, "Draw or Away")):
            idx = {"DC 1X": 0, "DC 12": 1, "DC X2": 2}[lbl]
            fair = 1 / pout if pout > 0 else 999
            edge = pout * (dc_odds[idx] - fair) * 100
            cands.append(dict(label=lbl, family="double_chance", market="Double Chance", specifier="",
                              outcome=out, raw=pout, odds=dc_odds[idx], imp=dc_tis[idx], edge=edge,
                              ev=True, conf_extra=0, in_set=True, not_lose=pout, market_name="Double Chance"))
    # 2nd Half Double Chance (Fix 4, 5 Dec 2026): market "2nd Half -
    # Double Chance", offered on 17/17 live payloads (slice E §4) but
    # never priced. Same overlap de-vig as full-match Double Chance (the
    # three outcomes' fair probs sum to 2, so the margin-removed implieds
    # are doubled), priced from the 2H halves distribution (md h2f/a2f —
    # the same rates the 2H totals use). Non-EV: the rule-25 EV edge is
    # defined on full-match p_win/p_draw, which do not exist for a half,
    # so the edge is the implied edge (raw - imp), like Goal Bounds.
    dc2 = get_markets(eid, "2nd Half - Double Chance")
    # FIX-FIRST (review F4): ti() raises on odds <= 1.0 — a dead
    # 2H DC leg must fail closed, not kill the batch.
    if dc2 and all(k in dc2 and _is_live(dc2[k]) for k in ("Home or Draw", "Home or Away", "Draw or Away")):
        p_h2 = p_half_win(md["h2f"], md["a2f"])
        p_a2 = p_half_win(md["a2f"], md["h2f"])
        p_d2 = 1 - p_h2 - p_a2
        dc2_odds = [dc2["Home or Draw"], dc2["Home or Away"], dc2["Draw or Away"]]
        dc2_tis, _ = ti(dc2_odds)
        dc2_tis = [t * 2.0 for t in dc2_tis]
        for lbl, pout, out in (("2H DC 1X", p_h2 + p_d2, "Home or Draw"), ("2H DC 12", 1 - p_d2, "Home or Away"),
                               ("2H DC X2", p_d2 + p_a2, "Draw or Away")):
            idx = {"2H DC 1X": 0, "2H DC 12": 1, "2H DC X2": 2}[lbl]
            cands.append(dict(label=lbl, family="halves", market="2nd Half - Double Chance", specifier="",
                              outcome=out, raw=pout, odds=dc2_odds[idx], imp=dc2_tis[idx], edge=(pout - dc2_tis[idx]) * 100,
                              ev=False, conf_extra=0, in_set=True, not_lose=pout, market_name="2nd Half - Double Chance"))
    # Half-scoped 1X2 — D-27 (10 Dec 2026): the book offers 1st/2nd
    # Half 1X2 on ~167 fixtures and ORACLE prices it (audit A6 item
    # 22); G.O.A.T. never built it. Priced off the half win
    # probabilities (p_half_win on the half lambdas), de-vigged like
    # the full-match 1X2. Family "halves". Flag-gated.
    if gs.d27_new_markets_enabled():
        for mname, hf, ha, half in (("1st Half - 1X2", md["h1f"], md["a1f"], "1H"),
                                    ("2nd Half - 1X2", md["h2f"], md["a2f"], "2H")):
            m = get_markets(eid, mname)
            if m and all(k in m for k in ("Home", "Draw", "Away")):
                pwh, pwa = p_half_win(hf, ha), p_half_win(ha, hf)
                pdh = max(0.0, 1.0 - pwh - pwa)
                ol = [m["Home"], m["Draw"], m["Away"]]
                add(f"{half} 1X2 Home", "halves", mname, "", "Home", pwh, ol, 0)
                add(f"{half} 1X2 Away", "halves", mname, "", "Away", pwa, ol, 2)
                add(f"{half} 1X2 Draw", "halves", mname, "", "Draw", pdh, ol, 1)
    # 1st Half Double Chance — D-27 (10 Dec 2026): the 1H twin of the
    # 2nd Half DC block above (same lambda basis, same overlap de-vig,
    # same family "halves"; non-EV like the 2H block in this driver —
    # the rule-25 EV edge is defined on full-match p_win/p_draw, which
    # do not exist for a half). The merge used to file 1H DC under
    # double_chance while batch 6 filed it under halves — D-27 aligns
    # them on halves, and the grading key halves:dc:fh already existed.
    # Flag-gated.
    if gs.d27_new_markets_enabled():
        dc1 = get_markets(eid, "1st Half - Double Chance")
        if dc1 and all(k in dc1 and _is_live(dc1[k]) for k in ("Home or Draw", "Home or Away", "Draw or Away")):
            p_h1 = p_half_win(md["h1f"], md["a1f"])
            p_a1 = p_half_win(md["a1f"], md["h1f"])
            p_d1 = 1 - p_h1 - p_a1
            dc1_odds = [dc1["Home or Draw"], dc1["Home or Away"], dc1["Draw or Away"]]
            dc1_tis, _ = ti(dc1_odds)
            dc1_tis = [t * 2.0 for t in dc1_tis]
            for lbl, pout, out in (("1H DC 1X", p_h1 + p_d1, "Home or Draw"), ("1H DC 12", 1 - p_d1, "Home or Away"),
                                   ("1H DC X2", p_d1 + p_a1, "Draw or Away")):
                idx = {"1H DC 1X": 0, "1H DC 12": 1, "1H DC X2": 2}[lbl]
                cands.append(dict(label=lbl, family="halves", market="1st Half - Double Chance", specifier="",
                                  outcome=out, raw=pout, odds=dc1_odds[idx], imp=dc1_tis[idx], edge=(pout - dc1_tis[idx]) * 100,
                                  ev=False, conf_extra=0, in_set=True, not_lose=pout, market_name="1st Half - Double Chance"))
    # Totals Over (incl whole lines with push value)

    tot = get_markets(eid, "Over/Under")
    if tot:
        for line, p in ((1.5, p_over(lam, 1.5)[0]), (2.5, p_over(lam, 2.5)[0]),
                        (3.5, p_over(lam, 3.5)[0])):
            k = "Over %s" % line
            if k in tot and ("Under %s" % line) in tot:
                add(f"Over {line}", "totals", "Over/Under", spec_total(line), k,
                    p, [tot[k], tot["Under %s" % line]], 0)
        for line in (2, 3):
            k = "Over %s" % line
            if k in tot and ("Under %s" % line) in tot:
                pw, pp = p_over(lam, line)
                val = pw + 0.5 * pp
                fair = 1.0 / val if val > 0 else 999
                tis, _ = ti([tot[k], tot["Under %s" % line]])
                cands.append(dict(label=f"Over {line} (whole line)", family="totals", market="Over/Under",
                                  specifier=spec_total(line), outcome=k, raw=val, odds=tot[k], imp=tis[0],
                                  edge=pw * (tot[k] - fair) * 100, ev=True, conf_extra=0,
                                  in_set=True, not_lose=val, market_name="Over/Under",
                                  p_win=pw, p_push=pp))
    # Asian totals (Phase 1, 10 Dec 2026): a distinct "Asian Total"
    # market, priced like totals (same Poisson price, own family).
    # The register move (CUT -> WHITELIST) makes the family
    # selectable. Flag-gated, like every Phase 1 candidate: no Asian
    # Totals candidate when the flag is off.
    if gs.phase1_new_families_enabled():
        at = get_markets(eid, "Asian Total")
        if at:
            for line in (1.5, 2.5):
                k = "Over %s" % line
                if k in at and ("Under %s" % line) in at:
                    add(f"Asian Total Over {line}", "asian_totals", "Asian Total", spec_total(line), k,
                        p_over(lam, line)[0], [at[k], at["Under %s" % line]], 0)
    # Team totals
    for mname, lam_t, side, fam in (("Home O/U", md["lh"], "Home", "team_totals"),
                                    ("Away O/U", md["la"], "Away", "team_totals")):
        m = get_markets(eid, mname)
        for line, p in ((0.5, 1 - pois(lam_t, 0)), (1.5, 1 - pois(lam_t, 0) - pois(lam_t, 1))):
            k = "Over %s" % line
            if k in m and ("Under %s" % line) in m:
                add(f"{side} Team Total Over {line}", fam, mname, spec_total(line), k,
                    p, [m[k], m["Under %s" % line]], 0)
    # Half-scoped team totals — D-27 (10 Dec 2026): the book offers
    # 1st/2nd-half team totals (1st Half - Home/Away O/U, 2nd Half -
    # Home/Away Team Total) and ORACLE prices them (audit A6 item 22:
    # half DC/1X2/team goals priced but 0 legs); G.O.A.T. never built
    # them. Same Poisson team-total pricing as the full-match loop,
    # off the half lambdas (h1f/a1f for 1H, h2f/a2f for 2H). Over only
    # (Under is Under-direction, banned by rule 17). Flag-gated.
    if gs.d27_new_markets_enabled():
        for mname, lam_t, side, half in (("1st Half - Home O/U", md["h1f"], "Home", "1H"),
                                        ("1st Half - Away O/U", md["a1f"], "Away", "1H"),
                                        ("2nd Half - Home Team Total", md["h2f"], "Home", "2H"),
                                        ("2nd Half - Away Team Total", md["a2f"], "Away", "2H")):
            m = get_markets(eid, mname)
            for line, p in ((0.5, 1 - pois(lam_t, 0)), (1.5, 1 - pois(lam_t, 0) - pois(lam_t, 1))):
                k = "Over %s" % line
                if k in m and ("Under %s" % line) in m:
                    add(f"{half} {side} Team Total Over {line}", "team_totals", mname, spec_total(line), k,
                        p, [m[k], m["Under %s" % line]], 0)
    # Halves totals
    h1 = get_markets(eid, "1st Half - Over/Under")
    h2 = get_markets(eid, "2nd Half - Total") or get_markets(eid, "2nd Half - Over/Under")
    if h1 and "Over 0.5" in h1:
        add("1H Over 0.5", "halves", "1st Half - Over/Under", "total=0.5", "Over 0.5",
            1 - pois(md["l1"], 0), [h1["Over 0.5"], h1["Under 0.5"]], 0)
    if h2 and "Over 0.5" in h2:
        add("2H Over 0.5", "halves", "2nd Half - Total", "total=0.5", "Over 0.5",
            1 - pois(md["l2"], 0), [h2["Over 0.5"], h2["Under 0.5"]], 0)
    if h1 and "Over 1.5" in h1:
        add("1H Over 1.5", "halves", "1st Half - Over/Under", "total=1.5", "Over 1.5",
            1 - pois(md["l1"], 0) - pois(md["l1"], 1), [h1["Over 1.5"], h1["Under 1.5"]], 0)
    if h2 and "Over 1.5" in h2:
        add("2H Over 1.5", "halves", "2nd Half - Total", "total=1.5", "Over 1.5",
            1 - pois(md["l2"], 0) - pois(md["l2"], 1), [h2["Over 1.5"], h2["Under 1.5"]], 0)
    # BTTS Yes
    btts = get_markets(eid, "GG/NG")
    pbtts = (1 - pois(md["lh"], 0)) * (1 - pois(md["la"], 0))
    if btts and "Yes" in btts and "No" in btts:
        add("BTTS Yes", "btts", "GG/NG", "", "Yes", pbtts, [btts["Yes"], btts["No"]], 0)
    else:
        wts = get_markets(eid, "Which Team To Score")
        if wts and "Both teams" in wts:
            odds_all = [wts[k] for k in ("Both teams", "Only Home", "Only Away", "None")]
            tis, _ = ti(odds_all)
            cands.append(dict(label="BTTS Yes (Which Team To Score)", family="btts",
                              market="Which Team To Score", specifier="", outcome="Both teams",
                              raw=pbtts, odds=wts["Both teams"], imp=tis[0],
                              edge=(pbtts - tis[0]) * 100, ev=False, conf_extra=0,
                              in_set=True, not_lose=pbtts, market_name="Which Team To Score"))
    # Draw-or-BTTS (Phase 1, 10 Dec 2026): the "Draw Or GG/NG" market
    # (Yes = draw OR both teams score). P(Draw OR BTTS) = P(draw) +
    # P(BTTS) - P(draw AND BTTS), all three terms from the one exact
    # Poisson grid — no independence assumption. P(draw AND BTTS) is
    # the drawn scorelines with at least one goal each side. Yes only
    # (like BTTS Yes only). Flag-gated.
    if gs.phase1_new_families_enabled():
        _dob = get_markets(eid, "Draw Or GG/NG")
        if _dob and "Yes" in _dob and "No" in _dob:
            _ph_s, _pd_s, _pa_s = p_1x2(md["lh"], md["la"])
            _p_btts = (1 - pois(md["lh"], 0)) * (1 - pois(md["la"], 0))
            _p_draw_btts = sum(pois(md["lh"], k) * pois(md["la"], k)
                               for k in range(1, 13))
            _p_yes = _pd_s + _p_btts - _p_draw_btts
            add("Draw or BTTS Yes", "draw_or_btts", "Draw Or GG/NG", "", "Yes",
                _p_yes, [_dob["Yes"], _dob["No"]], 0)
    # Clean Sheet / Win to Nil — D-27 (10 Dec 2026): one family for
    # all clean-sheet shapes. Priced off the one exact Poisson grid
    # (same pattern as Draw-or-BTTS): P(team clean sheet) =
    # P(opponent goals = 0); P(win to nil) = P(win AND opponent 0);
    # P(Or Any Clean Sheet) = P(result) + P(any clean sheet) -
    # P(result AND any clean sheet), all terms from the grid — never
    # the independence shortcut. P(draw AND any clean sheet) is P(0-0)
    # (a draw with a clean sheet either side is goalless). Yes only
    # (like BTTS Yes only). Flag-gated.
    if gs.d27_new_markets_enabled():
        _ph_s, _pd_s, _pa_s = p_1x2(md["lh"], md["la"])
        _p_cs_h = pois(md["la"], 0)   # home clean sheet: away scores 0
        _p_cs_a = pois(md["lh"], 0)   # away clean sheet: home scores 0
        _p_any_cs = _p_cs_h + _p_cs_a - _p_cs_h * _p_cs_a
        _p_wtn_h = (1 - pois(md["lh"], 0)) * _p_cs_h
        _p_wtn_a = _p_cs_a * (1 - pois(md["la"], 0))
        _p_00 = pois(md["lh"], 0) * pois(md["la"], 0)
        _cs = (
            ("Home Team Clean Sheet", _p_cs_h),
            ("Away Team Clean Sheet", _p_cs_a),
            ("Home Team Win To Nil", _p_wtn_h),
            ("Away Team Win To Nil", _p_wtn_a),
            ("Home Or Any Clean Sheet", _ph_s + _p_any_cs - _p_wtn_h),
            ("Away Or Any Clean Sheet", _pa_s + _p_any_cs - _p_wtn_a),
            ("Draw Or Any Clean Sheet", _pd_s + _p_any_cs - _p_00),
        )
        # Half-scoped clean sheets / win-to-nil, off the half lambdas.
        _p_cs_h1 = pois(md["a1f"], 0); _p_cs_a1 = pois(md["h1f"], 0)
        _p_cs_h2 = pois(md["a2f"], 0); _p_cs_a2 = pois(md["h2f"], 0)
        _cs_h = (
            ("1st Half - Home Clean Sheet", _p_cs_h1),
            ("1st Half - Away Clean Sheet", _p_cs_a1),
            ("2nd Half - Home Clean Sheet", _p_cs_h2),
            ("2nd Half - Away Clean Sheet", _p_cs_a2),
            ("HT Home to Win to Nil Yes/No", (1 - pois(md["h1f"], 0)) * _p_cs_h1),
            ("HT Away to Win to Nil Yes/No", _p_cs_a1 * (1 - pois(md["a1f"], 0))),
            ("2nd Half Home to Win to Nil Y/N", (1 - pois(md["h2f"], 0)) * _p_cs_h2),
            ("2nd Half Away to Win to Nil Y/N", _p_cs_a2 * (1 - pois(md["a2f"], 0))),
        )
        for _mname, _p in list(_cs) + list(_cs_h):
            _m = get_markets(eid, _mname)
            if _m and "Yes" in _m and "No" in _m:
                _lbl = _mname.replace(" Yes/No", "").replace(" Y/N", "") + " Yes"
                add(_lbl, "clean_sheet", _mname, "", "Yes",
                    _p, [_m["Yes"], _m["No"]], 0)
    # Both Halves Under 1.5 - No (D-18, 10 Dec 2026): the ONLY rate is
    # the measured one — the mean of the two teams' empirical rates of
    # 2+-goal halves, counted from half-time scores (md["bh_measured"],
    # football-data first, else goal-timing halves last-10, both sides
    # n>=5). When it is None the market is UNAVAILABLE on this fixture
    # (no candidate, reason "Not publicly available") — never priced
    # from the Poisson total, which is how 22 picks were made on a rate
    # that was never computed. The Yes side stays Under-direction and
    # banned by rule 17.
    bh = get_markets(eid, "Both Halves Under X.5")
    if bh and "No" in bh and "Yes" in bh and md.get("bh_measured") is not None:
        p_no, _nh, _na, _src = md["bh_measured"]
        add("Both Halves Under 1.5 - No", "both_halves", "Both Halves Under X.5", "total=1.5", "No",
            p_no, [bh["No"], bh["Yes"]], 0,
            extra={"bh_rate": round(p_no, 4), "bh_n_home": _nh, "bh_n_away": _na,
                   "bh_source": _src})
    # Win Either Half
    for side, mname, hf, ha, hf2, ha2 in (
            ("Home", "Home To Win Either Half", md["h1f"], md["a1f"], md["h2f"], md["a2f"]),
            ("Away", "Away To Win Either Half", md["a1f"], md["h1f"], md["a2f"], md["h2f"])):
        m = get_markets(eid, mname)
        if m and "Yes" in m and "No" in m:
            p1 = p_half_win(hf, ha); p2 = p_half_win(hf2, ha2)
            raw = 1 - (1 - p1) * (1 - p2)
            c = dict(label=f"Win Either Half {side}", family="halves", market=mname, specifier="",
                     outcome="Yes", raw=raw, odds=m["Yes"],
                     imp=ti([m["Yes"], m["No"]])[0][0], edge=0, ev=False, conf_extra=0,
                     in_set=True, not_lose=raw, market_name=mname,
                     p_win_h1=round(p1, 3), p_win_h2=round(p2, 3), p_win_match=round(ph if side == "Home" else pa, 3))
            c["edge"] = (raw - c["imp"]) * 100
            cands.append(c)
    # Goal Bounds 1-3 / 2-4
    gb = get_markets(eid, "Goal Bounds")
    if gb:
        exact = ["0", "1", "2", "3", "4", "5+"]
        if all(k in gb for k in exact):
            etis, _ = ti([gb[k] for k in exact])
            exact_p = dict(zip(exact, etis))
            for lbl, rng in (("1-3", ("1", "2", "3")),
                             ("2-4", ("2", "3", "4"))):
                if lbl in gb:
                    # FIX 1 (6 Dec 2026, family-dominance bug): the range
                    # model probability is the BOOK's de-vigged exact-total
                    # probability (gs.book_range_prob), NOT Poisson — the
                    # thin-tailed Poisson overstates P(1-3) by ~4pts on
                    # every fixture. raw == imp by construction here (the
                    # implied is the same partition sum); None = no
                    # complete book partition -> skip, never Poisson.
                    p = gs.book_range_prob(gb, lbl)
                    if p is None:
                        continue
                    imp = sum(exact_p[k] for k in rng)
                    cands.append(dict(label=f"Goal Bounds {lbl}", family="goal_bounds", market="Goal Bounds",
                                      specifier="", outcome=lbl, raw=p, odds=gb[lbl], imp=imp,
                                      edge=(p - imp) * 100, ev=False, conf_extra=0, in_set=True,
                                      not_lose=p, market_name="Goal Bounds"))
    # Excluded Number of Goals (Fix 4, 5 Dec 2026): market "Excluded
    # Goals", desc "Excluded Number of Goals", offered on 16/17 live
    # payloads (slice E §4) but never priced. An outcome k wins when the
    # match total is NOT k, so P = 1 - P(total = k) from the BOOK's
    # de-vigged exact-total distribution (the Goal Bounds market's
    # exact-total partition, gs.book_excluded_prob) — FIX 1, 6 Dec 2026:
    # the thin-tailed Poisson overstates P(total != 0) by ~2.6pts on
    # average (measured 6 Dec: +2.64 all batch-6 fixtures, +3.08 on the
    # picked fixtures — the gap grows with lam, so no single number is
    # mix-free). No Goal Bounds partition on the fixture -> no
    # Excluded Goals candidate (fail closed, never Poisson).
    # The six "not k" outcomes are NOT a partition: their fair probs sum
    # to 5 (sum_k P(total != k) = 6 - 1), so the margin-removed implied
    # divides sum(1/o) by 5, not by sum(1/o). Verified against the live
    # Santa Clara payload: recovered exact-total probs match Poisson(2.7).
    # The "5+" outcome wins when total <= 4 — an Under-4.5 equivalent,
    # Under-direction, banned by rule 17: never priced.
    ex = get_markets(eid, "Excluded Goals")
    if ex:
        exact = ["0", "1", "2", "3", "4", "5+"]
        # FIX-FIRST (review F4): a dead leg (0.0/1.0/None) must
        # fail closed — 1.0/ex[k] below raises on 0.0/None.
        if all(k in ex and _is_live(ex[k]) for k in exact):
            inv = [1.0 / ex[k] for k in exact]
            scale = sum(inv) / 5.0
            ex_imp = {k: v / scale for k, v in zip(exact, inv)}
            for k in ("0", "1", "2", "3", "4"):
                p = gs.book_excluded_prob(gb, k)
                if p is None:
                    continue
                cands.append(dict(label=f"Excluded Goals not {k}", family="excluded_number_of_goals", market="Excluded Goals",
                                  specifier="", outcome=k, raw=p, odds=ex[k], imp=ex_imp[k],
                                  edge=(p - ex_imp[k]) * 100, ev=False, conf_extra=0, in_set=True,
                                  not_lose=p, market_name="Excluded Goals"))
    # Corners. Batch C (F-313): flag ON prices every offered Over
    # line with the NB model (corners_pricing); flag OFF keeps the
    # Poisson fixed-line block below byte-identical.
    if _cp.enabled():
        _ngr = (ENR.get(eid) or {}).get("non_goal_rates") or {}
        _mkts = {nm: get_markets(eid, nm) for nm in
                 ("Home Team Total Corners", "Away Team Total Corners",
                  "Corners - Over/Under")}
        for _c in _cp.price_corners(_mkts, _ngr, thin=md["thin"]):
            _c.pop("confidence"); _c.pop("calibrated_edge")
            _c.pop("model_mu"); _c.pop("p_win"); _c.pop("p_push")
            cands.append(_c)
    elif md["corners"]:
        hcl, acl, tcl, cn = md["corners"]
        for mname, lam_c, side in (("Home Team Total Corners", hcl, "Home"),
                                   ("Away Team Total Corners", acl, "Away")):
            m = get_markets(eid, mname)
            for line in (3.5, 4.5):
                k = "Over %s" % line
                if k in m and ("Under %s" % line) in m:
                    p = 1 - sum(pois(lam_c, kk) for kk in range(int(line) + 1))
                    add(f"{side} Corners Over {line}", "corners", mname, spec_total(line), k,
                        p, [m[k], m["Under %s" % line]], 0, conf_extra=4)
        m = get_markets(eid, "Corners - Over/Under")
        for line in (7.5, 8.5, 9.5):
            k = "Over %s" % line
            if k in m and ("Under %s" % line) in m:
                p = 1 - sum(pois(tcl, kk) for kk in range(int(line) + 1))
                add(f"Total Corners Over {line}", "corners", "Corners - Over/Under", spec_total(line), k,
                    p, [m[k], m["Under %s" % line]], 0, conf_extra=4)
    # Shots on Target (Phase 1, 10 Dec 2026): team + match SoT Over
    # lines from the SoT lambdas (build_model), Poisson on the lambdas
    # — the corners block above is the template, except lines are read
    # off the offered market (the book offers 6.5-11.5 on the match
    # total) and whole lines carry push value like the 2H totals.
    # 1st-half SoT and SoT 1X2 markets are not priced (no half-split
    # rates, no count-comparison model — same as Corners 1X2).
    # Flag-gated. No confidence discount: the corners -4 is
    # corners-only.
    if gs.phase1_new_families_enabled() and md.get("sot"):
        _hsl, _asl, _tsl, _sn = md["sot"]
        for _mname, _lam_s, _tag in (("Home Team Shots on Target O/U", _hsl, "Home SoT"),
                                     ("Away Team Shots on Target O/U", _asl, "Away SoT"),
                                     ("Shots on Target Over/Under", _tsl, "Total SoT")):
            _m = get_markets(eid, _mname)
            if not _m: continue
            for _oc in sorted(_m.keys()):
                _mm = re.match(r'Over\s+(\d+(?:\.\d+)?)', _oc)
                if not _mm: continue
                _line = float(_mm.group(1))
                _uk = "Under %s" % _mm.group(1)
                if _uk not in _m: continue
                _win, _push = p_over(_lam_s, _line)
                if _push > 0:
                    _val = _win + 0.5 * _push
                    _fair = 1.0 / _val if _val > 0 else 999
                    _tis, _ = ti([_m[_oc], _m[_uk]])
                    cands.append(dict(label=f"{_tag} Over {_mm.group(1)}", family="shots_on_target",
                                      market=_mname, specifier="total=%s" % _mm.group(1),
                                      outcome=_oc, raw=_val, odds=_m[_oc], imp=_tis[0],
                                      edge=_win * (_m[_oc] - _fair) * 100, ev=True, conf_extra=0,
                                      in_set=True, not_lose=_val, market_name=_mname,
                                      p_win=_win, p_push=_push))
                else:
                    add(f"{_tag} Over {_mm.group(1)}", "shots_on_target", _mname,
                        "total=%s" % _mm.group(1), _oc, _win, [_m[_oc], _m[_uk]], 0)
    # Asian Handicap: name "Handicap", desc "Asian Handicap ..." (vs 3-way "Handicap X:Y")
    ah_entries = [m for m in EV_BY_ID[eid].get("odds", {}).get("markets", [])
                  if m.get("name") == "Handicap" and "Asian Handicap" in str(m.get("desc"))]
    # F-225: mdg_ah is None when the blend cannot be inverted within
    # tolerance — then no AH line is priced on this fixture at all.
    if ah_entries and mdg_ah is not None:
        # D1 fix (3 Dec 2026): the book's outcome keys carry the line,
        # e.g. "Home (-0.5)" / "Away (+0.5)" — bare "Home"/"Away" never
        # occur, so the old `if "Home" not in outs` guard skipped EVERY
        # AH market (zero AH candidates on 83/99 fixtures). Match by
        # side prefix, exactly as build_batch5.py already does, and
        # record the FULL outcome key as the candidate's outcome: the
        # merge's find_market_entry and the booking bind match on the
        # outcome key inside the market's outcomes dict, so a bare
        # "Home" would bind to nothing. (No local `import re` here:
        # `re` is imported at module level; a local import would make
        # `re` a function-local and break the D5 OR block below on
        # fixtures with no AH market — UnboundLocalError, found by
        # the 3 Dec baseline suite.)
        for m in ah_entries:
            desc = str(m.get("desc"))
            mm = re.search(r"Asian Handicap\s+([+-]?\d+(?:\.\d+)?)", desc)
            if not mm: continue
            line = float(mm.group(1))  # HOME handicap as printed
            mid_e = str(m.get("id"))
            outs = m.get("outcomes", {})
            home_key = next((k for k in outs if k.startswith("Home")), None)
            away_key = next((k for k in outs if k.startswith("Away")), None)
            if home_key is None or away_key is None: continue
            # P(home covers line) from margin distribution: P(home margin > -line)... AH home wins if (home goals + line) > away goals, i.e. margin > -line
            # quarter lines not handled; use exact-line handling: P(win) + 0.5*P(push)
            def ah_prob(home_line):
                # home margin + home_line > 0 -> win; == 0 -> push
                pw = sum(p for d, p in mdg_ah.items() if d + home_line > 0)
                pp = sum(p for d, p in mdg_ah.items() if abs(d + home_line) < 1e-9)
                return pw, pp
            pw_h, pp_h = ah_prob(line)
            val_h = pw_h + 0.5 * pp_h
            fair_h = 1.0 / val_h if val_h > 0 else 999
            tis, _ = ti([outs[home_key], outs[away_key]])
            dom_h = ph >= 0.55
            cands.append(dict(label=f"AH Home {line:+g}", family="asian_handicap", market="Handicap",
                              specifier="hcp=%s" % (int(line) if line == int(line) else line),
                              outcome=home_key, raw=val_h, odds=outs[home_key], imp=tis[0],
                              edge=pw_h * (outs[home_key] - fair_h) * 100, ev=True, conf_extra=0,
                              in_set=(line >= 1.0 or dom_h), not_lose=val_h, market_name="Handicap",
                              _mid=mid_e, p_win=pw_h, p_push=pp_h))
            # Away covers iff the AWAY margin (-d) plus the away line
            # (-line) is > 0, i.e. d + line < 0; push iff d + line == 0.
            # (ah_prob(-line) added -line to the HOME margin, which
            # prices the mirror-image fixture — home/away lambdas
            # swapped — and inflated every Away AH probability.)
            pw_a = sum(p for d, p in mdg_ah.items() if d + line < 0)
            pp_a = sum(p for d, p in mdg_ah.items() if abs(d + line) < 1e-9)
            val_a = pw_a + 0.5 * pp_a
            fair_a = 1.0 / val_a if val_a > 0 else 999
            dom_a = pa >= 0.55
            cands.append(dict(label=f"AH Away {-line:+g}", family="asian_handicap", market="Handicap",
                              specifier="hcp=%s" % (int(line) if line == int(line) else line),
                              outcome=away_key, raw=val_a, odds=outs[away_key], imp=tis[1],
                              edge=pw_a * (outs[away_key] - fair_a) * 100, ev=True, conf_extra=0,
                              in_set=((-line) >= 1.0 or dom_a), not_lose=val_a, market_name="Handicap",
                              _mid=mid_e, p_win=pw_a, p_push=pp_a))
    # To Qualify (cup ties; single-leg only — a two-legged tie must not be
    # priced with the single-leg formula. Mirrors build_batch5.py's guard:
    # the DBU Pokalen QF is two-legged, so it is skipped (audit D-F4).)
    tq = get_markets(eid, "To Qualify")
    two_legged_tie = "DBU Pokalen" in FIX[eid].get("league", "")
    if two_legged_tie:
        md["tq_skipped_two_legged"] = True
    if tq and "Home" in tq and "Away" in tq and not two_legged_tie:
        # qualification ~ win in 90 + ET/penalties; use blended: P(qualify) ~ ph + 0.5*pd for home
        qh = ph + 0.5 * pd; qa = pa + 0.5 * pd
        # NE31: the To Qualify in_set 65% qualifier is gone (it is the
        # removed bar's number, gating the candidate out of the main
        # pool). To Qualify as a FAMILY stays; the favourite-side
        # distinction is not a probability bar.
        add("To Qualify Home", "to_qualify", "To Qualify", "", "Home", qh, [tq["Home"], tq["Away"]], 0,
            in_set=True)
        add("To Qualify Away", "to_qualify", "To Qualify", "", "Away", qa, [tq["Home"], tq["Away"]], 1,
            in_set=True)
    # Result & Total Goals combos (Over-side only)
    rt = get_markets(eid, "1X2 & Over/Under")
    if rt:
        for line in (1.5, 2.5):
            p_ov = p_over(lam, line)[0]
            for side, pwin, tag in (("Home", ph, "Home"), ("Away", pa, "Away")):
                k = f"{tag} & Over {line}"
                if k in rt:
                    # exact grid joint (Fix 1): P(side AND Over line) summed
                    # over the Poisson grid — no independence assumption.
                    p_joint = p_joint_exact(md["lh"], md["la"], side, line, over=True)
                    # de-vig over the 6 outcomes of this line's market
                    keys = [f"{t} & Over {line}" for t in ("Home", "Draw", "Away")] + \
                           [f"{t} & Under {line}" for t in ("Home", "Draw", "Away")]
                    if all(kk in rt for kk in keys):
                        tis, _ = ti([rt[kk] for kk in keys])
                        imp = tis[keys.index(k)]
                        cands.append(dict(label=f"{side} & Over {line}", family="result_and_totals",
                                          market="1X2 & Over/Under", specifier="total=%s" % line,
                                          outcome=k, raw=p_joint, odds=rt[k], imp=imp,
                                          edge=(p_joint - imp) * 100, ev=False, conf_extra=0,
                                          in_set=True, not_lose=p_joint, market_name="1X2 & Over/Under"))
    # OR-markets 854-859 (D5 fix, 3 Dec 2026): "Home/Away/Draw Team Or
    # Over/Under X.5" (Yes/No) were never priced by any builder, though
    # offered on 77/125 fixtures. Priced here into result_and_totals
    # (a result-or-goals combo family): P(side OR total-line) =
    # P(side) + P(line) - P(side AND line), with the joint from the
    # exact Poisson grid (Fix 1) and the side marginal from the same
    # grid (Skellam p_1x2) — never the blended 1X2, so all three terms
    # share one distribution. Over-side Yes is in-set; Under-side Yes
    # and every No are priced but out-of-set (Under-direction, banned
    # by rule 17, never selected).
    # Pure-grid side marginals (Skellam from the model lambdas).
    ph_s, pd_s, pa_s = p_1x2(md["lh"], md["la"])
    for me in EV_BY_ID[eid].get("odds", {}).get("markets", []):
        mname = me.get("name") or ""
        if " Or Over " not in mname and " Or Under " not in mname: continue
        mdesc = str(me.get("desc") or "")
        mm = re.search(r"(Over|Under)\s+(\d+(?:\.\d+)?)", mdesc)
        if not mm: continue
        over = mm.group(1) == "Over"
        line = float(mm.group(2))
        if mname.startswith("Home"): p_side, side = ph_s, "Home"
        elif mname.startswith("Away"): p_side, side = pa_s, "Away"
        elif mname.startswith("Draw"): p_side, side = pd_s, "Draw"
        else: continue
        outs = me.get("outcomes", {})
        if "Yes" not in outs or "No" not in outs: continue
        p_line = p_over(lam, line)[0] if over else 1 - p_over(lam, line)[0]
        p_joint = p_joint_exact(md["lh"], md["la"], side, line, over)
        p_yes = p_side + p_line - p_joint
        spec = "total=%s" % (int(line) if line == int(line) else line)
        add(f"{side} or {'Over' if over else 'Under'} {line:g} (Yes)", "result_and_totals",
            mname, spec, "Yes", p_yes, [outs["Yes"], outs["No"]], 0,
            in_set=over)
        add(f"{side} or {'Over' if over else 'Under'} {line:g} (No)", "result_and_totals",
            mname, spec, "No", 1 - p_yes, [outs["Yes"], outs["No"]], 1,
            in_set=False)
    return cands

NEWS_RESULT_MIXED = {"sr:match:74069162", "sr:match:76314466"}
RESULT_FAMS = {"1x2", "double_chance", "draw_no_bet", "asian_handicap", "to_qualify", "result_and_totals"}
def p_win_for_pick(pick, md):
    """D3 fix (3 Dec 2026): the verdict's p_win is ALWAYS the SELECTED
    side's 1X2 win probability — the audit's NE7 convention (see
    goal_verifier_evidence._oriented_model_probs, which reads p_win as
    the selected side's win prob). The old code recorded the home win
    probability for every pick (only DNB-Away corrected), so every
    Away-side DC/DNB leg was audited and merged on the wrong side
    (Wales v Spain X2: rule-25 EV -86.4 instead of ~-1.7). DC 12 has no
    single side; _selected_side resolves it to home, so p_win=ph keeps
    the orientation consistent. Draw-side / Yes-No outcomes (OR Draw,
    BTTS, totals) have no selected 1X2 side; the home win probability
    stays as the anchor."""
    if pick is None: return round(md["ph"], 3)
    fam = pick.get("family")
    out = (pick.get("outcome") or "")
    # 2H Double Chance retired to family "halves" (6 Dec 2026
    # taxonomy ruling), so the DC orientation branch now
    # discriminates on the market name, not the family key.
    if fam == "double_chance" or pick.get("market") == "2nd Half - Double Chance":
        if out.startswith("Draw or Away"): return round(md["pa"], 3)
        return round(md["ph"], 3)  # 1X and 12 (12 resolves to home)
    text = (out + " " + (pick.get("market") or "")).lower()
    if out.startswith("Away") or "away team or" in text or "away or" in text:
        return round(md["pa"], 3)
    if out.startswith("Home") or "home team or" in text or "home or" in text:
        return round(md["ph"], 3)
    return round(md["ph"], 3)
def news_for(c):
    n = PREV[c["eid"]]["news"]
    if c["eid"] in NEWS_RESULT_MIXED and c["family"] in RESULT_FAMS:
        return 40  # winner mixed across previews; goals agree, result does not
    return n
def score_cand(c, md):
    raw_pct = c["not_lose"] * 100
    # NE28 (F4): the thin-data -5 lives in exactly one place —
    # goat_scoring.confidence_from_raw — called here with thin=...;
    # never subtract 5 inline. Corners carry their -4 via conf_extra.
    conf = gs.confidence_from_raw(raw_pct, c["imp"] * 100,
                                  extra_discount_pts=c.get("conf_extra", 0),
                                  thin=md["thin"])
    conf = round(conf, 1)
    # v4 (NE1): value_edge is the CALIBRATED edge — one definition
    # (adjudication defect 3). Non-EV: confidence - margin-removed
    # implied. EV: the EV edge with the band-discounted win
    # probability (rule 25: never the not-lose edge). Discount = the
    # total actually applied to the confidence, applied once.
    if c["ev"]:
        discount = raw_pct - conf
        fam = c["family"]
        if fam == "draw_no_bet":
            ce = gs.calibrated_ev_edge(c["raw"], c["odds"], discount,
                                       p_draw=md["pd"], kind="dnb")
        elif fam == "double_chance":
            ce = gs.calibrated_ev_edge(c["raw"], c["odds"], discount,
                                       kind="dc")
        else:  # asian_handicap / totals whole lines (push)
            ce = gs.calibrated_ev_edge(c["p_win"], c["odds"], discount,
                                       p_push=c["p_push"], kind="ah")
    else:
        ce = gs.calibrated_edge(conf, c["imp"] * 100)
    ve = round(ce, 1)
    nw = news_for(c)
    total, ecomp = score(ce, conf, md["data"], lowvar(raw_pct), nw)
    return dict(conf=conf, value_edge=ve, total=total, edge_comp=ecomp,
                # D-75 (F-283): record the probability the confidence was
                # computed from, so the evidence audit can re-derive it.
                # Batches 1-3 always use the not-lose probability here.
                conf_basis=round(raw_pct, 1),
                breakdown=dict(edge=ecomp, confidence=conf, data=md["data"],
                               lowvar=lowvar(raw_pct), news=nw,
                               total=total))

# ---------------- family evaluation text ----------------
# Phase 1 (10 Dec 2026): 22 keys (21 whitelist + 1 cut).
# Cut: cards_shots_fouls_offsides only. Phase 1 adds
# anytime_goalscorer, shots_on_target and draw_or_btts, and moves
# asian_totals CUT -> WHITELIST. (This driver's register had 17 keys
# before Phase 1 — no second_half_goals family, unlike batch 4; the
# second_half_goals entry below records the halves filing, it is not
# a priced family here.)
FAM_KEYS = ["1x2", "double_chance", "draw_no_bet", "asian_handicap", "handicap_3way", "totals",
            "asian_totals", "team_totals", "btts", "both_halves", "halves", "result_and_totals",
            "goal_bounds", "excluded_number_of_goals", "to_qualify", "corners",
            "second_half_goals",
            "anytime_goalscorer", "shots_on_target", "draw_or_btts",
            "clean_sheet", "cards_shots_fouls_offsides"]

def build_families(eid, md, cands, pick):
    fams = {}
    by_fam = {}
    for c in cands:
        by_fam.setdefault(c["family"], []).append(c)
    def summ(fam):
        cs = by_fam.get(fam, [])
        if not cs: return None
        parts = []
        for c in sorted(cs, key=lambda x: -x["raw"])[:6]:
            # DNB (audit A-F4): print the push-adjusted value the board
            # scores on (c["not_lose"]), not the stored outright win prob
            # (c["raw"]) — stored raw is unchanged.
            p = c["not_lose"] if fam == "draw_no_bet" else c["raw"]
            parts.append(f"{c['label']} @{c['odds']} P {p*100:.1f}% imp {c['imp']*100:.1f}%")
        return "; ".join(parts)
    # 1x2
    s = summ("1x2")
    fams["1x2"] = dict(selected=(pick and pick["family"] == "1x2"),
        reason=(f"Model H {md['ph']*100:.1f}% / D {md['pd']*100:.1f}% / A {md['pa']*100:.1f}% vs margin-removed implied H {md['ph0']*100:.1f}% / D {md['pd0']*100:.1f}% / A {md['pa0']*100:.1f}%. " + (s or "Not offered.") + (" SELECTED." if pick and pick["family"] == "1x2" else " Not selected: no 1X2 line outscores the pick.")))
    s = summ("double_chance")
    fams["double_chance"] = dict(selected=(pick and pick["family"] == "double_chance"),
        reason=("EV method (rule 25). " + (s or "Not offered on the live book.") + (" SELECTED." if pick and pick["family"] == "double_chance" else " Not selected: no DC line outscores the pick.")))
    s = summ("draw_no_bet")
    fams["draw_no_bet"] = dict(selected=(pick and pick["family"] == "draw_no_bet"),
        reason=("EV method (rule 25): fair DNB odds = (1-P(draw))/P(win). " + (s or "Not offered on the live book.") + (" SELECTED." if pick and pick["family"] == "draw_no_bet" else " Not selected.")))
    s = summ("asian_handicap")
    # F-225: AH is priced off the blended-basis re-solve, never the pure
    # grid; the note records the basis (or the skip when the blend
    # cannot be inverted within tolerance).
    ah_note = (" " + md["ah_note"]) if md.get("ah_note") else ""
    fams["asian_handicap"] = dict(selected=(pick and pick["family"] == "asian_handicap"),
        reason=("Priced from the blended-basis goals margin distribution (whole lines: value = P(win) + 1/2 P(push)). " + (s or "No Asian Handicap market offered.") + (" SELECTED." if pick and pick["family"] == "asian_handicap" else " Not selected: no AH line outscores the pick.") + ah_note))
    # handicap 3way
    h3 = market_entry(eid, "Handicap", "Handicap 1:0") or market_entry(eid, "Handicap", "Handicap 0:1")
    if h3:
        outs = h3.get("outcomes", {})
        fams["handicap_3way"] = dict(selected=False,
            reason=f"Priced: {h3.get('desc')} outcomes {outs}. Not in the rule-19 low-variance set; evaluated, not selected.")
    else:
        fams["handicap_3way"] = dict(selected=False, reason="No 3-way Handicap market offered on the live book.")
    s = summ("totals")
    # FIX (5 Dec 2026): lam_book is None when the fixture has no
    # Over/Under 2.5 on the live book — format it as n/a, not :.2f.
    lam_book_txt = f"{md['lam_book']:.2f}" if md["lam_book"] is not None else "n/a"
    fams["totals"] = dict(selected=(pick and pick["family"] == "totals"),
        reason=(f"Poisson lambda_total {md['lam']:.2f} (book-implied {lam_book_txt} where available, league mean {md['league_lam']:.2f}). " + (s or "Not offered.") + (" SELECTED." if pick and pick["family"] == "totals" else " Under-direction lines priced and banned by rule 17 (never selected).")))
    # NE13: the "banned by rule 17" sentence used to be unconditional
    # here; the merge's fix-9 check excludes any family whose reason
    # contains it, so a SELECTED totals family was excluded from the
    # eligible scores ("selected family has no eligible score" — 2 of 30
    # 2 Dec fixtures). The sentence now appears only when totals is NOT
    # selected, like every other family's ban note in this driver.
    # asian_totals — Phase 1 (10 Dec 2026): moved CUT -> WHITELIST.
    # Priced from a distinct "Asian Total" market when one is offered
    # (this driver already had the builder); whole-line Over/Under
    # lines are priced under "totals" (D6). No distinct Asian Totals
    # market was offered on 9+10 Dec, so the entry records "not
    # offered" in-window — the F-226 cut reason (no separate price)
    # does not hold in code any more.
    s = summ("asian_totals")
    fams["asian_totals"] = dict(selected=(pick and pick["family"] == "asian_totals"),
        reason=(s or "No distinct Asian Totals market offered (Over/Under covers the lines).") + (" SELECTED." if pick and pick["family"] == "asian_totals" else " Not selected."))
    # anytime_goalscorer — Phase 1 (10 Dec 2026): registered and
    # mapped, never priced — there is no player-level pricing model
    # (the enrichment is team-level). Evaluated, not selected.
    s = summ("anytime_goalscorer")
    fams["anytime_goalscorer"] = dict(selected=False,
        reason=((s or "No player-level pricing model — no per-player scoring rates exist.") + " Not selected."))
    # shots_on_target — Phase 1 (10 Dec 2026): priced from the SoT
    # lambdas (build_model) when the Phase 1 flag is on and the
    # fixture has SoT rates; 1st-half SoT and SoT 1X2 markets are not
    # priced (no half-split rates, no count-comparison model).
    s = summ("shots_on_target")
    if md.get("sot"):
        fams["shots_on_target"] = dict(selected=(pick and pick["family"] == "shots_on_target"),
            reason=(f"SoT lambdas H {md['sot'][0]:.1f} / A {md['sot'][1]:.1f} / total {md['sot'][2]:.1f} (last-5, n={md['sot'][3]}, shrunk to league mean). " + (s or "No SoT lines priced.") + (" SELECTED." if pick and pick["family"] == "shots_on_target" else " Not selected.")))
    else:
        fams["shots_on_target"] = dict(selected=False, reason="No SoT data/market: fixture offers no SoT market or no last-5 SoT data.")
    # draw_or_btts — Phase 1 (10 Dec 2026): priced from the exact
    # Poisson grid (P(draw) + P(BTTS) - P(draw AND BTTS)) when the
    # Phase 1 flag is on.
    s = summ("draw_or_btts")
    fams["draw_or_btts"] = dict(selected=(pick and pick["family"] == "draw_or_btts"),
        reason=("Joint probabilities from the exact Poisson grid (no independence assumption). " + (s or "Not offered.") + (" SELECTED." if pick and pick["family"] == "draw_or_btts" else " Not selected.")))
    s = summ("team_totals")
    fams["team_totals"] = dict(selected=(pick and pick["family"] == "team_totals"),
        reason=(f"Team lambdas H {md['lh']:.2f} / A {md['la']:.2f}. " + (s or "Not offered.") + (" SELECTED." if pick and pick["family"] == "team_totals" else " Not selected.")))
    s = summ("btts")
    fams["btts"] = dict(selected=(pick and pick["family"] == "btts"),
        reason=(f"Model BTTS Yes {(1-pois(md['lh'],0))*(1-pois(md['la'],0))*100:.1f}%. " + (s or "Not offered.") + (" SELECTED." if pick and pick["family"] == "btts" else " Not selected; BTTS No is Under-direction, banned by rule 17.")))
    s = summ("both_halves")
    # D-18 (10 Dec 2026): the family record states the measured rate
    # with its sample sizes, or that the market is unavailable.
    _bh = md.get("bh_measured")
    _bh_offered = bool(get_markets(eid, "Both Halves Under X.5"))
    if not _bh_offered:
        _bh_txt = "Not offered. "
    elif _bh is not None:
        _bh_txt = (f"Measured Both Halves Under 1.5 - No rate {_bh[0]*100:.1f}% "
                   f"(home n={_bh[1]}, away n={_bh[2]}, {_bh[3]}). ")
    else:
        _bh_txt = ("Both Halves Under 1.5 unavailable — no half-time rate "
                   "(Not publicly available). ")
    fams["both_halves"] = dict(selected=(pick and pick["family"] == "both_halves"),
        reason=(_bh_txt + ((s + " ") if s else "") + ("SELECTED." if pick and pick["family"] == "both_halves" else "Not selected; Both Halves Under 1.5 Yes is Under-direction, banned by rule 17.")))
    s = summ("halves")
    fams["halves"] = dict(selected=(pick and pick["family"] == "halves"),
        reason=(f"Half lambdas 1H {md['l1']:.2f} / 2H {md['l2']:.2f} (halves n={md['halves_n']}" + (", quarantined — n<3 both sides, rates are the 45/55 season split, no halves signal" if md.get("halves_quarantined") else "") + "). " + (s or "Not offered.") + (" SELECTED." if pick and pick["family"] == "halves" else " Not selected.")))
    # Phase 1: this driver files 2H totals under halves (2H Over 0.5/1.5
    # priced as halves — pre-existing driver filing, not changed here).
    # The family is recorded evaluated-not-selected so the register is
    # uniform (22 keys) across all drivers.
    fams["second_half_goals"] = dict(
        selected=False,
        reason=("Second-half goals are priced under halves in this driver "
                "(2H Over lines filed as halves); no separate "
                "second_half_goals candidate is scored."))
    s = summ("result_and_totals")
    # D5: Or-GG / Or-Clean-Sheet markets (860-865) are offered but have
    # no joint model in this driver — recorded evaluated-not-selected,
    # never silently skipped. "Draw Or GG/NG" is NOT in this list any
    # more: Phase 1 prices it under its own family, draw_or_btts.
    # The Or-Clean-Sheet names are not in this list either:
    # D-27 prices them under clean_sheet.
    or_unpriced = [nm for nm in ("Home Team Or GG/NG", "Away Team Or GG/NG") if has_market(eid, nm)]
    or_note = (" Or-GG markets offered but not priced (no joint model for "
               "BTTS OR combos) — evaluated, not selected." if or_unpriced else "")
    fams["result_and_totals"] = dict(selected=(pick and pick["family"] == "result_and_totals"),
        reason=("Joint probabilities from the exact Poisson grid (no independence assumption). " + (s or "Not offered.") + or_note + (" SELECTED." if pick and pick["family"] == "result_and_totals" else " Not selected; Under-side combos are Under-direction, banned by rule 17.")))
    s = summ("goal_bounds")
    fams["goal_bounds"] = dict(selected=(pick and pick["family"] == "goal_bounds"),
        reason=("De-vigged over the exact-total partition (ranges overlap). " + (s or "Not offered.") + (" SELECTED." if pick and pick["family"] == "goal_bounds" else " Not selected; low Goal Bounds ranges are Under-direction, banned by rule 17.")))
    s = summ("excluded_number_of_goals")
    fams["excluded_number_of_goals"] = dict(selected=(pick and pick["family"] == "excluded_number_of_goals"),
        reason=("Exact-total exclusions priced from the book's de-vigged exact-total distribution (FIX 1: P(total != k) = 1 - q(k) off the Goal Bounds partition, not Poisson); margin-removed implied over the six-outcome /5 partition (the six 'not k' fair probs sum to 5). " + (s or "Not offered.") + (" SELECTED." if pick and pick["family"] == "excluded_number_of_goals" else " Not selected; the '5+' outcome is total <= 4, i.e. Under-direction, banned by rule 17 and never priced.")))
    # clean_sheet — D-27 (10 Dec 2026): team / win-to-nil / half-scoped
    # / Or-Any clean sheets, all priced off the one exact Poisson grid.
    s = summ("clean_sheet")
    _cs_offered = any(has_market(eid, nm) for nm in (
        "Home Team Clean Sheet", "Away Team Clean Sheet",
        "Home Team Win To Nil", "Away Team Win To Nil",
        "HT Home to Win to Nil Yes/No", "HT Away to Win to Nil Yes/No",
        "Home Or Any Clean Sheet", "Away Or Any Clean Sheet",
        "Draw Or Any Clean Sheet", "1st Half - Home Clean Sheet",
        "1st Half - Away Clean Sheet", "2nd Half - Home Clean Sheet",
        "2nd Half - Away Clean Sheet",
        "2nd Half Home to Win to Nil Y/N",
        "2nd Half Away to Win to Nil Y/N"))
    fams["clean_sheet"] = dict(selected=(pick and pick["family"] == "clean_sheet"),
        reason=("Clean-sheet probabilities from the exact Poisson grid (no independence assumption). " + (s or "Not offered.") + (" SELECTED." if pick and pick["family"] == "clean_sheet" else " Not selected.")) if s else
        (("Clean Sheet offered but not priced: D-27 rollout flag off (GOAT_D27_NEW_MARKETS unset). Not selected.")
         if _cs_offered and not gs.d27_new_markets_enabled() else
         "Clean-sheet probabilities from the exact Poisson grid (no independence assumption). Not offered. Not selected."))
    s = summ("to_qualify")

    sel = pick and pick["family"] == "to_qualify"
    if md.get("tq_skipped_two_legged"):
        tq_reason = "Not priced — two-legged tie (the single-leg formula does not apply)."
    elif s:
        tq_reason = "Qualification prob ~ P(win) + 1/2 P(draw). " + s
    else:
        tq_reason = "No To Qualify market offered (not a cup tie on the live book)."
    fams["to_qualify"] = dict(selected=bool(sel),
        reason=tq_reason + (" SELECTED." if sel else " Not selected."))
    s = summ("corners")
    if md["corners"]:
        fams["corners"] = dict(selected=(pick and pick["family"] == "corners"),
            reason=(f"Corner lambdas H {md['corners'][0]:.1f} / A {md['corners'][1]:.1f} / total {md['corners'][2]:.1f} (last-5, n={md['corners'][3]}, shrunk to league mean 4.75/team). " + (s or "No corner lines priced.") + (" SELECTED." if pick and pick["family"] == "corners" else " Not selected.")))
    else:
        fams["corners"] = dict(selected=False, reason="No corner data/market: fixture offers no corner market or no last-5 corner data.")
    # cards/shots/fouls/offsides
    enr = ENR.get(eid, {})
    ngr = enr.get("non_goal_rates", {}) if isinstance(enr, dict) else {}
    if ngr.get("home") and ngr.get("away"):
        def avg(side, key):
            pm = (ngr.get(side) or {}).get("per_match") or []
            if not pm: return None
            return sum(x.get(key) or 0 for x in pm) / len(pm)
        fams["cards_shots_fouls_offsides"] = dict(selected=False,
            reason=(f"Last-5 rates (min sample 5, shrunk to league mean below that; n=2 quarantined): cards H {avg('home','yellow_cards_for')} / A {avg('away','yellow_cards_for')}; shots on target H {avg('home','shots_on_target_for')} / A {avg('away','shots_on_target_for')}; fouls H {avg('home','fouls_for')} / A {avg('away','fouls_for')}; offsides H {avg('home','offsides_for')} / A {avg('away','offsides_for')}. No cards/shots/fouls/offsides line is in the rule-19 low-variance set; evaluated, not selected."))
    else:
        fams["cards_shots_fouls_offsides"] = dict(selected=False,
            reason="No last-5 cards/shots/fouls/offsides data (fixture offers no such market); rates Not publicly available - evaluated, not selected.")
    # NE13 (fix 9): every evaluated family records its numeric
    # combined_score — the same score() this driver already computed for
    # each candidate (calibrated edge, v4). The selected family records
    # the pick's own score (== the verdict's combined_score); every other
    # family records its best ELIGIBLE line's score: the max combined
    # score over the family's in-set (rule-19 low-variance set)
    # candidates. This driver never creates Under-direction candidates,
    # so in-set is the whole eligibility core here. A family with no
    # eligible line records 0.0 (numeric, never top). Recording the max
    # over ALL lines instead would flag the pick as outscored by
    # never-selectable lines (out-of-set near-certainties at 1.01-1.04
    # — 19/28 such false flags on batch 6 under that definition).
    # No score is recomputed here — values are copied from
    # c["score"]["total"], which score_cand() set via score().
    for fam, d in fams.items():
        if pick is not None and pick["family"] == fam:
            d["combined_score"] = round(pick["score"]["total"], 2)
        else:
            cs = [c for c in by_fam.get(fam, []) if c["in_set"]]
            d["combined_score"] = (round(max(c["score"]["total"] for c in cs), 2)
                                   if cs else 0.0)
        # NE25: the family's best line — the in-set argmax by combined
        # score (the line whose score the family records; for the
        # pick's family, the argmax, which may differ from the pick).
        # The reason text above lists the top lines by RAW probability,
        # which is a different ordering — never parse it for sourcing.
        elig = [c for c in by_fam.get(fam, []) if c["in_set"]]
        d["best_line"] = (best_line_dict(
            eid, max(elig, key=lambda c: c["score"]["total"]))
            if elig else None)
    return fams

# ---------------- main ----------------
def level_of(league, home="", away=""):
    # F-227: team-name-aware. "Premier League Cup" carries no U21 marker
    # in the league name, so a U21 team name must count as well.
    if "Women" in league: return "Women's"
    text = " ".join([league, home or "", away or ""])
    if re.search(r"\bu21\b", text, re.IGNORECASE): return "U21"
    if re.search(r"\bu23\b", text, re.IGNORECASE): return "U23"
    return "Senior"

verdicts = []
# Story at merge time (Option A, 8 Dec 2026): persist the full scored
# candidate list per fixture so the merge can run decide_pick's near-tie
# rule over it. The merge CANNOT reconstruct candidates from
# evaluated_families best_lines (measured on the 8 Dec board: the
# best_line pool misses 12/23 story candidates on the batch-6 oracle).
# This is data plumbing, NOT a story-logic change: this driver still
# never loads story_verdicts.json and still never calls decide_pick.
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


ALL_CANDS = {}
for eid in IDS:
    fx = FIX[eid]
    ev = EV_BY_ID[eid]
    md = build_model(eid)
    cands = build_cands(eid, md)
    for c in cands:
        c["eid"] = eid
    # best Under-direction candidate (for pivot detection): any candidate whose label is an Under
    # (we never create Under candidates; the "best would-be Under" is inferred from totals: if P(Under 2.5) is the strongest market)
    # score all candidates
    scored = []
    for c in cands:
        s = score_cand(c, md)
        c["score"] = s
        raw_pct = c["not_lose"] * 100
        # NE31: the 65% raw-probability bar is REMOVED ENTIRELY (Peter,
        # 5 Dec 2026: no cap or gating anything). Eligibility is the
        # low-variance family set only; a sub-65% market the data
        # supports is selectable on the same footing as any other.
        elig = c["in_set"]
        c["eligible"] = elig
        scored.append(c)
    elig = [c for c in scored if c["eligible"]]
    # Phase 3 (10 Dec 2026, GOAT_PHASE3_EDGE_GATE ON): gate the pick
    # pool FIRST at calibrated edge > 0 (c["score"]["value_edge"] IS
    # the calibrated edge). The story picks from the survivors at
    # merge time; the rule-21 fallback below must NOT rescue an
    # ungated pick while the flag is ON. _gate_no_bet records the
    # No-bet reason for the NO_BET path below: (code, rationale) when
    # the gate emptied the pool, else None. Flag OFF: elig is exactly
    # as before and _gate_no_bet stays None.
    _gate_no_bet = None
    if gs.phase3_edge_gate():
        _n_elig = len(elig)
        elig = [c for c in elig
                if gs.edge_gate_passes(c["score"]["value_edge"])]
        if not elig and scored:
            if _n_elig > 0:
                _gate_no_bet = (
                    "no_positive_edge",
                    "No story-aligned market with positive edge "
                    "(Phase 3 edge gate: every eligible candidate "
                    "at or below 0).")
            else:
                _gate_no_bet = (
                    "no_positive_edge",
                    "No eligible candidate (none cleared the 50% "
                    "floor); the edge gate does not rescue an "
                    "ungated pick (Phase 3).")
    # Story at merge time (Option A): snapshot the full scored list
    # now (before pick/pivot logic) so the merge has every candidate
    # with its calibrated edge.
    _snap = _snapshot_candidates(
        {"ph": md["ph"], "pd": md["pd"], "pa": md["pa"], "lh": md["lh"], "la": md["la"]}, scored)
    if _snap is not None:
        ALL_CANDS[eid] = _snap
    else:
        print("WARNING: candidates snapshot failed for %s — merge-time story skipped" % eid)
    # NE31: the NE28 F5 halves-shippable exclusion is gone with the
    # 65% bar (a halves candidate on a small sample no longer needs
    # a shrunk rate >= 65% to ship; the shrinkage itself stays).
    # pivot check: is the best raw-prob market an Under? Compute P(Under 2.5) etc.
    p_under25 = 1 - p_over(md["lam"], 2.5)[0]
    pivoted = False
    orig_under = None
    pivot_record = None
    pick = None
    if elig:
        # FIX 6 Dec 2026 (Fix 2, family-dominance): the pick is the max
        # CALIBRATED edge, not the max combined score — the same rule
        # batches 4-6 use via goat_scoring.decide_pick (edge, raw_prob).
        # The calibrated edge already lives on every scored candidate
        # as c["score"]["value_edge"] (score_cand: round of
        # gs.calibrated_edge / gs.calibrated_ev_edge). The old combined
        # key let near-certainties win on Confidence + legacy LowVar
        # (both pure functions of raw probability) despite a negative
        # edge — e.g. Excluded-Goals 0 at 1.04 / edge -15.3.
        pick = max(elig, key=lambda c: (c["score"]["value_edge"],
                                        c["not_lose"] * 100))
        # NE28 (F6, rule 18): if the strongest market overall would be
        # an Under with higher raw prob than the pick, REDIRECT the
        # pick to the dominant team's AH line when one qualifies (raw
        # edge >= +3); else the next-best supported non-Under market.
        # The old code only labelled the pick a pivot when it happened
        # to already be an AH line — it never redirected, which is why
        # no pivot ever landed on AH.
        # NE31: the pivot trigger's p_under25 >= 0.65 condition is gone
        # (batch5/batch6 never had it). The trigger is now purely the
        # outscore-by-5 margin: the Under is the strongest market by
        # more than 5 points of raw probability.
        if p_under25 * 100 > pick["not_lose"] * 100 + 5:
            orig_under = "Over/Under Under 2.5"
            dom = "Home" if md["ph"] >= md["pa"] else "Away"
            ah = [c for c in scored
                  if c["family"] == "asian_handicap"
                  and c["outcome"].startswith(dom)
                  and gs.value_gate_passes(c["edge"])
                  # Phase 3 flag ON: the pivot landing must ALSO clear
                  # the calibrated edge gate — the +3 above reads the
                  # RAW edge, which can pass while the calibrated edge
                  # is at or below 0 (band discount). Without this the
                  # pivot could ship an ungated pick.
                  and (not gs.phase3_edge_gate()
                       or gs.edge_gate_passes(c["score"]["value_edge"]))
                  and c["not_lose"] >= 0.60]
            ah_considered = [
                {"label": c["label"], "odds": c["odds"],
                 "raw_edge": round(c["edge"], 1),
                 "raw_prob": round(c["not_lose"] * 100, 1)}
                for c in scored
                if c["family"] == "asian_handicap" and c["outcome"] == dom]
            if ah:
                # Phase 7 (10 Dec 2026, GOAT_PHASE7_OBJECTIVE=ON): the
                # combined score is reporting-only — the pivot target
                # is the max-calibrated-edge AH line, not the
                # max-combined-score one. Flag OFF: as before.
                ah.sort(key=lambda c: ((c["score"]["value_edge"],
                                        c["not_lose"])
                                       if gs.phase7_objective() else
                                       c["score"]["total"]),
                        reverse=True)
                pick = ah[0]
                pivoted = True
            else:
                # next-best supported market (Under candidates are never
                # built here, so the in-set pool is Under-free by
                # construction). NE31: no 65% bar on the fallback pool.
                # D4 fix (3 Dec 2026): the fallback sorts by COMBINED
                # SCORE, not raw probability — the old not_lose sort
                # landed every pivot on the highest-probability short
                # line (1H/2H Over 0.5, team Over 0.5, DC) even when
                # another market outscored it.
                alt = [c for c in scored
                       if c["in_set"] and c["family"] != "asian_handicap"
                       # Phase 3 flag ON: the pivot fallback landing
                       # must also clear the calibrated edge gate —
                       # else the pivot could ship an ungated pick.
                       # If nothing clears it, the pick stands.
                       and (not gs.phase3_edge_gate()
                            or gs.edge_gate_passes(
                                c["score"]["value_edge"]))]
                if alt:
                    # Phase 7 (10 Dec 2026): the combined score is
                    # reporting-only — the fallback landing is the
                    # max-calibrated-edge line, not the max-combined
                    # one. Flag OFF: as before.
                    alt.sort(key=lambda c: ((c["score"]["value_edge"],
                                            c["not_lose"])
                                           if gs.phase7_objective() else
                                           c["score"]["total"]),
                             reverse=True)
                    pick = alt[0]
                    pivoted = True
            if pivoted:
                pivot_record = {
                    "original_under_market": orig_under,
                    "dominant_team": dom,
                    "ah_considered": ah_considered,
                    "pivot_target": "%s %s @%s" % (
                        pick["market_name"], pick["outcome"], pick["odds"]),
                    "pivot_target_family": pick["family"],
                }
    elif not gs.phase3_edge_gate():
        # no eligible candidate: fall back to best in-set candidate by combined
        # score (rule 21: every fixture gets a selection) — D4 fix: the old
        # (not_lose, total) key picked the shortest line first, same defect
        # as the pivot fallback. Flag OFF only: flag ON the pick stays
        # None and the NO_BET path below runs with the gate reason.
        # Phase 7 (10 Dec 2026, GOAT_PHASE7_OBJECTIVE=ON): the combined
        # score is reporting-only even here — the fallback pick is the
        # max-calibrated-edge line. (With the Phase 3 flag ON this
        # branch does not run at all; with Phase 7 ON and Phase 3 OFF
        # it picks by edge, never by combined score.)
        inset = [c for c in scored if c["in_set"]]
        if inset:
            pick = max(inset, key=lambda c: ((c["score"]["value_edge"],
                                              c["not_lose"])
                                             if gs.phase7_objective() else
                                             (c["score"]["total"],
                                              c["not_lose"])))
        elif scored:
            pool = scored
            pick = max(pool, key=lambda c: ((c["score"]["value_edge"],
                                             c["not_lose"])
                                            if gs.phase7_objective() else
                                            (c["score"]["total"],
                                             c["not_lose"])))
    if pick is None:
        # R21 fix (5 Dec 2026): 'no_markets' is only honest when the
        # listing itself offers no markets. When the S4 odds payload is
        # empty but marketCount_listing > 0, the odds data is void
        # despite the listing — emit 'data_void' (no packet check in
        # R21, max 2 per board) instead of the contradicted 'no_markets'.
        _odds_markets = (ev.get("odds") or {}).get("markets") or []
        _listing = ev.get("marketCount_listing") or 0
        if _gate_no_bet is not None:
            # Phase 3 flag ON: the gate emptied the pool — the reason
            # is the gate, not the odds payload.
            _nb_code, _nb_rat = _gate_no_bet
        elif not _odds_markets and _listing > 0:
            _nb_code = "data_void"
            _nb_rat = (f"No usable odds data was returned for this fixture "
                       f"despite the listing advertising {_listing} markets (data_void).")
        else:
            _nb_code = "no_markets"
            _nb_rat = "No market could be priced on the live book for this fixture (no_markets)."
        verdicts.append(dict(eventId=eid, home=fx["home"], away=fx["away"], league=fx["league"],
            kickoff_wat=fx["kickoff_wat"], verdict="NO_BET", market=None, market_id=None,
            specifier="", outcome=None, odds=None, confidence=None, implied_prob=None,
            raw_prob=None, value_edge=None, raw_edge=None, edge_basis=None,
            rationale=_nb_rat,
            bookAs=None, flag_for_oddsportal=False,
            evaluated_families=build_families(eid, md, cands, None),
            score_breakdown=None, combined_score=None, p_win=round(md["ph"], 3), p_draw=round(md["pd"], 3),
            pivoted=False, thin_data=md["thin"], previews_found=PREV[eid]["n"],
            level=level_of(fx["league"], fx["home"], fx["away"]), market_family=None, original_under_market=None,
            no_bet_reason_code=_nb_code))
        print(f"{eid} {fx['home']} v {fx['away']}: NO_BET {_nb_code}")
        continue
    s = pick["score"]
    # market_id: for AH use the entry's id; else first market with that name
    mid = pick.get("_mid") or market_id(eid, pick["market_name"])
    # weather note
    wnote = ""
    if md["weather"]:
        wnote = f" Weather at kickoff (Open-Meteo, retrieved 5 Dec 2026 03:58 UTC): {md['weather']} - heavy rain/strong wind would only ever drop confidence, never select an Under market."
    fdnote = ""
    if md["fd_covered"]:
        fdnote = f" football-data.co.uk covered (division {md['fd']['division']}, data through {md['fd'].get('data_through')}, league avg {md['league_lam']:.2f} goals)."
    else:
        fdnote = " football-data: not covered."
    # rationale
    pv = PREV[eid]
    # FIX (5 Dec 2026): lam_book is None when no Over/Under 2.5 was
    # offered — format as n/a (same guard as the totals reason).
    lam_book_txt = f"{md['lam_book']:.2f}" if md["lam_book"] is not None else "n/a"
    rat = (f"Model lambda H {md['lh']:.2f} / A {md['la']:.2f} (total {md['lam']:.2f}; book-implied total {lam_book_txt} where available; league mean {md['league_lam']:.2f}) from Bookie Nigeria 1X2 de-vigged H {md['ph0']*100:.1f}%/D {md['pd0']*100:.1f}%/A {md['pa0']*100:.1f}% and gismo season data (retrieved 5 Dec 2026 03:58 UTC). "
           f"Form: {fx['home']} {md['form_h']} (ppg {md['ppg_h']}, pos {md['pos_h']}) vs {fx['away']} {md['form_a']} (ppg {md['ppg_a']}, pos {md['pos_a']}); season Over 2.5 H {md['over25_h']}% / A {md['over25_a']}%. "
           f"Previews ({pv['n']} found, 5 Dec 2026): {pv['note']}. "
           f"{pick['label']} P={pick['not_lose']*100:.1f}% vs margin-removed implied {pick['imp']*100:.1f}% (Bookie Nigeria odds, retrieved 5 Dec 2026 03:30 UTC); confidence {s['conf']} = {pick['not_lose']*100:.1f} - {band_gap(pick['imp']*100)} band" + (" - 4 corners" if pick['family'] == 'corners' else "") + f".{fdnote}{wnote}")
    if pivoted:
        # D4 fix (3 Dec 2026): the rationale must name the ACTUAL
        # landing family — the old sentence always claimed "the
        # dominant team's AH line" even when the fallback landed
        # elsewhere. pivot_record["pivot_target_family"] is the honest
        # field (same wording as batch 6 already uses).
        _pt_fam = (pivot_record or {}).get("pivot_target_family") or ""
        if _pt_fam == "asian_handicap":
            _pt_txt = "the dominant team's AH line"
        else:
            _pt_txt = "the next-best supported market (%s)" % (pivot_record or {}).get("pivot_target", "")
        rat += f" PIVOT (rule 18): the strongest market was the Under-direction {orig_under} (P={p_under25*100:.1f}%), so pivoted to {_pt_txt}."
    if md["thin"]:
        rat += " THIN DATA: data component below 40 - best low-variance market taken, confidence discounted."
    if md.get("ah_note"):
        rat += " " + md["ah_note"]
    # D3 fix (3 Dec 2026): p_win is the SELECTED side's win probability
    # (p_win_for_pick), never unconditionally the home win probability.
    p_win_rec = p_win_for_pick(pick, md)
    v = dict(eventId=eid, home=fx["home"], away=fx["away"], league=fx["league"],
        kickoff_wat=fx["kickoff_wat"], verdict="SELECTION",
        market=pick["market_name"], market_id=mid, specifier=pick["specifier"],
        outcome=pick["outcome"], odds=pick["odds"], confidence=s["conf"],
        implied_prob=round(pick["imp"] * 100, 1), raw_prob=round(pick["not_lose"] * 100, 1),
        value_edge=s["value_edge"], raw_edge=round(pick["edge"], 1),
        edge_basis="EV" if pick["ev"] else "implied",
        rationale=rat,
        bookAs=dict(market_name=pick["market_name"], specifier=pick["specifier"],
                    selection_desc=pick["outcome"], market_id=mid),
        flag_for_oddsportal=abs(s["value_edge"]) > 10,
        evaluated_families=build_families(eid, md, cands, pick),
        score_breakdown=s["breakdown"], combined_score=s["total"],
        p_win=p_win_rec, p_draw=round(md["pd"], 3),
        pivoted=pivoted, thin_data=md["thin"], previews_found=pv["n"],
        level=level_of(fx["league"], fx["home"], fx["away"]), market_family=pick["family"],
        original_under_market=orig_under, pivot_record=pivot_record)
    if pick["label"].startswith("Win Either Half"):
        side = "Home" if "Home" in pick["label"] else "Away"
        v["p_win_h1"] = pick["p_win_h1"]; v["p_win_h2"] = pick["p_win_h2"]
        v["p_win_match"] = pick["p_win_match"]
    if pick["family"] == "both_halves" and pick.get("bh_rate") is not None:
        # D-18: the measured rate rides on the verdict so the board can
        # print it with its sample size (build_report.py).
        v["both_halves_rate"] = pick["bh_rate"]
        v["both_halves_n_home"] = pick["bh_n_home"]
        v["both_halves_n_away"] = pick["bh_n_away"]
        v["both_halves_source"] = pick["bh_source"]
    if pick["family"] == "asian_handicap" and pick.get("p_push") is not None:
        # D2/AH audit: the verifier recomputes the AH EV edge from
        # raw + odds + p_push, so the push probability rides on the
        # verdict (the candidate already carries it).
        v["p_push"] = round(pick["p_push"], 3)
    verdicts.append(v)
    print(f"{eid} {fx['home'][:22]:22s} v {fx['away'][:20]:20s} -> {pick['label']:32s} @{pick['odds']:<5} raw={pick['not_lose']*100:5.1f} conf={s['conf']:5.1f} ve={s['value_edge']:+6.1f} score={s['total']:6.2f} piv={pivoted} thin={md['thin']} fd={md['fd_covered']}")

os.makedirs(os.path.join(BASE, "analysis_results"), exist_ok=True)
out = {"batch": 1, "verdicts": verdicts}
tmp = os.path.join(BASE, "analysis_results/batch_1.json.tmp")
with open(tmp, "w") as f:
    json.dump(out, f, indent=1)
os.replace(tmp, os.path.join(BASE, "analysis_results/batch_1.json"))
_write_candidates(1, ALL_CANDS)
print("WROTE", len(verdicts), "verdicts;",
      sum(1 for v in verdicts if v["verdict"] == "SELECTION"), "SELECTION /",
      sum(1 for v in verdicts if v["verdict"] == "NO_BET"), "NO_BET")
print("pivoted:", [v["eventId"] for v in verdicts if v.get("pivoted")])
print("thin:", [v["eventId"] for v in verdicts if v.get("thin_data")])
