"""Batch 4 analysis for G.O.A.T. 2 Dec 2026 (30 fixtures, 18:00-19:00 WAT).
Rules: plan section 6 rules 13, 16-26. Poisson goals model (rule 20) from
book-implied totals + preview xG + enrichment; margin removal per market
group; rule-25 EV method for DNB/DC/refund markets; rule-22 combined score.
No Under-direction selection ever (rule 17). Writes batch_4.json.
"""
import json, math, os, re, sys
# NE13: staged goat_scoring.py lives next to this driver; prefer it, fall
# back to the live pipeline dir (NE1 lands goat_scoring.py there).
sys.path.insert(0, "/home/hatch/workspace/goals/daily-oracle-report-pipeline/files")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import goat_scoring as gs  # v4 (NE1): the single home for gate/score math
import goat_pricing as gp  # D25/A-fix (3 Dec 2026): halves_rate_shrunk is the
# single home for halves-rate shrinkage — the builders must call it, never
# re-implement the split (the old w=n/(n+3) copy drifted from it).

# NE13: GOAT_RUN_DIR repoints the run folder (scratch re-runs / future
# runs); default is the 2 Dec run this driver was built for.
BASE = os.environ.get("GOAT_RUN_DIR", "/home/hatch/workspace/daily-runs/2026-12-02")
BATCH = json.load(open(os.path.join(BASE, "analysis_batches/batch_4.json")))
IDS = BATCH["eventIds"]
FIX = {f["eventId"]: f for f in BATCH["fixtures"]}

EVENTS = json.load(open(os.path.join(BASE, "events.json")))
EV_BY_ID = {e["eventId"]: e for e in EVENTS}
ENR = json.load(open(os.path.join(BASE, "enrichment_v2.json")))
FD = json.load(open(os.path.join(BASE, "football_data.json")))
FD_BLOCKS = FD.get("blocks", {})
MS = json.load(open(os.path.join(BASE, "msport_comparison.json")))

# Amendment A1 (5 Dec 2026): the story selector is part of the ENGINE.
# Its verdicts arrive in story_verdicts.json in the run folder
# (STORY_VERDICTS_PATH override); absent file = engine only, no story
# input. Shape per fixture (handoff contract): {market, outcome,
# confidence, findings: [{finding, evidence, source}], disagrees}.
# Also accepts {"verdicts": {...}} / {"verdicts": [...]} wrappers.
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

def band_gap(imp_pct):
    # v4 (NE1): the SS15 interim band map lives in goat_scoring only.
    return gs.band_gap(imp_pct)

def lowvar(md, raw_pct):
    # FIX 5 Dec 2026 (§2(b), D-c/C1): LowVar is estimate-uncertainty
    # from the engine/market lambda disagreement (story lambda not yet
    # threaded — see goat_scoring.lowvar_component); raw_pct is only
    # the legacy fallback when no lambda is available.
    return gs.lowvar_component(raw_pct, engine_lam=md.get("lam"),
                               market_lam=md.get("lam_book"),
                               thin=md.get("thin", False))

def score(edge_pts, conf, data, lv, news):
    """v4 (NE1): edge_pts is the CALIBRATED edge — score_cand passes
    gs.calibrated_edge() / gs.calibrated_ev_edge(), never the raw edge
    (adjudication defect 4). Clip/scale and weights are
    goat_scoring.combined_score's single definition."""
    total, bd = gs.combined_score(edge_pts, conf, data, lv, news)
    return total, round(bd["edge"], 1)

