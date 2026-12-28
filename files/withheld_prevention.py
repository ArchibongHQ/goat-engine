#!/usr/bin/env python3
"""Permanent WITHHELD-board prevention audit and fix-dispatch proof.

The board gate already fails closed. The repeat failure on 20 Dec 2026
was different: root causes, downstream booking PENDINGs and stale
artifacts were mixed in one list, the WITHHELD page said a fix was
underway, and no record proved which owner had actually been
dispatched for the current cause set. Recovery lanes then raced.

This module is the sequencer between "gate failed" and "fix owner is
working":

1. classify checklist failures into root causes, separating downstream
   booking and delivery PENDINGs that only exist because nothing was
   booked;
2. name the prevention guard, recovery order and proof for each cause;
3. require a dispatch record matching the current cause fingerprint
   before anyone may claim a fix is underway;
4. fail closed when the WITHHELD event, page, ledger notice or fresh
   dispatch proof is missing.

It never books, mints a code, sends a message or weakens a gate.
"""

import argparse
import hashlib
import json
import os
import re
import stat
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

WAT = ZoneInfo("Africa/Lagos")

# PENDINGs that are consequences of a withheld board, not causes.
DOWNSTREAM_PENDING = {
    "book-buffer", "book-live", "book-verify", "slip-merge",
    "rep-deliver", "wa-deliver",
}

# Ordered: first match wins for a checklist item. Evidence patterns
# split one checklist id (slip-validate) into its real root causes.
CAUSE_RULES = [
    {
        "category": "live_repo_drift",
        "ids": {"preflight-b", "preflight-h", "preflight-k"},
        "pattern": r"live<->repo drift|immutable-release.*drift|checkout is stale",
        "owner_lane": "release-sync",
        "prevention": "No merge lands during a live run without live sync "
                      "and a new release record in the same sequencer; "
                      "preflight re-runs immediately before booking.",
        "recovery": ["sync live from merged main preserving dirty work",
                     "record the immutable release",
                     "re-run preflight until every check passes"],
        "proof": "preflight PASS with manifest files identical and the "
                 "recorded release digest matching live and repo",
    },
    {
        "category": "oom_killed_stage",
        "ids": set(),
        "pattern": r"rc=137|Killed.*python3|MemoryError|events_story_too_large",
        "owner_lane": "memory-slim",
        "prevention": "Story and merge read the slim projection, never a "
                      "second whole copy of events.json; the 400MB "
                      "preflight stops the run by name before the OOM.",
        "recovery": ["rebuild the slim projection and pass preflight",
                     "resume the killed stage from its checkpoint",
                     "never reuse a partial stage output"],
        "proof": "stage exits 0 with peak memory recorded and no rc 137",
    },
    {
        "category": "suite_red",
        "ids": {"suite", "regression-suite"},
        "pattern": r"FAILED \(failures=\d+|suite.*\bFAIL\b",
        "owner_lane": "suite-fix",
        "prevention": "Full suite green on settled main before the board "
                      "run; cron prose pins assert behaviour, not wording "
                      "that is not the contract.",
        "recovery": ["fix every failure at cause, no test weakening",
                     "re-run the full suite both modes on settled main"],
        "proof": "suite summary OK with failures and errors both zero",
    },
    {
        "category": "stale_snapshot_r32",
        "ids": set(),
        "pattern": r"\bR32\b|snapshot.*(stale|mismatch|aged)|need.*refresh",
        "owner_lane": "odds-refresh",
        "prevention": "Refresh is checkpointed and resumable, stamps one "
                      "snapshot id, and runs inside the 60-minute window "
                      "immediately before slips and validation.",
        "recovery": ["fresh snapshot for remaining fixtures only",
                     "rebuild slips from the fresh snapshot",
                     "re-run validator R32 to zero"],
        "proof": "validator R32 count zero on one snapshot id inside "
                 "the freshness window",
    },
    {
        "category": "double_chance_devig_r33",
        "ids": set(),
        "pattern": r"\bR33\b|Double Chance.*devig|devig_method_live=None",
        "owner_lane": "pricing",
        "prevention": "Double Chance is priced margin-removed from the "
                      "actual DC odds triple at merge and at refresh; "
                      "an unpriced edge claim is suppressed, never shipped.",
        "recovery": ["reprice DC legs from the actual DC triple",
                     "rebuild slips and re-run validator R33 to zero"],
        "proof": "validator R33 count zero on the live board",
    },
    {
        "category": "missing_market_inventory",
        "ids": {"acq-count"},
        "pattern": r"without a market inventory|no market inventory",
        "owner_lane": "acquire",
        "prevention": "Acquire fails by name on any event with odds but "
                      "no market inventory, instead of the checklist "
                      "finding it hours later.",
        "recovery": ["re-acquire the named event inventory",
                     "reconcile sweep, events and inventory counts"],
        "proof": "acq-count PASS with zero events missing inventory",
    },
    {
        "category": "stale_no_bet_reason",
        "ids": {"an-rule21"},
        "pattern": r"no-bet reason is 'buffer'|buffer.*more than an hour",
        "owner_lane": "merge-reclassify",
        "prevention": "No-bet reasons are reclassified against the clock "
                      "at merge and checklist time; a buffer reason "
                      "whose kickoff has passed becomes kicked_off.",
        "recovery": ["reclassify stale buffer reasons by kickoff time",
                     "rebuild verdicts, slips and checklist"],
        "proof": "an-rule21 PASS with no stale buffer reason",
    },
    {
        "category": "stale_census",
        "ids": {"an-scored-share"},
        "pattern": r"census.*stale|census covers \d+ fixtures",
        "owner_lane": "census-regen",
        "prevention": "The scored-share census is generated from the same "
                      "board fingerprint it describes; a census whose "
                      "fixture count differs is regenerated, never quoted.",
        "recovery": ["regenerate the census for this board",
                     "re-run the checklist"],
        "proof": "an-scored-share PASS with census fixtures equal to "
                 "board fixtures",
    },
    {
        "category": "all_fixtures_missing",
        "ids": {"rep-fixtures"},
        "pattern": r"all_fixtures.*missing|fixtures file WITHHELD",
        "owner_lane": "fixtures-file",
        "prevention": "The fixtures verifier draws spot-check ids from "
                      "the board itself, never a hardcoded id that may "
                      "not be on today's board.",
        "recovery": ["rebuild the all-fixtures file for this board",
                     "verify it against board fixture ids"],
        "proof": "rep-fixtures PASS and the file exists in the run folder",
    },
    {
        "category": "validator_other",
        "ids": {"slip-validate", "validator-exit"},
        "pattern": r"validate_board.*exit 1|RESULT: FAIL",
        "owner_lane": "validator-fix",
        "prevention": "Validator rules run at merge time on the same "
                      "verdicts, so a red board is caught before slips, "
                      "booking and delivery are attempted.",
        "recovery": ["fix each validator rule at cause",
                     "re-run validator to exit 0, never weaken a rule"],
        "proof": "validate_board exit 0 on the final verdicts and slips",
    },
]

