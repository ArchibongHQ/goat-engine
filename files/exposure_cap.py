#!/usr/bin/env python3
"""exposure_cap.py — OD13 exposure cap across slips (STAGED build, 1 Dec 2026).

The problem (OD13, approved by Peter 1 Dec 2026 via the multi-user plan):
today one fixture — or one market family — can appear in many of the 22
slips, so a single bad leg sinks many slips at once. The cap limits how
much of the board's exposure any one fixture or family can carry.

THE CAP (two parameters, both measured across the WHOLE day's slips,
because the risk is cross-slip concentration):
  1. MAX_SLIPS_PER_FIXTURE = 5 — no eventId in more than 5 of the day's
     slips. (1 Dec boards, as measured after normalisation: v2 max 7/22
     slips — the raw 9-slip fixture's legs are all Under-direction and
     drop at normalisation under rule 17; v3 max 11/22 = 50.0%; the
     corrected Top 40 + Top 10 pair max 2.)
  2. MAX_FAMILY_SHARE = 0.40 — no canonical market family in more than 40%
     of the legs in the NON-family slips (anchor + time slips). Family slips
     (Goals, Corners, ...) are single-family BY DESIGN, so their legs are
     out of scope — the cap constrains accidental concentration in the
     diversified slips, never the deliberate concentration in family slips.
     (1 Dec, after normalisation: v2 totals 33.3% of non-family-slip legs;
     corrected Top 40 Asian Handicap 35%, Top 10 corners 40% — at the
     line.)

RE-BALANCE (post-slip-construction, pre-validation, pre-booking):
  - Runs after slip construction, before validate_board.py / verify_board.py
    and before any E3 call. It never books, never mints a code, never logs
    in, never selects an Under-direction market (rule 17), never drops a
    slip, never pads to a quota (40 is a ceiling, never a target).
  - A violating leg is SWAPPED for the next-best eligible selection for the
    same category (same category predicate: family slip takes the same
    family, time slip the same window, anchor slips any family). If no
    eligible replacement exists, the slip ships one leg short; the swap is
    logged with replacement None and the reason recorded — the C1
    no-refill principle. A slip is never emptied: a lone leg with no
    replacement stays, logged as CAP_UNRESOLVED.
  - Removal order is deterministic: non-anchor (family / time) slips first,
    then the leg with the lowest combined score; anchor slips (Strongest 5,
    Top 3, 3 odds, Top 10 singles, 40 best, ...) are protected until no
    non-anchor removal is possible.
  - A replacement must not create a new violation: its fixture must stay at
    or under the fixture cap and its family at or under the family share
    after the swap. Anchor-slip replacements obey the longshot ban
    (implied_prob >= 0.30 as a FRACTION — the board stores it as a percent,
    normalised per the C1 recorded_probability convention — for Strongest 5
    / Top 3 treble / 3 odds slip); a 3-odds replacement must keep the slip
    product inside [2.75, 3.25].
  - Deterministic and idempotent: cap(cap(board)) == cap(board).
  - Outputs are written atomically (temp file + rename in the same
    directory); --out/--report must differ from each other and from the
    input files, so a bad invocation cannot destroy the board it read.

RESEARCH GROUNDING (see research_note.md):
  - Web: unanimous that all legs on one fixture are ONE correlated
    position, not several (operator risk guides: "treat correlated legs as
    one"; bettor guides: "three bets on one match that all need the same
    team to win are one bet, not three"). Published bankroll numbers:
    3-5% of bankroll per game, 5-7% per correlation group, 1-2% per
    accumulator ticket. Kelly with perfect correlation divides one Kelly
    stake by n (f_i = f_kelly,i / n).
  - arXiv: see research_note.md for the papers that load-bear.
  - HONEST LIMIT: no published source gives a per-fixture or per-family
    cap as a share of legs across slips. The numbers 5 and 40% are DESIGN
    PARAMETERS, chosen so they bind only on the observed tail (after
    normalisation, v2: 5 of 85 fixtures above 5 slips; v3: 8 of 36) and
    reviewed after 30 scored days via the findings register + the A4
    significance gate. They are initial values, NOT fitted.

USAGE:
    python3 exposure_cap.py <slips.json> <verdicts.json>
        [--params exposure_params.json] [--out rebalanced_slips.json]
        [--report exposure_report.json]
  Exit 0 = re-balance done (unresolved violations, if any, are warnings in
  the report, never a failure — the cap is a guardrail, not a gate).
  Exit 2 = usage / unreadable input / unparseable params.
  Accepts all three slip shapes in the wild: the v6 dict-of-categories
  shape, the early-pass {"slips": [...]} shape, and the v2/v3 list shape
  (string legs resolved against the verdicts file). Output keeps the input
  shape.
"""

import copy
import functools
import json
import math
import os
import re
import sys
import tempfile

VERSION = "exposure-cap 1.0.0"

DEFAULT_PARAMS = {
    "version": "exposure_params 1.0",
    "max_slips_per_fixture": 5,
    "max_family_share": 0.40,
    "three_odds_range": [2.75, 3.25],
    "anchor_longshot_min_implied": 0.30,
}

# Single sources of truth for values that used to be duplicated literals.
DEFAULT_THREE_ODDS_RANGE = (2.75, 3.25)
MAX_REBALANCE_ITERATIONS = 10000
# Upper bound on _projected_ok evaluations per rebalance() call. Real boards
# need ~600 (v2: 615); the bound only bites on adversarial mixes where every
# projection fails (measured 174.8s unbudgeted on a synthetic board). It
# fails closed (the swap is rejected) and logs CAP_GUARD.
MAX_PROJECTED_CHECKS = 200000

# ---------------------------------------------------------------------------
# Rule-17 helpers — vendored from C1 goat_verifier_rederive.py
# (is_under_direction + infer_family), kept local so this module stays
# stdlib-only and standalone. Same semantics as validate_board.is_under.
# ---------------------------------------------------------------------------

