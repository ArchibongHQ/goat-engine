#!/usr/bin/env python3
"""Pull Pinnacle history closes (OddsPapi, quota-free) for a run folder's settled fixtures.

ORACLE import item 5a, priority-2 sharp path (build review H3, 1 Dec 2026):
the history pull is the PRIMARY sharp close, but no driver existed to
produce the sharp_closing.json that scoring.py --sharp-history consumes.
This is that driver.

Inputs (run folder): verdicts.json (scope: only fixtures with a 1X2
SELECTION pick get a pull -- the sharp close is only used for 1X2 picks),
results.json (settled status: a fixture is pulled only when it has a
final score), events are joined by eventId (sr:match: id only, never by
team name for scores; team names are used ONLY for the OddsPapi fixture
discovery match, as the sharp tier requires).

Steps:
  1. Discover OddsPapi fixtureIds for the date window (3-day from/to --
     single-day ranges return almost nothing) via the vaulted helper
     (fetch_via_helper; the key is never a value here) -- UNLESS the
     run folder already has <run-dir>/oddspapi_fixture_ids.json from
     the pre-match capture (capture_fixture_ids.py), in which case the
     captured fixtureId per eventId is used and no discovery call is
     made at all.
  2. For each in-scope settled fixture, match by fuzzy team names +
     kickoff date (parse_oddspapi_fixtures) when no capture map is
     present. No match means Pinnacle probably does not cover that
     league (expected for minor leagues) -- recorded as unmatched,
     never invented.
  3. Pull /v4/historical-odds?bookmakers=pinnacle per matched fixture
     (quota-free, 1 call/5s pacing) and take the last market-101 (1X2)
     price with createdAt STRICTLY before Bookie's kickoff
     (fetch_sharp_history). Only settled fixtures are pulled. Every
     history pull is guarded by a CallCounter (quota-free history is
     REFUSED once the monthly quota is used up, OddsPapi FAQ) and
     counted on it exactly once — the guard and the record both live
     in the transport (sharp_closing.fetch_via_helper /
     open_stream_via_helper, F-287); the pull keeps one pre-call guard
     per matched fixture so a refusal still aborts the pull with the
     named "refused" stats instead of failing fixture by fixture. The
     fallback discovery call is counted the same way (kind "discovery",
     cost 1).
  4. Write sharp_closing.json {eventId: sharp_close} (the flat mapping
     scoring.py --sharp-history reads) and sharp_closing_stats.json.
     F5a: BOTH files are ALWAYS written, even when the scope is empty
     (3 Dec 2026: scope 0 wrote nothing, so "no 1X2 picks" was
     indistinguishable from "the pull never ran"). An empty scope is
     recorded in the stats with its reason; a day with settled 1X2
     picks but zero closes is a named WARN (SHARP_WARN F5a-SHARP-EMPTY)
     in the log and the stats — never an exit-0 silence.

The sharp tier is an ENHANCEMENT: Bookie's own close is the default
and scoring degrades to it whenever a close is missing. A discovery or
pull failure is therefore loud in the log but never fails the morning --
this script exits 0 with empty closes and the stats explaining why,
unless its own inputs are unreadable (exit 2). F5a: "loud" now means a
named WARN (stats["warn"] + a SHARP_WARN line) when a day with settled
1X2 picks yields zero closes — the old design printed the stats and
nothing else, so 5/6/7 Dec passed silently.

Usage:
    python3 sharp_history_pull.py --run-dir ~/workspace/daily-runs/2026-12-02
    python3 sharp_history_pull.py --run-dir <dir> --verdicts verdicts.json \
        --results results.json --out sharp_closing.json --limit 5 --dry-run
"""

import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sharp_closing as sharp
import oracle_clv as oclv
from call_counter import (CallCounter, QuotaBaselineUnknownError,
                          QuotaExceededError, QuotaFrozenError,
                          UnknownSpendReplacementError)
from closing_odds import family_for_pick


def load_scope(verdicts, results):
    """Return the in-scope fixtures: 1X2 SELECTION verdicts with a final
    score in results. Each item: {eventId, home, away, kickoff_utc}.
    `verdicts` is a list of verdict dicts; `results` is the results.json
    doc (rows under "results" with event_id + home_goals)."""
    settled = {}
    rows = results.get("results") if isinstance(results, dict) else results
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        if r.get("home_goals") is None or r.get("away_goals") is None:
            continue
        settled[r.get("event_id") or r.get("eventId")] = r
    scope = []
    for v in verdicts or []:
        if not isinstance(v, dict):
            continue
        # Real verdicts carry market "1X2" and NO market_family key, so
        # gating on market_family alone leaves the scope empty (E2
        # F-E2-3). family_for_pick normalises both spellings to "1x2".
        if (family_for_pick(v) or "").lower() != "1x2":
            continue
        if (v.get("verdict") or "") != "SELECTION":
            continue
        eid = v.get("eventId")
        if eid not in settled:
            continue
        ko = oclv.parse_utc(v.get("kickoff_wat"))
        if ko is None:
            continue
        scope.append({"eventId": eid, "home": v.get("home"),
                      "away": v.get("away"), "kickoff_utc": ko})
    return scope


