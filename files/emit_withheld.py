#!/usr/bin/env python3
"""Emit a WITHHELD event + page when the gate fails (Peter's decision,
1 Dec 2026 ~18:03 WAT).

Usage:
    emit_withheld.py <run_dir> [--run-date YYYY-MM-DD]
        [--artifact report.html] [--fix-note <text>]
    emit_withheld.py <run_dir> --resolve --superseded-by <ref>
    emit_withheld.py <run_dir> --record-attempt <note>

On a gate failure (blocking FAIL or blocking PENDING in checklist.json,
i.e. the checks that stop a --final run):
  - writes withheld_<run_date>.json in the run folder (machine-readable
    event: failing checks, run id, timestamp, fix attempts, fixed flag)
  - builds withheld.html via withheld_page.py (names the failing checks,
    states a fix is underway and when the board will follow)
  - prints a chat-ready summary for the run agent to deliver
Exit 0 when an event was emitted; exit 2 when there is no gate failure
(nothing withheld); exit 1 on a real error (missing/corrupt
checklist.json, missing event file for --resolve/--record-attempt).

--resolve marks the event fixed (watcher use, after the gate clears and
the corrected board is delivered with a correction note superseding the
WITHHELD page). --record-attempt appends a fix-attempt note to the
event. The page is sent regardless of the fix outcome — never silently
missing.

Exit codes: 0 event emitted; 2 no gate failure (nothing withheld);
1 real error (missing/corrupt checklist.json, missing event file for
--resolve/--record-attempt); 3 the WITHHELD page itself failed its
code-free self-check — the page is NOT sent and the failure escalates
as a withheld-event of type WITHHELD_PAGE_UNSAFE (plan §A1, C1 §8.1).

On every emit the WITHHELD page is also recorded in the delivery
ledger as kind ``notice`` (plan §A1, C1 §8.1) via delivery_ledger's
record_notice. The ledger write is best-effort: a ledger failure must
never lose the WITHHELD page or event — it is reported on stderr and
recorded in the event's ``ledger_notice`` field instead.
"""
import argparse
import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import delivery_ledger as dl  # noqa: E402
from withheld_page import (  # noqa: E402
    WithheldPageUnsafeError, build_withheld_page, gate_failure_items)


def _record_notice_best_effort(ledger_path, run_date, event_file, note,
                               chat_id="chat"):
    """Record the WITHHELD page in the ledger as kind 'notice'.

    Best-effort by design: returns "recorded" or "failed: <reason>".
    A ledger failure never blocks the WITHHELD page or event.
    """
    try:
        dl.record_notice(ledger_path, run_date,
                         artifact=dl.NOTICE_ARTIFACT, chat_id=chat_id,
                         event=os.path.basename(event_file), note=note)
        return "recorded"
    except Exception as exc:  # noqa: BLE001 - ledger must never lose a WITHHELD
        print("WARNING: could not record WITHHELD notice in ledger %s: %s"
              % (ledger_path, exc), file=sys.stderr)
        return "failed: %s" % exc


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


def _today_wat():
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo("Africa/Lagos")).strftime("%Y-%m-%d")


def _load_checklist(run_dir):
    path = os.path.join(run_dir, "checklist.json")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        raise
    except (ValueError, UnicodeDecodeError, OSError) as exc:
        raise ValueError("checklist %s is unreadable: %s" % (path, exc))
    if isinstance(data, dict) and isinstance(data.get("items"), list):
        return data
    raise ValueError("checklist %s has no 'items' list" % path)


def _atomic_write_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1)
    os.replace(tmp, path)


def _event_path(run_dir, run_date):
    return os.path.join(run_dir, "withheld_%s.json" % run_date)