# ---------------- preview cross-check (rule 16, searched 5 Dec 2026 ~04:50 WAT) ----------------
# previews_found, news component, note. News: 100 agree / 70 silent-neutral / 50 none / 40 contradiction resolved.
PREV = {
 'sr:match:73630748': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73630754': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73630756': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73630746': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73630742': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73631356': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73631358': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73864346': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73631354': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73631364': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73631360': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73631366': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73631370': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73632902': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73632896': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73632898': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73632908': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73632284': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73632292': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73632294': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72044884': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72044874': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72345610': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72345612': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72230914': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73258914': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73294896': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73294890': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73111870': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73111898': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73111728': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73111886': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73111746': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73111764': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73111714': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72596290': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72595250': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72595252': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72043372': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72221464': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72221470': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:71945456': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72036344': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73093180': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73093184': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72796158': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72334458': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:71913154': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72936162': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:75110542': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73627232': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73627228': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73627238': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73629478': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73630758': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73631368': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73632904': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73632906': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73632280': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73632288': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73632282': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73632296': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72044430': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72083166': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72083174': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73208346': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72531716': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73160522': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:75881490': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72278558': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:76161586': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73959866': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72674488': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:76462944': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73409364': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:76224092': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:76224096': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:76224090': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:76224094': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73690332': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72533390': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72533388': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72533386': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:75953970': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72513360': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:76511422': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73632900': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73632894': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73632290': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72042370': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72939082': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73579034': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:74886212': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:74886218': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:74886220': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:71925122': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:77330834': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72388132': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:72302250': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73207492': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
 'sr:match:73207892': {'n': 0, 'news': 50, 'note': 'No previews found for the 6 Dec main run - no preview pass was run; news component neutral (50 = none); preview-dependent facts are Not publicly available for this fixture.'},
}
# Preview xG (independent model xG, where a preview published it) -> feeds rule-20 lambda
PREV_XG = {
 'sr:match:67015512': (1.43, 2.62),
 'sr:match:72083170': (2.22, 0.85),
 'sr:match:72201754': (1.48, 1.52),
 'sr:match:72201756': (2.2, 1.14),
 'sr:match:72201758': (1.34, 1.53),
 'sr:match:72201762': (1.78, 1.28),
 'sr:match:72202750': (1.32, 1.61),
 'sr:match:72202754': (1.18, 0.77),
 'sr:match:72202756': (1.11, 1.23),
 'sr:match:72202758': (1.34, 1.14),
 'sr:match:72203996': (1.67, 1.0),
 'sr:match:72203998': (1.35, 1.38),
 'sr:match:72204000': (1.7, 1.21),
 'sr:match:72204002': (1.33, 1.66),
 'sr:match:72204004': (2.62, 0.79),
 'sr:match:72204356': (2.04, 1.13),
 'sr:match:72204358': (1.29, 2.16),
 'sr:match:72204360': (1.55, 1.51),
 'sr:match:72204362': (1.87, 1.58),
 'sr:match:72221458': (1.9, 0.9),
 'sr:match:72302240': (1.42, 1.43),
 'sr:match:72302252': (1.48, 1.5),
 'sr:match:72340110': (1.9, 1.5),
 'sr:match:72340112': (1.1, 1.5),
 'sr:match:72340122': (1.2, 1.2),
 'sr:match:72346446': (1.67, 1.5),
 'sr:match:72346448': (2.0, 1.0),
 'sr:match:72346450': (1.22, 1.34),
 'sr:match:72346456': (1.42, 1.34),
 'sr:match:72347048': (1.2, 1.9),
 'sr:match:72347050': (1.76, 0.98),
 'sr:match:72347052': (1.7, 1.2),
 'sr:match:72388142': (0.81, 1.11),
 'sr:match:72505346': (1.46, 1.12),
 'sr:match:72506866': (1.18, 1.33),
 'sr:match:72506870': (2.2, 1.0),
 'sr:match:72740892': (1.42, 1.75),
 'sr:match:72740896': (1.82, 1.27),
 'sr:match:72740898': (1.82, 1.72),
 'sr:match:72740902': (1.69, 1.61),
 'sr:match:72740904': (2.09, 1.11),
 'sr:match:72740906': (2.28, 1.1),
 'sr:match:72758386': (1.09, 1.77),
 'sr:match:72758388': (2.4, 1.17),
 'sr:match:72758392': (1.15, 1.04),
 'sr:match:72758396': (1.87, 1.13),
 'sr:match:72758398': (1.21, 2.01),
 'sr:match:72758400': (1.26, 1.86),
 'sr:match:72758402': (1.6, 1.2),
 'sr:match:72758404': (2.0, 1.1),
 'sr:match:72758406': (1.6, 1.9),
 'sr:match:72758408': (1.4, 1.9),
 'sr:match:72759540': (1.3, 1.8),
 'sr:match:72759542': (1.4, 1.3),
 'sr:match:72759544': (1.6, 1.1),
 'sr:match:72759546': (1.6, 1.2),
 'sr:match:72759548': (2.0, 1.1),
 'sr:match:72759550': (1.9, 1.1),
 'sr:match:72759552': (2.0, 1.2),
 'sr:match:72759554': (2.0, 1.1),
 'sr:match:72759556': (1.4, 1.8),
 'sr:match:72759558': (1.6, 1.5),
 'sr:match:72759560': (1.1, 2.0),
 'sr:match:72759562': (2.3, 1.3),
 'sr:match:72939078': (1.19, 1.02),
 'sr:match:72939080': (1.45, 0.99),
 'sr:match:72939254': (1.37, 0.94),
 'sr:match:73018760': (1.11, 1.48),
 'sr:match:73018770': (1.22, 1.82),
 'sr:match:73018774': (1.61, 1.35),
 'sr:match:73018778': (1.8, 2.59),
 'sr:match:73018780': (1.7, 1.89),
 'sr:match:73022180': (1.35, 1.6),
 'sr:match:73022184': (1.86, 1.38),
 'sr:match:73022188': (2.58, 1.36),
 'sr:match:73022202': (1.65, 1.2),
 'sr:match:73025228': (1.54, 1.88),
 'sr:match:73026160': (1.71, 1.38),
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
        league_lam = fd["base_rates"]["avg_goals_per_match"]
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
    # blend model 1X2: 60% Poisson + 40% book
    ph = 0.6 * ph_p + 0.4 * ph0
    pd = 0.6 * pd_p + 0.4 * pd0
    pa = 0.6 * pa_p + 0.4 * pa0
    s = ph + pd + pa
    ph, pd, pa = ph / s, pd / s, pa / s
    mdg = margin_dist(lh, la)
    # halves from goal_timing_halves (shrunk to lam/2 split 45/55)
    gth = enr.get("goal_timing_halves", {}) if isinstance(enr, dict) else {}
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
                l1=l1, l2=l2, corners=corners, over25_h=over25_h, over25_a=over25_a,
                form_h=form_h, form_a=form_a, ppg_h=ppg_h, ppg_a=ppg_a, pos_h=pos_h, pos_a=pos_a,
                h2h=h2h, weather=weather, data=data, thin=thin, fd_covered=bool(fd and fd.get("covered")),
                fd=fd, halves_n=wh[4], halves_quarantined=halves_quarantined,
                lam_book=lam_book, league_lam=league_lam)

