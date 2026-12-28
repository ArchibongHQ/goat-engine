"""B3 shadow driver glue (14 Dec 2026) — caller for the B3 writer
(b3_shadow/2) output + settler/adapter/checker library. Record-only, fail-open,
shadow only: decides/books/sends nothing, never gates a board.

Phases (shadow date D, WAT run dirs <root>/YYYY-MM-DD/):
  daily   check_file(D/b3_shadow_D.jsonl, "daily") (+ early_ file
          reported, never clock-authoritative). PASS appends one
          deduped line to <root>/b3_clock_ledger.jsonl — that line
          is the only thing that starts/counts a sample day.
  settle  run at D+48h: load_capture_rows(adjacent D-1/D/D+1
          closing_odds jsonl[.gz]) -> build_feeds(rows, capture,
          merged closing_prices D-1/D/D+1, merged results D/D+1/D+2)
          -> settle_file(...) per shadow file present, then
          check_file(..., "settled"). Adapter report + settler
          report + checker verdict recorded together in
          D/b3_driver_report_D_settle.json (atomic). Idempotent:
          settle_file is a no-op re-run; conflicts never rewritten.

NO_FILE is a verdict, not a pass: the writer writes nothing when
zero blocked (or kill switch off), so a missing file proves
nothing until a post-merge verifier run is evidenced elsewhere.
"""
import argparse
import gzip
import json
import os
import stat
import sys
import tempfile
from datetime import date, timedelta, datetime, timezone

try:
    from engine.b3_daily_check import check_file
    from engine.b3_feed_adapter import build_feeds, load_capture_rows
    from engine.b3_settler import settle_file
except ImportError:  # direct script run from files/
    sys.path.insert(0, os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))
    from engine.b3_daily_check import check_file
    from engine.b3_feed_adapter import build_feeds, load_capture_rows
    from engine.b3_settler import settle_file

GRADER_FAMILIES = {"draw_no_bet", "double_chance", "1x2",
                   "match_winner", "full_time_result", "totals",
                   "over_under", "goals_over_under", "btts",
                   "both_teams_to_score", "asian_handicap", "handicap"}
# Closing prob computable, result NOT gradeable yet (pending+listed):
PENDING_GRADE_FAMILIES = {"goal_bounds", "excluded_goals",
                          "team_totals", "corners", "both_halves"}
DC_OUTCOMES = {"home or draw", "1x", "home/draw", "draw or away",
               "x2", "draw/away", "home or away", "12", "home/away"}


def _d(text):
    return date.fromisoformat(text)


def _shift(day, n):
    return (day + timedelta(days=n)).isoformat()


def shadow_files(root, day):
    """[(prefix, path)] main first; early_ reported, not counted."""
    run = os.path.join(root, day.isoformat())
    return [("", os.path.join(run, "b3_shadow_%s.jsonl" % day)),
            ("early_", os.path.join(
                run, "early_b3_shadow_%s.jsonl" % day))]


def capture_paths(root, day):
    """Adjacent closing capture: kickoffs near midnight land in the
    neighbouring run dir; adapter keeps strictly pre-kickoff, latest
    wins, so over-including adjacent files is safe."""
    paths = []
    for n in (-1, 0, 1):
        d = _shift(day, n)
        for suffix in (".jsonl", ".jsonl.gz"):
            p = os.path.join(root, d, "closing_odds", d + suffix)
            if os.path.exists(p):
                paths.append(p)
    return paths


def _load_json_maybe_gz(path):
    for candidate in (path, path + ".gz"):
        if not os.path.exists(candidate):
            continue
        opener = gzip.open if candidate.endswith(".gz") else open
        try:
            with opener(candidate, "rt") as fh:
                doc = json.load(fh)
            return doc if isinstance(doc, dict) else {}
        except (OSError, ValueError):
            return {}
    return {}


