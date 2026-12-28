"""Lawful league-mean prior for one fixture, with a kickoff cutoff.

Purpose: build the season-mean prior that thin last-5 count rates shrink
toward, using only matches that kicked off strictly before the fixture
being priced. The run-wide pool this replaces had no cutoff, so a match
played after fixture A kickoff, fetched for later fixture B, entered
fixture A prior as future information. Suspect-zero family values were
also averaged in, denominators were never printed, and the global
fallback and missing-family cases were silent.

Inputs are plain match rows already fetched by enrichment. This module
does no I/O, reads no clock and invents no value: a family with no
lawful pool returns value None labelled prior_missing, and the caller
ships the raw rate with that label.
"""


def build_prior(rows, season_id, ko_uts, families, suspect=None,
                own_match_ids=None):
    """Per-family prior for one fixture.

    rows: iterable of dicts with match_id, season_id, uts (kickoff epoch
    seconds or None), and home and away dicts of family values.
    season_id: the fixture season; only rows in it form the season pool.
    ko_uts: fixture kickoff epoch seconds. Rows at or after it never
    enter any pool. Rows with missing or non-numeric uts never enter
    and are counted in missing_uts_rows.
    families: family names to price.
    suspect: optional dict match_id -> set of families excluded for that
    match (timeline contradicted a zero). Exclusion is per family.
    own_match_ids: optional iterable of the team own-window match ids.
    They stay in the pool; their overlap is counted and printed.

    Returns {family: {value, denominator, source, cutoff_uts,
    suspect_excluded, own_window_overlap, missing_uts_rows}} where
    source is season, global_fallback or prior_missing. Denominator is
    the count of team-side values averaged. Value is None only for
    prior_missing.
    """
    suspect = suspect or {}
    own = set(own_match_ids or ())
    season_rows = []
    global_rows = []
    missing_uts = 0
    for row in rows or ():
        if not isinstance(row, dict):
            continue
        uts = row.get("uts")
        if not isinstance(uts, (int, float)) or isinstance(uts, bool):
            missing_uts += 1
            continue
        if uts >= ko_uts:
            continue
        global_rows.append(row)
        if season_id is not None and row.get("season_id") == season_id:
            season_rows.append(row)

    def pool(pool_rows, fam):
        total = 0.0
        count = 0
        excluded = 0
        overlap = 0
        for row in pool_rows:
            if fam in (suspect.get(row.get("match_id")) or ()):
                excluded += 1
                continue
            contributed = False
            for side in ("home", "away"):
                v = (row.get(side) or {}).get(fam)
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    total += v
                    count += 1
                    contributed = True
            if contributed and row.get("match_id") in own:
                overlap += 1
        return total, count, excluded, overlap

    out = {}
    for fam in families:
        total, count, excluded, overlap = pool(season_rows, fam)
        source = "season"
        if count == 0:
            total, count, excluded, overlap = pool(global_rows, fam)
            source = "global_fallback"
        if count == 0:
            out[fam] = {"value": None, "denominator": 0,
                        "source": "prior_missing", "cutoff_uts": ko_uts,
                        "suspect_excluded": excluded,
                        "own_window_overlap": 0,
                        "missing_uts_rows": missing_uts}
        else:
            out[fam] = {"value": total / count, "denominator": count,
                        "source": source, "cutoff_uts": ko_uts,
                        "suspect_excluded": excluded,
                        "own_window_overlap": overlap,
                        "missing_uts_rows": missing_uts}
    return out


def season_average_as_of(as_of, ko_uts):
    """As-of stamp for one season-average fallback row.

    Purpose: a season average is only lawful for a fixture when the
    payload it came from was fetched strictly before kickoff. On a
    live run that holds. On a historical replay fetched after the
    board date, the average contains matches played after kickoff,
    so the row must carry its as-of date and consumers must refuse
    a stale one instead of pricing on leaked future matches.

    as_of: ISO timestamp string, epoch seconds, or None.
    ko_uts: fixture kickoff epoch seconds or None.

    Returns {as_of, as_of_uts, status} where status is
    before_kickoff, stale_at_or_after_kickoff, or as_of_unknown
    when either input is missing or unparseable. No date is
    invented and no clock is read.
    """
    uts = None
    if isinstance(as_of, (int, float)) and not isinstance(as_of, bool):
        uts = float(as_of)
    elif isinstance(as_of, str) and as_of.strip():
        text = as_of.strip()
        try:
            from datetime import datetime, timezone
            parsed = datetime.fromisoformat(
                text[:-1] + "+00:00" if text.endswith("Z") else text)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            uts = parsed.timestamp()
        except ValueError:
            uts = None
    if uts is None or not isinstance(ko_uts, (int, float)) \
            or isinstance(ko_uts, bool):
        return {"as_of": as_of, "as_of_uts": uts,
                "status": "as_of_unknown"}
    status = ("before_kickoff" if uts < ko_uts
              else "stale_at_or_after_kickoff")
    return {"as_of": as_of, "as_of_uts": uts, "status": status}
