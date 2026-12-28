#!/usr/bin/env python3
"""Producer health and consumption proof for one run folder.

23 Dec 2026 the coverage rows were hand built in the run script, so
real expected goals read zero while football-data expected goals
were consumed on one fixture and the APWin shadow covered both
teams on twenty seven, weather read zero with a stale reason, and
football-data read plain ok at seven of eighty six. This module
derives every count from the artifacts on disk. A lawful ceiling
is named unavailable with its reason and eligible denominator. A
producer that should have produced and did not stays dead. Shadow
data is reported beside live data and never counted as live.

Usage: python3 producer_health.py <run-dir> --date YYYY-MM-DD
Writes producer_health.json in the run folder and prints one line
per source. Exit 2 when any source is dead, else 0. The file is
written through an exclusive temp inode in the run folder and moved
onto its target with os.replace, so a name planted at the old fixed
temp path is never written through.
"""
import argparse
import collections
import gzip
import json
import os
import stat
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from data_coverage_counts import coverage_counts  # noqa: E402


def _load(run_dir, name, default=None):
    path = os.path.join(run_dir, name)
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def _rows(doc, *keys):
    if isinstance(doc, list):
        return doc
    if isinstance(doc, dict):
        for key in keys:
            if isinstance(doc.get(key), list):
                return doc[key]
    return []


def _closing_rows(run_dir, date):
    total = 0
    for suffix, opener in ((".jsonl", open), (".jsonl.gz", gzip.open)):
        path = os.path.join(run_dir, "closing_odds", date + suffix)
        if not os.path.exists(path):
            continue
        try:
            with opener(path, "rt", encoding="utf-8") as fh:
                total += sum(1 for line in fh if line.strip())
        except OSError:
            continue
    prices = _load(run_dir, "closing_prices.json", {}) or {}
    price_rows = sum(len(v) for v in prices.get("prices", {}).values()
                     if isinstance(v, list))
    return total, price_rows


REAL_XG_KINDS = ("real", "measured")
PROXY_XG_KINDS = ("proxy", "proxy_shots", "shots-proxy",
                  "mirrored", "copied")
COVERAGE_SOURCES = ("Real expected goals", "Weather", "Football data")


def _event_id(row):
    return str((row or {}).get("eventId") or (row or {}).get("event_id")
               or "")


def checklist_status(report):
    """Checklist status for the three coverage producers.

    A dead producer is a checklist failure, never a warning that can
    ship silently. A lawful ceiling with every missing fixture named
    is a warning with the counts on the board face. Learning closing
    prices are judged by morning scoring, not acquisition, so they
    do not fail this item.
    """
    rows = [s for s in (report or {}).get("sources") or []
            if s.get("name") in COVERAGE_SOURCES]
    if len(rows) != len(COVERAGE_SOURCES):
        return "FAIL", "producer health report is missing a coverage source"
    evidence = "producer health: " + "; ".join(
        "%s %d of %d %s" % (s["name"], s["fixtures_covered"],
                             s["fixtures_total"], s["status"])
        for s in rows)
    if any(s["status"] == "dead" for s in rows):
        dead = "; ".join(
            "%s: %s" % (s["name"], s.get("error") or
                        s.get("unavailable_reason") or "dead producer")
            for s in rows if s["status"] == "dead")
        return "FAIL", evidence + ". Dead producer: " + dead
    if any(s["status"] == "named_unavailable" for s in rows):
        named = "; ".join(
            "%s: %s" % (s["name"], s.get("unavailable_reason") or
                        "named unavailable")
            for s in rows if s["status"] == "named_unavailable")
        return "WARN", evidence + ". Not publicly available: " + named
    return "PASS", evidence


