"""Oracle native statistics from the same frozen bucket GOAT uses.

Peter doctrine, 20 Dec 2026: Oracle works the way it was imported,
with no modifications and nothing changed. The only work allowed
around Oracle is the joining work that makes it work with GOAT as a
whole. This module is joining work and nothing more.

The faithful Oracle import adapter feeds Oracle its native inputs
from the frozen bucket. Until now the bucket only carried those
inputs when a source event happened to carry them already, so on a
normal board Oracle honestly returned no pick for want of native
statistics. This module closes that gap at bucket build time. It
translates the statistics GOAT already acquired for the same
fixture, from the same Sportradar gismo documents GOAT reads, into
the native sidecar blocks Oracle as imported reads. Both engines
then read one frozen bucket built from one acquisition. Oracle is
not changed, its scoring is not changed, and no second acquisition
runs for Oracle alone.

Every translated block names its source document. A block the
acquired data cannot fill is named as missing in plain words and
left out. Nothing is invented to fill a gap: counts against a team
are not derived from counts for a team, expected goals are carried
only when the bucket already holds a real pair, and the
football-data row is carried only when the bucket already holds
one.

Pure standard library. No network, no booking, no stakes.
"""
from __future__ import annotations

import datetime as _dt

SCHEMA = "oracle-bucket-stats-v1"


def _d(value):
    return value if isinstance(value, dict) else {}