def load_capture_map(run_dir):
    """{eventId: fixtureId} from <run-dir>/oddspapi_fixture_ids.json.

    Written pre-match by capture_fixture_ids.py (one /v4/fixtures call
    per run). Absent/unreadable file -> {} (the caller falls back to
    discovery). Entries with fixtureId None (capture found no match)
    are dropped: re-discovering them would re-spend a quota call to
    re-learn the same answer.
    """
    if not run_dir:
        return {}
    path = os.path.join(run_dir, "oddspapi_fixture_ids.json")
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    mapping = doc.get("mapping") if isinstance(doc, dict) else None
    out = {}
    for eid, rec in (mapping or {}).items():
        if isinstance(rec, dict) and rec.get("fixtureId"):
            out[eid] = rec["fixtureId"]
    return out


def pull_sharp_history(scope, date_iso, fetch=None, open_stream=None,
                       sleep=None, run_dir=None, counter=None):
    """Pull the sharp history close for each fixture in `scope`.

    `fetch` (default fetch_via_helper) resolves the discovery URL;
    `open_stream` (default open_stream_via_helper) resolves the history
    URLs. `sleep` (default time.sleep) paces history calls at 1 per
    HISTORY_RATE_LIMIT_SECONDS. `run_dir` locates the pre-match capture
    map (<run-dir>/oddspapi_fixture_ids.json); when it exists, the
    captured fixtureId per eventId is used and NO discovery call is
    made. `counter` is the CallCounter the transports count on: the
    discovery call (when the real transport is used) and every history
    pull are guarded and recorded exactly once inside the transports
    (F-287); without a counter the transports refuse and the pull
    degrades to no closes instead of burning quota uncounted. The pull
    keeps one pre-call guard per matched fixture so a quota refusal
    still aborts the pull with the named "refused" stats (see main)
    instead of failing fixture by fixture.
    Returns (closes, stats): closes is {eventId: sharp_close}; stats
    counts discovered/matched/pulled/unmatched/no_close plus with_close
    and pct_1x2_with_close (share of in-scope 1X2 fixtures with a
    close) plus the failure reason when discovery fails, plus
    "failures": [{eventId, reason}] — one entry per fixture that
    produced no close (reasons: unmatched / transport / no_history /
    no_pre_kickoff_point / shape — see the F5a landing record §0.6).
    """
    fetch = fetch or sharp.fetch_via_helper
    open_stream = open_stream or sharp.open_stream_via_helper
    sleep = sleep if sleep is not None else time.sleep
    # The tier gate applies only to the production path: when the caller
    # supplies explicit fetch/open_stream doubles, no live call and no
    # credential is involved, so the helper-presence gate must not
    # short-circuit the pull -- and the config the history fetch needs
    # is the helper-mode literal (the doubles ARE the transport; the
    # config only selects provider/mode). (CI: the vaulted helper CLI
    # lives outside the repo at ODDSPAPI_HELPER and is absent on the
    # runner; the unit tests inject fakes and must stay portable.
    # Production callers pass no doubles, so the gate still applies to
    # every live pull.)
    # NOTE: the identity check below is load-bearing. A wrapper around
    # the real helper (e.g. a logging/retry decorator) is not identical
    # to fetch_via_helper, so it skips the gate -- production wrappers
    # must go through fetch_via_helper by identity, or the gate must be
    # re-checked. No production caller wraps the transports today.
    # F-287: the same identity check routes the counter into the real
    # transports (a wrapper that calls the real transport without a
    # counter gets a refusal, not a silent uncounted call — so a
    # wrapper MUST pass the counter through itself).
    if fetch is sharp.fetch_via_helper or open_stream is sharp.open_stream_via_helper:
        config = sharp.production_sharp_config()
        if not config:
            return {}, {"discovery": "failed",
                        "reason": "sharp tier inert (helper missing)",
                        "scoped": len(scope), "discovered": 0, "matched": 0,
                        "pulled": 0, "unmatched": 0, "no_close": 0,
                        "with_close": 0, "pct_1x2_with_close": None,
                        "failures": []}
    else:
        config = dict(sharp.HELPER_MODE_CONFIG)
    stats = {"discovery": "ok", "reason": "", "scoped": len(scope),
             "discovered": 0, "matched": 0, "pulled": 0, "unmatched": 0,
             "no_close": 0, "with_close": 0, "pct_1x2_with_close": None,
             # F5a: one entry per fixture that produced no close, with
             # the reason (§0.6 of the F5a landing record) — the old
             # single "failed" status conflated transport failure with
             # no-pre-kickoff-point and hid the 5/6 Dec cause.
             "failures": []}
    capture_map = load_capture_map(run_dir)
    doc = None
    if capture_map:
        stats["discovery"] = "capture_map"
        stats["discovered"] = len(capture_map)
    else:
        day = datetime.fromisoformat(date_iso).date()
        from_d = (day - timedelta(days=1)).isoformat()
        to_d = (day + timedelta(days=1)).isoformat()
        url = sharp.oddspapi_fixtures_url(from_d, to_d)
        if fetch is sharp.fetch_via_helper:
            # Real transport: the counter goes in, the transport
            # guards and counts (F-287). Without one it refuses and
            # discovery fails below — no uncounted call.
            doc = sharp.fetch_via_helper(url, counter=counter)
        else:
            doc = fetch(url)
        if doc is None:
            stats["discovery"] = "failed"
            stats["reason"] = "fixture discovery returned nothing"
            return {}, stats
        items = doc if isinstance(doc, list) else (
            doc.get("fixtures") or doc.get("data") or [])
        stats["discovered"] = len(items) if isinstance(items, list) else 0
    closes = {}
    first = True
    for fx in scope:
        if capture_map:
            fid = capture_map.get(fx["eventId"])
        else:
            fid = sharp.parse_oddspapi_fixtures(doc, fx["home"], fx["away"],
                                                fx["kickoff_utc"])
        if fid is None:
            stats["unmatched"] += 1
            stats["failures"].append(
                {"eventId": fx["eventId"], "reason": "unmatched"})
            continue
        stats["matched"] += 1
        if not first:
            sleep(sharp.HISTORY_RATE_LIMIT_SECONDS)
        first = False
        if counter is not None:
            # Quota guard: history is quota-free but REFUSED once the
            # monthly quota is used up (OddsPapi FAQ). The raise
            # propagates -- a refused pull is never caught-and-continued.
            counter.check_before_quota_call(
                "oddspapi", "/v4/historical-odds", quota_cost=0)
        if open_stream is sharp.open_stream_via_helper:
            # Real transport: route through it with the counter (F-287).
            # The transport guards and counts the pull exactly once.
            stream_fn = (lambda url, _fx=fx, _fid=fid:
                         sharp.open_stream_via_helper(
                             url, counter=counter,
                             event_id=_fx["eventId"], fixture_id=_fid))
        else:
            stream_fn = open_stream
        close, fetch_reason = sharp.fetch_sharp_history_detailed(
            config, fid, fx["kickoff_utc"], open_stream=stream_fn)
        if close is None:
            stats["no_close"] += 1
            stats["failures"].append(
                {"eventId": fx["eventId"], "reason": fetch_reason})
            continue
        closes[fx["eventId"]] = close
        stats["pulled"] += 1
    stats["with_close"] = len(closes)
    stats["pct_1x2_with_close"] = (
        round(len(closes) / len(scope), 4) if scope else None)
    return closes, stats


