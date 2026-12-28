#!/usr/bin/env python3
"""OddsPapi fixtureId capture (pre-match, starts 2 Dec run).

Run once per run, right after acquire, reading events.json (the
Bookie fixture list). It writes <run-dir>/oddspapi_fixture_ids.json
— the map the post-settlement history pull (sharp_history_pull.py)
reads instead of re-discovering and re-matching by team name.

  python3 capture_fixture_ids.py --run-dir ~/workspace/daily-runs/2026-12-02
  python3 capture_fixture_ids.py --run-dir <dir> --fixtures-doc saved.json --dry-run

Discovery is ONE quota call per run (a 3-day /v4/fixtures window via the
vaulted helper; the key is never a value here). The call goes through
sharp_closing.fetch_via_helper — the one counting boundary for
OddsPapi calls (F-287) — which guards it against the monthly quota
and records it on the CallCounter exactly once; without a counter the
transport refuses the call and discovery fails loudly instead of
burning quota uncounted. The per-run call log is written beside the
capture map. History pulls after settlement are quota-free but are
REFUSED once quota is used up (OddsPapi FAQ) — so the quota guard
gates the history pull too.

Matching uses sharp_closing.match_fixture (real participant1Name /
participant2Name shape, SRL guard, trueStartTime preferred for the loose
date check). Unmatched fixtures are recorded with a reason, never
invented — an unmatched fixture simply gets no sharp close (the
Bookie close remains the default). Exit 0 even when discovery fails
(capture is an enhancement); exit 2 only when the run folder's own
inputs are unreadable.
"""

import json
import os
import stat
import sys
import tempfile
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sharp_closing as sharp
from call_counter import CallCounter


def _atomic_write_json(path, doc):
    """Atomic JSON write: readers never see a half written map.

    Inputs: target path and the document, written with json.dump
    indent 1 and no trailing newline exactly as the capture map
    write did before. Outputs: none. Failure behaviour: the temp
    is an exclusive mkstemp inode in the target folder, so a
    planted link at the fixed temp name or at the target is never
    written through. Existing permission bits are preserved with
    special bits masked, a new file gets 0o644, and a failed write
    removes only its own temp, keeps the old target, and
    re-raises.
    """
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    try:
        st = os.lstat(path)
        mode = st.st_mode & 0o777 if stat.S_ISREG(st.st_mode) else 0o644
    except OSError:
        mode = 0o644
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".capture-fixture-ids-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _parse_ko(raw):
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def load_fixtures(run_dir, events_path=None, verdicts_path=None):
    """Bookie fixtures for the run: [{eventId, home, away,
    kickoff_utc}]. events.json is the source (the full fixture list);
    verdicts.json is the fallback (one row per verdict)."""
    path = events_path or os.path.join(run_dir, "events.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        items = doc if isinstance(doc, list) else (
            doc.get("events") or doc.get("fixtures") or [])
    else:
        path = verdicts_path or os.path.join(run_dir, "verdicts.json")
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        items = doc.get("verdicts") if isinstance(doc, dict) else doc
    out = []
    for fx in items or []:
        if not isinstance(fx, dict):
            continue
        ko = _parse_ko(fx.get("kickoff_wat") or fx.get("kickoff_utc")
                       or fx.get("kickoff"))
        if ko is None or not fx.get("eventId"):
            continue
        out.append({"eventId": fx["eventId"], "home": fx.get("home"),
                    "away": fx.get("away"), "kickoff_utc": ko})
    return out


