#!/usr/bin/env python3
"""CLI entry for the G.O.A.T. livescore fetcher (Phase A + B: crosscheck + midday + prep + morning).

Usage:
  python3 livescore_fetch.py --date YYYY-MM-DD --run-dir <dir> \
      --step crosscheck|midday|prep|morning [--fixtures <path>] [--rate 2] [--dry-run] \
      [--enrich-cache <dir-or-file>] [--bank-dir <dir>]   # --step prep/midday only
  python3 livescore_fetch.py --date <run-date> --run-dir <backfill-data-dir> \
      --step backfill --backfill-date YYYY-MM-DD [--rate 2] [--n-jobs 3] \
      [--families squads,player_stats,h2h,match_get]   # --step backfill only
      # NOTE (F15b): daylist is NOT a --families value — it is always
      # fetched (id source) and parse_families rejects it.

Steps are dispatched through STEP_DISPATCH below — Slice B extends the
fetcher by adding a step entry (and its family handlers to
FAMILY_HANDLERS), never by editing the crosscheck/midday paths. Each
step entry names its families, its handler, its outputs and its wall
clock cap; the audit's full step list (prep/morning/closing/scoring/
backfill, §10.2) is the extension surface, not today's scope.

Phase B (5 Dec 2026): --step prep also runs the Phase B prep extension
(H2H + match-get, merged into livescore_prep_<date>.json) after the
Phase A prep handler; --step midday also runs the midday fill (squads
+ prev-match player stats + M2 bank) after the diff; --step morning is
the 03:00 squads attempt. All three extensions are fail-closed: a
Phase B failure is logged and the Phase A result stands.

Outputs (audit §11.1), all under --run-dir:
  raw/livescore/daylist_<date>.json
  livescore_diff_<date>.json            (crosscheck)
  livescore_diff_<date>_midday.json     (midday)
  livescore_fetch_log_<date>.json        (crosscheck)
  livescore_fetch_log_<date>_midday.json (midday)
  livescore_packet_<date>.json          (morning / midday fill)
  livescore_fetch_log_<date>_morning.json
  livescore_fetch_log_<date>_midday_fill.json
  livescore_fetch_log_<date>_prep_phaseb.json

Exit codes:
  0  step completed (including daylist_failed_proceed — the cross-check
     NEVER blocks the board and NEVER fails the run).
  2  unhandled exception: what exists was written, the exception was
     logged, and the enrich step treats this as "livescore partial",
     not as a run failure (audit §11.1).
  --step backfill exit codes (DECISIONS D20): 0 date complete, 1 date
  partial/failed (queue records the detail, runner moves on), 2 usage
  error, 3 stopped by STOP, 4 paused mid-chunk.
"""

import argparse
import json
import os
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Backfill handler home (S2, 6 Dec 2026): the --step backfill handler
# lives in the backfill staging dir, NOT in the goal dir — one canonical
# fetcher, one handler. Override with LIVESCORE_BACKFILL_HOME. The
# import is lazy (inside _run_backfill_step) so the live steps never
# touch it; if the handler cannot be imported, --step backfill exits 2
# with the import error, and every other step is unaffected.
BACKFILL_HOME = os.environ.get(
    "LIVESCORE_BACKFILL_HOME",
    "/home/hatch/workspace/scratch/livescore-backfill-2026-12-06")

from livescore_common import (
    DAYLIST_TTL_S, GISMO_BASE, MIDDAY_RECHECK_CAP, RECHECK_CAP, RateLimiter,
    daylist_cache_path, load_cached_daylist, now_wat_iso,
)
from livescore_daylist import (
    DAYLIST_FEED, fetch_daylist, load_fixtures, parse_daylist,
    run_crosscheck, run_midday,
)
from livescore_referee import PREP_FAMILY_HANDLERS, PREP_STEP_DISPATCH, run_prep
from livescore_phaseb import (  # noqa: E402 — Phase B (5 Dec 2026)
    phaseb_midday_fill_plan, phaseb_morning_plan, phaseb_prep_plan,
    run_midday_fill, run_morning, run_prep_phaseb,
)

# ---------------------------------------------------------------- dispatch
# Table-driven step dispatch. To add a Slice B step: add one entry here
# (families, handler, outputs, cap) and its family handlers to
# FAMILY_HANDLERS. Nothing else in this file needs to change.