def _load_event(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def cmd_emit(run_dir, run_date, artifact, fix_note, ledger_path=None,
             chat_id="chat"):
    try:
        checklist = _load_checklist(run_dir)
    except FileNotFoundError:
        print("ERROR: no checklist.json in %s; cannot tell what failed"
              % run_dir, file=sys.stderr)
        return 1
    except ValueError as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return 1
    failing = gate_failure_items(checklist.get("items", []))
    if not failing:
        print("no gate failure in %s; nothing withheld" % run_dir)
        return 2
    event_file = _event_path(run_dir, run_date)
    attempts = []
    previously_fixed = False
    if os.path.exists(event_file):
        try:
            old = _load_event(event_file)
            attempts = old.get("fix_attempts", []) or []
            previously_fixed = old.get("status") == "fixed"
        except (ValueError, OSError):
            attempts = []
    if previously_fixed:
        attempts.append({"at_utc": _now_iso(),
                         "note": "gate failed again after a fix; "
                                 "WITHHELD re-issued"})
    event = {
        "run_date": run_date,
        "run_id": os.path.basename(os.path.abspath(run_dir)),
        "generated_at_utc": _now_iso(),
        "status": "withheld",
        "event_type": "WITHHELD",
        # C1 §8.2 step 1: the event carries the verdict file path. Today
        # the gate's verdict file is the run checklist (checklist.json);
        # after the C1 merge this becomes verifier_result_<date>.json.
        "verdict_file": "checklist.json",
        "artifact": artifact,
        "failing_checks": [
            {"id": it.get("id"), "title": it.get("title"),
             "rule": it.get("rule"), "blocking": bool(it.get("blocking")),
             "status": it.get("status"), "evidence": it.get("evidence")}
            for it in failing],
        "checklist_summary": checklist.get("summary"),
        "fix_attempts": attempts,
        "fixed": False,
        "fixed_at_utc": None,
        "superseded_by": None,
        "ledger_notice": None,
    }
    _atomic_write_json(event_file, event)
    try:
        page_path, n_named = build_withheld_page(
            run_dir, run_date=run_date, artifact=artifact,
            fix_note=fix_note)
    except WithheldPageUnsafeError as exc:
        # Plan §A1 / C1 §8.1: the page is NOT sent; the failure escalates
        # as a withheld-event of type WITHHELD_PAGE_UNSAFE. The event
        # file (already written above) is updated in place so the
        # watcher still has a trigger, and the escalation is recorded in
        # the ledger as a notice — the page itself never goes out.
        event["event_type"] = "WITHHELD_PAGE_UNSAFE"
        event["unsafe_tokens"] = exc.tokens
        event["page"] = None
        event["ledger_notice"] = _record_notice_best_effort(
            ledger_path or dl.DEFAULT_LEDGER_PATH, run_date, event_file,
            "WITHHELD_PAGE_UNSAFE — page NOT sent (code-like tokens: %s)"
            % ", ".join(exc.tokens), chat_id=chat_id)
        _atomic_write_json(event_file, event)
        print("ESCALATION: WITHHELD_PAGE_UNSAFE — the WITHHELD page for "
              "%s failed its code-free self-check (tokens: %s) and was "
              "NOT sent. Event %s updated; fix the checklist evidence "
              "that carried a code and re-emit."
              % (run_date, ", ".join(exc.tokens),
                 os.path.basename(event_file)), file=sys.stderr)
        return 3
    except (FileNotFoundError, ValueError, OSError) as exc:
        print("ERROR: could not build withheld page: %s" % exc,
              file=sys.stderr)
        return 1
    event["ledger_notice"] = _record_notice_best_effort(
        ledger_path or dl.DEFAULT_LEDGER_PATH, run_date, event_file,
        "WITHHELD page emitted for delivery (chat + Telegram when "
        "wired)", chat_id=chat_id)
    _atomic_write_json(event_file, event)
    print("WITHHELD — %s board: %d failing check%s"
          % (run_date, len(failing), "" if len(failing) == 1 else "s"))
    for it in failing:
        print("  - %s: %s — %s"
              % (it.get("id"), it.get("title"),
                 str(it.get("evidence") or "")[:160]))
    print("Artifact withheld: %s (no selections, no slip codes in this "
          "message)." % artifact)
    print("A fix is underway; the next watcher window runs at 06:25 after "
          "the 06:00 delivery (22:45 after the 22:00 early pass). If the "
          "gate clears, the fixed board follows "
          "with a correction note superseding this page; if not, this "
          "WITHHELD page stands.")
    print("Event: %s · Page: %s (%d check%s named)"
          % (os.path.basename(event_file), os.path.basename(page_path),
             n_named, "" if n_named == 1 else "s"))
    return 0


def cmd_emit_generic(run_dir, run_date, artifact, reasons,
                     ledger_path=None, chat_id="chat"):
    """Emit a WITHHELD event + page from gate reasons alone (fix-round M3).

    Used when the checklist carries no failing items (or there is no
    checklist at all) but the delivery gate still says WITHHELD — e.g.
    a missing checklist.json, or all-PASS items with validator_exit
    null. cmd_emit returns 1/2 in those cases and emits nothing; without
    this the gate exits 3 but no withheld.html exists and the delivery
    step has nothing to send. The page names the gate's own reasons
    (never invented checks) and carries no selections, codes or prices.
    Returns 0 on emit, 1 on error, 3 if the page fails its code-free
    self-check (same escalation shape as cmd_emit).
    """
    from withheld_page import build_withheld_html
    reasons = list(reasons or ["delivery gate withheld the board"])
    failing = [{"id": "delivery-gate",
                "title": "Delivery gate withheld the board",
                "rule": "", "blocking": True, "status": "FAIL",
                "evidence": r} for r in reasons]
    event_file = _event_path(run_dir, run_date)
    attempts = []
    previously_fixed = False
    if os.path.exists(event_file):
        try:
            old = _load_event(event_file)
            attempts = old.get("fix_attempts", []) or []
            previously_fixed = old.get("status") == "fixed"
        except (ValueError, OSError):
            attempts = []
    if previously_fixed:
        attempts.append({"at_utc": _now_iso(),
                         "note": "gate failed again after a fix; "
                                 "WITHHELD re-issued"})
    event = {
        "run_date": run_date,
        "run_id": os.path.basename(os.path.abspath(run_dir)),
        "generated_at_utc": _now_iso(),
        "status": "withheld",
        "event_type": "WITHHELD",
        "verdict_file": "checklist.json",
        "artifact": artifact,
        "failing_checks": [
            {"id": it.get("id"), "title": it.get("title"),
             "rule": it.get("rule"), "blocking": bool(it.get("blocking")),
             "status": it.get("status"), "evidence": it.get("evidence")}
            for it in failing],
        "checklist_summary": None,
        "fix_attempts": attempts,
        "fixed": False,
        "fixed_at_utc": None,
        "superseded_by": None,
        "ledger_notice": None,
    }
    _atomic_write_json(event_file, event)
    try:
        page = build_withheld_html(
            run_date=run_date,
            run_dir_name=os.path.basename(os.path.abspath(run_dir)),
            artifact=artifact, failing=failing, summary=None,
            checklist_path="checklist.json")
    except WithheldPageUnsafeError as exc:
        event["event_type"] = "WITHHELD_PAGE_UNSAFE"
        event["unsafe_tokens"] = exc.tokens
        event["page"] = None
        event["ledger_notice"] = _record_notice_best_effort(
            ledger_path or dl.DEFAULT_LEDGER_PATH, run_date, event_file,
            "WITHHELD_PAGE_UNSAFE — page NOT sent (code-like tokens: %s)"
            % ", ".join(exc.tokens), chat_id=chat_id)
        _atomic_write_json(event_file, event)
        print("ESCALATION: WITHHELD_PAGE_UNSAFE — the generic WITHHELD "
              "page for %s failed its code-free self-check (tokens: %s) "
              "and was NOT sent. Event %s updated."
              % (run_date, ", ".join(exc.tokens),
                 os.path.basename(event_file)), file=sys.stderr)
        return 3
    page_path = os.path.join(run_dir, "withheld.html")
    try:
        with open(page_path, "w", encoding="utf-8") as f:
            f.write(page)
    except OSError as exc:
        print("ERROR: could not write withheld page: %s" % exc,
              file=sys.stderr)
        return 1
    event["ledger_notice"] = _record_notice_best_effort(
        ledger_path or dl.DEFAULT_LEDGER_PATH, run_date, event_file,
        "WITHHELD page emitted for delivery (gate reasons, no failing "
        "checklist items)", chat_id=chat_id)
    _atomic_write_json(event_file, event)
    print("WITHHELD — %s board: gate withheld with no failing checklist "
          "items (%d gate reason%s)"
          % (run_date, len(reasons), "" if len(reasons) == 1 else "s"))
    for r in reasons:
        print("  - %s" % r)
    print("Artifact withheld: %s (no selections, no slip codes in this "
          "message)." % artifact)
    print("Event: %s · Page: %s"
          % (os.path.basename(event_file), os.path.basename(page_path)))
    return 0


def cmd_resolve(run_dir, run_date, superseded_by):
    event_file = _event_path(run_dir, run_date)
    if not os.path.exists(event_file):
        print("ERROR: no withheld event %s to resolve" % event_file,
              file=sys.stderr)
        return 1
    try:
        event = _load_event(event_file)
    except (ValueError, OSError) as exc:
        print("ERROR: withheld event unreadable: %s" % exc, file=sys.stderr)
        return 1
    event["status"] = "fixed"
    event["fixed"] = True
    event["fixed_at_utc"] = _now_iso()
    event["superseded_by"] = superseded_by
    _atomic_write_json(event_file, event)
    print("withheld event %s marked fixed (superseded by %s)"
          % (os.path.basename(event_file), superseded_by))
    return 0


def cmd_record_attempt(run_dir, run_date, note):
    event_file = _event_path(run_dir, run_date)
    if not os.path.exists(event_file):
        print("ERROR: no withheld event %s to record an attempt on"
              % event_file, file=sys.stderr)
        return 1
    try:
        event = _load_event(event_file)
    except (ValueError, OSError) as exc:
        print("ERROR: withheld event unreadable: %s" % exc, file=sys.stderr)
        return 1
    event.setdefault("fix_attempts", []).append(
        {"at_utc": _now_iso(), "note": note})
    _atomic_write_json(event_file, event)
    print("recorded fix attempt on %s (%d total)"
          % (os.path.basename(event_file), len(event["fix_attempts"])))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Emit (or resolve) a WITHHELD event + page for a run "
                    "folder whose gate failed.")
    ap.add_argument("run_dir")
    ap.add_argument("--run-date", default=None,
                    help="run date YYYY-MM-DD (default: folder name, else "
                         "today in Africa/Lagos)")
    ap.add_argument("--artifact", default="report.html",
                    help="artifact withheld (default: report.html)")
    ap.add_argument("--fix-note", default=None,
                    help="what the page says about the fix underway")
    ap.add_argument("--resolve", action="store_true",
                    help="mark the withheld event fixed")
    ap.add_argument("--superseded-by", default=None,
                    help="delivery reference for --resolve (e.g. the "
                         "corrected board's delivery)")
    ap.add_argument("--record-attempt", default=None,
                    help="append a fix-attempt note to the event")
    ap.add_argument("--ledger", default=None,
                    help="delivery ledger file for the kind-'notice' "
                         "record (default: hidden_files/"
                         "delivery_ledger.json)")
    ap.add_argument("--chat-id", default="chat",
                    help="chat id for the ledger notice (default: 'chat' "
                         "— the WITHHELD page is delivered in this chat "
                         "today; Telegram carries it too once wired)")
    args = ap.parse_args(argv)
    run_date = args.run_date
    if not run_date:
        base = os.path.basename(os.path.abspath(args.run_dir))
        run_date = base if len(base) == 10 and base[4] == "-" \
            and base[7] == "-" else _today_wat()
    if args.resolve:
        return cmd_resolve(args.run_dir, run_date, args.superseded_by
                           or "corrected board delivered")
    if args.record_attempt is not None:
        return cmd_record_attempt(args.run_dir, run_date,
                                  args.record_attempt)
    return cmd_emit(args.run_dir, run_date, args.artifact, args.fix_note,
                    ledger_path=args.ledger, chat_id=args.chat_id)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