def is_under_direction(family, market, outcome):
    """Under-direction per plan rule 17: totals-family Under outcomes, Both
    Halves Under 1.5 Yes, Both Halves Over No, BTTS/GG No, low Goal Bounds
    ranges, Result & Total Goals Under side."""
    m, o = (market or ""), str(outcome or "")
    fam = (family or "").strip().lower()
    if "Both Halves Under" in m and o == "Yes":
        return True
    if "Both Halves Over" in m and o == "No":
        return True
    if any(marker in m for marker in ("GG/NG", "BTTS", "Both Teams")):
        oc = o.replace(" ", "").lower()
        if oc == "no" or oc.endswith("&no"):
            return True
    if fam in ("totals", "asian_totals", "team_totals") and o.startswith("Under"):
        return True
    if ("Total" in m or "Over/Under" in m or "O/U" in m) and "Under" in o:
        return True
    # The "Over N.N Goals" / "Under N.N Goals" market-name form carries
    # neither "Total" nor "Over/Under": an Under outcome on it is
    # Under-direction. Mirrors the live C1 fix (2 Dec 2026).
    if re.match(r"^(Over|Under)\s+\d", m) and o.startswith("Under"):
        return True
    if m == "Goal Bounds" and o.replace(" ", "") in ("0-1", "0-2", "0", "1-2"):
        return True
    if "Result" in m and "Total Goals" in m and "Under" in o:
        return True
    return False


def infer_family(market, outcome=""):
    """Canonical family from a market name (used when a verdict carries no
    market_family, as on the 1 Dec board). Returns None when the name maps
    to no canonical family."""
    n = market or ""
    if "Win Either Half" in n or "Win Both Halves" in n:
        return "halves"
    if "Both Halves" in n or "To Score In Both Halves" in n:
        return "both_halves"
    if "Draw No Bet" in n or "No Bet" in n:
        return "draw_no_bet"
    if "Double Chance" in n:
        return "double_chance"
    if re.search(r"\bDC\b", n):
        return "double_chance"
    if "Goal Bounds" in n:
        return "goal_bounds"
    if "To Qualify" in n:
        return "to_qualify"
    if "Corner" in n:
        return "corners"
    if any(k in n.lower() for k in ("card", "booking", "sending off", "shot", "foul", "offside")):
        return "cards_shots_fouls_offsides"
    if "Handicap" in n:
        return "asian_handicap"
    if "1X2" in n:
        return "1x2"
    if "GG/NG" in n or "BTTS" in n or "Both Teams" in n:
        return "btts"
    if "Team Total" in n or "Home O/U" in n or "Away O/U" in n:
        return "team_totals"
    if "Asian Total" in n:
        return "asian_totals"
    # The "Over N.N Goals" / "Under N.N Goals" market-name form (as
    # written in swap records): a match totals market. Mirrors the live
    # C1 fix (goat_verifier_rederive.py, 2 Dec 2026) — the vendored copy
    # must stay in parity with it (see TestVendoredParity).
    if re.match(r"^(Over|Under)\s+\d", n):
        return "totals"
    if "Over/Under" in n or "O/U" in n or "Total" in n:
        return "totals"
    # Unreachable behind the "Total" check above (any name containing
    # "Total" already returned "totals"); kept for parity with C1.
    if ("1X2" in n or "HT/FT" in n) and "Total" in n:
        return "result_and_totals"
    if "Result" in n and "Total" in n:
        return "result_and_totals"
    return None


# ---------------------------------------------------------------------------
# Category predicates (plan §14). Keys are normalised category names.
# A predicate is (families or None for any, time window or None).
# Time windows are WAT hours from the kickoff string (which carries +01:00).
# ---------------------------------------------------------------------------

@functools.lru_cache(maxsize=None)
def _norm_name(name):
    norm = " ".join(str(name or "").strip().lower().replace("&", "and").split())
    # Boards name edge-ranked accas with their leg cap ("Value acca,
    # max 10"); the suffix is a property of the slip, not part of its §14
    # identity, so it is stripped before lookup.
    return re.sub(r",\s*max\s+\d+\s*$", "", norm)

# name -> (families, window, ranking) ; ranking is "score" or "edge"
CATEGORY_RULES = {
    # anchor slips — any family, ranked by combined score (or edge where noted)
    "strongest 5": (None, None, "score"),
    "top 3 treble": (None, None, "score"),
    "3 odds slip": (None, None, "score"),
    "top 10 singles": (None, None, "score"),
    "best value 5": (None, None, "edge"),
    "defensible 10": (None, None, "score"),
    "value acca": (None, None, "edge"),
    "top best 20": (None, None, "score"),
    "40 best": (None, None, "score"),
    "high-odds acca": (None, None, "score"),
    "high odds acca": (None, None, "score"),
    "top_10": (None, None, "score"),
    "top_40": (None, None, "score"),
    "top 10": (None, None, "score"),
    "top 40": (None, None, "score"),
    "all_early": (None, None, "score"),
    "strongest_early": (None, None, "score"),
    # family slips — top 40 by combined score WITHIN the family
    "goals": ({"totals", "asian_totals"}, None, "score"),
    "match result": ({"1x2"}, None, "score"),
    "handicap and dnb": ({"asian_handicap", "draw_no_bet", "handicap_3way"}, None, "score"),
    "btts": ({"btts"}, None, "score"),
    "halves": ({"halves", "both_halves"}, None, "score"),
    "team goals": ({"team_totals"}, None, "score"),
    "corners": ({"corners"}, None, "score"),
    "cards and stats": ({"cards_shots_fouls_offsides"}, None, "score"),
    # time slips — any family inside the window
    "morning": (None, (0, 14), "score"),
    "afternoon": (None, (14, 18), "score"),
    "night": (None, (18, 24), "score"),
    "overnight": (None, (0, 6), "score"),
}

ANCHOR_CATEGORIES = {
    "strongest 5", "top 3 treble", "3 odds slip", "top 10 singles",
    "best value 5", "defensible 10", "value acca", "top best 20",
    "40 best", "high-odds acca", "high odds acca", "top_10", "top_40",
    "top 10", "top 40", "all_early", "strongest_early",
}

# Anchor slips where the longshot ban applies (implied_prob < 30% can never
# anchor): Strongest 5, Top 3 treble, 3 odds slip (plan §15 calibration map).
LONGSHOT_BAN_CATEGORIES = {"strongest 5", "top 3 treble", "3 odds slip"}

# single_* categories (early-pass singles) are one-leg slips; treat as anchor.
def _is_single_category(norm):
    return norm.startswith("single_")


def category_rule(name):
    """Return (families, window, ranking, is_anchor, longshot_ban, known)."""
    norm = _norm_name(name)
    if norm in CATEGORY_RULES:
        fams, win, rank = CATEGORY_RULES[norm]
        return fams, win, rank, norm in ANCHOR_CATEGORIES, norm in LONGSHOT_BAN_CATEGORIES, True
    if _is_single_category(norm):
        return None, None, "score", True, False, True
    # K2 (coordinator decision, 2 Dec 2026): an unknown category is
    # protected like an anchor slip until a human classifies it — it must
    # never be the first removal just because the name is unrecognised.
    # known stays False so the CAP_UNKNOWN_CATEGORY log still fires, and
    # _is_family_slip excludes it from the family-share scope.
    return None, None, "score", True, False, False