# ---------------- candidates ----------------
def build_cands(eid, md):
    lam = md["lam"]; ph, pd, pa = md["ph"], md["pd"], md["pa"]
    mdg = md["margin"]
    cands = []
    def add(label, family, market, specifier, outcome, raw, odds_list, idx, ev=False, fair=None,
            conf_extra=0, in_set=True, not_lose=None, market_name=None, outcome_id=None):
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
                          market_name=market_name or market))
    # 1X2
    o = get_markets(eid, "1X2")
    if o and all(k in o for k in ("Home", "Draw", "Away")):
        ol = [o["Home"], o["Draw"], o["Away"]]
        add("1X2 Home", "1x2", "1X2", "", "Home", ph, ol, 0, in_set=(ph >= 0.55))
        add("1X2 Away", "1x2", "1X2", "", "Away", pa, ol, 2, in_set=(pa >= 0.55))
        add("1X2 Draw", "1x2", "1X2", "", "Draw", pd, ol, 1, in_set=False)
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
            # FIX 5 Dec 2026 (§2(c)): Confidence/LowVar basis for the EV
            # families is P(win) of the favoured side, not the
            # union/push-adjusted probability. DNB's own probability
            # (not_lose, push-adjusted per rule 25) stays.
            cands[-1]["p_win_side"] = pwin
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
                              ev=True, conf_extra=0, in_set=True, not_lose=pout, market_name="Double Chance",
                              # FIX 5 Dec 2026 (§2(c)): P(win) of the
                              # favoured side — 1X -> home, X2 -> away,
                              # 12 -> the stronger side.
                              p_win_side={"DC 1X": ph, "DC 12": max(ph, pa), "DC X2": pa}[lbl]))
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
    # Team totals — RESTORED Amendment A2 (5 Dec 2026): a kept family.
    for mname, lam_t, side, fam in (("Home O/U", md["lh"], "Home", "team_totals"),
                                    ("Away O/U", md["la"], "Away", "team_totals")):
        m = get_markets(eid, mname)
        for line, p in ((0.5, 1 - pois(lam_t, 0)), (1.5, 1 - pois(lam_t, 0) - pois(lam_t, 1))):
            k = "Over %s" % line
            if k in m and ("Under %s" % line) in m:
                add(f"{side} Team Total Over {line}", fam, mname, spec_total(line), k,
                    p, [m[k], m["Under %s" % line]], 0)
    # Halves totals — H1 Over 1.5 stays family "halves"; H1 Over 0.5
    # stays CUT (Amendment A2: only the H1 Over 0.5 legs are cut).
    h1 = get_markets(eid, "1st Half - Over/Under")
    h2 = get_markets(eid, "2nd Half - Total") or get_markets(eid, "2nd Half - Over/Under")
    if h1 and "Over 1.5" in h1:
        add("1H Over 1.5", "halves", "1st Half - Over/Under", "total=1.5", "Over 1.5",
            1 - pois(md["l1"], 0) - pois(md["l1"], 1), [h1["Over 1.5"], h1["Under 1.5"]], 0)
    # 2nd Half totals — Amendment A2 (5 Dec 2026): EVERY Over line
    # prices under the NEW family "second_half_goals" (not "halves"),
    # including Over 0.5 (back in) and whole-number lines (push as
    # refund, EV edge like the totals whole lines).
    if h2:
        for oc_key in sorted(h2.keys()):
            mm = re.match(r'Over\s+(\d+(?:\.\d+)?)', oc_key)
            if not mm: continue
            line = float(mm.group(1))
            under_key = "Under %s" % mm.group(1)
            if under_key not in h2: continue
            win, push = p_over(md["l2"], line)
            if push > 0:
                val = win + 0.5 * push
                fair = 1.0 / val if val > 0 else 999
                tis, _ = ti([h2[oc_key], h2[under_key]])
                cands.append(dict(label=f"2H Over {mm.group(1)}", family="second_half_goals",
                                  market="2nd Half - Total", specifier="total=%s" % mm.group(1),
                                  outcome=oc_key, raw=val, odds=h2[oc_key], imp=tis[0],
                                  edge=win * (h2[oc_key] - fair) * 100, ev=True, conf_extra=0,
                                  in_set=True, not_lose=val, market_name="2nd Half - Total",
                                  p_win=win, p_push=push))
            else:
                add(f"2H Over {mm.group(1)}", "second_half_goals", "2nd Half - Total",
                    "total=%s" % mm.group(1), oc_key, win, [h2[oc_key], h2[under_key]], 0)
    # BTTS Yes — RESTORED Amendment A2 (5 Dec 2026): a kept family.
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
    # Excluded Number of Goals — Amendment A3 (5 Dec 2026): the 17th
    # family, one canonical key for all four variants. Live market
    # name is "Excluded Goals" (alias "Excluded Number of Goals").
    # Priced from the scoreline matrix the model already has:
    #   match total  = 1 - P(total goals = N)
    #   Home / Away  = 1 - P(team goals = N), team's marginal
    #   First Half   = 1 - P(1H total goals = N), half distributions
    # A "5+"/"3+" outcome excludes N or more: P(win) = P(goals < N).
    # Fail-closed per variant: a variant whose market (or, for First
    # Half, whose half lambdas) is absent is simply not a candidate.
    def _p_exact_total(n, lh_, la_):
        return sum(pois(lh_, h) * pois(la_, n - h) for h in range(n + 1))
    def _p_win_excluded(key, lh_, la_):
        if key.endswith("+"):
            n = int(key[:-1])
            return sum(_p_exact_total(k, lh_, la_) for k in range(n))
        return 1.0 - _p_exact_total(int(key), lh_, la_)
    def _p_win_excluded_team(key, lam_):
        if key.endswith("+"):
            n = int(key[:-1])
            return sum(pois(lam_, k) for k in range(n))
        return 1.0 - pois(lam_, int(key))
    for _mname, _lh, _la in (("Excluded Goals", md["lh"], md["la"]),
                             ("Excluded Goals - Home", md["lh"], md["lh"]),
                             ("Excluded Goals - Away", md["la"], md["la"]),
                             ("Excluded Goals - 1st Half", md["h1f"], md["a1f"])):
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
        _mk = {"name": _mname, "outcomes": dict(_m)}
        for _key in _keys:
            _imp = gs.margin_removed_implied_for_market(_mk, _key)
            if _imp is None: continue
            if "Home" in _mname:
                _p = _p_win_excluded_team(_key, md["lh"])
            elif "Away" in _mname:
                _p = _p_win_excluded_team(_key, md["la"])
            else:
                _p = _p_win_excluded(_key, _lh, _la)
            cands.append(dict(label=f"Excluded {_key} ({_mname})", family="excluded_number_of_goals",
                              market=_mname, specifier="", outcome=_key,
                              raw=_p, odds=_m[_key], imp=_imp,
                              edge=(_p - _imp) * 100, ev=False, conf_extra=0,
                              in_set=True, not_lose=_p, market_name=_mname))
    # Both Halves Under 1.5 - No (half-level data only)
    bh = get_markets(eid, "Both Halves Under X.5")
    if bh and "No" in bh and "Yes" in bh:
        if md["fd_covered"] and md["fd"].get("measured_both_halves"):
            mbh = md["fd"]["measured_both_halves"]
            # FIX 6 Dec 2026 (run-folder): home_team/away_team can be null
            # (sr:match:72036344 has home_team null) — same guarded
            # ht/at pattern as batches 1-3/5, Poisson fallback when either
            # side is unmeasured. The unguarded subscript crashed batch 4.
            ht = (mbh.get("home_team") or {}).get("under_1_5_no_pct") if isinstance(mbh, dict) else None
            at = (mbh.get("away_team") or {}).get("under_1_5_no_pct") if isinstance(mbh, dict) else None
            if ht is not None and at is not None:
                p_no = 0.5 * (ht + at)
            else:
                p_h1 = 1 - pois(md["l1"], 0) - pois(md["l1"], 1)
                p_h2 = 1 - pois(md["l2"], 0) - pois(md["l2"], 1)
                p_no = 1 - (1 - p_h1) * (1 - p_h2)  # P(at least one half has 2+ goals)
        else:
            p_h1 = 1 - pois(md["l1"], 0) - pois(md["l1"], 1)
            p_h2 = 1 - pois(md["l2"], 0) - pois(md["l2"], 1)
            p_no = 1 - (1 - p_h1) * (1 - p_h2)  # P(at least one half has 2+ goals)
        add("Both Halves Under 1.5 - No", "both_halves", "Both Halves Under X.5", "total=1.5", "No",
            p_no, [bh["No"], bh["Yes"]], 0)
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
    # 2nd Half Double Chance (FIX 5 Dec 2026, D-b/B2 — added in the same
    # landing as the H1/H2 Over 0.5 cut, so Halves 10 has legs to book).
    # Same lambda basis as Win Either Half: 2nd-half win probabilities
    # from the half lambdas (md h2f/a2f). EV method like full-time DC
    # (overlap outcomes, de-vig by sum/2); family "halves" (shared
    # with Win Either Half). p_win_side is the 2nd-half win prob of
    # the favoured side (§2(c) conf basis).
    h2dc = get_markets(eid, "2nd Half - Double Chance")
    if h2dc and all(k in h2dc for k in ("Home or Draw", "Home or Away", "Draw or Away")):
        pwh2 = p_half_win(md["h2f"], md["a2f"]); pwa2 = p_half_win(md["a2f"], md["h2f"])
        pd2 = max(0.0, 1.0 - pwh2 - pwa2)
        h2dc_odds = [h2dc["Home or Draw"], h2dc["Home or Away"], h2dc["Draw or Away"]]
        h2dc_tis, _ = ti(h2dc_odds)
        h2dc_tis = [t * 2.0 for t in h2dc_tis]
        for lbl, pout, out, pwside in (("2H DC 1X", 1 - pwa2, "Home or Draw", pwh2),
                                       ("2H DC 12", 1 - pd2, "Home or Away", max(pwh2, pwa2)),
                                       ("2H DC X2", 1 - pwh2, "Draw or Away", pwa2)):
            idx = {"2H DC 1X": 0, "2H DC 12": 1, "2H DC X2": 2}[lbl]
            fair = 1 / pout if pout > 0 else 999
            cands.append(dict(label=lbl, family="halves", market="2nd Half - Double Chance",
                              specifier="", outcome=out, raw=pout, odds=h2dc_odds[idx],
                              imp=h2dc_tis[idx], edge=pout * (h2dc_odds[idx] - fair) * 100,
                              ev=True, conf_extra=0, in_set=True, not_lose=pout,
                              market_name="2nd Half - Double Chance", ev_kind="dc",
                              p_win_side=pwside))
    # Goal Bounds 1-3 / 2-4
    gb = get_markets(eid, "Goal Bounds")
    if gb:
        exact = ["0", "1", "2", "3", "4", "5+"]
        if all(k in gb for k in exact):
            etis, _ = ti([gb[k] for k in exact])
            exact_p = dict(zip(exact, etis))
            for lbl, rng, p in (("1-3", ("1", "2", "3"), sum(pois(lam, k) for k in (1, 2, 3))),
                                ("2-4", ("2", "3", "4"), sum(pois(lam, k) for k in (2, 3, 4)))):
                if lbl in gb:
                    imp = sum(exact_p[k] for k in rng)
                    cands.append(dict(label=f"Goal Bounds {lbl}", family="goal_bounds", market="Goal Bounds",
                                      specifier="", outcome=lbl, raw=p, odds=gb[lbl], imp=imp,
                                      edge=(p - imp) * 100, ev=False, conf_extra=0, in_set=True,
                                      not_lose=p, market_name="Goal Bounds"))
    # Corners
    if md["corners"]:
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
    # Asian Handicap: name "Handicap", desc "Asian Handicap ..." (vs 3-way "Handicap X:Y")
    ah_entries = [m for m in EV_BY_ID[eid].get("odds", {}).get("markets", [])
                  if m.get("name") == "Handicap" and "Asian Handicap" in str(m.get("desc"))]
    if ah_entries:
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
                pw = sum(p for d, p in mdg.items() if d + home_line > 0)
                pp = sum(p for d, p in mdg.items() if abs(d + home_line) < 1e-9)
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
            pw_a = sum(p for d, p in mdg.items() if d + line < 0)
            pp_a = sum(p for d, p in mdg.items() if abs(d + line) < 1e-9)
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
    if fam == "double_chance":
        if out.startswith("Draw or Away"): return round(md["pa"], 3)
        return round(md["ph"], 3)  # 1X and 12 (12 resolves to home)
    text = (out + " " + (pick.get("market") or "")).lower()
    if out.startswith("Away") or "away team or" in text or "away or" in text:
        return round(md["pa"], 3)
    if out.startswith("Home") or "home team or" in text or "home or" in text:
        return round(md["ph"], 3)
    return round(md["ph"], 3)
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


