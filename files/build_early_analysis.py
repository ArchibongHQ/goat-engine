"""Build the GOAT AI EARLY PASS analysis for 6 Dec 2026 (24 fixtures, 00:00-06:00 WAT).
Rules: plan §6 rules 13, 16-26 and §15. Poisson goals model from rule-20
attack/defence estimator; blended 1X2 probabilities (Poisson + preview models);
margin removal per market group; rule-25 EV method for DNB/DC/refund markets;
rule-22 combined score. No Under-direction selection ever (rule 17).
Writes /home/hatch/workspace/daily-runs/2026-12-06/early_analysis.json
and self-validates bookAs against the live inventory (rule 24).
"""
import json, math, os
import sys
# NE13: staged goat_scoring.py lives next to this driver; prefer it, fall
# back to the live pipeline dir (NE1 lands goat_scoring.py there).
sys.path.insert(0, "/home/hatch/workspace/goals/daily-oracle-report-pipeline/files")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import goat_scoring as gs  # v4 (NE1): the single home for gate/score math
import goat_pricing as gp  # F-225: resolve_blended_lambdas (AH blended basis)

# NE13: GOAT_RUN_DIR repoints the run folder (scratch re-runs / future
# runs); default is the 2 Dec run this driver was built for.
BASE = os.environ.get("GOAT_RUN_DIR", "/home/hatch/workspace/daily-runs/2026-12-06")
EVENTS = json.load(open(os.path.join(BASE, "early_events.json")))
# events.json is {"events": [...]} or a list
if isinstance(EVENTS, dict):
    EVENTS = EVENTS.get("events") or EVENTS.get("fixtures") or []
EV_BY_ID = {e["eventId"]: e for e in EVENTS}

# D-18 (10 Dec 2026): the early pass prices Both Halves only from the
# measured half-time rate, so it loads the early enrichment (goal-timing
# halves last-10 counts) and early football-data blocks. A missing file
# means no rate is available — the market is unavailable, never guessed.
_EARLY_ENR_PATH = os.path.join(BASE, "early_enrichment_v2.json")
EARLY_ENR = json.load(open(_EARLY_ENR_PATH)) if os.path.exists(_EARLY_ENR_PATH) else {}
_EARLY_FD_PATH = os.path.join(BASE, "early_football_data.json")
_EARLY_FD_DOC = json.load(open(_EARLY_FD_PATH)) if os.path.exists(_EARLY_FD_PATH) else {}
EARLY_FD = _EARLY_FD_DOC.get("blocks", {}) if isinstance(_EARLY_FD_DOC, dict) else {}


def bh_measured_rate(eid):
    """D-18 measured Both Halves Under 1.5 "No" rate for one fixture:
    (rate, n_home, n_away, source), or None when no half-time source
    yields a rate for both teams."""
    enr = EARLY_ENR.get(eid, {}) if isinstance(EARLY_ENR, dict) else {}
    gth = enr.get("goal_timing_halves", {}) if isinstance(enr, dict) else {}
    fd = EARLY_FD.get(eid, {}) if isinstance(EARLY_FD, dict) else {}
    return gp.measured_both_halves_no_rate(
        gth, (fd or {}).get("measured_both_halves") if fd and fd.get("covered") else None)

def pois(lam, k):
    return math.exp(-lam) * lam ** k / math.factorial(k)

def p_over(lam, line):
    """(P(win), P(push)) for a totals line; .5 lines have no push."""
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

def half_win_xcheck(md, side, hscale=1.0):
    """Rule-13b cross-check (audit D-F1): the match win implied by the
    half goal rates vs the blended 1X2. Returns (ok, dev): ok iff the
    half-implied win is within 10 pts of the blended 1X2 win prob.
    Mirrors build_batch5.py's Win Either Half cross-check; the half
    rates are this variant's own (raw MODEL rates here)."""
    lh_half = (md["h1f"] + md["h2f"]) * hscale
    la_half = (md["a1f"] + md["a2f"]) * hscale
    ph_h, _, pa_h = p_1x2(lh_half, la_half)
    ref = ph_h if side == "Home" else pa_h
    one = md["ph"] if side == "Home" else md["pa"]
    dev = abs(ref - one)
    return dev <= 0.10, dev


def ti(odds_list):
    """margin-removed true implied probs for a list of odds (same market
    group). v4 (NE1): delegates to goat_scoring — the one margin-removal
    definition in the engine (adjudication defect 2)."""
    return gs.margin_removed_implied(odds_list)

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

def get_markets(eid, name):
    """all market entries with this NAME on the event; returns {outcome: odds} merged."""
    out = {}
    for m in EV_BY_ID[eid].get("odds", {}).get("markets", []):
        if m.get("name") == name:
            for k, v in m.get("outcomes", {}).items():
                out[k] = v
    return out

def has_market(eid, name):
    return any(m.get("name") == name for m in EV_BY_ID[eid].get("odds", {}).get("markets", []))

def rnd(x, n=3):
    return round(x, n)

# ---------------------------------------------------------------- model data
# lam_h/lam_a: rule-20 attack/defence estimator, shrunk to league mean.
# ph/pd/pa: blended 1X2 (Poisson + preview-model consensus).
# halves: 1H/2H goal for-rates per team (goal_timing_halves, last 10).
# corners_lam: (home team corners lam, away team corners lam, total lam)
_MODEL_PATH = os.path.join(BASE, "model_2026-12-06.json")
if os.path.exists(_MODEL_PATH):
    _MODEL_DOC = json.load(open(_MODEL_PATH))
    MODEL = _MODEL_DOC["model"]
    _META_DOC = _MODEL_DOC["meta"]
    _ORDER_DOC = _MODEL_DOC["order"]
    _NOTES_DOC = _MODEL_DOC.get("notes", {})
    H1_LAM = {}
    H2_LAM = {}
    META = _META_DOC
    _DEC02_FALLBACK = False
else:
    # F8 e2e fallback (board-blocker fix, 6 Dec 2026): the F8 suite test
    # runs this driver in a temp run dir holding only early_events.json
    # (the 2 Dec overnight fixtures), so no model file exists there.
    # Fall back to the embedded 2 Dec model/meta/order/rationale — the
    # staging F8 driver's data, verbatim — so the end-to-end test can
    # run. A real run dir always carries model_2026-12-06.json and
    # takes the file path above; this branch never runs there.
    MODEL = {
     "sr:match:76990444": dict(lh=1.27, la=0.97, ph=0.45, pd=0.29, pa=0.26,
        h1f=0.6, h1a=0.8, h2f=0.8, h2a=0.5, a1f=0.6, a1a=0.2, a2f=0.4, a2a=0.4,
        p1_o05=0.646, p2_o05=0.756, bhu_no_direct=0.50, corners=(4.8, 4.3, 9.1),
        data=60, news_note="6 previews; home lean + low scoring"),
     "sr:match:77233898": dict(lh=1.95, la=0.85, ph=0.63, pd=0.22, pa=0.15,
        h1f=0.67, h1a=0.33, h2f=0.67, h2a=0.33, a1f=0.71, a1a=0.0, a2f=0.86, a2a=0.86,
        p1_o05=None, p2_o05=None, bhu_no_direct=0.619, corners=None,
        data=25, news_note="10+ previews; Tachira win + goals"),
     "sr:match:76244862": dict(lh=0.96, la=1.26, ph=0.30, pd=0.29, pa=0.41,
        h1f=0.5, h1a=0.67, h2f=1.0, h2a=0.5, a1f=0.67, a1a=0.17, a2f=0.5, a2a=0.5,
        p1_o05=None, p2_o05=None, bhu_no_direct=0.50, corners=None,
        data=60, news_note="5 previews; Mount Pleasant slight favourite, low scoring"),
     "sr:match:75449126": dict(lh=2.01, la=0.65, ph=0.70, pd=0.17, pa=0.13,
        h1f=0.7, h1a=0.3, h2f=0.7, h2a=0.5, a1f=0.7, a1a=0.6, a2f=0.8, a2a=0.8,
        p1_o05=None, p2_o05=None, bhu_no_direct=0.60, corners=None,
        data=60, news_note="7 previews; Potosi win + altitude"),
     "sr:match:76990446": dict(lh=1.60, la=0.80, ph=0.48, pd=0.27, pa=0.25,
        h1f=0.7, h1a=0.4, h2f=0.6, h2a=0.4, a1f=0.8, a1a=0.5, a2f=0.7, a2a=0.3,
        p1_o05=0.626, p2_o05=0.747, bhu_no_direct=0.60, corners=(3.5, 3.9, 7.4),
        data=60, news_note="5 previews; home lean, suspensions both sides"),
     "sr:match:77253748": dict(lh=2.80, la=0.60, ph=0.90, pd=0.07, pa=0.03,
        h1f=2.2, h1a=0.0, h2f=1.0, h2a=0.0, a1f=0.5, a1a=0.0, a2f=1.0, a2a=0.0,
        p1_o05=None, p2_o05=None, bhu_no_direct=None, corners=None,
        data=35, news_note="5 previews; USA massive favourite, Jamaica never scored vs USA"),
    }
    # 1H total lambda override (USA: regressed from the n=1 7-goal half)
    H1_LAM = {"sr:match:77253748": 2.5}
    H2_LAM = {"sr:match:77253748": 2.0}

    META = {
     "sr:match:76990444": dict(home="CA Bucaramanga", away="Deportivo Cali", league="Liga DIMAYOR",
        kickoff="00:20", previews=6, thin=False),
     "sr:match:77233898": dict(home="Deportivo Tachira", away="Anzoategui FC", league="Copa Venezuela",
        kickoff="00:30", previews=10, thin=True),
     "sr:match:76244862": dict(home="Portmore United", away="Mount Pleasant FC", league="CONCACAF Caribbean Cup",
        kickoff="01:00", previews=5, thin=False),
     "sr:match:75449126": dict(home="Real Potosi", away="FC Universitario de Vinto", league="Division Profesional",
        kickoff="01:30", previews=7, thin=False),
     "sr:match:76990446": dict(home="America de Cali", away="Millonarios FC", league="Liga DIMAYOR",
        kickoff="02:30", previews=5, thin=False),
     "sr:match:77253748": dict(home="USA", away="Jamaica", league="CONCACAF Championship, Women",
        kickoff="02:30", previews=5, thin=True),
    }
    _DEC02_PICK_META = {
     "sr:match:76990444": dict(market="Home Team Total Corners", specifier="total=3.5", outcome="Over 3.5",
        edge_basis="implied",
        rationale=("Bucaramanga corners last-5: 5.0 for, Cali 4.6 against -> expected 4.8, P(Over 3.5)=70.6% vs "
          "margin-removed implied 61.7% (gismo match_statistics, retrieved 1 Dec 2026 21:15 UTC). Previews agree a "
          "tight home win (DeepPitch home 41-42%, Pitchside Lab 49%, most likely 1-0) - a 1-0 still produces home "
          "corners. Caveat: season corner avg 3.85 vs last-5 5.0. Corner pick: confidence 70.6-9 band-4 corners = 58. "
          "Runner-up: Goal Bounds 1-3 (57.58), Cali AH +1.5 (57.78).")),
     "sr:match:77233898": dict(market="Over/Under", specifier="total=1.5", outcome="Over 1.5",
        edge_basis="implied",
        rationale=("Copa Venezuela FINAL at Pueblo Nuevo. Tachira scored 2+ in 7/10, form WWWWW, 14 unbeaten; "
          "Anzoategui over25 57.1% (n=7). Expected total 2.80 -> P(Over 1.5)=76.9% vs implied 73.1% (gismo). "
          "Previews: beta5 Tachira 64%, Over 2.5 52%; TipsterBattle Tachira HT win + win + Over 2.5. THIN DATA: no "
          "league table (cup), OU n=3, H2H only 4 meetings (below the 5 minimum, quarantined) - Data 25, thin_data. "
          "TheyScored's 1-2 Anzoategui prediction contradicts all other sources and is rejected.")),
     "sr:match:76244862": dict(market="Goal Bounds", specifier="", outcome="1-3",
        edge_basis="implied",
        rationale=("Caribbean Cup FINAL first leg, Sabina Park. Expected total 2.22 -> P(1-3 goals)=70.7% vs 63.6% "
          "implied by the book's own exact-total partition (Goal Bounds ranges overlap, so margin removal uses the "
          "exact-total '0','1','2','3','4','5+' partition). Previews agree low-scoring: Mount Pleasant slight "
          "favourite (Pitchside 39%, WinComparator 40.7%), Under 2.5 56.2%, H2H avg 1.83 over 23 meetings. "
          "Runner-up 1H Over 0.5 (53.47). NOTE: EV at the offered 1.39 is -1.7% - this is a combined-score pick, a "
          "lean, not a value edge at the raw price.")),
     "sr:match:75449126": dict(market="Draw No Bet", specifier="", outcome="Home",
        edge_basis="EV",
        rationale=("Potosi 4th (1.70ppg) vs Vinto 12th (1.04ppg), 18 pts apart; Potosi home 7-4-2 (GF 20 GA 7) vs "
          "Vinto away 2-2-9 (GA 28). Altitude 3,962m vs Vinto based at 433m (KickoffHour, cross-verified with gismo). "
          "Blended P(H)=70%, P(D)=17% -> fair DNB 1.19, book 1.16, EV edge -1.8 (lean, wins on combined score; DC 1X "
          "ties at 56.50 and DNB wins the tie on the EV edge and higher odds). NOTE: book prices Over 2.5 at 1.12 "
          "(implied 83.3%) vs model 49.7% - model is conservative on goals; the result pick is unaffected.")),
     "sr:match:76990446": dict(market="Home O/U", specifier="total=0.5", outcome="Over 0.5",
        edge_basis="implied",
        rationale=("America scored 1.42/game season, 1.67 at home (15 in 9); lambda_h 1.60 -> P(score >=1)=79.8% vs "
          "implied 70.1%. America unbeaten at home (6-3-0, GA 3 in 9) and 9 league games unbeaten (KickoffHour); "
          "Millonarios away 1-2-6, conceded 16 in 9. Suspensions both sides, cross-verified (forepitch + KickoffHour: "
          "America out Hurtado, Carrascal, Rosero, Quintero, Bertel; Millonarios out Arias, Guerrero, Contreras, "
          "Silva, Giordana) - TheyScored 'no missing players' contradicts and is rejected as the less-detailed source.")),
     "sr:match:77253748": dict(market="1X2", specifier="", outcome="Home",
        edge_basis="implied",
        rationale=("W Championship semifinal. USA 8-0 QF win, 17 straight wins without conceding (fifaworldcupnews); "
          "Jamaica never scored vs USA in 6 meetings (Jamaica Gleaner, InsideWorldFootball); gismo H2H 4-0/5-0/4-0/6-0. "
          "P(H)=90% (Poisson 82.8%, lifted by H2H + clean-sheet run) vs implied 87.6%. THIN DATA: single-match OU "
          "samples quarantined, no league table - Data 35, thin_data. NOTE: the §15 band map has no row above 80% "
          "implied; the highest defined discount (-12) is applied and flagged.")),
    }
    _DEC02_FALLBACK = True
