"""Plausibility quarantine for rate fields + head-to-head as a match list.

D-25 (ORACLE vs G.O.A.T. decisions report; ORACLE-AUDIT.md section 6
item 6, A6 item 19; 30 Nov audit Issues 4-5).

Why this exists
---------------
The 30 Nov audit found a corrupted head-to-head average of 11 goals
per game driving the number-one pick of the day (AFC Chindia
Targoviste v SCM Ramnicu Valcea, "Both Halves Under 1.5 -- No" @ 1.22,
justified by "Head to head averages 11 goals, winning 100% of
meetings"). Latina v Grosseto was shown at 5 goals/game and
Carshalton v Whyteleafe at a 100% H2H win rate. H2H was a fixed
"8 meetings" default appearing 118 times, it moved expected totals by
up to ~23% (Septemvri Sofia v Levski 2.15 -> 2.64), and no dates were
shown. There was no plausibility gate between ingestion and modelling.

Rules enforced here
-------------------
1. Per-competition bounds on every rate field. A field outside its
   bounds is QUARANTINED, never silently used: the fixture's data tier
   drops (thin_data) until the field is cleared, and the rate falls
   back to the league mean exactly like a missing rate.
2. Head-to-head is stored as a LIST OF MATCHES (dates, scores, and
   competition ids) so the average can always be recomputed from the
   list. A pre-aggregated average is never trusted on its own.
3. H2H moves the expected total by AT MOST 10%, only from
   same-competition meetings within 36 months, minimum 3 meetings.
   Fewer than 3 qualifying meetings, or meetings older than 36 months,
   or meetings from another competition move the total by zero.

Bounds (documented, deliberately generous -- they catch corruption,
not legitimate outliers)
---------------------------------------------------------------
Goals-family rates (goals for/against, xG, H2H average): the hard cap
is 6.0 goals per game in any senior league, or twice the league mean
total, whichever is larger. A team-season goals average above 6.0 has
no precedent in a senior league; 11.0 is a sum read as an average, a
cross-competition mix, or a corrupt feed.
Count-family rates are capped at per-game values no team reaches over
a season: corners 15 (league mean per team ~4.75), cards 10 (~2.1),
shots 40 (~12.5), fouls 35 (~11.5), offsides 12 (~2.0).
All rates have a floor of 0.0 (a negative rate is impossible).

This module is pure (stdlib only) and import-safe: it must work when
imported by story_selector.py, enrich_v2.py, and the tests, and when
the scripts run from a run-folder copy that does not have this file
beside it (callers guard the import and fall back).
"""

import calendar
import math
from datetime import datetime, timezone

# --- D-25 constants ------------------------------------------------------
H2H_MIN_MEETINGS = 3            # minimum qualifying meetings to move the total
H2H_WINDOW_MONTHS = 36          # only meetings within 36 months count
# 36 months approximated as 1096 days (3 years incl. one leap day).
H2H_WINDOW_SECONDS = 1096 * 86400
H2H_MAX_MOVE = 0.10             # H2H may move the expected total by at most 10%
GOALS_RATE_HARD_CAP = 6.0       # goals per game: no senior-league precedent above
LEAGUE_MEAN_TOTAL_DEFAULT = 2.65  # typical league mean total goals (LEAGUE_DEFAULTS)

# Count-family impossibility caps: (field, upper bound). League means in
# parens are LEAGUE_DEFAULTS per-team values; the caps sit ~3x the mean.
COUNT_RATE_BOUNDS = {
    "corners_pg": 15.0,   # mean ~4.75 per team per game
    "cards_pg": 10.0,     # mean ~2.1
    "shots_pg": 40.0,     # mean ~12.5
    "fouls_pg": 35.0,     # mean ~11.5
    "offsides_pg": 12.0,  # mean ~2.0
}

# Goals-family field names, all checked against goals_bound().
GOALS_RATE_FIELDS = (
    "goals_for_pg",
    "goals_against_pg",
    "xg_pg",
    "xg_conceded_pg",
    "h2h_avg_goals",
)


def goals_bound(league_mean_total=None):
    """(lo, hi) for a goals-family rate.

    hi = max(6.0, 2x league mean total). With the default league mean
    total of 2.65 the cap is 6.0; in a high-scoring league (mean total
    3.5) it rises to 7.0 so a genuine outlier is not quarantined.
    """
    mean = league_mean_total
    if mean is None or not isinstance(mean, (int, float)) or math.isnan(mean):
        mean = LEAGUE_MEAN_TOTAL_DEFAULT
    return (0.0, max(GOALS_RATE_HARD_CAP, 2.0 * float(mean)))


