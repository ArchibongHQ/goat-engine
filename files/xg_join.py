#!/usr/bin/env python3
"""Join fetched xG into the merged verdicts, with a freshness gate.

F12 (8 Dec 2026): the xG fetcher landed in the repo (PR #13) but nothing
ever called it, so no verdict has ever carried ``verdict["xg"]`` and the
``xg_10`` slip has always built empty. This script is the morning half
of the wiring. It runs after ``merge_main.py`` writes ``verdicts.json``
and before the story selector (pipeline step 6a):

1. FRESHNESS GATE — fails loudly, never silently reuses yesterday's
   values. The gate reads the prep manifest (``xg_prep_<date>.json``,
   written by ``xg_prep.py`` at the 22:00 prep run) and the fetched
   rows file (``xg_rows_<date>.json``). It FAILS (exit 1, verdicts.json
   left untouched, report written with status ``failed``) when:
     - the manifest is missing or unparseable (freshness unprovable);
     - the manifest's run_date is not today (yesterday's fetch);
     - the manifest status is not ``ok``/``partial`` (prep refused or
       failed outright);
     - the fetch stopped early mid-run (``stopped_early`` set — a 402
       OutOfCredits leaves a partial, day-stale picture);
     - the rows file is missing/unparseable, or carries zero rows for
       a day that requested teams.
   Match-row ``fetched_at`` age is deliberately NOT gated: a finished
   match's xG never changes, so the fetcher caches match rows forever
   by design. What goes stale is the SET of recent matches — a fetch
   that did not run today misses yesterday's finished matches — and
   that is exactly what the manifest run_date check catches. Team-page
   staleness is enforced inside the fetcher itself
   (``get_team_page`` returns None past ``TEAM_PAGE_CACHE_TTL_S`` =
   24h), so a stale team page can never contribute a row here.
2. JOIN — calls ``attach_xg`` (``xg_fetcher.py``) on every verdict
   with the FootyStats rows (default source) into ``verdict["xg"]``,
   then a second pass with the FotMob rows (appended by the 02:00
   fotmob_xg_refresh run) into ``verdict["xg_fotmob"]``. The no-mix
   rule: the second source lives in its own field, never averaged
   with the first, never written over it. A side with no rows gets
   ``None``: xG is never invented, never substituted from the other
   source. Partial coverage is honest, not a failure: the report
   counts verdicts/selections with and without xG per source, and
   the ``xg_10`` slip books short on the covered pool.
3. REPORT — writes ``xg_join_<date>.json`` with the gate outcome and
   the coverage counts, and prints one loud summary line.

A failed gate does NOT block the board: the pipeline logs the failure
and continues goals-only. What it must never do is join stale rows
and pretend they are today's.
"""

import argparse
import json
import math
import os
import sys
import threading
import time
from datetime import date, datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import xg_fetcher as xf

# Statuses the gate accepts. "partial" means some prep chunks were
# refused (over budget/credits) but at least one chunk landed fresh
# rows today; the join proceeds on the covered teams and the report
# carries the warning. Anything else is not fresh data.
ACCEPTED_STATUSES = ("ok", "partial")


def _load_json(path):
    with open(path) as f:
        return json.load(f)