# RAW S4 bodies (specifiers live here; the flat early_events.json drops them).
_RAW_BY_ID = {}
_raw_dir = os.path.join(BASE, "raw")
for _f in (os.listdir(_raw_dir) if os.path.isdir(_raw_dir) else []):
    if _f.startswith("early_odds_") and _f.endswith(".json"):
        try:
            _d = json.load(open(os.path.join(BASE, "raw", _f)))
            _eid = ((_d.get("data") or {}).get("eventId"))
            if _eid:
                _RAW_BY_ID[_eid] = _d.get("data") or {}
        except ValueError:
            pass


# F-319 (11 Dec 2026): recalibrate the agent model onto the main-board
# basis before pricing. The agent triple was never anchored to the
# book, so claimed edges ran median ~25 pts and the Batch A 25-pt cap
# quarantined the whole 11 Dec early board (4/4, raw edges
# 26.5-35.8). Main drivers fit lambdas to the book and blend 60/40
# toward de-vigged implied; gs.main_basis_early_model applies exactly
# that, treating agent lambdas as preview xG. Cap unchanged.
for _eid in list(MODEL):
    if _eid not in EV_BY_ID:
        continue
    _o1x2 = get_markets(_eid, "1X2")
    _book = None
    if _o1x2 and all(k in _o1x2 for k in ("Home", "Draw", "Away")):
        _book, _ = ti([_o1x2["Home"], _o1x2["Draw"], _o1x2["Away"]])
    _lam_book = None
    _tot = get_markets(_eid, "Over/Under")
    if _tot and "Over 2.5" in _tot and "Under 2.5" in _tot:
        _tis, _ = ti([_tot["Over 2.5"], _tot["Under 2.5"]])
        _lo, _hi = 0.5, 6.0
        for _ in range(40):
            _mid = (_lo + _hi) / 2
            if p_over(_mid, 2.5)[0] < _tis[0]:
                _lo = _mid
            else:
                _hi = _mid
        _lam_book = (_lo + _hi) / 2
    MODEL[_eid] = gs.main_basis_early_model(MODEL[_eid], _book,
                                            _lam_book)

results = {}
for eid, md in MODEL.items():
    lam = md["lh"] + md["la"]
    ph0, pd0, pa0 = p_1x2(md["lh"], md["la"])
    # F-225: the AH margin distribution is built from the blended-basis
    # re-solve (MODEL ph/pd/pa), never the pure grid — the pure grid is
    # what let Al Sadd claim P(home win) 53.6% + P(away not-lose)
    # 62.7% = 116.3%. The ±0.5 AH lines already read the blend
    # directly; only the ±1.0/±1.5 lines (and their push probs) read
    # this margin, so the re-solve changes exactly those lines. When
    # the blend cannot be inverted within tolerance, the margin-based
    # lines are not priced at all (see the AH blocks below).
    ah_lh, ah_la, ah_dev = gp.resolve_blended_lambdas(md["ph"], md["pd"], md["pa"], lam)
    ah_ok = ah_dev <= gp.AH_BLEND_TOLERANCE
    ah_note = ("AH ±1.0/±1.5 priced off the blended-basis re-solve (λ %.2f–%.2f, invariant dev %.1f pts)."
               % (ah_lh, ah_la, ah_dev * 100) if ah_ok else
               "AH ±1.0/±1.5 NOT priced: blended 1X2 cannot be inverted to a Poisson grid within %.0f pts "
               "(dev %.1f pts) — ±0.5 lines still read the blend directly."
               % (gp.AH_BLEND_TOLERANCE * 100, ah_dev * 100))
    mdg = margin_dist(ah_lh, ah_la)
    l1 = H1_LAM.get(eid, md["h1f"] + md["a1f"])
    l2 = H2_LAM.get(eid, md["h2f"] + md["a2f"])
    h = dict(
        lam=lam, poisson_1x2=(ph0, pd0, pa0), margin=mdg,
        ah_lh=ah_lh, ah_la=ah_la, ah_dev=ah_dev, ah_ok=ah_ok, ah_note=ah_note,
        p_over15=p_over(lam, 1.5)[0], p_over25=p_over(lam, 2.5)[0],
        p_over35=p_over(lam, 3.5)[0], p_btts=(1 - pois(md["lh"], 0)) * (1 - pois(md["la"], 0)),
        l1=l1, l2=l2, p1h_o05=1 - pois(l1, 0), p2h_o05=1 - pois(l2, 0),
        p1h_o15=1 - pois(l1, 0) - pois(l1, 1), p2h_o15=1 - pois(l2, 0) - pois(l2, 1),
        weh_h=1 - (1 - p_half_win(md["h1f"], md["a1f"])) * (1 - p_half_win(md["h2f"], md["a2f"])),
        weh_a=1 - (1 - p_half_win(md["a1f"], md["h1f"])) * (1 - p_half_win(md["a2f"], md["h2f"])),
        p_win_h1=p_half_win(md["h1f"], md["a1f"]), p_win_h2=p_half_win(md["h2f"], md["a2f"]),
        gb13=sum(pois(lam, k) for k in (1, 2, 3)),
        gb24=sum(pois(lam, k) for k in (2, 3, 4)),
        p_marg_ge2_h=sum(v for k, v in mdg.items() if k >= 2),
        p_marg_ge2_a=sum(v for k, v in mdg.items() if k <= -2),
    )
    results[eid] = h

# ---------------------------------------------------------------- candidates
# Each candidate: (label, raw_prob, book_odds, true_implied, edge_pts, ev_bool, conf_extra, news, in_set)
# edge_pts: raw edge (raw - true implied) in pp, or EV edge in pp for refund markets.
def cand(eid, label, raw, odds_list, idx, ev=False, fair=None, conf_extra=0, news=70, in_set=True,
         ev_kind=None, ev_p_win=None, ev_p_draw=None, ev_p_push=0.0):
    tis, _ = ti(odds_list)
    imp = tis[idx]
    if ev:
        edge = raw * (odds_list[idx] - fair) * 100  # raw here = P(win) for EV method
        # for DNB/DC the "raw_prob" passed is P(win); conf uses not-lose prob - handled by caller
        return dict(label=label, raw=raw, odds=odds_list[idx], imp=imp, edge=edge, ev=True,
                    in_set=in_set, conf_extra=conf_extra, news=news,
                    ev_kind=ev_kind, ev_p_win=ev_p_win, ev_p_draw=ev_p_draw,
                    ev_p_push=ev_p_push)
    return dict(label=label, raw=raw, odds=odds_list[idx], imp=imp, edge=(raw - imp) * 100,
                ev=False, in_set=in_set, conf_extra=conf_extra, news=news)

def score_cand(eid, c, raw_for_conf=None, data=None, news=None):
    md = MODEL[eid]
    raw_pct = (raw_for_conf if raw_for_conf is not None else c["raw"]) * 100
    conf = raw_pct - band_gap(c["imp"] * 100) - c.get("conf_extra", 0)
    # F-247 (9 Dec 2026): clip to [0, 100] — a confidence IS a
    # probability; the F7 fitted bands carry negative discounts at
    # 70%+ (-3.8), so raw - gap can exceed 100. Same clip as
    # goat_scoring.confidence_from_raw. (Owed in live too: the live
    # early-pass driver computes this inline without the clip.)
    conf = min(100.0, max(0.0, conf))
    conf = round(conf, 1)
    # v4 (NE1): value_edge is the CALIBRATED edge — one definition
    # (adjudication defect 3). Non-EV: confidence - margin-removed
    # implied. EV (refund markets): the EV edge recomputed with the
    # band-discounted win probability (rule 25: never the not-lose
    # edge). The discount is the total actually applied to the
    # confidence (band gap + conf_extra, e.g. corners -4), applied
    # once to the win probability. Rule 21: the raw edge (+3) is a
    # RANKING input, never a filter — no gate is applied here.
    if c["ev"]:
        discount = raw_pct - conf
        ce = gs.calibrated_ev_edge(c["ev_p_win"], c["odds"], discount,
                                   p_draw=c.get("ev_p_draw"),
                                   p_push=c.get("ev_p_push", 0.0),
                                   kind=c["ev_kind"])
    else:
        ce = gs.calibrated_edge(conf, c["imp"] * 100)
    ve = round(ce, 1)
    total, ecomp = score(ce, conf, data if data is not None else md["data"],
                         lowvar(raw_pct), news if news is not None else c.get("news", 70))
    return dict(conf=conf, value_edge=ve, total=total, edge_comp=ecomp,
                # D-75 (F-283): record the probability the confidence was
                # computed from (raw_for_conf when given, else the
                # candidate's raw), so the evidence audit can re-derive it.
                conf_basis=round(raw_pct, 1),
                breakdown=dict(edge=ecomp, confidence=conf, data=data if data is not None else md["data"],
                               lowvar=lowvar(raw_pct), news=news if news is not None else c.get("news", 70),
                               total=total))