def news_for(c):
    n = PREV[c["eid"]]["news"]
    rss = (ENR.get(c["eid"]) or {}).get("news") or {}
    n, _rss_note = rss_adjust_news(n, rss)
    if c["eid"] in NEWS_RESULT_MIXED and c["family"] in RESULT_FAMS:
        return 40  # winner mixed across previews; goals agree, result does not
    return n
def score_cand(c, md):
    # FIX 5 Dec 2026 (§2(c)): for the EV families (DC, DNB — including
    # 2nd Half DC) the Confidence/LowVar basis is P(win) of the
    # favoured side (c["p_win_side"]), NOT the union/push-adjusted
    # probability. DNB's own probability (not_lose, push-adjusted per
    # rule 25) stays as the recorded raw_prob; only the confidence
    # basis changes. The discount for the calibrated EV edge is the
    # total actually applied to THAT confidence basis.
    raw_pct = c["not_lose"] * 100
    conf_raw_pct = (c["p_win_side"] * 100
                    if c["family"] in ("double_chance", "draw_no_bet")
                    and "p_win_side" in c else raw_pct)
    # NE28 (F4): the thin-data -5 lives in exactly one place —
    # goat_scoring.confidence_from_raw — called here with thin=...;
    # never subtract 5 inline. Corners carry their -4 via conf_extra.
    conf = gs.confidence_from_raw(conf_raw_pct, c["imp"] * 100,
                                  extra_discount_pts=c.get("conf_extra", 0),
                                  thin=md["thin"])
    conf = round(conf, 1)
    # v4 (NE1): value_edge is the CALIBRATED edge — one definition
    # (adjudication defect 3). Non-EV: confidence - margin-removed
    # implied. EV: the EV edge with the band-discounted win
    # probability (rule 25: never the not-lose edge). Discount = the
    # total actually applied to the confidence, applied once.
    if c["ev"]:
        discount = conf_raw_pct - conf
        fam = c["family"]
        if fam == "draw_no_bet":
            ce = gs.calibrated_ev_edge(c["raw"], c["odds"], discount,
                                       p_draw=md["pd"], kind="dnb")
        elif fam == "double_chance" or c.get("ev_kind") == "dc":
            ce = gs.calibrated_ev_edge(c["raw"], c["odds"], discount,
                                       kind="dc")
        else:  # asian_handicap / totals whole lines (push)
            ce = gs.calibrated_ev_edge(c["p_win"], c["odds"], discount,
                                       p_push=c["p_push"], kind="ah")
    else:
        ce = gs.calibrated_edge(conf, c["imp"] * 100)
    ve = round(ce, 1)
    nw = news_for(c)
    total, ecomp = score(ce, conf, md["data"], lowvar(md, conf_raw_pct), nw)
    return dict(conf=conf, value_edge=ve, total=total, edge_comp=ecomp,
                breakdown=dict(edge=ecomp, confidence=conf, data=md["data"],
                               lowvar=lowvar(md, conf_raw_pct), news=nw,
                               total=total))