def _coverage_row(verdict, event, weather_proof=None):
    """One analysed fixture as a data_coverage_counts row.

    Expected goals kind and source come from the verdict. The APWin
    shadow source never counts, live or proxy. Weather presence
    comes from the event weather block, falling back to the verdict
    weather block. Lawful weather needs a recorded terms acceptance
    or licence clearance plus recorded attribution, read only from
    explicit fields: a present value from a lawful-looking source
    is present, not lawful, until the producer stamps those fields
    on the fixture or the same run coverage record carries the
    producer summary proving terms acceptance, contact identity,
    provider, licence and attribution. Nothing here infers a
    missing stamp from the source name alone.
    """
    verdict = verdict if isinstance(verdict, dict) else {}
    event = event if isinstance(event, dict) else {}
    kind = verdict.get("xg_kind")
    source = verdict.get("xg_source")
    if str(source or "").strip().lower() == "apwin":
        kind, source = "none", "apwin"
    row = {"xg_kind": kind, "xg_source": source}

    weather = ((event.get("external") or {}).get("weather")
               or event.get("weather") or {})
    if not isinstance(weather, dict):
        weather = {}
    value = weather.get("value")
    present = bool(value)
    wx_source = weather.get("source")
    attribution = weather.get("attribution")
    terms = weather.get("terms_accepted")
    licence = weather.get("licence_cleared")
    if isinstance(value, dict):
        attribution = attribution or value.get("attribution")
        terms = terms if terms is not None else value.get(
            "terms_accepted")
        licence = licence if licence is not None else value.get(
            "licence_cleared")
    if not present:
        verdict_weather = verdict.get("weather")
        if isinstance(verdict_weather, dict) and \
                verdict_weather.get("present") is True:
            present = True
            wx_source = wx_source or verdict_weather.get("source")
            attribution = attribution or verdict_weather.get(
                "attribution")
            terms = terms if terms is not None else \
                verdict_weather.get("terms_accepted")
            licence = licence if licence is not None else \
                verdict_weather.get("licence_cleared")
    proof = weather_proof if isinstance(weather_proof, dict) else {}
    proof_applies = (
        present
        and str(wx_source or "").strip().lower()
        in ("met-norway", "met_norway", "met-no")
        and str(proof.get("provider") or "").strip().lower()
        in ("met-norway", "met_norway", "met-no")
        and proof.get("status") == "ok"
        and proof.get("terms_accepted") is True
        and proof.get("contact_configured") is True
        and bool(str(proof.get("attribution") or "").strip()))
    if proof_applies:
        terms = True
        attribution = attribution or proof.get("attribution")
    if present:
        row["weather"] = {"present": True}
        row["weather_source"] = wx_source or \
            event.get("weather_source")
        row["weather_attribution"] = attribution or \
            event.get("weather_attribution")
        row["weather_terms_accepted"] = terms is True or \
            event.get("weather_terms_accepted") is True
        row["weather_licence_cleared"] = licence is True or \
            event.get("weather_licence_cleared") is True
    return row


def _data_coverage(verdicts, events, analysed_ids, weather_proof=None):
    """PROD-006 counts over analysed fixtures, one row each.

    An analysed fixture with no verdict or event row stays in the
    denominator as unavailable. With no analysed fixtures the
    counts carry no percentage claim at all.
    """
    verdict_by_id = {}
    for verdict in verdicts or []:
        if isinstance(verdict, dict) and _event_id(verdict) and \
                _event_id(verdict) not in verdict_by_id:
            verdict_by_id[_event_id(verdict)] = verdict
    event_by_id = {}
    for event in events or []:
        if isinstance(event, dict) and _event_id(event) and \
                _event_id(event) not in event_by_id:
            event_by_id[_event_id(event)] = event
    if analysed_ids:
        ids = sorted(analysed_ids)
        rows = [_coverage_row(verdict_by_id.get(i), event_by_id.get(i),
                              weather_proof)
                for i in ids]
    elif verdict_by_id or event_by_id:
        ids = list(dict.fromkeys(
            list(verdict_by_id) + list(event_by_id)))
        rows = [_coverage_row(verdict_by_id.get(i), event_by_id.get(i),
                              weather_proof)
                for i in ids]
    else:
        rows = [_coverage_row(v, None, weather_proof)
                for v in (verdicts or [])
                if isinstance(v, dict)]
    counts = coverage_counts(rows)
    counts["basis"] = (
        "Analysed fixtures only, one row each. Measured expected "
        "goals need a trusted source; proxy and mirrored values are "
        "counted apart. Weather is lawful only with recorded terms "
        "acceptance or licence clearance and recorded attribution, "
        "on the fixture or in the same run producer summary; "
        "present weather without that proof is present, not "
        "lawful. Missing data is Not publicly available.")
    return counts