def merged_closing_prices(root, day):
    """closing_prices.json fallback tier, D-1/D/D+1 merged by event;
    later date wins per (event, market_id, specifier, outcome) is
    unnecessary — adapter applies pre-kickoff + completeness on the
    whole block, so entries are simply concatenated per event."""
    prices = {}
    for n in (-1, 0, 1):
        d = _shift(day, n)
        doc = _load_json_maybe_gz(os.path.join(root, d,
                                               "closing_prices.json"))
        for event_id, entries in (doc.get("prices") or {}).items():
            prices.setdefault(str(event_id), []).extend(entries or [])
    return {"prices": prices}


def merged_results(root, day):
    """results.json D/D+1/D+2: late finishers surface in later
    fetches. Dedupe by eventId preferring ended/void over pending;
    disputed/deferred unioned (adapter holds them pending)."""
    fixtures, held = {}, {"disputed": [], "deferred": []}
    rank = {"ended": 2, "void": 2, "voided": 2}
    for n in (0, 1, 2):
        d = _shift(day, n)
        doc = _load_json_maybe_gz(os.path.join(root, d, "results.json"))
        for field in held:
            held[field].extend(doc.get(field) or [])
        for fx in doc.get("fixtures") or []:
            if not isinstance(fx, dict) or not fx.get("eventId"):
                continue
            eid = str(fx["eventId"])
            old = fixtures.get(eid)
            if old is None or rank.get(
                    str(fx.get("status") or "").lower(), 0) >= rank.get(
                    str(old.get("status") or "").lower(), 0):
                fixtures[eid] = fx
    return {"fixtures": list(fixtures.values()), **held}


def read_rows(path):
    with open(path) as fh:
        lines = [json.loads(l) for l in fh if l.strip()]
    return (lines[0], lines[1:]) if lines else ({}, [])


def first_real_checks(rows):
    """First-real-/2-file review list (report only, never a gate):
    grader-set families, DC naming, KEEP shipped implied_prob."""
    out = {"grader_gap_legs": [], "dc_bad_names": [],
           "keep_shipped_implied_missing": [], "families": {}}
    for row in rows:
        if not row.get("would_have_swapped"):
            continue
        for field in ("target", "shipped"):
            leg = row.get(field) or {}
            fam = str(leg.get("family") or "").strip().lower()
            out["families"][fam] = out["families"].get(fam, 0) + 1
            if fam not in GRADER_FAMILIES:
                out["grader_gap_legs"].append(
                    {"event_id": row.get("event_id"), "half": field,
                     "family": fam,
                     "pending_grade": fam in PENDING_GRADE_FAMILIES})
            if fam == "double_chance" and str(
                    leg.get("outcome") or "").strip().lower() \
                    not in DC_OUTCOMES:
                out["dc_bad_names"].append(
                    {"event_id": row.get("event_id"), "half": field,
                     "outcome": leg.get("outcome")})
        if row.get("action_taken") in ("KEEP_LABELLED", "KEEP"):
            implied = (row.get("shipped") or {}).get("implied_prob")
            try:
                ok = implied is not None and 0 < float(implied) < 100
            except (TypeError, ValueError):
                ok = False
            if not ok:
                out["keep_shipped_implied_missing"].append(
                    row.get("event_id"))
    return out


def _atomic_json(path, doc):
    """Write doc as JSON to path through an exclusive temp inode.

    Inputs: target path and a report dict. Outputs: none. Failure
    behaviour: doc is serialised first, so unserialisable data
    raises before the target folder is touched. The temp is an
    exclusive mkstemp inode in the target folder, so a planted link
    at the old fixed temp name or at the target is never written
    through. Existing permission bits are preserved with special
    bits masked, a new file gets 0o644, and a failed write removes
    only its own temp, keeps the old target, and re-raises. No
    folder is created, so a missing target folder raises as the old
    open did. Bytes are json.dump with indent 2 and default str,
    exactly as before.
    """
    text = json.dumps(doc, indent=2, default=str)
    folder = os.path.dirname(os.path.abspath(path))
    try:
        st = os.lstat(path)
        mode = st.st_mode & 0o777 if stat.S_ISREG(st.st_mode) else 0o644
    except OSError:
        mode = 0o644
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".b3-driver-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _ledger_append(root, entry):
    """Append clock line once per (date, phase); returns True if new."""
    path = os.path.join(root, "b3_clock_ledger.jsonl")
    seen = set()
    if os.path.exists(path):
        with open(path) as fh:
            for line in fh:
                try:
                    old = json.loads(line)
                    seen.add((old.get("date"), old.get("phase")))
                except ValueError:
                    continue
    if (entry["date"], entry["phase"]) in seen:
        return False
    with open(path, "a") as fh:
        fh.write(json.dumps(entry) + "\n")
    return True


