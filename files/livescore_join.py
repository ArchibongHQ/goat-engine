#!/usr/bin/env python3
"""Enrich join for livescore Phase A + B (G.O.A.T. overnight close-out).

Purpose: make enrich read livescore_prep_<date>.json (22:00 prep:
referee season averages + season top cards) and
livescore_packet_<date>.json (Phase B: squads, player stats, H2H,
match-get) so both actually reach the analysis packet
(enrichment_v2.json). Until this module lands, the prep file is written
but nothing reads it.

Pattern: the RSS-news join (rss_news_consumer.py, Slice B). This module
is pure stdlib, no network, no writes — it only reads the two files and
returns blocks/cells. enrich_v2.py imports it once before the
per-fixture loop and calls join_into_record() per fixture.

Fail-closed, never blocking: a missing/unparseable file degrades every
fixture to a no_livescore_prep / no_livescore_packet block and the
referee_averages cell stays "Not publicly available" with a note — the
run continues. A per-fixture join error degrades that fixture only.

MSport-style enrichment only: livescore never adds a fixture, never
changes a price or a pick; it is data for the packet and cross-check
only (audit §9.1, §11.3).

Quarantine (audit §10.5): player/manager/scorer names stay under
*_quarantined keys in the source files and are NEVER copied into a
cell value or a rationale. The season_top_cards cell carries
player_id + numeric counts only — no names.

Cell shape: the referee_averages / season_top_cards cells are returned
in the exact shape enrich_v2.py's val() builds
{value, source, retrieved_at, status[, note]} so enrich assigns them
directly. retrieved_at is the prep row's fetched_at (when the data was
captured), not the enrich run time.
"""

import json
import os

NPA = "Not publicly available"

_COVERAGE_NOTES = {
    "no_referee": "gismo match_info carries no referee for this fixture",
    "referee_unresolved": "referee name present, no gismo id, not in the season roster — never guessed",
    "season_unknown": "no season id from match_info or the day-list — no averages call issued",
    "referee_pending_enrich": "no match_info in the warmed gismo cache at 22:00 prep; resolves at the 03:00 enrich fill",
    "no_coverage": "feed returned a valid empty shell",
    "fetch_error": "referee averages fetch failed after retries — see the fetch log",
    "no_identity": "fixture absent from every identity source",
    "season_disputed": "season._id disagrees with match._seasonid — no averages fetched",
    "deferred_wall_cap": "prep wall-clock cap reached — deferred to the 03:00 enrich fill",
    "no_lineup_coverage": "day-list coverage.lineup is 0/absent",
    "not_yet_published": "lineups not published yet — midday fill re-attempts",
    "no_h2h_first_meeting": "teams have never met — no H2H anywhere",
    "no_team_uids": "home/away uid unknown — no H2H call issued",
    "no_prev_match": "teamhistory has no previous match id",
}


def _load_json(path):
    """(doc_or_None, note_or_None). Never raises."""
    if not os.path.exists(path):
        return None, "missing: %s" % path
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (ValueError, OSError) as exc:
        return None, "unparseable %s (%s)" % (path, exc)
    if not isinstance(doc, dict):
        return None, "not an object: %s" % path
    return doc, None


def load_livescore_prep(run_dir, date):
    """(prep_dict_or_None, note_or_None) for livescore_prep_<date>.json."""
    return _load_json(os.path.join(run_dir, "livescore_prep_%s.json" % date))


def load_livescore_packet(run_dir, date):
    """(packet_dict_or_None, note_or_None) for livescore_packet_<date>.json."""
    return _load_json(os.path.join(run_dir, "livescore_packet_%s.json" % date))


def referee_row_for(prep, event_id):
    """The livescore.referee_avg row for one fixture, or None."""
    if not isinstance(prep, dict):
        return None
    rows = ((prep.get("livescore") or {}).get("referee_avg") or {})
    row = rows.get(event_id)
    return row if isinstance(row, dict) else None


def _topcards_block_for(prep, season_id):
    """The livescore.season_topcards block for one season, or None."""
    if not isinstance(prep, dict) or season_id is None:
        return None
    blocks = ((prep.get("livescore") or {}).get("season_topcards") or {})
    block = blocks.get(str(season_id))
    return block if isinstance(block, dict) else None


