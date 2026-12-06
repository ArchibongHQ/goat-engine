#!/usr/bin/env python3
"""Build the 6 Dec 2026 early-pass analysis driver from the 5 Dec driver.

Applies the 6 Dec surgery to a copy of 2026-12-05/build_early_analysis.py:
 1. MODEL/META/ORDER load from model_2026-12-06.json (computed, not hand-written).
 2. PICK_META loads from rationales_2026-12-06.json (written after pass 1).
 3. NE31 eligibility: eligible = in_set only (no raw>=65%, no odds<=1.55).
 4. AH in_set from underdog/dominant (not hardcoded); adds AH Away -1.5
    and AH -1.0 push lines (dominant-team rule-18 lines).
 5. DNB/DC outcome-key guards.
 6. Self-validation: old rule-19 raw/odds checks removed.
 7. --candidates-only mode (EARLY_CANDIDATES_ONLY=1): dump picks +
    candidate table + live-derived pick_meta, then exit before verdicts.
 8. pick_meta_from_label(): (market, specifier, outcome) from the RAW S4
    files, so bookAs specifiers are live-derived, never constructed.
Run: python3 patch_driver.py   (writes build_early_analysis.py in 2026-12-06)
"""
import os, sys

SRC = "/home/hatch/workspace/daily-runs/2026-12-05/build_early_analysis.py"
DST = "/home/hatch/workspace/daily-runs/2026-12-06/build_early_analysis.py"


def rep(s, old, new, name):
    if old not in s:
        print(f"FATAL: pattern not found: {name}")
        sys.exit(1)
    return s.replace(old, new, 1)


s = open(SRC).read()

# --- 1. header / base date ---
s = rep(s,
        'Build the G.O.A.T. EARLY PASS analysis for 2 Dec 2026 (6 fixtures, 00:00-06:00 WAT).',
        'Build the G.O.A.T. EARLY PASS analysis for 6 Dec 2026 (24 fixtures, 00:00-06:00 WAT).',
        "docstring date")
s = rep(s, 'Writes /home/hatch/workspace/daily-runs/2026-12-02/early_analysis.json',
        'Writes /home/hatch/workspace/daily-runs/2026-12-06/early_analysis.json',
        "docstring path")
s = rep(s, 'BASE = os.environ.get("GOAT_RUN_DIR", "/home/hatch/workspace/daily-runs/2026-12-02")',
        'BASE = os.environ.get("GOAT_RUN_DIR", "/home/hatch/workspace/daily-runs/2026-12-06")',
        "BASE default")

# --- 2. MODEL / META / ORDER load from the computed model file ---
# MODEL dict spans from 'MODEL = {' to just before 'H1_LAM = {}'.
i0 = s.index("MODEL = {")
i1 = s.index("H1_LAM = {}")
loader = '''_MODEL_DOC = json.load(open(os.path.join(BASE, "model_2026-12-06.json")))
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

'''
s = s[:i0] + loader + s[i1:]
# META dict spans from 'META = {' to just before 'results = {}'.
i0 = s.index("META = {")
i1 = s.index("results = {}")
s = s[:i0] + 'META = _META_DOC\n\n' + s[i1:]
# ORDER list spans from 'ORDER = [' to just before 'def live_market_id'.
i0 = s.index("ORDER = [")
i1 = s.index("def live_market_id")
s = s[:i0] + 'ORDER = _ORDER_DOC\n\n' + s[i1:]

# --- 3. PICK_META loads from rationales JSON ---
i0 = s.index("PICK_META = {")
i1 = s.index("def family_of_label")
pick_loader = '''# PICK_META comes from rationales_2026-12-06.json (written after pass 1).
# In candidates-only mode the file does not exist yet and is not needed.
_RAT_PATH = os.path.join(BASE, "rationales_2026-12-06.json")
PICK_META = json.load(open(_RAT_PATH)) if os.path.exists(_RAT_PATH) else {}

'''
s = s[:i0] + pick_loader + s[i1:]

# --- 4. NE31 eligibility: in_set only ---
s = rep(s,
        "# score all eligible candidates (rule 19: raw>=65% AND odds<=~1.55 AND in low-var set)",
        "# score all eligible candidates (NE31 rule 19: story-driven, no odds bounds,\n# no raw-probability bar — eligible = in the low-variance family set only)",
        "elig comment")
s = rep(s,
        """        elig = (c["raw"] * 100 >= 65 if not c["ev"] else (c.get("not_lose", 0) * 100 >= 65)) \\
            and c["odds"] <= 1.55 and c["in_set"]""",
        """        elig = c["in_set"]  # NE31: no 65% bar, no 1.55 odds cap""",
        "elig line")
