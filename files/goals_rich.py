#!/usr/bin/env python3
"""F-352 goals-rich league prioritisation (Peter 12 + 15 Dec 2026).

three_odds / goal_rush are priority-first (15 Dec): registry Tier A,
then Tier B / measured goals-rich, then measured-ok or strong-fixture
evidence, then unmeasured leagues, then measured-low leagues last.
Unmeasured/low legs fill only after every priority leg, with the
reason stamped on the leg. Tier A/B also get earlier enrichment and
a small ranking-only bonus in three_odds / top_5.
The bonus never changes confidence, probability, edge, EV, story or
eligibility, and applies only inside the leg's C-plus penalty tier
(clean legs still rank before labelled legs), so it cannot rescue a
gated/labelled leg past a clean one. Live: slips_config
global.goals_rich has shadow=false and promoted_categories
[goal_rush], so the goals-rich order ships on Goal Rush. Paired
counterfactual rows are measurement only for the harm monitor.
kill_switch=true restores prior ranking.

League identity is canonical country+competition+seniority. Board
league strings are bare names, so ambiguous names (Bundesliga =
Germany/Austria, Premier League, Super League) resolve only with a
country hint on the leg; without one they get no bonus — never a
guess. Premier League 2 is non-senior and never bonused on senior
slips. Austrian Bundesliga is watch tier: no boost.
"""
import hashlib
import json
import os
import re

_HERE = os.path.dirname(os.path.abspath(__file__))
REGISTRY_PATH = os.path.join(_HERE, "league_goals_registry.json")

WEIGHTS = {"three_odds": {"A": 1.50, "B": 0.75},
           "top_5": {"A": 1.00, "B": 0.50},
           "steady_2": {"A": 1.50, "B": 0.75},
           "value_picks": {"A": 1.00, "B": 0.50},
           "goal_rush": {"A": 1.50, "B": 0.75}}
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
    """Dynamic tier from shrunk metrics (refresh-time recomputation).

    Stored registry tiers stay authoritative for the frozen board
    version; the weekly refresh rewrites them from this function
    once three season rows exist (Premier League is Tier B in the
    approved plan at 2.75 and would read watch here until its
    rolling window is populated — flagged, not silently demoted)."""
    gpm, o25 = metrics.get("goals_per_match"), metrics.get("over25_pct")
    if gpm is None or o25 is None:
        return "watch"
    if gpm >= 3.00 and o25 >= 58:
        return "A"
    if gpm >= 2.80 and o25 >= 54:
        return "B"
    return "watch"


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
    if category in ("top_5", "value_picks") and not goals_aligned(leg):
        return 0.0
    return float(table.get(entry["tier"], 0.0))


def priority(leg, registry=None):
    """(class, label, reason) for three_odds/goal_rush ordering.

    0 registry Tier A, 1 Tier B or measured goals-rich league,
    2 measured-ok league or strong fixture evidence (market band A
    with book lambda >= 3.0), 3 unmeasured league (no sourced rate:
    deprioritised fill, never silently treated as goals-rich),
    4 measured-low league (watch tier or below the goals floor).
    Probability/EV/confidence are untouched; this only orders."""
    entry = resolve(leg, registry)
    if entry is not None and entry.get("seniority") == "senior":
        if entry["tier"] == "A":
            return 0, "tier_a", "priority goals-rich league Tier A"
        if entry["tier"] == "B":
            return 1, "tier_b", "priority goals-rich league Tier B"
        return 4, "measured_low", (
            "measured-low league (watch tier): fill only after "
            "priority, strong and unmeasured legs")
    status = str(leg.get("league_status") or "")
    mean = leg.get("league_mean_total")
    prior = leg.get("league_over15_prior")
    if status == "usable" and mean is not None and prior is not None:
        if mean >= 2.80 and prior >= 0.75:
            return 1, "measured_rich", "measured goals-rich league"
        if mean >= 2.60 and prior >= 0.70:
            return 2, "measured_ok", "measured league above goals floor"
        return 4, "measured_low", (
            "measured-low league: fill only after priority, strong "
            "and unmeasured legs")
    lam_book = leg.get("lam_book")
    if leg.get("market_band") == "A" and lam_book is not None \
            and lam_book >= 3.0:
        return 2, "strong_fixture", (
            "unmeasured league but strong fixture evidence "
            "(Over 2.5 band A, book lambda %.2f)" % lam_book)
    return 3, "unmeasured", (
        "unmeasured league (no sourced goals rate): deprioritised "
        "fill only after priority and strong legs")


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
        if category in ("three_odds", "steady_2"):
            # Live c_hat is percent (e.g. 92.5); bonus points are
            # percentage points. Fraction-scale c_hat is normalised.
            c = v.get("c_hat") or 0
            score = (c * 100.0 if 0 < c <= 1 else c) + pts
        else:
            score = (edge_fn(v) if edge_fn else 0) + pts
        pclass = priority(v, registry)[0] if category in (
            "three_odds", "steady_2", "goal_rush") else 0
        return (penalty_fn(v), pclass, -score, v.get("kickoff_wat") or "",
                str(v.get("eventId")))
    return sorted(legs, key=key)


def apply_league_cap(ranked, n, max_per_league=2, registry=None):
    """Take n with at most max_per_league per registry league;
    relax the cap rather than ship short when the pool runs out."""
    picked, deferred, counts = [], [], {}
    for v in ranked:
        if len(picked) >= n:
            break
        entry = resolve(v, registry)
        key = entry["key"] if entry else _norm(v.get("league"))
        if counts.get(key, 0) >= max_per_league:
            deferred.append(v)
            continue
        counts[key] = counts.get(key, 0) + 1
        picked.append(v)
    for v in deferred:  # relax: fill from deferred in rank order
        if len(picked) >= n:
            break
        picked.append(v)
    return picked


def enrichment_order(fixtures, registry=None):
    """Tier A first, Tier B second, rest after; stable within tier.
    Order/depth only — every fixture is still enriched/analysed."""
    rank = {"A": 0, "B": 1, "watch": 2, "non-senior": 3}

    def key(item):
        idx, fx = item
        entry = resolve(fx, registry)
        return (rank.get(entry["tier"], 2) if entry else 2, idx)
    return [fx for _i, fx in sorted(enumerate(fixtures), key=key)]


def rationale_line(category, leg, bonus_applied=False, registry=None):
    entry = resolve(leg, registry)
    if entry is None:
        return None
    m = entry["metrics"]
    o15 = ("%.1f%%" % m["over15_pct"]) if m["over15_pct"] else \
        "Not publicly available"
    sample = m["sample"] if m["sample"] else "Not publicly available"
    pts = bonus(category, leg, registry)
    effect = ("bonus +%g ranking pts applied" % pts if bonus_applied
              and pts else "no ranking bonus applied")
    return ("Goals-rich league: %s (%s) Tier %s, %.2f goals/match, "
            "Over 2.5 %.1f%%, Over 1.5 %s, sample %s; %s "
            "(ranking only, probability/EV unchanged)."
            % (entry["competition"], entry["country"], entry["tier"],
               m["goals_per_match"], m["over25_pct"], o15, sample,
               effect))