FD_INELIGIBLE_PREFIXES = (
    "league not in the",
    "no country field",
    "cup fixture",
    "women",
    "youth",
    "international fixture",
)


def _fd_ineligible_reason(reason):
    text = str(reason or "").strip().lower()
    return any(text.startswith(prefix)
               for prefix in FD_INELIGIBLE_PREFIXES)


def _data_consumption(run_dir, verdicts, events, analysed_ids,
                      data_coverage, date=None):
    """One plain table separating acquisition from consumption.

    A cached route, an attached block and a value actually used
    by selection are different states. This table names each one
    so a source cannot look consumed merely because a file or a
    cache row exists. Shadow and display-only families stay
    labelled that way.
    """
    analysed_events = [e for e in events or []
                       if isinstance(e, dict)
                       and (not analysed_ids
                            or _event_id(e) in analysed_ids)]
    analysed_verdicts = [v for v in verdicts or []
                         if isinstance(v, dict)
                         and (not analysed_ids
                              or _event_id(v) in analysed_ids)]
    total = len(analysed_ids) if analysed_ids else max(
        len(analysed_events), len(analysed_verdicts))
    coverage_doc = _load(run_dir, "coverage_v2.json", {}) or {}
    families = coverage_doc.get("families") or {}
    missing = families.get("missing_fields_shadow") or {}
    routes = missing.get("route_by_row") or {}

    def route(name):
        row = routes.get(name) or {}
        return {"needed": int(row.get("needed") or 0),
                "fetched": int(row.get("fetched") or 0),
                "route_cache_hit": int(row.get("cache_hit") or 0),
                "failed": int(row.get("failed") or 0),
                "exception": int(row.get("exception") or 0)}

    elo_any_value = elo_both_value = elo_any_ranked = 0
    elo_both_ranked = 0
    for event in analysed_events:
        elo = ((event.get("external") or {}).get("elo") or {})
        home, away = elo.get("home") or {}, elo.get("away") or {}
        values = [home.get("elo") is not None,
                  away.get("elo") is not None]
        ranked = [home.get("is_ranked") is True,
                  away.get("is_ranked") is True]
        elo_any_value += any(values)
        elo_both_value += all(values)
        elo_any_ranked += any(ranked)
        elo_both_ranked += all(ranked)
    charts = [e.get("football_charts") or {} for e in analysed_events]
    livescore_calls = coverage_doc.get("livescore_calls") or {}
    livescore_diff = {}
    livescore_packet = {}
    if date:
        candidate = _load(
            run_dir, "livescore_diff_%s.json" % date, {}) or {}
        if isinstance(candidate, dict) and \
                str(candidate.get("date") or date) == str(date):
            livescore_diff = candidate
        candidate = _load(
            run_dir, "livescore_packet_%s.json" % date, {}) or {}
        if isinstance(candidate, dict) and \
                str(candidate.get("date") or date) == str(date):
            livescore_packet = candidate
    crosscheck = livescore_diff.get("counts") or {}
    squads = ((livescore_packet.get("counts") or {}).get("morning")
              or {})
    weather = (data_coverage or {}).get("weather") or {}
    xg = (data_coverage or {}).get("xg") or {}
    return {
        "fixtures": total,
        "basis": "Analysed fixtures. Attached, parsed, lawful, "
                 "shadow and selection-consumed are separate states.",
        "placeholder_fixtures": {
            "covered": sum(1 for e in analysed_events
                           if e.get("placeholder_id")),
            "total": total,
            "consumer": "included when priced and bindable; "
                        "Sportradar-only enrichment is a named "
                        "exception, never an invented value"},
        "expected_goals": {
            "measured": int(xg.get("measured") or 0),
            "proxy": int(xg.get("proxy") or 0),
            "mirrored": int(xg.get("mirrored") or 0),
            "unavailable": int(xg.get("unavailable") or 0),
            "total": total,
            "label": "goals-only when measured is zero"},
        "weather": {
            "lawful": int(weather.get("lawful") or 0),
            "present_not_lawful": int(
                weather.get("present_not_lawful") or 0),
            "unavailable": int(weather.get("unavailable") or 0),
            "total": total, "selection_weight": 0.0},
        "football_data": {
            "attached": sum(1 for e in analysed_events
                            if isinstance(e.get("football_data"), dict)),
            "covered": sum(1 for e in analysed_events
                           if (e.get("football_data") or {}).get("covered")),
            "total": total},
        "pi_ratings": {
            "attached": sum(1 for e in analysed_events
                            if isinstance(e.get("pi_ratings"), dict)),
            "covered": sum(1 for e in analysed_events
                           if (e.get("pi_ratings") or {}).get("covered")),
            "total": total},
        "football_charts": {
            "attached": sum(1 for c in charts if c),
            "covered": sum(1 for c in charts if c.get("covered")),
            "stale": sum(1 for c in charts if c.get("stale")),
            "stale_league_only": sum(
                1 for c in charts if c.get("stale")
                and c.get("coverage_level") == "league_only"),
            "total": total},
        "elo": {"any_value": elo_any_value,
                "both_values": elo_both_value,
                "any_ranked": elo_any_ranked,
                "both_ranked": elo_both_ranked, "total": total},
        "livescore": {
            "verdict_present": sum(
                1 for v in analysed_verdicts
                if (v.get("livescore") or {}).get("present")),
            "route_fetched": int(livescore_calls.get("fetched") or 0),
            "route_cache_hit": int(
                livescore_calls.get("cache_hit") or 0),
            "route_failed": int(livescore_calls.get("failed") or 0),
            "route_blocked": bool(livescore_calls.get("blocked")),
            "crosscheck": {
                key: int(crosscheck.get(key) or 0)
                for key in ("daylist_matches", "sweep_fixtures",
                            "in_both", "livescore_only", "sweep_only",
                            "sweep_miss_bookable",
                            "event_check_failed", "queued_to_midday")},
            "squads": {
                key: int(squads.get(key) or 0)
                for key in ("fixtures", "squads_ok",
                            "squads_not_yet_published",
                            "squads_no_coverage",
                            "squads_no_lineup_coverage",
                            "fetch_errors", "deferred_wall_cap")},
            "total": total,
            "role": "enrichment and cross-check only; never the "
                    "fixture universe or odds source"},
        "previews": {
            "searched": sum(1 for v in analysed_verdicts
                            if v.get("preview_status") == "searched"),
            "found_total": sum(int(v.get("previews_found") or 0)
                               for v in analysed_verdicts),
            "at_least_10_sources": sum(
                1 for v in analysed_verdicts
                if int(v.get("previews_found") or 0) >= 10),
            "total": total},
        "goal_minutes": dict(
            route("goal_minutes"),
            parsed_fixtures=int(
                (families.get("goal_timing_bands_15min") or {})
                .get("count") or 0),
            state="shadow/display route; parsed bands are not "
                  "selection proof"),
        "injuries": dict(
            route("injuries"),
            listed_fixtures=int(
                (families.get("injuries_fotmob_or_gismo") or {})
                .get("count_any_team") or 0),
            state="no listed injury is not proof of a fully fit squad"),
        "match_insights": dict(
            route("match_insights"),
            commentary_fixtures=int(
                missing.get("count_commentary") or 0),
            state="shadow/display only; no pricing promotion"),
    }