# ---------------- family evaluation text ----------------
# FIX 5 Dec 2026 (§6 steps 2-3, D-b/B2, Amendments A2/A3): 16
# whitelist keys. Cut: asian_totals, cards_shots_fouls_offsides only.
# A2 restored team_totals, btts, handicap_3way and added
# second_half_goals; A3 added excluded_number_of_goals.
FAM_KEYS = ["1x2", "double_chance", "draw_no_bet", "asian_handicap", "handicap_3way", "totals",
            "team_totals", "btts", "both_halves", "halves", "result_and_totals",
            "goal_bounds", "to_qualify", "corners", "second_half_goals",
            "excluded_number_of_goals"]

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
    fams["asian_handicap"] = dict(selected=(pick and pick["family"] == "asian_handicap"),
        reason=("Priced from the goals margin distribution (whole lines: value = P(win) + 1/2 P(push)). " + (s or "No Asian Handicap market offered.") + (" SELECTED." if pick and pick["family"] == "asian_handicap" else " Not selected: no AH line outscores the pick.")))
    # handicap 3way — RESTORED Amendment A2 (5 Dec 2026): a kept
    # family. (Priced only, never selected — same as live: the (1:0) /
    # (0:1) outcomes duplicate DC payoffs and are not in the rule-19
    # low-variance set; no candidates are built for it in this driver.)
    h3 = market_entry(eid, "Handicap", "Handicap 1:0") or market_entry(eid, "Handicap", "Handicap 0:1")
    if h3:
        outs = h3.get("outcomes", {})
        fams["handicap_3way"] = dict(selected=False,
            reason=f"Priced: {h3.get('desc')} outcomes {outs}. Not in the rule-19 low-variance set; evaluated, not selected.")
    else:
        fams["handicap_3way"] = dict(selected=False, reason="No 3-way Handicap market offered on the live book.")
    s = summ("totals")
    # FIX (review F3, 5 Dec 2026): lam_book is None when the fixture
    # offers no Over/Under 2.5 pair — the guard is the delivered 4 Dec
    # run-folder driver's (analyse_batch4.py:831): "n/a", never a crash.
    lb = f"{md['lam_book']:.2f}" if md['lam_book'] is not None else "n/a"
    fams["totals"] = dict(selected=(pick and pick["family"] == "totals"),
        reason=(f"Poisson lambda_total {md['lam']:.2f} (book-implied {lb} where available, league mean {md['league_lam']:.2f}). " + (s or "Not offered.") + (" SELECTED." if pick and pick["family"] == "totals" else " Under-direction lines priced and banned by rule 17 (never selected).")))
    s = summ("team_totals")
    fams["team_totals"] = dict(selected=(pick and pick["family"] == "team_totals"),
        reason=(f"Team lambdas H {md['lh']:.2f} / A {md['la']:.2f}. " + (s or "Not offered.") + (" SELECTED." if pick and pick["family"] == "team_totals" else " Not selected.")))
    s = summ("btts")
    fams["btts"] = dict(selected=(pick and pick["family"] == "btts"),
        reason=(f"Model BTTS Yes {(1-pois(md['lh'],0))*(1-pois(md['la'],0))*100:.1f}%. " + (s or "Not offered.") + (" SELECTED." if pick and pick["family"] == "btts" else " Not selected; BTTS No is Under-direction, banned by rule 17.")))
    # NE13: the "banned by rule 17" sentence used to be unconditional
    # here; the merge's fix-9 check excludes any family whose reason
    # contains it, so a SELECTED totals family was excluded from the
    # eligible scores ("selected family has no eligible score" — 2 of 30
    # 2 Dec fixtures). The sentence now appears only when totals is NOT
    # selected, like every other family's ban note in this driver.
    s = summ("both_halves")
    fams["both_halves"] = dict(selected=(pick and pick["family"] == "both_halves"),
        reason=(f"Half-level data only (1H lam {md['l1']:.2f}, 2H lam {md['l2']:.2f}" + (", football-data measured rates" if md["fd_covered"] else "") + "). " + (s or "Not offered.") + (" SELECTED." if pick and pick["family"] == "both_halves" else " Not selected; Both Halves Under 1.5 Yes is Under-direction, banned by rule 17.")))
    s = summ("halves")
    fams["halves"] = dict(selected=(pick and pick["family"] == "halves"),
        reason=(f"Half lambdas 1H {md['l1']:.2f} / 2H {md['l2']:.2f} (halves n={md['halves_n']}" + (", quarantined — n<3 both sides, rates are the 45/55 season split, no halves signal" if md.get("halves_quarantined") else "") + "). " + (s or "Not offered.") + (" SELECTED." if pick and pick["family"] == "halves" else " Not selected.")))
    # second_half_goals — Amendment A2 (5 Dec 2026): 2nd-half total
    # Over at every line lives in its own family now, not "halves".
    s = summ("second_half_goals")
    fams["second_half_goals"] = dict(selected=(pick and pick["family"] == "second_half_goals"),
        reason=(f"2nd-half lambda {md['l2']:.2f}. " + (s or "Not offered.") + (" SELECTED." if pick and pick["family"] == "second_half_goals" else " Not selected.")))
    s = summ("result_and_totals")
    # D5: Or-GG / Or-Clean-Sheet markets (860-865) are offered but have
    # no joint model in this driver — recorded evaluated-not-selected,
    # never silently skipped.
    or_unpriced = [nm for nm in ("Home Team Or GG/NG", "Draw Or GG/NG", "Away Team Or GG/NG",
                                 "Home Or Any Clean Sheet", "Draw Or Any Clean Sheet",
                                 "Away Or Any Clean Sheet") if has_market(eid, nm)]
    or_note = (" Or-GG / Or-Clean-Sheet markets offered but not priced (no joint model for "
               "clean-sheet/BTTS OR combos) — evaluated, not selected." if or_unpriced else "")
    fams["result_and_totals"] = dict(selected=(pick and pick["family"] == "result_and_totals"),
        reason=("Joint probabilities from the exact Poisson grid (no independence assumption). " + (s or "Not offered.") + or_note + (" SELECTED." if pick and pick["family"] == "result_and_totals" else " Not selected; Under-side combos are Under-direction, banned by rule 17.")))
    s = summ("goal_bounds")
    fams["goal_bounds"] = dict(selected=(pick and pick["family"] == "goal_bounds"),
        reason=("De-vigged over the exact-total partition (ranges overlap). " + (s or "Not offered.") + (" SELECTED." if pick and pick["family"] == "goal_bounds" else " Not selected; low Goal Bounds ranges are Under-direction, banned by rule 17.")))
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
    # excluded_number_of_goals — Amendment A3 (5 Dec 2026): the 17th
    # family; one key for all four variants (total / Home / Away /
    # First Half), priced from the scoreline matrix as 1 - P(exactly N).
    s = summ("excluded_number_of_goals")
    fams["excluded_number_of_goals"] = dict(selected=(pick and pick["family"] == "excluded_number_of_goals"),
        reason=(f"Scoreline matrix (total lam {md['lam']:.2f}): P(not exactly N) per variant. " + (s or "Not offered.") + (" SELECTED." if pick and pick["family"] == "excluded_number_of_goals" else " Not selected.")))
    # NE13 (fix 9): every evaluated family records its numeric
    # combined_score — the same score() this driver already computed for
    # each candidate (calibrated edge, v4). FIX 5 Dec 2026 (§2(b)+(e),
    # D-c/C1 + A1): the family's representative line is now its
    # MAX-EDGE pick-eligible line (raw_prob >= 50%, not an OR-market
    # "No" complement — this driver never creates Under-direction
    # candidates), and combined_score is THAT line's combined score.
    # in_set is a label now, not eligibility: an out-of-set line can
    # be the family representative if it wins on signed Edge. The
    # selected family records the pick's own score (== the verdict's
    # combined_score) — the pick is the global max-EDGE line, so it is
    # also its family's max-EDGE line. A family with no eligible line
    # records 0.0 (numeric, never top). No score is recomputed here —
    # values are copied from c["score"]["total"], which score_cand()
    # set via score().
    def _pick_pool(fam):
        return [c for c in by_fam.get(fam, [])
                if c["not_lose"] >= 0.50
                and not (" Or " in (c.get("market_name") or "")
                         and c.get("outcome") == "No")]
    for fam, d in fams.items():
        if pick is not None and pick["family"] == fam:
            d["combined_score"] = round(pick["score"]["total"], 2)
        else:
            cs = _pick_pool(fam)
            # FIX 5 Dec 2026: tie-break by combined score — two lines
            # can tie on calibrated edge (e.g. two DC lines at -19.5),
            # and max() alone would pick whichever came first in
            # pricing order, which the candidate dump (sorted by
            # combined) cannot reproduce. (edge, combined) is
            # order-independent.
            d["combined_score"] = (round(max(cs, key=lambda c: (c["score"]["value_edge"],
                                                              c["score"]["total"]))["score"]["total"], 2)
                                   if cs else 0.0)
        # NE25: the family's best line — the max-EDGE eligible line
        # (the line whose score the family records; for the pick's
        # family, the pick itself). The reason text above lists the
        # top lines by RAW probability, which is a different ordering
        # — never parse it for sourcing.
        elig = _pick_pool(fam)
        d["best_line"] = (best_line_dict(
            eid, max(elig, key=lambda c: (c["score"]["value_edge"],
                                          c["score"]["total"])))
            if elig else None)
    return fams

