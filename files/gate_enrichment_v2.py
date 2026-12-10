#!/usr/bin/env python3
"""Hard gate: analysis must NOT start without complete v2 enrichment.

G.O.A.T. daily pipeline, enrich-v2 fix package (6 Dec 2026, landed
7 Dec 2026). Lives in the files dir beside acquire.py / enrich_v2.py.
Run as an explicit step in the daily-oracle-pipeline cron stage plan,
between the enrich re-run slot and analysis (see
docs/enrich-v2-gate-cron-step.md for the cron-body patch draft).

WHY THIS GATE EXISTS
--------------------
On 6 Dec 2026 enrich_v2.py (4,679 match-statistics + 9,019 timelines,
fetched strictly sequentially inside a 60-minute Stage 4 cap) started late
(05:03, after four VM restarts) and timed out at ~600/9,019 timelines.
Nothing stopped analysis proceeding without the v2 data. This gate is the
rule that would have caught that: no complete enrichment_v2.json, no board.

WHAT IT CHECKS (in order; first failure stops the gate)
------------------------------------------------------
1. events.json exists and yields >= 1 eventId (streamed, never fully
   loaded -- see below).
2. enrichment_v2.json exists, parses as JSON, is a dict keyed by
   sr:match:<id>, and its key SET equals the events.json eventId set
   (count match alone is not enough: one missing + one extra fixture
   would pass a count check).
3. coverage_v2.json exists, parses, and carries the fields the gate reads
   (date, generated_at_utc, events_total,
   match_statistics_unique_ids_needed / _with_data,
   timeline_unique_ids_needed / _with_data).
4. Staleness: coverage["date"] == run date AND generated_at_utc falls
   inside the run window in WAT (run date or the next day, see
   STALENESS SEMANTICS below) AND no older than 12 h before the gate
   runs AND not in the future (5 min clock-skew allowance). A complete
   yesterday file in today's folder must NOT pass.
5. Aggregate completeness, on PARSED-WITH-DATA counts only:
   timelines >= 99.5% parsed, stats >= 99.9% parsed.
   (6 Dec live: timelines 9,017/9,019 = 99.98%, stats 4,679/4,679 = 100%.)
6. Fixture-level floor: >= 99% of target fixtures have BOTH stats data
   and timeline data in their enrichment record (see predicates below).
   An aggregate can hide one league's ids all missing.
7. Cross-check: a sample of enrichment records carries retrieved_at
   inside the run window in WAT (catches a fresh coverage file paired
   with stale records).
8. Season attack coverage (F-230, 7 Dec 2026): goals_scored_per_match
   must not be absent slate-wide. On 7 Dec it occurred 0 times in
   enrichment_v2.json, so every fixture's season lambda was None and
   the split fell back to halves-only data. The gate fails the run if
   NO fixture carries the key with a value for either team.

DENOMINATOR: events.json, NOT fixtures.json
--------------------------------------------
fixtures.json is the raw sweep (648 on 6 Dec) including the 27 fixtures
the pipeline deliberately drops (SRL simulated fixtures etc.). events.json
(621 on 6 Dec) is the in-scope set after the SRL guard and filters -- the
enrichment target. Gating on fixtures.json would demand data for fixtures
the pipeline excluded on purpose.

STALENESS SEMANTICS — WAT DATES, NOT THE UTC CALENDAR DATE
------------------------------------------------------------
generated_at_utc is a UTC timestamp, but the run lives in WAT
(Africa/Lagos, UTC+1, no DST). The original gate compared the UTC
calendar date of generated_at_utc to the run date. That breaks the
repair path on a >24 h-late night: a repair re-run finishing after
01:00 WAT carries the NEXT UTC date, so the gate rejects a fresh file
-- and re-running enrich cannot fix it, because the new file carries
the same next-day UTC date. WITHHELD on a fresh file, forever.

The fix (review finding 3a): convert generated_at_utc to WAT and
require it to fall inside the run window -- run date 00:00 WAT
through the next day 12:00 WAT -- i.e. its WAT date is the run date
OR the next day, and it is no later than next-day 12:00 WAT. The
12 h MAX_AGE_HOURS bound against gate time still caps recency, and
the 5-minute future-skew guard is unchanged. The anchor that keeps a
stale yesterday file out is the coverage "date" field, which must
equal the run date: enrich_v2.py writes it from the run date, so a
repair re-run writes the run date even when it finishes after
midnight, while a yesterday file left in today's folder still says
yesterday (matrix case e). The same WAT rule applies to the
retrieved_at sample (check 7): a repair re-run after 01:00 WAT writes
next-day-UTC timestamps on the records it freshly fetches, and the
old UTC-date comparison would have blocked on those too.

PARSED-WITH-DATA, NEVER CALL COUNTS
-----------------------------------
coverage_v2.json also carries *_calls dicts (fetched / cache_hit /
failed / exception_doc). The gate NEVER uses them: an exception doc counts
as "fetched" but carries no data. The gate reads only
*_unique_ids_needed and *_unique_ids_with_data. (There is no
"parsed_stats" / "parsed_timeline" key in the live coverage file -- those
plan words map to the *_unique_ids_with_data fields; see REPORT.md.)

KNOWN LIMIT (review finding 3c): "parsed-with-data" counts any doc
that parses to a dict, including an empty-statistics doc or an
empty-events timeline -- the counts the gate trusts cannot tell a
thin doc from a full one. Exception docs are correctly excluded
(they do not parse to a dict). No evidence this bit on 6 Dec; it is
recorded here and in REPORT.md as a known limit, not fixed here.

PER-RECORD PREDICATES (fixture-level floor)
-------------------------------------------
- has stats data: non_goal_rates.home.matches_with_data >= 1 OR
  non_goal_rates.away.matches_with_data >= 1 (last-5 match_statistics).
- has timeline data: goal_timing.home.matches_with_data >= 1 OR
  goal_timing.away.matches_with_data >= 1 (last-10 stats_match_timeline).
A fixture missing from enrichment_v2.json counts as having neither.
Verified against the live 6 Dec file: 621/621 records have both
(100.0%), so the live file passes the floor with margin.

PRESENCE-ONLY FLOOR (review finding 3b): the floor above is a
presence check, NOT a sufficiency/depth check. A fixture counts as
having data if EITHER team has >= 1 match with data -- so a fixture
with 1/5 stats and 1/10 timelines passes it. No depth term (e.g.
>= 3 matches) is added: the aggregate thresholds (timelines
>= 99.5%, stats >= 99.9%) are the real bar, and downstream thin-data
handling (rule 21 / combined-score Data component) mitigates thin
fixtures. The floor exists to catch a concentrated outage the
aggregates hide (one league's ids all missing), not to certify
per-fixture depth.

MEMORY: DO NOT json.load events.json
------------------------------------
events.json is 877 MB on 6 Dec; json.load on it OOM-kills this VM
(verified 6 Dec ~08:15 WAT: the load was SIGKILLed). The gate extracts
eventIds by streaming the file in 1 MB chunks with a regex. enrichment_v2
json (79 MB) IS loaded whole -- that load is proven fine on this VM and
is the same pattern the batch drivers already use.

FAILURE SEMANTICS (same pattern as the odds gate, acquire.py ~806-870)
----------------------------------------------------------------------
- Exit non-zero (1 = blocked, 2 = usage error). Non-zero stops analysis;
  there is NO override flag.
- Writes a distinct marker file GATE-BLOCKED-V2 in the run folder -- NOT
  the odds gate's GATE-BLOCKED (reusing that filename would conflate two
  different blocks). Plain-text marker, same convention as the odds gate
  (open(..., "w") in the run folder).
- Writes a JSON record gate_enrichment_v2_<date>.json (PASS and BLOCKED)
  so the coordinator / watcher / WITHHELD path can read the failing check
  mechanically.
- Prints a one-line alert naming the failing check (stdout + stderr).
- On PASS, a stale GATE-BLOCKED-V2 marker from an earlier failed attempt
  is removed -- otherwise a retry-then-pass would stay blocked forever.
- Repair path (retry-then-WITHHELD, no hard stop on first failure): the
  coordinator re-runs enrich_v2.py ONCE (cache-resume: it only fetches
  what is missing, so the re-run is minutes, not another full run), then
  re-runs this gate. If still blocked, emit WITHHELD (emit_withheld.py)
  -- do not analyse, do not book from this enrichment.

The 120-minute Stage 4 cap (acquire.py) is a ceiling on one enrich run,
not a scheduled slot; the repair re-run fits the 20-minute repair slot
because cache-resume makes it incremental. See REPORT.md for the full
cap/slot reconciliation.

USAGE
-----
    python3 gate_enrichment_v2.py --run-dir ~/workspace/daily-runs/2026-12-06 [--date 2026-12-06]
Run dir may also come from $GOAT_RUN_DIR; --date defaults to the run
folder's basename. Stdlib only; flat script WITH a main() guard, so it is
safe to import (unlike enrich_v2.py / analyse_batch4.py). Tests invoke it
via subprocess only, per the fix-package test convention.
"""

