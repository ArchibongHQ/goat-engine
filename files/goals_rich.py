"""Goal-rich league priority: Peter's named list, slip builder only.

Peter correction 24 Dec 2026 07:25 WAT. He gave a specific list of
goal-rich leagues and asked for it in the slip builder only. Nobody
asked for leagues to be demoted, moved to a watchlist, or ranked by
measured goals rates, and no league is demoted here. Before any
league could ever be demoted, online research on whether it is
goal-rich and Peter's approval would both be required; this module
makes no such decision.

Named Tier A: OBOS-ligaen, Eliteserien, Swiss Super League,
Bundesliga (Germany), MLS, Eerste Divisie, Eredivisie, Danish
Superliga. Named Tier B: 2. Bundesliga (Germany), A-League,
Premier League (England). Austrian Bundesliga is the named
no-boost exception and stays neutral, exactly like every other
league. Premier League 2 is non-senior under the standing
youth/reserve rule and gets no boost on senior slips.

Every other league is neutral fill: no measured-rich, measured-ok
or measured-low class, no exclusion, no watchlist, no ranking
penalty, no league cap and no quota. Priority changes slip-builder
ranking only. It never changes confidence, probability, edge, EV,
story or eligibility, never rescues a gated leg, and never orders
enrichment or analysis.

League identity is canonical country+competition+seniority. Bare
ambiguous names (Bundesliga, Premier League) resolve only with a
country hint; without one they are neutral, never a guess.
Simulated Reality fixtures are banned outright and are not in the
registry at all; see market_register.is_simulated_fixture.
"""
import hashlib
import json
import os
import re

_HERE = os.path.dirname(os.path.abspath(__file__))
REGISTRY_PATH = os.path.join(_HERE, "league_goals_registry.json")

WEIGHTS = {"three_odds": {"A": 1.50, "B": 0.75},
           "three_odds_enhanced": {"A": 1.50, "B": 0.75},
           "goal_rush": {"A": 1.50, "B": 0.75}}

# Peter's named list, by registry key. The registry holds exactly
# these plus the Austrian Bundesliga no-boost exception and
# Premier League 2 non-senior. A tier stored anywhere else earns
# nothing: priority and bonus check this set, so a future registry
# edit cannot quietly promote or demote a league Peter did not name.
NAMED_TIER_A = frozenset({
    "Norway|OBOS-ligaen|senior", "Norway|Eliteserien|senior",
    "Switzerland|Swiss Super League|senior",
    "Germany|Bundesliga|senior", "USA|Major League Soccer|senior",
    "Netherlands|Eerste Divisie|senior",
    "Netherlands|Eredivisie|senior",
    "Denmark|Danish Superliga|senior"})
NAMED_TIER_B = frozenset({
    "Germany|2. Bundesliga|senior",
    "Australia|A-League Men|senior",
    "England|Premier League|senior"})
GLOBAL_MEAN_GOALS = 2.70
SEASON_WEIGHTS = (0.5, 0.3, 0.2)
SHRINK_PSEUDO = 150.0  # pseudo-matches toward global mean

_cache = {}


def load_registry(path=None):
    path = path or REGISTRY_PATH
    if path not in _cache:
        with open(path, encoding="utf-8") as f:
            reg = json.load(f)
        expect = hashlib.sha256(json.dumps(
            reg["leagues"], sort_keys=True).encode()).hexdigest()[:16]
        reg["hash_ok"] = (expect == reg.get("hash"))
        _cache[path] = reg
    return _cache[path]


def _norm(s):
    return re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).strip()


def _country_hint(leg):
    for k in ("country", "country_name", "league_country"):
        if leg.get(k):
            return _norm(leg[k])
    cat = leg.get("category") or {}
    if isinstance(cat, dict) and cat.get("name"):
        return _norm(cat["name"])
    return None