def check_rate(field, value, league_mean_total=None):
    """Check one rate field against its plausibility bound.

    Returns (ok, reason): ok True means the value may be used (or it
    is missing -- a missing value is not a corrupt value; the caller
    handles missing with its own fallback). ok False means quarantine
    it: never use the value, drop the fixture's data tier, fall back
    to the league mean.
    """
    if value is None:
        return (True, None)
    try:
        v = float(value)
    except (TypeError, ValueError):
        return (False, "%s=%r is not a number" % (field, value))
    if math.isnan(v) or math.isinf(v):
        return (False, "%s=%r is not finite" % (field, value))
    if field in GOALS_RATE_FIELDS:
        lo, hi = goals_bound(league_mean_total)
    elif field in COUNT_RATE_BOUNDS:
        lo, hi = (0.0, COUNT_RATE_BOUNDS[field])
    else:
        # Unknown field: fail closed on the goals bound, which is the
        # strictest per-game bound in this module.
        lo, hi = goals_bound(league_mean_total)
    if v < lo or v > hi:
        return (False, "%s=%.3f outside [%s, %s]" % (field, v, lo, hi))
    return (True, None)


def apply_quarantine(feats, field, value, reason):
    """Record a quarantined field on the features dict (D-25).

    Sets feats["thin_data"] = True (the fixture's data tier drops
    until cleared), appends a human-readable thin_reason, and records
    the field under feats["quarantined_fields"] so a card can say
    exactly which field was quarantined and why. Returns the record.
    """
    rec = {"field": field, "value": value, "reason": reason}
    q = feats.setdefault("quarantined_fields", {})
    q[field] = rec
    feats["thin_data"] = True
    reasons = feats.setdefault("thin_reasons", [])
    text = "quarantined %s: %s" % (field, reason)
    if text not in reasons:
        reasons.append(text)
    return rec


def parse_kickoff_wat(text):
    """Parse a kickoff_wat string ("2026-12-02 20:00", WAT = UTC+1)
    into epoch seconds (UTC), or None if it cannot be parsed."""
    if not isinstance(text, str):
        return None
    try:
        dt = datetime.strptime(text.strip(), "%Y-%m-%d %H:%M")
    except ValueError:
        return None
    # WAT is UTC+1, so subtract one hour to get UTC.
    return calendar.timegm(dt.timetuple()) - 3600


def _num(value):
    """Best-effort float conversion; None for missing/non-numeric."""
    if value is None:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(v) else v


def _date_from_uts(uts):
    """Epoch seconds -> "YYYY-MM-DD" (UTC), or None."""
    if uts is None:
        return None
    try:
        return datetime.fromtimestamp(int(uts), tz=timezone.utc).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _uts_from_date(text):
    """Gismo date "DD/MM/YY" -> epoch seconds at noon UTC, or None."""
    if not isinstance(text, str):
        return None
    try:
        dt = datetime.strptime(text.strip(), "%d/%m/%y")
    except ValueError:
        return None
    return calendar.timegm((dt.year, dt.month, dt.day, 12, 0, 0, 0, 0, 0))


def _meeting_record(m):
    """Normalise one past-meeting dict to the D-25 match-list record.

    Returns None for a meeting that was not played (no full-time
    score) or has no usable score. Accepts both the gismo versusrecent
    shape (periods.ft, result, time, _tid/_utid, teams) and the flat
    legacy shape ({"total_goals": N} with optional date/competition).
    """
    if not isinstance(m, dict):
        return None
    ft = m.get("periods") or {}
    if isinstance(ft, dict):
        ft = ft.get("ft") or {}
    home_g = _num(ft.get("home")) if isinstance(ft, dict) else None
    away_g = _num(ft.get("away")) if isinstance(ft, dict) else None
    if home_g is None or away_g is None:
        # Flat legacy shape: only a total, no score split.
        total = _num(m.get("total_goals", m.get("goals")))
        if total is None:
            return None
        home_g, away_g = None, None
    else:
        total = home_g + away_g
    time_d = m.get("time") or {}
    uts = _num(time_d.get("uts")) if isinstance(time_d, dict) else None
    if uts is None:
        uts = _uts_from_date(time_d.get("date")) if isinstance(time_d, dict) else None
    date = _date_from_uts(uts)
    teams = m.get("teams") or {}
    home_uid = away_uid = None
    if isinstance(teams, dict):
        home_uid = (teams.get("home") or {}).get("uid")
        away_uid = (teams.get("away") or {}).get("uid")
    return {
        "match_id": m.get("_id"),
        "kickoff_uts": int(uts) if uts is not None else None,
        "date": date,
        "competition_tid": m.get("_tid"),
        "competition_utid": m.get("_utid"),
        "home_goals": home_g,
        "away_goals": away_g,
        "total_goals": total,
        "home_uid": home_uid,
        "away_uid": away_uid,
    }


def fixture_kickoff_uts(event, raw):
    """Epoch seconds of the fixture's kickoff, for the H2H window test.

    Prefers the event's kickoff_wat; falls back to the upcoming-match
    entry in a gismo envelope that matches the event id.
    """
    uts = parse_kickoff_wat((event or {}).get("kickoff_wat"))
    if uts is not None:
        return uts
    env = _envelope_data(raw)
    if env:
        for up in env.get("upcomingmatches") or []:
            if isinstance(up, dict) and _num((up.get("time") or {}).get("uts")) is not None:
                return int(_num((up.get("time") or {}).get("uts")))
    return None


