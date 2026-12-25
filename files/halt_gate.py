#!/usr/bin/env python3
"""Fail-closed shipping halt gate (Peter halt, 25 December 2026).

Trust boundary, stated plainly. The canonical record is
halt_record.json beside this checker in the synced files folder.
Its SHA-256 hash is pinned in this code. Production entry points
call require_allowed() with a hard-coded action only. There is no
environment override and no caller-supplied record path in
production, so a shell, cron body or caller cannot choose its own
halt record. A run-folder copy is hash-checked against the pinned
hash before any lift field is trusted. Sync copying an older record
alone refuses on hash mismatch. The canonical writer is the
coordinator only, through a reviewed repository change that updates
the record and the pinned hash in this file in the same commit.
Reverting record and checker together is a visible repository
revert, and rollback must re-disable every re-enabled
shipping-adjacent job first.

A lift is evidence content, not shape. Every issue proof, matrix
row evidence, matrix binding, cron audit evidence, halt flag proof
and Peter decision source is a structured artefact reference
carrying kind, artefact path, SHA-256 hash, head and generation,
bound to one lift binding. The checker stream-hashes each artefact
under an allowed root with a size cap, parses its JSON content by
kind, and checks subject, verdict, named passing checks, summary,
matrix rows parsed as rows, and decision provenance: source kind,
source identifier, author Peter Archibong, decision time and exact
words matching the record. The lift binding must also match the
expected current head and generation derived independently in
production from the repository head and board_generation.json, so
an invented deadbee head or fake generation refuses even when every
record field agrees with itself. Honest limit: provenance fields
are checked for shape and consistency, and inserting a lift record
still needs the coordinator-only reviewed repository change that
updates record and pinned hash together. The checker verifies
evidence content and binding; it cannot by itself prove a chat
message was really sent, so the reviewed commit carrying the
decision source identifier is the provenance boundary.

Alternate records reach only the test support module under tests,
which is not in the synced manifest. Production wiring calls the
literal action wrappers below, one hard-coded action each, at the
entry points in ENTRY_POINTS, before shippable generation, code
mint or send. The production clock is internal only: no caller
time parameter and no command line time argument exists, so a
shell or cron body cannot choose the judgement clock. Boundary
actions have separate boundary wrappers and the shipping entry
refuses them by name.
Held diagnostic generation is distinct from shippable generation:
arbiter_producer.build and build_report.main may build a held,
quarantined artefact for fix proof only when wiring names that
quarantine, and promotion, booking, publication and delivery
boundaries still call require_allowed() and refuse under halt.
Recording libraries carry no top-of-file guard, so receipt
recording for a withheld notice or scoring evidence is never
blocked; the shipping caller guards before the send.

Usage:
    python3 halt_gate.py --action booking
    exit 0 allowed, exit 2 refused, exit 3 record unreadable.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone

SCHEMA = "goat-shipping-halt-v3"
RECORD_NAME = "halt_record.json"
CANONICAL_RECORD_SHA256 = (
    "f2ef8c211dc19b79b41d88fa3c9851a7c3268a2d4e2b236835077531b2a67f4e")
CLOCK_SKEW = timedelta(seconds=300)
EVIDENCE_MAX_BYTES = 5 * 1024 * 1024
EVIDENCE_KINDS = frozenset({
    "issue_proof", "matrix_row_evidence", "matrix_binding",
    "cron_audit", "halt_flag_proof", "decision_source"})
DECISION_SOURCE_KINDS = frozenset({
    "chat_message", "approval_card", "signed_record"})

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
DISABLED_JOBS = (
    ("daily-oracle-prep", "22:00"),
    ("daily-oracle-early-pass", "22:00"),
    ("goat-withheld-watcher-evening", "22:45"),
    ("goat-withheld-watcher-morning", "06:25"),
    ("daily-oracle-pipeline", "01:00"),
)

SHIPPING_ACTIONS = frozenset({
    "generation", "early_generation", "booking", "early_booking",
    "delivery", "telegram_delivery", "whatsapp_delivery",
    "main_chat_delivery", "feeling_lucky", "withheld_notice",
    "report_publication",
})
# Boundary actions are hard-coded names with narrow definitions.
# Allowed by this checker only, scheduled job state unchanged, and
# the named jobs stay disabled regardless of checker allowance.
BOUNDARY_DEFINITIONS = {
    "prep_cache_warming": (
        "cache warming only, never fixture sweep, odds sweep, gap "
        "filling or generation; daily-oracle-prep stays disabled"),
    "withheld_watcher_report": (
        "report to the coordinator in this chat only, never a "
        "channel send; both withheld watcher jobs stay disabled"),
    "fix_work": "fix lanes manual work, never ships a board",
    "scoring": "scoring settled boards, never ships a board",
    "settlement": "settlement records, never ships a board",
    "closing_capture": "closing price capture, never ships a board",
    "health_check": "health evidence, never ships a board",
}
BOUNDARY_ACTIONS = frozenset(BOUNDARY_DEFINITIONS)

# Function-level entry inventory, hard-coded action per entry.
# Tuple: file, function, action, kind, guard placement.
# Kinds: shipping (require_allowed at entry), held_diagnostic
# (held quarantined build only, guard at promotion, publication,
# booking and delivery boundary), library_caller_guarded (caller
# booker guards before journal entry or code mint, no top guard in
# the library), record_only (no top guard, receipt recording never
# blocked, shipping caller guards before send), sync_protection
# (must refuse dropping a halt override, changing enabled state
# under halt, or overwriting the canonical record with an older
# hash; coordinator lift process only).
ENTRY_POINTS = (
    ("regenerate_board.py", "main", "generation", "shipping",
     "top of main before shippable generation"),
    ("merge_main.py", "main", "generation", "shipping",
     "top of main before shippable generation"),
    ("merge_early.py", "main", "early_generation", "shipping",
     "top of main before early board promotion"),
    ("merge_early_pass.py", "readd_early_fixtures",
     "early_generation", "shipping",
     "before early fixtures re-enter a shippable board"),
    ("arbiter_producer.py", "build", "generation",
     "held_diagnostic",
     "held quarantined build only; guard at promotion boundary"),
    ("build_report.py", "main", "report_publication",
     "held_diagnostic",
     "held diagnostic report quarantined; guard at publication"),
    ("revised_board.py", "revised_note", "delivery", "shipping",
     "before revised delivery message is built for send"),
    ("recut_early_board.py", "main", "early_generation",
     "shipping", "top of main before early slips are written"),
    ("stage_early_board.py", "main", "early_generation",
     "shipping", "top of main before early verdicts are written"),
    ("early_artifacts.py", "run_early_artifacts",
     "report_publication", "held_diagnostic",
     "held early report quarantined; guard at publication"),
    ("build_feeling_lucky.py", "main", "feeling_lucky",
     "shipping", "top of main before the slip is built"),
    ("book_slips_api.py", "main", "booking", "shipping",
     "top of main before journal entry or code mint"),
    ("book_main_slips.py", "main", "booking", "shipping",
     "top of main before journal entry or code mint"),
    ("book_early_slips.py", "main", "early_booking", "shipping",
     "top of main before journal entry or code mint"),
    ("book_feeling_lucky.py", "main", "feeling_lucky",
     "shipping", "top of main before journal entry or code mint"),
    ("book_signals.py", "main_line_markets", "booking",
     "library_caller_guarded",
     "caller booker guards before mint; no top guard here"),
    ("arbiter_booking.py", "book_final_slips", "booking",
     "shipping", "entry before any mint callback runs"),
    ("arbiter_booking.py", "book_signed_manifest", "booking",
     "shipping", "entry before any mint callback runs"),
    ("rebook_commit.py", "reconcile_booking", "booking",
     "shipping", "entry before any rebook commit"),
    ("rebook_commit.py", "ensure_current", "booking", "shipping",
     "entry before any refresh that can rebook"),
    ("booking_journal.py", "validate_journal_entry", "booking",
     "library_caller_guarded",
     "caller booker guards before journal entry or code mint; "
     "recording an existing receipt is never blocked"),
    ("send_telegram.py", "cmd_send_text", "telegram_delivery",
     "shipping", "entry before any Telegram send"),
    ("send_telegram.py", "cmd_send_document",
     "telegram_delivery", "shipping",
     "entry before any Telegram document send"),
    ("send_document_telegram.py", "main", "telegram_delivery",
     "shipping", "top of main before send"),
    ("send_late_added_telegram.py", "main", "telegram_delivery",
     "shipping", "top of main before send"),
    ("send_feeling_lucky.py", "main", "feeling_lucky",
     "shipping", "top of main before send"),
    ("build_telegram_codes_message.py", "main", "delivery",
     "shipping", "top of main before codes message is built"),
    ("create_whatsapp_jobs.py", "create", "whatsapp_delivery",
     "shipping", "entry before any WhatsApp job is written"),
    ("create_whatsapp_jobs.py", "create_feeling_lucky_only",
     "feeling_lucky", "shipping",
     "entry before any Feeling Lucky job is written"),
    ("create_whatsapp_jobs.py", "write_main_chat_package",
     "main_chat_delivery", "shipping",
     "entry before main chat package is written"),
    ("emit_withheld.py", "cmd_emit", "withheld_notice",
     "shipping", "entry before withheld notice emission"),
    ("telegram_agent.py", "LiveTransport.send_message",
     "telegram_delivery", "shipping",
     "entry before any Telegram send"),
    ("telegram_agent.py", "LedgerBackedSender.send",
     "telegram_delivery", "shipping",
     "entry before any reply send"),
    ("telegram_agent.py", "_run_recodes_subprocess", "booking",
     "shipping", "entry before recodes subprocess can rebook"),
    ("delivery_ledger.py", "record_result", "record_only",
     "record_only",
     "no top guard; shipping caller guards before send, "
     "receipt recording never blocked"),
    ("delivery_guard.py", "plan_delivery", "record_only",
     "record_only",
     "no top guard; planning library, caller guards before "
     "send"),
    ("delivery_receipts.py", "record_receipt", "record_only",
     "record_only",
     "no top guard; receipt recording never blocked"),
    ("sync_saved_crons.py", "apply_sync", "sync_protection",
     "sync_protection",
     "refuse dropping a halt override or changing enabled "
     "state under halt; coordinator lift process only"),
    ("sync_live_from_repo.py", "sync_live", "sync_protection",
     "sync_protection",
     "hash-check halt record copy; refuse overwriting "
     "canonical record with an older hash"),
    ("sync_run_folder.py", "sync", "sync_protection",
     "sync_protection",
     "hash-check halt record copy; refuse overwriting "
     "canonical record with an older hash"),
    ("stage_run_chain.py", "stage_chain", "sync_protection",
     "sync_protection",
     "refuse overwriting checker or canonical record in the "
     "run folder with bytes that do not hash to the merged head "
     "versions; halt override removal refused"),
    ("early_artifacts.py", "build_early_report",
     "report_publication", "held_diagnostic",
     "held early report quarantined; guard at publication "
     "boundary board_generation.promote_generation"),
    ("early_artifacts.py", "main", "report_publication",
     "shipping",
     "top of main before early report rebuild or stage run; "
     "early-report-only path included; guarding main blocks "
     "publication, held run_early_artifacts stays diagnostic "
     "only and must not publish"),
    ("early_artifacts.py", "_all_fixtures", "generation",
     "held_diagnostic",
     "held fixtures build quarantined; subprocess fixtures "
     "build and withheld notice file classified here, guard at "
     "promotion and withheld emission boundaries"),
    ("build_fixtures_file.py", "main", "generation", "shipping",
     "top of main before fixtures file is written for a "
     "shippable board; held diagnostic caller "
     "early_artifacts._all_fixtures inherits this refusal "
     "under halt, no diagnostic exception"),
    ("merge_early_pass.py", "stamp_fixtures_early_flags",
     "early_generation", "shipping",
     "entry before fixtures early flags are written"),
    ("build_scorecard.py", "main", "report_publication",
     "held_diagnostic",
     "held scorecard quarantined; guard at publication "
     "boundary board_generation.promote_generation"),
    ("board_generation.py", "promote_generation", "generation",
     "shipping",
     "promotion boundary: entry before a held generation is "
     "promoted to shippable"),
    ("engine_selfcheck.py", "promote_and_gate", "generation",
     "shipping",
     "promotion boundary: entry before promote and gate can "
     "release a generation"),
)

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_HEAD = re.compile(r"^[0-9a-f]{7,40}$")
_EVIDENCE_KEYS = frozenset({
    "kind", "artefact_path", "artefact_sha256", "head",
    "generation"})
_TOP_KEYS = frozenset({
    "schema", "issued_at_wat", "review_by_wat", "timezone",
    "active", "peter_halt_words", "peter_assign_words", "scope",
    "eight_issues", "matrix_rows", "matrix_source",
    "matrix_binding", "lift_binding", "disabled_jobs",
    "restore_rule", "boundary", "feeling_lucky", "trust_boundary",
    "lift_procedure", "cron_audit_decision", "halt_flag_proof",
    "lift", "codes_booked_under_halt", "delivery_under_halt",
})


class HaltRefusal(Exception):
    def __init__(self, reasons, unreadable=False):
        super().__init__("; ".join(reasons))
        self.reasons = list(reasons)
        self.unreadable = unreadable


def _valid_action_date(value):
    """Disable action date: ISO date, or timezone-aware datetime.

    Date only is honest where the exact disable minute was not
    recorded for every job; invented minute precision is refused
    by review, not encoded here.
    """
    if not isinstance(value, str):
        return False
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        try:
            datetime.strptime(value, "%Y-%m-%d")
            return True
        except ValueError:
            return False
    return _parse_time(value) is not None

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


def _is_text(value):
    return isinstance(value, str) and bool(value.strip())


def _exact_keys(label, value, keys, problems):
    if not isinstance(value, dict):
        problems.append("%s is not an object, shipping refused"
                        % label)
        return False
    if set(value) != set(keys):
        problems.append(
            "%s fields %s do not match required fields %s, "
            "shipping refused"
            % (label, sorted(value), sorted(keys)))
        return False
    return True


def _evidence_shape_problems(label, evidence):
    problems = []
    if not _exact_keys(label, evidence, _EVIDENCE_KEYS, problems):
        return problems
    if not _is_text(evidence.get("artefact_path")):
        problems.append("%s artefact_path missing, shipping refused"
                        % label)
    if not (isinstance(evidence.get("artefact_sha256"), str)
            and _SHA256.match(evidence["artefact_sha256"])):
        problems.append(
            "%s artefact_sha256 is not a SHA-256 hash, shipping "
            "refused" % label)
    if not (isinstance(evidence.get("head"), str)
            and _HEAD.match(evidence["head"])):
        problems.append("%s head is not a commit head, shipping "
                        "refused" % label)
    if not _is_text(evidence.get("generation")):
        problems.append("%s generation missing, shipping refused"
                        % label)
    if evidence.get("kind") not in EVIDENCE_KINDS:
        problems.append("%s kind is not a named evidence kind, "
                        "shipping refused" % label)
    return problems


def _allowed_evidence_roots():
    here = os.path.dirname(os.path.abspath(__file__))
    roots = [here, os.path.dirname(here),
             os.path.expanduser("~/workspace"),
             tempfile.gettempdir()]
    return [os.path.realpath(r) for r in roots]


def _read_evidence(label, evidence):
    """Stream-hash one artefact under an allowed root, size capped.

    Returns (problems, parsed_json_or_None). Symlinks resolve
    before the root check, so a link out of the roots refuses.
    """
    path = evidence["artefact_path"]
    if not os.path.isabs(path):
        path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), path)
    real = os.path.realpath(path)
    if not any(real == root or real.startswith(root + os.sep)
               for root in _allowed_evidence_roots()):
        return (["%s artefact path resolves outside allowed "
                 "evidence roots, shipping refused" % label], None)
    digest = hashlib.sha256()
    chunks = []
    total = 0
    try:
        with open(real, "rb") as handle:
            while True:
                chunk = handle.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > EVIDENCE_MAX_BYTES:
                    return (["%s artefact exceeds evidence size cap "
                             "of %d bytes, shipping refused"
                             % (label, EVIDENCE_MAX_BYTES)], None)
                digest.update(chunk)
                chunks.append(chunk)
    except OSError:
        return (["%s artefact missing at %s, shipping refused"
                 % (label, evidence["artefact_path"])], None)
    problems = []
    if digest.hexdigest() != evidence["artefact_sha256"]:
        problems.append(
            "%s artefact hash does not match file at %s, shipping "
            "refused" % (label, evidence["artefact_path"]))
    try:
        parsed = json.loads(b"".join(chunks).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        problems.append(
            "%s artefact content is not parsed JSON evidence, "
            "shipping refused" % label)
        return problems, None
    if not isinstance(parsed, dict):
        problems.append("%s artefact content is not a JSON object, "
                        "shipping refused" % label)
        return problems, None
    return problems, parsed


def _content_problems(label, parsed, kind, subject, binding,
                      expect):
    problems = []
    if parsed.get("kind") != kind:
        problems.append("%s artefact kind %r does not match "
                        "required kind %s, shipping refused"
                        % (label, parsed.get("kind"), kind))
    if parsed.get("subject") != subject:
        problems.append("%s artefact subject %r does not match "
                        "%s, shipping refused"
                        % (label, parsed.get("subject"), subject))
    if binding:
        if parsed.get("head") != binding.get("head"):
            problems.append("%s artefact content head does not "
                            "match lift binding head, shipping "
                            "refused" % label)
        if parsed.get("generation") != binding.get("generation"):
            problems.append("%s artefact content generation does "
                            "not match lift binding generation, "
                            "shipping refused" % label)
    verdicts = {
        "issue_proof": {"closed_proven"},
        "matrix_row_evidence": {"proven"},
        "matrix_binding": {"proven_or_ruled"},
        "cron_audit": {"recorded"},
        "halt_flag_proof": {"pass"},
        "decision_source": {"recorded"},
    }
    if parsed.get("verdict") not in verdicts.get(kind, set()):
        problems.append("%s artefact verdict %r is not a passing "
                        "verdict for kind %s, shipping refused"
                        % (label, parsed.get("verdict"), kind))
    summary = parsed.get("summary")
    if not _is_text(summary) or len(summary.strip()) < 20:
        problems.append("%s artefact summary missing or too thin "
                        "to be proof content, shipping refused"
                        % label)
    checks = parsed.get("checks")
    if not isinstance(checks, list) or not checks or not all(
            isinstance(c, dict) and _is_text(c.get("name"))
            and c.get("result") == "pass" for c in checks):
        problems.append("%s artefact checks missing or not all "
                        "named passing checks, shipping refused"
                        % label)
        checks = []
    check_names = {c.get("name") for c in checks
                   if isinstance(c, dict)}
    if kind == "halt_flag_proof" and not {
            "wired_replay_refusal", "lift_pass"} <= check_names:
        problems.append("%s artefact checks must name wired "
                        "replay refusal and lift pass, shipping "
                        "refused" % label)
    if kind == "cron_audit":
        groups = parsed.get("groups")
        if not isinstance(groups, list) or not groups or not all(
                _is_text(g) for g in groups):
            problems.append("%s artefact groups missing, shipping "
                            "refused" % label)
        if expect and parsed.get("decision") != expect.get(
                "decision"):
            problems.append("%s artefact decision does not match "
                            "recorded cron audit decision, shipping "
                            "refused" % label)
    if kind == "decision_source":
        if parsed.get("source_kind") not in DECISION_SOURCE_KINDS:
            problems.append("%s provenance source_kind missing or "
                            "unknown, shipping refused" % label)
        source_id = parsed.get("source_id")
        if not _is_text(source_id) or len(source_id.strip()) < 6:
            problems.append("%s provenance source identifier "
                            "missing or too thin, shipping refused"
                            % label)
        if parsed.get("author") != "Peter Archibong":
            problems.append("%s provenance author is not Peter "
                            "Archibong, shipping refused" % label)
        if expect:
            if parsed.get("exact_words") != expect.get(
                    "exact_words"):
                problems.append("%s provenance exact words do not "
                                "match recorded exact words, "
                                "shipping refused" % label)
            if parsed.get("decided_at_wat") != expect.get(
                    "decided_at_wat"):
                problems.append("%s provenance decision time does "
                                "not match recorded decision time, "
                                "shipping refused" % label)
    if kind == "matrix_binding":
        rows = parsed.get("rows")
        if not isinstance(rows, dict) \
                or set(rows) != set(MATRIX_ROWS):
            problems.append("%s artefact rows are not the exact "
                            "twenty matrix rows parsed as rows, "
                            "shipping refused" % label)
        else:
            for row_name in MATRIX_ROWS:
                row = rows[row_name]
                if not isinstance(row, dict) or row.get(
                        "status") not in ("proven", "ruled"):
                    problems.append(
                        "%s artefact row %s status is not proven "
                        "or ruled, shipping refused"
                        % (label, row_name))
            if expect and isinstance(expect.get("record_rows"),
                                     dict):
                for row_name in MATRIX_ROWS:
                    record_row = expect["record_rows"].get(row_name)
                    artefact_row = rows[row_name]
                    if not isinstance(record_row, dict) \
                            or not isinstance(artefact_row, dict):
                        continue
                    wanted = ("proven" if record_row.get(
                        "status") == "proven" else "ruled")
                    if artefact_row.get("status") != wanted:
                        problems.append(
                            "%s artefact row %s status %r does not "
                            "match halt record row state %s, "
                            "shipping refused"
                            % (label, row_name,
                               artefact_row.get("status"), wanted))
    return problems


def _evidence_problems(label, evidence, binding, kind=None,
                       subject=None, expect=None):
    """Verify one evidence reference: shape, binding, file hash,
    parsed content by kind, subject and provenance."""
    problems = _evidence_shape_problems(label, evidence)
    if problems:
        return problems
    if kind is not None and evidence.get("kind") != kind:
        problems.append("%s evidence kind %r does not match "
                        "required kind %s, shipping refused"
                        % (label, evidence.get("kind"), kind))
        return problems
    if binding is not None:
        if evidence["head"] != binding.get("head"):
            problems.append(
                "%s head %s does not match lift binding head %s, "
                "shipping refused"
                % (label, evidence["head"], binding.get("head")))
        if evidence["generation"] != binding.get("generation"):
            problems.append(
                "%s generation does not match lift binding "
                "generation, shipping refused" % label)
    read_problems, parsed = _read_evidence(label, evidence)
    problems += read_problems
    if parsed is not None and kind is not None:
        problems += _content_problems(
            label, parsed, kind, subject, binding, expect)
    return problems


def canonical_record_path():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        RECORD_NAME)


def load_canonical_record():
    """Load only the pinned canonical record. No override exists."""
    path = canonical_record_path()
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError as exc:
        raise HaltRefusal(
            ["canonical halt record unreadable at %s: %s, shipping "
             "refused" % (path, exc)], unreadable=True)
    digest = hashlib.sha256(data).hexdigest()
    if digest != CANONICAL_RECORD_SHA256:
        raise HaltRefusal(
            ["canonical halt record hash %s does not match pinned "
             "hash in checker code, shipping refused; a synced or "
             "edited copy alone never lifts the halt" % digest],
            unreadable=True)
    try:
        record = json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise HaltRefusal(
            ["canonical halt record unreadable: %s, shipping "
             "refused" % exc], unreadable=True)
    if not isinstance(record, dict):
        raise HaltRefusal(["halt record is not an object, shipping "
                           "refused"], unreadable=True)
    return record


def _decision_time_problems(label, value, issued, now):
    parsed = _parse_time(value)
    if parsed is None:
        return ["%s decision date missing or unreadable, shipping "
                "refused" % label]
    problems = []
    if issued is not None and parsed < issued:
        problems.append(
            "%s decision predates the halt issue time, shipping "
            "refused" % label)
    if parsed > now + CLOCK_SKEW:
        problems.append(
            "%s decision is in the future beyond named clock skew "
            "of 300 seconds, shipping refused" % label)
    return problems


def _record_problems(record, now):
    problems = []
    if not isinstance(record, dict):
        return ["halt record is not an object, shipping refused"]
    if set(record) != set(_TOP_KEYS):
        problems.append(
            "halt record fields do not match required schema "
            "fields, shipping refused")
    if record.get("schema") != SCHEMA:
        problems.append("halt record schema is not %s" % SCHEMA)
    if record.get("timezone") != "Africa/Lagos":
        problems.append("halt record timezone is not Africa/Lagos")
    if not isinstance(record.get("active"), bool):
        problems.append(
            "halt record active is not a boolean, shipping refused")
    if record.get("peter_halt_words") != PETER_HALT_WORDS:
        problems.append("halt record does not carry Peter exact halt "
                        "words of 14:29 Nigerian time 25 December 2026")
    if record.get("peter_assign_words") != PETER_ASSIGN_WORDS:
        problems.append("halt record does not carry Peter exact "
                        "assignment words of 14:30 Nigerian time "
                        "25 December 2026")
    for field in ("scope", "matrix_source", "boundary",
                  "delivery_under_halt"):
        if not _is_text(record.get(field)):
            problems.append("halt record %s missing, shipping "
                            "refused" % field)
    if _is_text(record.get("scope")) and not all(
            marker in record["scope"] for marker in
            ("all eight", "Peter lift")):
        problems.append("halt record scope does not name all "
                        "eight issues and Peter lift, shipping "
                        "refused")
    if _is_text(record.get("boundary")) and not all(
            marker in record["boundary"] for marker in
            ("cache warming only", "never a channel send",
             "stays disabled")):
        problems.append("halt record boundary does not carry the "
                        "narrow boundary definitions, shipping "
                        "refused")
    if record.get("delivery_under_halt") != \
            "none after morning withheld receipts":
        problems.append("halt record delivery_under_halt is not "
                        "the exact recorded none state, shipping "
                        "refused")
    if _is_text(record.get("matrix_source")) and \
            "20 rows" not in record["matrix_source"]:
        problems.append("halt record matrix_source does not name "
                        "the twenty row matrix, shipping refused")
    issued = _parse_time(record.get("issued_at_wat"))
    review_by = _parse_time(record.get("review_by_wat"))
    if issued is None:
        problems.append("halt record issued time missing or unreadable")
    if review_by is None:
        problems.append("halt record review time missing or unreadable")
    else:
        if issued is not None and review_by <= issued:
            problems.append("halt record review time is not after "
                            "issue time, shipping refused")
        if now > review_by:
            problems.append(
                "halt record stale past review time %s, coordinator "
                "must renew the record from evidence before any "
                "lift counts" % record.get("review_by_wat"))
    codes = record.get("codes_booked_under_halt")
    if not isinstance(codes, int) or isinstance(codes, bool) \
            or codes != 0:
        problems.append(
            "halt record codes_booked_under_halt is not zero, "
            "shipping refused")

    issues = record.get("eight_issues")
    if not isinstance(issues, dict) \
            or set(issues) != set(EIGHT_ISSUES):
        problems.append("halt record eight issue states missing or "
                        "extra, shipping refused")
    else:
        for name in EIGHT_ISSUES:
            state = issues[name]
            if not _exact_keys("issue %s" % name, state,
                               {"status", "proof"}, problems):
                continue
            if state.get("status") not in ("open", "closed_proven"):
                problems.append("issue %s status is not open or "
                                "closed_proven, shipping refused"
                                % name)
            if state.get("proof") is not None:
                problems += _evidence_shape_problems(
                    "issue %s proof" % name, state["proof"])

    rows = record.get("matrix_rows")
    if not isinstance(rows, dict) or set(rows) != set(MATRIX_ROWS):
        problems.append("halt record directive matrix rows missing "
                        "or extra, shipping refused")
    else:
        for name in MATRIX_ROWS:
            row = rows[name]
            if not _exact_keys(
                    "matrix row %s" % name, row,
                    {"status", "peter_ruling", "evidence"}, problems):
                continue
            if row.get("status") not in ("violated", "unproven",
                                         "proven"):
                problems.append("matrix row %s status is not "
                                "violated, unproven or proven, "
                                "shipping refused" % name)
            if row.get("evidence") is not None:
                problems += _evidence_shape_problems(
                    "matrix row %s evidence" % name, row["evidence"])
            ruling = row.get("peter_ruling")
            if ruling is not None:
                if _exact_keys(
                        "matrix row %s ruling" % name, ruling,
                        {"decided_by", "exact_words",
                         "decided_at_wat", "scope", "expiry_wat",
                         "decision_source"}, problems):
                    if ruling.get("decision_source") is not None:
                        problems += _evidence_shape_problems(
                            "matrix row %s ruling decision source"
                            % name, ruling["decision_source"])

    for field in ("matrix_binding", "halt_flag_proof"):
        if record.get(field) is not None:
            problems += _evidence_shape_problems(
                field, record[field])
    binding = record.get("lift_binding")
    if binding is not None:
        if _exact_keys("lift_binding", binding,
                       {"head", "generation"}, problems):
            if not (isinstance(binding.get("head"), str)
                    and _HEAD.match(binding["head"])):
                problems.append("lift_binding head is not a commit "
                                "head, shipping refused")
            if not _is_text(binding.get("generation")):
                problems.append("lift_binding generation missing, "
                                "shipping refused")

    jobs = record.get("disabled_jobs")
    if not isinstance(jobs, list) or len(jobs) != len(DISABLED_JOBS):
        problems.append("halt record disabled jobs are not the exact "
                        "five, shipping refused")
    else:
        for job, (job_id, schedule) in zip(jobs, DISABLED_JOBS):
            label = "disabled job %s" % job_id
            if not _exact_keys(
                    label, job,
                    {"id", "schedule_wat", "prior_enabled", "action",
                     "action_date_wat", "next_runs_suppressed"},
                    problems):
                continue
            if job.get("id") != job_id \
                    or job.get("schedule_wat") != schedule \
                    or job.get("prior_enabled") is not True \
                    or job.get("action") != "disable" \
                    or not _valid_action_date(
                        job.get("action_date_wat")) \
                    or job.get("next_runs_suppressed") is not True:
                problems.append(
                    "%s does not record prior enabled true, disable "
                    "action, schedule %s and next runs suppressed, "
                    "shipping refused" % (label, schedule))

    restore = record.get("restore_rule")
    if _exact_keys("restore_rule", restore,
                   {"rule", "restore_only_on",
                    "reenable_alone_never_ships",
                    "rollback_first_step"}, problems):
        if not _is_text(restore.get("rule")) \
                or restore.get("restore_only_on") != [
                    "recorded_peter_lift", "all_eight_closed_proven",
                    "matrix_proven_or_peter_ruled",
                    "cron_audit_decision_recorded",
                    "halt_flag_proof_recorded"] \
                or restore.get("reenable_alone_never_ships") \
                is not True \
                or "re-disable" not in str(
                    restore.get("rollback_first_step", "")):
            problems.append("restore_rule does not carry the exact "
                            "restore conditions and rollback first "
                            "step, shipping refused")

    feeling = record.get("feeling_lucky")
    if _exact_keys("feeling_lucky", feeling,
                   {"job_id", "disabled", "containment"}, problems):
        if feeling.get("job_id") != "goat-feeling-lucky" \
                or feeling.get("disabled") is not True \
                or not _is_text(feeling.get("containment")) \
                or "WhatsApp only" not in str(
                    feeling.get("containment", "")) \
                or "last" not in str(
                    feeling.get("containment", "")):
            problems.append("feeling_lucky containment does not "
                            "record the disabled job, shipping "
                            "refused")

    trust = record.get("trust_boundary")
    if _exact_keys("trust_boundary", trust,
                   {"canonical_record", "canonical_writer",
                    "run_folder_copy", "sync_revert_protection",
                    "environment_or_caller_path_override",
                    "evidence_content"},
                   problems):
        joined = " ".join(str(v) for v in trust.values())
        if "hash pinned" not in joined \
                or "coordinator only" not in joined \
                or "hash-checked" not in joined \
                or "re-disable" not in joined \
                or not str(trust.get(
                    "environment_or_caller_path_override", "")
                ).startswith("none in production") \
                or "parsed JSON by kind" not in joined \
                or "expected current" not in joined:
            problems.append("trust_boundary does not name the "
                            "pinned hash, coordinator writer, "
                            "hash-checked copy and no override, "
                            "shipping refused")

    procedure = record.get("lift_procedure")
    if _exact_keys("lift_procedure", procedure,
                   {"active_false_same_recorded_change",
                    "same_change_sets", "rollback_first_step",
                    "reenable_waits_for"}, problems):
        if procedure.get("active_false_same_recorded_change") \
                is not True \
                or "active false" not in str(
                    procedure.get("same_change_sets", "")) \
                or "re-disable" not in str(
                    procedure.get("rollback_first_step", "")) \
                or "wired" not in str(
                    procedure.get("reenable_waits_for", "")) \
                or "merged live" not in str(
                    procedure.get("reenable_waits_for", "")):
            problems.append("lift_procedure does not state active "
                            "false in the same recorded change and "
                            "rollback re-disable first, shipping "
                            "refused")

    audit = record.get("cron_audit_decision")
    if _exact_keys("cron_audit_decision", audit,
                   {"recorded", "decision", "decided_at_wat",
                    "evidence"}, problems):
        if not isinstance(audit.get("recorded"), bool):
            problems.append("cron_audit_decision recorded is not a "
                            "boolean, shipping refused")
        if audit.get("evidence") is not None:
            problems += _evidence_shape_problems(
                "cron audit evidence", audit["evidence"])

    lift = record.get("lift")
    if lift is not None:
        if _exact_keys("lift", lift,
                       {"decided_by", "exact_words",
                        "decided_at_wat", "scope", "decision_source"},
                       problems):
            if lift.get("decision_source") is not None:
                problems += _evidence_shape_problems(
                    "lift decision source", lift["decision_source"])
    return problems


def _meaningful_exact_words(value):
    return _is_text(value) and len(value.strip()) >= 8 \
        and " " in value.strip()


def _lift_problems(record, action, now, expected=None):
    problems = []
    issued = _parse_time(record.get("issued_at_wat"))
    binding = record.get("lift_binding")
    if not isinstance(binding, dict):
        problems.append("lift binding head and generation missing, "
                        "shipping refused")
        binding = {}
    if not isinstance(expected, dict) \
            or not _is_text(expected.get("head")) \
            or not _is_text(expected.get("generation")):
        problems.append(
            "expected current head and generation were not "
            "supplied independently of the halt record, shipping "
            "refused")
    else:
        expected_head = expected["head"]
        binding_head = binding.get("head")
        if not isinstance(binding_head, str) or not (
                expected_head == binding_head
                or expected_head.startswith(binding_head)):
            problems.append(
                "lift binding head %r does not match expected "
                "current repository head %s, shipping refused"
                % (binding_head, expected_head))
        if binding.get("generation") != expected["generation"]:
            problems.append(
                "lift binding generation %r does not match "
                "expected current board generation %s, shipping "
                "refused" % (binding.get("generation"),
                             expected["generation"]))
    matrix_binding = record.get("matrix_binding")
    if matrix_binding is None:
        problems.append("matrix binding artefact missing, shipping "
                        "refused")
    else:
        problems += _evidence_problems(
            "matrix binding", matrix_binding, binding,
            kind="matrix_binding", subject="directive_matrix",
            expect={"record_rows": record.get("matrix_rows")})

    issues = record.get("eight_issues")
    if not isinstance(issues, dict):
        issues = {}
    for name in EIGHT_ISSUES:
        state = issues.get(name)
        if not isinstance(state, dict) \
                or state.get("status") != "closed_proven":
            status = state.get("status") if isinstance(state, dict) \
                else "missing"
            problems.append("issue %s is %s, not closed with proof"
                            % (name, status))
        elif state.get("proof") is None:
            problems.append("issue %s closed without structured "
                            "proof evidence, shipping refused" % name)
        else:
            problems += _evidence_problems(
                "issue %s proof" % name, state["proof"], binding,
                kind="issue_proof", subject=name)

    rows = record.get("matrix_rows")
    if not isinstance(rows, dict):
        rows = {}
    for name in MATRIX_ROWS:
        row = rows.get(name)
        if not isinstance(row, dict):
            problems.append("matrix row %s missing, shipping refused"
                            % name)
            continue
        if row.get("status") == "proven":
            if row.get("evidence") is None:
                problems.append(
                    "matrix row %s proven without structured "
                    "evidence, shipping refused" % name)
            else:
                problems += _evidence_problems(
                    "matrix row %s evidence" % name,
                    row["evidence"], binding,
                    kind="matrix_row_evidence", subject=name)
            continue
        ruling = row.get("peter_ruling")
        if not isinstance(ruling, dict):
            problems.append(
                "matrix row %s is %s with no recorded Peter ruling"
                % (name, row.get("status", "missing")))
            continue
        label = "matrix row %s ruling" % name
        if ruling.get("decided_by") != "Peter Archibong":
            problems.append("%s is not recorded as Peter Archibong, "
                            "shipping refused" % label)
        if not _meaningful_exact_words(ruling.get("exact_words")):
            problems.append("%s carries no meaningful exact Peter "
                            "words, shipping refused" % label)
        problems += _decision_time_problems(
            label, ruling.get("decided_at_wat"), issued, now)
        scope = ruling.get("scope")
        allowed_scope = {name} | set(SHIPPING_ACTIONS) \
            | {"all_shipping"}
        if not isinstance(scope, list) \
                or not all(isinstance(s, str) for s in scope) \
                or name not in scope \
                or len(scope) != len(set(scope)) \
                or not set(scope) <= allowed_scope:
            problems.append(
                "%s scope must be an exact duplicate-free list "
                "naming row %s and only known shipping actions, "
                "shipping refused" % (label, name))
        expiry = _parse_time(ruling.get("expiry_wat"))
        if expiry is None or expiry <= now:
            problems.append(
                "%s expiry missing, unreadable or not after now, "
                "shipping refused" % label)
        if ruling.get("decision_source") is None:
            problems.append("%s decision source evidence missing, "
                            "shipping refused" % label)
        else:
            problems += _evidence_problems(
                label + " decision source",
                ruling["decision_source"], binding,
                kind="decision_source", subject=name,
                expect={"exact_words": ruling.get("exact_words"),
                        "decided_at_wat":
                        ruling.get("decided_at_wat")})

    audit = record.get("cron_audit_decision")
    if not isinstance(audit, dict) or audit.get("recorded") is not True \
            or not _is_text(audit.get("decision")):
        problems.append("lane fifteen cron audit groups decision not "
                        "recorded with decision text, shipping refused")
    else:
        problems += _decision_time_problems(
            "cron audit decision", audit.get("decided_at_wat"),
            issued, now)
        if audit.get("evidence") is None:
            problems.append("cron audit evidence missing, shipping "
                            "refused")
        else:
            problems += _evidence_problems(
                "cron audit evidence", audit["evidence"], binding,
                kind="cron_audit", subject="cron_audit",
                expect={"decision": audit.get("decision")})

    if record.get("halt_flag_proof") is None:
        problems.append("halt flag proof evidence not recorded, "
                        "shipping refused")
    else:
        problems += _evidence_problems(
            "halt flag proof", record["halt_flag_proof"], binding,
            kind="halt_flag_proof", subject="halt_flag")

    lift = record.get("lift")
    if not isinstance(lift, dict):
        problems.append("no recorded Peter lift decision")
        return problems
    if lift.get("decided_by") != "Peter Archibong":
        problems.append("lift decision is not recorded as Peter "
                        "Archibong")
    if not _meaningful_exact_words(lift.get("exact_words")):
        problems.append("lift decision carries no meaningful "
                        "exact Peter words")
    problems += _decision_time_problems(
        "lift", lift.get("decided_at_wat"), issued, now)
    scope = lift.get("scope")
    allowed_scopes = set(SHIPPING_ACTIONS) | {"all_shipping"}
    if not isinstance(scope, list) or not scope \
            or not all(isinstance(s, str) for s in scope) \
            or len(scope) != len(set(scope)) \
            or not set(scope) <= allowed_scopes:
        problems.append(
            "lift scope must be a list of exact shipping action "
            "strings or all_shipping, shipping refused")
    elif "all_shipping" not in scope and action not in scope:
        problems.append("lift scope %r does not cover action %s"
                        % (scope, action))
    if lift.get("decision_source") is None:
        problems.append("lift decision source evidence missing, "
                        "shipping refused")
    else:
        problems += _evidence_problems(
            "lift decision source", lift["decision_source"], binding,
            kind="decision_source", subject="lift",
            expect={"exact_words": lift.get("exact_words"),
                    "decided_at_wat": lift.get("decided_at_wat")})
    return problems


def _evaluate(action, record, now, expected=None):
    if not isinstance(action, str):
        return False, ["action is not a hard-coded action string, "
                       "shipping refused"]
    if not isinstance(now, datetime) or now.tzinfo is None:
        return False, ["judgement time is not a timezone-aware "
                       "datetime, shipping refused"]
    if action in BOUNDARY_ACTIONS:
        return True, [
            "hard-coded boundary action %s: %s; allowed by halt "
            "checker only, scheduled job state unchanged"
            % (action, BOUNDARY_DEFINITIONS[action])]
    if action not in SHIPPING_ACTIONS:
        return False, ["unknown action %r, shipping refused" % action]
    problems = _record_problems(record, now)
    if problems:
        return False, problems
    if record.get("active") is True:
        return False, ([
            "shipping halt active since 14:29 Nigerian time "
            "25 December 2026, action %s refused, codes stay zero; "
            "active true refuses even with a complete lift, the "
            "same recorded change must set active false" % action]
            + _lift_problems(record, action, now, expected))
    problems = _lift_problems(record, action, now, expected)
    if problems:
        return False, (["halt record inactive without a lawful "
                        "lift, shipping refused"] + problems)
    return True, ["Peter lift recorded with provenance-checked "
                  "decision source, all eight issues closed with "
                  "parsed proof content, matrix rows proven or "
                  "ruled with parsed evidence, cron audit decision "
                  "and halt flag proof verified against artefact "
                  "hashes and the expected current head and "
                  "generation"]


def _expected_binding():
    """Derive expected head and generation independently.

    Head comes from the repository containing this checker.
    Generation comes from board_generation.json beside this
    checker or in the working run folder. Either missing returns
    None and any lift refuses: binding is never taken from the
    halt record alone.
    """
    here = os.path.dirname(os.path.abspath(__file__))
    head = None
    probe = here
    while True:
        if os.path.exists(os.path.join(probe, ".git")):
            try:
                run = subprocess.run(
                    ["git", "-C", probe, "rev-parse", "HEAD"],
                    capture_output=True, text=True, timeout=5)
            except (OSError, subprocess.SubprocessError):
                run = None
            if run is not None and run.returncode == 0:
                candidate = run.stdout.strip()
                if _HEAD.match(candidate):
                    head = candidate
            break
        parent = os.path.dirname(probe)
        if parent == probe:
            break
        probe = parent
    generation = None
    for folder in (here, os.getcwd()):
        path = os.path.join(folder, "board_generation.json")
        try:
            with open(path, encoding="utf-8") as handle:
                doc = json.load(handle)
        except (OSError, ValueError):
            continue
        if isinstance(doc, dict):
            for key in ("generation", "generation_id", "id"):
                if _is_text(doc.get(key)):
                    generation = doc[key]
                    break
        if generation:
            break
    if head and generation:
        return {"head": head, "generation": generation}
    return None


def require_allowed(action):
    """Production guard. Hard-coded shipping action only.

    Internal clock only, canonical record only, expected binding
    derived independently. Boundary actions refuse here: they have
    separate boundary wrappers outside the shipping entry, so a
    shipping caller passing a boundary name gets no allowance.
    Raises HaltRefusal, returns reasons list.
    """
    if not isinstance(action, str):
        raise HaltRefusal(["action is not a hard-coded action "
                           "string, shipping refused"])
    if action in BOUNDARY_ACTIONS:
        raise HaltRefusal([
            "boundary action %s refused at the shipping entry; "
            "boundary wrappers are separate and scheduled job "
            "state stays unchanged" % action])
    now = datetime.now(timezone.utc)
    record = load_canonical_record()
    allowed, reasons = _evaluate(
        action, record, now, _expected_binding())
    if not allowed:
        raise HaltRefusal(reasons)
    return reasons


# Literal shipping wrappers: one hard-coded action each. Wiring
# calls the wrapper named for its entry, never a computed string.
def require_generation_allowed():
    return require_allowed("generation")


def require_early_generation_allowed():
    return require_allowed("early_generation")


def require_booking_allowed():
    return require_allowed("booking")


def require_early_booking_allowed():
    return require_allowed("early_booking")


def require_delivery_allowed():
    return require_allowed("delivery")


def require_telegram_delivery_allowed():
    return require_allowed("telegram_delivery")


def require_whatsapp_delivery_allowed():
    return require_allowed("whatsapp_delivery")


def require_main_chat_delivery_allowed():
    return require_allowed("main_chat_delivery")


def require_feeling_lucky_allowed():
    return require_allowed("feeling_lucky")


def require_withheld_notice_allowed():
    return require_allowed("withheld_notice")


def require_report_publication_allowed():
    return require_allowed("report_publication")


# Boundary wrappers, separate from the shipping entry above.
# Allowance changes no scheduled job state.
def boundary_prep_cache_warming_allowed():
    return _evaluate("prep_cache_warming", {},
                     datetime.now(timezone.utc))[1]


def boundary_withheld_watcher_report_allowed():
    return _evaluate("withheld_watcher_report", {},
                     datetime.now(timezone.utc))[1]


def boundary_fix_work_allowed():
    return _evaluate("fix_work", {}, datetime.now(timezone.utc))[1]


def boundary_scoring_allowed():
    return _evaluate("scoring", {}, datetime.now(timezone.utc))[1]


def boundary_settlement_allowed():
    return _evaluate("settlement", {},
                     datetime.now(timezone.utc))[1]


def boundary_closing_capture_allowed():
    return _evaluate("closing_capture", {},
                     datetime.now(timezone.utc))[1]


def boundary_health_check_allowed():
    return _evaluate("health_check", {},
                     datetime.now(timezone.utc))[1]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--action", required=True)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        reasons = require_allowed(args.action)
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
