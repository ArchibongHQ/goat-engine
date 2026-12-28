"""NE2 packet adapter: 2 Dec archive -> story_selector inputs.

The archived 2 Dec data does not carry the fd_row / last5 shapes
``build_features`` consumes (those are produced by the live pipeline's
acquisition step at run time). This adapter converts the archive files
into those shapes, so the NE2 live run over the 2 Dec board uses the
same enrichment the engine verdicts used. It is a staging/runner
helper, NOT part of the patched story_selector.py, and it invents no
data: every rate below names its archive source, and anything absent
stays absent (the selector's thin-data path then carries it).

Sources (all in ~/workspace/daily-runs/2026-12-02/):
  * events.json -- the event itself (odds inventory, stats, external).
  * football_data.json["blocks"][eventId] -- per-fixture football-data
    row: teams.{home,away}.season_rates (venue-split season rates,
    matches_home / matches_away) + base_rates + xg (consumed by build_features as the capped-weight
    football-data fallback when FotMob xG is absent).
  * enrichment_v2.json[eventId] -- non_goal_rates (last-5
    match_statistics aggregates + per-match sequences) and
    goal_timing_halves (10-match half goal averages), plus the nested
    "enrichment" block (squad_availability injuries, elo).

Adaptations:
  * fd_row: {"home": {...venue rates...}, "away": {...}} where each side
    carries goals_for_home/goals_against_home (or the away equivalents),
    "n" and "venue_n" = the side's venue matches, rest_days /
    matches_last_14d from the enrichment match_performance block.
    Uncovered fixtures (covered=false) get {} -- the selector then
    falls back to league means and flags thin_data.
  * last5: {"home": {...}, "away": {...}} with goals_for/goals_against
    from goal_timing_halves (1H + 2H averages over 10 matches -- the
    archive has no per-match last-5 GOALS series; the count series are
    last-5), counts from non_goal_rates aggregates (shots =
    on-target + off-target + blocked; cards = yellow + red), "n" =
    matches_with_data, and seq_<family> from the usable per-match
    sequences. Sides with no usable data get n=0 (league-mean path).
  * enrichment: {"injuries": {side: {top_scorer_out,
    missing_usual_starters, confirmed_missing}} (F-353),
    "previews": [...], "half_timeline": None, "livescore": {...}}.
    Previews pass through when the packet carries them (rows or a
    searched count; audit 14 Dec 2026 -- this adapter used to
    hard-code "previews": [], so the selector's news bonus could
    never fire, and it dropped the livescore blocks the same way);
    half-level RAW
    timelines are not in the archive either (goal_timing_halves is
    aggregated) -- both stay absent rather than invented. Consequence:
    raw_half_rates is None on this board and the halves probabilities
    come from the grid, exactly as on the shadow board.

D5/D6 (Phase 1, 3 Dec 2026):
  * Every shape this adapter returns carries "as_of" (ISO-8601 UTC):
    the fd_row / last5 / enrichment dicts are stamped at build time
    (callers should pass the packet build time; otherwise now). A
    feature without as_of is stale by definition (feature_discipline
    .require_as_of); see evidence_convention.md §"As-of timestamps".
  * pi_ratings: pi_block_for() builds the pi-ratings packet block
    (pi_ratings.py) for one event from a pre-computed ratings dict,
    and packets_with_pi_for() yields the 4-tuple plus the block.
    packets_for() is unchanged (4-tuple) so existing callers keep
    working; the pi block travels separately until the packet schema
    itself carries it.
"""
import json
import os
from datetime import datetime, timezone

from pi_ratings import pi_features_for_fixture


def _now_iso():
    return datetime.now(timezone.utc).isoformat()

RUN_DIR = os.path.expanduser(
    "~/workspace/daily-runs/2026-12-02")

COUNT_AGG_KEYS = {
    "corners": ("corners", "for_avg"),
    "shots": None,  # sum of three shot components, see _side_last5
    "fouls": ("fouls", "for_avg"),
    "offsides": ("offsides", "for_avg"),
    "cards": None,  # yellow + red, see _side_last5
}


def _num(x, default=None):
    try:
        if x is None:
            return default
        v = float(x)
        if v != v or v in (float("inf"), float("-inf")):
            return default
        return v
    except (TypeError, ValueError):
        return default