def resolve(leg, registry=None):
    """Registry entry for a leg/fixture, or None (unknown/ambiguous)."""
    if not isinstance(leg, dict):
        return None
    reg = registry or load_registry()
    name = _norm(leg.get("league") or leg.get("competition"))
    if not name:
        return None
    matches = [e for e in reg["leagues"]
               if name in [_norm(a) for a in e["aliases"]]
               or name == _norm(e["competition"])]
    if not matches:
        return None
    if len(matches) == 1:
        # Bare names that exist in several countries (Premier League)
        # carry requires_country: no hint, no bonus, never a guess.
        if matches[0].get("requires_country"):
            hint = _country_hint(leg)
            if not hint or hint != _norm(matches[0]["country"]):
                return None
        return matches[0]
    hint = _country_hint(leg)
    if hint:
        for e in matches:
            if _norm(e["country"]) == hint:
                return e
    return None  # ambiguous bare name: no guess, no bonus


def dynamic_metrics(seasons):
    """Rolling weighted metrics, shrunk toward the global mean.

    seasons: newest first, each {goals_per_match, over25_pct, sample}.
    Weights 50/30/20 renormalised over present seasons; shrinkage by
    total sample against SHRINK_PSEUDO pseudo-matches at the global
    mean (unknown sample counts as one pseudo block, flagged)."""
    rows = [s for s in (seasons or []) if s.get("goals_per_match")]
    if not rows:
        return {"goals_per_match": None, "over25_pct": None,
                "sample": 0}
    weights = SEASON_WEIGHTS[:len(rows)]
    total_w = sum(weights)
    gpm = sum(w * r["goals_per_match"]
              for w, r in zip(weights, rows)) / total_w
    o25_rows = [(w, r) for w, r in zip(weights, rows)
                if r.get("over25_pct") is not None]
    o25 = (sum(w * r["over25_pct"] for w, r in o25_rows)
           / sum(w for w, _ in o25_rows)) if o25_rows else None
    sample = sum(r.get("sample") or 0 for r in rows)
    shrink_n = sample if sample else SHRINK_PSEUDO
    shrunk = ((gpm * shrink_n + GLOBAL_MEAN_GOALS * SHRINK_PSEUDO)
              / (shrink_n + SHRINK_PSEUDO)) if sample else gpm
    return {"goals_per_match": round(shrunk, 3),
            "over25_pct": round(o25, 1) if o25 is not None else None,
            "sample": sample}


def tier_for(metrics):
    """No tier is ever computed from measured rates.

    Peter named the goal-rich list himself. A measured goals rate
    must not promote, demote or watchlist any league, so refresh
    tooling gets "neutral" for every league it measures. Changing
    the named list is Peter's decision after online research on
    whether a league is goal-rich, never a code-side recomputation.
    """
    return "neutral"

_GOALS_FAMILIES = {"totals", "btts", "team_totals", "goal_bounds",
                   "result_and_totals"}


def goals_aligned(leg):
    """Top 5 bonus only for goals-aligned shipped markets."""
    fam = str(leg.get("market_family") or "").lower()
    market = str(leg.get("market") or "").lower()
    outcome = str(leg.get("outcome") or "").lower()
    if fam == "both_halves":
        return "under" in market and outcome.startswith("no")
    if fam in _GOALS_FAMILIES:
        if fam == "btts":
            return outcome.startswith("yes")
        return "over" in outcome or "over" in market
    return False


def bonus(category, leg, registry=None, weights=None):
    """Ranking-only bonus points for a leg in a category (0 if none)."""
    table = (weights or WEIGHTS).get(category)
    if not table:
        return 0.0
    entry = resolve(leg, registry)
    if entry is None or entry["seniority"] != "senior":
        return 0.0
    if str(leg.get("level") or "").lower() not in ("", "senior"):
        return 0.0
    if entry["key"] in NAMED_TIER_A:
        return float(table.get("A", 0.0))
    if entry["key"] in NAMED_TIER_B:
        return float(table.get("B", 0.0))
    return 0.0