LOG_EVIDENCE = [
    ("preflight", r"PREFLIGHT: FAIL"),
    ("suite", r"FAILED \(failures=\d+, errors=\d+"),
    ("driver", r"rc=137|Killed\s+python3"),
    ("validator", r"FAIL (R32|R33)\b"),
]


def _now():
    return datetime.now(timezone.utc)


def _today_wat():
    return datetime.now(WAT).strftime("%Y-%m-%d")


def _load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _atomic_write_json(path, obj):
    """Write JSON through an exclusive temp inode, then replace.

    A crash mid-write never leaves a half-written record behind, and
    a fixed temp name could be planted as a hardlink or symlink and
    written through, so the temp file is created exclusively in the
    target folder, flushed and fsynced, given the existing file mode
    with special bits masked (0o644 for a new file or a symlink
    target), then moved over the target with os.replace. The byte
    format is unchanged. A failure removes only this temp and keeps
    the old target, under the existing contract: errors propagate
    to the caller, nothing is swallowed.
    """
    folder = os.path.dirname(os.path.abspath(path))
    try:
        mode = stat.S_IMODE(os.lstat(path).st_mode) & 0o777
        if os.path.islink(path):
            mode = 0o644
    except OSError:
        mode = 0o644
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(
            dir=folder, prefix=".withheld-prevention-", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, indent=1, sort_keys=True)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        if tmp is not None:
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise


def _classify(item):
    text = "%s %s" % (item.get("id", ""), item.get("evidence", ""))
    for rule in CAUSE_RULES:
        if item.get("id") in rule["ids"] or re.search(
                rule["pattern"], text, re.I):
            return rule
    return {
        "category": "unknown_blocking_failure",
        "owner_lane": "board-owner",
        "prevention": "Name the cause in CAUSE_RULES with its guard "
                      "before the next run; unknown is never cosmetic.",
        "recovery": ["fix at cause from the named evidence",
                     "re-run the failing check to PASS"],
        "proof": "the named check passes on the final board",
    }