# no-candidate guard (defensive: every priced fixture has a complete 1X2,
# so this should never fire; a fixture with no eligible candidate is a NO_BET).
s = rep(s,
        """    elig = [c for c in scored if c["eligible"]]
    best = max(elig, key=lambda c: c["score"]["total"])""",
        """    elig = [c for c in scored if c["eligible"]]
    if not elig:
        print(f"  !! NO ELIGIBLE CANDIDATE for {eid} — recorded as NO_BET")
        NO_CANDIDATES.append(eid)
        continue
    best = max(elig, key=lambda c: c["score"]["total"])""",
        "no-candidate guard")
s = rep(s,
        "print(\"=\" * 100)\nPICKS = {}",
        "print(\"=\" * 100)\nPICKS = {}\nNO_CANDIDATES = []",
        "NO_CANDIDATES init")

# --- 5. AH in_set from underdog/dominant + extra lines ---
s = rep(s,
        """    ah = get_markets(eid, "Handicap")
    if ah:
        for lbl, p, key, in_set in (
            ("AH Home +1.5", 1 - r["p_marg_ge2_a"], "Home (+1.5)", False),
            ("AH Away +1.5", 1 - r["p_marg_ge2_h"], "Away (+1.5)", True),
            ("AH Home -0.5", md["ph"], "Home (-0.5)", False),
            ("AH Away -0.5", md["pa"], "Away (-0.5)", False),
            ("AH Home -1.5", r["p_marg_ge2_h"], "Home (-1.5)", False),
            ("AH Away +0.5", md["pd"] + md["pa"], "Away (+0.5)", False),
            ("AH Home +0.5", md["ph"] + md["pd"], "Home (+0.5)", False),
        ):""",
        """    ah = get_markets(eid, "Handicap")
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
            in_set = _ah_in(side, line)""",
        "AH tuple")
# the loop body after the tuple uses c["in_set"] = in_set — check the
# original line and keep it (it already does c["in_set"] = in_set).
s = rep(s,
        """    # AH +1.0 push lines (underdog side is in the rule-19 set; EV method, rule 25)
    if ah:
        for lbl, pwin, ppush, key, in_set in (
            ("AH Away +1.0", md["pd"] + md["pa"], r["margin"].get(1, 0.0), "Away (+1.0)", True),
            ("AH Home +1.0", md["ph"] + md["pd"], r["margin"].get(-1, 0.0), "Home (+1.0)", False),
        ):""",
        """    # AH +1.0 push lines (underdog side is in the rule-19 set; EV method, rule 25)
    # plus AH -1.0 push lines (dominant-team rule-18 lines).
    if ah:
        for lbl, pwin, ppush, key, side, line in (
            ("AH Away +1.0", md["pd"] + md["pa"], r["margin"].get(1, 0.0), "Away (+1.0)", "Away", "+1.0"),
            ("AH Home +1.0", md["ph"] + md["pd"], r["margin"].get(-1, 0.0), "Home (+1.0)", "Home", "+1.0"),
            ("AH Home -1.0", r["p_marg_ge2_h"], r["margin"].get(1, 0.0), "Home (-1.0)", "Home", "-1.0"),
            ("AH Away -1.0", r["p_marg_ge2_a"], r["margin"].get(-1, 0.0), "Away (-1.0)", "Away", "-1.0"),
        ):
            in_set = _ah_in(side, line)""",
        "AH push lines")
# the push-line body uses `in_set=in_set` in the dict — verify it exists.
if 'in_set=in_set,\n                         conf_extra=0, news=100, not_lose=value,' not in s:
    print("FATAL: push-line dict shape changed")
    sys.exit(1)

# --- 6. DNB / DC outcome-key guards ---
s = rep(s, """    dnb = get_markets(eid, "Draw No Bet")
    if dnb:""",
        """    dnb = get_markets(eid, "Draw No Bet")
    if dnb and "Home" in dnb and "Away" in dnb:""",
        "DNB guard")
s = rep(s, """    dc = get_markets(eid, "Double Chance")
    if dc:""",
        """    dc = get_markets(eid, "Double Chance")
    if dc and all(k in dc for k in ("Home or Draw", "Home or Away", "Draw or Away")):""",
        "DC guard")

# --- 7. candidates-only mode + pick_meta derivation ---
s = rep(s,
        """for eid, b in PICKS.items():
    print(eid, "->", b["label"], "@", b["odds"], "score", b["score"]["total"])""",
        """for eid, b in PICKS.items():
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
    sys.exit(0)""",
        "candidates-only block")

# --- 8. pick_meta_from_label (live-derived bookAs) ---
s = rep(s,
        "def family_of_label(label):",
        '''_LABEL_MAP = {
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


def family_of_label(label):''',
        "pick_meta function")

# --- 9. verdict loop: verify rationales against live-derived meta ---
s = rep(s,
        """verdicts = []
for eid in ORDER:
    b = PICKS[eid]
    s = b["score"]
    meta = PICK_META[eid]""",
        """verdicts = []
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
            raise SystemExit(f"FATAL: rationale {_k} {meta.get(_k)!r} != live {_live[_k]!r} for {eid}")""",
        "verdict-loop rationale check")