import json
import os
import re
import sys
from datetime import date, datetime, time, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
    WAT = ZoneInfo("Africa/Lagos")
except Exception:  # tzdata absent: WAT is UTC+1 year-round (no DST),
    # so a fixed offset is identical.
    WAT = timezone(timedelta(hours=1), "WAT")

# Fixed thresholds, amended plan section B (6 Dec 2026 reviews).
TIMELINE_MIN = 0.995   # timelines parsed-with-data / needed
STATS_MIN = 0.999      # stats parsed-with-data / needed
FIXTURE_FLOOR = 0.99   # target fixtures with BOTH stats and timeline data
MAX_AGE_HOURS = 12     # generated_at_utc no older than this at gate time
FUTURE_SKEW_MINUTES = 5
MARKER = "GATE-BLOCKED-V2"

EVENT_ID_RE = re.compile(r'"eventId"\s*:\s*"(sr:match:\d+)"')
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _parse_ts(value):
    """Parse an ISO-8601 timestamp ('...Z' or '+00:00'); None if bad.

    A naive value (no suffix) is read as UTC: the live files always
    carry 'Z', and this keeps a missing suffix from crashing the gate
    on an aware/naive comparison or from making .astimezone() assume
    the machine's local zone.
    """
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _now_utc():
    """Gate-run time. GOAT_GATE_NOW (ISO UTC) overrides it -- test-only:
    the matrix harness sets it to simulate a gate run after midnight
    (case h1, a repair finishing after 01:00 WAT). Never set in
    production; nothing in the live pipeline sets it."""
    override = os.environ.get("GOAT_GATE_NOW")
    if override:
        parsed = _parse_ts(override)
        if parsed is not None:
            return parsed
    return datetime.now(timezone.utc)