STEP_DISPATCH = {
    "crosscheck": {
        "families": ["daylist"],
        "handler": run_crosscheck,
        "outputs": ["raw/livescore/daylist_{date}.json",
                    "livescore_diff_{date}.json",
                    "livescore_fetch_log_{date}.json"],
        "cap_min": 5,   # audit §8.2: 1 day-list call + <=20 re-checks
        "description": "Day-list fetch + diff + re-check + gate (C1-C6).",
    },
    "midday": {
        "families": ["daylist"],
        "handler": run_midday,
        "outputs": ["raw/livescore/daylist_{date}.json",
                    "livescore_diff_{date}_midday.json",
                    "livescore_fetch_log_{date}_midday.json"],
        "cap_min": 5,   # audit §8.2: midday pass M1-M2 (+ M5 retry)
        "description": ("Day-list re-fetch + late-addition re-check "
                        "(same verdicts, never an auto-add). "
                        "Phase B: the midday fill (squads + prev-match "
                        "player stats + M2 bank) runs after the diff."),
    },
    "morning": {
        "families": ["squads"],
        "handler": run_morning,
        "outputs": ["raw/livescore/daylist_{date}.json",
                    "livescore_packet_{date}.json",
                    "livescore_fetch_log_{date}_morning.json"],
        "cap_min": 20,  # audit §10.3 morning hard cap: 20 min
        "description": ("Morning squads attempt (03:00 enrich window): "
                        "day-list re-fetch for fresh coverage + "
                        "match_squads on gated fixtures only. The "
                        "midday fill is the live path for squads."),
    },
}

STEP_DISPATCH.update(PREP_STEP_DISPATCH)

# Backfill step (S2, 6 Dec 2026; DECISIONS D4/D20/D30). handler is None
# by design: main() dispatches --step backfill specially through
# _run_backfill_step(), which lazily imports the handler from
# BACKFILL_HOME. No wall cap — the backfill runs in continuous mode
# (D7) and stops on pause window / STOP / queue empty, not on a cap.
STEP_DISPATCH["backfill"] = {
    "families": ["daylist", "squads", "player_stats", "h2h", "match_get",
                 "referee", "topcards"],
    "handler": None,
    "outputs": ["raw/{date}/daylist.json",
                "raw/{date}/squads/sr:match:<id>.json",
                "raw/{date}/player_stats/sr:match:<id>.json",
                "raw/{date}/h2h/sr:match:<id>.json",
                "raw/{date}/match_get/sr:match:<id>.json",
                "raw/seasons/season_<id>_topcards.json",
                "packets/{date}.json",
                "logs/fetch_{date}.json"],
    "cap_min": None,
    "description": ("Deep-history backfill for one date: day-list + "
                    "gated squads/player-stats + season-scoped "
                    "referee/topcards + h2h + match-get, written as raw "
                    "files + distilled packet + fetch log under the "
                    "backfill data dir (--run-dir). Overview SSR and "
                    "match_timelinedelta are never fetched."),
}


# Family -> fetch function. Slice B registers its families here
# (referee, squads, player-stats, h2h, match-get, topcards, overview,
# delta) with the same (date, run_dir, ...) call shape.
FAMILY_HANDLERS = {
    "daylist": fetch_daylist,
}
FAMILY_HANDLERS.update(PREP_FAMILY_HANDLERS)
# Phase B families (livescore_phaseb.py): squads, player-stats, h2h,
# match-get. Registered here so --families / introspection sees them;
# the step handlers call the phaseb functions directly.
from livescore_phaseb import (  # noqa: E402
    fetch_h2h_versus, fetch_match_get, fetch_match_squads,
    fetch_match_stats,
)
FAMILY_HANDLERS.update({
    "squads": fetch_match_squads,
    "player-stats": fetch_match_stats,
    "h2h": fetch_h2h_versus,
    "match-get": fetch_match_get,
})
# Canonical underscored spellings (DECISIONS D30) — --families accepts
# only these. The hyphenated spellings above stay registered: the live
# steps use them, and removing them would break the live dispatch.
FAMILY_HANDLERS.update({
    "player_stats": fetch_match_stats,
    "match_get": fetch_match_get,
})


def _default_fixtures(run_dir):
    return os.path.join(run_dir, "fixtures.json")


