"""Harvest saves and throw-ins outcomes already parsed by the engine.

Purpose: lane 4446 slice 1. The history flows through enrich_v2 and
livescore_phaseb and is then dropped at aggregation, so no scored legs
exist for either family and no variance ratio can be measured. This
module reads the existing per-match and per-player rows, deduplicates
by match identity, honours excluded_families, keeps missing as
missing, and prints coverage counts plus identity check rates.

Pure functions only. Nothing here fetches, prices, estimates a ratio,
moves a register stage, or mutates its input. Scopes stay separate
and are never pooled: throw-ins match total with home and away beside
it, saves team and match total here, player saves in its own entry
point. A missing count stays None, never zero, because a zero the
feed never gave would price a spread nobody measured.
"""

_FAMILIES = ("saves", "throw_ins")
_SCOPES = ("home", "away", "total")


def _count(value):
    """Return a non-negative count as float, else None for missing.

    Booleans, text, negative and non-finite values are missing by
    name of the caller, never coerced into a number.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value < 0 or value != value or value in (float("inf"), float("-inf")):
        return None
    return float(value)


def _blank_coverage():
    cov = {fam: {scope: {"present": 0, "missing": 0} for scope in _SCOPES}
           for fam in _FAMILIES}
    cov["missing"] = {fam: {scope: 0 for scope in _SCOPES} for fam in _FAMILIES}
    cov["suspect_excluded"] = {fam: 0 for fam in _FAMILIES}
    cov["duplicate_rows"] = 0
    cov["simulated_excluded"] = 0
    cov["simulated_kept"] = 0
    cov["by_league"] = {}
    cov["by_day"] = {}
    return cov


def harvest_match_rows(rows, saves_identity_bound_rate=None):
    """Harvest per-match team rows into one record per match.

    Inputs: rows in the shape team_rates emits, one row per team per
    match, carrying match_id, team_side, excluded_families and the
    saves and throw_ins for and against counts. Optional league, day,
    simulated, goals_conceded_for, shots_on_target_against and
    throw_ins_total_feed feed coverage and identity checks.
    saves_identity_bound_rate is the caller bound past which the
    saves identity mismatch rate stops measurement by name. Lane 4446
    bound the stop and named no number, so none is invented here.
    Output: matches plus coverage counts per family, scope, league
    and day, plus identity check rates. Failure behaviour: malformed
    rows are counted and skipped by name, never raised on, and a
    missing count stays None in the record.
    """
    cov = _blank_coverage()
    matches = {}
    order = []
    seen_sides = set()
    saves_checked = saves_mismatched = 0
    throw_checked = throw_disagreed = 0
    for row in rows or []:
        if not isinstance(row, dict) or row.get("match_id") is None:
            continue
        if row.get("simulated"):
            cov["simulated_excluded"] += 1
            continue
        match_id = row["match_id"]
        side = row.get("team_side")
        if side not in ("home", "away"):
            continue
        if (match_id, side) in seen_sides:
            cov["duplicate_rows"] += 1
            continue
        seen_sides.add((match_id, side))
        if match_id not in matches:
            matches[match_id] = {
                "match_id": match_id,
                "league": row.get("league"),
                "day": row.get("day"),
                "saves": {"home": None, "away": None, "total": None},
                "throw_ins": {"home": None, "away": None, "total": None},
                "excluded": {},
            }
            order.append(match_id)
        match = matches[match_id]
        excluded = row.get("excluded_families") or []
        other = "away" if side == "home" else "home"
        for fam in _FAMILIES:
            if fam in excluded:
                # Suspect is a match level verdict on the family, so
                # neither side may read a value from this match.
                if fam not in match["excluded"]:
                    match["excluded"][fam] = "suspect_excluded"
                    cov["suspect_excluded"][fam] += 1
                    match[fam]["home"] = None
                    match[fam]["away"] = None
                continue
            if fam in match["excluded"]:
                continue
            # One team row carries for and against, so it fills both
            # sides. First value wins, a later row never overwrites.
            if match[fam][side] is None:
                match[fam][side] = _count(row.get(fam + "_for"))
            if match[fam][other] is None:
                match[fam][other] = _count(row.get(fam + "_against"))
        # Saves identity, per team side: saves plus goals conceded
        # against opponent shots on target faced.
        saves = _count(row.get("saves_for")) if "saves" not in excluded else None
        conceded = _count(row.get("goals_conceded_for"))
        faced = _count(row.get("shots_on_target_against"))
        if saves is not None and conceded is not None and faced is not None:
            saves_checked += 1
            if saves + conceded != faced:
                saves_mismatched += 1
    for match_id in order:
        match = matches[match_id]
        for fam in _FAMILIES:
            home, away = match[fam]["home"], match[fam]["away"]
            if home is not None and away is not None:
                match[fam]["total"] = home + away
            for scope in _SCOPES:
                if match[fam][scope] is None:
                    cov[fam][scope]["missing"] += 1
                    cov["missing"][fam][scope] += 1
                else:
                    cov[fam][scope]["present"] += 1
        for key, bucket in (("league", "by_league"), ("day", "by_day")):
            name = match.get(key)
            if name is not None:
                entry = cov[bucket].setdefault(name, {"matches": 0})
                entry["matches"] += 1
    # Throw-ins identity needs the feed total beside the formed total,
    # so it reads the first row per match that carried one.
    feed_totals = {}
    for row in rows or []:
        if isinstance(row, dict) and row.get("match_id") in matches:
            total = _count(row.get("throw_ins_total_feed"))
            if total is not None and row["match_id"] not in feed_totals:
                feed_totals[row["match_id"]] = total
    for match_id, feed_total in feed_totals.items():
        formed = matches[match_id]["throw_ins"]["total"]
        if formed is not None:
            throw_checked += 1
            if formed != feed_total:
                throw_disagreed += 1
    rate = (saves_mismatched / saves_checked) if saves_checked else None
    stopped = bool(rate is not None and saves_identity_bound_rate is not None
                   and rate > saves_identity_bound_rate)
    return {
        "matches": [matches[m] for m in order],
        "coverage": cov,
        "identity": {
            "saves": {
                "checked": saves_checked,
                "mismatched": saves_mismatched,
                "mismatch_rate": rate,
                "bound_rate": saves_identity_bound_rate,
                "measurement_stopped": stopped,
                "stop_reason": ("saves_identity_mismatch_past_bound"
                                if stopped else None),
            },
            "throw_ins": {
                "checked": throw_checked,
                "disagreed": throw_disagreed,
            },
        },
    }


def harvest_player_saves(rows):
    """Harvest per-player saves rows into the primary keeper sample.

    Inputs: rows in the shape livescore_phaseb parses, carrying
    match_id, player, team_side, saves, minutes and starting, plus
    optional replaced, league and day. Output: primary rows for
    starting keepers who finished, plus coverage with every exclusion
    counted by name. Failure behaviour: a row without minutes or a
    starting flag, a non-starter, a keeper replaced mid-match and a
    missing saves count are each excluded by name, never treated as
    a full match and never read as zero.
    """
    primary = []
    excluded = {"minutes_missing": 0, "starting_flag_missing": 0,
                "not_starting": 0, "keeper_replaced": 0,
                "saves_missing": 0}
    by_league, by_day = {}, {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        if row.get("starting") is None:
            excluded["starting_flag_missing"] += 1
            continue
        if not row.get("starting"):
            excluded["not_starting"] += 1
            continue
        if _count(row.get("minutes")) is None:
            excluded["minutes_missing"] += 1
            continue
        if row.get("replaced"):
            excluded["keeper_replaced"] += 1
            continue
        saves = _count(row.get("saves"))
        if saves is None:
            excluded["saves_missing"] += 1
            continue
        primary.append({
            "match_id": row.get("match_id"),
            "player": row.get("player"),
            "team_side": row.get("team_side"),
            "saves": saves,
            "minutes": _count(row.get("minutes")),
            "league": row.get("league"),
            "day": row.get("day"),
        })
        for key, bucket in (("league", by_league), ("day", by_day)):
            name = row.get(key)
            if name is not None:
                entry = bucket.setdefault(name, {"primary": 0})
                entry["primary"] += 1
    return {
        "primary": primary,
        "coverage": {
            "primary": len(primary),
            "excluded": excluded,
            "by_league": by_league,
            "by_day": by_day,
        },
    }
