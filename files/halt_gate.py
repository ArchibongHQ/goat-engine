#!/usr/bin/env python3
"""Fail-closed shipping halt gate (Peter halt, 25 December 2026).

The halt is a record the code reads, not a sentence in a cron body.
Generation, booking and delivery entry points call require_allowed()
before they generate a shippable board, mint a code or send anything.
Missing, corrupt, stale or incomplete records refuse. A lift counts
only when the record carries Peter's recorded decision with exact
words, date and scope, all eight issues closed with proof, every
directive matrix row proven or covered by a recorded Peter ruling,
the lane fifteen cron audit groups decision, and halt flag proof.

Boundary actions that never ship a board stay named and allowed by
this checker only: preparation cache warming, withheld watcher
reporting, fix work and scoring. Allowed here never re-enables a
scheduled job. The five shipping-adjacent jobs disabled on
25 December 2026 stay disabled until Peter lifts the halt after
all-eight closeout and the lane fifteen cron audit groups decision.

Usage:
    python3 halt_gate.py --action booking [--record halt_record.json]
    exit 0 allowed, exit 2 refused, exit 3 record unreadable.
"""
import argparse
import json
import os
import sys
from datetime import datetime, timezone

SCHEMA = "goat-shipping-halt-v1"
RECORD_NAME = "halt_record.json"

PETER_HALT_WORDS = (
    "No board should be sent or generated without all these issues "
    "being fixed and reflected on that board. Don't book or send "
    "anything with these being present. This are very important "
    "parts of GOAT, especially Arbiter."
)
PETER_ASSIGN_WORDS = (
    "A sign an agent to each of these 8 issues, they don't stop "
    "until all issue has been fixed, solutions implemented and "
    "issue closed out."
)

EIGHT_ISSUES = (
    "three_odds_enhanced",
    "arbiter_reconciliation",
    "judge_transport",
    "suite_booking_delivery",
    "expected_goals_consumption",
    "push_live_sync",
    "scoring_settlement_2026_12_24",
    "launch_proof",
)
MATRIX_ROWS = tuple("D%02d" % n for n in range(1, 21))

SHIPPING_ACTIONS = frozenset({
    "generation", "early_generation", "booking", "early_booking",
    "delivery", "telegram_delivery", "whatsapp_delivery",
    "main_chat_delivery", "feeling_lucky", "withheld_notice",
    "report_publication",
})
BOUNDARY_ACTIONS = frozenset({
    "prep_cache_warming", "withheld_watcher_report", "fix_work",
    "scoring", "settlement", "closing_capture", "health_check",
})

# Every generation, booking and delivery entry point found in files/
# on 25 December 2026. Merge wiring calls require_allowed() at the
# top of each shipping entry point before any board, code or send.
ENTRY_POINTS = {
    "generation": (
        "regenerate_board.py", "merge_main.py", "merge_early.py",
        "merge_early_pass.py", "arbiter_producer.py",
        "build_report.py",
    ),
    "booking": (
        "book_slips_api.py", "book_main_slips.py",
        "book_early_slips.py", "book_feeling_lucky.py",
        "book_signals.py", "arbiter_booking.py", "rebook_commit.py",
        "booking_journal.py",
    ),
    "delivery": (
        "send_telegram.py", "send_document_telegram.py",
        "send_late_added_telegram.py", "send_feeling_lucky.py",
        "build_telegram_codes_message.py", "create_whatsapp_jobs.py",
        "emit_withheld.py", "delivery_ledger.py",
        "delivery_guard.py", "delivery_receipts.py",
    ),
}


class HaltRefusal(Exception):
    def __init__(self, reasons, unreadable=False):
        super().__init__("; ".join(reasons))
        self.reasons = list(reasons)
        self.unreadable = unreadable


def _parse_time(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed


def default_record_path():
    env = os.environ.get("GOAT_HALT_RECORD")
    if env:
        return env
    return os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        RECORD_NAME)


def load_record(path=None):
    path = path or default_record_path()
    try:
        with open(path, "r", encoding="utf-8") as handle:
            record = json.load(handle)
    except FileNotFoundError:
        raise HaltRefusal(
            ["halt record missing at %s, shipping refused" % path],
            unreadable=True)
    except (OSError, ValueError) as exc:
        raise HaltRefusal(
            ["halt record unreadable at %s: %s, shipping refused"
             % (path, exc)], unreadable=True)
    if not isinstance(record, dict):
        raise HaltRefusal(["halt record is not an object, shipping "
                           "refused"], unreadable=True)
    return record