ALL = {}
for eid, md in MODEL.items():
    r = results[eid]
    cands = []
    ev = EV_BY_ID[eid]
    # 1X2
    o = [get_markets(eid, "1X2")[k] for k in ("Home", "Draw", "Away")]
    for lbl, p, i in (("1X2 Home", md["ph"], 0), ("1X2 Draw", md["pd"], 1), ("1X2 Away", md["pa"], 2)):
        cands.append(cand(eid, lbl, p, o, i, news=100 if i == 0 else 70))
    # DNB (EV method; raw stored = P(win), conf uses the push-adjusted win prob)
    dnb = get_markets(eid, "Draw No Bet")
    if dnb and "Home" in dnb and "Away" in dnb:
        for side, pwin in (("Home", md["ph"]), ("Away", md["pa"])):
            fair = (1 - md["pd"]) / pwin
            c = cand(eid, f"DNB {side}", pwin, [dnb["Home"], dnb["Away"]], 0 if side == "Home" else 1,
                     ev=True, fair=fair, news=100,
                     ev_kind="dnb", ev_p_win=pwin, ev_p_draw=md["pd"])
            c["not_lose"] = pwin / (1 - md["pd"]) if md["pd"] < 1 else pwin
            cands.append(c)
    # DC (EV method)
    dc = get_markets(eid, "Double Chance")
    if dc and all(k in dc for k in ("Home or Draw", "Home or Away", "Draw or Away")):
        # DC outcomes overlap (each pair shares a result): their raw implied probs sum to
        # ~2 x (1 + margin), so de-vig by sum/2, not by the full sum.
        dc_odds = [dc["Home or Draw"], dc["Home or Away"], dc["Draw or Away"]]
        dc_tis, _ = ti(dc_odds)
        dc_tis = [t * 2.0 for t in dc_tis]  # ti() divided by full sum; DC needs sum/2
        for lbl, pout, fair in (("DC 1X", md["ph"] + md["pd"], 1 / (md["ph"] + md["pd"])),
                                ("DC 12", 1 - md["pd"], 1 / (1 - md["pd"])),
                                ("DC X2", md["pd"] + md["pa"], 1 / (md["pd"] + md["pa"]))):
            idx = {"DC 1X": 0, "DC 12": 1, "DC X2": 2}[lbl]
            edge = pout * (dc_odds[idx] - fair) * 100
            c = dict(label=lbl, raw=pout, odds=dc_odds[idx], imp=dc_tis[idx], edge=edge,
                     ev=True, in_set=True, conf_extra=0, news=100, not_lose=pout,
                     ev_kind="dc", ev_p_win=pout)
            cands.append(c)
    # Totals Over 1.5 / 2.5
    tot = get_markets(eid, "Over/Under")
    if tot:
        for line, p in ((1.5, r["p_over15"]), (2.5, r["p_over25"])):
            k = f"Over {line}"
            if k in tot:
                cands.append(cand(eid, f"Over {line}", p, [tot[k], tot[f"Under {line}"]], 0, news=100))
    # Asian Totals (Phase 1): the DISTINCT "Asian Total" market —
    # not the Over/Under lines above (those stay under totals).
    # Flag-gated; no such market was offered on 9+10 Dec.
    if gs.phase1_new_families_enabled():
        at = get_markets(eid, "Asian Total")
        if at:
            for line, p in ((1.5, r["p_over15"]), (2.5, r["p_over25"])):
                k = f"Over {line}"
                if k in at:
                    cands.append(cand(eid, f"Asian Total Over {line}", p, [at[k], at[f"Under {line}"]], 0, news=100))
    # BTTS Yes
    btts = get_markets(eid, "GG/NG")
    if "Yes" in btts:
        cands.append(cand(eid, "BTTS Yes", r["p_btts"], [btts["Yes"], btts["No"]], 0, news=70))
    # Draw-or-BTTS (Phase 1): "Draw Or GG/NG", Yes only. P(Yes) =
    # P(draw) + P(BTTS) - P(draw AND BTTS), from the one exact Poisson
    # grid — never the independence shortcut. Flag-gated.
    if gs.phase1_new_families_enabled():
        dob = get_markets(eid, "Draw Or GG/NG")
        if "Yes" in dob and "No" in dob:
            _p_both = sum(pois(md["lh"], k) * pois(md["la"], k) for k in range(1, 13))
            _p_yes = md["pd"] + r["p_btts"] - _p_both
            cands.append(cand(eid, "Draw or BTTS Yes", _p_yes, [dob["Yes"], dob["No"]], 0, news=70))
    wts = get_markets(eid, "Which Team To Score")
    if "Both teams" in wts and "Yes" not in btts:  # USA proxy (no GG/NG market)
        odds_all = [wts[k] for k in ("Both teams", "Only Home", "Only Away", "None")]
        tis, _ = ti(odds_all)
        c = dict(label="BTTS Yes (Which Team To Score - Both teams)", raw=r["p_btts"],
                 odds=wts["Both teams"], imp=tis[0], edge=(r["p_btts"] - tis[0]) * 100,
                 ev=False, in_set=True, conf_extra=0, news=70)
        cands.append(c)
    # Full-time team totals (Home O/U / Away O/U) - Over 0.5 / Over 1.5 in rule-19 set
    for mname, lam_t, side in (("Home O/U", md["lh"], "Home"), ("Away O/U", md["la"], "Away")):
        m = get_markets(eid, mname)
        for line, p in ((0.5, 1 - pois(lam_t, 0)),
                        (1.5, 1 - pois(lam_t, 0) - pois(lam_t, 1))):
            k = f"Over {line}"
            if k in m:
                cands.append(cand(eid, f"{side} Team Total Over {line}", p,
                                  [m[k], m[f"Under {line}"]], 0, news=100))
    # Half-scoped team totals — D-27: the half-twin of the loop above
    # (Over 0.5 / Over 1.5 only — the early pass's rule-19 set).
    # Flag-gated.
    if gs.d27_new_markets_enabled():
        for mname, lam_t, side, half in (("1st Half - Home O/U", md["h1f"], "Home", "1H"),
                                         ("1st Half - Away O/U", md["a1f"], "Away", "1H"),
                                         ("2nd Half - Home Team Total", md["h2f"], "Home", "2H"),
                                         ("2nd Half - Away Team Total", md["a2f"], "Away", "2H")):
            m = get_markets(eid, mname)
            for line, p in ((0.5, 1 - pois(lam_t, 0)),
                            (1.5, 1 - pois(lam_t, 0) - pois(lam_t, 1))):
                k = f"Over {line}"
                if k in m:
                    cands.append(cand(eid, f"{half} {side} Team Total Over {line}", p,
                                      [m[k], m[f"Under {line}"]], 0, news=100))
    # Halves totals Over 0.5 (empirical blend where available, else Poisson)
    h1 = get_markets(eid, "1st Half - Over/Under")
    h2 = get_markets(eid, "2nd Half - Total")
    if h1 and "Over 0.5" in h1:
        raw = md["p1_o05"] if md["p1_o05"] is not None else r["p1h_o05"]
        cands.append(cand(eid, "1H Over 0.5", raw, [h1["Over 0.5"], h1["Under 0.5"]], 0, news=70))
    if h2 and "Over 0.5" in h2:
        raw = md["p2_o05"] if md["p2_o05"] is not None else r["p2h_o05"]
        cands.append(cand(eid, "2H Over 0.5", raw, [h2["Over 0.5"], h2["Under 0.5"]], 0, news=70))
    if h1 and "Over 1.5" in h1:
        cands.append(cand(eid, "1H Over 1.5", r["p1h_o15"], [h1["Over 1.5"], h1["Under 1.5"]], 0, news=70))
    if h2 and "Over 1.5" in h2:
        cands.append(cand(eid, "2H Over 1.5", r["p2h_o15"], [h2["Over 1.5"], h2["Under 1.5"]], 0, news=70))
    # Both Halves Under 1.5 - No (D-18, 10 Dec 2026): the ONLY rate is the
    # measured one — the mean of the two teams' empirical rates of 2+-goal
    # halves, counted from half-time scores (bh_measured_rate: football-data
    # first, else goal-timing halves last-10, both sides n>=5). When it is
    # None the market is UNAVAILABLE on this fixture — no candidate, "Not
    # publicly available" — never priced from the Poisson total. The old
    # md["bhu_no_direct"] was Poisson from half lambdas despite the name
    # "direct"; it no longer prices this market.
    bh = get_markets(eid, "Both Halves Under X.5")
    _bh = bh_measured_rate(eid)
    if bh and "No" in bh and "Yes" in bh and _bh is not None:
        _c = cand(eid, "Both Halves Under 1.5 - No", _bh[0],
                  [bh["No"], bh["Yes"]], 0, news=70)
        _c.update({"bh_rate": round(_bh[0], 4), "bh_n_home": _bh[1],
                   "bh_n_away": _bh[2], "bh_source": _bh[3]})
        cands.append(_c)
    # Win Either Half (in-set only if the rule-13b cross-check passes)
    for side, raw, mname in (("Home", r["weh_h"], "Home To Win Either Half"),
                             ("Away", r["weh_a"], "Away To Win Either Half")):
        m = get_markets(eid, mname)
        if m:
            # Rule 13b (audit D-F1): gate in-set on the half-win
            # cross-check vs 1X2, as batch 5 does.
            ok, _dev = half_win_xcheck(md, side)
            cands.append(cand(eid, f"Win Either Half {side}", raw, [m["Yes"], m["No"]], 0,
                              news=70, in_set=ok))
    # Half-scoped 1X2 — D-27: the half-twin of the 1X2 block, off the
    # half lambdas (de-vigged like full-match 1X2, in_set=True — the
    # halves norm). Flag-gated.
    if gs.d27_new_markets_enabled():
        for mname, hf, ha, half in (("1st Half - 1X2", md["h1f"], md["a1f"], "1H"),
                                    ("2nd Half - 1X2", md["h2f"], md["a2f"], "2H")):
            m = get_markets(eid, mname)
            if m and all(k in m for k in ("Home", "Draw", "Away")):
                _pwh = p_half_win(hf, ha); _pwa = p_half_win(ha, hf)
                _pdh = max(0.0, 1.0 - _pwh - _pwa)
                o = [m[k] for k in ("Home", "Draw", "Away")]
                for lbl, p, i in ((f"{half} 1X2 Home", _pwh, 0), (f"{half} 1X2 Draw", _pdh, 1),
                                  (f"{half} 1X2 Away", _pwa, 2)):
                    cands.append(cand(eid, lbl, p, o, i, news=70))
    # 1st Half Double Chance — D-27: the 1H twin of the full-match DC
    # block (same EV method). Flag-gated.
    if gs.d27_new_markets_enabled():
        h1dc = get_markets(eid, "1st Half - Double Chance")
        if h1dc and all(k in h1dc for k in ("Home or Draw", "Home or Away", "Draw or Away")):
            _pwh1 = p_half_win(md["h1f"], md["a1f"]); _pwa1 = p_half_win(md["a1f"], md["h1f"])
            _pd1 = max(0.0, 1.0 - _pwh1 - _pwa1)
            dc_odds = [h1dc["Home or Draw"], h1dc["Home or Away"], h1dc["Draw or Away"]]
            dc_tis, _ = ti(dc_odds)
            dc_tis = [t * 2.0 for t in dc_tis]  # ti() divided by full sum; DC needs sum/2
            for lbl, pout, fair in (("1H DC 1X", 1 - _pwa1, 1 / (1 - _pwa1)),
                                    ("1H DC 12", 1 - _pd1, 1 / (1 - _pd1)),
                                    ("1H DC X2", 1 - _pwh1, 1 / (1 - _pwh1))):
                idx = {"1H DC 1X": 0, "1H DC 12": 1, "1H DC X2": 2}[lbl]
                edge = pout * (dc_odds[idx] - fair) * 100
                c = dict(label=lbl, raw=pout, odds=dc_odds[idx], imp=dc_tis[idx], edge=edge,
                         ev=True, in_set=True, conf_extra=0, news=100, not_lose=pout,
                         ev_kind="dc", ev_p_win=pout)
                cands.append(c)
    # Clean Sheet / Win to Nil — D-27 (10 Dec 2026): one family for
    # all clean-sheet shapes. Priced off the one exact Poisson grid
    # (same pattern as Draw-or-BTTS): P(team clean sheet) =
    # P(opponent goals = 0); P(win to nil) = P(win AND opponent 0);
    # P(Or Any Clean Sheet) = P(result) + P(any clean sheet) -
    # P(result AND any clean sheet). Yes only (like BTTS Yes only).
    # Flag-gated.
    if gs.d27_new_markets_enabled():
        _p_cs_h = pois(md["la"], 0); _p_cs_a = pois(md["lh"], 0)
        _p_any_cs = _p_cs_h + _p_cs_a - _p_cs_h * _p_cs_a
        _p_wtn_h = (1 - pois(md["lh"], 0)) * _p_cs_h
        _p_wtn_a = _p_cs_a * (1 - pois(md["la"], 0))
        _p_00 = pois(md["lh"], 0) * pois(md["la"], 0)
        _cs = (
            ("Clean Sheet Home", "Home Team Clean Sheet", _p_cs_h),
            ("Clean Sheet Away", "Away Team Clean Sheet", _p_cs_a),
            ("Win To Nil Home", "Home Team Win To Nil", _p_wtn_h),
            ("Win To Nil Away", "Away Team Win To Nil", _p_wtn_a),
            ("Or Any Clean Sheet Home", "Home Or Any Clean Sheet", md["ph"] + _p_any_cs - _p_wtn_h),
            ("Or Any Clean Sheet Away", "Away Or Any Clean Sheet", md["pa"] + _p_any_cs - _p_wtn_a),
            ("Or Any Clean Sheet Draw", "Draw Or Any Clean Sheet", md["pd"] + _p_any_cs - _p_00),
        )
        _p_cs_h1 = pois(md["a1f"], 0); _p_cs_a1 = pois(md["h1f"], 0)
        _p_cs_h2 = pois(md["a2f"], 0); _p_cs_a2 = pois(md["h2f"], 0)
        _cs_h = (
            ("1H Clean Sheet Home", "1st Half - Home Clean Sheet", _p_cs_h1),
            ("1H Clean Sheet Away", "1st Half - Away Clean Sheet", _p_cs_a1),
            ("2H Clean Sheet Home", "2nd Half - Home Clean Sheet", _p_cs_h2),
            ("2H Clean Sheet Away", "2nd Half - Away Clean Sheet", _p_cs_a2),
            ("1H Win To Nil Home", "HT Home to Win to Nil Yes/No", (1 - pois(md["h1f"], 0)) * _p_cs_h1),
            ("1H Win To Nil Away", "HT Away to Win to Nil Yes/No", _p_cs_a1 * (1 - pois(md["a1f"], 0))),
            ("2H Win To Nil Home", "2nd Half Home to Win to Nil Y/N", (1 - pois(md["h2f"], 0)) * _p_cs_h2),
            ("2H Win To Nil Away", "2nd Half Away to Win to Nil Y/N", _p_cs_a2 * (1 - pois(md["a2f"], 0))),
        )
        for _lbl, _mname, _p in list(_cs) + list(_cs_h):
            _m = get_markets(eid, _mname)
            if _m and "Yes" in _m and "No" in _m:
                cands.append(cand(eid, _lbl, _p, [_m["Yes"], _m["No"]], 0, news=70))
    # Goal Bounds: ranges overlap, so they are NOT a partition - de-vig over the
    # exact-total partition ('0','1','2','3','4','5+') and sum the exact probs per range.
    gb = get_markets(eid, "Goal Bounds")
    if gb:
        exact = ["0", "1", "2", "3", "4", "5+"]
        if all(k in gb for k in exact):
            etis, _ = ti([gb[k] for k in exact])
            exact_p = dict(zip(exact, etis))
            for lbl, rng in (("1-3", ("1", "2", "3")), ("2-4", ("2", "3", "4"))):
                if lbl in gb:
                    p = r["gb13"] if lbl == "1-3" else r["gb24"]
                    imp = sum(exact_p[k] for k in rng)
                    c = dict(label=f"Goal Bounds {lbl}", raw=p, odds=gb[lbl], imp=imp,
                             edge=(p - imp) * 100, ev=False, in_set=True, conf_extra=0, news=70)
                    cands.append(c)
    # Corners
    if md["corners"]:
        hcl, acl, tcl = md["corners"]
        for mname, lam_c, side in (("Home Team Total Corners", hcl, "Home"),
                                   ("Away Team Total Corners", acl, "Away")):
            m = get_markets(eid, mname)
            if m and "Over 3.5" in m:
                p = 1 - sum(pois(lam_c, k) for k in range(4))
                cands.append(cand(eid, f"{side} Corners Over 3.5", p, [m["Over 3.5"], m["Under 3.5"]], 0,
                                  conf_extra=4, news=70))
        m = get_markets(eid, "Corners - Over/Under")
        if m and "Over 7.5" in m:
            p = 1 - sum(pois(tcl, k) for k in range(8))
            cands.append(cand(eid, "Total Corners Over 7.5", p, [m["Over 7.5"], m["Under 7.5"]], 0,
                              conf_extra=4, news=70))
    # AH lines (underdog +1.5 and +1.0 where offered; dominant-team lines priced for record)
    ah = get_markets(eid, "Handicap")
    # NE31/rule 19: underdog +1.0/+1.5 lines are in the set; the dominant
    # team's lines are in via rule 18; every other AH line is out.
    _dom = "Home" if md["ph"] >= md["pa"] else "Away"
    _und = "Away" if _dom == "Home" else "Home"
    if abs(md["ph"] - md["pa"]) < 0.05:
        _und = "both"
    def _ah_in(side, line):
        if line in ("+1.0", "+1.5") and (side == _und or _und == "both"):
            return True
        return side == _dom
    if ah:
        for lbl, p, key, side, line in (
            ("AH Home +1.5", 1 - r["p_marg_ge2_a"], "Home (+1.5)", "Home", "+1.5"),
            ("AH Away +1.5", 1 - r["p_marg_ge2_h"], "Away (+1.5)", "Away", "+1.5"),
            ("AH Home -0.5", md["ph"], "Home (-0.5)", "Home", "-0.5"),
            ("AH Away -0.5", md["pa"], "Away (-0.5)", "Away", "-0.5"),
            ("AH Home -1.5", r["p_marg_ge2_h"], "Home (-1.5)", "Home", "-1.5"),
            ("AH Away -1.5", r["p_marg_ge2_a"], "Away (-1.5)", "Away", "-1.5"),
            ("AH Away +0.5", md["pd"] + md["pa"], "Away (+0.5)", "Away", "+0.5"),
            ("AH Home +0.5", md["ph"] + md["pd"], "Home (+0.5)", "Home", "+0.5"),
        ):
            # F-225: margin-based lines (±1.5) are not priced when the
            # blend cannot be inverted within tolerance; the ±0.5
            # lines read the blend directly and are unaffected.
            if line in ("+1.5", "-1.5") and not r.get("ah_ok", True):
                continue
            in_set = _ah_in(side, line)
            _opp = {"Home (+1.5)": "Away (-1.5)", "Away (+1.5)": "Home (-1.5)",
                    "Home (-0.5)": "Away (+0.5)", "Away (-0.5)": "Home (+0.5)",
                    "Home (-1.5)": "Away (+1.5)", "Away (-1.5)": "Home (+1.5)",
                    "Away (+0.5)": "Home (-0.5)",
                    "Home (+0.5)": "Away (-0.5)"}.get(key)
            if key in ah and _opp in ah:
                o = [ah[key], ah[_opp]]
                c = cand(eid, lbl, p, o, 0, news=100)
                c["in_set"] = in_set
                cands.append(c)
    # AH +1.0 push lines (underdog side is in the rule-19 set; EV method, rule 25)
    # plus AH -1.0 push lines (dominant-team rule-18 lines).
    # F-225: all four are margin-based — not priced when the blend
    # cannot be inverted within tolerance.
    if ah and r.get("ah_ok", True):
        for lbl, pwin, ppush, key, side, line in (
            ("AH Away +1.0", md["pd"] + md["pa"], r["margin"].get(1, 0.0), "Away (+1.0)", "Away", "+1.0"),
            ("AH Home +1.0", md["ph"] + md["pd"], r["margin"].get(-1, 0.0), "Home (+1.0)", "Home", "+1.0"),
            ("AH Home -1.0", r["p_marg_ge2_h"], r["margin"].get(1, 0.0), "Home (-1.0)", "Home", "-1.0"),
            ("AH Away -1.0", r["p_marg_ge2_a"], r["margin"].get(-1, 0.0), "Away (-1.0)", "Away", "-1.0"),
        ):
            in_set = _ah_in(side, line)
            _opp = {"Away (+1.0)": "Home (-1.0)", "Home (+1.0)": "Away (-1.0)",
                    "Home (-1.0)": "Away (+1.0)", "Away (-1.0)": "Home (+1.0)"}.get(key)
            if key in ah and _opp in ah:
                opp = _opp
                value = pwin + 0.5 * ppush
                fair = 1.0 / value if value > 0 else 999.0
                tis2, _ = ti([ah[key], ah[opp]])
                c = dict(label=lbl, raw=value, odds=ah[key], imp=tis2[0],
                         edge=pwin * (ah[key] - fair) * 100, ev=True, in_set=in_set,
                         conf_extra=0, news=100, not_lose=value,  # conf/elig use value incl. half-push
                         ev_kind="ah", ev_p_win=pwin, ev_p_push=ppush)
                cands.append(c)
    ALL[eid] = cands