def referee_averages_cell(prep_row, date):
    """The fam["referee"]["referee_averages"] cell for one fixture.

    prep_row is the livescore.referee_avg row (or None). Value is
    cards_per_game; status is Verified when the row is usable (n>=10),
    "Insufficient sample" when it is a weak prior (n<10 — the rate is
    present but flagged, never a selection driver, audit §9.1 E6), and
    NPA when there is no usable row, with the coverage reason as the
    note. No prep row at all (no prep file) is NPA with a note.
    """
    if prep_row is None:
        return {"value": None, "source": "none", "retrieved_at": None,
                "status": NPA,
                "note": "livescore_prep_%s.json missing/unparseable or no "
                        "row for this fixture — referee averages not joined"
                        % date}
    if prep_row.get("coverage"):
        reason = prep_row["coverage"]
        return {"value": None,
                "source": "livescore_prep_%s.json" % date,
                "retrieved_at": prep_row.get("fetched_at"),
                "status": NPA,
                "note": _COVERAGE_NOTES.get(reason, reason)}
    cards = prep_row.get("cards_per_game")
    n = prep_row.get("n_matches")
    weak = prep_row.get("weak_prior")
    if cards is None:
        return {"value": None,
                "source": "livescore_prep_%s.json" % date,
                "retrieved_at": prep_row.get("fetched_at"),
                "status": NPA,
                "note": "referee averages row has no cards_per_game"}
    note = ("n=%s matches, %s yellow / %s red / %s penalties"
            % (n, prep_row.get("yellow"), prep_row.get("red"),
               prep_row.get("penalties")))
    if weak:
        note += (" — weak prior (n<10), never a selection driver")
        status = "Insufficient sample"
    else:
        status = "Verified"
    return {"value": cards,
            "source": ("livescore referee_seasonstats/%s/%s "
                       "(via livescore_prep_%s.json)"
                       % (prep_row.get("referee_id"),
                          prep_row.get("season_id"), date)),
            "retrieved_at": prep_row.get("fetched_at"),
            "status": status,
            "note": note}


def _top_players_for_uid(block, uid, limit=5):
    """Top `limit` carded players of one team uid — ids + counts only.

    Player names are quarantined in the source block and are NEVER
    copied here (audit §10.5).
    """
    if not isinstance(block, dict) or uid is None:
        return []
    players = block.get("players")
    if not isinstance(players, list):
        return []
    out = []
    for p in players:
        if not isinstance(p, dict):
            continue
        if uid not in (p.get("team_uids") or []):
            continue
        out.append({
            "player_id": p.get("player_id"),
            "yellow_cards": p.get("yellow_cards"),
            "red_cards": p.get("red_cards"),
            "total_cards": p.get("total_cards"),
            "matches": p.get("matches"),
            "cards_per_match": p.get("cards_per_match"),
        })
        if len(out) >= limit:
            break
    return out


def season_top_cards_cell(prep, season_id, home_uid, away_uid, date):
    """The fam["referee"]["season_top_cards"] cell for one fixture.

    Value is {home: [...], away: [...]} — top 5 carded players per
    team in the season, player_id + counts only. Status is Verified
    when the season block exists, NPA otherwise (with the reason).
    """
    if season_id is None:
        return {"value": None, "source": "none", "retrieved_at": None,
                "status": NPA,
                "note": "no season id for this fixture — no top-cards block"}
    block = _topcards_block_for(prep, season_id)
    if block is None:
        return {"value": None,
                "source": "livescore_prep_%s.json" % date,
                "retrieved_at": None, "status": NPA,
                "note": "livescore_prep_%s.json missing/unparseable or no "
                        "top-cards block for season %s" % (date, season_id)}
    if block.get("coverage"):
        reason = block["coverage"]
        return {"value": None,
                "source": "livescore_prep_%s.json" % date,
                "retrieved_at": block.get("fetched_at"),
                "status": NPA,
                "note": _COVERAGE_NOTES.get(reason, reason)}
    return {"value": {
                "home": _top_players_for_uid(block, home_uid),
                "away": _top_players_for_uid(block, away_uid),
            },
            "source": ("livescore stats_season_topcards/%s "
                       "(via livescore_prep_%s.json)"
                       % (season_id, date)),
            "retrieved_at": block.get("fetched_at"),
            "status": "Verified",
            "note": ("season top cards, top 5 per team by total cards; "
                     "player names quarantined, ids + counts only")}