def fd_row_for(block, enr_entry=None, as_of=None):
    """football-data archive block -> build_features fd_row (or {})."""
    if not isinstance(block, dict) or not block.get("covered"):
        return {}
    teams = block.get("teams") or {}
    out = {}
    for side in ("home", "away"):
        sr = (teams.get(side) or {}).get("season_rates") or {}
        if not sr:
            continue
        venue_key = "matches_home" if side == "home" else "matches_away"
        n = int(_num(sr.get(venue_key), 0) or 0)
        if side == "home":
            blk = {"goals_for_home": sr.get("goals_for_home"),
                   "goals_against_home": sr.get("goals_against_home"),
                   "att_home": sr.get("goals_for_home"),
                   "def_home": sr.get("goals_against_home"),
                   "gf_home": sr.get("goals_for_home"),
                   "ga_home": sr.get("goals_against_home")}
        else:
            blk = {"goals_for_away": sr.get("goals_for_away"),
                   "goals_against_away": sr.get("goals_against_away"),
                   "att_away": sr.get("goals_for_away"),
                   "def_away": sr.get("goals_against_away"),
                   "gf_away": sr.get("goals_for_away"),
                   "ga_away": sr.get("goals_against_away")}
        blk["n"] = n
        blk["venue_n"] = n
        blk["matches"] = n
        # Rest / congestion from the enrichment match_performance block.
        mp = ((enr_entry or {}).get("enrichment") or {}).get(
            "match_performance") or {}
        side_mp = mp.get(side) or {}
        rest = (side_mp.get("rest_days") or {}).get("value")
        blk["rest_days"] = _num(rest)
        blk["matches_last_14d"] = None  # not in the archive; no guess
        out[side] = blk
    if out:
        # Carry the HxG/AxG block: build_features consumes it as the
        # football-data xG fallback. Dropping it here kept verdict
        # xg_kind at none even on covered fixtures.
        if isinstance(block.get("xg"), dict):
            out["xg"] = block["xg"]
        out["covered"] = True
        out["as_of"] = as_of or _now_iso()
    return out


def _agg_avg(side_rates, *keys):
    """Sum of one aggregate block's raw for rate over the given keys.

    Lane 4459 single shrink owner: the selector pricing chain must
    receive the RAW rate, so for_avg_raw wins and the enrichment
    shrunk for_avg is only a fallback when raw is absent. Other
    for_avg consumers keep the shrunk meaning under the old name.
    """
    tot, n = 0.0, 0
    for key in keys:
        blk = (side_rates or {}).get(key) or {}
        v = _num(blk.get("for_avg_raw"))
        if v is None:
            v = _num(blk.get("for_avg"))
        if v is not None:
            tot += v
            n += 1
    return tot if n else None


def _agg_n(side_rates, *keys):
    """Per-family sample size for an aggregate: the thinnest present
    component for_n, because the summed rate rests on it. None when
    no component carries a sample size."""
    ns = []
    for key in keys:
        blk = (side_rates or {}).get(key) or {}
        v = _num(blk.get("for_n"))
        if v is not None:
            ns.append(int(v))
    return min(ns) if ns else None