_LABEL_MAP = {
    "1X2 Home": ("1X2", "Home"), "1X2 Draw": ("1X2", "Draw"), "1X2 Away": ("1X2", "Away"),
    "DNB Home": ("Draw No Bet", "Home"), "DNB Away": ("Draw No Bet", "Away"),
    "DC 1X": ("Double Chance", "Home or Draw"), "DC 12": ("Double Chance", "Home or Away"),
    "DC X2": ("Double Chance", "Draw or Away"),
    "Over 1.5": ("Over/Under", "Over 1.5"), "Over 2.5": ("Over/Under", "Over 2.5"),
    # Phase 1: the new families' labels (flag-gated candidates above).
    "Asian Total Over 1.5": ("Asian Total", "Over 1.5"),
    "Asian Total Over 2.5": ("Asian Total", "Over 2.5"),
    "Draw or BTTS Yes": ("Draw Or GG/NG", "Yes"),
    "BTTS Yes": ("GG/NG", "Yes"),
    "BTTS Yes (Which Team To Score - Both teams)": ("Which Team To Score", "Both teams"),
    "Home Team Total Over 0.5": ("Home O/U", "Over 0.5"),
    "Home Team Total Over 1.5": ("Home O/U", "Over 1.5"),
    "Away Team Total Over 0.5": ("Away O/U", "Over 0.5"),
    "Away Team Total Over 1.5": ("Away O/U", "Over 1.5"),
    "1H Over 0.5": ("1st Half - Over/Under", "Over 0.5"),
    "1H Over 1.5": ("1st Half - Over/Under", "Over 1.5"),
    "2H Over 0.5": ("2nd Half - Total", "Over 0.5"),
    "2H Over 1.5": ("2nd Half - Total", "Over 1.5"),
    # D-27: half-scoped team totals / half 1X2 / 1H DC / Clean Sheet.
    "1H Home Team Total Over 0.5": ("1st Half - Home O/U", "Over 0.5"),
    "1H Home Team Total Over 1.5": ("1st Half - Home O/U", "Over 1.5"),
    "1H Away Team Total Over 0.5": ("1st Half - Away O/U", "Over 0.5"),
    "1H Away Team Total Over 1.5": ("1st Half - Away O/U", "Over 1.5"),
    "2H Home Team Total Over 0.5": ("2nd Half - Home Team Total", "Over 0.5"),
    "2H Home Team Total Over 1.5": ("2nd Half - Home Team Total", "Over 1.5"),
    "2H Away Team Total Over 0.5": ("2nd Half - Away Team Total", "Over 0.5"),
    "2H Away Team Total Over 1.5": ("2nd Half - Away Team Total", "Over 1.5"),
    "1H 1X2 Home": ("1st Half - 1X2", "Home"), "1H 1X2 Draw": ("1st Half - 1X2", "Draw"),
    "1H 1X2 Away": ("1st Half - 1X2", "Away"),
    "2H 1X2 Home": ("2nd Half - 1X2", "Home"), "2H 1X2 Draw": ("2nd Half - 1X2", "Draw"),
    "2H 1X2 Away": ("2nd Half - 1X2", "Away"),
    "1H DC 1X": ("1st Half - Double Chance", "Home or Draw"),
    "1H DC 12": ("1st Half - Double Chance", "Home or Away"),
    "1H DC X2": ("1st Half - Double Chance", "Draw or Away"),
    "Clean Sheet Home": ("Home Team Clean Sheet", "Yes"),
    "Clean Sheet Away": ("Away Team Clean Sheet", "Yes"),
    "Win To Nil Home": ("Home Team Win To Nil", "Yes"),
    "Win To Nil Away": ("Away Team Win To Nil", "Yes"),
    "Or Any Clean Sheet Home": ("Home Or Any Clean Sheet", "Yes"),
    "Or Any Clean Sheet Draw": ("Draw Or Any Clean Sheet", "Yes"),
    "Or Any Clean Sheet Away": ("Away Or Any Clean Sheet", "Yes"),
    "1H Clean Sheet Home": ("1st Half - Home Clean Sheet", "Yes"),
    "1H Clean Sheet Away": ("1st Half - Away Clean Sheet", "Yes"),
    "2H Clean Sheet Home": ("2nd Half - Home Clean Sheet", "Yes"),
    "2H Clean Sheet Away": ("2nd Half - Away Clean Sheet", "Yes"),
    "1H Win To Nil Home": ("HT Home to Win to Nil Yes/No", "Yes"),
    "1H Win To Nil Away": ("HT Away to Win to Nil Yes/No", "Yes"),
    "2H Win To Nil Home": ("2nd Half Home to Win to Nil Y/N", "Yes"),
    "2H Win To Nil Away": ("2nd Half Away to Win to Nil Y/N", "Yes"),
    "Both Halves Under 1.5 - No": ("Both Halves Under X.5", "No"),
    "Win Either Half Home": ("Home To Win Either Half", "Yes"),
    "Win Either Half Away": ("Away To Win Either Half", "Yes"),
    "Goal Bounds 1-3": ("Goal Bounds", "1-3"), "Goal Bounds 2-4": ("Goal Bounds", "2-4"),
    "Home Corners Over 3.5": ("Home Team Total Corners", "Over 3.5"),
    "Away Corners Over 3.5": ("Away Team Total Corners", "Over 3.5"),
    "Total Corners Over 7.5": ("Corners - Over/Under", "Over 7.5"),
    "AH Home +1.5": ("Handicap", "Home (+1.5)"), "AH Away +1.5": ("Handicap", "Away (+1.5)"),
    "AH Home -0.5": ("Handicap", "Home (-0.5)"), "AH Away -0.5": ("Handicap", "Away (-0.5)"),
    "AH Home -1.5": ("Handicap", "Home (-1.5)"), "AH Away -1.5": ("Handicap", "Away (-1.5)"),
    "AH Away +0.5": ("Handicap", "Away (+0.5)"), "AH Home +0.5": ("Handicap", "Home (+0.5)"),
    "AH Away +1.0": ("Handicap", "Away (+1.0)"), "AH Home +1.0": ("Handicap", "Home (+1.0)"),
    "AH Home -1.0": ("Handicap", "Home (-1.0)"), "AH Away -1.0": ("Handicap", "Away (-1.0)"),
}


def pick_meta_from_label(eid, label):
    """(market, specifier, outcome) for a pick label, from the RAW S4 body.

    Rule 24: the specifier comes from the live market entry, never
    constructed. Raises if the label is unmapped or the live entry is gone.
    """
    if label not in _LABEL_MAP:
        raise ValueError(f"pick label {label!r} has no live-market mapping")
    mname, outcome = _LABEL_MAP[label]
    raw = _RAW_BY_ID.get(eid) or {}
    for m in raw.get("markets") or []:
        if m.get("name") != mname:
            continue
        for o in m.get("outcomes") or []:
            if o.get("desc") == outcome:
                return {"market": mname,
                        "specifier": m.get("specifier") or "",
                        "outcome": outcome}
    raise ValueError(f"live market {mname!r} outcome {outcome!r} not found for {eid}")



# FIX (F8, 5 Dec 2026): the pick is gs.decide_pick — max CALIBRATED
# value edge among the eligible pool (raw_prob >= 50% with the Phase 7
# flag OFF; floor-free with it ON) — not max combined score. The
# combined score plays no part here (kept for reporting only under
# Phase 7; with the flag OFF it keeps its old role in the slip order),
# matching batches 4/5/6.
#
# Eligibility, VERIFIED by reading every candidate this driver builds:
# NO Under-direction candidate exists in this driver — Under lines are
# only ever the second element of a margin-removal odds pair, never a
# candidate — and NO OR-market candidate exists (no " Or " market is
# ever priced). The reduced eligibility is therefore raw_prob >= 50%
# alone. The one "Under"-named candidate, "Both Halves Under 1.5 -
# No", is over-direction (outcome No = NOT under 1.5 in both halves)
# and stays eligible.
#
# story_verdict=None: the story selector does not run at 22:00, so
# there is no story input to the early pass. KNOWN GAP (F8): the
# early pass picks without story input until the story selector is
# wired to run at 22:00 — do not wire story into the early pass here.
VALUE_FLOOR = gs.PIVOT_FALLBACK_VALUE_FLOOR  # G1a floor (S3, 5 Dec 2026): the shared constant, not a local -5.0 literal — slips_config global.eligibility.value_floor


def label_to_book(label):
    """(market, specifier, outcome) for a candidate label (F8).
    The early driver's candidates carry no market/outcome fields —
    only a label — so the verdict's book identity is derived from the
    label. Specifier convention matches the batch drivers: totals
    "total=<line>", Handicap "hcp=<home-side line>" (Away +1.5 is
    Home -1.5). Raises ValueError on a label with no book market."""
    s = str(label or "")
    if s.startswith("1X2 "):
        return ("1X2", "", s[4:])
    if s.startswith("DNB "):
        return ("Draw No Bet", "", s[4:])
    if s.startswith("DC "):
        return ("Double Chance", "", {"1X": "Home or Draw",
                                      "12": "Home or Away",
                                      "X2": "Draw or Away"}[s[3:]])
    if s.startswith("AH "):
        side, text = s[3:].split(" ", 1)
        line = float(text)
        home_line = line if side == "Home" else -line
        return ("Handicap", "hcp=%g" % home_line, "%s (%s)" % (side, text))
    if s.startswith("BTTS Yes (Which Team To Score"):
        return ("Which Team To Score", "", "Both teams")
    if s.startswith("BTTS"):
        return ("GG/NG", "", "Yes")
    if s.startswith(("Home Team Total Over ", "Away Team Total Over ")):
        side = "Home" if s.startswith("Home") else "Away"
        line = s.rsplit(" ", 1)[1]
        return ("%s O/U" % side, "total=%s" % line, "Over %s" % line)
    if s.startswith("1H Over "):
        return ("1st Half - Over/Under", "total=%s" % s[8:], "Over %s" % s[8:])
    if s.startswith("2H Over "):
        return ("2nd Half - Total", "total=%s" % s[8:], "Over %s" % s[8:])
    if s == "Both Halves Under 1.5 - No":
        # F-216: the live market is line-specific (marketId 59), so
        # the book identity must carry total=1.5, not a blank specifier.
        return ("Both Halves Under X.5", "total=1.5", "No")
    if s.startswith("Win Either Half "):
        return ("%s To Win Either Half" % s[16:], "", "Yes")
    if s.startswith("Goal Bounds "):
        return ("Goal Bounds", "", s[12:])
    if s.endswith("Corners Over 3.5"):
        side = "Home" if s.startswith("Home") else "Away"
        return ("%s Team Total Corners" % side, "total=3.5", "Over 3.5")
    if s.startswith("Total Corners Over "):
        return ("Corners - Over/Under", "total=%s" % s[19:], "Over %s" % s[19:])
    # Phase 1: the new families' labels (flag-gated candidates above).
    if s.startswith("Asian Total Over "):
        return ("Asian Total", "total=%s" % s[17:], "Over %s" % s[17:])
    if s.startswith("Draw or BTTS "):
        return ("Draw Or GG/NG", "", "Yes")
    # D-27: half-scoped team totals / half 1X2 / 1H DC / Clean Sheet.
    if s.startswith("1H Home Team Total Over ") or s.startswith("1H Away Team Total Over "):
        side = "Home" if s.startswith("1H Home") else "Away"
        line = s.rsplit(" ", 1)[1]
        return ("1st Half - %s O/U" % side, "total=%s" % line, "Over %s" % line)
    if s.startswith("2H Home Team Total Over ") or s.startswith("2H Away Team Total Over "):
        side = "Home" if s.startswith("2H Home") else "Away"
        line = s.rsplit(" ", 1)[1]
        return ("2nd Half - %s Team Total" % side, "total=%s" % line, "Over %s" % line)
    if s.startswith("1H 1X2 "):
        return ("1st Half - 1X2", "", s[7:])
    if s.startswith("2H 1X2 "):
        return ("2nd Half - 1X2", "", s[7:])
    if s.startswith("1H DC "):
        return ("1st Half - Double Chance", "", {"1X": "Home or Draw",
                                                 "12": "Home or Away",
                                                 "X2": "Draw or Away"}[s[6:]])
    if s.startswith("Clean Sheet "):
        return ("%s Team Clean Sheet" % s[12:], "", "Yes")
    if s.startswith("Win To Nil "):
        return ("%s Team Win To Nil" % s[11:], "", "Yes")
    if s.startswith("Or Any Clean Sheet "):
        return ({"Home": "Home Or Any Clean Sheet",
                 "Draw": "Draw Or Any Clean Sheet",
                 "Away": "Away Or Any Clean Sheet"}[s[19:]], "", "Yes")
    if s.startswith("1H Clean Sheet "):
        return ("1st Half - %s Clean Sheet" % s[15:], "", "Yes")
    if s.startswith("2H Clean Sheet "):
        return ("2nd Half - %s Clean Sheet" % s[15:], "", "Yes")
    if s.startswith("1H Win To Nil "):
        return ("HT %s to Win to Nil Yes/No" % s[14:], "", "Yes")
    if s.startswith("2H Win To Nil "):
        return ("2nd Half %s to Win to Nil Y/N" % s[14:], "", "Yes")
    if s.startswith("Over "):
        return ("Over/Under", "total=%s" % s[5:], "Over %s" % s[5:])
    raise ValueError("F8: early pick label %r maps to no book market" % label)