# --- 10. self-validation: remove the old rule-19 raw/odds checks ---
s = rep(s,
        """    # rule 19: non-pivot selection raw>=65% and odds<=1.55
    b = PICKS[eid]
    raw = b.get("not_lose", b["raw"]) * 100 if b["ev"] else b["raw"] * 100
    if raw < 65:
        errs.append(f"{eid}: selection raw {raw:.1f}% < 65% (non-pivot)")
    if b["odds"] > 1.55:
        errs.append(f"{eid}: selection odds {b['odds']} > 1.55")
""",
        """    # NE31 rule 19: no 65% bar, no 1.55 odds cap — nothing to check here.
    b = PICKS[eid]
    raw = b.get("not_lose", b["raw"]) * 100 if b["ev"] else b["raw"] * 100
""",
        "self-validation old rule-19")

# --- 11. result_and_totals wording (no 65% reference) ---
s = rep(s,
        """            + "All combos are joint probabilities below 65% raw - not in the eligible range. Under-side combos banned by rule 17. Not selected.")""",
        """            + "Under-side combos banned by rule 17. No Over-side combo is generated as a candidate in this driver - priced for the record, not selected.")""",
        "result_and_totals wording")

# --- 12. score_cand comment about the raw edge gate ---
s = rep(s,
        """    # v4 (NE1): value_edge is the CALIBRATED edge — one definition
    # (adjudication defect 3). Non-EV: confidence - margin-removed
    # implied. EV (refund markets): the EV edge recomputed with the
    # band-discounted win probability (rule 25: never the not-lose
    # edge). The discount is the total actually applied to the
    # confidence (band gap + conf_extra, e.g. corners -4), applied
    # once to the win probability. The raw edge still gates (raw >= +3).""",
        """    # v4 (NE1): value_edge is the CALIBRATED edge — one definition
    # (adjudication defect 3). Non-EV: confidence - margin-removed
    # implied. EV (refund markets): the EV edge recomputed with the
    # band-discounted win probability (rule 25: never the not-lose
    # edge). The discount is the total actually applied to the
    # confidence (band gap + conf_extra, e.g. corners -4), applied
    # once to the win probability. Rule 21: the raw edge (+3) is a
    # RANKING input, never a filter — no gate is applied here.""",
        "score_cand comment")

# --- 13. to_qualify: price it when offered (New England) ---
s = rep(s,
        """    # to_qualify
    F["to_qualify"] = fam("to_qualify", False, "No To Qualify market offered on this fixture.")""",
        """    # to_qualify (cup ties only; priced from the 1X2 with the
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
        F["to_qualify"] = fam("to_qualify", False, "No To Qualify market offered on this fixture.")""",
        "to_qualify pricing")

# --- 14. build_families AH lines: add Away -1.5 and the -1.0/+1.0 lines ---
s = rep(s,
        """    for key, p in (("Home (+1.5)", 1 - r["p_marg_ge2_a"]), ("Away (+1.5)", 1 - r["p_marg_ge2_h"]),
                   ("Home (-0.5)", md["ph"]), ("Away (-0.5)", md["pa"]),
                   ("Home (-1.5)", r["p_marg_ge2_h"]), ("Away (+0.5)", md["pd"] + md["pa"]),
                   ("Home (+0.5)", md["ph"] + md["pd"])):""",
        """    for key, p in (("Home (+1.5)", 1 - r["p_marg_ge2_a"]), ("Away (+1.5)", 1 - r["p_marg_ge2_h"]),
                   ("Home (-0.5)", md["ph"]), ("Away (-0.5)", md["pa"]),
                   ("Home (-1.5)", r["p_marg_ge2_h"]), ("Away (-1.5)", r["p_marg_ge2_a"]),
                   ("Away (+0.5)", md["pd"] + md["pa"]),
                   ("Home (+0.5)", md["ph"] + md["pd"])): """,
        "families AH lines")
s = rep(s,
        """    if "Away (+1.0)" in ah:
        pwin, ppush = md["pd"] + md["pa"], r["margin"].get(1, 0.0)
        val = pwin + 0.5 * ppush
        ah_lines.append(f"Away (+1.0) @{ah['Away (+1.0)']} value {pct(val)}% (push line, EV method)")""",
        """    for _k, _pw, _pp in (("Away (+1.0)", md["pd"] + md["pa"], r["margin"].get(1, 0.0)),
                          ("Home (+1.0)", md["ph"] + md["pd"], r["margin"].get(-1, 0.0)),
                          ("Home (-1.0)", r["p_marg_ge2_h"], r["margin"].get(1, 0.0)),
                          ("Away (-1.0)", r["p_marg_ge2_a"], r["margin"].get(-1, 0.0))):
        if _k in ah:
            _val = _pw + 0.5 * _pp
            ah_lines.append(f"{_k} @{ah[_k]} value {pct(_val)}% (push line, EV method)")""",
        "families AH push lines")

open(DST, "w").write(s)
print("patched driver written to", DST)