def _kickoff_hour(kickoff_wat):
    """Hour (WAT) from a 'YYYY-MM-DD HH:MM:SS+01:00' string; ISO 'T'
    separator also accepted. None if unparseable. The hour is taken as
    written: the board's kickoff_wat is WAT by convention, no conversion."""
    try:
        return int(str(kickoff_wat).replace("T", " ").split(" ")[1].split(":")[0])
    except (IndexError, ValueError, AttributeError):
        return None


def _in_window(hour, window):
    if window is None or hour is None:
        return window is None
    lo, hi = window
    return lo <= hour < hi


def _implied_prob(leg):
    """Implied probability as a FRACTION (C1 recorded_probability
    convention: percent-scale values are divided by 100). Prefers the
    recorded implied_prob; falls back to 1/odds. The longshot ban compares
    against the fraction-scale threshold, so this normalisation is what
    makes the ban fire at all — the board stores implied_prob as a percent
    (68.0, not 0.68)."""
    try:
        val = float(leg.get("implied_prob"))
    except (TypeError, ValueError):
        val = None
    if val is not None:
        return val / 100.0 if val > 1.0 else val
    try:
        return 1.0 / float(leg["odds"])
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return None


# ---------------------------------------------------------------------------
# Normalisation — accept every slip shape in the wild, return the same shape.
# Internal form: list of {"key", "name", "legs": [leg dicts]}.
# ---------------------------------------------------------------------------

def _leg_from_verdict(v):
    """Build a full leg dict from a verdict (for string-leg slip shapes)."""
    return {
        "eventId": v.get("eventId"),
        "home": v.get("home"),
        "away": v.get("away"),
        "league": v.get("league"),
        "kickoff_wat": v.get("kickoff_wat"),
        "market": v.get("market"),
        "market_family": v.get("market_family") or infer_family(v.get("market"), v.get("outcome")),
        "market_id": v.get("market_id"),
        "specifier": v.get("specifier", ""),
        "outcome": v.get("outcome"),
        "odds": v.get("odds"),
        "implied_prob": v.get("implied_prob"),
        "confidence": v.get("confidence"),
        "raw_prob": v.get("raw_prob"),
        "raw_edge": v.get("raw_edge"),
        "combined_score": v.get("combined_score"),
        "pivoted": bool(v.get("pivoted")),
        "thin_data": bool(v.get("thin_data")),
    }


def _is_selection(v):
    if not isinstance(v, dict) or not v.get("eventId") or not v.get("market"):
        return False
    verdict = v.get("verdict")
    if verdict is not None and str(verdict).upper() not in ("SELECTION", "SELECT"):
        return False
    return True


def normalize_slips(slips, verdicts):
    """Return (categories, shape, notes). shape is one of 'dict', 'list',
    'envelope'. notes lists every leg that could not be resolved (string
    legs with no matching verdict) — those legs are dropped from the
    internal form and reported, never invented. A string leg resolves to
    the first SELECTION, non-Under verdict for its eventId (rule 17 applies
    here exactly as in the replacement pool); a NO_BET or Under verdict is
    never silently promoted into a leg."""
    vmap = {}
    for v in verdicts or []:
        if isinstance(v, dict) and v.get("eventId"):
            vmap.setdefault(v["eventId"], []).append(v)
    notes = []

    def _pick_verdict(eid):
        for v in vmap.get(eid, []):
            if not _is_selection(v):
                continue
            fam = v.get("market_family") or infer_family(v.get("market"), v.get("outcome"))
            if is_under_direction(fam, v.get("market"), v.get("outcome")):
                continue
            return v
        return None

    def _legs_of(entry, cat_name):
        raw = entry.get("legs", [])
        if isinstance(raw, str) or not isinstance(raw, (list, tuple)):
            notes.append({"code": "CAP_UNRESOLVED_LEG", "category": cat_name,
                          "eventId": None,
                          "detail": "legs is not a list (got %s); slip treated as empty"
                                    % type(raw).__name__})
            return []
        return raw

    def norm_leg(leg, cat_name):
        if isinstance(leg, dict):
            out = dict(leg)
            if not out.get("market_family"):
                out["market_family"] = infer_family(out.get("market"), out.get("outcome"))
            return out
        if isinstance(leg, str):
            v = _pick_verdict(leg)
            if v is None:
                notes.append({"code": "CAP_UNRESOLVED_LEG", "category": cat_name,
                              "eventId": leg,
                              "detail": "string leg has no SELECTION, non-Under verdict"})
                return None
            return _leg_from_verdict(v)
        notes.append({"code": "CAP_UNRESOLVED_LEG", "category": cat_name,
                      "eventId": str(leg), "detail": "leg is neither dict nor eventId string"})
        return None

    categories = []
    if isinstance(slips, dict) and isinstance(slips.get("slips"), list):
        shape = "envelope"
        raw = slips["slips"]
        for i, entry in enumerate(raw):
            if not isinstance(entry, dict):
                continue
            legs = [l for l in (norm_leg(x, entry.get("name")) for x in _legs_of(entry, entry.get("name"))) if l is not None]
            categories.append({"key": entry.get("name"), "name": entry.get("name"), "legs": legs,
                               "idx": i,
                               "extra": {k: v for k, v in entry.items() if k not in ("name", "legs")}})
        return categories, shape, notes
    if isinstance(slips, list):
        shape = "list"
        for i, entry in enumerate(slips):
            if not isinstance(entry, dict):
                continue
            legs = [l for l in (norm_leg(x, entry.get("name")) for x in _legs_of(entry, entry.get("name"))) if l is not None]
            categories.append({"key": entry.get("name"), "name": entry.get("name"), "legs": legs,
                               "idx": i,
                               "extra": {k: v for k, v in entry.items() if k not in ("name", "legs")}})
        return categories, shape, notes
    if isinstance(slips, dict):
        shape = "dict"
        for key in sorted(slips.keys(), key=str):
            val = slips[key]
            if not isinstance(val, dict) or "legs" not in val:
                continue
            legs = [l for l in (norm_leg(x, key) for x in _legs_of(val, key)) if l is not None]
            categories.append({"key": key, "name": key, "legs": legs,
                               "idx": None,
                               "extra": {k: v for k, v in val.items() if k != "legs"}})
        return categories, shape, notes
    raise ValueError("unrecognised slips shape: %r" % (type(slips).__name__,))


