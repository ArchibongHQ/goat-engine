#!/usr/bin/env python3
"""Family calibration haircuts (F-333, updated F-358 Slice 5 P1).

Ranking-only shrinkage: a haircut demotes a leg's ranking edge in
slip building; it never changes probability, confidence, EV or the
printed value edge, and never blocks a selection (C-plus: labels
and haircuts rank, clean legs first).

Method (unchanged from F-333): haircut pts = claimed-vs-realised
gap (mean confidence minus hit rate, points) shrunk by partial
pooling, gap * n/(n+100). Negative gaps floor at 0 (no bonus).
F-358 folds the 13 Dec 2026 scored board into the 11 Dec prior
(n-weighted combined gap, same pooling) with a no-relax rule: one
scored day never lowers an existing haircut. Relax bar stays the
F-333 bar (>=7 scored days, ROI>=0, realised edge>=0, usable
CLV>=0 on n>=100, Brier<=market), recomputed nightly.

Scored evidence, 13 Dec 2026 board audit (594 graded of 598
kicked off <=19:45 WAT, 335W-241L-18P, ROI -7.7%):
  team_totals   65-66  ROI -13.8% conf55.1 hit49.6 gap+5.5 n131
    Away O/U 95/131 of the family (72.5% skew); Away Over 1.5
    20/48 ROI -15.6% conf46.5 hit41.7 gap+4.9; Away Over 0.5
    27/46 ROI -9.0% conf63.4 hit58.7 gap+4.7; Home O/U 18/36.
  both_halves   19-15  ROI -14.4% conf60.5 hit55.9 gap+4.6 n34
  double_chance 14-10  ROI -20.0% conf65.6 hit58.3 gap+7.3 n24
    draw-involved 13-10 ROI -22.2% gap+8.8 n23; evidence audit
    WEAKLY_SUPPORTED 25/26 selections.
  draw_no_bet   34-11-11P ROI -4.4% n56; evidence WEAK 58/58.
    Confidence is push-adjusted (decided hit 75.6% vs conf58.3),
    so its gap is NOT comparable and never relaxes the haircut.
  Draw Or Over 2.5 19-8 ROI -11.5% conf74.4 hit70.4 gap+4.0 n27
    (family result_and_totals, previously haircut 0).

Sub-market surcharges (additive ranking pts, on top of base):
  Away team total: pooled subset gap (Over>=1.5: 4.9*48/148=1.6;
    Over 0.5: half its pooled gap, 0.7 -- the low line is a
    low-variance template, so only the concentration half of the
    skew is charged). Home team totals: no surcharge.
  Both Halves data requirement: the measured rate needs counted
    half-time data for BOTH teams (goat_pricing BH_MEASURED_MIN_N
    =5). Surcharge shrinks with sample: (10-min_n)*0.3 capped at
    3.0; missing/below-minimum data pays the 3.0 cap. Full
    last-10 data on both sides pays 0.
  DC/DNB weak evidence: WEAKLY_SUPPORTED (or worse) audit adds
    DC 1.6 (pooled draw-involved gap 8.8*23/123) / DNB 0.8
    (half: ROI -4.4% vs DC-draw -22.2%, gap not comparable).
    This is inside the C-plus penalty tier -- the 25pt label
    penalty already ranks weak legs below clean ones; the
    surcharge only orders weak DC/DNB below other weak legs.
  Draw Or Over: pooled gap 4.0*27/127=0.9 plus overconfidence
    shrinkage (confidence-70)*0.15 capped 1.5 -- stated 74.4%
    realised 70.4% at short odds, so high-confidence legs shrink
    hardest toward the realised rate.
"""
import re

POOL_K = 100.0