def _parse_fetched_at(value):
    """Parse a row's fetched_at timestamp; None when absent/unparseable."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def check_freshness(manifest, rows, run_date):
    """The freshness gate. Returns (ok, failures, notes).

    ``manifest`` is the parsed ``xg_prep_<date>.json`` (or None when the
    file is missing/unparseable); ``rows`` is the parsed rows list (or
    None); ``run_date`` is the run's date as "YYYY-MM-DD". ``failures``
    is a list of loud, named reasons; empty means the gate passed.
    """
    failures, notes = [], []
    if not isinstance(manifest, dict):
        return False, ["manifest missing or unparseable: freshness "
                       "unprovable, refusing to join"], notes
    mdate = manifest.get("run_date")
    if mdate != run_date:
        failures.append(f"stale: manifest run_date {mdate!r} != run date "
                        f"{run_date!r} (yesterday's fetch — refusing to "
                        f"reuse it)")
    status = manifest.get("status")
    if status not in ACCEPTED_STATUSES:
        failures.append(f"prep status {status!r} is not fresh data "
                        f"(expected ok/partial)")
    if manifest.get("stopped_early") is not None:
        failures.append(f"fetch stopped early: {manifest.get('stopped_early')!r}")
    if status == "partial":
        notes.append("prep partial: some chunks refused; joining the "
                     "covered teams only, coverage will show it")
    if not isinstance(rows, list):
        failures.append("rows file missing or unparseable")
        return False, failures, notes
    requested = manifest.get("teams_requested", 0)
    with_rows = manifest.get("teams_with_rows", 0)
    if requested and not with_rows and not rows:
        failures.append(f"zero rows for {requested} requested team(s): "
                        f"total fetch failure")
    dated = sum(1 for r in rows if _parse_fetched_at(r.get("fetched_at")) is not None)
    if rows and dated == 0:
        failures.append("no row carries a parseable fetched_at: provenance "
                        "missing, refusing to join")
    elif rows and dated < len(rows):
        notes.append(f"{len(rows) - dated} of {len(rows)} rows lack a "
                     f"parseable fetched_at (dropped from provenance "
                     f"counts, still joined on their team/date)")
    return (not failures), failures, notes


def _valid_xg_value(value):
    """A found xG value: finite, non-bool, above zero. Zero, NaN,
    infinity, booleans and strings are placeholders or junk."""
    return (isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value) and value > 0)


def _valid_xg_block(block):
    """Both sides carry a valid xG value. A label alone, one side
    alone, or junk on either side is not found xG."""
    return (isinstance(block, dict)
            and _valid_xg_value(block.get("home"))
            and _valid_xg_value(block.get("away")))


def _is_real_xg_block(block):
    if not _valid_xg_block(block):
        return False
    source = str(block.get("source") or "").lower()
    return bool(source) and not any(
        word in source for word in
        ("apwin", "shadow", "proxy", "mirror", "not publicly"))


def _unique_verdicts(verdicts):
    """First row per eventId; rows with no eventId stay separate.

    B23: xg_join counted 159 raw rows while board honesty counted
    158 fixtures. One denominator basis everywhere: unique
    eventIds, with raw and duplicate rows named beside it."""
    raw = [v for v in verdicts or [] if isinstance(v, dict)]
    seen, unique = set(), []
    for i, v in enumerate(raw):
        key = v.get("eventId") or ("row", i)
        if key not in seen:
            seen.add(key)
            unique.append(v)
    return raw, unique


def _real_xg_union(verdicts):
    """Real xG found on either source, each fixture counted once.

    FootyStats (``xg``) and FotMob (``xg_fotmob``) stay in their
    own fields and are never averaged; the union is only the
    found count, so a FotMob-only board never quotes 0% real and
    a fixture covered by both is never double counted. APWin
    shadow and proxy/mirrored blocks never enter the union.
    """
    _raw, verdicts = _unique_verdicts(verdicts)
    found = selections = selections_found = 0
    for v in verdicts:
        has = (_is_real_xg_block(v.get("xg"))
               or _is_real_xg_block(v.get("xg_fotmob")))
        if has:
            found += 1
        if v.get("verdict") == "SELECTION":
            selections += 1
            if has:
                selections_found += 1
    return {
        "verdicts_with_real_xg": found,
        "verdicts_with_real_xg_rate": (
            round(found / len(verdicts), 4) if verdicts else None),
        "selections_with_real_xg": selections_found,
        "selections_with_real_xg_rate": (
            round(selections_found / selections, 4)
            if selections else None),
    }


def _valid_count(value, total):
    """True only for a plain int count inside 0..total. Booleans,
    floats (even whole ones), NaN and strings are not counts."""
    return (type(value) is int and type(total) is int
            and total >= 0 and 0 <= value <= total)


def join_xg(verdicts, rows, source="footystats", n=5, key="xg"):
    """Attach xG to every verdict in place. Returns coverage counts.

    ``key`` is the verdict field written ("xg" by default; D-26
    joins FotMob rows under "xg_fotmob" — own field, never mixed).
    """
    for v in verdicts or []:
        if isinstance(v, dict):
            xf.attach_xg(v, rows, source=source, n=n, key=key)
    raw, unique = _unique_verdicts(verdicts)
    with_xg = selections_with_xg = selections = 0
    for v in unique:
        has = _valid_xg_block(v.get(key))
        if has:
            with_xg += 1
        if v.get("verdict") == "SELECTION":
            selections += 1
            if has:
                selections_with_xg += 1
    # Per-board found-rate (Gap 3): N/M plus rate, None when the
    # denominator is 0 so an empty board never claims 0%.
    return {"verdicts": len(unique), "verdicts_with_xg": with_xg,
            "verdict_rows_raw": len(raw),
            "duplicate_verdict_rows": len(raw) - len(unique),
            "denominator_basis": "unique_event_id",
            "verdicts_with_xg_rate": (round(with_xg / len(unique), 4)
                                      if unique else None),
            "selections": selections,
            "selections_with_xg": selections_with_xg,
            "selections_with_xg_rate": (
                round(selections_with_xg / selections, 4)
                if selections else None)}


def _apwin_shadow_block(run_dir, verdicts=None, stamp=False):
    """APWin shadow coverage copied under its shadow label, or None.

    Shadow only: these counts are reported beside real xG found
    and never pooled into it (Gap 3).
    """
    try:
        shadow = _load_json(os.path.join(run_dir,
                                         "apwin_xg_shadow.json"))
    except (OSError, ValueError):
        return None
    cov = shadow.get("coverage") if isinstance(shadow, dict) else None
    if not isinstance(cov, dict):
        return None
    fixtures = cov.get("fixtures")
    both = cov.get("fixtures_both_teams")
    any_team = cov.get("fixtures_any_team")
    # Counts are plain ints inside their own denominator or they
    # are not quoted at all: a corrupt shadow file must not mint
    # a rate above 100% or borrow the board total.
    if not (type(fixtures) is int and fixtures >= 0):
        fixtures = None
    if not _valid_count(both, fixtures):
        both = None
    if not _valid_count(any_team, fixtures):
        any_team = None
    block = {
        "label": "shadow_only_unpromoted",
        "population": "full_fixtures",
        "denominator_basis": "unique_event_id",
        "fixtures": fixtures,
        "fixtures_both_teams": both,
        "fixtures_both_teams_rate": (
            round(both / fixtures, 4)
            if both is not None and fixtures else None),
        "fixtures_any_team": any_team,
    }
    if verdicts is not None:
        # Reconcile full-fixtures population against verdict population and,
        # on the success path, stamp the shadow so board honesty
        # counts the same fixtures (B23: audit 5/164 prep against
        # honesty 0/158 verdicts). Failed gate: stamp=False, the
        # verdicts file stays untouched and the block still names
        # both populations.
        try:
            import apwin_xg as _apwin
            rows = verdicts if stamp else [
                dict(v) for v in verdicts if isinstance(v, dict)]
            block["reconciliation"] = \
                _apwin.stamp_shadow_on_verdicts(rows, shadow)
        except Exception:
            block["reconciliation"] = None
    return block


def _apwin_fallback_block(verdicts, shadow):
    """APWin fallback after FootyStats and FotMob, shadow only.

    Counted only on fixtures with no real xG from either real
    source. APWin values stay in apwin_xg under their shadow
    label, never enter xg or xg_fotmob, and never change a pick.
    Promotion still needs its shadow bars and an owner decision.
    """
    _raw, unique = _unique_verdicts(verdicts)
    without_real = [v for v in unique if not (
        _is_real_xg_block(v.get("xg"))
        or _is_real_xg_block(v.get("xg_fotmob")))]
    found = sum(1 for v in without_real
                if _valid_xg_block(v.get("apwin_xg"))
                and (v.get("apwin_xg") or {}).get("label")
                == "shadow_only_unpromoted")
    if not found and isinstance(shadow, dict):
        # Failed gate path: verdicts stay untouched, so no stamp
        # exists to count. The shadow reconciliation already
        # counted both-teams fixtures on the verdict population.
        reconciled = (shadow.get("reconciliation") or {}).get(
            "verdict_both_teams")
        if _valid_count(reconciled, len(unique)):
            found = min(reconciled, len(without_real))
    return {
        "order": ["footystats", "fotmob", "apwin_shadow"],
        "status": "found" if found else "unavailable",
        "label": "shadow_only_unpromoted",
        "affects_selections": False,
        "fixtures": len(unique),
        "fixtures_without_real_xg": len(without_real),
        "fallback_found": found,
        "fallback_found_rate": (
            round(found / len(without_real), 4)
            if without_real else None),
        "provenance": {
            "source": "APWin",
            "method": "APWin season xG/xGA (method unknown, shadow)",
            "file": "apwin_xg_shadow.json",
            "per_fixture": "verdict apwin_xg.provenance home/away "
                           "slug, url, as_of, source, method",
        },
        "promotion": "shadow bars first, then owner decision; "
                     "never automatic",
    }


def _xg_zero_record(coverage, failures=None):
    """Loud record when a non-empty board has zero real xG."""
    total = coverage.get("verdicts") or 0
    if not total or coverage.get("verdicts_with_real_xg"):
        return None
    fallback = coverage.get("apwin_fallback") or {}
    return {
        "status": "xg_enrichment_failed",
        "fixtures": total,
        "real_xg_found": 0,
        "real_xg_rate": 0.0,
        "sources_tried": ["footystats", "fotmob", "apwin_shadow"],
        "apwin_shadow_fallback_found":
            fallback.get("fallback_found", 0),
        "apwin_shadow_label": "shadow_only_unpromoted",
        "failures": list(failures or []),
        "picks_unchanged": True,
        "disclosure": (
            "xG enrichment failed: 0 of "
            f"{total} fixtures have real xG from FootyStats or "
            "FotMob. APWin shadow fallback is reported beside "
            "real xG only and does not change picks. The board "
            "is goals only for xG inputs."),
    }


def _publish_xg_zero(run_dir, coverage, failures=None):
    """Put the loud zero record in coverage, coverage.json, health.

    coverage.json is merged only when acquire already wrote it;
    a join must not mint a fake acquisition coverage file. The
    join report and pipeline health always carry the record.
    """
    record = _xg_zero_record(coverage, failures=failures)
    if record is None:
        return None
    coverage["xg_enrichment_failed"] = record
    coverage_path = os.path.join(run_dir, "coverage.json")
    record["coverage_json_updated"] = False
    try:
        existing = _load_json(coverage_path)
        if isinstance(existing, dict):
            record["coverage_json_updated"] = True
            existing["xg_enrichment_failed"] = record
            tmp = coverage_path + ".tmp"
            with open(tmp, "w") as f:
                json.dump(existing, f, indent=1)
            os.replace(tmp, coverage_path)
    except (OSError, ValueError):
        record["coverage_json_updated"] = False
    try:
        import pipeline_health
        pipeline_health.record_health_event(
            run_dir, "xg_enrichment", "failed",
            detail=record["disclosure"], record=record)
    except Exception:
        pass
    print("XG_ENRICHMENT_FAILED: " + record["disclosure"])
    return record


def _failed_coverage(run_dir, verdicts_path):
    """Coverage block for a failed gate: honest zeros, labelled.

    Before this, a failed join wrote coverage {} and downstream
    could not tell 0 of 105 from not counted. Verdicts are read
    only to count them; they are never written on this path, no
    xG value is invented, and picks are unchanged. When the
    APWin shadow file is present its coverage counts are copied
    in under a shadow label only: APWin is unpromoted, its
    values never enter verdict["xg"] here."""
    total = raw_total = 0
    selections = 0
    verdicts = []
    try:
        vdata = _load_json(verdicts_path)
        verdicts = vdata if isinstance(vdata, list) else \
            (vdata.get("verdicts", []) if isinstance(vdata, dict) else [])
        _raw, _unique = _unique_verdicts(verdicts)
        total, raw_total = len(_unique), len(_raw)
        # Count selections too, on the same unique denominator:
        # 18 Dec quoted 0 selections on a board with 147.
        selections = sum(1 for v in _unique
                         if isinstance(v, dict)
                         and v.get("verdict") == "SELECTION")
    except (OSError, ValueError):
        total = raw_total = 0
        selections = 0
    coverage = {
        "verdicts": total,
        "verdict_rows_raw": raw_total,
        "duplicate_verdict_rows": raw_total - total,
        "denominator_basis": "unique_event_id",
        "verdicts_with_xg": 0,
        "verdicts_with_xg_rate": 0.0 if total else None,
        "selections": selections,
        "selections_with_xg": 0,
        "selections_with_xg_rate": 0.0 if selections else None,
        "fotmob": {"verdicts": total, "verdicts_with_xg": 0,
                   "verdicts_with_xg_rate": 0.0 if total else None,
                   "selections": selections, "selections_with_xg": 0,
                   "selections_with_xg_rate":
                       0.0 if selections else None},
        "fotmob_rows": 0,
        "verdicts_with_real_xg": 0,
        "verdicts_with_real_xg_rate": 0.0 if total else None,
        "selections_with_real_xg": 0,
        "selections_with_real_xg_rate": 0.0 if selections else None,
        "coverage_mode": "unavailable_goals_only",
        "disclosure": ("xG unavailable: the freshness gate refused "
                       "the prep fetch, no stale xG was joined, and "
                       "the board shipped goals-only; no pick carries "
                       "an xG input"),
        "picks_unchanged": True,
    }
    shadow = _apwin_shadow_block(run_dir, verdicts=verdicts)
    if shadow is not None:
        coverage["apwin_shadow"] = shadow
    coverage["apwin_fallback"] = _apwin_fallback_block(
        verdicts, shadow)
    return coverage


def resolve_run_date(run_dir, explicit=None):
    """Run date for the join. The day folder is named by date,
    but revised and final boards live in subfolders such as
    final-1710, whose basename is not a date. Fall back to the
    parent folder name, then give up loudly: guessing a date
    would risk joining stale rows."""
    if explicit:
        return explicit
    run_dir = os.path.normpath(run_dir)
    for name in (os.path.basename(run_dir),
                 os.path.basename(os.path.dirname(run_dir))):
        try:
            date.fromisoformat(name)
            return name
        except ValueError:
            continue
    return None

def _real_sleep(seconds):
    # Event.wait waits in real time even when other code has
    # replaced time.sleep on the shared stdlib module, which
    # several suite tests do. An instant sleep here turned
    # the poll below into a busy loop that read the manifest
    # mid-write and gave up on a torn read.
    threading.Event().wait(seconds)


def _real_clock():
    # The same underlying monotonic clock, read directly, so
    # a patched time.monotonic cannot freeze the wait budget.
    return time.clock_gettime(time.CLOCK_MONOTONIC)


def _wait_for_prep(manifest_path, rows_path, wait_s,
                   poll_s=5.0, sleep=_real_sleep,
                   clock=_real_clock):
    """Wait bounded for a started prep to finish.

    The early join on 31 December 2026 raced a prep that was
    still running and read started as failed data. A started
    manifest now waits up to wait_s for a terminal status.
    Timeout returns the last read pair, so the freshness gate
    still fails closed with its named failures. Stale rows
    are never joined.

    The poll interval is capped at a tenth of the wait budget.
    A fixed five second poll against a five second wait woke
    exactly at the deadline, so a prep that finished in a
    fraction of a second was only seen at the boundary and
    any scheduling delay read it as still started. The
    production wait is long, so its poll stays five seconds;
    a short wait now polls in proportion and returns as soon
    as the prep finishes.
    """
    try:
        wait = float(wait_s or 0)
    except (TypeError, ValueError, OverflowError):
        wait = 0.0
    if not math.isfinite(wait) or wait < 0:
        wait = 0.0
    wait = min(wait, 3600.0)
    if wait > 0:
        poll_s = min(poll_s, max(0.05, wait / 10.0))
    deadline = clock() + wait
    while True:
        manifest = rows = None
        try:
            manifest = _load_json(manifest_path)
        except (OSError, ValueError):
            manifest = None
        try:
            data = _load_json(rows_path)
            rows = data.get("rows") if isinstance(data, dict) else None
        except (OSError, ValueError):
            rows = None
        # A non-dictionary manifest is unparseable data, not a
        # crash: status stays unknown here and the freshness
        # gate fails closed by name on the returned pair.
        status = (manifest if isinstance(manifest, dict)
                  else {}).get("status")
        if status != "started" or clock() >= deadline:
            return manifest, rows
        sleep(min(poll_s, max(0.0, deadline - clock())))


MAX_WAIT_SECONDS = 3600.0


def _bounded_wait_seconds(wait_seconds):
    """Clamp a prep wait finite, non-negative, capped."""
    if wait_seconds is None:
        wait_seconds = os.environ.get(
            "GOAT_XG_JOIN_WAIT_SECONDS") or 1200
    try:
        value = float(wait_seconds)
    except (TypeError, ValueError, OverflowError):
        return 1200.0
    if not math.isfinite(value):
        return 1200.0
    return min(max(value, 0.0), MAX_WAIT_SECONDS)


def run(run_dir, run_date, source="footystats", n=5,
        verdicts_name="verdicts.json", wait_prep_s=None,
        wait_seconds=None):
    if wait_seconds is not None:
        wait_prep_s = _bounded_wait_seconds(wait_seconds)
    elif wait_prep_s is None:
        wait_prep_s = _bounded_wait_seconds(None)
    """Run the gate + join. Returns (exit_code, report dict).

    On gate failure the report is returned with status ``failed`` and
    verdicts.json is NOT touched. On success verdicts.json is rewritten
    in place (same top-level shape, ``xg`` added per verdict) and the
    report carries status ``ok`` with coverage counts.
    """
    manifest_path = os.path.join(run_dir, f"xg_prep_{run_date}.json")
    rows_path = os.path.join(run_dir, f"xg_rows_{run_date}.json")
    verdicts_path = os.path.join(run_dir, verdicts_name)
    report_path = os.path.join(run_dir, f"xg_join_{run_date}.json")

    manifest, rows = _wait_for_prep(
        manifest_path, rows_path, wait_prep_s)

    ok, failures, notes = check_freshness(manifest, rows, run_date)
    report = {
        "date": run_date,
        "status": "ok" if ok else "failed",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(
            timespec="seconds").replace("+00:00", "Z"),
        "source": source,
        "recent_n": n,
        "freshness": {
            "manifest_run_date": (manifest if isinstance(manifest, dict) else {}).get("run_date"),
            "manifest_status": (manifest if isinstance(manifest, dict) else {}).get("status"),
            "stopped_early": (manifest if isinstance(manifest, dict) else {}).get("stopped_early"),
            "rows_in_file": len(rows) if isinstance(rows, list) else 0,
            "failures": failures,
            "notes": notes,
        },
        "coverage": {},
    }
    if not ok:
        report["coverage"] = _failed_coverage(run_dir, verdicts_path)
        _publish_xg_zero(run_dir, report["coverage"],
                         failures=failures)
        with open(report_path, "w") as f:
            json.dump(report, f, indent=1)
        print("XG_JOIN FAILED: " + "; ".join(failures))
        print(f"wrote {report_path} (status failed); {verdicts_name} untouched")
        return 1, report

    try:
        vdata = _load_json(verdicts_path)
    except (OSError, ValueError) as e:
        report["status"] = "failed"
        report["freshness"]["failures"] = [
            f"{verdicts_name} missing or unparseable: {e}"]
        with open(report_path, "w") as f:
            json.dump(report, f, indent=1)
        print(f"XG_JOIN FAILED: {verdicts_name} missing or unparseable: {e}")
        return 1, report

    if isinstance(vdata, list):
        verdicts = vdata
        wrap = None
    elif isinstance(vdata, dict):
        verdicts = vdata.get("verdicts", [])
        wrap = vdata
    else:
        verdicts, wrap = [], None

    # D-73 quarantine: wrong-team rows (team matches neither side,
    # e.g. the 11 Dec Persiku Kudus / Odense row) never join. They
    # are counted and named in coverage, not silently dropped, and
    # provenance for surviving rows is untouched (real/proxy/
    # mirrored/none exactly as fetched).
    quarantined = []
    clean_rows = []
    for r in rows:
        reason = xf.row_team_quarantine(r)
        if reason:
            quarantined.append({"team": r.get("team"),
                                "home": r.get("home"),
                                "away": r.get("away"),
                                "source": r.get("source"),
                                "reason": reason})
        else:
            clean_rows.append(r)
    rows = clean_rows
    coverage = join_xg(verdicts, rows, source=source, n=n)
    coverage["quarantined_rows"] = quarantined
    # D-26: second source, own field, never mixed. FotMob rows appended
    # by the 02:00 fotmob_xg_refresh run join under "xg_fotmob"; the
    # FootyStats field above is untouched. The block is always present
    # in the report — 0 rows is a visible fact, not an absence.
    fotmob_rows = [r for r in rows if r.get("source") == "fotmob"]
    coverage["fotmob"] = join_xg(verdicts, fotmob_rows, source="fotmob",
                                 n=n, key="xg_fotmob")
    coverage["fotmob_rows"] = len(fotmob_rows)
    # Union real found count (either source, once per fixture) so
    # downstream quotes never read FootyStats-only as real xG.
    coverage.update(_real_xg_union(verdicts))
    coverage["teams_requested"] = (manifest if isinstance(manifest, dict) else {}).get("teams_requested")
    coverage["teams_with_rows"] = (manifest if isinstance(manifest, dict) else {}).get("teams_with_rows")
    coverage["rows_joined"] = len(rows)
    # APWin shadow beside real xG found, labelled, never pooled.
    shadow = _apwin_shadow_block(run_dir, verdicts=verdicts,
                                 stamp=True)
    if shadow is not None:
        coverage["apwin_shadow"] = shadow
    # Third in order, after FootyStats then FotMob. Shadow only:
    # counted on fixtures with no real xG, never pooled into it.
    coverage["apwin_fallback"] = _apwin_fallback_block(
        verdicts, shadow)
    _publish_xg_zero(run_dir, coverage, failures=failures)
    report["coverage"] = coverage

    if wrap is None:
        out = verdicts
    else:
        wrap["verdicts"] = verdicts
        out = wrap
    with open(verdicts_path, "w") as f:
        json.dump(out, f, indent=2)
    with open(report_path, "w") as f:
        json.dump(report, f, indent=1)
    print(f"XG_JOIN ok: {coverage['verdicts_with_xg']}/{coverage['verdicts']} "
          f"verdicts with xG ({coverage['selections_with_xg']}/"
          f"{coverage['selections']} selections); "
          f"teams {coverage['teams_with_rows']}/{coverage['teams_requested']}; "
          f"FotMob xg_fotmob on {coverage['fotmob']['verdicts_with_xg']}/"
          f"{coverage['fotmob']['verdicts']} verdicts "
          f"({coverage['fotmob_rows']} rows)")
    if notes:
        print("XG_JOIN notes: " + "; ".join(notes))
    print(f"wrote {report_path}; {verdicts_name} updated in place")
    return 0, report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-dir", required=True,
                    help="run folder (verdicts.json + xg_rows_<date>.json + "
                         "xg_prep_<date>.json live here)")
    ap.add_argument("--date", default=None,
                    help="run date YYYY-MM-DD (default: run folder basename)")
    ap.add_argument("--source", default="footystats",
                    help="xG source to join (default: footystats; one "
                         "source only — the no-mix rule)")
    ap.add_argument("--verdicts", default="verdicts.json",
                    help="verdicts file in the run folder "
                         "(early pass: early_verdicts.json)")
    ap.add_argument("--n", type=int, default=xf.DEFAULT_RECENT_N,
                    help="recent matches per team (default: 5)")
    try:
        wait_default = float(
            os.environ.get("XG_JOIN_WAIT_PREP_S") or 1800)
    except (TypeError, ValueError, OverflowError):
        wait_default = 1800.0
    if not math.isfinite(wait_default) or wait_default < 0:
        wait_default = 1800.0
    ap.add_argument(
        "--wait-prep-s", type=float,
        default=min(wait_default, 3600.0),
        help="bounded wait for a started prep manifest "
             "(default 1800 seconds, capped 3600)")
    args = ap.parse_args(argv)
    run_date = resolve_run_date(args.run_dir, args.date)
    if run_date is None:
        ap.error("cannot derive run date from the run folder name; "
                 "pass --date YYYY-MM-DD")
    try:
        date.fromisoformat(run_date)
    except ValueError:
        ap.error(f"--date {run_date!r} is not YYYY-MM-DD")
    code, _report = run(args.run_dir, run_date,
                        source=args.source, n=args.n,
                        verdicts_name=args.verdicts,
                        wait_prep_s=args.wait_prep_s)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