def _record_problems(record, now):
    problems = []
    if record.get("schema") != SCHEMA:
        problems.append("halt record schema is not %s" % SCHEMA)
    if record.get("peter_halt_words") != PETER_HALT_WORDS:
        problems.append("halt record does not carry Peter exact halt "
                        "words of 14:29 Nigerian time 25 December 2026")
    if record.get("peter_assign_words") != PETER_ASSIGN_WORDS:
        problems.append("halt record does not carry Peter exact "
                        "assignment words of 14:30 Nigerian time "
                        "25 December 2026")
    issued = _parse_time(record.get("issued_at_wat"))
    review_by = _parse_time(record.get("review_by_wat"))
    if issued is None:
        problems.append("halt record issued time missing or unreadable")
    if review_by is None:
        problems.append("halt record review time missing or unreadable")
    elif now > review_by:
        problems.append(
            "halt record stale past review time %s, coordinator must "
            "renew the record from evidence before any lift counts"
            % record.get("review_by_wat"))
    issues = record.get("eight_issues")
    if not isinstance(issues, dict):
        problems.append("halt record eight issue states missing")
    else:
        for name in EIGHT_ISSUES:
            if name not in issues:
                problems.append("halt record missing issue state %s"
                                % name)
    rows = record.get("matrix_rows")
    if not isinstance(rows, dict):
        problems.append("halt record directive matrix rows missing")
    else:
        for name in MATRIX_ROWS:
            if name not in rows:
                problems.append("halt record missing matrix row %s"
                                % name)
    return problems


def _lift_problems(record, action):
    problems = []
    issues = record.get("eight_issues") or {}
    for name in EIGHT_ISSUES:
        state = issues.get(name) or {}
        if state.get("status") != "closed_proven":
            problems.append("issue %s is %s, not closed with proof"
                            % (name, state.get("status", "missing")))
        elif not state.get("proof"):
            problems.append("issue %s closed without named proof"
                            % name)
    rows = record.get("matrix_rows") or {}
    for name in MATRIX_ROWS:
        row = rows.get(name) or {}
        if row.get("status") == "proven":
            continue
        ruling = row.get("peter_ruling") or {}
        if (ruling.get("decided_by") == "Peter Archibong"
                and ruling.get("exact_words")
                and _parse_time(ruling.get("decided_at_wat"))
                and ruling.get("scope")
                and (ruling.get("expiry_wat")
                     or ruling.get("review_point"))):
            continue
        problems.append(
            "matrix row %s is %s with no recorded Peter ruling"
            % (name, row.get("status", "missing")))
    audit = record.get("cron_audit_decision") or {}
    if not (audit.get("recorded") and audit.get("decision")
            and _parse_time(audit.get("decided_at_wat"))):
        problems.append("lane fifteen cron audit groups decision not "
                        "recorded")
    if not record.get("halt_flag_proof"):
        problems.append("halt flag proof not recorded")
    lift = record.get("lift")
    if not isinstance(lift, dict):
        problems.append("no recorded Peter lift decision")
        return problems
    if lift.get("decided_by") != "Peter Archibong":
        problems.append("lift decision is not recorded as Peter "
                        "Archibong")
    if not lift.get("exact_words"):
        problems.append("lift decision carries no exact Peter words")
    if _parse_time(lift.get("decided_at_wat")) is None:
        problems.append("lift decision date missing or unreadable")
    scope = lift.get("scope") or []
    if "all_shipping" not in scope and action not in scope:
        problems.append("lift scope %r does not cover action %s"
                        % (scope, action))
    return problems


def evaluate(action, record, now=None):
    """Return (allowed, reasons). Fail closed on every doubt."""
    now = now or datetime.now(timezone.utc)
    if action in BOUNDARY_ACTIONS:
        return True, [
            "action %s never ships a board, allowed by halt checker "
            "only, scheduled job state unchanged" % action]
    if action not in SHIPPING_ACTIONS:
        return False, ["unknown action %r, shipping refused" % action]
    problems = _record_problems(record, now)
    if problems:
        return False, problems
    if record.get("active") is not True:
        problems = _lift_problems(record, action)
        if problems:
            return False, (["halt record inactive without a lawful "
                            "lift, shipping refused"] + problems)
        return True, ["Peter lift recorded, all eight issues closed "
                      "with proof, matrix rows proven or ruled, cron "
                      "audit decision and halt flag proof recorded"]
    return False, (["shipping halt active since 14:29 Nigerian time "
                    "25 December 2026, action %s refused, codes stay "
                    "zero" % action]
                   + _lift_problems(record, action))


def require_allowed(action, record_path=None, now=None):
    """Entry point guard. Raises HaltRefusal, returns reasons list."""
    if action in BOUNDARY_ACTIONS:
        return evaluate(action, {}, now=now)[1]
    record = load_record(record_path)
    allowed, reasons = evaluate(action, record, now=now)
    if not allowed:
        raise HaltRefusal(reasons)
    return reasons


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--action", required=True)
    parser.add_argument("--record", default=None)
    parser.add_argument("--now", default=None,
                        help="ISO time with offset, for dry replay")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    now = _parse_time(args.now) if args.now else None
    if args.now and now is None:
        print("HALT GATE: --now unreadable, shipping refused")
        return 3
    try:
        reasons = require_allowed(args.action, args.record, now=now)
    except HaltRefusal as refusal:
        if args.json:
            print(json.dumps({"action": args.action, "allowed": False,
                              "reasons": refusal.reasons}, indent=2))
        else:
            for reason in refusal.reasons:
                print("HALT GATE REFUSED: %s" % reason)
        return 3 if refusal.unreadable else 2
    if args.json:
        print(json.dumps({"action": args.action, "allowed": True,
                          "reasons": reasons}, indent=2))
    else:
        for reason in reasons:
            print("HALT GATE ALLOWED: %s" % reason)
    return 0


if __name__ == "__main__":
    sys.exit(main())