def _closing_reconciliation(run_dir, scores):
    """Separate closing capture from usable closing-line value.

    The three historical denominators answer different questions:
    headline usable legs, all selections with any captured close,
    and fixtures with any swept close. Printing one beside
    another without those labels made 39.3, 89.0 and 94.2 percent
    look like contradictions.
    """
    clv = ((scores or {}).get("summary") or {}).get("clv") or {}
    artifact = _load(run_dir, "scoring_artifact.json", {}) or {}
    capture = artifact.get("closing_coverage") or {}
    sweep = _load(run_dir, "closing_sweep_summary.json", {}) or {}
    return {
        "headline_usable": {
            "covered": int(clv.get("n_with_closing_price") or 0),
            "total": int(clv.get("n_picks") or 0)},
        "headline_available_unusable": int(
            clv.get("n_available_but_unusable") or 0),
        "headline_without_close": int(clv.get("n_without_close") or 0),
        "selection_capture": {
            "covered": int(capture.get("covered") or 0),
            "total": int(capture.get("total") or 0)},
        "fixture_sweep": {
            "covered": int(sweep.get("scored_with_close") or 0),
            "total": int(sweep.get("scored_candidates") or 0)},
        "basis": "Headline usable means a closing price matched "
                 "the shipped leg identity and could price closing "
                 "line value. Selection capture and fixture sweep "
                 "mean any closing row was captured for that wider "
                 "denominator. They are not interchangeable.",
    }