def _event_ids(legs):
    """eventId sequence of a legs list (string legs are eventIds already)."""
    out = []
    for leg in legs or []:
        if isinstance(leg, str):
            out.append(leg)
        elif isinstance(leg, dict):
            out.append(leg.get("eventId"))
        else:
            out.append(None)
    return out


def _refresh_entry(entry, orig_legs, new_legs, notes, label=None):
    """Fix stale derived fields after a leg change: a booked `code` for
    different legs must never ship, and stored aggregates (combined_odds,
    hit_rate) are recomputed from the legs now in the slip. Only fields the
    entry already carried are touched — nothing new is invented. Returns
    the entry (mutated in place)."""
    if _event_ids(orig_legs) == _event_ids(new_legs):
        return entry
    if "code" in entry:
        notes.append({"code": "CAP_STALE_CODE", "category": label,
                      "detail": "legs changed; booked code %s dropped, it no longer describes this slip"
                                % entry.get("code")})
        del entry["code"]
    if "combined_odds" in entry:
        prod = _combined_odds(new_legs)
        if prod is None:
            notes.append({"code": "CAP_STALE_AGGREGATE", "category": label,
                          "detail": "combined_odds uncomputable after the swap; field dropped"})
            del entry["combined_odds"]
        else:
            entry["combined_odds"] = prod
    if "hit_rate" in entry:
        rate = _hit_rate(new_legs)
        if rate is None:
            notes.append({"code": "CAP_STALE_AGGREGATE", "category": label,
                          "detail": "hit_rate uncomputable after the swap; field dropped"})
            del entry["hit_rate"]
        else:
            entry["hit_rate"] = rate
    return entry


def denormalize_slips(categories, shape, original, notes=None):
    """Rebuild the input shape from the internal form. List/envelope
    shapes match categories to entries by POSITION (idx), never by name —
    duplicate category names used to overwrite each other's legs. Stored
    aggregates are refreshed (see _refresh_entry) when legs changed."""
    notes = notes if notes is not None else []
    if shape == "dict":
        out = {}
        for key, val in original.items():
            if isinstance(val, dict) and "legs" in val:
                continue
            out[key] = copy.deepcopy(val)
        for cat in categories:
            entry = dict(cat.get("extra") or {})
            entry["legs"] = cat["legs"]
            orig = original.get(cat["key"])
            orig_legs = orig.get("legs", []) if isinstance(orig, dict) else []
            _refresh_entry(entry, orig_legs, cat["legs"], notes, label=cat["key"])
            out[cat["key"]] = entry
        return out
    if shape == "envelope":
        out = copy.deepcopy(original)
        by_idx = {c["idx"]: c for c in categories if c.get("idx") is not None}
        new_slips = []
        for i, entry in enumerate(original.get("slips", [])):
            if not isinstance(entry, dict):
                new_slips.append(entry)
                continue
            cat = by_idx.get(i)
            if cat is None:
                new_slips.append(entry)
                continue
            new_entry = dict(entry)
            new_entry["legs"] = cat["legs"]
            _refresh_entry(new_entry, entry.get("legs", []), cat["legs"], notes,
                           label=entry.get("name"))
            new_slips.append(new_entry)
        out["slips"] = new_slips
        return out
    # list shape
    by_idx = {c["idx"]: c for c in categories if c.get("idx") is not None}
    new_list = []
    for i, entry in enumerate(original):
        if not isinstance(entry, dict):
            new_list.append(entry)
            continue
        cat = by_idx.get(i)
        if cat is None:
            new_list.append(entry)
            continue
        new_entry = dict(entry)
        new_entry["legs"] = cat["legs"]
        _refresh_entry(new_entry, entry.get("legs", []), cat["legs"], notes,
                       label=entry.get("name"))
        new_list.append(new_entry)
    return new_list


# ---------------------------------------------------------------------------
# Measurement
# ---------------------------------------------------------------------------

@functools.lru_cache(maxsize=None)
def _is_family_slip(name):
    """True when the category is a single-family slip by design (Goals,
    Corners, ...). Family slips are EXCLUDED from the family-share scope:
    their concentration is the category's definition, not an accident of
    ranking. The family cap constrains accidental concentration in the
    diversified slips (anchor + time), never the deliberate concentration
    in family slips."""
    fams, _, _, _, _, known = category_rule(name)
    # K2: an unknown category is out of the family-share scope too — its
    # legs must not move a share it was never classified into.
    return fams is not None or not known