def _load_backfill_handler():
    """Lazily import the backfill handler from BACKFILL_HOME.

    Returns the livescore_backfill module. Raises ImportError with a
    clear message when the staging handler is absent — --step backfill
    then exits 2 and no other step is affected.
    """
    if BACKFILL_HOME not in sys.path:
        sys.path.insert(0, BACKFILL_HOME)
    try:
        import livescore_backfill  # noqa: E402
    except ImportError as exc:
        raise ImportError(
            "backfill handler not importable from %s: %s "
            "(LIVESCORE_BACKFILL_HOME overrides the staging dir)"
            % (BACKFILL_HOME, exc))
    return livescore_backfill


def _run_backfill_step(args):
    """--step backfill dispatch (DECISIONS D4/D20/D30).

    Validates --backfill-date / --families through the handler, then
    runs one backfilled date. Returns the handler's D20 exit code
    (0/1/2/3/4). An unexpected exception is logged and exits 2, the
    same contract as the other steps' unhandled-exception path.
    """
    try:
        handler = _load_backfill_handler()
    except ImportError as exc:
        print("livescore_fetch: %s" % exc, file=sys.stderr)
        return 2
    try:
        handler.validate_backfill_date(args.backfill_date)
        families = handler.parse_families(args.families)
        handler.validate_rate(args.rate)  # F9: 0 < rate <= 2.0, else exit 2
    except handler.BackfillUsageError as exc:
        print("livescore_fetch: %s" % exc, file=sys.stderr)
        return 2
    started = time.monotonic()
    try:
        rc = handler.run_backfill(
            args.backfill_date, args.run_dir, job=args.job or "manual",
            families=families, rate=args.rate, n_jobs=args.n_jobs,
            run_date=args.date)
    except Exception:  # noqa: BLE001 — unhandled: log, exit 2
        tb = traceback.format_exc()
        print("livescore_fetch: unhandled exception in step backfill:\n%s"
              % tb, file=sys.stderr)
        return 2
    print("livescore_fetch step=backfill backfill_date=%s run_date=%s "
          "rc=%s wall=%.1fs"
          % (args.backfill_date, args.date, rc,
             time.monotonic() - started))
    return rc