def fallback_below_floor_of(decision, value_edge):
    """True iff decide_pick fell back (rule 21: no candidate cleared
    the 50% floor) AND the fallback pick's calibrated edge is below
    the -5 floor. The pick is KEPT — rule 21 requires a pick for
    every analysable fixture, so the floor must never create a NO_BET
    here; the breach is flagged on the verdict, never silent."""
    return bool(decision.get("fallback_used")) and float(value_edge) < VALUE_FLOOR


def load_early_story_verdicts(base_dir):
    """D-67 (Phase 2 story-first): the early story records for this
    run, read from <base>/early_story/story_verdicts.json — the file
    the 22:00 story run writes and the merge slice
    (story_selector.merge_early_story_verdicts) reads. Returns
    ({eventId: story record}, note): note is None when the file was
    read, else a short reason ("missing" / "unreadable: ..."). A
    missing file is normal at 22:00 build time (the story step runs
    after this driver); it is reported by the caller, never raised
    here, so a missing story file cannot kill the overnight board."""
    path = os.path.join(base_dir or "", "early_story",
                        "story_verdicts.json")
    if not os.path.exists(path):
        return {}, "missing"
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError) as exc:
        return {}, "unreadable: %s: %s" % (type(exc).__name__, exc)
    verdicts = doc.get("verdicts") if isinstance(doc, dict) else None
    if not isinstance(verdicts, list):
        return {}, "unreadable: no verdicts list"
    by_id = {}
    for v in verdicts:
        if isinstance(v, dict) and v.get("eventId"):
            by_id[v["eventId"]] = v
    return by_id, None


def attach_early_verdict_records(verdicts, events_by_id, story_by_id):
    """D-67 (Phase 2 story-first): every early-pass verdict must carry
    its event record AND its story record. Attaches, in place, the
    verdict's event record as v["event"] (the raw event dict the
    verdict was built from) and its story record as
    v["story_verdict"] when one exists. A verdict with no story record
    is flagged, never silently complete: v["story_record_missing"]
    True + v["story_record_missing_reason"]. Returns the list of
    eventIds with no story record (the gap list the caller writes to
    early_story_gaps.json). Pure dict work: no I/O, never raises on
    a missing event/story lookup (a verdict whose event is absent
    from events_by_id simply carries no "event" key, and the gap
    list still records its missing story record)."""
    gaps = []
    for v in verdicts or []:
        if not isinstance(v, dict):
            continue
        eid = v.get("eventId")
        ev = (events_by_id or {}).get(eid) if eid else None
        if isinstance(ev, dict):
            v["event"] = ev
        sv = (story_by_id or {}).get(eid) if eid else None
        if isinstance(sv, dict):
            v["story_verdict"] = sv
            # Lift the story pick + truthful alignment flags to the
            # verdict top level, where board_gate / validate_board
            # read the printed flags. story_gate.story_pick_of already
            # falls back to the nested pick, so nested-only no longer
            # reads as no_story_pick; the lift keeps the printed flags
            # present and truthful under the single story_gate
            # definition instead of absent or stale. Flags recomputed
            # from the shipped market/outcome, never copied from the
            # nested record: aligned fallthrough needs the chosen+
            # matched entry to be the shipped leg on the same side as
            # the story pick, and the printed fallthrough flag is
            # fallthrough-only (aligned and not exact) so exact and
            # fallthrough counts never double count one leg.
            sp = sv.get("story_pick")
            if isinstance(sp, dict) and sp.get("market"):
                from story_gate import same_side as _same_side
                v["story_pick"] = sp
                _norm = lambda x: " ".join(
                    str(x or "").strip().lower().split())
                _exact = (_norm(v.get("market")) == _norm(sp.get("market"))
                          and _norm(v.get("outcome"))
                          == _norm(sp.get("outcome")))
                v.setdefault("story_fallthrough", [])
                _aligned_ft = any(
                    isinstance(e, dict) and e.get("chosen")
                    and e.get("matched")
                    and _norm(e.get("market")) == _norm(v.get("market"))
                    and _norm(e.get("outcome")) == _norm(v.get("outcome"))
                    for e in v.get("story_fallthrough") or []) \
                    and _same_side(sp.get("outcome"), v.get("outcome"))
                v["story_exact_match"] = _exact
                v["story_aligned_fallthrough"] = _aligned_ft \
                    and not _exact
                v["story_disagrees"] = not (_exact or _aligned_ft)
            else:
                # No usable nested pick: clear any stale top-level
                # pick/flags so they cannot be read as this
                # verdict's story state.
                for _key in ("story_pick", "story_exact_match",
                             "story_aligned_fallthrough",
                             "story_disagrees"):
                    v.pop(_key, None)
        else:
            for _key in ("story_pick", "story_exact_match",
                         "story_aligned_fallthrough",
                         "story_disagrees"):
                v.pop(_key, None)
            v["story_record_missing"] = True
            v["story_record_missing_reason"] = (
                "no story record for %s in "
                "early_story/story_verdicts.json (the story step has "
                "not run for this fixture yet)" % (eid,))
            gaps.append(eid)
    return gaps


# score all candidates (F8: eligibility for decide_pick is raw_prob >=
# 50% only — the old rule-19 bar, raw >= 65% AND odds <= 1.55 AND in
# the low-variance set, no longer decides the pick).
print("=" * 100)
PICKS = {}
DECISIONS = {}
NO_CANDIDATES = []
for eid, cands in ALL.items():
    print(f"\n== {META[eid]['home']} v {META[eid]['away']}  (lam={results[eid]['lam']:.2f}, Poisson 1X2 "
          f"H{results[eid]['poisson_1x2'][0]:.3f} D{results[eid]['poisson_1x2'][1]:.3f} A{results[eid]['poisson_1x2'][2]:.3f} | "
          f"blend H{MODEL[eid]['ph']} D{MODEL[eid]['pd']} A{MODEL[eid]['pa']})")
    scored = []
    for c in cands:
        raw_for_conf = c.get("not_lose") if c["ev"] else None
        s = score_cand(eid, c, raw_for_conf=raw_for_conf)
        c["score"] = s
        # F8: decide_pick eligibility (raw_prob >= 50% with the Phase 7
        # flag OFF; see the decide_pick call below for why the
        # Under/OR parts are vacuous in this driver). Phase 7 (10 Dec
        # 2026, GOAT_PHASE7_OBJECTIVE=ON): the 50% floor is gone, so
        # every candidate is eligible here (the Phase 3 edge gate
        # replaces the floor). raw_prob is not_lose*100 for EV
        # candidates, raw*100 otherwise — the same probability
        # score_cand used for the LowVar band and confidence.
        raw_prob = (c.get("not_lose") if c["ev"] else c["raw"]) * 100
        c["raw_prob"] = raw_prob
        elig = gs.phase7_objective() or raw_prob >= 50.0
        c["eligible"] = elig
        scored.append(c)
        print(f"  {'ELIG' if elig else '    '} {c['label']:42s} raw={c['raw']*100:5.1f}% odds={c['odds']:<5} "
              f"imp={c['imp']*100:5.1f}% edge={c['edge']:+6.1f} conf={s['conf']:5.1f} ve={s['value_edge']:+6.1f} "
              f"score={s['total']:6.2f} {s['breakdown']}")
    decision = gs.decide_pick(
        [dict(key=i, edge=c["score"]["value_edge"], raw_prob=c["raw_prob"],
              eligible=c["eligible"], market=None, outcome=None,
              label=c["label"], ref=c)
         for i, c in enumerate(scored)],
        None)  # F8 known gap: no story input at 22:00 (see above)
    if decision["pick"] is None:
        # Phase 3 flag ON: decide_pick returned None because the
        # gate emptied the pool — name the gate reason in the log.
        # (The NO_CANDIDATES dump below still carries a single
        # data_void code for the whole list; per-fixture codes are
        # a follow-up, not this phase.)
        _gate_note = ((" (%s)" % decision.get("reason"))
                      if decision.get("no_bet_reason_code") else "")
        print(f"  !! NO CANDIDATE PRICED for {eid} — recorded as NO_BET{_gate_note}")
        NO_CANDIDATES.append(eid)
        continue
    best = decision["pick"]["ref"]
    PICKS[eid] = best
    DECISIONS[eid] = decision
    print(f"  >>> PICK: {best['label']} @ {best['odds']}  score {best['score']['total']} "
          f"ve {best['score']['value_edge']:+.1f} ({decision['reason']})")

_cand_dump = os.path.join(os.environ.get("TMPDIR", "/tmp"), "early_candidates.json")
# NE13: the NE1/live dump comprehension was broken — `{eid: [one dict]
# for ... for c in cs}` kept only the LAST candidate per fixture. The
# dump is a debug artifact (no verdict field depends on it); fixed to
# dump every scored candidate so family scores can be audited against it.
json.dump({eid: [{k: v for k, v in c.items() if k != 'score'} | {"score": c["score"]} for c in cs] for eid, cs in ALL.items()},
          open(_cand_dump, "w"), indent=1, default=str)
print("\nPicks saved to", _cand_dump)
for eid, b in PICKS.items():
    print(eid, "->", b["label"], "@", b["odds"], "score", b["score"]["total"])
if NO_CANDIDATES:
    print("NO_CANDIDATES:", NO_CANDIDATES)
    json.dump({"date": "2026-12-06", "run": "early_pass",
               "no_bet_reason_code": "data_void",
               "eventIds": NO_CANDIDATES},
              open(os.path.join(BASE, "early_no_bets.json"), "w"), indent=1)
if os.environ.get("EARLY_CANDIDATES_ONLY") == "1":
    _dump = {}
    for eid, b in PICKS.items():
        _pm = pick_meta_from_label(eid, b["label"])
        _dump[eid] = {"label": b["label"], "odds": b["odds"],
                      "score": b["score"], "raw": b["raw"],
                      "imp": b["imp"], "edge": b["edge"],
                      "market": _pm["market"], "specifier": _pm["specifier"],
                      "outcome": _pm["outcome"],
                      "edge_basis": "ev" if b.get("ev") else "implied",
                      "candidates": [{k: v for k, v in c.items()} for c in ALL[eid]]}
    json.dump(_dump, open(os.path.join(BASE, "early_candidates.json"), "w"),
              indent=1, default=str)
    print("CANDIDATES ONLY — wrote early_candidates.json; exiting before verdicts")
    sys.exit(0)

# ============================================================ PART 2: verdicts
# Pick metadata: live market NAME (never desc), specifier, outcome, edge basis.
# PICK_META comes from rationales_2026-12-06.json (written after pass 1).
# In candidates-only mode the file does not exist yet and is not needed.
if _DEC02_FALLBACK:
    # 2 Dec embedded rationale record (see the model fallback above).
    PICK_META = _DEC02_PICK_META
else:
    _RAT_PATH = os.path.join(BASE, "rationales_2026-12-06.json")
    PICK_META = json.load(open(_RAT_PATH)) if os.path.exists(_RAT_PATH) else {}

def family_of_label(label):
    s = str(label or "")
    if s.startswith("1X2 "):
        return "1x2"
    if s.startswith("DNB "):
        return "draw_no_bet"
    if s.startswith("DC "):
        return "double_chance"
    if s.startswith("AH "):
        return "asian_handicap"
    if s.startswith("BTTS"):
        return "btts"
    # Phase 1: the new families' labels (flag-gated candidates above).
    if s.startswith("Asian Total Over "):
        return "asian_totals"
    if s.startswith("Draw or BTTS"):
        return "draw_or_btts"
    if s.startswith("Excluded "):
        return "excluded_number_of_goals"
    # D-27: Clean Sheet / Win to Nil labels file under the new family
    # — before the "1H "/"2H " arms, which would otherwise claim the
    # half-scoped clean-sheet labels as halves / second_half_goals.
    if s.startswith(("Clean Sheet ", "Win To Nil ", "Or Any Clean Sheet ",
                    "1H Clean Sheet ", "1H Win To Nil ",
                    "2H Clean Sheet ", "2H Win To Nil ")):
        return "clean_sheet"
    # D-27: half-scoped team totals file under team_totals, and half
    # 1X2 / 1H DC under halves — before the "1H "/"2H " arms (a "2H "
    # label would otherwise file as second_half_goals).
    if s.startswith(("1H Home Team Total ", "1H Away Team Total ",
                    "2H Home Team Total ", "2H Away Team Total ")):
        return "team_totals"
    if s.startswith(("1H 1X2 ", "2H 1X2 ", "1H DC ")):
        return "halves"
    if s.startswith(("Home Team Total ", "Away Team Total ")):
        return "team_totals"
    if s.startswith("2H "):
        return "second_half_goals"
    if s.startswith("1H "):
        return "halves"
    if s.startswith("Win Either Half"):
        return "halves"
    if s.startswith("Both Halves"):
        return "both_halves"
    if s.startswith("Goal Bounds"):
        return "goal_bounds"
    if s.startswith("Total Corners") or s.endswith("Corners Over 3.5"):
        return "corners"
    if s.startswith("Over "):
        return "totals"
    return None


