"""Build the G.O.A.T. EARLY PASS analysis for 6 Dec 2026 (24 fixtures, 00:00-06:00 WAT).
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

# NE13: GOAT_RUN_DIR repoints the run folder (scratch re-runs / future
# runs); default is the 2 Dec run this driver was built for.
BASE = os.environ.get("GOAT_RUN_DIR", "/home/hatch/workspace/daily-runs/2026-12-06")
EVENTS = json.load(open(os.path.join(BASE, "early_events.json")))
# events.json is {"events": [...]} or a list
if isinstance(EVENTS, dict):
    EVENTS = EVENTS.get("events") or EVENTS.get("fixtures") or []
EV_BY_ID = {e["eventId"]: e for e in EVENTS}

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
_MODEL_DOC = json.load(open(os.path.join(BASE, "model_2026-12-06.json")))
MODEL = _MODEL_DOC["model"]
_META_DOC = _MODEL_DOC["meta"]
_ORDER_DOC = _MODEL_DOC["order"]
_NOTES_DOC = _MODEL_DOC.get("notes", {})
# RAW S4 bodies (specifiers live here; the flat early_events.json drops them).
_RAW_BY_ID = {}
for _f in os.listdir(os.path.join(BASE, "raw")):
    if _f.startswith("early_odds_") and _f.endswith(".json"):
        try:
            _d = json.load(open(os.path.join(BASE, "raw", _f)))
            _eid = ((_d.get("data") or {}).get("eventId"))
            if _eid:
                _RAW_BY_ID[_eid] = _d.get("data") or {}
        except ValueError:
            pass

H1_LAM = {}
H2_LAM = {}

META = _META_DOC

results = {}
for eid, md in MODEL.items():
    lam = md["lh"] + md["la"]
    ph0, pd0, pa0 = p_1x2(md["lh"], md["la"])
    mdg = margin_dist(md["lh"], md["la"])
    l1 = H1_LAM.get(eid, md["h1f"] + md["a1f"])
    l2 = H2_LAM.get(eid, md["h2f"] + md["a2f"])
    h = dict(
        lam=lam, poisson_1x2=(ph0, pd0, pa0), margin=mdg,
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
    # BTTS Yes
    btts = get_markets(eid, "GG/NG")
    if "Yes" in btts:
        cands.append(cand(eid, "BTTS Yes", r["p_btts"], [btts["Yes"], btts["No"]], 0, news=70))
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
    # Both Halves Under 1.5 - No (direct half-level rate); live name "Both Halves Under X.5"
    bh = get_markets(eid, "Both Halves Under X.5")
    if bh and md["bhu_no_direct"] is not None:
        cands.append(cand(eid, "Both Halves Under 1.5 - No", md["bhu_no_direct"],
                          [bh["No"], bh["Yes"]], 0, news=70))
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
    if ah:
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



# score all eligible candidates (NE31 rule 19: story-driven, no odds bounds,
# no raw-probability bar — eligible = in the low-variance family set only)
print("=" * 100)
PICKS = {}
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
        elig = c["in_set"]  # NE31: no 65% bar, no 1.55 odds cap
        c["eligible"] = elig
        scored.append(c)
        print(f"  {'ELIG' if elig else '    '} {c['label']:42s} raw={c['raw']*100:5.1f}% odds={c['odds']:<5} "
              f"imp={c['imp']*100:5.1f}% edge={c['edge']:+6.1f} conf={s['conf']:5.1f} ve={s['value_edge']:+6.1f} "
              f"score={s['total']:6.2f} {s['breakdown']}")
    elig = [c for c in scored if c["eligible"]]
    if not elig:
        print(f"  !! NO ELIGIBLE CANDIDATE for {eid} — recorded as NO_BET")
        NO_CANDIDATES.append(eid)
        continue
    best = max(elig, key=lambda c: c["score"]["total"])
    PICKS[eid] = best
    print(f"  >>> PICK: {best['label']} @ {best['odds']}  score {best['score']['total']}")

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
    if s.startswith(("Home Team Total ", "Away Team Total ")):
        return "team_totals"
    if s.startswith(("1H ", "2H ")):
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
    / market from PICK_META. The verdict's p_win is ALWAYS the SELECTED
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
    """16 canonical keys, every family priced or explicitly not offered."""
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
        if _k in ah:
            _val = _pw + 0.5 * _pp
            ah_lines.append(f"{_k} @{ah[_k]} value {pct(_val)}% (push line, EV method)")
    F["asian_handicap"] = fam("asian_handicap", False,
        "Priced from the goals distribution: " + "; ".join(ah_lines) + ". "
        "Favourite-side +1.5/+0.5 lines are NOT in the rule-19 low-variance set (underdog side only, plus rule-18 "
        "dominant-team lines); no pivot applies here, so they are evaluated, not selected.")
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
    # asian_totals (whole-number lines, push as refund, value = P(win) + 1/2 P(push))
    aw = []
    for line in (1, 2, 3, 4):
        k = f"Over {line}"
        if k in tot:
            pw, pp = p_over(r["lam"], float(line))
            val = pw + 0.5 * pp
            aw.append(f"Over {line} @{tot[k]} value {pct(val)}%")
    F["asian_totals"] = fam("asian_totals", False,
        ("Whole-number lines: " + "; ".join(aw) + ". No whole-line pick outscores the selection.")
        if aw else "No whole-number totals lines offered on this fixture.")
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
    if not (bhu and "No" in bhu and "Yes" in bhu):
        F["both_halves"] = fam("both_halves", False,
            "No Both Halves Under X.5 market offered on this fixture.")
        bh_done = True
    else:
        bh_done = False
    if not bh_done:
        bh_yes = r["p1h_o15"] * r["p2h_o15"]
        bhu_no = md["bhu_no_direct"] if md["bhu_no_direct"] is not None else 1 - (1 - r["p1h_o15"]) * (1 - r["p2h_o15"])
        t2, _ = ti([bhu["No"], bhu["Yes"]])
    # NE13: the ban sentence is dropped when both_halves IS the pick's
    # family (a selected family carrying "banned by rule 17" has no
    # eligible score under the merge's fix-9 check).
    if not bh_done:
        F["both_halves"] = fam("both_halves", False,
            f"Under 1.5 - No @{bhu['No']} direct half-level rate {pct(bhu_no)}% imp {pct(t2[0])}% (rule 4: Both Halves from half-level data, not the Poisson total). "
            f"Over 1.5 - Yes @{bho['Yes']} P {pct(bh_yes)}% - Over-direction on halves is not in the rule-19 set. "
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
    if h2:
        for line in (0.5, 1.5):
            k = f"Over {line}"
            if k in h2:
                p = r["p2h_o05"] if line == 0.5 else r["p2h_o15"]
                if line == 0.5 and md["p2_o05"] is not None:
                    p = md["p2_o05"]
                t2, _ = ti([h2[k], h2[f"Under {line}"]])
                hl.append(f"2H {k} @{h2[k]} P {pct(p)}% imp {pct(t2[0])}%")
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
    F["halves"] = fam("halves", PICKS[eid]["label"] in ("1H Over 0.5", "2H Over 0.5"),
        "Halves totals: " + "; ".join(hl) + ". " + ("Win Either Half: " + "; ".join(weh) + ". " if weh else "No Win Either Half market offered. ")
        + xcheck
        + ("Selected: " + PICKS[eid]["label"] + "." if PICKS[eid]["label"] in ("1H Over 0.5", "2H Over 0.5") else "Not selected."))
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
    # cards_shots_fouls_offsides (5 Dec: Universitario offers Match Cards +
    # player props; they are not priced — no card model — so say that, not
    # "no markets offered")
    _has_cards = any("Card" in (m.get("name") or "")
                     for m in EV_BY_ID[eid].get("odds", {}).get("markets", []))
    F["cards_shots_fouls_offsides"] = fam("cards_shots_fouls_offsides", False,
        "Cards / player-prop markets offered but not priced (no card model); evaluated, not selected."
        if _has_cards else
        "No shots/fouls/offsides/cards markets offered on this fixture.")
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
                           "totals", "asian_totals", "team_totals", "btts", "both_halves", "halves",
                           "result_and_totals", "goal_bounds", "to_qualify", "corners",
                           "cards_shots_fouls_offsides")}

ORDER = _ORDER_DOC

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
    _live = pick_meta_from_label(eid, b["label"])
    for _k in ("market", "specifier", "outcome"):
        if meta.get(_k) != _live[_k]:
            raise SystemExit(f"FATAL: rationale {_k} {meta.get(_k)!r} != live {_live[_k]!r} for {eid}")
    md = MODEL[eid]
    ev = EV_BY_ID[eid]
    # raw_prob: the pre-calibration model probability of the selection, in percent —
    # the same value score_cand() used for the LowVar band and the band-discounted
    # confidence (for EV-method picks this is the push-adjusted probability, e.g. DNB
    # Home = P(win)/(1-P(draw))). R19 requires it recorded on every verdict.
    raw_for_conf = b.get("not_lose") if b.get("ev") else None
    raw_pct = (raw_for_conf if raw_for_conf is not None else b["raw"]) * 100
    v = {
        "eventId": eid,
        "home": META[eid]["home"],
        "away": META[eid]["away"],
        "league": META[eid]["league"],
        "kickoff_wat": ev["kickoff_wat"],
        "verdict": "SELECTION",
        "market": meta["market"],
        "market_id": live_market_id(eid, meta["market"], meta["outcome"]),
        "specifier": meta["specifier"],
        "outcome": meta["outcome"],
        "odds": b["odds"],
        "confidence": int(round(s["conf"])),
        "implied_prob": round(b["imp"] * 100, 1),
        "raw_prob": round(raw_pct, 1),
        "value_edge": s["value_edge"],
        "raw_edge": round(b["edge"], 1),
        "edge_basis": meta["edge_basis"],
        "rationale": meta["rationale"],
        "bookAs": {"market_name": meta["market"], "specifier": meta["specifier"],
                   "selection_desc": meta["outcome"],
                   "market_id": live_market_id(eid, meta["market"], meta["outcome"])},
        "flag_for_oddsportal": True,
        "evaluated_families": build_families(eid),
        "score_breakdown": s["breakdown"],
        "combined_score": s["total"],
        "p_win": p_win_for_pick(b, meta, md),
        "p_draw": md["pd"],
        "pivoted": False,
        "thin_data": META[eid]["thin"],
        "previews_found": META[eid]["previews"],
    }
    if b["label"].startswith("Win Either Half"):
        v["p_win_h1"] = round(results[eid]["p_win_h1"], 3)
        v["p_win_h2"] = round(results[eid]["p_win_h2"], 3)
        v["p_win_match"] = p_win_for_pick(b, meta, md)
    verdicts.append(v)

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
    # 16 canonical family keys (NE13: evaluated_families is a dict now,
    # not the old list of {family, selected, reason} entries).
    keys = list(v["evaluated_families"])
    want = ["1x2", "double_chance", "draw_no_bet", "asian_handicap", "handicap_3way", "totals",
            "asian_totals", "team_totals", "btts", "both_halves", "halves", "result_and_totals",
            "goal_bounds", "to_qualify", "corners", "cards_shots_fouls_offsides"]
    if keys != want:
        errs.append(f"{eid}: family keys mismatch: {keys}")
    # no Under-direction selection (rule 17)
    if any(w in v["market"] + " " + v["outcome"] for w in ("Under ", "BTTS No", "No Draw")) and "Under 1.5 - No" not in v["outcome"]:
        if "Under" in v["outcome"] and "No" not in v["outcome"]:
            errs.append(f"{eid}: possible Under-direction selection {v['market']} {v['outcome']}")
    # DNB/DC verdicts carry p_win/p_draw (rule 25)
    if v["market"] in ("Draw No Bet", "Double Chance") and ("p_win" not in v or "p_draw" not in v):
        errs.append(f"{eid}: DNB/DC verdict missing p_win/p_draw")
    # NE31 rule 19: no 65% bar, no 1.55 odds cap — nothing to check here.
    b = PICKS[eid]
    raw = b.get("not_lose", b["raw"]) * 100 if b["ev"] else b["raw"] * 100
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