def dry_run_plan(args):
    """Print the call plan without issuing a request.

    Fixture count comes from the local fixtures file (a disk read, not
    a request). The diff size is known only after the day-list fetch,
    so unless a fresh (<=20 s) cached day-list exists the plan budgets
    the full re-check cap and says so.
    """
    if args.step == "backfill":
        # Backfill dry-run: call plan for one historical date, no
        # requests, no writes. Validates --backfill-date first.
        try:
            handler = _load_backfill_handler()
        except ImportError as exc:
            print("livescore_fetch: %s" % exc, file=sys.stderr)
            return 2
        try:
            handler.validate_backfill_date(args.backfill_date)
            families = handler.parse_families(args.families)
            handler.validate_rate(args.rate)  # F9: 0 < rate <= 2.0
        except handler.BackfillUsageError as exc:
            print("livescore_fetch: %s" % exc, file=sys.stderr)
            return 2
        plan = handler.dry_run_plan(args.backfill_date, args.run_dir,
                                    families=families, rate=args.rate,
                                    run_date=args.date)
        print(json.dumps(plan, indent=1))
        print("dry-run: no requests issued.")
        return 0
    if args.step == "morning":
        # Phase B morning dry-run: fixture count + gated count from a
        # fresh (<=20 s) cached day-list when one exists, else the
        # census estimate (~112/720 gated). No requests issued.
        fixtures_path = args.fixtures or _default_fixtures(args.run_dir)
        n_fixtures = None
        n_gated = None
        try:
            _fixtures, _fx_warnings = load_fixtures(fixtures_path)
            n_fixtures = len(_fixtures)
            cached = load_cached_daylist(
                daylist_cache_path(args.run_dir, args.date),
                ttl_s=DAYLIST_TTL_S)
            if cached is not None:
                from livescore_phaseb import lineup_gate
                n_gated = sum(
                    1 for m in parse_daylist(cached)
                    if m["event_id"] in _fixtures and lineup_gate(m))
        except (OSError, ValueError) as exc:
            print(json.dumps({
                "step": "morning", "date": args.date,
                "run_dir": args.run_dir,
                "families": STEP_DISPATCH["morning"]["families"],
                "cap_min": STEP_DISPATCH["morning"]["cap_min"],
                "fixtures_error": str(exc), "calls": [],
                "estimated_seconds": 0.0,
                "writes": [o.format(date=args.date)
                           for o in STEP_DISPATCH["morning"]["outputs"]]}, indent=1))
            print("dry-run: no requests issued.")
            return 0
        plan = {
            "step": "morning", "date": args.date,
            "run_dir": args.run_dir,
            "rate_req_per_s": args.rate,
            "families": STEP_DISPATCH["morning"]["families"],
            "cap_min": STEP_DISPATCH["morning"]["cap_min"],
            "sweep_fixtures": n_fixtures,
            "gated_fixtures": n_gated,
            "calls": phaseb_morning_plan(n_fixtures, n_gated),
            "estimated_seconds": round(
                4.0 + (n_gated if n_gated is not None else 112)
                * (1.0 / args.rate + 1.5), 1),
            "writes": [o.format(date=args.date)
                       for o in STEP_DISPATCH["morning"]["outputs"]],
            "note": ("gated count from the fresh cached day-list"
                     if n_gated is not None else
                     "no fresh cached day-list — gated count is the "
                     "5 Dec census estimate (~112/720)"),
        }
        print(json.dumps(plan, indent=1))
        print("dry-run: no requests issued.")
        return 0
    if args.step == "prep":
        from livescore_referee import run_prep as _run_prep
        try:
            _plan, _gate, _path = _run_prep(
                args.date, args.run_dir,
                args.fixtures or _default_fixtures(args.run_dir),
                enrich_cache=args.enrich_cache, dry_run=True)
        except (OSError, ValueError) as exc:
            # Same contract as the crosscheck/midday dry-run path:
            # record the missing/unreadable fixtures file, exit 0,
            # issue no requests.
            print(json.dumps({
                "step": "prep", "date": args.date,
                "run_dir": args.run_dir,
                "families": STEP_DISPATCH["prep"]["families"],
                "cap_min": STEP_DISPATCH["prep"]["cap_min"],
                "fixtures_error": str(exc), "calls": [],
                "estimated_seconds": 0.0,
                "writes": [o.format(date=args.date)
                           for o in STEP_DISPATCH["prep"]["outputs"]]}, indent=1))
            print("dry-run: no requests issued.")
        else:
            # Phase B prep extension plan (ranks 6 + 8): H2H +
            # match-get, merged into the same prep file.
            _n = _plan.get("sweep_fixtures")
            print(json.dumps({
                "step": "prep-phaseb", "date": args.date,
                "run_dir": args.run_dir,
                "families": ["h2h", "match_get"],
                "cap_min": 30,
                "sweep_fixtures": _n,
                "calls": phaseb_prep_plan(_n if _n is not None else 0),
                "writes": ["livescore_prep_%s.json (merged)" % args.date,
                           "livescore_fetch_log_%s_prep_phaseb.json" % args.date],
                "note": ("Phase B prep runs after the Phase A prep "
                         "handler in the same --step prep call; a "
                         "failure is logged and the Phase A result stands.")}, indent=1))
            print("dry-run: no requests issued.")
        return 0
    step = STEP_DISPATCH[args.step]
    plan = {
        "step": args.step,
        "date": args.date,
        "run_dir": args.run_dir,
        "rate_req_per_s": args.rate,
        "families": step["families"],
        "cap_min": step["cap_min"],
        "calls": [],
        "estimated_seconds": 0.0,
        "writes": [o.format(date=args.date) for o in step["outputs"]],
    }
    fixtures_path = args.fixtures or _default_fixtures(args.run_dir)
    n_fixtures = None
    try:
        _fixtures, _fx_warnings = load_fixtures(fixtures_path)
        n_fixtures = len(_fixtures)
        if any(_fx_warnings.values()):
            plan["fixtures_warnings"] = _fx_warnings
    except (OSError, ValueError) as exc:
        plan["fixtures_error"] = str(exc)
    plan["sweep_fixtures"] = n_fixtures

    daylist_url = GISMO_BASE + DAYLIST_FEED.format(date=args.date)
    cached = load_cached_daylist(daylist_cache_path(args.run_dir, args.date),
                                 ttl_s=DAYLIST_TTL_S)
    n_livescore_only = None
    if cached is not None:
        try:
            matches = parse_daylist(cached)
            fixtures, _ = load_fixtures(fixtures_path)
            n_livescore_only = sum(1 for m in matches
                                   if m["event_id"] not in fixtures)
            plan["calls"].append({
                "feed": "unified_sport_matches", "url": daylist_url,
                "count": 1, "cached": True,
                "note": "fresh cache (<=20 s) — no request needed",
            })
            plan["daylist_matches_cached"] = len(matches)
        except (ValueError, OSError) as exc:
            plan["cache_error"] = str(exc)
            cached = None
    if cached is None:
        plan["calls"].append({
            "feed": "unified_sport_matches", "url": daylist_url,
            "count": 1, "cached": False, "timeout_s": 30,
            "note": "one call, whole WAT day (~2.8 MB, ~3.4 s measured)",
        })
    _cap = MIDDAY_RECHECK_CAP if args.step == "midday" else RECHECK_CAP
    n_rechecks = (min(n_livescore_only, _cap)
                  if n_livescore_only is not None else _cap)
    plan["calls"].append({
        "feed": "sportybet_event_recheck",
        "url": "https://www.sportybet.com/api/ng/factsCenter/event?eventId={sr:match:id}&productId=3",
        "count": n_rechecks,
        "cap": _cap,
        "note": ("exact diff count known only after the day-list fetch"
                 if n_livescore_only is None else
                 "diff ids counted from the fresh cached day-list"),
    })
    # Estimate: day-list ~4 s + one pacing slot + ~1.5 s latency per
    # re-check. Never a promise — the log file reports the real time.
    plan["estimated_seconds"] = round(4.0 + n_rechecks * (1.0 / args.rate + 1.5), 1)
    if n_livescore_only is not None and n_livescore_only > _cap:
        plan["queued_to_midday"] = n_livescore_only - _cap
    if args.step == "midday":
        # Phase B midday fill plan (runs after the diff in the same
        # --step midday call). Gated count from the fresh cached
        # day-list when one exists, else the census estimate.
        _n_gated = None
        try:
            _cached = load_cached_daylist(
                daylist_cache_path(args.run_dir, args.date),
                ttl_s=DAYLIST_TTL_S)
            if _cached is not None:
                from livescore_phaseb import lineup_gate as _lg
                _fixtures2, _ = load_fixtures(fixtures_path)
                _n_gated = sum(1 for m in parse_daylist(_cached)
                               if m["event_id"] in _fixtures2 and _lg(m))
        except (OSError, ValueError):
            _n_gated = None
        plan["midday_fill"] = {
            "calls": phaseb_midday_fill_plan(_n_gated),
            "writes": ["livescore_packet_%s.json (merged)" % args.date,
                       "livescore_fetch_log_%s_midday_fill.json" % args.date],
            "note": ("Phase B fill runs after the diff in the same "
                     "--step midday call; a failure is logged and the "
                     "diff result stands."),
        }
    print(json.dumps(plan, indent=1))
    print("dry-run: no requests issued.")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="G.O.A.T. livescore fetcher (Phase A + B).")
    ap.add_argument("--date", required=True, help="WAT date YYYY-MM-DD")
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--step", required=True, choices=sorted(STEP_DISPATCH),
                    help="schedule slot; dispatch is table-driven (see STEP_DISPATCH)")
    ap.add_argument("--fixtures", default=None,
                    help="fixtures.json path (default: <run-dir>/fixtures.json)")
    ap.add_argument("--enrich-cache", default=None,
                    help="warmed gismo cache dir or file (events.json and/or "
                         "enrichment_v2.json, read-only) — referee identities "
                         "+ season ids for --step prep")
    ap.add_argument("--bank-dir", default=None,
                    help="M2 player-history bank directory (default: "
                         "<run-dir>/bank). Pass the persistent goal-dir bank "
                         "path so the bank survives across days; --step "
                         "midday only")
    ap.add_argument("--rate", type=float, default=2.0,
                    help="global rate ceiling, req/s (default 2; sustained >2 unproven)")
    ap.add_argument("--dry-run", action="store_true",
                    help="print the call plan; issue no requests, write nothing")
    ap.add_argument("--backfill-date", default=None,
                    help="historical WAT date YYYY-MM-DD (--step backfill "
                         "only; --date stays the run date for log stamping)")
    ap.add_argument("--families", default=None,
                    help="comma-separated canonical families (--step "
                         "backfill only; underscores only: squads, "
                         "player_stats, h2h, match_get, referee, topcards; "
                         "daylist is always fetched and is NOT a valid "
                         "value; default: all)")
    ap.add_argument("--job", default=None,
                    help="job name for queue/logs (--step backfill only)")
    ap.add_argument("--n-jobs", type=int, default=3,
                    help="parallel jobs sharing the pacer (--step backfill "
                         "only; default 3; pass 1 for a solo run)")
    args = ap.parse_args(argv)

    # --date is interpolated into the day-list URL and into cache/
    # diff/log paths: it must be a real calendar date in YYYY-MM-DD
    # form, nothing else. A malformed date (or a "../" traversal)
    # exits 2 here, before any fetch or write happens.
    import re
    from datetime import datetime as _dt
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", args.date):
        print("livescore_fetch: --date must be YYYY-MM-DD, got %r"
              % args.date, file=sys.stderr)
        return 2
    try:
        _dt.strptime(args.date, "%Y-%m-%d")
    except ValueError:
        print("livescore_fetch: --date is not a real calendar date: %r"
              % args.date, file=sys.stderr)
        return 2

    if args.step == "backfill" and not args.backfill_date:
        print("livescore_fetch: --step backfill requires --backfill-date",
              file=sys.stderr)
        return 2

    if args.dry_run:
        return dry_run_plan(args)

    if args.step == "backfill":
        # Backfill needs no fixtures file (the day-list is the id
        # source where no sweep file survives) and no run-folder
        # fixtures check — _run_backfill_step validates and runs it.
        return _run_backfill_step(args)

    fixtures_path = args.fixtures or _default_fixtures(args.run_dir)
    if not os.path.exists(fixtures_path):
        print("livescore_fetch: fixtures file not found: %s" % fixtures_path,
              file=sys.stderr)
        return 2
    limiter = RateLimiter(args.rate)
    step = STEP_DISPATCH[args.step]
    handler = step["handler"]
    started = time.monotonic()
    try:
        handler_kwargs = {"limiter": limiter}
        if args.step == "prep":
            handler_kwargs["enrich_cache"] = args.enrich_cache
        diff, gate, diff_path = handler(
            args.date, args.run_dir, fixtures_path, **handler_kwargs)
    except Exception:  # noqa: BLE001 — unhandled: write, log, exit non-zero
        tb = traceback.format_exc()
        print("livescore_fetch: unhandled exception in step %s:\n%s"
              % (args.step, tb), file=sys.stderr)
        _suffix = {"crosscheck": "", "midday": "_midday",
                   "prep": "_prep", "morning": "_morning",
                   "backfill": "_backfill"}.get(args.step, "_prep")
        log_path = os.path.join(
            args.run_dir,
            "livescore_fetch_log_%s%s.json" % (args.date, _suffix))
        try:
            os.makedirs(os.path.dirname(log_path), exist_ok=True)
            with open(log_path, "w") as f:
                json.dump({"generated_at_wat": now_wat_iso(),
                           "step": args.step, "date": args.date,
                           "exception": tb,
                           "calls": [],
                           "totals": {"calls": 0, "ok": 0, "empty": 0,
                                      "failed": 1,
                                      "wall_clock_s": round(time.monotonic() - started, 2)}},
                          f, indent=1)
        except OSError:
            pass
        print("livescore_fetch: partial state written; enrich treats this "
              "as 'livescore partial', not a run failure.", file=sys.stderr)
        return 2

    counts = diff.get("counts") or {}
    if args.step == "prep":
        print("livescore_fetch step=prep date=%s gate=%s "
              "fixtures=%s resolved_by_id=%s resolved_by_roster=%s "
              "unresolved=%s pending_enrich=%s topcards_seasons=%s "
              "wall=%.1fs -> %s"
              % (args.date, gate, counts.get("fixtures"),
                 counts.get("referee_resolved_by_id"),
                 counts.get("referee_resolved_by_roster"),
                 counts.get("referee_unresolved"),
                 counts.get("referee_pending_enrich"),
                 counts.get("topcards_seasons"),
                 time.monotonic() - started, diff_path))
        for note in diff.get("notes") or []:
            print("  note: %s" % note)
        # Phase B prep extension (ranks 6 + 8): H2H + match-get merged
        # into the same prep file. Fail-closed: a Phase B failure is
        # logged and the Phase A result stands; exit stays 0.
        try:
            _pb, _pb_gate, _pb_path = run_prep_phaseb(
                args.date, args.run_dir, fixtures_path, limiter=limiter)
            _pbc = _pb.get("counts") or {}
            print("livescore_fetch step=prep-phaseb date=%s gate=%s "
                  "h2h_ok=%s match_get_ok=%s fetch_errors=%s "
                  "wall=%.1fs -> %s"
                  % (args.date, _pb_gate, _pbc.get("h2h_ok"),
                     _pbc.get("match_get_ok"),
                     _pbc.get("phaseb_fetch_errors"),
                     time.monotonic() - started, _pb_path))
            for note in _pb.get("notes") or []:
                print("  note: %s" % note)
        except Exception as _pb_e:  # noqa: BLE001 — Phase B never blocks prep
            print("livescore_fetch: phase B prep failed (%s); Phase A "
                  "prep stands, packet partial" % _pb_e, file=sys.stderr)
        return 0
    if args.step == "morning":
        _mc = (diff.get("counts") or {}).get("morning") or {}
        print("livescore_fetch step=morning date=%s gate=%s "
              "fixtures=%s gated=%s squads_ok=%s not_yet_published=%s "
              "no_coverage=%s fetch_errors=%s wall=%.1fs -> %s"
              % (args.date, gate, _mc.get("fixtures"), _mc.get("gated"),
                 _mc.get("squads_ok"), _mc.get("squads_not_yet_published"),
                 _mc.get("squads_no_coverage"), _mc.get("fetch_errors"),
                 time.monotonic() - started, diff_path))
        for note in diff.get("notes") or []:
            print("  note: %s" % note)
        return 0
    print("livescore_fetch step=%s date=%s gate=%s "
          "daylist=%s daylist_matches=%s in_both=%s livescore_only=%s "
          "sweep_only=%s bookable_miss=%s queued_to_midday=%s "
          "wall=%.1fs -> %s"
          % (args.step, args.date, gate,
             (diff.get("daylist_call") or {}).get("status"),
             counts.get("daylist_matches"), counts.get("in_both"),
             counts.get("livescore_only"), counts.get("sweep_only"),
             counts.get("sweep_miss_bookable"),
             counts.get("queued_to_midday"),
             time.monotonic() - started, diff_path))
    for note in diff.get("notes") or []:
        print("  note: %s" % note)
    if args.step == "midday":
        # Phase B midday fill (ranks 3 + 4): squads + prev-match
        # player stats + M2 bank, merged into livescore_packet.
        # Fail-closed: a fill failure is logged and the diff result
        # stands; exit stays 0.
        try:
            _mf, _mf_gate, _mf_path = run_midday_fill(
                args.date, args.run_dir, fixtures_path, limiter=limiter,
                bank_dir=args.bank_dir)
            _mfc = (_mf.get("counts") or {}).get("midday_fill") or {}
            print("livescore_fetch step=midday-fill date=%s gate=%s "
                  "gated=%s squads_ok=%s prev_stats_ok=%s "
                  "bank_players=%s fetch_errors=%s wall=%.1fs -> %s"
                  % (args.date, _mf_gate, _mfc.get("gated"),
                     _mfc.get("squads_ok"),
                     _mfc.get("player_stats_prev_ok"),
                     _mfc.get("bank_players_appended"),
                     _mfc.get("fetch_errors"),
                     time.monotonic() - started, _mf_path))
            for note in _mf.get("notes") or []:
                print("  note: %s" % note)
        except Exception as _mf_e:  # noqa: BLE001 — fill never blocks midday
            print("livescore_fetch: midday fill failed (%s); diff "
                  "stands, packet partial" % _mf_e, file=sys.stderr)
    # Day-list failure is gate daylist_failed_proceed and still exits 0:
    # the cross-check never blocks the board.
    return 0


if __name__ == "__main__":
    sys.exit(main())
