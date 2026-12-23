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
per source. Exit 2 when any source is dead, else 0.
"""
import argparse
import collections
import gzip
import json
import os
import sys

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


def _coverage_row(verdict, event):
    """One analysed fixture as a data_coverage_counts row.

    Expected goals kind and source come from the verdict. The APWin
    shadow source never counts, live or proxy. Weather presence
    comes from the event weather block, falling back to the verdict
    weather block. Lawful weather needs a recorded terms acceptance
    or licence clearance plus recorded attribution, read only from
    explicit fields: a present value from a lawful-looking source
    is present, not lawful, until the producer stamps those fields
    on the fixture. Nothing here infers a missing stamp.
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


def _data_coverage(verdicts, events, analysed_ids):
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
        rows = [_coverage_row(verdict_by_id.get(i), event_by_id.get(i))
                for i in ids]
    elif verdict_by_id or event_by_id:
        ids = list(dict.fromkeys(
            list(verdict_by_id) + list(event_by_id)))
        rows = [_coverage_row(verdict_by_id.get(i), event_by_id.get(i))
                for i in ids]
    else:
        rows = [_coverage_row(v, None) for v in (verdicts or [])
                if isinstance(v, dict)]
    counts = coverage_counts(rows)
    counts["basis"] = (
        "Analysed fixtures only, one row each. Measured expected "
        "goals need a trusted source; proxy and mirrored values are "
        "counted apart. Weather is lawful only with recorded terms "
        "acceptance or licence clearance and recorded attribution; "
        "present weather without those stamps is present, not "
        "lawful. Missing data is Not publicly available.")
    return counts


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
        str(b.get("reason")) for b in fd_blocks.values()
        if not b.get("covered") and b.get("reason"))
    fd_ineligible = sum(
        n for reason, n in fd_reasons.items()
        if reason.startswith("league not in the"))
    fd_eligible_failed = sum(fd_reasons.values()) - fd_ineligible
    fd_missing = max(analysed - len(
        [k for k in fd_blocks if k in analysed_ids]), 0) if analysed_ids else max(total - len(fd_blocks), 0)
    fd_unnamed = sum(
        1 for b in fd_blocks.values()
        if not b.get("covered") and not b.get("reason"))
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
    for event in events:
        if analysed_ids and _event_id(event) not in analysed_ids:
            continue
        if _event_id(event) in _weather_seen:
            continue
        _weather_seen.add(_event_id(event))
        weather = ((event.get("external") or {}).get("weather")
                   or event.get("weather") or {})
        if weather.get("value"):
            weather_values += 1
        elif weather.get("error"):
            weather_errors[str(weather["error"])[:160]] += 1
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
                       if not reason.startswith("league not in the"))))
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
    return {
        "kind": "producer_health", "date": date,
        "fixtures_total": total, "sources": sources,
        # PROD-006, additive: lawful coverage counts beside the
        # source rows. Statuses above do not read this block, so
        # wiring it in changes no gate outcome.
        "data_coverage": _data_coverage(verdicts, events,
                                        analysed_ids),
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
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1, sort_keys=True)
        fh.write("\n")
    os.replace(tmp, out)
    for source in report["sources"]:
        print("%s: %d of %d %s" % (
            source["name"], source["fixtures_covered"],
            source["fixtures_total"], source["status"]))
    return 2 if report["dead_sources"] else 0


if __name__ == "__main__":
    sys.exit(main())