def _side_last5(side_rates, timing_side):
    """One side's non_goal_rates + goal_timing_halves -> last5 dict."""
    side_rates = side_rates or {}
    timing_side = timing_side or {}
    n = int(_num(side_rates.get("matches_with_data"), 0) or 0)
    goals_for = None
    goals_against = None
    if timing_side:
        gf1 = _num(timing_side.get("avg_1h_goals_for"))
        gf2 = _num(timing_side.get("avg_2h_goals_for"))
        ga1 = _num(timing_side.get("avg_1h_goals_against"))
        ga2 = _num(timing_side.get("avg_2h_goals_against"))
        if gf1 is not None and gf2 is not None:
            goals_for = gf1 + gf2
        if ga1 is not None and ga2 is not None:
            goals_against = ga1 + ga2
    per_match = [m for m in (side_rates.get("per_match") or [])
                 if isinstance(m, dict) and m.get("usable")]
    # Per-match sequences for the P2 serial-correlation diagnostic.
    # "shots" sequence = all goal attempts; "cards" = yellow + red.
    def _seq(*keys):
        vals = []
        for m in per_match:
            tot = 0.0
            ok = True
            for k in keys:
                v = _num(m.get(k))
                if v is None:
                    ok = False
                    break
                tot += v
            if ok:
                vals.append(tot)
        return vals or None
    out = {"n": n,
           "goals_for": goals_for, "goals_against": goals_against,
           "corners": _agg_avg(side_rates, "corners"),
           "shots": _agg_avg(side_rates, "shots_on_target",
                             "shots_off_target", "shots_blocked"),
           # --- Slice C (D18/D19): expose the components the selector
           # needs. "shots" above is the sum; the split must agree
           # with it when summed.
           "shots_on_target": _agg_avg(side_rates, "shots_on_target"),
           "shots_off_target": _agg_avg(side_rates, "shots_off_target"),
           "shots_blocked": _agg_avg(side_rates, "shots_blocked"),
           "red_cards": _agg_avg(side_rates, "red_cards"),
           # --- Slice C (D4/P6): average state mix, None until a
           # timeline feed exists. Shape when populated:
           # {"trailing_1": 0.30, "trailing_2plus": 0.10, "tied": 0.45,
           #  "leading_1": 0.10, "leading_2plus": 0.05,
           #  "man_down": 0.05, "man_up": 0.02}
           # (shares of minutes over the last-5 window; see
           # corners_model.state_factor_for_mix). The VALUE stays None
           # until the feed can supply it -- never 0.0, never invented.
           "state_mix": None,
           "fouls": _agg_avg(side_rates, "fouls"),
           "offsides": _agg_avg(side_rates, "offsides"),
           "cards": _agg_avg(side_rates, "yellow_cards", "red_cards"),
           # Per-family n (lane 4459): a family present in 2 of 5
           # usable matches enters claiming n=2, never the side n.
           "n_corners": _agg_n(side_rates, "corners"),
           "n_shots": _agg_n(side_rates, "shots_on_target",
                             "shots_off_target", "shots_blocked"),
           "n_fouls": _agg_n(side_rates, "fouls"),
           "n_offsides": _agg_n(side_rates, "offsides"),
           "n_cards": _agg_n(side_rates, "yellow_cards", "red_cards"),
           "seq_corners": _seq("corners_for"),
           "seq_shots": _seq("goal_attempts_for"),
           "seq_fouls": _seq("fouls_for"),
           "seq_offsides": _seq("offsides_for"),
           "seq_cards": _seq("yellow_cards_for", "red_cards_for")}
    return out


def last5_for(enr_entry, as_of=None):
    """enrichment_v2 entry -> build_features last5 (or {})."""
    if not isinstance(enr_entry, dict):
        return {}
    ngr = enr_entry.get("non_goal_rates") or {}
    gth = enr_entry.get("goal_timing_halves") or {}
    if not ngr and not gth:
        return {}
    return {"home": _side_last5(ngr.get("home"), gth.get("home")),
            "away": _side_last5(ngr.get("away"), gth.get("away")),
            "as_of": as_of or _now_iso()}