def _matches_with_data(block, side):
    """matches_with_data for one team side of a stats/timeline block."""
    if not isinstance(block, dict):
        return 0
    try:
        return int((block.get(side) or {}).get("matches_with_data") or 0)
    except (TypeError, ValueError):
        return 0


def _has_stats(rec):
    ngr = rec.get("non_goal_rates") if isinstance(rec, dict) else None
    if not isinstance(ngr, dict):
        return False
    return max(_matches_with_data(ngr, "home"),
               _matches_with_data(ngr, "away")) >= 1


def _has_timeline(rec):
    gt = rec.get("goal_timing") if isinstance(rec, dict) else None
    if not isinstance(gt, dict):
        return False
    return max(_matches_with_data(gt, "home"),
               _matches_with_data(gt, "away")) >= 1


def load_event_ids(path):
    """Stream eventIds out of events.json without loading it whole.

    events.json is ~877 MB on 6 Dec; a full json.load OOM-kills this VM.
    A 64-char overlap between chunks keeps an id split across a chunk
    boundary from being missed.
    """
    ids = set()
    overlap = ""
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        while True:
            chunk = fh.read(1 << 20)
            if not chunk:
                break
            buf = overlap + chunk
            ids.update(EVENT_ID_RE.findall(buf))
            overlap = buf[-64:]
    return ids


