#!/usr/bin/env python3
"""Slice unit tests for adjudicate_39b.py (methodology-39 adjudication layer).

Run: python3 test_adjudicate_39b.py  (stdlib only, no engine imports)
These are the slice's own tests only — NOT the full suite (the master
coordinator serializes that).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "staging"))
import adjudicate_39b as A

PASS = 0
FAIL = 0


def check(name, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1
    else:
        FAIL += 1
        print("FAIL: %s %s" % (name, extra))


# --- parse_pick: every pick shape on the 39 ---------------------------------
CASES = [
    ("Asian Handicap -1.5 | Away (+1.5)", "Africain", "Young Africans SC",
     ["asian_handicap", "away", 1.5]),
    ("Over/Under | Over 3", "Man Utd", "Coventry City", ["totals", "over", 3.0]),
    ("Over/Under | Over 2", "Royal Charleroi SC", "St. Truidense VV",
     ["totals", "over", 2.0]),
    ("Away or Over 2.5 | Yes", "Brentford", "Man City",
     ["result_totals", "away_or_over25", None]),
    ("Home Team or Over 2.5 | Yes", "Norwich", "Wrexham AFC",
     ["result_totals", "home_or_over25", None]),
    ("Home Team to Win Either Half | Yes", "Villarreal", "Real Sociedad",
     ["halves", "home_win_either_half", None]),
    ("Away Team to Win Either Half | Yes", "Portsmouth FC",
     "West Bromwich Albion", ["halves", "away_win_either_half", None]),
    ("Draw or GG | Yes", "Augsburg", "Cologne", ["draw_or_gg", "yes", None]),
    ("Bayer Leverkusen Over/Under | Over 1.5", "Bayer Leverkusen",
     "Borussia M'gladbach", ["team_totals", "home", 1.5]),
    ("Asian Handicap 1 | Away (-1.0)", "Santa Clara Azores", "Porto",
     ["asian_handicap", "away", -1.0]),
    ("Asian Handicap -1 | Home (-1.0)", "Monaco", "Angers",
     ["asian_handicap", "home", -1.0]),
    ("Double Chance | Home or Away", "K Beerschot VA", "Genk",
     ["double_chance", "home_or_away", None]),
    ("Corners - Over/Under | Over 9.5", "Aalesunds FK", "Bodoe/Glimt",
     ["corners", "over", 9.5]),
    ("Both Halves Under 1.5 | No", "Lusail SC", "Al Rayyan SC",
     ["both_halves", "under15_no", None]),
    ("1X2 | Home", "Mamelodi Sundowns", "Polokwane City", ["1x2", "home", None]),
]
for pick, h, a, ident in CASES:
    got = A.parse_pick(pick, h, a)["identity"]
    check("parse %r" % pick, got == ident, "got %r" % (got,))

# Section 4.3: market identity comes from (name + outcome), never the desc
# sign — "Asian Handicap 1" with outcome Away (-1.0) IS the away -1.0 line.
check("4.3 desc-sign", A.parse_pick(
    "Asian Handicap 1 | Away (-1.0)", "Santa Clara Azores", "Porto"
)["identity"] == ["asian_handicap", "away", -1.0])

# --- Poisson helpers ----------------------------------------------------------
check("poisson pmf(2.85,3)~0.223",
      abs(A.poisson_pmf(2.85, 3) - 0.2232) < 0.002)
check("poisson sf(3.5,4)~0.463",
      abs(A.poisson_sf(3.5, 4) - 0.463) < 0.005)
check("lambda invert over25 0.645 ~ 3.3",
      abs(A.lambda_for_over25(0.645) - 3.31) < 0.05)

# --- Rule 3 dominance: team Over 1.5 wins on a strict superset ---------------
check("rule3 dominance holds", A.team_total_dominates_ah_minus1())

# --- Rule 6 refund-aware totals math -----------------------------------------
# #39: Over 2.5 57.5%, Over 3.5 34% -> Over 3 refund-aware 45.75%.
web39 = {"model": {"over25_pct": [56, 59], "over35_pct": 34}}
pick39 = {"identity": ["totals", "over", 3.0]}
check("rule6 #39 model 45.75",
      abs(A.model_prob_pick(pick39, web39, {}) - 45.75) < 0.01)
# #14: 72 / 51.5 -> 61.75.
web14 = {"model": {"over25_pct": 72, "over35_pct": 51.5}}
check("rule6 #14 model 61.75",
      abs(A.model_prob_pick(pick39, web14, {}) - 61.75) < 0.01)

# --- Rule 1 fair price --------------------------------------------------------
# #22: Over 2, over25 52%, lambda 2.1 -> fair ~1.53.
web22 = {"model": {"over25_pct": 52, "expected_total_goals": [1.4, 2.8]}}
fair22 = A.fair_price_over_line(2.0, web22, 2.1)
check("rule1 #22 fair ~1.53", fair22 is not None and abs(fair22 - 1.53) < 0.02,
      "got %r" % fair22)
# #23: Over 2, over25 64.5%, lambda ~3.31 -> fair ~1.34 (book 1.39 pays more).
fair23 = A.fair_price_over_line(
    2.0, {"model": {"over25_pct": [63, 66]}}, A.lambda_for_over25(0.645))
check("rule1 #23 fair ~1.34", fair23 is not None and abs(fair23 - 1.34) < 0.02,
      "got %r" % fair23)

# --- Rule 7: substitutes keep the fixture (checked in the replay driver too) --
# adjudicate() never changes eventId.
import json
local = json.loads(open(
    "/home/hatch/workspace/scratch/39billion-2026-12-05/local_data.json").read())
web_all = json.loads(open(
    Path(__file__).resolve().parent / "web_inputs.json").read())
for rec in local:
    pr = {"n": rec["n"], "eventId": rec["eventId"], "home": rec["home"],
          "away": rec["away"], "pick_39b": rec["pick_39b"],
          "quoted_odds": rec["quoted_odds"],
          "sportybet_odds": (rec.get("sportybet_exact") or {}).get("odds"),
          "ref_odds": rec.get("ref_odds") or {}}
    out = A.adjudicate(pr, web_all[str(rec["n"])])
    check("rule7 fixture stable #%d" % rec["n"],
          out["eventId"] == rec["eventId"])

# --- Whitelist: Draw-or-GG is the only non-whitelisted pick on the 39 --------
for rec in local:
    fam = A.parse_pick(rec["pick_39b"], rec["home"], rec["away"])["family"]
    if rec["n"] == 7:
        check("whitelist #7 out", fam not in A.WHITELIST_FAMILIES)
    else:
        check("whitelist #%d in" % rec["n"], fam in A.WHITELIST_FAMILIES)

print("PASS %d  FAIL %d" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