def p_win_for_pick(b, meta, md):
    """Mirror of analyse_batch4.p_win_for_pick (D3 fix), adapted to this
    driver's pick shape: its cand() dicts carry no family/market/outcome,
    so the family comes from family_of_label(b["label"]) and the outcome
    / market from the derived book dict (label_to_book of the pick's
    label); PICK_META supplies the rationale prose only. The verdict's p_win is ALWAYS the SELECTED
    side's 1X2 win probability (NE7) — never the home prob by default.
    Double Chance 12 resolves to home; corners keep the ph anchor; a
    Win Either Half pick resolves to its side's win prob via the label.
    (Audit A-F5: the old code recorded md["ph"] unconditionally, so an
    AH Away (+1.5) pick carried the HOME win prob.)
    """
    if b is None:
        return round(md["ph"], 3)
    fam = family_of_label(b.get("label"))
    if fam == "corners":
        return round(md["ph"], 3)
    out = (meta.get("outcome") or "") if meta else ""
    if fam == "double_chance":
        if out.startswith("Draw or Away"):
            return round(md["pa"], 3)
        return round(md["ph"], 3)  # 1X and 12 (12 resolves to home)
    label = b.get("label") or ""
    if label.startswith("Win Either Half Away"):
        return round(md["pa"], 3)
    if label.startswith("Win Either Half Home"):
        return round(md["ph"], 3)
    text = (out + " " + ((meta.get("market") or "") if meta else "")).lower()
    if out.startswith("Away") or "away team or" in text or "away or" in text:
        return round(md["pa"], 3)
    if out.startswith("Home") or "home team or" in text or "home or" in text:
        return round(md["ph"], 3)
    return round(md["ph"], 3)


def fam(family, selected, reason, combined_score=0.0):
    # NE13 (fix 9): combined_score defaults to 0.0; build_families()
    # overwrites it with the family's recorded score before returning.
    return {"family": family, "selected": selected, "reason": reason,
            "combined_score": round(float(combined_score), 2)}

def pct(x):
    return round(x * 100, 1)

