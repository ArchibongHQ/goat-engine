"""Oracle second-brain adapter over one frozen GOAT bucket.

The adapter translates the frozen bucket into the event shape the
Oracle stats-v1 method reads: one event, one ``odds.allMarkets`` list,
and one bounded features row built from the same bucket stats and the
same enrichment row. It never acquires fixtures, never reads the GOAT
verdict, and never invents a market, a price, or a statistic. A fact
that is not in the bucket is named as missing on the features row.

The standing direction fence is applied before ranking. Under and
GG-No legs are partitioned out first and can only be recorded as the
banned read that caused a pivot. They never enter the ranked pool.

Forced-pick tiers name how strong the Oracle read was. Arbiter must
always receive one Oracle pick, so a weak read still produces a pick,
but the tier says plainly whether that pick came from bucket scoring
rates, from bucket prices, from a league prior, or from the fair-price
pivot used when no allowed leg could be priced.
"""
from __future__ import annotations

import hashlib
import json
import math
import re

SCHEMA = "oracle-producer-adapter-v1"
SECRET_KEY = re.compile(
    r"(?i)(secret|token|password|api[_-]?key|cookie|credential|auth)")

FORCED_PICK_TIERS = {
    "tier_1_stats_grid": (
        "Tier 1, stats grid: bucket scoring rates priced the pick."),
    "tier_2_market_implied_grid": (
        "Tier 2, market implied grid: bucket prices fitted the "
        "expected goals because bucket scoring rates were missing."),
    "tier_3_league_prior_grid": (
        "Tier 3, league prior grid: neither bucket scoring rates nor "
        "a usable bucket price fit were present."),
    "tier_4_fair_price_pivot": (
        "Tier 4, fair price pivot: no allowed leg could be priced, "
        "so the best offered allowed leg stands at fair price."),
}


def _is_number(value):
    return (isinstance(value, (int, float))
            and not isinstance(value, bool) and math.isfinite(value))


def _number(value):
    return float(value) if _is_number(value) else None


def _get(node, *path):
    for part in path:
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def _first_number(*values):
    for value in values:
        number = _number(value)
        if number is not None:
            return number
    return None


def _rate(total, matches):
    total = _number(total)
    matches = _number(matches)
    if total is None or not matches:
        return None
    return total / matches


def _clean(value, depth=0):
    if depth > 5:
        return None
    if isinstance(value, dict):
        return {str(key): _clean(item, depth + 1)
                for key, item in list(value.items())[:60]
                if not SECRET_KEY.search(str(key))}
    if isinstance(value, list):
        return [_clean(item, depth + 1) for item in value[:60]]
    if isinstance(value, str):
        return value[:200]
    if _is_number(value) or isinstance(value, bool) or value is None:
        return value
    return str(value)[:200]