def _load_json(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def run_gate(run_dir, run_date):
    """Run every check in order. Returns (passed, results, failing)."""
    results = []  # (check, passed, detail)

    def check(name, passed, detail):
        results.append({"check": name, "passed": bool(passed),
                        "detail": detail})
        return bool(passed)

    events_path = os.path.join(run_dir, "events.json")
    enrich_path = os.path.join(run_dir, "enrichment_v2.json")
    coverage_path = os.path.join(run_dir, "coverage_v2.json")

    # 1. events.json: present, yields eventIds (streamed).
    if not os.path.exists(events_path):
        check("events_present", False, "events.json missing in run folder")
        return False, results, results[-1]
    try:
        event_ids = load_event_ids(events_path)
    except OSError as exc:
        check("events_present", False, "events.json unreadable: %s" % exc)
        return False, results, results[-1]
    if not event_ids:
        check("events_present", False,
              "events.json yielded 0 eventIds (empty or malformed)")
        return False, results, results[-1]
    if not check("events_present", True,
                 "%d eventIds in events.json" % len(event_ids)):
        return False, results, results[-1]

    # 2. enrichment_v2.json: present, parses, dict, key set == events set.
    if not os.path.exists(enrich_path):
        check("enrichment_present", False,
              "enrichment_v2.json missing in run folder")
        return False, results, results[-1]
    try:
        enrich = _load_json(enrich_path)
    except (OSError, ValueError) as exc:
        check("enrichment_present", False,
              "enrichment_v2.json unparseable (truncated?): %s" % exc)
        return False, results, results[-1]
    if not isinstance(enrich, dict):
        check("enrichment_present", False,
              "enrichment_v2.json is %s, expected a dict keyed by sr:match:"
              % type(enrich).__name__)
        return False, results, results[-1]
    enrich_keys = set(enrich.keys())
    missing = event_ids - enrich_keys
    extra = enrich_keys - event_ids
    if missing or extra:
        check("enrichment_fixture_match", False,
              "enrichment has %d records for %d events: %d event(s) "
              "missing (%s), %d extra (%s)"
              % (len(enrich_keys), len(event_ids), len(missing),
                 ", ".join(sorted(missing)[:3]),
                 len(extra), ", ".join(sorted(extra)[:3])))
        return False, results, results[-1]
    if not check("enrichment_fixture_match", True,
                 "%d enrichment records match %d events"
                 % (len(enrich_keys), len(event_ids))):
        return False, results, results[-1]

    # 3. coverage_v2.json: present, parses, carries the gate's fields.
    if not os.path.exists(coverage_path):
        check("coverage_present", False, "coverage_v2.json missing")
        return False, results, results[-1]
    try:
        cov = _load_json(coverage_path)
    except (OSError, ValueError) as exc:
        check("coverage_present", False,
              "coverage_v2.json unparseable: %s" % exc)
        return False, results, results[-1]
    if not isinstance(cov, dict):
        check("coverage_present", False,
              "coverage_v2.json is %s, expected a dict"
              % type(cov).__name__)
        return False, results, results[-1]
    required = ("date", "generated_at_utc", "events_total",
                "match_statistics_unique_ids_needed",
                "match_statistics_unique_ids_with_data",
                "timeline_unique_ids_needed",
                "timeline_unique_ids_with_data")
    absent = [k for k in required if k not in cov]
    if absent:
        check("coverage_fields", False,
              "coverage_v2.json missing field(s): %s" % ", ".join(absent))
        return False, results, results[-1]
    if not check("coverage_fields", True,
                 "all %d gate fields present" % len(required)):
        return False, results, results[-1]

    # Denominator consistency: coverage must describe THIS events.json.
    if cov.get("events_total") != len(event_ids):
        check("coverage_denominator", False,
              "coverage events_total=%r but events.json has %d events"
              % (cov.get("events_total"), len(event_ids)))
        return False, results, results[-1]
    if not check("coverage_denominator", True,
                 "coverage events_total=%d matches events.json"
                 % len(event_ids)):
        return False, results, results[-1]

    # 4. Staleness: coverage date anchors the file to the run; the
    # generated timestamp must fall inside the run window in WAT
    # (run date 00:00 WAT through next day 12:00 WAT). See the
    # STALENESS SEMANTICS section in the module docstring.
    gen = _parse_ts(cov.get("generated_at_utc"))
    now = _now_utc()
    run_day = date.fromisoformat(run_date)
    next_day = run_day + timedelta(days=1)
    window_end = datetime.combine(next_day, time(12, 0), tzinfo=WAT)
    if cov.get("date") != run_date:
        check("staleness", False,
              "coverage date=%r, run date=%s (stale file)"
              % (cov.get("date"), run_date))
        return False, results, results[-1]
    if gen is None:
        check("staleness", False,
              "generated_at_utc=%r is not a parseable timestamp"
              % (cov.get("generated_at_utc"),))
        return False, results, results[-1]
    gen_wat = gen.astimezone(WAT)
    if gen_wat.date() not in (run_day, next_day):
        check("staleness", False,
              "generated_at_utc=%s is %s WAT, outside the run window "
              "(run date %s WAT)"
              % (cov.get("generated_at_utc"),
                 gen_wat.strftime("%Y-%m-%d %H:%M"), run_date))
        return False, results, results[-1]
    if gen > window_end:
        check("staleness", False,
              "generated_at_utc=%s is after the run window ends "
              "(%s WAT)"
              % (cov.get("generated_at_utc"),
                 window_end.strftime("%Y-%m-%d %H:%M")))
        return False, results, results[-1]
    if gen > now + timedelta(minutes=FUTURE_SKEW_MINUTES):
        check("staleness", False,
              "generated_at_utc=%s is in the future"
              % cov.get("generated_at_utc"))
        return False, results, results[-1]
    if now - gen > timedelta(hours=MAX_AGE_HOURS):
        check("staleness", False,
              "generated_at_utc=%s is %.1f h old (> %d h)"
              % (cov.get("generated_at_utc"),
                 (now - gen).total_seconds() / 3600, MAX_AGE_HOURS))
        return False, results, results[-1]
    if not check("staleness", True,
                 "coverage date=%s, generated_at_utc=%s (%s WAT, %.1f h old)"
                 % (cov.get("date"), cov.get("generated_at_utc"),
                    gen_wat.strftime("%Y-%m-%d %H:%M"),
                    (now - gen).total_seconds() / 3600)):
        return False, results, results[-1]

    # 5. Aggregate completeness on parsed-with-data counts (never calls).
    stats_needed = cov.get("match_statistics_unique_ids_needed")
    stats_have = cov.get("match_statistics_unique_ids_with_data")
    tl_needed = cov.get("timeline_unique_ids_needed")
    tl_have = cov.get("timeline_unique_ids_with_data")
    for label, have, needed in (("stats", stats_have, stats_needed),
                                ("timelines", tl_have, tl_needed)):
        if (not isinstance(needed, int) or not isinstance(have, int)
                or needed <= 0 or have < 0 or have > needed):
            check("completeness_%s" % label, False,
                  "%s counts invalid: with_data=%r needed=%r"
                  % (label, have, needed))
            return False, results, results[-1]
    stats_ratio = stats_have / stats_needed
    if stats_ratio < STATS_MIN:
        check("completeness_stats", False,
              "stats completeness %.2f%% < %.1f%% (%d/%d with data)"
              % (stats_ratio * 100, STATS_MIN * 100,
                 stats_have, stats_needed))
        return False, results, results[-1]
    if not check("completeness_stats", True,
                 "stats %.2f%% (%d/%d)" % (stats_ratio * 100,
                                           stats_have, stats_needed)):
        return False, results, results[-1]
    tl_ratio = tl_have / tl_needed
    if tl_ratio < TIMELINE_MIN:
        check("completeness_timelines", False,
              "timeline completeness %.2f%% < %.1f%% (%d/%d with data)"
              % (tl_ratio * 100, TIMELINE_MIN * 100, tl_have, tl_needed))
        return False, results, results[-1]
    if not check("completeness_timelines", True,
                 "timelines %.2f%% (%d/%d)" % (tl_ratio * 100,
                                               tl_have, tl_needed)):
        return False, results, results[-1]

    # 6. Fixture-level floor: >= 99% of events have BOTH stats + timeline.
    both = sum(1 for eid in event_ids
               if _has_stats(enrich[eid]) and _has_timeline(enrich[eid]))
    floor_ratio = both / len(event_ids)
    if floor_ratio < FIXTURE_FLOOR:
        check("fixture_floor", False,
              "only %d/%d fixtures (%.2f%%) have both stats and timeline "
              "data, floor is %.0f%%"
              % (both, len(event_ids), floor_ratio * 100,
                 FIXTURE_FLOOR * 100))
        return False, results, results[-1]
    if not check("fixture_floor", True,
                 "%d/%d fixtures (%.2f%%) have both stats and timeline data"
                 % (both, len(event_ids), floor_ratio * 100)):
        return False, results, results[-1]

    # 7. Cross-check: sampled records' retrieved_at is inside the run
    # window in WAT (same rule as staleness: run date or next day --
    # a repair re-run after 01:00 WAT writes next-day-UTC timestamps
    # on the records it freshly fetches).
    sample = sorted(enrich_keys)[:5]
    bad = []
    for eid in sample:
        ts = _parse_ts(enrich[eid].get("retrieved_at")
                       if isinstance(enrich[eid], dict) else None)
        if ts is None or ts.astimezone(WAT).date() not in (run_day,
                                                           next_day):
            bad.append(eid)
    if bad:
        check("retrieved_at_sample", False,
              "sampled record(s) %s have retrieved_at outside the run "
              "window (run date %s WAT)"
              % (", ".join(bad), run_date))
        return False, results, results[-1]
    if not check("retrieved_at_sample", True,
                 "%d sampled records retrieved inside the run window (WAT)"
                 % len(sample)):
        return False, results, results[-1]

    # 8. Season attack coverage (F-230, 7 Dec 2026): the season attack
    # input goals_scored_per_match must not be absent slate-wide. On
    # 7 Dec it occurred 0 times in enrichment_v2.json -- the writer
    # never wrote the key -- so every fixture's season lambda was None
    # and the split fell back to halves-only data. Fail the run if NO
    # fixture carries the key with a value for either team. (A single
    # missing team is not a failure: find_unique returns None for
    # teams absent from the uniqueteamstats doc, and the defensive
    # goals_conceded_per_match covered only 177/202 team-slots on
    # 7 Dec. The check catches the writer-omission class, not thin
    # coverage -- thin fixtures are the analysis layer's job.)
    n_gs = 0
    for eid in event_ids:
        att = (enrich[eid].get("enrichment") or {}).get("attacking") or {}
        for side in ("home", "away"):
            val = (att.get(side) or {}).get("goals_scored_per_match") or {}
            if isinstance(val, dict) and val.get("value") is not None:
                n_gs += 1
                break
    if n_gs == 0:
        check("season_attack_coverage", False,
              "goals_scored_per_match absent slate-wide (0/%d fixtures "
              "carry a season attack value) -- season lambdas would "
              "all be None (F-230)" % len(event_ids))
        return False, results, results[-1]
    if not check("season_attack_coverage", True,
                 "%d/%d fixtures carry goals_scored_per_match"
                 % (n_gs, len(event_ids))):
        return False, results, results[-1]

    return True, results, None


def load_enrichment_summary(run_dir):
    """Read enrichment_summary.json (D-28) if the enricher wrote one.

    Returns the summary dict, or {} when the file is missing, unparseable,
    or the wrong shape. The gate never fails for a missing summary — the
    summary is reporting, not a gate input; all gate checks stay hard.
    """
    path = os.path.join(run_dir, "enrichment_summary.json")
    try:
        with open(path, encoding="utf-8") as fh:
            summary = json.load(fh)
    except (OSError, ValueError):
        return {}
    if not isinstance(summary, dict):
        return {}
    return summary


def _write_record(run_dir, run_date, passed, results, failing, summary=None):
    summary = summary or {}
    record = {
        "gate": "gate_enrichment_v2",
        "date": run_date,
        "run_dir": run_dir,
        "status": "PASS" if passed else "BLOCKED",
        "checked_at_utc": _now_utc().strftime(
            "%Y-%m-%dT%H:%M:%SZ"),
        # D-28: the enricher's per-step summary, attached for visibility
        # on both PASS and BLOCKED. missing_steps names the enrichment
        # steps that produced nothing; enrichment_partial is true when
        # any step was not ok, false when all were ok, and null when no
        # enrichment_summary.json was present (older runs). These fields
        # never change the gate outcome — the checks above stay hard.
        "missing_steps": summary.get("missing_steps", []),
        "enrichment_partial": summary.get("partial"),
        "thresholds": {
            "timelines_min": TIMELINE_MIN,
            "stats_min": STATS_MIN,
            "fixture_floor": FIXTURE_FLOOR,
            "max_age_hours": MAX_AGE_HOURS,
        },
        "checks": results,
        "failing_check": (failing or {}).get("check"),
        "failing_detail": (failing or {}).get("detail"),
        "marker": MARKER,
        "repair": ("One cache-resume re-run of enrich_v2.py, then re-run "
                   "this gate. If still blocked, emit WITHHELD "
                   "(emit_withheld.py) -- do NOT analyse or book."),
    }
    path = os.path.join(run_dir, "gate_enrichment_v2_%s.json" % run_date)
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(record, fh, indent=1)
    except OSError:
        pass
    return path


def main(argv):
    run_dir = None
    run_date = None
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--run-dir" and i + 1 < len(argv):
            run_dir = argv[i + 1]
            i += 2
        elif arg == "--date" and i + 1 < len(argv):
            run_date = argv[i + 1]
            i += 2
        elif arg in ("-h", "--help"):
            print("usage: gate_enrichment_v2.py --run-dir <run folder> "
                  "[--date YYYY-MM-DD]")
            return 0
        else:
            print("gate_enrichment_v2: unknown argument: %s" % arg,
                  file=sys.stderr)
            return 2
    if run_dir is None:
        run_dir = os.environ.get("GOAT_RUN_DIR")
    if not run_dir or not os.path.isdir(run_dir):
        print("gate_enrichment_v2: no run folder (pass --run-dir or set "
              "GOAT_RUN_DIR)", file=sys.stderr)
        return 2
    run_dir = os.path.abspath(run_dir)
    if run_date is None:
        run_date = os.path.basename(run_dir.rstrip(os.sep))
    if not DATE_RE.match(run_date or ""):
        print("gate_enrichment_v2: bad --date %r (want YYYY-MM-DD)"
              % run_date, file=sys.stderr)
        return 2

    passed, results, failing = run_gate(run_dir, run_date)
    summary = load_enrichment_summary(run_dir)  # D-28: reporting only
    marker_path = os.path.join(run_dir, MARKER)
    if passed:
        try:
            if os.path.exists(marker_path):
                os.remove(marker_path)
        except OSError:
            pass
        _write_record(run_dir, run_date, True, results, None, summary)
        detail = "; ".join("%s: %s" % (r["check"], r["detail"])
                           for r in results)
        print("GATE-PASS-V2: enrichment_v2 complete for %s (%s)"
              % (run_date, detail))
        return 0

    alert = ("GATE-BLOCKED-V2: %s -- %s (run %s)"
             % (failing["check"], failing["detail"], run_date))
    print(alert)
    print(alert, file=sys.stderr)
    try:
        with open(marker_path, "w", encoding="utf-8") as fh:
            fh.write(alert + "\n")
            fh.write("run_date: %s\nrun_dir: %s\n" % (run_date, run_dir))
            fh.write("failing_check: %s\n" % failing["check"])
            fh.write("detail: %s\n" % failing["detail"])
            fh.write("Repair: re-run enrich_v2.py in this run folder "
                     "(cache-resume), then re-run gate_enrichment_v2.py. "
                     "If still blocked after one re-run, emit WITHHELD "
                     "(emit_withheld.py) -- do NOT analyse or book from "
                     "this enrichment.\n")
    except OSError:
        pass
    _write_record(run_dir, run_date, False, results, failing, summary)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