def prep_block_for(prep, event_id, season_id, home_uid, away_uid, date):
    """The rec["livescore_prep"] block for one fixture.

    Carries the fixture's referee_avg row, its season's top-cards
    block, and its H2H row verbatim (quarantined names stay
    quarantined), plus a status. This is the audit trail: analysis
    reads the fam cells, the block shows exactly what was joined and
    when. H2H lives in the prep file (run_prep_phaseb merges it there
    alongside match_get) — NOT in the packet, so it is surfaced here,
    not in the phaseb block.
    """
    if prep is None:
        return {"source": "livescore_prep_%s.json" % date,
                "status": "no_livescore_prep",
                "referee_avg": None, "season_topcards": None,
                "h2h": None,
                "note": "prep file missing/unparseable — nothing joined"}
    return {"source": "livescore_prep_%s.json" % date,
            "generated_at_wat": prep.get("generated_at_wat"),
            "status": "ok",
            "referee_avg": referee_row_for(prep, event_id),
            "season_topcards": _topcards_block_for(prep, season_id),
            "h2h": _h2h_row_for(prep, event_id)}


def _h2h_row_for(prep, event_id):
    """The fixture's H2H row from the prep file, or None."""
    if not isinstance(prep, dict):
        return None
    rows = (prep.get("livescore") or {}).get("h2h") or {}
    row = rows.get(event_id)
    return row if isinstance(row, dict) else None


def phaseb_block_for(packet, event_id, usual_formation, date):
    """The rec["livescore_phaseb"] block for one fixture.

    Carries the packet row (squads, player_stats_prev, h2h,
    match_get) plus formation_vs_usual per side: the match-day
    formation from match_squads against the season-usual formation
    from gismo stats_team_averagesquad (enrich's distill_additions).
    "changed" is the Loop signal (audit §9.6) — a note in the
    rationale, never a pick driver until the Loop measures an effect.
    """
    if packet is None:
        return {"source": "livescore_packet_%s.json" % date,
                "status": "no_livescore_packet",
                "squads": None, "player_stats_prev": None,
                "h2h": None, "match_get": None,
                "formation_vs_usual": None,
                "note": "packet file missing/unparseable — nothing joined"}
    rows = packet.get("livescore") or {}
    row = rows.get(event_id)
    if not isinstance(row, dict):
        return {"source": "livescore_packet_%s.json" % date,
                "generated_at_wat": packet.get("generated_at_wat"),
                "status": "no_row",
                "squads": None, "player_stats_prev": None,
                "h2h": None, "match_get": None,
                "formation_vs_usual": None,
                "note": "no Phase B row for this fixture"}
    squads = row.get("squads") if isinstance(row.get("squads"), dict) else None
    vs_usual = {}
    for side in ("home", "away"):
        matchday = ((squads or {}).get(side) or {}).get("formation")
        usual = (usual_formation or {}).get(side)
        if matchday is None or usual is None:
            vs_usual[side] = None
        else:
            vs_usual[side] = ("same" if str(matchday).strip() == str(usual).strip()
                              else "changed")
    return {"source": "livescore_packet_%s.json" % date,
            "generated_at_wat": packet.get("generated_at_wat"),
            "status": "ok",
            "squads": squads,
            "player_stats_prev": row.get("player_stats_prev"),
            "h2h": row.get("h2h"),
            "match_get": row.get("match_get"),
            "formation_vs_usual": vs_usual}