def build_families(eid):
    """22 canonical keys, every family priced or explicitly not offered."""
    md, r = MODEL[eid], results[eid]
    ev = EV_BY_ID[eid]
    # NE13: the pick's family, needed by the reason text below — a
    # SELECTED family must not carry the "banned by rule 17" sentence
    # (the merge's fix-9 check excludes such families from the eligible
    # scores, so a selected family carrying it has no eligible score).
    _pick_family = family_of_label(PICKS[eid]["label"])
    if _pick_family is None:
        raise ValueError("NE13: early pick label %r maps to no family "
                         "(cannot record family scores)" % PICKS[eid]["label"])
    F = {}
    # 1x2
    o = [get_markets(eid, "1X2")[k] for k in ("Home", "Draw", "Away")]
    tis, _ = ti(o)
    F["1x2"] = fam("1x2", PICKS[eid]["label"].startswith("1X2"),
        f"Model H {pct(md['ph'])}% / D {pct(md['pd'])}% / A {pct(md['pa'])}% vs margin-removed implied "
        f"H {pct(tis[0])}% / D {pct(tis[1])}% / A {pct(tis[2])}%. "
        + ("Selected: Home." if PICKS[eid]["label"].startswith("1X2") else "Not selected: no 1X2 line outscores the pick."))
    # double_chance (5 Dec guard: some fixtures offer no Double Chance market)
    dc = get_markets(eid, "Double Chance")
    if dc and all(k in dc for k in ("Home or Draw", "Home or Away", "Draw or Away")):
        dcs = []
        for lbl, pout, fair, key in (("1X", md["ph"] + md["pd"], 1 / (md["ph"] + md["pd"]), "Home or Draw"),
                                     ("12", 1 - md["pd"], 1 / (1 - md["pd"]), "Home or Away"),
                                     ("X2", md["pd"] + md["pa"], 1 / (md["pd"] + md["pa"]), "Draw or Away")):
            evv = pout * (dc[key] - fair) * 100
            dcs.append(f"{lbl} @{dc[key]} EV {evv:+.1f}")
        F["double_chance"] = fam("double_chance", False,
            "EV method (rule 25): " + "; ".join(dcs) + ". Not selected: no DC line outscores the pick.")
    else:
        F["double_chance"] = fam("double_chance", False,
            "No Double Chance market offered on this fixture.")
    # draw_no_bet (5 Dec guard: some fixtures offer no Draw No Bet market)
    dnb = get_markets(eid, "Draw No Bet")
    if dnb and "Home" in dnb and "Away" in dnb:
        dnbs = []
        for side, pwin in (("Home", md["ph"]), ("Away", md["pa"])):
            fair = (1 - md["pd"]) / pwin
            evv = pwin * (dnb[side] - fair) * 100
            dnbs.append(f"{side} @{dnb[side]} fair {fair:.2f} EV {evv:+.1f}")
        F["draw_no_bet"] = fam("draw_no_bet", PICKS[eid]["label"].startswith("DNB"),
            "EV method (rule 25): " + "; ".join(dnbs) + ". "
            + ("Selected: DNB Home." if PICKS[eid]["label"].startswith("DNB") else "Not selected."))
    else:
        F["draw_no_bet"] = fam("draw_no_bet", False,
            "No Draw No Bet market offered on this fixture.")
    # asian_handicap
    ah = get_markets(eid, "Handicap")
    ah_lines = []
    for key, p in (("Home (+1.5)", 1 - r["p_marg_ge2_a"]), ("Away (+1.5)", 1 - r["p_marg_ge2_h"]),
                   ("Home (-0.5)", md["ph"]), ("Away (-0.5)", md["pa"]),
                   ("Home (-1.5)", r["p_marg_ge2_h"]), ("Away (-1.5)", r["p_marg_ge2_a"]),
                   ("Away (+0.5)", md["pd"] + md["pa"]),
                   ("Home (+0.5)", md["ph"] + md["pd"])):
        # F-225: margin-based lines (±1.5) are not priced when the blend
        # cannot be inverted within tolerance — keep them out of the
        # family text too, so the reason never lists an unpriced line.
        if ("+1.5" in key or "-1.5" in key) and not r.get("ah_ok", True):
            continue
        _opp = {"Home (+1.5)": "Away (-1.5)", "Away (+1.5)": "Home (-1.5)",
                "Home (-0.5)": "Away (+0.5)", "Away (-0.5)": "Home (+0.5)",
                "Home (-1.5)": "Away (+1.5)", "Away (-1.5)": "Home (+1.5)",
                "Away (+0.5)": "Home (-0.5)",
                "Home (+0.5)": "Away (-0.5)"}.get(key)
        if key in ah and _opp in ah:
            opp = _opp
            t2, _ = ti([ah[key], ah[opp]])
            ah_lines.append(f"{key} @{ah[key]} P {pct(p)}% imp {pct(t2[0])}%")
    for _k, _pw, _pp in (("Away (+1.0)", md["pd"] + md["pa"], r["margin"].get(1, 0.0)),
                          ("Home (+1.0)", md["ph"] + md["pd"], r["margin"].get(-1, 0.0)),
                          ("Home (-1.0)", r["p_marg_ge2_h"], r["margin"].get(1, 0.0)),
                          ("Away (-1.0)", r["p_marg_ge2_a"], r["margin"].get(-1, 0.0))):
        # F-225: ±1.0 lines are margin-based — same skip as above.
        if not r.get("ah_ok", True):
            continue
        if _k in ah:
            _val = _pw + 0.5 * _pp
            ah_lines.append(f"{_k} @{ah[_k]} value {pct(_val)}% (push line, EV method)")
    F["asian_handicap"] = fam("asian_handicap", False,
        "Priced from the goals distribution: " + "; ".join(ah_lines) + ". "
        "Favourite-side +1.5/+0.5 lines are NOT in the rule-19 low-variance set (underdog side only, plus rule-18 "
        "dominant-team lines); no pivot applies here, so they are evaluated, not selected. "
        + r.get("ah_note", ""))
    # handicap_3way (the (X:Y) outcomes inside the same "Handicap" market)
    h3 = []
    for hc, p in (("(1:0)", md["ph"] + md["pd"]), ("(0:1)", md["pd"] + md["pa"])):
        keys = [f"Home {hc}", f"Draw {hc}", f"Away {hc}"]
        if all(k in ah for k in keys):
            t3, _ = ti([ah[k] for k in keys])
            h3.append(f"Handicap {hc}: Home @{ah[keys[0]]} P {pct(p)}% imp {pct(t3[0])}%")
    F["handicap_3way"] = fam("handicap_3way", False,
        ("Priced: " + "; ".join(h3) + ". Not in the rule-19 low-variance set; Home (1:0) duplicates DC 1X "
         "(same payoff, negative EV) - evaluated, not selected.") if h3 else
        "No 3-way handicap lines offered on this fixture.")
    # totals
    tot = get_markets(eid, "Over/Under")
    tlines = []
    for line, p in ((1.5, r["p_over15"]), (2.5, r["p_over25"]), (3.5, r["p_over35"])):
        k = f"Over {line}"
        if k in tot:
            t2, _ = ti([tot[k], tot[f"Under {line}"]])
            tlines.append(f"Over {line} @{tot[k]} P {pct(p)}% imp {pct(t2[0])}%")
    for line in (1, 2, 3, 4):
        k = f"Over {line}"
        if k in tot:
            pw, pp = p_over(r["lam"], float(line))
            tlines.append(f"Over {line} @{tot[k]} P(win) {pct(pw)}% P(push) {pct(pp)}% (whole line, refund)")
    # NE13: the ban sentence is dropped when totals IS the pick's family
    # (see _pick_family above — a selected family carrying "banned by
    # rule 17" has no eligible score under the merge's fix-9 check).
    under_note = (" Under-direction lines priced and banned by rule 17 (never selected)."
                  if _pick_family != "totals" else "")
    F["totals"] = fam("totals", PICKS[eid]["label"] in ("Over 1.5", "Over 2.5"),
        "Poisson lambda_total %.2f: " % r["lam"] + "; ".join(tlines) + "." + under_note
        + (" Selected: Over 1.5." if PICKS[eid]["label"] == "Over 1.5" else ""))
    # asian_totals: CUT 5 Dec 2026 (§6 step 3, D-b/B2) — but RECORDED
    # evaluated-not-selected (F-226 / F-228 ruling). Whole-number
    # lines are recorded under "totals" only (see the totals block
    # above); no separate family entry is priced, so this entry is
    # never selected.
    # asian_totals (Phase 1: CUT -> WHITELIST). The distinct "Asian
    # Total" market is now priced under its own family (see the
    # candidate block); the Over/Under whole lines still live under
    # totals (D6 labelling). The NE13 loop below sets selected /
    # combined_score from the pick and the candidates.
    _at = [c for c in ALL[eid] if family_of_label(c["label"]) == "asian_totals"]
    _at_offered = any((m.get("name") or "") == "Asian Total"
                      for m in ev.get("odds", {}).get("markets", []))
    F["asian_totals"] = fam("asian_totals", False,
        ("Priced: " + "; ".join(f"{c['label']} @{c['odds']} P {pct(c['raw'])}%" for c in _at) + ". " + ("Selected." if _pick_family == "asian_totals" else "Not selected."))
        if _at else
        ("Asian Total offered but not priced: Phase 1 rollout flag off (GOAT_PHASE1_NEW_FAMILIES kill switch).")
        if _at_offered and not gs.phase1_new_families_enabled() else
        "No distinct Asian Totals market offered (Over/Under covers the lines). Not selected.")
    # anytime_goalscorer (Phase 1): no player-level pricing model
    # exists anywhere (team-level enrichment only) — recorded
    # evaluated-not-selected, never selected.
    _ag_offered = any("Goalscorer" in (m.get("name") or "")
                      for m in ev.get("odds", {}).get("markets", []))
    F["anytime_goalscorer"] = fam("anytime_goalscorer", False,
        ("Anytime Goalscorer offered but not priced in this driver "
         "(no player-level pricing model); evaluated, not selected.")
        if _ag_offered else
        "No Anytime Goalscorer market offered on this fixture; evaluated, not selected.")
    # shots_on_target (Phase 1): this driver loads no enrichment, so
    # it has no SoT rates to price from — recorded offered /
    # not-offered only, like the cards entry.
    _sot_offered = any("Shots on Target" in (m.get("name") or "")
                       for m in ev.get("odds", {}).get("markets", []))
    F["shots_on_target"] = fam("shots_on_target", False,
        ("Shots on Target offered but not priced in this driver "
         "(no SoT rates in its inputs); evaluated, not selected.")
        if _sot_offered else
        "No Shots on Target market offered on this fixture; evaluated, not selected.")
    # draw_or_btts (Phase 1): priced from the exact Poisson grid (see
    # the candidate block). The NE13 loop below sets selected /
    # combined_score from the pick and the candidates.
    _db = [c for c in ALL[eid] if family_of_label(c["label"]) == "draw_or_btts"]
    _dob_offered = any((m.get("name") or "") == "Draw Or GG/NG"
                       for m in ev.get("odds", {}).get("markets", []))
    F["draw_or_btts"] = fam("draw_or_btts", False,
        ("Priced: " + "; ".join(f"{c['label']} @{c['odds']} P {pct(c['raw'])}%" for c in _db) + ". " + ("Selected." if _pick_family == "draw_or_btts" else "Not selected."))
        if _db else
        ("Draw Or GG/NG offered but not priced: Phase 1 rollout flag off (GOAT_PHASE1_NEW_FAMILIES kill switch).")
        if _dob_offered and not gs.phase1_new_families_enabled() else
        "No Draw Or GG/NG market offered on this fixture. Not selected.")
    # team_totals
    tt = []
    for mname, lam_t, side in (("Home O/U", md["lh"], "Home"), ("Away O/U", md["la"], "Away")):
        m = get_markets(eid, mname)
        for line in (0.5, 1.5):
            k = f"Over {line}"
            if k in m:
                p = 1 - pois(lam_t, 0) if line == 0.5 else 1 - pois(lam_t, 0) - pois(lam_t, 1)
                t2, _ = ti([m[k], m[f"Under {line}"]])
                tt.append(f"{side} Over {line} @{m[k]} P {pct(p)}% imp {pct(t2[0])}%")
    F["team_totals"] = fam("team_totals", PICKS[eid]["label"].startswith("Home Team Total") or PICKS[eid]["label"].startswith("Away Team Total"),
        ("Priced: " + "; ".join(tt) + ". " + ("Selected: " + PICKS[eid]["label"] + "." if PICKS[eid]["label"].startswith(("Home Team Total", "Away Team Total")) else "Not selected."))
        if tt else "No full-time team-total O/U market offered on this fixture.")
    # btts
    btts = get_markets(eid, "GG/NG")
    if "Yes" in btts:
        t2, _ = ti([btts["Yes"], btts["No"]])
        # NE13: the ban sentence is dropped when btts IS the pick's
        # family (a selected family carrying "banned by rule 17" has no
        # eligible score under the merge's fix-9 check).
        F["btts"] = fam("btts", False,
            f"GG/NG Yes @{btts['Yes']} P {pct(r['p_btts'])}% imp {pct(t2[0])}%."
            + (" Selected: BTTS Yes." if _pick_family == "btts"
               else " No (BTTS No) is Under-direction, banned by rule 17. Not selected."))
    else:
        wts = get_markets(eid, "Which Team To Score")
        if "Both teams" in wts:
            t4, _ = ti([wts[k] for k in ("Both teams", "Only Home", "Only Away", "None")])
            F["btts"] = fam("btts", False,
                f"No GG/NG market. Proxy 'Which Team To Score - Both teams' @{wts['Both teams']} P {pct(r['p_btts'])}% imp {pct(t4[0])}%. Not selected.")
        else:
            ndb = get_markets(eid, "No Draw Both Teams To Score Y/N")
            if "Yes" in ndb:
                # P(BTTS and not draw) = P(BTTS) - P(draw and BTTS)
                p_db = sum(pois(md["lh"], k) * pois(md["la"], k) for k in range(1, 7))
                p_btts_nd = r["p_btts"] - p_db
                t2, _ = ti([ndb["Yes"], ndb["No"]])
                F["btts"] = fam("btts", False,
                    f"No GG/NG and no Which Team To Score market. Closest proxy 'No Draw Both Teams To Score - Yes' @{ndb['Yes']} "
                    f"P(BTTS and not draw) {pct(p_btts_nd)}% imp {pct(t2[0])}%. Not selected.")
            else:
                F["btts"] = fam("btts", False, "No BTTS market offered on this fixture.")
    # both_halves (5 Dec guard: Central, Defence Force, Carolina offer no
    # Both Halves Under X.5 market; a missing market is recorded, not a crash)
    bho = get_markets(eid, "Both Halves Over X.5")
    bhu = get_markets(eid, "Both Halves Under X.5")
    # F8 addendum (5 Dec 2026): the old code indexed bhu["No"]/bho["Yes"]
    # unguarded, so a fixture offering no Both Halves market crashed
    # build_families. A missing market records the family as not
    # offered, like every other family here.
    if not (bhu and "No" in bhu and "Yes" in bhu and bho and "Yes" in bho):
        F["both_halves"] = fam("both_halves", False,
            "No Both Halves Under X.5 market offered on this fixture.")
        bh_done = True
    else:
        bh_done = False
    if not bh_done:
        bh_yes = r["p1h_o15"] * r["p2h_o15"]
        _bh = bh_measured_rate(eid)
        bhu_no = _bh[0] if _bh is not None else None
        t2, _ = ti([bhu["No"], bhu["Yes"]])
    # NE13: the ban sentence is dropped when both_halves IS the pick's
    # family (a selected family carrying "banned by rule 17" has no
    # eligible score under the merge's fix-9 check).
    if not bh_done:
        F["both_halves"] = fam("both_halves", False,
            (f"Under 1.5 - No @{bhu['No']} measured rate {pct(bhu_no)}% (home n={_bh[1]}, away n={_bh[2]}, {_bh[3]}) imp {pct(t2[0])}% (rule 4: Both Halves from counted half-time scores, not the Poisson total). "
             if _bh is not None else
             "Under 1.5 - No unavailable — no half-time rate (Not publicly available). ")
            + f"Over 1.5 - Yes @{bho['Yes']} P {pct(bh_yes)}% - Over-direction on halves is not in the rule-19 set. "
            + ("Selected: Both Halves Under 1.5 - No." if _pick_family == "both_halves"
               else "Under 1.5 - Yes is Under-direction, banned by rule 17. Not selected."))
    # halves
    h1 = get_markets(eid, "1st Half - Over/Under")
    h2 = get_markets(eid, "2nd Half - Total")
    hl = []
    if h1:
        for line in (0.5, 1.5):
            k = f"Over {line}"
            if k in h1:
                p = r["p1h_o05"] if line == 0.5 else r["p1h_o15"]
                if line == 0.5 and md["p1_o05"] is not None:
                    p = md["p1_o05"]
                t2, _ = ti([h1[k], h1[f"Under {line}"]])
                hl.append(f"1H {k} @{h1[k]} P {pct(p)}% imp {pct(t2[0])}%")
    # second_half_goals — Amendment A2 (5 Dec 2026): 2nd-half total
    # Over at EVERY offered line lives in its own family now, not
    # "halves" (whole lines: value incl. half-push, refund).
    l2 = H2_LAM.get(eid, md["h2f"] + md["a2f"])
    shl = []
    if h2:
        for k in sorted(h2.keys()):
            if not k.startswith("Over "):
                continue
            try:
                line = float(k.split(" ", 1)[1])
            except ValueError:
                continue
            if f"Under {k.split(' ', 1)[1]}" not in h2:
                continue
            pw, pp = p_over(l2, line)
            if pp > 0:
                shl.append(f"2H {k} @{h2[k]} P(win) {pct(pw)}% P(push) {pct(pp)}% (whole line, refund)")
            else:
                p = r["p2h_o05"] if line == 0.5 else r["p2h_o15"] if line == 1.5 else pw
                if line == 0.5 and md["p2_o05"] is not None:
                    p = md["p2_o05"]
                t2, _ = ti([h2[k], h2[f"Under {k.split(' ', 1)[1]}"]])
                shl.append(f"2H {k} @{h2[k]} P {pct(p)}% imp {pct(t2[0])}%")
    weh = []
    checks = []
    for side, raw, mname in (("Home", r["weh_h"], "Home To Win Either Half"), ("Away", r["weh_a"], "Away To Win Either Half")):
        m = get_markets(eid, mname)
        if m:
            t2, _ = ti([m["Yes"], m["No"]])
            # Rule 13b (audit D-F1): COMPUTE the half-win cross-check vs
            # 1X2 (half-implied match win within 10pts of the blended
            # 1X2) — the old code asserted it unconditionally.
            checks.append(half_win_xcheck(md, side))
            weh.append(f"Win Either Half {side} @{m['Yes']} P {pct(raw)}% imp {pct(t2[0])}%")
    if checks and all(ok for ok, _ in checks):
        xcheck = "Half-win cross-check vs 1X2 within 10pts (rule 13b). "
    elif checks:
        xcheck = ("Half-win cross-check vs 1X2 FAILED by "
                  f"{max(dev for _, dev in checks) * 100:.1f}pts (rule 13b). ")
    else:
        xcheck = ""
    F["halves"] = fam("halves", PICKS[eid]["label"] == "1H Over 0.5",
        "Halves totals: " + "; ".join(hl) + ". " + ("Win Either Half: " + "; ".join(weh) + ". " if weh else "No Win Either Half market offered. ")
        + xcheck
        + ("Selected: " + PICKS[eid]["label"] + "." if PICKS[eid]["label"] == "1H Over 0.5" else "Not selected."))
    # second_half_goals — Amendment A2 (5 Dec 2026): the 2H totals
    # moved here from "halves" (see above); a 2H pick selects THIS
    # family, not halves.
    F["second_half_goals"] = fam("second_half_goals", PICKS[eid]["label"].startswith("2H Over"),
        ("2nd-half lambda %.2f: " % l2 + "; ".join(shl) + ". "
         + ("Selected: " + PICKS[eid]["label"] + "." if PICKS[eid]["label"].startswith("2H Over") else "Not selected."))
        if shl else "No 2nd Half - Total market offered on this fixture.")
    # result_and_totals
    rt = get_markets(eid, "1X2 & Over/Under")
    if rt:
        home_o15 = p_joint_exact(md["lh"], md["la"], "Home", 1.5, over=True) if "Home & Over 1.5" in rt else None
        F["result_and_totals"] = fam("result_and_totals", False,
            "Joint probabilities from the exact Poisson grid (no independence assumption): "
            + (f"Home & Over 1.5 @{rt['Home & Over 1.5']} joint P {pct(home_o15)}%. " if home_o15 else "")
            + "Under-side combos banned by rule 17. No Over-side combo is generated as a candidate in this driver - priced for the record, not selected.")
    else:
        F["result_and_totals"] = fam("result_and_totals", False,
            "No Result & Total Goals combos offered on this fixture.")
    # goal_bounds
    gb = get_markets(eid, "Goal Bounds")
    if gb:
        exact = ["0", "1", "2", "3", "4", "5+"]
        etis, _ = ti([gb[k] for k in exact])
        imp13 = sum(etis[:3])
        F["goal_bounds"] = fam("goal_bounds", PICKS[eid]["label"] == "Goal Bounds 1-3",
            f"Poisson: P(1-3 goals) {pct(r['gb13'])}%, P(2-4) {pct(r['gb24'])}%. Margin removal via the exact-total partition "
            f"(ranges overlap): implied 1-3 = {pct(imp13)}% (1-3 @{gb['1-3']}). "
            + ("Selected: Goal Bounds 1-3." if PICKS[eid]["label"] == "Goal Bounds 1-3" else "Not selected."))
    else:
        F["goal_bounds"] = fam("goal_bounds", False, "No Goal Bounds market offered on this fixture.")
    # to_qualify (cup ties only; priced from the 1X2 with the
    # extra-time/penalties adjustment stated — draw -> 50/50 in ET/pens)
    _tq = get_markets(eid, "To Qualify")
    if _tq and "Home" in _tq and "Away" in _tq:
        _t2, _ = ti([_tq["Home"], _tq["Away"]])
        _pq_h = md["ph"] + md["pd"] * 0.5
        _pq_a = md["pa"] + md["pd"] * 0.5
        F["to_qualify"] = fam("to_qualify", False,
            f"To Qualify offered: Home @{_tq['Home']} P {pct(_pq_h)}% imp {pct(_t2[0])}%; "
            f"Away @{_tq['Away']} P {pct(_pq_a)}% imp {pct(_t2[1])}%. "
            "Priced from the 1X2 (draw -> 50/50 in ET/pens); not generated as a candidate in this driver - evaluated, not selected.")
    else:
        F["to_qualify"] = fam("to_qualify", False, "No To Qualify market offered on this fixture.")
    # corners (5 Dec guard: Universitario has corner data but the Home
    # Over 3.5 line is not offered — price only the lines that exist)
    if md["corners"]:
        hcl, acl, tcl = md["corners"]
        ph_c = 1 - sum(pois(hcl, k) for k in range(4))
        pa_c = 1 - sum(pois(acl, k) for k in range(4))
        pt_c = 1 - sum(pois(tcl, k) for k in range(8))
        hc = get_markets(eid, "Home Team Total Corners")
        ac = get_markets(eid, "Away Team Total Corners")
        tc = get_markets(eid, "Corners - Over/Under")
        parts = [f"Last-5 rates: home {hcl}/match for, away {acl}/match; total {tcl}."]
        if "Over 3.5" in hc and "Under 3.5" in hc:
            t2, _ = ti([hc["Over 3.5"], hc["Under 3.5"]])
            parts.append(f"Home Over 3.5 @{hc['Over 3.5']} P {pct(ph_c)}% imp {pct(t2[0])}%.")
        else:
            parts.append("Home Over 3.5 not offered.")
        if "Over 3.5" in ac:
            parts.append(f"Away Over 3.5 @{ac['Over 3.5']} P {pct(pa_c)}%.")
        if "Over 7.5" in tc:
            parts.append(f"Total Over 7.5 @{tc['Over 7.5']} P {pct(pt_c)}%.")
        parts.append("Rule 13: team-total corners only where the for/against split supports it. "
                     + ("Selected: " + PICKS[eid]["label"] + "." if PICKS[eid]["label"].endswith("Corners Over 3.5") else "Not selected."))
        F["corners"] = fam("corners", PICKS[eid]["label"].endswith("Corners Over 3.5"),
            " ".join(parts))
    else:
        F["corners"] = fam("corners", False,
            "No corner data available for this fixture — team-total corners not priced.")
    # excluded_number_of_goals — Amendment A3 (5 Dec 2026): the 17th
    # family; one key for all four variants, priced from the scoreline
    # matrix as 1 - P(exactly N) ("N+" = P(goals < N)). Fail-closed
    # per variant: a variant whose market is absent is not listed.
    def _p_exact_total(n, lh_, la_):
        return sum(pois(lh_, h) * pois(la_, n - h) for h in range(n + 1))
    def _p_win_excl(key, lh_, la_):
        if key.endswith("+"):
            return sum(_p_exact_total(k, lh_, la_) for k in range(int(key[:-1])))
        return 1.0 - _p_exact_total(int(key), lh_, la_)
    def _p_win_excl_team(key, lam_):
        if key.endswith("+"):
            return sum(pois(lam_, k) for k in range(int(key[:-1])))
        return 1.0 - pois(lam_, int(key))
    exl = []
    for _mname in ("Excluded Goals", "Excluded Goals - Home", "Excluded Goals - Away", "Excluded Goals - 1st Half"):
        _m = get_markets(eid, _mname) or get_markets(eid, _mname.replace("Excluded Goals", "Excluded Number of Goals"))
        if not _m:
            continue
        for _key in sorted(k for k in _m.keys() if k.isdigit() or (k.endswith("+") and k[:-1].isdigit())):
            if "Home" in _mname:
                _p = _p_win_excl_team(_key, md["lh"])
            elif "Away" in _mname:
                _p = _p_win_excl_team(_key, md["la"])
            elif "1st Half" in _mname:
                _p = _p_win_excl(_key, md["h1f"], md["a1f"])
            else:
                _p = _p_win_excl(_key, md["lh"], md["la"])
            exl.append(f"{_mname} excl {_key} @{_m[_key]} P {pct(_p)}%")
    F["excluded_number_of_goals"] = fam("excluded_number_of_goals", False,
        ("Priced from the scoreline matrix (1 - P(exactly N)): " + "; ".join(exl) + ". Not selected.")
        if exl else "No Excluded Goals market offered on this fixture.")
    # clean_sheet — D-27: the new family; priced in the ALL loop (Yes
    # only, off the exact Poisson grid). Recorded from the priced
    # candidates; offered-but-flag-off records the flag reason.
    _CS_NAMES = ("Home Team Clean Sheet", "Away Team Clean Sheet",
                 "Home Team Win To Nil", "Away Team Win To Nil",
                 "Home Or Any Clean Sheet", "Draw Or Any Clean Sheet",
                 "Away Or Any Clean Sheet", "1st Half - Home Clean Sheet",
                 "1st Half - Away Clean Sheet", "2nd Half - Home Clean Sheet",
                 "2nd Half - Away Clean Sheet", "HT Home to Win to Nil Yes/No",
                 "HT Away to Win to Nil Yes/No",
                 "2nd Half Home to Win to Nil Y/N",
                 "2nd Half Away to Win to Nil Y/N")
    _cs_lines = [f"{_c['label']} @{_c['odds']} P {pct(_c['raw'])}%"
                 for _c in ALL[eid] if family_of_label(_c["label"]) == "clean_sheet"]
    _cs_offered = any(get_markets(eid, _nm) for _nm in _CS_NAMES)
    if _cs_lines:
        F["clean_sheet"] = fam("clean_sheet", False,
            ("Priced off the exact Poisson grid (Yes only): " + "; ".join(_cs_lines) + ". "
             + ("Selected." if _pick_family == "clean_sheet" else "Not selected.")))
    elif _cs_offered and not gs.d27_new_markets_enabled():
        F["clean_sheet"] = fam("clean_sheet", False,
            "Clean Sheet offered but not priced: D-27 rollout flag off (GOAT_D27_NEW_MARKETS unset). Not selected.")
    elif _cs_offered:
        F["clean_sheet"] = fam("clean_sheet", False,
            "Clean Sheet offered but no priceable line in the kept inventory. Not selected.")
    else:
        F["clean_sheet"] = fam("clean_sheet", False,
            "No Clean Sheet market offered on this fixture.")
    # cards_shots_fouls_offsides: CUT 5 Dec 2026 (§6 step 3, D-b/B2) —
    # but RECORDED evaluated-not-selected (F-226 / F-228 ruling). This
    # driver loads no enrichment, so it cannot carry the batch 1-3
    # last-5 rates text; the record is offered / not-offered only.
    _cut_offered = any(
        any(t in (m.get("name") or "")
            for t in ("Booking", "Fouls", "Shots", "Offsides", "Cards"))
        for m in ev.get("odds", {}).get("markets", []))
    F["cards_shots_fouls_offsides"] = fam("cards_shots_fouls_offsides", False,
        ("Cards/shots/fouls/offsides markets offered but not priced in this driver "
         "(no last-5 rates in its inputs); evaluated, not selected.")
        if _cut_offered else
        "No cards/shots/fouls/offsides market offered on this fixture; evaluated, not selected.")
    # NE13 (fix 9): record a numeric combined_score on every family and
    # return the canonical DICT shape the merge requires (the old list
    # shape is what convert_families.py used to convert; the merge's
    # fix-9 check rejects a list outright). The selected family is the
    # pick's family (derived from its label — the old per-family
    # startswith checks missed pick shapes such as Win Either Half,
    # Both Halves Under 1.5 - No and Total Corners Over 7.5, which left
    # no family selected); it records the pick's own score (== the
    # verdict's combined_score). Every other family records its best
    # ELIGIBLE line's score: the max combined over its in-set
    # (rule-19 low-variance set) candidates in ALL[eid] — the same
    # score() this driver already computed, calibrated edge, v4. This
    # driver never creates Under-direction candidates, so in-set is the
    # whole eligibility core here; a family with no eligible candidate
    # records 0.0 (numeric, never top). No score is recomputed here.
    pick_family = _pick_family
    for key, entry in F.items():
        entry["selected"] = (key == pick_family)
        if key == pick_family:
            entry["combined_score"] = round(PICKS[eid]["score"]["total"], 2)
        else:
            cs = [c["score"]["total"] for c in ALL[eid]
                  if family_of_label(c["label"]) == key and c["in_set"]]
            entry["combined_score"] = round(max(cs), 2) if cs else 0.0
    return {k: F[k] for k in ("1x2", "double_chance", "draw_no_bet", "asian_handicap", "handicap_3way",
                           "totals", "team_totals", "btts", "both_halves", "halves",
                           "result_and_totals", "goal_bounds", "to_qualify", "corners",
                           "second_half_goals", "excluded_number_of_goals", "asian_totals",
                           "anytime_goalscorer", "shots_on_target", "draw_or_btts",
                           "clean_sheet", "cards_shots_fouls_offsides")}