def build_report(run_dir, date, fixtures=None, verdicts=None,
                 events=None):
    if fixtures is None:
        fixtures = _rows(_load(run_dir, "fixtures.json", []), "fixtures")
    total = len(fixtures)
    if verdicts is None:
        verdicts = _rows(_load(run_dir, "verdicts.json", {}), "verdicts")
    if events is None:
        events = _rows(_load(run_dir, "events.json", []), "events")
    fd_blocks = (_load(run_dir, "football_data.json", {}) or {}
                 ).get("blocks") or {}
    apwin = _load(run_dir, "apwin_xg_shadow.json", {}) or {}
    xg_prep = _load(run_dir, "xg_prep_%s.json" % date, {}) or {}
    scores = _load(run_dir, "scores.json", {}) or {}
    coverage_doc = _load(run_dir, "coverage.json", {}) or {}
    weather_proof = None
    if isinstance(coverage_doc, dict) and \
            str(coverage_doc.get("date") or "") == str(date):
        candidate = coverage_doc.get("weather_summary")
        if isinstance(candidate, dict):
            weather_proof = candidate

    fixture_ids = {_event_id(f) for f in fixtures if _event_id(f)}
    # Denominator is analysed fixtures (verdict rows), never every
    # listed fixture: lawfully excluded fixtures made producers
    # look dead on 23 Dec 2026. Missing verdict rows still fail
    # below, so this never hides a producer that did not run.
    _verdict_ids_all = {_event_id(v) for v in verdicts
                        if _event_id(v)}
    _excl_doc = _load(run_dir, "excluded_fixtures.json", {}) or {}
    _excl_rows = (_excl_doc.get("excluded_fixtures")
                  if isinstance(_excl_doc, dict) else _excl_doc) or []
    # Only a named, lawful exclusion shrinks the denominator: a
    # reasonless row, a reported fixture, or an unlisted fixture
    # never does, or a bad acquire step could hide a dead
    # producer behind its own exclusion list.
    excluded_ids = {_event_id(r) for r in _excl_rows
                    if isinstance(r, dict) and _event_id(r)
                    and (r.get("reason_code") or r.get("reason"))
                    and _event_id(r) in fixture_ids
                    and _event_id(r) not in _verdict_ids_all}
    analysed_ids = ((fixture_ids - excluded_ids)
                    if fixture_ids else _verdict_ids_all)
    analysed = len(analysed_ids) if analysed_ids else total
    fd_covered = [b for k, b in fd_blocks.items()
                  if b.get("covered")
                  and (not analysed_ids or k in analysed_ids)]
    fd_reasons = collections.Counter(
        str(b.get("reason")) for k, b in fd_blocks.items()
        if (not analysed_ids or k in analysed_ids)
        and not b.get("covered") and b.get("reason"))
    fd_ineligible = sum(
        n for reason, n in fd_reasons.items()
        if _fd_ineligible_reason(reason))
    fd_eligible_failed = sum(fd_reasons.values()) - fd_ineligible
    fd_missing = max(analysed - len(
        [k for k in fd_blocks if k in analysed_ids]), 0) if analysed_ids else max(total - len(fd_blocks), 0)
    fd_unnamed = sum(
        1 for k, b in fd_blocks.items()
        if (not analysed_ids or k in analysed_ids)
        and not b.get("covered") and not b.get("reason"))
    fd_xg = sum(1 for b in fd_covered
                if (b.get("xg") or {}).get("home_season_xg_for")
                is not None)
    xg_source = collections.Counter(
        str(v.get("xg_source") or "none") for v in verdicts)
    # Lawful real coverage only: kind real or measured, never the
    # APWin shadow source, never proxy or mirrored values. Counting
    # any non-none source overstated coverage on 23 Dec 2026.
    real_xg = len({
        _event_id(v) for v in verdicts
        if (not analysed_ids or _event_id(v) in analysed_ids)
        if str(v.get("xg_kind") or "none").strip().lower()
        in REAL_XG_KINDS
        and str(v.get("xg_source") or "").strip().lower() != "apwin"})
    proxy_xg = sum(
        1 for v in verdicts
        if str(v.get("xg_kind") or "none").strip().lower()
        in PROXY_XG_KINDS
        and str(v.get("xg_source") or "").strip().lower() != "apwin")
    verdict_ids = {_event_id(v) for v in verdicts if _event_id(v)}
    missing_verdicts = (len(analysed_ids - verdict_ids)
                        if fixture_ids else max(total - len(verdicts), 0))
    real_sources = sorted({
        str(v.get("xg_source")) for v in verdicts
        if str(v.get("xg_kind") or "none").strip().lower()
        in REAL_XG_KINDS
        and str(v.get("xg_source") or "").strip().lower()
        not in ("", "none", "apwin")})
    apwin_both = int((apwin.get("coverage") or {}).get(
        "fixtures_both_teams") or 0)
    prep_note = ""
    if xg_prep.get("status") not in (None, "ok"):
        prep_note = (" FootyStats and FotMob prep status %s: %s."
                     % (xg_prep.get("status"),
                        xg_prep.get("failure") or "no reason recorded"))
    xg_reason = (
        "lawful real expected goals consumed from %s on %d of %d "
        "fixtures. APWin shadow both teams %d, shadow only and not "
        "counted as live. The rest are named unavailable, no "
        "purchase and no closed licence item reopened.%s"
        % (", ".join(real_sources) or "no live source",
           real_xg, total, apwin_both, prep_note))
    if proxy_xg:
        xg_reason += (" Proxy or mirrored expected goals on %d "
                      "fixtures are named separately and never count "
                      "as lawful real coverage." % proxy_xg)

    weather_values = 0
    weather_errors = collections.Counter()
    _weather_seen = set()
    _verdict_by_id = {_event_id(v): v for v in verdicts
                      if _event_id(v)}
    for event in events:
        if analysed_ids and _event_id(event) not in analysed_ids:
            continue
        if _event_id(event) in _weather_seen:
            continue
        _weather_seen.add(_event_id(event))
        weather = ((event.get("external") or {}).get("weather")
                   or event.get("weather") or {})
        verdict_weather = (_verdict_by_id.get(_event_id(event)) or {}
                           ).get("weather") or {}
        verdict_present = isinstance(verdict_weather, dict) and (
            verdict_weather.get("present") is True
            or bool(verdict_weather.get("value")))
        if weather.get("value") or verdict_present:
            weather_values += 1
        elif weather.get("error"):
            weather_errors[str(weather["error"])[:160]] += 1
    for event_id, verdict in _verdict_by_id.items():
        if event_id in _weather_seen:
            continue
        if analysed_ids and event_id not in analysed_ids:
            continue
        verdict_weather = verdict.get("weather") or {}
        if isinstance(verdict_weather, dict) and (
                verdict_weather.get("present") is True
                or bool(verdict_weather.get("value"))):
            weather_values += 1
    weather_named = sum(weather_errors.values())
    event_ids = {_event_id(e) for e in events if _event_id(e)}
    missing_events = (len(analysed_ids - event_ids)
                      if analysed_ids else
                      len(fixture_ids - event_ids)
                      if fixture_ids else max(total - len(events), 0))
    weather_unnamed = max(
        analysed - weather_values - weather_named
        - max(analysed - len(event_ids & analysed_ids), 0)
        if analysed_ids else
        total - weather_values - weather_named - missing_events, 0)

    clv = ((scores.get("summary") or {}).get("clv") or {})
    closing_jsonl, closing_prices = _closing_rows(run_dir, date)
    closing_covered = int(clv.get("n_with_closing_price") or 0)
    closing_total = int(clv.get("n_picks") or 0)
    if closing_total and closing_covered == 0:
        learn_status = "dead"
        learn_error = (
            "learning health failed: bookmaker closing capture "
            "produced %d closing rows and %d closing prices, so "
            "closing price coverage is zero of %d picks. The "
            "football-data consensus reason beside it is secondary "
            "and never hides the missing closing capture."
            % (closing_jsonl, closing_prices, closing_total))
    elif closing_total:
        learn_status = "ok"
        learn_error = None
    else:
        learn_status = "named_unavailable"
        learn_error = ("no scored picks in this run folder yet, so "
                       "learning closing coverage is not available")

    sources = [
        {"name": "Real expected goals", "rows": real_xg,
         "fixtures_covered": real_xg, "fixtures_total": total,
         "eligible_total": analysed,
         "unavailable_named": max(analysed - real_xg, 0),
         "status": "dead" if missing_verdicts or not total
         else "ok" if real_xg == analysed
         else "named_unavailable",
         "error": ("missing verdict rows for %d of %d fixtures, so "
                   "expected goals consumption cannot be proven"
                   % (missing_verdicts, total))
         if missing_verdicts else
         "no fixtures recorded, so expected goals coverage is "
         "not proven" if not total else None,
         "unavailable_reason": xg_reason,
         "consumer": "story selector verdict xg_source and xg_kind"},
        {"name": "Weather", "rows": weather_values,
         "fixtures_covered": weather_values, "fixtures_total": total,
         "eligible_total": analysed,
         "unavailable_named": weather_named,
         # A terms or module error is a dead producer, never a
         # lawful ceiling: the accepted config exists, so zero with
         # that error means the producer did not run. Only a named
         # per fixture gap, such as no stadium coordinates, is
         # named unavailable.
         "status": "ok" if weather_values == analysed and analysed
         else "dead" if missing_events or weather_unnamed or any(
             "blocked_by_terms" in reason or "module failed" in reason
             for reason in weather_errors)
         else "named_unavailable" if weather_named
         else "dead",
         "error": ("missing event rows for %d of %d fixtures, so "
                   "weather consumption cannot be proven"
                   % (missing_events, total)) if missing_events else
         ("weather producer wrote no value and no named error for "
          "%d fixtures" % weather_unnamed) if weather_unnamed else
         None if weather_named or weather_values else
         "weather producer wrote no value and no named error",
         "unavailable_reason": "; ".join(
             "%d x %s" % (n, reason)
             for reason, n in weather_errors.most_common(3)) or None,
         "consumer": "enrichment match context and story weather"},
        {"name": "Football data", "rows": len(fd_covered),
         "fixtures_covered": len(fd_covered),
         "fixtures_total": total,
         "eligible_total": len(fd_covered) + fd_eligible_failed,
         "unavailable_named": fd_ineligible,
         "status": "dead" if fd_missing or fd_unnamed
         or fd_eligible_failed or not total
         else "named_unavailable" if fd_ineligible else "ok",
         "error": ("missing block rows for %d of %d fixtures, so "
                   "football-data consumption cannot be proven"
                   % (fd_missing, total)) if fd_missing else
         ("football-data block has no covered flag reason for %d "
          "fixtures" % fd_unnamed) if fd_unnamed else
         ("football-data producer failed on %d eligible fixtures: %s"
          % (fd_eligible_failed,
             "; ".join("%d x %s" % (n, reason) for reason, n in
                       fd_reasons.most_common(3)
                       if not _fd_ineligible_reason(reason))))
         if fd_eligible_failed else
         "no fixtures recorded, so football-data coverage is not "
         "proven" if not total else None,
         "unavailable_reason": "; ".join(
             "%d x %s" % (n, reason)
             for reason, n in fd_reasons.most_common(3)) or None,
         "consumer": "story selector football-data block and "
                     "football-data expected goals"},
        {"name": "Learning closing prices", "rows": closing_covered,
         "fixtures_covered": closing_covered,
         "fixtures_total": closing_total,
         "eligible_total": closing_total,
         "unavailable_named": max(closing_total - closing_covered, 0),
         "status": learn_status, "error": learn_error,
         "unavailable_reason": learn_error,
         "consumer": "scoring closing value and learning health"},
    ]
    data_coverage = _data_coverage(verdicts, events, analysed_ids,
                                   weather_proof)
    return {
        "kind": "producer_health", "date": date,
        "fixtures_total": total, "sources": sources,
        # PROD-006, additive: lawful coverage counts beside the
        # source rows. Statuses above do not read this block, so
        # wiring it in changes no gate outcome.
        "data_coverage": data_coverage,
        "data_consumption": _data_consumption(
            run_dir, verdicts, events, analysed_ids, data_coverage,
            date=date),
        "closing_reconciliation": _closing_reconciliation(
            run_dir, scores),
        "dead_sources": [s["name"] for s in sources
                         if s["status"] == "dead"],
        "consumption_proof": {
            "verdicts_xg_source": dict(xg_source),
            "verdicts_apwin_shadow": sum(
                1 for v in verdicts if v.get("apwin_xg")),
            "football_data_xg_blocks": fd_xg,
            "verdicts_proxy_or_mirrored_xg": proxy_xg,
            "missing_verdict_rows": missing_verdicts,
            "missing_event_rows": missing_events,
            "football_data_missing_blocks": fd_missing,
            "football_data_eligible_failed": fd_eligible_failed,
            "football_data_ineligible_named": fd_ineligible,
            "events_weather_value": weather_values,
            "events_weather_named_error": weather_named,
            "closing_jsonl_rows": closing_jsonl,
            "closing_price_rows": closing_prices,
        },
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run_dir")
    ap.add_argument("--date", required=True)
    args = ap.parse_args(argv)
    report = build_report(args.run_dir, args.date)
    out = os.path.join(args.run_dir, "producer_health.json")
    folder = os.path.dirname(os.path.abspath(out))
    try:
        mode = stat.S_IMODE(os.lstat(out).st_mode) & 0o777
        if os.path.islink(out):
            mode = 0o644
    except OSError:
        mode = 0o644
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(
            dir=folder, prefix=".producer-health-", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=1, sort_keys=True)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, out)
    except BaseException:
        if tmp is not None:
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise
    for source in report["sources"]:
        print("%s: %d of %d %s" % (
            source["name"], source["fixtures_covered"],
            source["fixtures_total"], source["status"]))
    return 2 if report["dead_sources"] else 0


if __name__ == "__main__":
    sys.exit(main())
