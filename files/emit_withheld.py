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
checklist.json with no preflight log to fall back on, missing event
file for --resolve/--record-attempt). When checklist.json is absent
but a preflight log in the run folder records FAIL checks, the event
and page are emitted from that log (preflight-only failure).

--resolve marks the event fixed (watcher use, after the gate clears and
the corrected board is delivered with a correction note superseding the
WITHHELD page). --record-attempt appends a fix-attempt note to the
event. The page is sent regardless of the fix outcome — never silently
missing.

Exit codes: 0 event emitted; 2 no gate failure (nothing withheld,
including an honest no-code board: clean verifier, every slip empty
with a named reason, only downstream booking checks PENDING);
1 real error (missing/corrupt checklist.json with no verifier or
withheld record to read, missing event file for
--resolve/--record-attempt); 4 this exact WITHHELD failure is
already recorded in the delivery ledger, so the page must not be
sent again; 3 the WITHHELD page itself failed its
code-free self-check — the page is NOT sent and the failure escalates
as a withheld-event of type WITHHELD_PAGE_UNSAFE (plan §A1, C1 §8.1).

On every emit the WITHHELD page is also recorded in the delivery
ledger as kind ``notice`` (plan §A1, C1 §8.1) via delivery_ledger's
record_notice. The ledger write is best-effort: a ledger failure must
never lose the WITHHELD page or event — it is reported on stderr and
recorded in the event's ``ledger_notice`` field instead.
"""
import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import delivery_ledger as dl  # noqa: E402
def _load_withheld_page():
    """Load the withheld_page.py beside this file, by path.

    A plain import can return a stale copy another module loaded
    from a different tree (live drift): the gate then runs old
    rules or crashes on a new signature. The sibling file is the
    version synced with this one; absence fails closed upstream.
    """
    import importlib.util
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "withheld_page.py")
    loaded = sys.modules.get("withheld_page")
    if loaded is not None and os.path.abspath(
            getattr(loaded, "__file__", "") or "") == path:
        return loaded
    try:
        spec = importlib.util.spec_from_file_location(
            "withheld_page", path)
        mod = importlib.util.module_from_spec(spec)
        # Register under the plain name: a private alias splits
        # WithheldPageUnsafeError identity, so callers catching the
        # imported class miss the sibling copy's raises.
        sys.modules["withheld_page"] = mod
        spec.loader.exec_module(mod)
        return mod
    except Exception:
        return None

_withheld_page = _load_withheld_page()
if _withheld_page is None:  # sibling gate module absent: fail loud
    raise ImportError("withheld_page.py absent beside emit_withheld.py")
WithheldPageUnsafeError = _withheld_page.WithheldPageUnsafeError
build_withheld_page = _withheld_page.build_withheld_page
build_withheld_html = _withheld_page.build_withheld_html
gate_failure_items = _withheld_page.gate_failure_items


def _record_notice_best_effort(ledger_path, run_date, event_file, note,
                               chat_id="chat", source_file=None,
                               dedupe_content=None):
    """Record the WITHHELD page in the ledger as kind 'notice'.

    Best-effort by design: returns "recorded", "deduplicated" (same
    permanent business ID already recorded -- Batch E2, no append), or
    "failed: <reason>". The artifact label is derived from
    ``source_file`` (the page/event actually emitted); ``dedupe_content``
    carries the stable fields (the page/event embed timestamps, so
    hashing raw bytes would defeat dedup). A ledger failure never
    blocks the WITHHELD page or event.
    """
    try:
        notice = dl.record_notice(
            ledger_path, run_date, chat_id=chat_id,
            event=os.path.basename(event_file), note=note,
            source_file=source_file or event_file,
            dedupe_content=dedupe_content)
        return "deduplicated" if notice.get("deduplicated") else "recorded"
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


def _fingerprint_failure(run_dir, checklist):
    """Slice 7: a checklist that cannot prove it describes the
    current verdicts/slips is itself a blocking gate failure.
    Missing fingerprint was vacuous ok: a stale all-PASS checklist
    read as no gate failure for a board it never checked."""
    fp = checklist.get("board_fingerprint") or {}
    for key, default in (("verdicts", "verdicts.json"),
                         ("slips", "slips.json")):
        # Early checklists fingerprint early_verdicts.json /
        # early_slips.json; honour the recorded filename (basename
        # only, fail closed on any path) instead of assuming the
        # main-board names (16 Dec 2026 early withheld false FAIL).
        fname = (fp.get(key) or {}).get("file") or default
        if fname != os.path.basename(fname):
            return "%s fingerprint file %r is not a plain filename" \
                % (key, fname)
        want = ((fp.get(key) or {}).get("sha256"))
        path = os.path.join(run_dir, fname)
        if not want:
            return "no %s hash in board_fingerprint" % key
        if not os.path.isfile(path):
            return "%s missing, checklist fingerprint unverifiable" % fname
        with open(path, "rb") as fh:
            got = hashlib.sha256(fh.read()).hexdigest()
        if got != want:
            return ("%s hash %s does not match checklist "
                    "fingerprint %s" % (fname, got[:12], want[:12]))
    return None


def _preflight_failure_items(run_dir, run_date):
    """Gate failures from a preflight log, for a run that stopped
    before any checklist existed (18 Dec 2026 early pass: preflight
    refuse failed on drift, emit_withheld exited 1, no WITHHELD page
    could be produced). Returns (failing_items, log_basename), or
    None when no preflight log is present. A log with no FAIL check
    returns an empty list: no gate failure, nothing withheld."""
    for name in ("early_preflight_%s.log" % run_date,
                 "preflight_%s.log" % run_date,
                 "early_preflight.log", "preflight.log"):
        path = os.path.join(run_dir, name)
        if not os.path.isfile(path):
            continue
        # Stale evidence guard (18 Dec 2026): a withheld record was
        # generated from a preflight log written the previous
        # evening, naming drifts already fixed. An undated log
        # whose WAT date is not the run date is history, never
        # current gate evidence. Skip it and keep looking.
        # Exception, same day: the early pass runs at 22:00 WAT the
        # night before, so a log named for the run date and written
        # that evening is current evidence for tomorrow's run.
        # Older than the night before stays stale, dated or not.
        from datetime import date, timedelta
        from zoneinfo import ZoneInfo
        log_date = datetime.fromtimestamp(
            os.path.getmtime(path),
            ZoneInfo("Africa/Lagos")).date()
        try:
            run_day = date.fromisoformat(str(run_date))
        except ValueError:
            run_day = None
        dated_for_run = name.endswith("_%s.log" % run_date)
        fresh = log_date == run_day or (
            dated_for_run and run_day is not None
            and log_date == run_day - timedelta(days=1))
        if not fresh:
            continue
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
        failing, current = [], None
        for line in text.splitlines():
            m = re.match(r"\[(FAIL|PASS|WARN|SKIP)\]\s*"
                         r"(?:\(([a-z])\)\s*)?(.*)$", line)
            if m:
                current = None
                if m.group(1) == "FAIL":
                    current = {
                        "id": "preflight-" + (m.group(2) or
                                              str(len(failing) + 1)),
                        "title": m.group(3).strip() or "preflight check",
                        "rule": "blocking: preflight refuse stops the "
                                "run before acquisition",
                        "blocking": True, "status": "FAIL",
                        "evidence": ""}
                    failing.append(current)
                continue
            ev = re.match(r"\s+-\s+(.*)$", line)
            if ev and current is not None:
                current["evidence"] = (
                    current["evidence"] + "; " if current["evidence"]
                    else "") + ev.group(1).strip()
        if not failing and "PREFLIGHT: FAIL" in text:
            failing = [{"id": "preflight", "title": "preflight gate",
                        "rule": "blocking: preflight refuse stops the "
                                "run before acquisition",
                        "blocking": True, "status": "FAIL",
                        "evidence": "preflight log records FAIL with "
                                    "no per-check sections"}]
        return failing, name
    return None


def _completeness_failure_items(run_dir):
    """Gate failures from the completeness record, for a board that
    withheld before any checklist existed (22 Dec 2026: the unique
    slip fixture count was one of sixty five, the completeness
    check withheld the board, and no withheld page could be
    produced). Returns (failing_items, record_basename), or None
    when no completeness record is present. A record with no
    problems returns an empty list: nothing withheld."""
    name = "completeness_coverage_record.json"
    path = os.path.join(run_dir, name)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            record = json.load(f)
    except (OSError, ValueError):
        return None
    problems = record.get("problems") if isinstance(record, dict) \
        else None
    if not isinstance(problems, list):
        return None
    failing = [{
        "id": "completeness-coverage",
        "title": "Completeness and coverage check",
        "rule": "blocking: every acquired fixture has a verdict "
                "row and the slip legs cover more than the six "
                "fixture fault",
        "blocking": True, "status": "FAIL",
        "evidence": str(problem)} for problem in problems]
    return failing, name


def _design_checker_failure_items(run_dir):
    """Gate failures from the report design checker records.

    22 Dec 2026: the board withheld on the all fixtures page
    phone sideways overflow check, the completeness record was
    clean, and no checklist existed yet, so the withheld page
    program emitted no page and the failing check could not be
    named through the normal route. The checker records are
    gate evidence and must produce the page. Returns
    (failing_items, record_basename), or None when no checker
    record is present. A record with no failed check returns
    an empty list.
    """
    failing = []
    names = []
    for name in ("report_design_proof_check.json",
                 "report_design_proof_check_all_fixtures.json",
                 "report_design_delivered_check.json"):
        path = os.path.join(run_dir, name)
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                record = json.load(f)
        except (OSError, ValueError):
            continue
        checks = record.get("checks") if isinstance(record, dict) \
            else None
        if not isinstance(checks, list):
            continue
        names.append(name)
        for check in checks:
            if isinstance(check, dict) and check.get("passed") is False:
                failing.append({
                    "id": "report-design-checker",
                    "title": "Report design checker: %s"
                             % check.get("check", "unnamed check"),
                    "rule": "blocking: the report page and the all "
                            "fixtures page must pass every named "
                            "design check before booking",
                    "blocking": True, "status": "FAIL",
                    "evidence": str(check.get("detail") or "")})
    if not names:
        return None
    return failing, names[0]


# Downstream booking checks: PENDING only because no booking file
# exists yet. On an honest no-code board (clean verifier, every slip
# empty with a named reason) there is nothing to book, so these
# PENDINGs are not a gate failure and must not withhold the board
# (23 Dec 2026 early pass for 24 Dec: 0 eligible, both early slips
# empty, emit withheld on these five PENDINGs alone).
_BOOKING_PENDING_IDS = frozenset((
    "slip-merge", "book-live", "book-buffer", "book-verify",
    "postbook-quality"))

_PASS_VERDICTS = frozenset(("PASS", "PASS_WITH_SWAPS", "PASS_LABELLED"))


def _sanitise_evidence(text):
    text = re.sub(r"\b[A-Za-z]+:[A-Za-z]+:\d+\b", "[fixture]",
                  str(text or ""))
    return re.sub(r"\b(?=[A-Z0-9]*\d)[A-Z0-9]{6}\b",
                  "[code removed]", text)


def _code_items(codes, evidence, title_prefix):
    return [{"id": str(code), "title": "%s: %s" % (title_prefix, code),
             "rule": "blocking: the verifier withheld this board; "
                     "no booking or delivery from it",
             "blocking": True, "status": "FAIL",
             "evidence": _sanitise_evidence(evidence)}
            for code in codes]


def _record_time(record, path):
    stamp = (record or {}).get("timestamp") or \
        (record or {}).get("timestamp_utc") or \
        (record or {}).get("generated_at_utc")
    if stamp:
        try:
            parsed = datetime.fromisoformat(
                str(stamp).replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.timestamp()
        except ValueError:
            pass
    return os.path.getmtime(path)


def _verifier_state(run_dir, run_date):
    """Newest verifier/self-check record for this run date.

    The verifier can withhold before any checklist exists (23 Dec
    2026 early pass: HARD_INTEGRITY_SYSTEMIC at 22:19 WAT, emit
    errored on the missing checklist and no page could be sent),
    and a later clean self-check supersedes an earlier withheld
    record in the same folder (the unprefixed verifier_result file
    the verifier's own emit writes, beside the early_ pair). The
    newest record by its own timestamp decides; records for another
    date are stale evidence and ignored. Returns None when no
    record exists, else a dict with state withheld/clean/
    unreadable, failing items, and the record basename."""
    names = ("early_engine_selfcheck_result_%s.json" % run_date,
             "engine_selfcheck_result_%s.json" % run_date,
             "early_verifier_result_%s.json" % run_date,
             "verifier_result_%s.json" % run_date)
    best = None
    for rank, name in enumerate(names):
        path = os.path.join(run_dir, name)
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                record = json.load(f)
            if not isinstance(record, dict):
                raise ValueError("record is not an object")
        except (OSError, ValueError):
            candidate = (os.path.getmtime(path), -rank,
                         {"state": "unreadable", "name": name,
                          "items": _code_items(
                              ["verifier-record-unreadable"],
                              "%s is present but unreadable; the "
                              "board cannot be certified" % name,
                              "Verifier record")})
        else:
            if record.get("date") not in (None, run_date):
                continue
            candidate = (_record_time(record, path), -rank,
                         {"record": record, "name": name})
        if best is None or candidate[:2] > best[:2]:
            best = candidate
    if best is None:
        return None
    state = best[2]
    if state.get("state") == "unreadable":
        return state
    record, name = state["record"], state["name"]
    hard = record.get("hard_failures") or \
        record.get("failing_checks") or []
    if isinstance(hard, str):
        hard = [hard]
    hard = [str(code) for code in hard if str(code).strip()]
    verdict = str(record.get("verdict") or "").upper()
    if hard or verdict == "WITHHELD" or record.get("would_block"):
        return {"state": "withheld", "name": name,
                "items": _code_items(
                    hard or [verdict or "VERIFIER_WITHHELD"],
                    record.get("reason") or
                    "verifier verdict %s in %s" % (verdict, name),
                    "Verifier gate")}
    if verdict in _PASS_VERDICTS:
        return {"state": "clean", "name": name, "items": []}
    return {"state": "withheld", "name": name,
            "items": _code_items(
                ["verifier-verdict-unknown"],
                "verifier verdict %r in %s is not a pass; failing "
                "closed" % (verdict, name), "Verifier gate")}


def _withheld_event_state(run_dir, run_date):
    """Failing items from an existing withheld event, for a run
    whose verifier wrote the event but no checklist or verifier
    record survived beside it. A fixed event is not evidence."""
    name = "withheld_%s.json" % run_date
    path = os.path.join(run_dir, name)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            event = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(event, dict) or event.get("fixed") or \
            event.get("status") == "fixed":
        return None
    raw = event.get("failing_checks") or []
    items = []
    for entry in raw:
        if isinstance(entry, dict) and entry.get("id"):
            items.append(entry)
        elif str(entry).strip():
            items.extend(_code_items([str(entry)],
                                     "recorded in %s" % name,
                                     "Verifier gate"))
    if not items:
        return None
    verdict_file = os.path.basename(
        str(event.get("verdict_file") or name))
    return {"state": "withheld", "name": verdict_file, "items": items}


def _no_code_slips(run_dir):
    """(True, summary) when the newest slips file proves an honest
    no-code board: at least one slip, every slip empty, every empty
    slip carrying its named reason. (False, None) when a slip has
    legs; (None, None) when emptiness cannot be proven. Never
    inferred from a missing file."""
    candidates = [os.path.join(run_dir, name)
                  for name in ("early_slips.json", "slips.json")]
    candidates = [path for path in candidates if os.path.isfile(path)]
    if not candidates:
        return None, None
    path = max(candidates, key=os.path.getmtime)
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return None, None
    slips = doc.get("slips") if isinstance(doc, dict) else doc
    if not isinstance(slips, list) or not slips:
        return None, None
    summary = []
    for slip in slips:
        if not isinstance(slip, dict):
            return None, None
        legs = slip.get("legs")
        if legs:
            return False, None
        if not isinstance(legs, list) or \
                not str(slip.get("empty_reason") or "").strip():
            return None, None
        summary.append("%s: %s" % (slip.get("name") or "slip",
                                   slip["empty_reason"]))
    return True, "; ".join(summary)


def _only_booking_pending(failing):
    return bool(failing) and all(
        it.get("id") in _BOOKING_PENDING_IDS and
        it.get("status") == "PENDING" for it in failing)


def _print_no_code(run_date, verifier_name, summary):
    print("NO-CODE: %s board: the verifier passed (%s) and every "
          "slip is honestly empty, so there is no code to book and "
          "nothing is withheld. %s"
          % (run_date, verifier_name, summary))


def cmd_emit(run_dir, run_date, artifact, fix_note, ledger_path=None,
             chat_id="chat"):
    verdict_file = "checklist.json"
    checklist_summary = None
    try:
        checklist = _load_checklist(run_dir)
    except FileNotFoundError:
        # No checklist yet: the verifier/withheld record is the
        # gate evidence. A withheld record emits the page naming
        # the hard failure; a clean record with honestly empty
        # slips is a no-code outcome, never an error and never a
        # withheld page; a clean record whose slips carry legs (or
        # cannot be proven empty) fails closed, because a bookable
        # board without a checklist cannot be certified here.
        verifier = _verifier_state(run_dir, run_date)
        if verifier is not None and verifier["state"] != "clean":
            failing = verifier["items"]
            verdict_file = verifier["name"]
            preflight = None
        elif verifier is not None:
            other = [source for source in (
                _completeness_failure_items(run_dir),
                _design_checker_failure_items(run_dir))
                if source is not None and source[0]]
            if other:
                failing = []
                verdict_file = other[0][1]
                for items, name in other:
                    failing.extend(items)
                preflight = None
            else:
                no_code, summary = _no_code_slips(run_dir)
                if no_code:
                    _print_no_code(run_date, verifier["name"], summary)
                    return 2
                print("ERROR: no checklist.json in %s and the clean "
                      "verifier record %s does not prove an empty "
                      "no-code board; cannot certify what shipped"
                      % (run_dir, verifier["name"]), file=sys.stderr)
                return 1
        elif (event_state := _withheld_event_state(
                run_dir, run_date)) is not None:
            failing = event_state["items"]
            verdict_file = event_state["name"]
            preflight = None
        else:
            preflight = _preflight_failure_items(run_dir, run_date)
        if verdict_file != "checklist.json":
            pass
        elif preflight is not None and preflight[0]:
            failing, verdict_file = preflight
        else:
            # A clean completeness record must not hide a design
            # checker failure, and a clean design record must not
            # hide a completeness failure. Both are gate evidence
            # before any checklist exists.
            sources = [source for source in (
                _completeness_failure_items(run_dir),
                _design_checker_failure_items(run_dir))
                if source is not None]
            if not sources and preflight is None:
                print("ERROR: no checklist.json in %s; cannot tell "
                      "what failed" % run_dir, file=sys.stderr)
                return 1
            failing = []
            verdict_file = "completeness_coverage_record.json"
            for items, name in sources:
                if items and not failing:
                    verdict_file = name
                failing.extend(items)
            if not failing and preflight is not None:
                failing, verdict_file = preflight
    except ValueError as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return 1
    else:
        checklist_summary = checklist.get("summary")
        failing = gate_failure_items(checklist.get("items", []),
                                     checklist=checklist)
        fp_problem = _fingerprint_failure(run_dir, checklist)
        if fp_problem:
            failing = [{"id": "checklist-fingerprint",
                        "title": "Checklist fingerprint matches this board",
                        "rule": "blocking: a stale or unfingerprinted "
                                "checklist withholds, never passes",
                        "blocking": True, "status": "FAIL",
                        "evidence": fp_problem}] + failing
    if verdict_file == "checklist.json":
        design = _design_checker_failure_items(run_dir)
        if design is not None:
            failing = failing + design[0]
        # Checklist present: reconcile it with the newest verifier
        # record. Booking PENDINGs alone on a clean-verifier,
        # honestly-empty board are the no-code outcome, not a
        # withheld board. A withheld verifier record is the root
        # cause and replaces those downstream PENDINGs (or a clean
        # checklist that contradicts it); any real FAIL or other
        # PENDING keeps the checklist outcome, fail closed.
        verifier = _verifier_state(run_dir, run_date)
        if verifier is not None and verifier["state"] == "clean" \
                and _only_booking_pending(failing):
            no_code, summary = _no_code_slips(run_dir)
            if no_code:
                _print_no_code(run_date, verifier["name"], summary)
                return 2
        if verifier is not None and verifier["state"] != "clean" \
                and (not failing or _only_booking_pending(failing)):
            failing = verifier["items"]
            verdict_file = verifier["name"]
    if not failing:
        print("no gate failure in %s; nothing withheld" % run_dir)
        return 2
    event_file = _event_path(run_dir, run_date)
    attempts = []
    previously_fixed = False
    old_failing_ids = None
    if os.path.exists(event_file):
        try:
            old = _load_event(event_file)
            attempts = old.get("fix_attempts", []) or []
            previously_fixed = old.get("status") == "fixed" or \
                bool(old.get("fixed"))
            old_failing_ids = sorted(
                str(it.get("id")) if isinstance(it, dict) else str(it)
                for it in old.get("failing_checks") or [])
        except (ValueError, OSError):
            attempts = []
    # Duplicate guard, fail closed: the same failing set with the
    # page already rendered is already emitted. Re-emitting must
    # not invite a second send or a second ledger notice, even
    # when the ledger write itself failed last time. A changed
    # failing set, a fixed event, or a missing page re-emits.
    if not previously_fixed and old_failing_ids is not None and \
            old_failing_ids == sorted(str(it.get("id"))
                                      for it in failing) and \
            os.path.isfile(os.path.join(run_dir, "withheld.html")):
        print("ALREADY EMITTED: %s board: this exact WITHHELD "
              "failure already has its event and page; do not send "
              "the page again. Event: %s"
              % (run_date, os.path.basename(event_file)),
              file=sys.stderr)
        return 4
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
        # after the C1 merge this becomes engine_selfcheck_result_<date>.json.
        "verdict_file": verdict_file,
        "artifact": artifact,
        "failing_checks": [
            {"id": it.get("id"), "title": it.get("title"),
             "rule": it.get("rule"), "blocking": bool(it.get("blocking")),
             "status": it.get("status"), "evidence": it.get("evidence")}
            for it in failing],
        "checklist_summary": checklist_summary,
        "fix_attempts": attempts,
        "fixed": False,
        "fixed_at_utc": None,
        "superseded_by": None,
        "ledger_notice": None,
    }
    _atomic_write_json(event_file, event)
    try:
        # Render from the failing list gathered above, so design
        # checker failures are named on the page even when a clean
        # checklist also exists. Re-reading the checklist alone
        # would drop those checks from the page.
        page_path = os.path.join(run_dir, "withheld.html")
        # Render before opening the file: an unsafe page must
        # leave no withheld.html behind for a later send to pick up.
        page_html = build_withheld_html(
            run_date=run_date,
            run_dir_name=os.path.basename(
                os.path.abspath(run_dir)),
            artifact=artifact, failing=failing,
            summary=checklist_summary,
            checklist_path=verdict_file, fix_note=fix_note)
        with open(page_path, "w", encoding="utf-8") as f:
            f.write(page_html)
        n_named = len(failing)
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
            % ", ".join(exc.tokens), chat_id=chat_id,
            source_file=event_file,
            dedupe_content={"event_type": "WITHHELD_PAGE_UNSAFE",
                            "artifact": artifact,
                            "tokens": sorted(exc.tokens),
                            "failing": [it.get("id") for it in failing]})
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
        "wired)", chat_id=chat_id, source_file=page_path,
        dedupe_content={"event_type": "WITHHELD", "artifact": artifact,
                        "failing": [it.get("id") for it in failing]})
    _atomic_write_json(event_file, event)
    if event["ledger_notice"] == "deduplicated":
        print("ALREADY EMITTED: %s board: this exact WITHHELD "
              "failure is already recorded in the delivery ledger; "
              "do not send the page again. Event: %s"
              % (run_date, os.path.basename(event_file)),
              file=sys.stderr)
        return 4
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
    # 20 Dec 2026 P0: resolve is proof-gated, never free text alone.
    # The corrected board must have a passing, fingerprinted
    # checklist before the event may clear.
    try:
        checklist = _load_checklist(run_dir)
    except (ValueError, OSError) as exc:
        print("ERROR: resolve refused, checklist unreadable: %s" % exc,
              file=sys.stderr)
        return 1
    if checklist is None:
        print("ERROR: resolve refused, no checklist.json proof in %s"
              % run_dir, file=sys.stderr)
        return 1
    failing = gate_failure_items(checklist.get("items", []),
                                 checklist=checklist)
    fp_problem = _fingerprint_failure(run_dir, checklist)
    if failing or fp_problem:
        print("ERROR: resolve refused, gate still failing: %s%s"
              % (", ".join(str(i.get("id")) for i in failing),
                 ("; " + fp_problem) if fp_problem else ""),
              file=sys.stderr)
        return 1
    if not str(superseded_by or "").strip():
        print("ERROR: resolve refused, superseded-by proof is empty",
              file=sys.stderr)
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