# ---------------- main ----------------
def level_of(league):
    if "Women" in league: return "Women's"
    if "U21" in league: return "U21"
    if "U23" in league: return "U23"
    return "Senior"

verdicts = []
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
        # FIX 5 Dec 2026 (§2(b)+(e), D-c/C1 + A1): eligibility for the
        # PICK is the 50% raw-probability floor (not in_set). in_set is
        # now a LABEL for ranking, not an eligibility test — a line
        # outside the low-variance set can still be picked if it wins
        # on signed Edge; it is recorded out-of-set on the verdict.
        # OR-market "No" complements are never picks (this driver
        # never creates Under-direction candidates, so no Under filter
        # is needed here). NE31's 65% bar stays removed.
        elig = (c["not_lose"] >= 0.50
                and not (" Or " in (c.get("market_name") or "")
                         and c.get("outcome") == "No"))
        c["eligible"] = elig
        scored.append(c)
    # NE31: the NE28 F5 halves-shippable exclusion is gone with the
    # 65% bar (a halves candidate on a small sample no longer needs
    # a shrunk rate >= 65% to ship; the shrinkage itself stays).
    # pivot check: is the best raw-prob market an Under? Compute P(Under 2.5) etc.
    p_under25 = 1 - p_over(md["lam"], 2.5)[0]
    pivoted = False
    orig_under = None
    pivot_record = None
    pick = None
    # FIX 5 Dec 2026 (§2(b) + Amendment A1): the final decision —
    # max calibrated Edge among raw_prob >= 50%, with the story
    # verdict breaking value-near-ties (within 5 pts). See
    # goat_scoring.decide_pick (the handoff contract lives there).
    # decision["pick"] is the driver's own candidate dict (via ref).
    decision = gs.decide_pick(
        [dict(key=i, edge=c["score"]["value_edge"],
              raw_prob=c["not_lose"] * 100, eligible=c["eligible"],
              market=c.get("market_name"), outcome=c.get("outcome"),
              label=c.get("label"), ref=c)
         for i, c in enumerate(scored)],
        STORY_VERDICTS.get(eid))
    pre_story_pick = decision["pre_story_pick"]["ref"] if decision["pre_story_pick"] else None
    if decision["pick"] is not None:
        pick = decision["pick"]["ref"]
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
                  # FIX (review F2, 5 Dec 2026): the AH gate reads the
                  # CALIBRATED value edge (c["score"]["value_edge"]),
                  # not the raw edge — the old raw-edge test let a
                  # line qualify on raw value the calibration had
                  # already discounted away. Same +3 bar, new basis.
                  and gs.value_gate_passes(c["score"]["value_edge"])
                  and c["not_lose"] >= 0.60]
            ah_considered = [
                {"label": c["label"], "odds": c["odds"],
                 "raw_edge": round(c["edge"], 1),
                 "raw_prob": round(c["not_lose"] * 100, 1)}
                for c in scored
                if c["family"] == "asian_handicap" and c["outcome"] == dom]
            if ah:
                ah.sort(key=lambda c: c["score"]["total"], reverse=True)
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
                # FIX (review F2, 5 Dec 2026): in_set is a label now,
                # not eligibility (§2(e)) — the fallback pool is the
                # pick-eligible pool (raw_prob >= 50%, the same floor
                # decide_pick uses), not the low-variance set.
                alt = [c for c in scored
                       if c["not_lose"] >= 0.50
                       and c["family"] != "asian_handicap"]
                # FIX (review G1a, 5 Dec 2026): the fallback landing
                # must clear the D-a slip value floor on its
                # CALIBRATED edge (gs.PIVOT_FALLBACK_VALUE_FLOOR =
                # -5.0). The widened pool admits near-certain
                # 1.01-1.05 "free squares" whose combined score wins
                # on raw probability despite deeply negative value
                # (run 2: 7 pivot landings at 1.01-1.05 with edges
                # -5.6 to -14.9). Keep the combined-score sort WITHIN
                # the filtered pool; if nothing clears the floor, do
                # NOT pivot — the decide_pick pick stands, and the
                # blocked attempt is recorded below.
                alt_ok = [c for c in alt
                          if c["score"]["value_edge"]
                          >= gs.PIVOT_FALLBACK_VALUE_FLOOR]
                if alt_ok:
                    alt_ok.sort(key=lambda c: c["score"]["total"], reverse=True)
                    pick = alt_ok[0]
                    pivoted = True
                elif alt:
                    # Nothing clears the floor: do NOT pivot. Record
                    # the blocked attempt (best blocked candidate by
                    # combined score) on the verdict via pivot_record;
                    # pivoted stays False.
                    _blocked = max(alt, key=lambda c: c["score"]["total"])
                    pivot_record = {
                        "original_under_market": orig_under,
                        "dominant_team": dom,
                        "ah_considered": ah_considered,
                        "pivot_target": None,
                        "pivot_target_family": None,
                        "pivot_blocked": True,
                        "blocked_reason": "fallback_below_floor",
                        "blocked_candidate": {
                            "label": _blocked["label"],
                            "odds": _blocked["odds"],
                            "value_edge": round(
                                _blocked["score"]["value_edge"], 1),
                        },
                    }
            if pivoted:
                pivot_record = {
                    "original_under_market": orig_under,
                    "dominant_team": dom,
                    "ah_considered": ah_considered,
                    "pivot_target": "%s %s @%s" % (
                        pick["market_name"], pick["outcome"], pick["odds"]),
                    "pivot_target_family": pick["family"],
                }
    # decide_pick returns pick=None only when NO candidate was priced
    # at all (scored empty) — its own rule-21 fallback (max-EDGE over
    # all candidates when none clears the 50% floor) already ran
    # inside the call above. Nothing further to fall back to here;
    # pick stays None and the NO_BET path below runs.
    if pick is None:
        verdicts.append(dict(eventId=eid, home=fx["home"], away=fx["away"], league=fx["league"],
            kickoff_wat=fx["kickoff_wat"], verdict="NO_BET", market=None, market_id=None,
            specifier="", outcome=None, odds=None, confidence=None, implied_prob=None,
            raw_prob=None, value_edge=None, raw_edge=None, edge_basis=None,
            rationale="No market could be priced on the live book for this fixture (no_markets).",
            bookAs=None, flag_for_oddsportal=False,
            evaluated_families=build_families(eid, md, cands, None),
            score_breakdown=None, combined_score=None, p_win=round(md["ph"], 3), p_draw=round(md["pd"], 3),
            pivoted=False, thin_data=md["thin"], previews_found=PREV[eid]["n"],
            level=level_of(fx["league"]), market_family=None, original_under_market=None,
            no_bet_reason_code="no_markets"))
        print(f"{eid} {fx['home']} v {fx['away']}: NO_BET no_markets")
        continue
    s = pick["score"]
    # FIX (review F2, 5 Dec 2026): the rule-18 pivot above can replace
    # decide_pick's pick, so the story flags below describe the FINAL
    # pick, not the pre-pivot decision — recomputed here from the final
    # pick's market (goat_scoring.final_story_flags). Without this, a
    # pivoted leg recorded story_applied=true + story_disagrees=false
    # while its final market was not the story's market at all.
    story_applied, story_disagrees, story_abstains = gs.final_story_flags(
        {"market": pick["market_name"], "outcome": pick["outcome"],
         "label": pick["label"]},
        STORY_VERDICTS.get(eid),
        story_applied_before=bool(decision["story_applied"]),
        pivoted=pivoted)
    # market_id: for AH use the entry's id; else first market with that name
    mid = pick.get("_mid") or market_id(eid, pick["market_name"])
    # weather note
    wnote = ""
    if md["weather"]:
        wnote = f" Weather at kickoff (Open-Meteo, retrieved 2 Dec 2026 03:58 UTC): {md['weather']} - heavy rain/strong wind would only ever drop confidence, never select an Under market."
    fdnote = ""
    if md["fd_covered"]:
        fdnote = f" football-data.co.uk covered (division {md['fd']['division']}, data through {md['fd'].get('data_through')}, league avg {md['league_lam']:.2f} goals)."
    else:
        fdnote = " football-data: not covered."
    # rationale
    pv = PREV[eid]
    # FIX (review F3, 5 Dec 2026): lam_book is None when the fixture
    # offers no Over/Under 2.5 pair — same "n/a" guard as above (the
    # delivered 4 Dec run-folder driver's, analyse_batch4.py:1064).
    lb = f"{md['lam_book']:.2f}" if md['lam_book'] is not None else "n/a"
    rat = (f"Model lambda H {md['lh']:.2f} / A {md['la']:.2f} (total {md['lam']:.2f}; book-implied total {lb} where available; league mean {md['league_lam']:.2f}) from SportyBet Nigeria 1X2 de-vigged H {md['ph0']*100:.1f}%/D {md['pd0']*100:.1f}%/A {md['pa0']*100:.1f}% and gismo season data (retrieved 2 Dec 2026 03:58 UTC). "
           f"Form: {fx['home']} {md['form_h']} (ppg {md['ppg_h']}, pos {md['pos_h']}) vs {fx['away']} {md['form_a']} (ppg {md['ppg_a']}, pos {md['pos_a']}); season Over 2.5 H {md['over25_h']}% / A {md['over25_a']}%. "
           f"Previews ({pv['n']} found, 2 Dec 2026): {pv['note']}. "
           f"{pick['label']} P={pick['not_lose']*100:.1f}% vs margin-removed implied {pick['imp']*100:.1f}% (SportyBet Nigeria odds, retrieved 2 Dec 2026 03:30 UTC); confidence {s['conf']} = {pick['not_lose']*100:.1f} - {band_gap(pick['imp']*100)} band" + (" - 4 corners" if pick['family'] == 'corners' else "") + f".{fdnote}{wnote}")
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
    # RSS news (Slice C): record the adjustment in the rationale, but
    # only when the adjusted value is the one actually scored (the
    # mixed-result 40 override above still wins when it applies).
    _rss_adj, _rss_note = rss_adjust_news(pv["news"], (ENR.get(eid) or {}).get("news") or {})
    if _rss_note and _rss_adj == s["breakdown"]["news"]:
        rat += " RSS news: %s." % _rss_note
    if not pick["in_set"]:
        rat += " Picked out of the low-variance set on signed Edge (in_set is a label for ranking, not an eligibility gate — FIX 5 Dec 2026 §2(e))."
    if story_applied:
        rat += " Story verdict broke a value near-tie (within 5 calibrated-edge points of the max-EDGE line — Amendment A1)."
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
        level=level_of(fx["league"]), market_family=pick["family"],
        original_under_market=orig_under if pivoted else None, pivot_record=pivot_record,
        # FIX 5 Dec 2026 (§2(e) + A1): in_set is a label, and the story
        # handoff is recorded per fixture so the staging proof can
        # measure how often the story changes the pick.
        in_low_variance_set=bool(pick["in_set"]),
        pre_story_pick=(dict(label=pre_story_pick["label"],
                             market=pre_story_pick["market_name"],
                             outcome=pre_story_pick["outcome"],
                             odds=pre_story_pick["odds"],
                             value_edge=pre_story_pick["score"]["value_edge"])
                        if pre_story_pick is not None else None),
        story_applied=story_applied,
        story_disagrees=story_disagrees,
        # FIX (fix round 3, F3): corners abstention — the story has no
        # view on corners, so a corners pick vs a non-corners story
        # market is recorded as abstaining, not disagreeing.
        story_abstains=story_abstains,
        # FIX (review F13, 5 Dec 2026): record whether the story market
        # was even an eligible candidate, so "not a candidate" can be
        # told apart from "a candidate but too far behind on value".
        story_candidate_found=bool(decision["story_candidate_found"]),
        decision_reason=decision["reason"])
    if pick["label"].startswith("Win Either Half"):
        side = "Home" if "Home" in pick["label"] else "Away"
        v["p_win_h1"] = pick["p_win_h1"]; v["p_win_h2"] = pick["p_win_h2"]
        v["p_win_match"] = pick["p_win_match"]
    if pick["family"] == "asian_handicap" and pick.get("p_push") is not None:
        # D2/AH audit: the verifier recomputes the AH EV edge from
        # raw + odds + p_push, so the push probability rides on the
        # verdict (the candidate already carries it).
        v["p_push"] = round(pick["p_push"], 3)
    verdicts.append(v)
    print(f"{eid} {fx['home'][:22]:22s} v {fx['away'][:20]:20s} -> {pick['label']:32s} @{pick['odds']:<5} raw={pick['not_lose']*100:5.1f} conf={s['conf']:5.1f} ve={s['value_edge']:+6.1f} score={s['total']:6.2f} piv={pivoted} thin={md['thin']} fd={md['fd_covered']}")

os.makedirs(os.path.join(BASE, "analysis_results"), exist_ok=True)
out = {"batch": 4, "verdicts": verdicts}
tmp = os.path.join(BASE, "analysis_results/batch_4.json.tmp")
with open(tmp, "w") as f:
    json.dump(out, f, indent=1)
os.replace(tmp, os.path.join(BASE, "analysis_results/batch_4.json"))
print("WROTE", len(verdicts), "verdicts;",
      sum(1 for v in verdicts if v["verdict"] == "SELECTION"), "SELECTION /",
      sum(1 for v in verdicts if v["verdict"] == "NO_BET"), "NO_BET")
print("pivoted:", [v["eventId"] for v in verdicts if v.get("pivoted")])
print("thin:", [v["eventId"] for v in verdicts if v.get("thin_data")])