def capture(fixtures, date_iso, fetch=None, counter=None):
    """Match every fixture to an OddsPapi fixtureId.

    fetch: callable(date_iso) -> fixtures doc (default: the vaulted
    helper via sharp_closing.fetch_via_helper — the one counting
    boundary, F-287 — with the counter threaded through, so the
    discovery call is guarded and recorded exactly once; without a
    counter the transport refuses and discovery fails). counter:
    CallCounter or None. Returns (mapping, stats)."""
    if fetch is None:
        def fetch(d):
            day = datetime.fromisoformat(d).date()
            url = sharp.oddspapi_fixtures_url(
                (day - timedelta(days=1)).isoformat(),
                (day + timedelta(days=1)).isoformat())
            return sharp.fetch_via_helper(url, counter=counter)
    stats = {"discovery": "ok", "reason": "", "fixtures": len(fixtures),
             "discovered": 0, "matched": 0, "unmatched": 0}
    doc = fetch(date_iso)
    if doc is None:
        stats["discovery"] = "failed"
        stats["reason"] = "fixture discovery returned nothing"
        return {}, stats
    items = doc if isinstance(doc, list) else (
        doc.get("fixtures") or doc.get("data") or [])
    stats["discovered"] = len(items) if isinstance(items, list) else 0
    mapping = {}
    for fx in fixtures:
        fid, info = sharp.match_fixture(doc, fx["home"], fx["away"],
                                        fx["kickoff_utc"])
        if fid is None:
            stats["unmatched"] += 1
            mapping[fx["eventId"]] = {"fixtureId": None,
                                      "reason": "no_match_in_window"}
            continue
        stats["matched"] += 1
        rec = {"fixtureId": fid}
        rec.update(info or {})
        rec["kickoff_utc"] = fx["kickoff_utc"].astimezone(timezone.utc) \
            .isoformat().replace("+00:00", "Z")
        mapping[fx["eventId"]] = rec
    return mapping, stats


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(
        description="Capture OddsPapi fixtureIds pre-match for a run folder.")
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--date", default=None,
                    help="board date YYYY-MM-DD (default: run-dir name)")
    ap.add_argument("--events", default=None)
    ap.add_argument("--verdicts", default=None)
    ap.add_argument("--fixtures-doc", default=None,
                    help="saved /v4/fixtures response (offline / dry-run)")
    ap.add_argument("--out", default=None)
    ap.add_argument("--dry-run", action="store_true",
                    help="match only, write nothing, make no live call "
                         "(requires --fixtures-doc)")
    args = ap.parse_args(argv)
    date_iso = args.date or os.path.basename(
        os.path.normpath(args.run_dir))
    try:
        fixtures = load_fixtures(args.run_dir, args.events, args.verdicts)
    except (OSError, ValueError) as exc:
        print("capture_fixture_ids: cannot read inputs: %s: %s"
              % (type(exc).__name__, exc), file=sys.stderr)
        return 2
    fetch = None
    if args.fixtures_doc:
        with open(args.fixtures_doc, encoding="utf-8") as f:
            saved = json.load(f)
        fetch = lambda _date: saved  # noqa: E731
    elif args.dry_run:
        print("capture_fixture_ids: --dry-run needs --fixtures-doc",
              file=sys.stderr)
        return 2
    counter = None
    if not args.dry_run:
        counter = CallCounter(date_iso, run_dir=args.run_dir)
    mapping, stats = capture(fixtures, date_iso, fetch=fetch,
                             counter=counter)
    print("capture_fixture_ids: discovery=%s discovered=%d matched=%d "
          "unmatched=%d of %d fixtures %s"
          % (stats["discovery"], stats["discovered"], stats["matched"],
             stats["unmatched"], stats["fixtures"], stats["reason"]))
    if args.dry_run:
        for eid, rec in mapping.items():
            print("  %s -> %s" % (eid, rec.get("fixtureId") or rec.get("reason")))
        return 0
    out_p = args.out or os.path.join(args.run_dir, "oddspapi_fixture_ids.json")
    doc = {"date": date_iso, "generated_at_utc":
           datetime.now(timezone.utc).isoformat(),
           "window": {"from": (datetime.fromisoformat(date_iso).date()
                               - timedelta(days=1)).isoformat(),
                      "to": (datetime.fromisoformat(date_iso).date()
                             + timedelta(days=1)).isoformat()},
           "stats": stats, "mapping": mapping}
    _atomic_write_json(out_p, doc)
    print("capture_fixture_ids: wrote %s" % out_p)
    if counter is not None:
        try:
            counter.write_call_log()
        except Exception as exc:
            # Counting must never fail the capture: the map is written.
            print("capture_fixture_ids: could not write call log (%s: %s)"
                  % (type(exc).__name__, exc), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