def join_into_record(rec, fam_referee, event_id, season_id, home_uid,
                     away_uid, usual_formation, prep, packet, date):
    """Join livescore prep + packet into one enrichment record.

    rec: the per-fixture enrichment record (mutated: gets
    rec["livescore_prep"] and rec["livescore_phaseb"]).
    fam_referee: the fam["referee"] dict (mutated: referee_averages
    and season_top_cards cells filled).
    Never raises: a per-fixture failure degrades that fixture to
    NPA cells + a note block. Returns (prep_status, phaseb_status).
    """
    try:
        prep_row = referee_row_for(prep, event_id)
        fam_referee["referee_averages"] = referee_averages_cell(prep_row, date)
        fam_referee["season_top_cards"] = season_top_cards_cell(
            prep, season_id, home_uid, away_uid, date)
        rec["livescore_prep"] = prep_block_for(
            prep, event_id, season_id, home_uid, away_uid, date)
        prep_status = rec["livescore_prep"]["status"]
    except Exception as exc:  # noqa: BLE001 — one fixture's join never blocks enrich
        fam_referee["referee_averages"] = {
            "value": None, "source": "none", "retrieved_at": None,
            "status": NPA, "note": "livescore join failed: %s" % exc}
        fam_referee["season_top_cards"] = {
            "value": None, "source": "none", "retrieved_at": None,
            "status": NPA, "note": "livescore join failed: %s" % exc}
        rec["livescore_prep"] = {
            "source": "livescore_prep_%s.json" % date,
            "status": "join_error",
            "referee_avg": None, "season_topcards": None,
            "note": "livescore join failed: %s" % exc}
        prep_status = "join_error"
    try:
        rec["livescore_phaseb"] = phaseb_block_for(
            packet, event_id, usual_formation, date)
        phaseb_status = rec["livescore_phaseb"]["status"]
    except Exception as exc:  # noqa: BLE001 — same fail-closed rule
        rec["livescore_phaseb"] = {
            "source": "livescore_packet_%s.json" % date,
            "status": "join_error",
            "squads": None, "player_stats_prev": None,
            "h2h": None, "match_get": None,
            "formation_vs_usual": None,
            "note": "livescore join failed: %s" % exc}
        phaseb_status = "join_error"
    return prep_status, phaseb_status


def summarize_join(enrichment, prep, packet):
    """Counts over a joined enrichment dict (proof / coverage use).

    enrichment: {eventId: rec}. Returns counts of fixtures whose
    referee_averages cell has a value, whose season_top_cards cell
    has a value, whose livescore_prep block is ok, and whose
    livescore_phaseb block is ok.
    """
    counts = {"fixtures": len(enrichment), "referee_avg_valued": 0,
              "referee_avg_weak_prior": 0, "referee_avg_usable": 0,
              "top_cards_valued": 0, "prep_ok": 0, "phaseb_ok": 0,
              "phaseb_squads_ok": 0, "phaseb_h2h_ok": 0,
              "phaseb_player_stats_ok": 0}
    for rec in enrichment.values():
        if not isinstance(rec, dict):
            continue
        fam = (rec.get("enrichment") or {}).get("referee") or {}
        avg = fam.get("referee_averages") or {}
        if avg.get("value") is not None:
            counts["referee_avg_valued"] += 1
            if avg.get("status") == "Insufficient sample":
                counts["referee_avg_weak_prior"] += 1
            elif avg.get("status") == "Verified":
                counts["referee_avg_usable"] += 1
        tc = fam.get("season_top_cards") or {}
        if isinstance(tc.get("value"), dict):
            counts["top_cards_valued"] += 1
        lp = rec.get("livescore_prep") or {}
        if lp.get("status") == "ok":
            counts["prep_ok"] += 1
            # H2H lives in the prep file (not the packet) — an ok row
            # carries last_matches_between_teams; coverage rows
            # (no_team_uids / fetch_error) do not.
            h2h = lp.get("h2h")
            if isinstance(h2h, dict) and h2h.get("last_matches_between_teams"):
                counts["phaseb_h2h_ok"] += 1
        pb = rec.get("livescore_phaseb") or {}
        if pb.get("status") == "ok":
            counts["phaseb_ok"] += 1
            if isinstance(pb.get("squads"), dict) and \
                    pb["squads"].get("status") == "ok":
                counts["phaseb_squads_ok"] += 1
            ps = pb.get("player_stats_prev")
            if isinstance(ps, dict) and _players_in_prev(ps):
                counts["phaseb_player_stats_ok"] += 1
    return counts


def _players_in_prev(prev):
    """True when a player_stats_prev block carries players on either side."""
    for side in ("home", "away"):
        block = prev.get(side)
        if not isinstance(block, dict):
            continue
        inner = block.get(side)
        if isinstance(inner, dict) and inner.get("players"):
            return True
        if block.get("players"):
            return True
    return False