def _log_causes(run_dir):
    """Cause categories proven by today's stage logs, bounded reads."""
    found = {}
    if not os.path.isdir(run_dir):
        return found
    for name in sorted(os.listdir(run_dir)):
        if not name.endswith(".log"):
            continue
        kind = next((k for k, _ in LOG_EVIDENCE
                     if name.startswith(k)), None)
        if kind is None:
            continue
        path = os.path.join(run_dir, name)
        try:
            if os.path.getsize(path) > 2_000_000:
                continue
            with open(path, encoding="utf-8", errors="ignore") as fh:
                text = fh.read()
        except OSError:
            continue
        for item_id, evidence in _log_items(kind, text):
            rule = _classify({"id": item_id, "evidence": evidence})
            found.setdefault(rule["category"], {
                "rule": rule, "check_ids": set(), "evidence": []})
            found[rule["category"]]["check_ids"].add(item_id)
            if len(found[rule["category"]]["evidence"]) < 2:
                found[rule["category"]]["evidence"].append(
                    "%s: %s" % (name, evidence[:200]))
    return found


def _log_items(kind, text):
    if kind == "preflight" and "PREFLIGHT: FAIL" in text:
        yield "preflight-b", "live<->repo drift PREFLIGHT: FAIL"
    if kind == "suite":
        m = re.search(r"FAILED \(failures=\d+, errors=\d+[^)]*\)", text)
        if m:
            yield "suite", m.group(0)
    if kind == "driver" and re.search(r"rc=137|Killed\s+python3", text):
        yield "driver-oom", "rc=137 Killed python3 stage"
    if kind == "validator":
        for rule_id in ("R32", "R33"):
            count = len(re.findall(r"FAIL %s\b" % rule_id, text))
            if count:
                yield "slip-validate", "FAIL %s x%d" % (rule_id, count)


def audit_run(run_dir, run_date):
    """Classify root causes vs downstream PENDINGs for one run folder."""
    checklist_path = os.path.join(run_dir, "checklist.json")
    checklist = {}
    if os.path.isfile(checklist_path):
        checklist = _load_json(checklist_path)
    causes = {}
    downstream = []
    for item in checklist.get("items", []):
        status = item.get("status")
        if status == "PENDING" and item.get("id") in DOWNSTREAM_PENDING:
            downstream.append(item.get("id"))
            continue
        if status != "FAIL":
            continue
        # slip-validate evidence is only "exit 1"; the validator log
        # split below carries R32/R33. Keep the generic cause only
        # when no log split explains it.
        rule = _classify(item)
        slot = causes.setdefault(rule["category"], {
            "rule": rule, "check_ids": set(), "evidence": []})
        slot["check_ids"].add(item.get("id"))
        evidence = str(item.get("evidence", ""))[:240]
        if evidence and len(slot["evidence"]) < 2:
            slot["evidence"].append(evidence)
    for category, slot in _log_causes(run_dir).items():
        if category in causes:
            causes[category]["check_ids"] |= slot["check_ids"]
            for ev in slot["evidence"]:
                if len(causes[category]["evidence"]) < 3:
                    causes[category]["evidence"].append(ev)
        else:
            causes[category] = slot
    if ("validator_other" in causes and
            {"stale_snapshot_r32", "double_chance_devig_r33"} & set(causes)):
        # The generic validator cause is explained by the split causes.
        del causes["validator_other"]
    root = []
    for category in sorted(causes):
        slot = causes[category]
        rule = slot["rule"]
        root.append({
            "category": category,
            "check_ids": sorted(c for c in slot["check_ids"] if c),
            "evidence": slot["evidence"],
            "owner_lane": rule["owner_lane"],
            "prevention": rule["prevention"],
            "recovery": rule["recovery"],
            "proof": rule["proof"],
        })
    fingerprint_src = json.dumps(
        [{"category": c["category"], "check_ids": c["check_ids"]}
         for c in root], sort_keys=True)
    return {
        "run_date": run_date,
        "generated_at_utc": _now().isoformat(),
        "root_causes": root,
        "downstream_pending": sorted(set(downstream)),
        "cause_fingerprint": hashlib.sha256(
            fingerprint_src.encode("utf-8")).hexdigest(),
        "blocked": bool(root),
    }


def dispatch_path(run_dir, run_date):
    return os.path.join(run_dir, "withheld_dispatch_%s.json" % run_date)