def _empty_warn(stats):
    """The named WARN (F5a): a day with settled 1X2 picks but zero
    Pinnacle closes must be loud, never an exit-0 silence. Returns the
    warn dict {"code", "message"} or None. An empty scope is NOT a warn
    (3 Dec 2026: the board genuinely had no 1X2 picks); a day with
    scope but no closes is."""
    if not stats.get("scoped"):
        return None
    if stats.get("with_close"):
        return None
    if stats.get("discovery") == "failed":
        message = ("sharp history pull produced 0 Pinnacle closes for "
                   "%d settled 1X2 picks: discovery failed (%s). Re-run "
                   "sharp_history_pull.py --run-dir <run-dir> after the "
                   "egress/quota recovers; history stays available for "
                   "settled fixtures."
                   % (stats["scoped"], stats.get("reason") or ""))
    else:
        by_reason = {}
        for f in stats.get("failures") or []:
            by_reason[f.get("reason")] = by_reason.get(f.get("reason"), 0) + 1
        message = ("sharp history pull produced 0 Pinnacle closes for "
                   "%d settled 1X2 picks (failures by reason: %s)."
                   % (stats["scoped"], by_reason or "none recorded"))
    return {"code": "F5a-SHARP-EMPTY", "message": message}


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(
        description="Pull Pinnacle history closes for a run folder's "
                    "settled 1X2 fixtures (OddsPapi, quota-free).")
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--date", default=None,
                    help="board date YYYY-MM-DD (default: run-dir name)")
    ap.add_argument("--verdicts", default=None)
    ap.add_argument("--results", default=None)
    ap.add_argument("--out", default=None,
                    help="sharp_closing.json path (default <run-dir>/sharp_closing.json)")
    ap.add_argument("--limit", type=int, default=None,
                    help="pull at most N fixtures (smoke tests)")
    ap.add_argument("--dry-run", action="store_true",
                    help="list the scope without calling anything")
    args = ap.parse_args(argv)
    date_iso = args.date or os.path.basename(
        os.path.normpath(args.run_dir))
    verdicts_p = args.verdicts or os.path.join(args.run_dir, "verdicts.json")
    results_p = args.results or os.path.join(args.run_dir, "results.json")
    out_p = args.out or os.path.join(args.run_dir, "sharp_closing.json")
    try:
        with open(verdicts_p) as f:
            verdicts = json.load(f)
        with open(results_p) as f:
            results = json.load(f)
    except (OSError, ValueError) as exc:
        print("sharp_history_pull: cannot read inputs: %s: %s"
              % (type(exc).__name__, exc), file=sys.stderr)
        return 2
    if isinstance(verdicts, dict):
        verdicts = verdicts.get("verdicts") or []
    scope = load_scope(verdicts, results)
    if args.limit is not None:
        scope = scope[:args.limit]
    print("sharp_history_pull: %d in-scope settled 1X2 fixtures for %s"
          % (len(scope), date_iso))
    if args.dry_run:
        return 0
    closes, stats, counter = {}, None, None
    if not scope:
        # F5a: always write the outputs, even with an empty scope.
        # Before this, scope 0 returned before writing anything, so a
        # missing sharp_closing.json could mean "no 1X2 picks" or "the
        # pull never ran" (3 Dec 2026). The stats record the reason;
        # an empty scope is informational, not a WARN.
        stats = {"discovery": "not_needed",
                 "reason": "no settled 1X2 SELECTION picks in scope",
                 "scoped": 0, "discovered": 0, "matched": 0, "pulled": 0,
                 "unmatched": 0, "no_close": 0, "with_close": 0,
                 "pct_1x2_with_close": None, "failures": []}
    else:
        counter = CallCounter(date_iso, run_dir=args.run_dir)
        try:
            closes, stats = pull_sharp_history(scope, date_iso,
                                               run_dir=args.run_dir,
                                               counter=counter)
        except (QuotaExceededError, QuotaBaselineUnknownError,
                QuotaFrozenError, UnknownSpendReplacementError) as exc:
            # Quota-refusal path (F5a Phase C, /review Finding 1): the
            # guard refuses the first history call when the monthly
            # quota is used up (or no baseline resolves), so without
            # this the pull exits with a traceback and writes NEITHER
            # output file. Write empty outputs with the refusal as the
            # reason and the named WARN instead — the pull is
            # enhancement-only; scoring continues and its own WARN
            # still fires from the missing sharp prices.
            closes = {}
            stats = {"discovery": "refused",
                     "reason": "quota refused (%s): %s"
                               % (type(exc).__name__, exc),
                     "scoped": len(scope), "discovered": 0, "matched": 0,
                     "pulled": 0, "unmatched": 0, "no_close": 0,
                     "with_close": 0, "pct_1x2_with_close": None,
                     "failures": [{"eventId": fx["eventId"],
                                   "reason": "quota_refused"}
                                  for fx in scope]}
    stats["warn"] = _empty_warn(stats)
    print("sharp_history_pull: discovery=%s discovered=%d matched=%d "
          "pulled=%d unmatched=%d no_close=%d with_close=%d "
          "pct_1x2_with_close=%s %s"
          % (stats["discovery"], stats["discovered"], stats["matched"],
             stats["pulled"], stats["unmatched"], stats["no_close"],
             stats["with_close"], stats["pct_1x2_with_close"],
             stats["reason"]))
    if stats["warn"] is not None:
        print("SHARP_WARN %s: %s"
              % (stats["warn"]["code"], stats["warn"]["message"]))
    with open(out_p, "w") as f:
        json.dump(closes, f, indent=1)
    stats_p = os.path.join(os.path.dirname(out_p),
                           "sharp_closing_stats.json")
    with open(stats_p, "w") as f:
        json.dump({"date": date_iso, "stats": stats}, f, indent=1)
    print("sharp_history_pull: wrote %s (%d closes) and %s"
          % (out_p, len(closes), stats_p))
    if counter is not None:
        try:
            counter.write_call_log()
        except Exception as exc:
            # Counting must never fail the pull: the closes are written.
            print("sharp_history_pull: could not write call log (%s: %s)"
                  % (type(exc).__name__, exc), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