def build_oracle_event(fixture):
    """Return the Oracle event view of one frozen bucket fixture.

    Every raw market in the bucket appears once in ``allMarkets`` with
    its exact name, specifier, outcomes, and prices. The view is built
    on demand from the frozen fixture, so the bucket itself does not
    carry a second copy of every market.
    """
    markets = []
    outcome_count = 0
    for market in fixture.get("raw_markets") or []:
        outcomes = []
        for outcome in market.get("outcomes") or []:
            odds = _number(outcome.get("odds"))
            name = str(outcome.get("outcome") or "").strip()
            if not name or odds is None or odds <= 1.0:
                continue
            outcomes.append({"desc": name, "outcome": name, "odds": odds})
        if not outcomes:
            continue
        outcome_count += len(outcomes)
        markets.append({
            "name": str(market.get("market_name") or ""),
            "market_name": str(market.get("market_name") or ""),
            "specifier": str(market.get("specifier") or ""),
            "desc": str(market.get("desc") or "")[:160],
            "status": market.get("status"),
            "outcomes": outcomes,
        })
    event = {
        "schema": SCHEMA,
        "eventId": str(fixture.get("event_id") or ""),
        "home": fixture.get("home"),
        "away": fixture.get("away"),
        "league": fixture.get("league"),
        "kickoff": fixture.get("kickoff"),
        "odds": {"allMarkets": markets},
        "market_count": len(markets),
        "outcome_count": outcome_count,
        "invalid_markets": _clean(fixture.get("invalid_markets") or []),
    }
    canonical = json.dumps(event, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False, default=str)
    event["sha256"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return event


def _side_features(side, stats, enrichment):
    timing = _get(enrichment, "goal_timing", side) or {}
    halves = _get(enrichment, "goal_timing_halves", side) or {}
    non_goal = _get(enrichment, "non_goal_rates", side) or {}
    bands = _get(enrichment, "distill_additions",
                 "season_goals_bands", side) or {}
    direct = stats.get(side) if isinstance(stats.get(side), dict) else {}
    matches = _first_number(timing.get("matches_with_data"),
                            timing.get("matches_considered"),
                            halves.get("matches"), bands.get("matches"))
    goals_for = _first_number(
        direct.get("goals_for_home") if side == "home" else None,
        direct.get("goals_for_away") if side == "away" else None,
        direct.get("goals_for"), direct.get("xg_for"),
        _rate(timing.get("goals_scored_total"), matches),
        _rate(bands.get("scored_total"), bands.get("matches")))
    goals_against = _first_number(
        direct.get("goals_against_home") if side == "home" else None,
        direct.get("goals_against_away") if side == "away" else None,
        direct.get("goals_against"), direct.get("xg_against"),
        _rate(timing.get("goals_conceded_total"), matches),
        _rate(bands.get("conceded_total"), bands.get("matches")))
    row = {}
    if goals_for is not None:
        row["goals_for_%s" % side] = round(goals_for, 6)
        row["goals_for"] = round(goals_for, 6)
    if goals_against is not None:
        row["goals_against_%s" % side] = round(goals_against, 6)
        row["goals_against"] = round(goals_against, 6)
    corners_for = _first_number(
        direct.get("corners_for"),
        _get(non_goal, "corners", "for_avg"))
    corners_against = _first_number(
        direct.get("corners_against"),
        _get(non_goal, "corners", "against_avg"))
    if corners_for is not None:
        row["corners_for"] = round(corners_for, 6)
    if corners_against is not None:
        row["corners_against"] = round(corners_against, 6)
    for key, value in (
            ("avg_1h_goals_for", halves.get("avg_1h_goals_for")),
            ("avg_2h_goals_for", halves.get("avg_2h_goals_for")),
            ("avg_1h_goals_against", halves.get("avg_1h_goals_against")),
            ("avg_2h_goals_against", halves.get("avg_2h_goals_against")),
            ("elo", _get(enrichment, "enrichment", "elo", side, "value")),
            ("xg_for", direct.get("xg_for")),
            ("xg_against", direct.get("xg_against"))):
        number = _number(value)
        if number is not None:
            row[key] = round(number, 6)
    if matches:
        row["matches_with_data"] = matches
    return row


def oracle_features_row(event, enrichment=None):
    """Build one bounded Oracle features row from bucket data only.

    ``event`` is the raw bucket event before slimming. ``enrichment``
    is the matching enrichment_v2 row for the same event id, when the
    run produced one. Missing scoring rates stay missing and are
    named. They are never filled with an invented number.
    """
    event = event if isinstance(event, dict) else {}
    enrichment = enrichment if isinstance(enrichment, dict) else {}
    stats = event.get("stats") or event.get("feats") \
        or event.get("features") or {}
    if not isinstance(stats, dict):
        stats = {}
    home = _side_features("home", stats, enrichment)
    away = _side_features("away", stats, enrichment)
    row = {
        "schema": SCHEMA,
        "eventId": str(event.get("eventId") or event.get("event_id")
                       or enrichment.get("eventId") or ""),
        "home": home,
        "away": away,
        "source": ("enrichment_v2_and_bucket_stats" if enrichment
                   else "bucket_stats_only"),
        "enrichment_present": bool(enrichment),
    }
    for key in ("league_home_goals", "league_away_goals",
                "league_avg_home", "league_avg_away",
                "mu_home", "mu_away", "lambda_home", "lambda_away",
                "expected_goals_home", "expected_goals_away"):
        number = _number(stats.get(key))
        if number is not None:
            row[key] = number
    missing = []
    for side, side_row in (("home", home), ("away", away)):
        for field in ("goals_for", "goals_against"):
            if field not in side_row:
                missing.append("%s.%s" % (side, field))
    row["missing"] = missing
    row["scoring_rates_present"] = not missing
    return _clean(row)


def fence_partition(legs, is_banned):
    """Split offered legs into allowed and banned before ranking.

    The banned list is evidence for the pivot record only. Callers
    must rank the allowed list and must never rank the banned list.
    """
    allowed, banned = [], []
    for leg, odds in legs:
        if is_banned(leg):
            banned.append((leg, odds))
        else:
            allowed.append((leg, odds))
    return allowed, banned


def forced_pick_tier(lambda_source, priced_allowed_count):
    """Name the forced-pick tier for one Oracle card."""
    if not priced_allowed_count:
        tier = "tier_4_fair_price_pivot"
    elif lambda_source == "market_implied_fallback_named":
        tier = "tier_2_market_implied_grid"
    elif lambda_source == "league_prior_no_stats_no_market_fit":
        tier = "tier_3_league_prior_grid"
    else:
        tier = "tier_1_stats_grid"
    return {"tier": tier, "label": FORCED_PICK_TIERS[tier]}