def priority(leg, registry=None):
    """(class, label, reason) for slip-builder ordering only.

    0 Peter's named Tier A, 1 Peter's named Tier B, 2 neutral
    (every other league, including Austrian Bundesliga and any
    league anyone has measured: neutral means no boost and no
    penalty, never demoted, never watchlisted, never excluded),
    3 non-senior (Premier League 2; standing youth/reserve rule).
    Probability, EV, confidence and eligibility are untouched."""
    entry = resolve(leg, registry)
    if entry is not None:
        if entry.get("seniority") != "senior":
            return 3, "non_senior", (
                "non-senior competition: no goal-rich boost on "
                "senior slips")
        if entry["key"] in NAMED_TIER_A:
            return 0, "tier_a", (
                "Peter's named goal-rich league, Tier A")
        if entry["key"] in NAMED_TIER_B:
            return 1, "tier_b", (
                "Peter's named goal-rich league, Tier B")
    return 2, "neutral", (
        "neutral league: not on Peter's named goal-rich list, "
        "so no boost and no penalty")

def annotate(category, leg, registry=None, weights=None):
    """Stamp leg['goals_rich'] audit dict; returns bonus points."""
    entry = resolve(leg, registry)
    pts = bonus(category, leg, registry, weights)
    cls, label, reason = priority(leg, registry)
    audit = {"bonus_pts": pts, "priority_class": cls,
             "priority": label, "priority_reason": reason,
             "registry_version": (registry or load_registry())["version"]}
    if entry is not None:
        m = entry["metrics"]
        audit.update({
            "key": entry["key"], "tier": entry["tier"],
            "goals_per_match": m["goals_per_match"],
            "over25_pct": m["over25_pct"], "over15_pct": m["over15_pct"],
            "sample": m["sample"],
        })
    leg["goals_rich"] = audit
    return pts


def shadow_rank(category, legs, penalty_fn, edge_fn=None,
                registry=None, weights=None):
    """Penalty-tier-first ranking with the bonus inside the tier.

    top_5: edge + bonus. three_odds: c_hat (percent) + bonus
    percentage points. Deterministic: kickoff, then eventId."""
    def key(v):
        pts = bonus(category, v, registry, weights)
        if category in ("three_odds", "three_odds_enhanced"):
            # Live c_hat is percent (e.g. 92.5); bonus points are
            # percentage points. Fraction-scale c_hat is normalised.
            c = v.get("c_hat") or 0
            score = (c * 100.0 if 0 < c <= 1 else c) + pts
        else:
            score = (edge_fn(v) if edge_fn else 0) + pts
        pclass = priority(v, registry)[0] if category in (
            "three_odds", "three_odds_enhanced", "goal_rush") else 0
        return (penalty_fn(v), pclass, -score, v.get("kickoff_wat") or "",
                str(v.get("eventId")))
    return sorted(legs, key=key)


def enrichment_order(fixtures, registry=None):
    """Input order, unchanged.

    Peter's goal-rich list is for the slip builder only. It must
    never order enrichment or analysis, so this returns fixtures
    exactly as supplied. The function stays only so existing
    callers keep working without a registry effect."""
    return list(fixtures)

def rationale_line(category, leg, bonus_applied=False, registry=None):
    entry = resolve(leg, registry)
    if entry is None or entry["key"] not in (
            NAMED_TIER_A | NAMED_TIER_B):
        return None
    m = entry["metrics"]
    o15 = ("%.1f%%" % m["over15_pct"]) if m["over15_pct"] else \
        "Not publicly available"
    sample = m["sample"] if m["sample"] else "Not publicly available"
    pts = bonus(category, leg, registry)
    effect = ("bonus of %g ranking points applied" % pts if bonus_applied
              and pts else "no ranking bonus applied")
    return ("Peter's named goal-rich league: %s (%s) Tier %s, %.2f goals/match, "
            "Over 2.5 %.1f%%, Over 1.5 %s, sample %s; %s "
            "(ranking only, probability and expected value unchanged)."
            % (entry["competition"], entry["country"], entry["tier"],
               m["goals_per_match"], m["over25_pct"], o15, sample,
               effect))