def run_daily(root, day, now=None):
    now = now or datetime.now(timezone.utc).isoformat()
    report = {"phase": "daily", "date": day.isoformat(), "at": now,
              "files": {}}
    for prefix, path in shadow_files(root, day):
        verdict = check_file(path, "daily")
        report["files"][prefix or "main"] = verdict
        if prefix == "" and verdict.get("verdict") == "PASS":
            _header, rows = read_rows(path)
            report["first_real_checks"] = first_real_checks(rows)
            report["clock_day_counted"] = _ledger_append(root, {
                "date": day.isoformat(), "phase": "daily_pass",
                "at": now, "counted": verdict.get("counted"),
                "rows": verdict.get("rows")})
    report["verdict"] = report["files"]["main"].get("verdict")
    run_dir = os.path.join(root, day.isoformat())
    if os.path.isdir(run_dir):
        _atomic_json(os.path.join(
            run_dir, "b3_driver_report_%s_daily.json" % day), report)
    return report


def run_settle(root, day, now=None):
    now = now or datetime.now(timezone.utc).isoformat()
    report = {"phase": "settle", "date": day.isoformat(), "at": now,
              "capture_files": [os.path.basename(p)
                                for p in capture_paths(root, day)],
              "files": {}}
    capture = list(load_capture_rows(capture_paths(root, day)))
    prices, results = merged_closing_prices(root, day), \
        merged_results(root, day)
    for prefix, path in shadow_files(root, day):
        if not os.path.exists(path):
            report["files"][prefix or "main"] = {"verdict": "NO_FILE"}
            continue
        _header, rows = read_rows(path)
        feeds = build_feeds(rows, capture, prices, results)
        settled = settle_file(path, feeds["results_feed"],
                              feeds["closing_feed"], now)
        verdict = check_file(path, "settled")
        report["files"][prefix or "main"] = {
            "adapter_report": feeds["report"],
            "settler_report": settled, "checker": verdict,
            "first_real_checks": first_real_checks(rows)}
    report["verdict"] = (report["files"].get("main", {})
                         .get("checker", {}).get("verdict")
                         or report["files"]["main"].get("verdict"))
    if report["verdict"] == "PASS_SETTLED":
        main = report["files"]["main"]
        _ledger_append(root, {
            "date": day.isoformat(), "phase": "settled_pass",
            "at": now,
            "counted": main["checker"].get("counted"),
            "closing_coverage": main["checker"].get(
                "closing_coverage"),
            "explicit_ok": main["adapter_report"].get("explicit_ok"),
            "explicit_miss": main["adapter_report"].get(
                "explicit_miss")})
    run_dir = os.path.join(root, day.isoformat())
    if os.path.isdir(run_dir):
        _atomic_json(os.path.join(
            run_dir, "b3_driver_report_%s_settle.json" % day), report)
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("phase", choices=("daily", "settle"))
    ap.add_argument("--date", required=True,
                    help="shadow date YYYY-MM-DD (settle: D, run D+48h)")
    ap.add_argument("--root", default=os.path.expanduser(
        "~/workspace/daily-runs"))
    args = ap.parse_args(argv)
    day = _d(args.date)
    report = (run_daily if args.phase == "daily" else run_settle)(
        args.root, day)
    print(json.dumps({k: report[k] for k in
                      ("phase", "date", "verdict")}, indent=2))
    return 0 if report["verdict"] in ("PASS", "PASS_SETTLED") else 1


if __name__ == "__main__":
    raise SystemExit(main())