def fixture_competition_ids(event, raw):
    """(tids, utids) identifying the fixture's competition.

    Taken from the upcoming-match entry in a gismo envelope that
    matches the event id, plus every tournament key in the envelope
    (a season tournament _tid is one instance of a competition _utid;
    a meeting qualifies if EITHER id matches). Returns two sets,
    possibly empty (no envelope -> no competition identity -> no
    meeting can be verified as same-competition).
    """
    tids, utids = set(), set()
    env = _envelope_data(raw)
    if not env:
        return tids, utids
    event_num = None
    try:
        event_num = int(str((event or {}).get("eventId", "")).split(":")[-1])
    except (TypeError, ValueError):
        event_num = None
    upcoming = env.get("upcomingmatches") or []
    chosen = None
    for up in upcoming:
        if isinstance(up, dict) and event_num is not None and up.get("_id") == event_num:
            chosen = up
            break
    if chosen is None and upcoming:
        chosen = upcoming[0] if isinstance(upcoming[0], dict) else None
    if chosen is not None:
        if chosen.get("_tid") is not None:
            tids.add(chosen["_tid"])
        if chosen.get("_utid") is not None:
            utids.add(chosen["_utid"])
    for key in (env.get("tournaments") or {}):
        try:
            tids.add(int(key))
        except (TypeError, ValueError):
            pass
    return tids, utids


def _envelope_data(raw):
    """The data dict of a gismo stats_team_versusrecent envelope, or None.

    The production shape is a 1-element list [{"event": ..., "data": {...}}];
    a bare dict with a "data" key and a bare data dict are also accepted.
    """
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict) and isinstance(item.get("data"), dict):
                return item["data"]
        return None
    if isinstance(raw, dict):
        if isinstance(raw.get("data"), dict):
            return raw["data"]
        if isinstance(raw.get("matches"), list):
            return raw
    return None


def distill_h2h(raw, kickoff_uts=None, competition_ids=None):
    """Normalise raw H2H into (all_matches, qualifying_matches, info).

    all_matches: every played past meeting as a D-25 record (dates,
    scores, competition ids) -- the audit record the average is
    recomputed from. qualifying_matches: the subset that may move the
    expected total -- same competition (tid or utid match) AND played
    within 36 months before kickoff. A meeting with no date or no
    competition id cannot be verified and never qualifies (fail closed).
    """
    env = _envelope_data(raw)
    matches_raw = []
    if env is not None:
        matches_raw = env.get("matches") or []
    elif isinstance(raw, list):
        matches_raw = raw
    all_matches = []
    for m in matches_raw:
        rec = _meeting_record(m)
        if rec is not None:
            all_matches.append(rec)
    tids, utids = (set(), set())
    if competition_ids is not None:
        tids, utids = competition_ids
    qualifying = []
    for rec in all_matches:
        if kickoff_uts is None:
            continue
        if rec["kickoff_uts"] is None:
            continue
        if rec["kickoff_uts"] > kickoff_uts:
            continue  # a meeting after kickoff is not a past meeting
        if kickoff_uts - rec["kickoff_uts"] > H2H_WINDOW_SECONDS:
            continue  # older than 36 months
        tid_ok = rec["competition_tid"] is not None and rec["competition_tid"] in tids
        utid_ok = rec["competition_utid"] is not None and rec["competition_utid"] in utids
        if tid_ok or utid_ok:
            qualifying.append(rec)
    most_recent = max((r["kickoff_uts"] for r in all_matches
                       if r["kickoff_uts"] is not None), default=None)
    info = {
        "meetings_total": len(all_matches),
        "meetings_qualifying": len(qualifying),
        "most_recent_uts": most_recent,
        "most_recent_date": _date_from_uts(most_recent),
        "kickoff_uts": kickoff_uts,
    }
    return all_matches, qualifying, info


def h2h_average(matches):
    """Mean total goals of a match list, recomputed from the list.

    Returns None when the list is empty or carries no totals. The
    average is never stored on its own: any consumer that needs it
    calls this on the list, so a corrupted average cannot survive
    without the meetings behind it.
    """
    vals = []
    for m in matches or []:
        if isinstance(m, dict):
            v = _num(m.get("total_goals"))
            if v is not None:
                vals.append(v)
    if not vals:
        return None
    return sum(vals) / len(vals)


def most_recent_date(matches):
    """Date ("YYYY-MM-DD") of the most recent meeting in a list, or None."""
    uts = [m["kickoff_uts"] for m in matches or []
           if isinstance(m, dict) and m.get("kickoff_uts") is not None]
    return _date_from_uts(max(uts)) if uts else None