def enrichment_for(enr_entry, as_of=None):
    """enrichment_v2 entry -> build_features enrichment dict."""
    if not isinstance(enr_entry, dict):
        return {}
    nested = enr_entry.get("enrichment") or {}
    sa = nested.get("squad_availability") or {}
    # F-353 fix 3: story_selector consumes injuries as
    # {side: {top_scorer_out, missing_usual_starters}}; the adapter
    # used to pass a flat name list, so the availability factor was
    # shape-dead (always 1.0). Build the decision shape from the
    # confirmed gismo list (FotMob as fallback only, never summed --
    # sources overlap). missing_usual_starters counts confirmed
    # missing (missing flag set, not doubtful); usual-starter status
    # is not in the payload, so the count is confirmed absences and
    # the factor's own excess-beyond-first rule carries the caution.
    # top_scorer_out matches a confirmed-missing player against the
    # season top-scorers list by surname + first initial (payload
    # name formats differ: "Segal, Gabe" vs "Segal, Gabriel North").
    leaders = (((nested.get("season_leaders") or {}).get("top_scorers")
                or {}).get("value") or [])

    def _name_key(name):
        if not name:
            return None
        parts = [p.strip().lower() for p in str(name).replace(",", " ").split()
                 if p.strip()]
        if not parts:
            return None
        return (parts[0], parts[1][0] if len(parts) > 1 else "")

    leader_keys = {_name_key(l.get("name")) for l in leaders
                   if isinstance(l, dict)}
    leader_keys.discard(None)
    injuries = {}
    for side in ("home", "away"):
        blk = (sa.get(side) or {}).get("confirmed_injuries_gismo") or {}
        vals = blk.get("value")
        if not isinstance(vals, list):
            # Gismo list present-but-empty means nobody out: trust it.
            # FotMob only when gismo shape absent entirely.
            blk = (sa.get(side) or {}).get("confirmed_injuries_fotmob") or {}
            vals = blk.get("value")
        vals = vals if isinstance(vals, list) else []
        # Normalise legacy bare-name rows to dicts.
        vals = [{"player": v} if isinstance(v, str) else v for v in vals]
        missing = [v for v in vals if isinstance(v, dict)
                   and v.get("missing") not in (0, False, "0")
                   and not v.get("doubtful")]
        # FotMob rows carry no missing flag: listed = injured there.
        if vals and all(v.get("missing") is None for v in vals
                        if isinstance(v, dict)):
            missing = [v for v in vals if isinstance(v, dict)]
        injuries[side] = {
            "top_scorer_out": any(
                _name_key(v.get("player")) in leader_keys for v in missing),
            # Cap: payload has no usual-starter flag; bound invented semantics.
            "missing_usual_starters": min(len(missing), 4),
            "confirmed_missing": [v.get("player") for v in missing],
        }
    # Slice C (D17): pass lineups through when a future enrichment
    # step populates them (no "lineups" key exists in the 2 Dec archive).
    lineups = enr_entry.get("lineups")  # or None
    # lineups pass through when present; a side without one falls back
    # to the gismo avg-squad (season-usual) formation distilled in
    # distill_additions / the tactical val cells, as an UNCONFIRMED
    # block (half prior in formation_input, provenance recorded).
    # Present-only: a side with no formation anywhere stays absent --
    # the selector's league-mean fallback then carries it, flagged.
    lineups = enr_entry.get("lineups")
    lineups = dict(lineups) if isinstance(lineups, dict) else {}
    _da_form = (enr_entry.get("distill_additions") or {}).get(
        "formation") or {}
    _tac = nested.get("tactical") or {}
    for side in ("home", "away"):
        blk = lineups.get(side)
        if isinstance(blk, dict) and blk.get("formation"):
            continue  # real lineups win over season-usual shape
        form = _da_form.get(side)
        if not form:
            cell = (_tac.get(side) or {}).get("formation") or {}
            form = cell.get("value") if isinstance(cell, dict) else None
        if form:
            lineups[side] = {
                "formation": form, "confirmed": False,
                "source": "sportradar gismo stats_team_averagesquad "
                          "(season-usual, unconfirmed)"}
    if not lineups:
        lineups = None
    # F-344 root fix: never strip acquired data. build_features reads
    # nested enrichment (match_performance splits, attacking/defensive
    # season rates), goal_timing_halves and non_goal_rates; dropping
    # them made 583/633 fixtures venue_n=0/thin despite data existing.
    # Audit 14 Dec 2026 (dead-data wiring): the same drop killed
    # livescore (fetched 107/107, selector never saw it) and previews
    # (hard-coded [] -- the news bonus could never fire). Both pass
    # through now, present-only: absent stays absent, never invented.
    # livescore_prep is trimmed to the referee-average coverage (the
    # season_topcards player list is large and unconsumed); phase-B
    # to squads/formation coverage. Referee averages themselves are
    # still pending upstream -- coverage travels so the selector can
    # label them, not invent them.
    _prep = enr_entry.get("livescore_prep") or {}
    _phaseb = enr_entry.get("livescore_phaseb") or {}
    _pv = enr_entry.get("previews") or nested.get("previews") or []
    _pv_n = enr_entry.get("previews_found")
    if _pv_n is None:
        _pv_n = nested.get("previews_found")
    return {"injuries": injuries,
            "previews": _pv if isinstance(_pv, list) else [],
            "previews_found": _pv_n,
            "preview_status": (enr_entry.get("preview_status")
                               or nested.get("preview_status")),
            "preview_note": (enr_entry.get("preview_note")
                             or nested.get("preview_note")),
            "half_timeline": None,
            "lineups": lineups, "enrichment": nested,
            "goal_timing_halves": enr_entry.get("goal_timing_halves"),
            "non_goal_rates": enr_entry.get("non_goal_rates"),
            "distill_additions": enr_entry.get("distill_additions"),
            "livescore": enr_entry.get("livescore"),
            "livescore_prep": {
                "status": _prep.get("status"),
                "referee_avg": _prep.get("referee_avg")},
            "livescore_phaseb": {
                "status": _phaseb.get("status"),
                "squads": _phaseb.get("squads"),
                "formation_vs_usual": _phaseb.get(
                    "formation_vs_usual")},
            "news": enr_entry.get("news"),
            "restored_endpoint_context": enr_entry.get(
                "restored_endpoint_context"),
            "restored_decision_signal": enr_entry.get(
                "restored_decision_signal"),
            "as_of": as_of or _now_iso()}