# 11 Dec 2026 family audit prior (gap pts, n) -- F-333.
PRIOR_EVIDENCE = {
    "halves_super": {"gap": 8.5, "n": 253},
    "corners": {"gap": 32.9, "n": 62},
    "team_totals": {"gap": 8.8, "n": 139},
    "totals": {"gap": 4.3, "n": 95},
    "asian_handicap": {"gap": 4.0, "n": 81},
    "1x2": {"gap": 5.0, "n": 44},
    "btts": {"gap": 4.2, "n": 33},
    "draw_no_bet": {"gap": 7.5, "n": 22},
    "double_chance": {"gap": 0.9, "n": 145},
}

# 13 Dec 2026 scored board (see module docstring for provenance).
SCORED_EVIDENCE_2026_12_13 = {
    "team_totals": {"n": 131, "wins": 65, "losses": 66,
                    "roi": -0.138, "conf": 55.1, "hit": 49.6,
                    "gap": 5.5},
    "away_over_1_5": {"n": 48, "wins": 20, "losses": 28,
                      "roi": -0.156, "conf": 46.5, "hit": 41.7,
                      "gap": 4.9},
    "away_over_0_5": {"n": 46, "wins": 27, "losses": 19,
                      "roi": -0.090, "conf": 63.4, "hit": 58.7,
                      "gap": 4.7},
    "both_halves": {"n": 34, "wins": 19, "losses": 15,
                    "roi": -0.144, "conf": 60.5, "hit": 55.9,
                    "gap": 4.6},
    "double_chance": {"n": 24, "wins": 14, "losses": 10,
                      "roi": -0.200, "conf": 65.6, "hit": 58.3,
                      "gap": 7.3, "weak": "25/26"},
    "draw_no_bet": {"n": 56, "wins": 34, "losses": 11, "push": 11,
                    "roi": -0.044, "conf": 58.3, "hit": 75.6,
                    "gap": None, "weak": "58/58"},
    "draw_or_over_2_5": {"n": 27, "wins": 19, "losses": 8,
                         "roi": -0.115, "conf": 74.4, "hit": 70.4,
                         "gap": 4.0},
}


def pooled_haircut(gap, n, k=POOL_K):
    """Partial-pooling shrinkage: gap * n/(n+k), floored at 0."""
    if gap is None or n is None or n <= 0:
        return 0.0
    return max(0.0, float(gap)) * float(n) / (float(n) + k)


def combined_haircut(prior, scored):
    """n-weighted combined gap, pooled; None-gap scored rows keep
    the prior haircut (no comparable evidence, never relax)."""
    if not scored or scored.get("gap") is None:
        return pooled_haircut(prior["gap"], prior["n"])
    n = prior["n"] + scored["n"]
    gap = (prior["gap"] * prior["n"]
           + scored["gap"] * scored["n"]) / n
    return pooled_haircut(gap, n)


def _round1(x):
    return round(float(x) + 1e-9, 1)


# Base haircuts. team_totals 5.1->5.3 and double_chance 0.5->1.1
# are the combined-evidence values; both_halves combined pools to
# 6.0 and draw_no_bet has no comparable gap, so both keep their
# F-333 values under the no-relax rule. All other families keep
# F-333 values until their own scored update.
FAMILY_HAIRCUT_PTS = {
    "halves": 6.1, "both_halves": 6.1, "second_half_goals": 6.1,
    "corners": 12.6,
    "team_totals": _round1(combined_haircut(
        PRIOR_EVIDENCE["team_totals"],
        SCORED_EVIDENCE_2026_12_13["team_totals"])),
    "totals": 2.1,
    "asian_handicap": 1.8, "1x2": 1.5, "btts": 1.0,
    "draw_no_bet": 1.4,
    "double_chance": _round1(combined_haircut(
        PRIOR_EVIDENCE["double_chance"],
        SCORED_EVIDENCE_2026_12_13["double_chance"])),
}