def record_dispatch(run_dir, run_date, owner, dispatch_id, audit=None):
    """Record that a named owner was dispatched for this cause set.

    Dedupe: the same fingerprint and dispatch id is one record.
    A changed cause set supersedes the old record into history, so a
    stale dispatch can never cover new root causes.
    """
    if not owner or not dispatch_id:
        raise ValueError("owner and dispatch_id are required; a fix "
                         "claim without both is not dispatch proof")
    audit = audit or audit_run(run_dir, run_date)
    path = dispatch_path(run_dir, run_date)
    old = _load_json(path) if os.path.isfile(path) else None
    if (old and old.get("cause_fingerprint") ==
            audit["cause_fingerprint"] and
            old.get("dispatch_id") == dispatch_id):
        return old, True
    history = list((old or {}).get("history", []))
    if old:
        history.append({k: old.get(k) for k in (
            "owner", "dispatch_id", "cause_fingerprint",
            "dispatched_at_utc")})
    record = {
        "run_date": run_date,
        "owner": owner,
        "dispatch_id": dispatch_id,
        "cause_fingerprint": audit["cause_fingerprint"],
        "categories": [c["category"] for c in audit["root_causes"]],
        "dispatched_at_utc": _now().isoformat(),
        "history": history,
    }
    _atomic_write_json(path, record)
    return record, False


def verify(run_dir, run_date, audit=None, max_age_hours=4):
    """Fail closed unless WITHHELD delivery and dispatch are proven."""
    audit = audit or audit_run(run_dir, run_date)
    problems = []
    if not audit["blocked"]:
        return problems, audit
    event_path = os.path.join(run_dir, "withheld_%s.json" % run_date)
    if not os.path.isfile(event_path):
        problems.append("withheld event missing: %s" % event_path)
    else:
        event = _load_json(event_path)
        if event.get("status") != "withheld":
            problems.append("withheld event status is %r, not withheld"
                            % event.get("status"))
        notice = event.get("ledger_notice")
        if notice not in ("recorded", "deduplicated"):
            problems.append("WITHHELD ledger notice not proven: %r"
                            % notice)
    if not os.path.isfile(os.path.join(run_dir, "withheld.html")):
        problems.append("withheld.html page missing")
    path = dispatch_path(run_dir, run_date)
    if not os.path.isfile(path):
        problems.append("no fix dispatch record for cause fingerprint "
                        "%s" % audit["cause_fingerprint"][:12])
    else:
        record = _load_json(path)
        if record.get("cause_fingerprint") != audit["cause_fingerprint"]:
            problems.append("dispatch record covers a stale cause set; "
                            "re-dispatch for the current root causes")
        if not record.get("owner") or not record.get("dispatch_id"):
            problems.append("dispatch record lacks owner or dispatch id")
        try:
            dispatched = datetime.fromisoformat(
                record["dispatched_at_utc"])
            if _now() - dispatched > timedelta(hours=max_age_hours):
                problems.append("dispatch record is stale over %sh; "
                                "owner must re-confirm or re-dispatch"
                                % max_age_hours)
        except (KeyError, ValueError):
            problems.append("dispatch record has no valid timestamp")
    return problems, audit


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="WITHHELD prevention audit and dispatch proof")
    ap.add_argument("run_dir")
    ap.add_argument("--date", default=None)
    ap.add_argument("--record-dispatch", action="store_true")
    ap.add_argument("--owner", default=None)
    ap.add_argument("--dispatch-id", default=None)
    ap.add_argument("--max-age-hours", type=float, default=4)
    args = ap.parse_args(argv)
    run_date = args.date or _today_wat()
    try:
        audit = audit_run(args.run_dir, run_date)
        _atomic_write_json(os.path.join(
            args.run_dir, "withheld_prevention_%s.json" % run_date),
            audit)
        if args.record_dispatch:
            record, deduped = record_dispatch(
                args.run_dir, run_date, args.owner, args.dispatch_id,
                audit=audit)
            print("dispatch %s owner=%s id=%s categories=%s" % (
                "deduplicated" if deduped else "recorded",
                record["owner"], record["dispatch_id"],
                ",".join(record["categories"]) or "none"))
        problems, _ = verify(args.run_dir, run_date, audit=audit,
                             max_age_hours=args.max_age_hours)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print("withheld_prevention ERROR: %s" % exc, file=sys.stderr)
        return 1
    for cause in audit["root_causes"]:
        print("ROOT %s checks=%s owner=%s proof=%s" % (
            cause["category"], ",".join(cause["check_ids"]),
            cause["owner_lane"], cause["proof"]))
    if audit["downstream_pending"]:
        print("DOWNSTREAM pending (not causes): %s"
              % ",".join(audit["downstream_pending"]))
    if problems:
        for problem in problems:
            print("FAIL-CLOSED: %s" % problem)
        return 3
    print("withheld prevention OK: %d root cause(s), dispatch proven"
          % len(audit["root_causes"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