def _team_names(event):
    """Home/away team names from an event dict, or (None, None)."""
    if not isinstance(event, dict):
        return None, None
    home = (event.get("home") or event.get("homeTeam")
            or event.get("home_name") or event.get("home_team"))
    away = (event.get("away") or event.get("awayTeam")
            or event.get("away_name") or event.get("away_team"))
    if isinstance(home, dict):
        home = home.get("name")
    if isinstance(away, dict):
        away = away.get("name")
    return home, away


def pi_block_for(event, ratings, home_team=None, away_team=None, as_of=None):
    """Pi-ratings packet block (D5) for one event.

    ratings: dict from pi_ratings.ratings_from_results() built on
    results strictly before this fixture's kickoff. Team names come
    from the arguments, else from the event dict. Raises ValueError
    when the names cannot be resolved — a pi block for unknown teams
    is not built silently (an unknown team would get the league mean
    only through pi_features_for_fixture's explicit fresh-team path,
    which needs the name).
    """
    if home_team is None or away_team is None:
        eh, ea = _team_names(event)
        home_team = home_team or eh
        away_team = away_team or ea
    if not home_team or not away_team:
        raise ValueError("pi_block_for: cannot resolve team names from "
                         "event %r — pass home_team/away_team explicitly"
                         % (event,))
    return pi_features_for_fixture(ratings, home_team, away_team,
                                   as_of=as_of)


def load_archive(run_dir=RUN_DIR):
    """Load the 2 Dec archive files. Returns
    (events, fd_blocks, enrichment) with fd_blocks / enrichment keyed
    by eventId."""
    with open(os.path.join(run_dir, "events.json"),
              encoding="utf-8") as f:
        events = json.load(f)
    if isinstance(events, dict):
        events = events.get("events", [])
    with open(os.path.join(run_dir, "football_data.json"),
              encoding="utf-8") as f:
        fd_doc = json.load(f)
    fd_blocks = fd_doc.get("blocks") or {}
    with open(os.path.join(run_dir, "enrichment_v2.json"),
              encoding="utf-8") as f:
        enrichment = json.load(f)
    return events, fd_blocks, enrichment


def packets_for(run_dir=RUN_DIR, as_of=None):
    """Yield (event, fd_row, last5, enrichment) per 2 Dec fixture."""
    events, fd_blocks, enrichment = load_archive(run_dir)
    for event in events:
        eid = event.get("eventId")
        enr = enrichment.get(eid) if isinstance(enrichment, dict) else None
        yield (event, fd_row_for(fd_blocks.get(eid), enr, as_of=as_of),
               last5_for(enr, as_of=as_of),
               enrichment_for(enr, as_of=as_of))


def packets_with_pi_for(run_dir=RUN_DIR, ratings=None, as_of=None):
    """Yield (event, fd_row, last5, enrichment, pi_block) per fixture.

    ratings: dict from pi_ratings.ratings_from_results() on results
    strictly before the run's fixtures; None yields pi_block None
    (the block is absent, never invented). Team names are read from
    the event dict; fixtures whose names cannot be resolved yield
    pi_block None with the reason recorded on the enrichment dict
    under "pi_error" — the fixture still yields (a leg is NEVER
    removed for a missing enrichment block).
    """
    for event, fd_row, last5, enr in packets_for(run_dir, as_of=as_of):
        pi_block = None
        if ratings is not None:
            try:
                pi_block = pi_block_for(event, ratings, as_of=as_of)
            except ValueError as exc:
                enr["pi_error"] = str(exc)
        yield (event, fd_row, last5, enr, pi_block)