AWAY_OVER_15_SURCHARGE = _round1(pooled_haircut(4.9, 48))       # 1.6
AWAY_OVER_05_SURCHARGE = _round1(pooled_haircut(4.7, 46) / 2)   # 0.7
BH_DATA_MIN_N = 5        # goat_pricing.BH_MEASURED_MIN_N
BH_DATA_FULL_N = 10      # last-10 counted halves, both sides
BH_DATA_SURCHARGE_CAP = 3.0
WEAK_SURCHARGE = {"double_chance": 1.6, "draw_no_bet": 0.8}
DRAW_OR_OVER_BASE = _round1(pooled_haircut(4.0, 27))            # 0.9
DRAW_OR_OVER_CONF_FLOOR = 70.0
DRAW_OR_OVER_CONF_RATE = 0.15
DRAW_OR_OVER_CONF_CAP = 1.5

_WEAK_VERDICTS = ("WEAKLY_SUPPORTED", "UNVERIFIABLE",
                  "NOT_SUPPORTED")


def _num(x):
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    return float(x)


def _line(v):
    """Total line from outcome text ('Over 1.5') or specifier."""
    for src in (v.get("outcome"), v.get("outcome_pick"),
                v.get("specifier"), v.get("selection")):
        if isinstance(src, str):
            m = re.search(r"(\d+(?:\.\d+)?)\s*$", src.strip())
            if m and ("over" in src.lower() or "total" in src.lower()):
                return float(m.group(1))
    return None


def _away_team_total_surcharge(v):
    market = str(v.get("market") or "")
    if "away" not in market.lower():
        return 0.0
    line = _line(v)
    if line is None:
        return AWAY_OVER_05_SURCHARGE
    if line >= 1.5:
        return AWAY_OVER_15_SURCHARGE
    return AWAY_OVER_05_SURCHARGE


def _both_halves_data_surcharge(v):
    ns = [_num(v.get("both_halves_n_home")),
          _num(v.get("both_halves_n_away"))]
    if (any(n is None or n < BH_DATA_MIN_N for n in ns)
            or v.get("both_halves_rate") is None
            or not v.get("both_halves_source")):
        return BH_DATA_SURCHARGE_CAP
    return min(BH_DATA_SURCHARGE_CAP,
               max(0.0, (BH_DATA_FULL_N - min(ns)) * 0.3))


def _weak_surcharge(v, fam):
    if fam not in WEAK_SURCHARGE:
        return 0.0
    gv = v.get("goal_verifier")
    audit = (gv or {}).get("evidence_audit") or {}
    if audit.get("verdict") in _WEAK_VERDICTS:
        return WEAK_SURCHARGE[fam]
    return 0.0


def _draw_or_over_surcharge(v):
    market = str(v.get("market") or "").lower()
    if "draw or over" not in market:
        return 0.0
    conf = _num(v.get("confidence"))
    extra = 0.0
    if conf is not None:
        extra = min(DRAW_OR_OVER_CONF_CAP,
                    max(0.0, conf - DRAW_OR_OVER_CONF_FLOOR)
                    * DRAW_OR_OVER_CONF_RATE)
    return DRAW_OR_OVER_BASE + extra


def haircut_breakdown(v, is_halves_leg=False):
    """Component pts for one leg; total is the ranking haircut."""
    if not isinstance(v, dict):
        return {"base": 0.0, "total": 0.0}
    fam = v.get("market_family") or v.get("family")
    base = FAMILY_HAIRCUT_PTS.get(fam)
    if base is None:
        base = FAMILY_HAIRCUT_PTS["halves"] if is_halves_leg else 0.0
    parts = {"base": float(base)}
    if fam == "team_totals":
        parts["away_team_total"] = _away_team_total_surcharge(v)
    if fam == "both_halves":
        parts["both_halves_data"] = _both_halves_data_surcharge(v)
    weak = _weak_surcharge(v, fam)
    if weak:
        parts["weak_evidence"] = weak
    draw_or_over = _draw_or_over_surcharge(v)
    if draw_or_over:
        parts["draw_or_over"] = draw_or_over
    parts["total"] = round(sum(parts.values()), 4)
    return parts


def family_haircut_pts(v, is_halves_leg=False):
    return haircut_breakdown(v, is_halves_leg=is_halves_leg)["total"]