def _f(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number else None


def _doc_data(stats, key):
    """The data payload of one acquired gismo document, or empty."""
    doc = stats.get(key)
    if isinstance(doc, list) and doc:
        doc = doc[0]
    if isinstance(doc, dict):
        data = doc.get("data")
        return data if isinstance(data, dict) else doc
    return {}


def _uids(stats):
    ids = _d(stats.get("ids"))
    return ids.get("home_uid"), ids.get("away_uid")


def _kickoff_uts(event):
    for key in ("kickoff_uts", "kickoff_ts"):
        value = _f(event.get(key))
        if value:
            return value
    for key in ("kickoff_wat", "kickoff", "kickoff_utc", "start_time"):
        raw = event.get(key)
        if not raw:
            continue
        try:
            parsed = _dt.datetime.fromisoformat(
                str(raw).replace("Z", "+00:00"))
        except ValueError:
            continue
        if parsed.tzinfo is None:
            parsed = parsed.replace(
                tzinfo=_dt.timezone(_dt.timedelta(hours=1)))
        return parsed.timestamp()
    return None


def _played_rows(stats, uid, kickoff_uts):
    """One team played rows from the acquired season fixtures.

    Newest first, in Oracle native row shape. Only matches played
    before kickoff count, so no result from after the board was
    built can leak into Oracle. A match with no full time result is
    not a played row.
    """
    data = _doc_data(stats, "stats_season_fixtures")
    rows = []
    for match in data.get("matches") or []:
        if not isinstance(match, dict):
            continue
        teams = _d(match.get("teams"))
        home = _d(teams.get("home"))
        away = _d(teams.get("away"))
        if uid is None or uid not in (home.get("uid"), away.get("uid")):
            continue
        periods = _d(match.get("periods"))
        full = _d(periods.get("ft"))
        first = _d(periods.get("p1"))
        when = _d(match.get("time"))
        uts = _f(when.get("uts"))
        if kickoff_uts and uts and uts >= kickoff_uts:
            continue
        if _f(full.get("home")) is None or _f(full.get("away")) is None:
            continue
        at_home = home.get("uid") == uid
        rows.append({
            "venue": "home" if at_home else "away",
            "gf": _f(full.get("home" if at_home else "away")),
            "ga": _f(full.get("away" if at_home else "home")),
            "htGf": _f(first.get("home" if at_home else "away")),
            "htGa": _f(first.get("away" if at_home else "home")),
            "date": when.get("date"),
            "_uts": uts or 0,
        })
    rows.sort(key=lambda row: row["_uts"], reverse=True)
    for row in rows:
        row.pop("_uts", None)
    return rows


def _overunder_row(stats, uid):
    data = _doc_data(stats, "stats_season_overunder")
    return _d(_d(data.get("stats")).get(str(uid)))


def _unique_row(stats, uid):
    data = _doc_data(stats, "stats_season_uniqueteamstats")
    teams = _d(_d(data.get("stats")).get("uniqueteams"))
    return _d(teams.get(str(uid)))


def _table_row(stats, uid):
    data = _doc_data(stats, "stats_season_tables")
    for table in data.get("tables") or []:
        for row in _d(table).get("tablerows") or []:
            if _d(_d(row).get("team")).get("uid") == uid:
                return _d(row)
    return {}


def _share(rows, test):
    if not rows:
        return None
    return round(sum(1.0 for row in rows if test(row)) / len(rows), 4)


def _scoring_block(row, played):
    """Oracle scoringConceding block from the over-under document.

    The both teams scored share is counted from the same played
    rows Oracle receives, because the over-under document does not
    carry it. It is a count of acquired results, not an invention.
    """
    if not row and not played:
        return {}
    scored = _d(_d(row.get("goalsscored")).get("ft"))
    conceded = _d(_d(row.get("conceded")).get("ft"))
    matches = int(_f(row.get("matches")) or len(played) or 0)
    block = {"matches": matches}
    gf = _f(scored.get("average"))
    ga = _f(conceded.get("average"))
    if gf is None and played:
        gf = round(sum(r["gf"] for r in played) / len(played), 4)
    if ga is None and played:
        ga = round(sum(r["ga"] for r in played) / len(played), 4)
    if gf is not None:
        block["gf"] = block["goals_for"] = block["scored_avg"] = gf
    if ga is not None:
        block["ga"] = block["goals_against"] = block["conceded_avg"] = ga
    if matches:
        cleans = _f(conceded.get("cleansheets"))
        if cleans is not None:
            block["clean_sheet_rate"] = round(cleans / matches, 4)
        scored_in = _f(scored.get("atleastonegoal"))
        if scored_in is not None:
            block["failed_to_score_rate"] = round(
                1.0 - scored_in / matches, 4)
    btts = _share(played, lambda r: r["gf"] > 0 and r["ga"] > 0)
    if btts is not None:
        block["btts_rate"] = btts
    return block


def _overunder_block(row):
    total = _d(row.get("total"))
    full = _d(total.get("ft"))
    first = _d(total.get("p1"))
    block = {}
    for line, key in (("1.5", "over15_pct"), ("2.5", "over25_pct"),
                      ("3.5", "over35_pct")):
        value = _f(_d(full.get(line)).get("over"))
        if value is not None:
            block[key] = value
    value = _f(_d(first.get("0.5")).get("over"))
    if value is not None:
        block["ht_over05_pct"] = value
    return block


def _standings_block(row):
    if not row:
        return {}
    block = {
        "pos": row.get("pos"),
        "gf": _f(row.get("goalsForTotal")),
        "ga": _f(row.get("goalsAgainstTotal")),
        "played": _f(row.get("total")),
        "points": _f(row.get("pointsTotal")),
        "diff": _f(row.get("goalDiffTotal")),
        "venue": {
            "home": {"gf": _f(row.get("goalsForHome")),
                     "ga": _f(row.get("goalsAgainstHome")),
                     "played": _f(row.get("home")),
                     "points": _f(row.get("pointsHome"))},
            "away": {"gf": _f(row.get("goalsForAway")),
                     "ga": _f(row.get("goalsAgainstAway")),
                     "played": _f(row.get("away")),
                     "points": _f(row.get("pointsAway"))},
        },
    }
    return {k: v for k, v in block.items() if v is not None}


def _form_block(stats, side, table_row):
    data = _doc_data(stats, "form")
    team = _d(_d(data.get("teams")).get(side))
    letters = "".join(str(_d(item).get("type") or "")
                      for item in team.get("form") or [])
    block = {}
    if letters:
        block["form"] = letters
    if table_row.get("pos") is not None:
        block["position"] = table_row.get("pos")
    return block


def _counts_blocks(unique):
    """Counts for one team from the unique team statistics document.

    The document carries counts for the team only. Counts against
    the team are not in the acquired data, so they stay missing
    and are named as missing by the caller. They are never mirrored
    from the counts for the team.
    """
    def avg(key):
        return _f(_d(unique.get(key)).get("average"))

    matches = int(_f(_d(unique.get("matches")).get("total")) or 0)
    possession = {}
    if avg("shots_on_goal") is not None:
        possession["shots_on_target_avg"] = avg("shots_on_goal")
    if avg("shots_off_goal") is not None:
        possession["shots_off_target_avg"] = avg("shots_off_goal")
    if avg("shots_blocked") is not None:
        possession["shots_blocked_avg"] = avg("shots_blocked")
    disciplinary = {}
    if avg("yellow_cards") is not None:
        disciplinary["yellow_avg"] = avg("yellow_cards")
    if avg("red_cards") is not None:
        disciplinary["red_avg"] = avg("red_cards")
    corners = avg("corner_kicks")
    return possession, disciplinary, corners, matches


def _league_block(stats):
    """League per match averages Oracle reads from stats.league."""
    data = _doc_data(stats, "stats_season_overunder")
    totals = _d(_d(data.get("league")).get("totals"))
    scored = _d(totals.get("goalsscored"))
    block = {}
    full = _f(_d(scored.get("ft")).get("average"))
    first = _f(_d(scored.get("p1")).get("average"))
    if full:
        block["goals_ft_avg"] = full
    if first:
        block["goals_p1_avg"] = first
    home = _d(_d(data.get("league")).get("home"))
    away = _d(_d(data.get("league")).get("away"))
    home_avg = _f(_d(_d(home.get("goalsscored")).get("ft")).get("average"))
    away_avg = _f(_d(_d(away.get("goalsscored")).get("ft")).get("average"))
    if home_avg:
        block["home_goals_avg"] = home_avg
    if away_avg:
        block["away_goals_avg"] = away_avg
    unique_data = _doc_data(stats, "stats_season_uniqueteamstats")
    teams = _d(_d(unique_data.get("stats")).get("uniqueteams"))
    means = {}
    for key, source in (("corners_avg", ("corner_kicks",)),
                        ("sot_avg", ("shots_on_goal",)),
                        ("shots_avg", ("shots_on_goal", "shots_off_goal",
                                       "shots_blocked")),
                        ("fouls_avg", ("freekicks",)),
                        ("yellow_avg", ("yellow_cards",)),
                        ("red_avg", ("red_cards",)),
                        ("offsides_avg", ("offside",))):
        per_team = []
        for row in teams.values():
            parts = [_f(_d(_d(row).get(name)).get("average"))
                     for name in source]
            if all(part is not None for part in parts):
                per_team.append(sum(parts))
        if per_team:
            # A match holds two teams, so the per match league
            # average is twice the mean team average.
            means[key] = round(2.0 * sum(per_team) / len(per_team), 4)
    block.update(means)
    return block


def _season_halves(stats, uids):
    block = {}
    for side, uid in zip(("home", "away"), uids):
        row = _overunder_row(stats, uid)
        scored = _d(row.get("goalsscored"))
        first = _d(scored.get("p1"))
        second = _d(scored.get("p2"))
        matches = int(_f(row.get("matches")) or 0)
        if matches and _f(first.get("total")) is not None \
                and _f(second.get("total")) is not None:
            block[side] = {"matches": matches,
                           "goals_p1": _f(first.get("total")),
                           "goals_p2": _f(second.get("total"))}
    return block if len(block) == 2 else {}


def _h2h_block(stats):
    data = _doc_data(stats, "h2h")
    rows = []
    for match in data.get("matches") or []:
        if not isinstance(match, dict):
            continue
        periods = _d(match.get("periods"))
        full = _d(periods.get("ft"))
        if _f(full.get("home")) is None or _f(full.get("away")) is None:
            continue
        when = _d(match.get("time"))
        rows.append({"home_goals": _f(full.get("home")),
                     "away_goals": _f(full.get("away")),
                     "date": when.get("date"),
                     "uts": _f(when.get("uts"))})
    return {"matches": rows} if rows else {}


def _congestion_block(played, kickoff_uts):
    if not played or not kickoff_uts:
        return {}
    latest = played[0].get("date")
    try:
        day = _dt.datetime.strptime(str(latest)[:8], "%d/%m/%y")
    except (TypeError, ValueError):
        return {}
    kickoff = _dt.datetime.fromtimestamp(
        kickoff_uts, tz=_dt.timezone.utc).replace(tzinfo=None)
    rest = (kickoff.date() - day.date()).days
    return {"rest_days": rest} if rest >= 0 else {}


def _backfilled_rows(stats, event, side):
    """Truth-gated backfill recent rows already on the event.

    apply_stats_cache only lands rows that passed the Lane C truth
    gate against gismo. The bucket must carry them or Arbiter
    evidence never sees the backfill. Gismo played rows win when
    both exist; this fills only the gap.
    """
    block = _d(stats.get("recentMatchDetails"))
    rows = block.get(side) if isinstance(block, dict) else None
    out = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        # Truth-gated is a stamp, not a shape. Unmarked rows from
        # another path, stale cache or manual artefact never carry
        # the label into Arbiter evidence.
        if not (row.get("truth_gated") or row.get("truth") == "confirmed"
                or str(row.get("source") or "") in ("gapfill", "backfill")):
            continue
        gf = _f(row.get("gf", row.get("goals_for")))
        ga = _f(row.get("ga", row.get("goals_against")))
        if gf is None and _f(row.get("home_goals")) is not None:
            at_home = str(row.get("venue") or "").lower().startswith(
                "h") or row.get("home") == event.get(side)
            gf = _f(row.get("home_goals" if at_home
                            else "away_goals"))
            ga = _f(row.get("away_goals" if at_home
                            else "home_goals"))
        if gf is None or ga is None:
            continue
        out.append({
            "venue": "home" if str(row.get("venue") or "H").upper()
            .startswith("H") else "away",
            "gf": gf, "ga": ga,
            "htGf": _f(row.get("ht_for", row.get("htGf"))),
            "htGa": _f(row.get("ht_against", row.get("htGa"))),
            "date": row.get("date"),
            "opponent": row.get("opponent"),
            "truth_gated": True, "source": "gapfill"})
    out.sort(key=lambda r: str(r.get("date") or ""), reverse=True)
    return out


def derive_oracle_stats(event):
    """Oracle native statistics blocks from one acquired event.

    Returns the blocks, the plain words naming every block the
    acquired data could not fill, and the source document named for
    every block that was filled. An event that already carries
    Oracle native statistics keeps them unchanged: translation only
    fills the gap the acquisition left.
    """
    event = event if isinstance(event, dict) else {}
    carried = event.get("oracle_stats")
    if isinstance(carried, dict) and carried:
        return carried, [], {"oracle_stats": "carried on the event"}
    stats = _d(event.get("stats"))
    if not stats:
        return {}, ["Oracle native statistics are missing because "
                    "the frozen bucket event carries no acquired "
                    "statistics documents."], {}
    uids = _uids(stats)
    kickoff_uts = _kickoff_uts(event)
    blocks = {}
    missing = []
    sources = {}

    played = {}
    backfilled_sides = []
    for side, uid in zip(("home", "away"), uids):
        played[side] = _played_rows(stats, uid, kickoff_uts)
        if not played[side]:
            detail = _d(stats.get("recentMatchDetails")).get(side) or []
            # Acquired detail rows carry as acquired data. Only
            # stamped rows may be labelled truth-gated backfill;
            # unmarked rows are never given that label, and the
            # merge below adds stamped rows by date only.
            seeded = []
            for r in detail:
                if not isinstance(r, dict):
                    continue
                if r.get("truth_gated") or str(r.get("source") or "") in (
                        "gapfill", "backfill"):
                    continue
                gf = _f(r.get("gf", r.get("goals_for")))
                ga = _f(r.get("ga", r.get("goals_against")))
                if gf is None and _f(r.get("home_goals")) is not None:
                    at_home = str(r.get("venue") or "H").upper().startswith("H")
                    gf = _f(r.get("home_goals") if at_home else r.get("away_goals"))
                    ga = _f(r.get("away_goals") if at_home else r.get("home_goals"))
                if gf is None or ga is None:
                    continue
                seeded.append(dict(r, gf=gf, ga=ga,
                                   venue=r.get("venue") or "home"))
            played[side] = seeded
        # Thin gismo sides merge truth-gated rows by date. Gismo
        # wins a shared date. Sample travels in the row count.
        if len(played[side]) < 5:
            extra = _backfilled_rows(stats, event, side)
            if extra:
                by_date = {str(r.get("date") or "")[:10]: r
                           for r in extra}
                for r in played[side]:
                    by_date[str(r.get("date") or "")[:10]] = r
                merged = [by_date[d] for d in sorted(by_date, reverse=True) if d]
                if len(merged) > len(played[side]):
                    backfilled_sides.append(side)
                played[side] = merged
    if played["home"] or played["away"]:
        blocks["recentMatchDetails"] = {
            side: played[side][:5] for side in ("home", "away")}
        blocks["recentMatchDetails_goals_long"] = {
            side: played[side][5:25] for side in ("home", "away")}
        blocks["recentMatchDetails_long"] = {
            side: played[side][:10] for side in ("home", "away")}
        sources["recentMatchDetails"] = (
            "truth-gated backfill recent rows on the event"
            if len(backfilled_sides) == 2 else
            "stats_season_fixtures acquired for GOAT"
            + (" plus truth-gated backfill rows for %s"
               % ", ".join(backfilled_sides)
               if backfilled_sides else ""))
        if not played["home"] or not played["away"]:
            missing.append(
                "Oracle recent match rows are missing for one side "
                "because the acquired season fixtures hold no played "
                "match for that team before kickoff.")
        missing.append(
            "Oracle corner rows are missing because the acquired "
            "season fixtures carry goals only, so corners against "
            "and corners for by match are not in the bucket.")
    else:
        missing.append(
            "Oracle recent match rows are missing because the "
            "acquired season fixtures hold no played match for "
            "either team before kickoff.")

    scoring = {}
    overunder = {}
    standings = {}
    form = {}
    possession = {}
    disciplinary = {}
    recent_corners = {}
    congestion = {}
    for side, uid in zip(("home", "away"), uids):
        row = _overunder_row(stats, uid)
        block = _scoring_block(row, played[side])
        if block:
            scoring[side] = block
        block = _overunder_block(row)
        if block:
            overunder[side] = block
        table_row = _table_row(stats, uid)
        block = _standings_block(table_row)
        if block:
            standings[side] = block
        block = _form_block(stats, side, table_row)
        if block:
            form[side] = block
        poss, disc, corners, _matches = _counts_blocks(
            _unique_row(stats, uid))
        if poss:
            possession[side] = poss
        if disc:
            disciplinary[side] = disc
        if corners is not None:
            recent_corners[side] = corners
        block = _congestion_block(played[side], kickoff_uts)
        if block:
            congestion[side] = block
    if not form and isinstance(stats.get("form"), dict) and \
            stats["form"]:
        form = {side: stats["form"][side] for side in ("home", "away")
                if stats["form"].get(side)}
    for name, block, source in (
            ("scoringConceding", scoring,
             "stats_season_overunder acquired for GOAT"),
            ("overunder", overunder,
             "stats_season_overunder acquired for GOAT"),
            ("standings", standings,
             "stats_season_tables acquired for GOAT"),
            ("form", form, "stats_match_form acquired for GOAT"),
            ("possessionValue", possession,
             "stats_season_uniqueteamstats acquired for GOAT"),
            ("disciplinary", disciplinary,
             "stats_season_uniqueteamstats acquired for GOAT"),
            ("recentCorners", recent_corners,
             "stats_season_uniqueteamstats acquired for GOAT"),
            ("congestion", congestion,
             "stats_season_fixtures acquired for GOAT")):
        if block:
            blocks[name] = block
            sources[name] = source
        else:
            missing.append(
                "Oracle %s block is missing because the acquired "
                "statistics documents carry no row for either team."
                % name)
    if possession or disciplinary or recent_corners:
        missing.append(
            "Oracle counts against each team are missing because "
            "the acquired unique team statistics document carries "
            "counts for each team only.")
    league = _league_block(stats)
    if league:
        blocks["league"] = league
        sources["league"] = (
            "stats_season_overunder and "
            "stats_season_uniqueteamstats acquired for GOAT")
    else:
        missing.append(
            "Oracle league averages are missing because the "
            "acquired statistics documents carry no league totals.")
    halves = _season_halves(stats, uids)
    if halves:
        blocks["seasonHalves"] = halves
        sources["seasonHalves"] = (
            "stats_season_overunder acquired for GOAT")
    h2h = _h2h_block(stats)
    if h2h:
        blocks["h2h"] = h2h
        sources["h2h"] = "stats_team_versusrecent acquired for GOAT"
    else:
        missing.append(
            "Oracle head to head rows are missing because the "
            "acquired versus recent document holds no played "
            "meeting.")
    if not blocks:
        missing.append(
            "Oracle native statistics are missing because none of "
            "the acquired statistics documents could be translated "
            "for this fixture.")
    return blocks, missing, sources


def derive_oracle_xg(event):
    """Oracle native expected goals pair, only when already held.

    The bucket carries a real pair only when acquisition already
    stored one. A missing pair stays missing and is named by the
    caller. No proxy is manufactured here.
    """
    event = event if isinstance(event, dict) else {}
    carried = event.get("xg")
    if isinstance(carried, dict) and carried:
        return carried, []
    external = _d(event.get("external"))
    fotmob = _d(external.get("fotmob"))
    home = _d(fotmob.get("xg_home"))
    away = _d(fotmob.get("xg_away"))
    pair = {}
    for side, row in (("home", home), ("away", away)):
        # Per game shape first: xgf, xga, n, src, the native pair
        # Oracle reads. Acquisition shape second: season totals
        # xg and xg_conceded over played matches, converted to per
        # game rates here. The old join looked only for the per
        # game keys, so every acquired FotMob pair read as missing
        # and season totals would have entered as per game rates
        # if they had matched. Sample count and source travel with
        # the pair either way, and no pair is manufactured.
        xgf = _f(row.get("xgf") or row.get("xg_for")
                 or row.get("expected_goals_for"))
        xga = _f(row.get("xga") or row.get("xg_against")
                 or row.get("expected_goals_against"))
        sample = _f(row.get("n") or row.get("played")
                    or row.get("matches"))
        if xgf is None or xga is None:
            total_for = _f(row.get("xg"))
            total_against = _f(row.get("xg_conceded"))
            if (total_for is not None and total_against is not None
                    and sample and sample > 0):
                xgf = total_for / sample
                xga = total_against / sample
        if xgf is not None and xga is not None:
            pair[side] = {
                "xgf": xgf, "xga": xga,
                "src": ("backfill_xg"
                        if (row.get("src") or row.get("source"))
                        in ("gapfill", "backfill", "xg_gapfill")
                        else row.get("src") or row.get("source")
                        or "fotmob"),
                "n": int(sample or 0)}
    if len(pair) == 2:
        return pair, []
    return None, ["Oracle expected goals pair is missing because "
                  "the frozen bucket holds no real expected goals "
                  "pair for both teams."]