def measure(categories):
    """Concentration metrics across the whole day's slips. The fixture cap
    counts every slip; the family share is measured over the legs of the
    NON-family slips only (see _is_family_slip) — the all-legs share is
    reported alongside for the record."""
    per_fixture_slips = {}
    per_fixture_legs = {}
    per_family_legs = {}
    per_family_legs_all = {}
    total_legs = 0
    scope_legs = 0
    for cat in categories:
        seen = set()
        in_scope = not _is_family_slip(cat["name"])
        for leg in cat["legs"]:
            eid = leg.get("eventId")
            if not eid:
                continue
            total_legs += 1
            per_fixture_legs[eid] = per_fixture_legs.get(eid, 0) + 1
            seen.add(eid)
            fam = leg.get("market_family") or infer_family(leg.get("market"), leg.get("outcome"))
            if fam:
                per_family_legs_all[fam] = per_family_legs_all.get(fam, 0) + 1
                if in_scope:
                    per_family_legs[fam] = per_family_legs.get(fam, 0) + 1
                    scope_legs += 1
        for eid in seen:
            per_fixture_slips[eid] = per_fixture_slips.get(eid, 0) + 1
    total_slips = len(categories)

    def hhi(counts, total):
        if total <= 0:
            return 0.0
        return sum((c / total) ** 2 for c in counts.values())

    h_fixture = hhi(per_fixture_legs, total_legs)
    h_family = hhi(per_family_legs, scope_legs)
    max_fam_share = (max(per_family_legs.values()) / scope_legs) if scope_legs and per_family_legs else 0.0
    max_fam_share_all = (max(per_family_legs_all.values()) / total_legs) if total_legs and per_family_legs_all else 0.0
    top_family = None
    if per_family_legs:
        top_family = sorted(per_family_legs.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
    return {
        "total_slips": total_slips,
        "total_legs": total_legs,
        "family_scope_legs": scope_legs,
        "distinct_fixtures": len(per_fixture_legs),
        "max_fixture_slips": max(per_fixture_slips.values()) if per_fixture_slips else 0,
        "max_fixture_legs": max(per_fixture_legs.values()) if per_fixture_legs else 0,
        "fixture_hhi": round(h_fixture, 4),
        "fixture_effective_n": round(1.0 / h_fixture, 1) if h_fixture > 0 else 0.0,
        "max_family_share": round(max_fam_share, 4),
        "max_family_share_all_legs": round(max_fam_share_all, 4),
        "top_family": top_family,
        "family_hhi": round(h_family, 4),
        "family_effective_n": round(1.0 / h_family, 1) if h_family > 0 else 0.0,
        "per_fixture_slips": dict(sorted(per_fixture_slips.items(), key=lambda kv: str(kv[0]))),
        "per_family_legs": dict(sorted(per_family_legs.items())),
        "per_family_legs_all": dict(sorted(per_family_legs_all.items())),
    }


def _combined_odds(legs):
    prod = 1.0
    for leg in legs:
        try:
            prod *= float(leg["odds"])
        except (KeyError, TypeError, ValueError):
            return None
    return round(prod, 2)


def _hit_rate(legs):
    prod = 1.0
    for leg in legs:
        try:
            prod *= float(leg["raw_prob"]) / 100.0
        except (KeyError, TypeError, ValueError):
            return None
    return round(prod, 4)


# ---------------------------------------------------------------------------
# Replacement pool + re-balance
# ---------------------------------------------------------------------------

def build_pool(verdicts):
    """Eligible replacement candidates: board selections only, never
    Under-direction (rule 17), family inferred where missing, odds a
    finite number > 1 (an unbookable leg must never be swapped in).
    Returns a list of leg-shaped dicts (copies — the pool never mutates
    the board)."""
    pool = []
    for v in verdicts or []:
        if not _is_selection(v):
            continue
        fam = v.get("market_family") or infer_family(v.get("market"), v.get("outcome"))
        if is_under_direction(fam, v.get("market"), v.get("outcome")):
            continue
        try:
            odds = float(v.get("odds"))
        except (TypeError, ValueError):
            continue
        if not math.isfinite(odds) or odds <= 1.0:
            continue
        leg = _leg_from_verdict(v)
        leg["market_family"] = fam
        pool.append(leg)
    return pool


def _rank_key(leg, ranking):
    if ranking == "edge":
        try:
            return (float(leg.get("raw_edge") if leg.get("raw_edge") is not None else -1e9),)
        except (TypeError, ValueError):
            return (-1e9,)
    try:
        return (float(leg.get("combined_score") if leg.get("combined_score") is not None else -1e9),)
    except (TypeError, ValueError):
        return (-1e9,)


def _sort_replacements(cands, ranking):
    """Best first: ranking key desc, then lower odds, then smallest eventId
    + market (deterministic)."""
    def key(leg):
        rk = _rank_key(leg, ranking)[0]
        try:
            odds = float(leg.get("odds"))
        except (TypeError, ValueError):
            odds = 1e9
        return (-rk, odds, str(leg.get("eventId")), str(leg.get("market")), str(leg.get("outcome")))
    return sorted(cands, key=key)


def _removal_order(categories, fixture=None, family=None, scope_only=False):
    """All (category, leg) pairs matching the fixture and/or family, ordered
    for removal: non-anchor slips first, then the lowest combined_score leg,
    then category key, then eventId. Deterministic. scope_only=True restricts
    to non-family slips (used by the family pass — family-slip legs are
    never removed to fix a family share)."""
    out = []
    for ci, cat in enumerate(categories):
        if scope_only and _is_family_slip(cat["name"]):
            continue
        _, _, _, is_anchor, _, _ = category_rule(cat["name"])
        for leg in cat["legs"]:
            if fixture is not None and leg.get("eventId") != fixture:
                continue
            if family is not None:
                fam = leg.get("market_family") or infer_family(leg.get("market"), leg.get("outcome"))
                if fam != family:
                    continue
            try:
                score = float(leg.get("combined_score"))
            except (TypeError, ValueError):
                score = -1e9
            out.append((0 if not is_anchor else 1, score, str(cat["key"]), str(leg.get("eventId")), ci, leg))
    out.sort(key=lambda t: (t[0], t[1], t[2], t[3]))
    return [(t[4], t[5]) for t in out]


def _projected_ok(categories, ci, removed_leg, repl, params, budget=None):
    """Would swapping removed_leg -> repl in categories[ci] keep both caps?
    Fixture cap: repl's fixture must stay at/below max slips. Family cap:
    every family's projected share over the NON-family-slip scope must stay
    at/below max share (family slips are out of scope — see measure).
    The denominator is the number of FAMILY-BEARING legs in scope — the
    same denominator measure() uses for scope_legs. Counting every leg
    (including family-less ones) dilutes the projection and can approve a
    swap that takes the measured share from 75% to 100%."""
    if budget is not None:
        budget["checks"] += 1
        if budget["checks"] > MAX_PROJECTED_CHECKS:
            budget["tripped"] = True
            return False
    maxf = int(params["max_slips_per_fixture"])
    maxshare = float(params["max_family_share"])
    repl_eid = repl.get("eventId")
    in_slip = {leg.get("eventId") for leg in categories[ci]["legs"]}
    # fixture cap (only if the replacement fixture is not already in the slip)
    if repl_eid not in in_slip:
        n = sum(1 for c in categories if any(l.get("eventId") == repl_eid for l in c["legs"]))
        if n + 1 > maxf:
            return False
    # family cap (projected scope totals after the swap). A swap must not
    # make any family's share WORSE than before the swap: projected share
    # must be <= max(before share, cap). A neutral same-family swap (share
    # unchanged) is allowed — the strict form rejected every swap on a
    # board whose share was already over the cap, even swaps that fix the
    # fixture cap without touching the family mix.
    fam_counts = {}
    before_counts = {}
    total_before = 0
    for c in categories:
        if _is_family_slip(c["name"]):
            continue
        for leg in c["legs"]:
            fam = leg.get("market_family") or infer_family(leg.get("market"), leg.get("outcome"))
            if fam:
                fam_counts[fam] = fam_counts.get(fam, 0) + 1
                before_counts[fam] = before_counts.get(fam, 0) + 1
                total_before += 1
    old_fam = removed_leg.get("market_family") or infer_family(removed_leg.get("market"), removed_leg.get("outcome"))
    new_fam = repl.get("market_family") or infer_family(repl.get("market"), repl.get("outcome"))
    if old_fam and old_fam in fam_counts:
        fam_counts[old_fam] -= 1
    if new_fam:
        fam_counts[new_fam] = fam_counts.get(new_fam, 0) + 1
    total_after = total_before - (1 if old_fam else 0) + (1 if new_fam else 0)
    if total_after <= 0:
        return True
    for fam, count in fam_counts.items():
        before = (before_counts.get(fam, 0) / total_before) if total_before > 0 else 0.0
        if count / total_after > max(before, maxshare) + 1e-9:
            return False
    return True


def _drop_ok(cat, leg, params):
    """May `leg` be dropped from `cat` without a replacement? The slip must
    keep at least one leg, and a 3-odds slip must keep its product inside
    [2.75, 3.25] — dropping a leg out of the range breaks the slip's
    defining invariant, so the drop is refused and the violation is logged
    unresolved instead."""
    remaining = [l for l in cat["legs"] if l is not leg]
    if len(remaining) < 1:
        return False
    if _norm_name(cat["name"]) == "3 odds slip":
        prod = _combined_odds(remaining)
        if prod is None:
            return False
        lo, hi = params.get("three_odds_range", list(DEFAULT_THREE_ODDS_RANGE))
        if not (lo <= prod <= hi):
            return False
    return True


def best_replacement(categories, ci, removed_leg, pool, params, avoid_fixture=None,
                     exclude_families=None, budget=None):
    """Best eligible replacement for categories[ci] after removed_leg leaves.
    Returns a leg dict or None. Eligibility: a board selection, not already
    in the slip, with bookable odds (finite, > 1), satisfies the category
    predicate, passes the anchor longshot ban, is not Under-direction
    (already filtered in the pool), does not create a new cap violation,
    and (3-odds slips) keeps the slip product inside the range.
    exclude_families (family pass) forbids replacements from those
    families — a same-family swap cannot move the share and would
    otherwise cycle."""
    cat = categories[ci]
    fams, win, ranking, _, longshot_ban, known = category_rule(cat["name"])
    in_slip = {leg.get("eventId") for leg in cat["legs"]}
    lo, hi = params.get("three_odds_range", list(DEFAULT_THREE_ODDS_RANGE))
    cands = []
    for cand in pool:
        eid = cand.get("eventId")
        if eid in in_slip:
            continue
        if avoid_fixture is not None and eid == avoid_fixture:
            continue
        try:
            odds = float(cand.get("odds"))
        except (TypeError, ValueError):
            continue
        if not math.isfinite(odds) or odds <= 1.0:
            continue
        fam = cand.get("market_family") or infer_family(cand.get("market"), cand.get("outcome"))
        if exclude_families and fam in exclude_families:
            continue
        if fams is not None and fam not in fams:
            continue
        if win is not None and not _in_window(_kickoff_hour(cand.get("kickoff_wat")), win):
            continue
        if longshot_ban:
            ip = _implied_prob(cand)
            if ip is not None and ip < float(params.get("anchor_longshot_min_implied", 0.30)):
                continue
        if _norm_name(cat["name"]) == "3 odds slip":
            others = [l for l in cat["legs"] if l is not removed_leg]
            prod = _combined_odds(others + [cand])
            if prod is None or not (lo <= prod <= hi):
                continue
        if not _projected_ok(categories, ci, removed_leg, cand, params, budget):
            continue
        cands.append(cand)
    ordered = _sort_replacements(cands, ranking)
    return copy.deepcopy(ordered[0]) if ordered else None


def _coerce_params(raw):
    """Merge raw params over DEFAULT_PARAMS and validate. Raises
    ValueError on any bad value (a malformed params file must fail loudly
    at load time, never silently govern a run with a wrong range)."""
    params = dict(DEFAULT_PARAMS)
    for key in ("max_slips_per_fixture", "max_family_share", "three_odds_range",
                "anchor_longshot_min_implied"):
        if raw and key in raw:
            params[key] = raw[key]
    try:
        maxf = int(params["max_slips_per_fixture"])
    except (TypeError, ValueError):
        raise ValueError("max_slips_per_fixture must be an integer >= 1")
    if maxf < 1:
        raise ValueError("max_slips_per_fixture must be >= 1")
    params["max_slips_per_fixture"] = maxf
    try:
        share = float(params["max_family_share"])
    except (TypeError, ValueError):
        raise ValueError("max_family_share must be a number in (0, 1]")
    if not (0.0 < share <= 1.0):
        raise ValueError("max_family_share must be in (0, 1]")
    params["max_family_share"] = share
    try:
        lo, hi = float(params["three_odds_range"][0]), float(params["three_odds_range"][1])
    except (TypeError, ValueError, IndexError):
        raise ValueError("three_odds_range must be [lo, hi]")
    if not (0.0 < lo < hi):
        raise ValueError("three_odds_range must satisfy 0 < lo < hi")
    params["three_odds_range"] = [lo, hi]
    try:
        alb = float(params["anchor_longshot_min_implied"])
    except (TypeError, ValueError):
        raise ValueError("anchor_longshot_min_implied must be a number in (0, 1)")
    if not (0.0 < alb < 1.0):
        raise ValueError("anchor_longshot_min_implied must be in (0, 1)")
    params["anchor_longshot_min_implied"] = alb
    return params


def rebalance(slips, verdicts, params=None):
    """Run the exposure cap. Returns (rebalanced_slips, report). Never
    raises on board content — structural problems are reported, not thrown.
    Input shapes are preserved; the input is never mutated."""
    try:
        params = _coerce_params(params)
    except ValueError as exc:
        report = {"version": VERSION,
                  "params": {"max_slips_per_fixture": DEFAULT_PARAMS["max_slips_per_fixture"],
                             "max_family_share": DEFAULT_PARAMS["max_family_share"],
                             "three_odds_range": list(DEFAULT_THREE_ODDS_RANGE),
                             "anchor_longshot_min_implied": DEFAULT_PARAMS["anchor_longshot_min_implied"]},
                  "swaps": [], "unresolved": [], "notes": [],
                  "before": None, "after": None,
                  "summary": "exposure cap %s: input error — %s; board returned unchanged"
                             % (VERSION, exc)}
        report["notes"].append({"code": "CAP_INPUT_ERROR", "detail": str(exc)})
        return copy.deepcopy(slips), report
    if isinstance(verdicts, dict):
        verdicts = verdicts.get("verdicts", [])
    maxf = params["max_slips_per_fixture"]
    maxshare = params["max_family_share"]
    report = {
        "version": VERSION,
        "params": {"max_slips_per_fixture": maxf, "max_family_share": maxshare,
                   "three_odds_range": list(params["three_odds_range"]),
                   "anchor_longshot_min_implied": params["anchor_longshot_min_implied"]},
        "swaps": [],
        "unresolved": [],
        "notes": [],
        "before": None,
        "after": None,
        "projected_checks": 0,
    }

    def fail(code, detail):
        report["notes"].append({"code": code, "detail": detail})
        report["summary"] = ("exposure cap %s: input error — %s; board returned unchanged"
                             % (VERSION, detail))
        return copy.deepcopy(slips), report

    if not isinstance(verdicts, list):
        return fail("CAP_INPUT_ERROR",
                    "verdicts is not a list (got %s)" % type(verdicts).__name__)
    try:
        categories, shape, notes = normalize_slips(slips, verdicts)
        pool = build_pool(verdicts)
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        return fail("CAP_INPUT_ERROR", "%s: %s" % (type(exc).__name__, exc))
    report["notes"].extend(notes)
    # Unknown categories lose anchor protection and the family-slip
    # exemption silently if nobody notices — log each one once.
    seen_unknown = set()
    for cat in categories:
        if not category_rule(cat["name"])[5] and cat["name"] not in seen_unknown:
            seen_unknown.add(cat["name"])
            report["notes"].append({
                "code": "CAP_UNKNOWN_CATEGORY", "category": cat["name"],
                "detail": "category name is not in plan §14: protected like "
                          "an anchor slip and excluded from family scope "
                          "until classified (K2)"})
    report["before"] = measure(categories)
    before = report["before"]
    budget = {"checks": 0, "tripped": False}
    swap_n = [0]

    def log_swap(cat, removed, repl, cap, reason):
        swap_n[0] += 1
        report["swaps"].append({
            "swap_id": "CAP-%04d" % swap_n[0],
            "cap": cap,
            "category": cat["name"],
            "removed": {"eventId": removed.get("eventId"), "market": removed.get("market"),
                        "outcome": removed.get("outcome"), "odds": removed.get("odds"),
                        "combined_score": removed.get("combined_score")},
            "replacement": ({"eventId": repl.get("eventId"), "market": repl.get("market"),
                             "outcome": repl.get("outcome"), "odds": repl.get("odds"),
                             "combined_score": repl.get("combined_score")} if repl else None),
            "reason": reason,
        })

    # --- Pass 1: per-fixture cap -------------------------------------------
    # Offenders are independent: an unfixable fixture is marked attempted
    # and the pass moves on to the next one instead of abandoning the rest.
    # (A fix to another fixture can in principle make an attempted one
    # fixable again — accepted limitation, logged as unresolved.)
    guard = 0
    attempted = set()
    while True:
        guard += 1
        if guard > MAX_REBALANCE_ITERATIONS:
            report["notes"].append({"code": "CAP_GUARD", "detail": "fixture pass hit iteration guard"})
            break
        m = measure(categories)
        offenders = {e: n for e, n in m["per_fixture_slips"].items()
                     if n > maxf and e not in attempted}
        if not offenders:
            break
        eid = sorted(offenders.items(), key=lambda kv: (-kv[1], str(kv[0])))[0][0]
        order = _removal_order(categories, fixture=eid)
        swapped = False
        for ci, leg in order:
            repl = best_replacement(categories, ci, leg, pool, params,
                                    avoid_fixture=eid, budget=budget)
            if repl is None:
                continue
            cat = categories[ci]
            cat["legs"] = [repl if l is leg else l for l in cat["legs"]]
            log_swap(cat, leg, repl, "fixture",
                     "fixture %s in %d slips (cap %d)" % (eid, offenders[eid], maxf))
            swapped = True
            break
        if swapped:
            continue
        # No swap available anywhere: drop from the first-priority slip if
        # the drop is safe (slip keeps a leg, 3-odds product preserved),
        # else leave it and log unresolved.
        done = False
        for ci, leg in order:
            if _drop_ok(categories[ci], leg, params):
                categories[ci]["legs"] = [l for l in categories[ci]["legs"] if l is not leg]
                log_swap(categories[ci], leg, None, "fixture",
                         "fixture %s in %d slips (cap %d); no eligible replacement — slip ships short"
                         % (eid, offenders[eid], maxf))
                done = True
                break
        if done:
            continue
        attempted.add(eid)
        report["unresolved"].append({
            "code": "CAP_UNRESOLVED", "cap": "fixture", "eventId": eid,
            "detail": "in %d slips (cap %d); every holding slip is a lone leg with no replacement"
                    % (offenders[eid], maxf)})

    # --- Pass 2: per-family share cap --------------------------------------
    guard = 0
    while True:
        guard += 1
        if guard > MAX_REBALANCE_ITERATIONS:
            report["notes"].append({"code": "CAP_GUARD", "detail": "family pass hit iteration guard"})
            break
        m = measure(categories)
        if m["total_legs"] <= 0 or m["max_family_share"] <= maxshare + 1e-9:
            break
        fam = m["top_family"]
        order = _removal_order(categories, family=fam, scope_only=True)
        swapped = False
        for ci, leg in order:
            repl = best_replacement(categories, ci, leg, pool, params,
                                    exclude_families={fam}, budget=budget)
            if repl is None:
                continue
            cat = categories[ci]
            cat["legs"] = [repl if l is leg else l for l in cat["legs"]]
            log_swap(cat, leg, repl, "family",
                     "family %s at %.1f%% of non-family-slip legs (cap %.0f%%)" % (fam, m["max_family_share"] * 100, maxshare * 100))
            swapped = True
            break
        if swapped:
            continue
        # Drop without replacement only if the drop actually moves the share
        # down: removing one family leg from (F/T) gives (F-1)/(T-1), which
        # is lower only when F < T. When the family IS the whole scope
        # (F == T), dropping legs cannot change the share — log unresolved
        # instead of gutting slips one leg at a time.
        scope_total = m["family_scope_legs"]
        scope_fam = m["per_family_legs"].get(fam, 0)
        done = False
        if scope_fam < scope_total:
            for ci, leg in order:
                if _drop_ok(categories[ci], leg, params):
                    categories[ci]["legs"] = [l for l in categories[ci]["legs"] if l is not leg]
                    log_swap(categories[ci], leg, None, "family",
                             "family %s at %.1f%% of non-family-slip legs (cap %.0f%%); no eligible replacement — slip ships short"
                             % (fam, m["max_family_share"] * 100, maxshare * 100))
                    done = True
                    break
        if done:
            continue
        report["unresolved"].append({
            "code": "CAP_UNRESOLVED", "cap": "family", "family": fam,
            "detail": "at %.1f%% of non-family-slip legs (cap %.0f%%); no swap can fix it%s"
                    % (m["max_family_share"] * 100, maxshare * 100,
                       " — the family is the whole scope" if scope_fam >= scope_total
                       else " and every holding slip is a lone leg with no replacement")})
        break

    report["after"] = measure(categories)
    report["projected_checks"] = budget["checks"]
    if budget["tripped"]:
        report["notes"].append({"code": "CAP_GUARD",
                                "detail": "projected-check budget (%d) exceeded; "
                                          "remaining swaps were rejected, board ships as-is"
                                          % MAX_PROJECTED_CHECKS})
    report["summary"] = (
        "exposure cap %s: fixtures max %d -> %d slips (cap %d); "
        "family max share %.1f%% -> %.1f%% (cap %.0f%%); "
        "%d swaps (%d fixture, %d family), %d unresolved"
        % (VERSION, before["max_fixture_slips"], report["after"]["max_fixture_slips"], maxf,
           before["max_family_share"] * 100, report["after"]["max_family_share"] * 100, maxshare * 100,
           len(report["swaps"]),
           sum(1 for s in report["swaps"] if s["cap"] == "fixture"),
           sum(1 for s in report["swaps"] if s["cap"] == "family"),
           len(report["unresolved"])))
    return denormalize_slips(categories, shape, slips, report["notes"]), report


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _reject_constant(name):
    # json.load accepts NaN/Infinity by default and json.dump re-emits
    # them as non-standard JSON; refuse them at load time instead.
    raise ValueError("non-finite number not allowed: %s" % name)


def _load_params(path):
    if not path:
        return _coerce_params(None)
    with open(path, "r", encoding="utf-8") as fh:
        raw = json.load(fh, parse_constant=_reject_constant)
    if not isinstance(raw, dict):
        raise ValueError("params file must contain a JSON object")
    return _coerce_params(raw)


def _atomic_write_json(path, obj):
    """Write JSON atomically: temp file in the same directory, fsync,
    rename. A crash mid-write never leaves a truncated file at the
    target path."""
    directory = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".exposure_cap_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, indent=1)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def main(argv):
    if len(argv) < 3 or "--help" in argv or "-h" in argv:
        print(__doc__.split("USAGE:")[1].strip() if "USAGE:" in __doc__ else __doc__)
        return 2
    slips_path, verdicts_path = argv[1], argv[2]
    params_path = None
    out_path = None
    report_path = None
    i = 3
    while i < len(argv):
        if argv[i] == "--params" and i + 1 < len(argv):
            params_path = argv[i + 1]
            i += 2
        elif argv[i] == "--out" and i + 1 < len(argv):
            out_path = argv[i + 1]
            i += 2
        elif argv[i] == "--report" and i + 1 < len(argv):
            report_path = argv[i + 1]
            i += 2
        else:
            print("unknown argument: %s" % argv[i], file=sys.stderr)
            return 2
    # --out/--report must never clobber the inputs (or each other): a
    # crashed or confused invocation must not destroy the board it read.
    seen = {}
    for label, path in (("slips", slips_path), ("verdicts", verdicts_path),
                        ("--out", out_path), ("--report", report_path)):
        if path is None:
            continue
        key = os.path.abspath(path)
        if key in seen:
            print("exposure_cap: %s path %s is the same file as %s; refusing to overwrite inputs"
                  % (label, path, seen[key]), file=sys.stderr)
            return 2
        seen[key] = label
    try:
        with open(slips_path, "r", encoding="utf-8") as fh:
            slips = json.load(fh, parse_constant=_reject_constant)
        with open(verdicts_path, "r", encoding="utf-8") as fh:
            verdicts = json.load(fh, parse_constant=_reject_constant)
        if isinstance(verdicts, dict):
            verdicts = verdicts.get("verdicts", [])
        params = _load_params(params_path)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print("exposure_cap: cannot load input: %s" % exc, file=sys.stderr)
        return 2
    try:
        new_slips, report = rebalance(slips, verdicts, params)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        print("exposure_cap: re-balance failed: %s: %s" % (type(exc).__name__, exc),
              file=sys.stderr)
        return 2
    try:
        if out_path:
            _atomic_write_json(out_path, new_slips)
        if report_path:
            _atomic_write_json(report_path, report)
    except OSError as exc:
        print("exposure_cap: cannot write output: %s" % exc, file=sys.stderr)
        return 2
    print(report.get("summary") or "exposure cap: done (no summary)")
    for item in report.get("unresolved", []):
        print("UNRESOLVED: %s" % item["detail"])
    # K1 (coordinator decision, 2 Dec 2026): a CAP_INPUT_ERROR — the board
    # was returned unchanged — is a loud failure (exit 2), not a quiet
    # success. The unchanged board + report are still written above, so
    # the evidence trail survives; the exit code stops the pipeline.
    if any(n.get("code") == "CAP_INPUT_ERROR"
           for n in report.get("notes", [])):
        print("exposure_cap: input error — board returned unchanged",
              file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))