ORDER = (["sr:match:76990444", "sr:match:77233898", "sr:match:76244862",
         "sr:match:75449126", "sr:match:76990446", "sr:match:77253748"]
         if _DEC02_FALLBACK else _ORDER_DOC)

def live_market_id(eid, market_name, outcome):
    """market id of the live entry carrying this name + outcome (first match)."""
    for m in EV_BY_ID[eid].get("odds", {}).get("markets", []):
        if m.get("name") == market_name and outcome in m.get("outcomes", {}):
            return m.get("id")
    return None

verdicts = []
for eid in ORDER:
    if eid not in PICKS:
        continue  # no-candidate fixture -> NO_BET via early_no_bets.json
    b = PICKS[eid]
    s = b["score"]
    meta = PICK_META.get(eid)
    if meta is None:
        raise SystemExit(f"FATAL: no rationale for {eid} {META[eid]['home']} v {META[eid]['away']}")
    md = MODEL[eid]
    ev = EV_BY_ID[eid]
    # raw_prob: the pre-calibration model probability of the selection, in percent —
    # the same value score_cand() used for the LowVar band and the band-discounted
    # confidence (for EV-method picks this is the push-adjusted probability, e.g. DNB
    # Home = P(win)/(1-P(draw))). R19 requires it recorded on every verdict.
    raw_for_conf = b.get("not_lose") if b.get("ev") else None
    raw_pct = (raw_for_conf if raw_for_conf is not None else b["raw"]) * 100
    # F8: the verdict's book identity comes from the PICK's label
    # (label_to_book), not from PICK_META — decide_pick can move the
    # pick to a different market than the one PICK_META was written
    # for, and the verdict must describe the pick actually made.
    # edge_basis follows the pick: EV-method picks (DNB/DC/AH push
    # lines) are "EV", everything else "implied". PICK_META supplies
    # the rationale prose only (see the PICK_META comment above).
    book_market, book_spec, book_outcome = label_to_book(b["label"])
    book = {"market": book_market, "specifier": book_spec, "outcome": book_outcome}
    decision = DECISIONS[eid]
    below_floor = fallback_below_floor_of(decision, s["value_edge"])
    old_pick = "%s %s" % (meta["market"], meta["outcome"])
    new_pick = "%s %s" % (book_market, book_outcome)
    v = {
        "eventId": eid,
        "home": META[eid]["home"],
        "away": META[eid]["away"],
        "league": META[eid]["league"],
        "kickoff_wat": ev["kickoff_wat"],
        "verdict": "SELECTION",
        "market": book_market,
        "market_id": live_market_id(eid, book_market, book_outcome),
        "specifier": book_spec,
        "outcome": book_outcome,
        "odds": b["odds"],
        "confidence": int(round(s["conf"])),
        # D-75 (F-283): the probability the confidence was computed
        # from — see score_cand.
        "conf_basis": s.get("conf_basis"),
        "implied_prob": round(b["imp"] * 100, 1),
        "raw_prob": round(raw_pct, 1),
        "value_edge": s["value_edge"],
        "raw_edge": round(b["edge"], 1),
        "edge_basis": "EV" if b.get("ev") else "implied",
        "rationale": meta["rationale"],
        "bookAs": {"market_name": book_market, "specifier": book_spec,
                   "selection_desc": book_outcome,
                   "market_id": live_market_id(eid, book_market, book_outcome)},
        "flag_for_oddsportal": True,
        "evaluated_families": build_families(eid),
        "score_breakdown": s["breakdown"],
        "combined_score": s["total"],
        "p_win": p_win_for_pick(b, book, md),
        "p_draw": md["pd"],
        "pivoted": False,
        "fallback_below_floor": below_floor,
        "fallback_below_floor_reason": (
            "rule-21 fallback pick calibrated edge %+.1f below the -5 floor; "
            "pick kept per rule 21, never a NO_BET" % s["value_edge"]
            ) if below_floor else None,
        "decision_reason": decision["reason"],
        "pick_changed_from": old_pick if old_pick != new_pick else None,
        "thin_data": META[eid]["thin"],
        "previews_found": META[eid]["previews"],
    }
    if b["label"].startswith("Win Either Half"):
        v["p_win_h1"] = round(results[eid]["p_win_h1"], 3)
        v["p_win_h2"] = round(results[eid]["p_win_h2"], 3)
        v["p_win_match"] = p_win_for_pick(b, book, md)
    if b.get("bh_rate") is not None:
        # D-18: the measured rate rides on the verdict so the board can
        # print it with its sample size (build_report.py).
        v["both_halves_rate"] = b["bh_rate"]
        v["both_halves_n_home"] = b["bh_n_home"]
        v["both_halves_n_away"] = b["bh_n_away"]
        v["both_halves_source"] = b["bh_source"]
    verdicts.append(v)

# D-67 (Phase 2 story-first, GOAT_PHASE2_STORY_FIRST, default OFF):
# every early-pass verdict must carry its event record AND its story
# record. WHY (8 Dec 2026, verified on the run data): the 3 Bolivian
# Division Profesional verdicts shipped with neither — the verdict
# flattened a few event fields but never attached the event record,
# and the story step runs over the main events only, so fixtures the
# fresh morning sweep drops (already kicked off at 00:00) never get
# a story record either. Downstream joins by eventId against
# events.json / story_verdicts.json then find nothing, and the cards
# render without story text. MECHANISM (attach at build time +
# completeness check before shipping): the event record is attached
# here, at build time, when it is in hand; the story record is
# attached when early_story/story_verdicts.json carries one, and a
# verdict with no story record is flagged on the verdict itself
# (story_record_missing) AND recorded in early_story_gaps.json, so
# it ships flagged, never pretending to be complete. This driver
# cannot conjure a story record the story step never persisted (on
# 8 Dec no early_story/story_verdicts.json existed at all — only
# the summary log) — the gap file is the backfill list for the
# story step. Flag OFF: none of this runs; today's verdict shape
# is byte-identical. This does NOT wire the story selector into
# the 22:00 pass (the F8 known gap above stands).
if os.environ.get("GOAT_PHASE2_STORY_FIRST", "").strip().lower() in ("1", "true", "yes"):
    _story_by_id, _story_load_note = load_early_story_verdicts(BASE)
    _story_gaps = attach_early_verdict_records(verdicts, EV_BY_ID, _story_by_id)
    if _story_gaps or _story_load_note is not None:
        json.dump({"date": "2026-12-06", "run": "early_pass",
                   "story_file": "early_story/story_verdicts.json",
                   "story_file_note": _story_load_note,
                   "eventIds": _story_gaps},
                  open(os.path.join(BASE, "early_story_gaps.json"), "w"),
                  indent=1)
        print("D-67 STORY GAP: %d early verdict(s) ship WITHOUT a story "
              "record: %s" % (len(_story_gaps), ", ".join(_story_gaps)))
        if _story_load_note is not None:
            print("D-67 STORY GAP: early story file %s"
                  % (_story_load_note,))
    else:
        print("D-67: all %d early verdicts carry event + story records"
              % len(verdicts))

out = {"batch": "early", "verdicts": verdicts}
with open(os.path.join(BASE, "early_analysis.json"), "w") as f:
    json.dump(out, f, indent=1)
print("\nWROTE", os.path.join(BASE, "early_analysis.json"))

# ------------------------------------------------------------ self-validation
errs = []
for v in verdicts:
    eid = v["eventId"]
    ev = EV_BY_ID[eid]
    # bookAs binds against live inventory (rule 24): NAME field, specifier, outcome, odds
    mk = get_markets(eid, v["bookAs"]["market_name"])
    if v["bookAs"]["selection_desc"] not in mk:
        errs.append(f"{eid}: bookAs outcome {v['bookAs']['selection_desc']!r} not in live market {v['bookAs']['market_name']!r}")
    elif mk[v["bookAs"]["selection_desc"]] != v["odds"]:
        errs.append(f"{eid}: odds mismatch live {mk[v['bookAs']['selection_desc']]} vs verdict {v['odds']}")
    if v.get("specifier") is None:
        errs.append(f"{eid}: specifier is null")
    if v["bookAs"].get("specifier") is None:
        errs.append(f"{eid}: bookAs specifier is null")
    # 22 canonical family keys (NE13: evaluated_families is a dict now,
    # not the old list of {family, selected, reason} entries).
    keys = list(v["evaluated_families"])
    want = ["1x2", "double_chance", "draw_no_bet", "asian_handicap", "handicap_3way", "totals",
            "team_totals", "btts", "both_halves", "halves", "result_and_totals",
            "goal_bounds", "to_qualify", "corners", "second_half_goals",
            "excluded_number_of_goals", "asian_totals",
            "anytime_goalscorer", "shots_on_target", "draw_or_btts",
            "clean_sheet", "cards_shots_fouls_offsides"]
    if keys != want:
        errs.append(f"{eid}: family keys mismatch: {keys}")
    # no Under-direction selection (rule 17)
    if any(w in v["market"] + " " + v["outcome"] for w in ("Under ", "BTTS No", "No Draw")) and "Under 1.5 - No" not in v["outcome"]:
        if "Under" in v["outcome"] and "No" not in v["outcome"]:
            errs.append(f"{eid}: possible Under-direction selection {v['market']} {v['outcome']}")
    # DNB/DC verdicts carry p_win/p_draw (rule 25)
    if v["market"] in ("Draw No Bet", "Double Chance") and ("p_win" not in v or "p_draw" not in v):
        errs.append(f"{eid}: DNB/DC verdict missing p_win/p_draw")
    # F8: the selection rule is decide_pick's — raw_prob >= 50%
    # (the eligible pool) with the Phase 7 flag OFF; floor-free with
    # it ON (a sub-50% pick is legal then — the Phase 3 edge gate,
    # not the floor, is the bar). The old 65% bar and 1.55 odds
    # ceiling are gone: no odds ceiling under decide_pick, matching
    # batches 4/5/6.
    # A rule-21 fallback pick may sit below 50% by construction.
    b = PICKS[eid]
    raw = b.get("not_lose", b["raw"]) * 100 if b["ev"] else b["raw"] * 100
    if (not gs.phase7_objective()
            and not DECISIONS[eid].get("fallback_used") and raw < 50):
        errs.append(f"{eid}: selection raw {raw:.1f}% < 50% (decide_pick floor)")
    # R19: raw_prob must be recorded on the verdict and match the computed raw
    if v.get("raw_prob") is None:
        errs.append(f"{eid}: raw_prob not recorded on verdict")
    elif abs(v["raw_prob"] - raw) > 0.05:
        errs.append(f"{eid}: verdict raw_prob {v['raw_prob']} != computed raw {raw:.1f}%")
print("VALIDATION:", "OK - 0 errors" if not errs else f"{len(errs)} ERRORS")
for e in errs:
    print("  !!", e)
for v in verdicts:
    print(f"{v['home']} v {v['away']}: {v['market']} {v['outcome']} @{v['odds']} conf {v['confidence']} "
          f"imp {v['implied_prob']} ve {v['value_edge']} score {v['score_breakdown']['total']} thin={v['thin_data']}")