# Audit B5/C5 (18 Dec 2026): per-fixture exposure counting. One
# definition for the overlap cap and the slips.json appearance list:
# a fixture appearance is one leg on one slip, whatever market the
# leg carries, so alternative legs cannot hide exposure.
# Peter decision, 23 Dec 2026 18:22 WAT: optional categories
# are exempt only from the three-appearance overlap cap.
# Lottery and Singles Basket keep their existing exemption.
OVERLAP_EXEMPT = frozenset({
    "three_odds_enhanced", "halves_10", "value_picks",
    "clean_sheet", "ev_plus_six", "xg_10", "nonsenior",
    "overnight", "lottery_ticket", "singles_basket"})
DEFAULT_CAP = 3


def fixture_appearances(built):
    """{eventId(str): [slip names in build order]} over every slip,
    Lottery and Overnight included: the printed appearance list."""
    apps = {}
    for name, info in (built or {}).items():
        for leg in (info or {}).get("legs") or []:
            eid = leg.get("eventId")
            if eid is None:
                continue
            apps.setdefault(str(eid), []).append(name)
    return apps


def appearance_counts(built, exempt=OVERLAP_EXEMPT):
    """{eventId(str): count} over non-exempt (clean) slips only."""
    counts = {}
    for name, info in (built or {}).items():
        if name in exempt:
            continue
        for leg in (info or {}).get("legs") or []:
            eid = leg.get("eventId")
            if eid is None:
                continue
            counts[str(eid)] = counts.get(str(eid), 0) + 1
    return counts


def over_cap_fixtures(built, cap=DEFAULT_CAP, exempt=OVERLAP_EXEMPT):
    """{eventId: count} for fixtures over the clean-slip cap."""
    return {eid: n for eid, n in appearance_counts(built, exempt).items()
            if n > cap}
