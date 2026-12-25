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

A lift is evidence, not shape. Every issue proof, matrix row
evidence, matrix binding, cron audit evidence, halt flag proof and
Peter decision source is a structured artefact reference carrying
artefact path, SHA-256 hash, head and generation, all bound to one
lift binding head and generation. The checker reads each artefact,
verifies its hash, and verifies Peter exact words appear in the
decision source artefact text. A single letter proof, invented
exact words with no source artefact, or a hash that does not match
the file refuses by name.

Alternate records reach only evaluate_for_tests(), an explicit
test entry. Shipping callers must never import it. Production
wiring calls require_allowed() at the hard-coded entry points in
ENTRY_POINTS, before shippable generation, code mint or send.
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
import sys
from datetime import datetime, timedelta, timezone

SCHEMA = "goat-shipping-halt-v2"
RECORD_NAME = "halt_record.json"
CANONICAL_RECORD_SHA256 = (
    "38c60c37313319238b7063a13b7c94dbf8ce2cb71cc5566e062fb5ea39bb483b")
CLOCK_SKEW = timedelta(seconds=300)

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
)

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_HEAD = re.compile(r"^[0-9a-f]{7,40}$")
_EVIDENCE_KEYS = frozenset({
    "artefact_path", "artefact_sha256", "head", "generation"})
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
    return problems


def _evidence_problems(label, evidence, binding,
                       required_text=None):
    """Verify one structured evidence reference against its file."""
    problems = _evidence_shape_problems(label, evidence)
    if problems:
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
    path = evidence["artefact_path"]
    if not os.path.isabs(path):
        path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), path)
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError:
        problems.append(
            "%s artefact missing at %s, shipping refused"
            % (label, evidence["artefact_path"]))
        return problems
    if hashlib.sha256(data).hexdigest() != evidence["artefact_sha256"]:
        problems.append(
            "%s artefact hash does not match file at %s, shipping "
            "refused" % (label, evidence["artefact_path"]))
    if required_text is not None:
        if required_text not in data.decode("utf-8", "replace"):
            problems.append(
                "%s artefact does not carry the exact words it "
                "must prove, shipping refused" % label)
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
                    or not _is_text(job.get("action_date_wat")) \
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
                or not _is_text(feeling.get("containment")):
            problems.append("feeling_lucky containment does not "
                            "record the disabled job, shipping "
                            "refused")

    trust = record.get("trust_boundary")
    if _exact_keys("trust_boundary", trust,
                   {"canonical_record", "canonical_writer",
                    "run_folder_copy", "sync_revert_protection",
                    "environment_or_caller_path_override"},
                   problems):
        joined = " ".join(str(v) for v in trust.values())
        if "hash pinned" not in joined \
                or "coordinator only" not in joined \
                or "hash-checked" not in joined \
                or "re-disable" not in joined \
                or not str(trust.get(
                    "environment_or_caller_path_override", "")
                ).startswith("none in production"):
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
                or not _is_text(procedure.get("reenable_waits_for")):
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


def _lift_problems(record, action, now):
    problems = []
    issued = _parse_time(record.get("issued_at_wat"))
    binding = record.get("lift_binding")
    if not isinstance(binding, dict):
        problems.append("lift binding head and generation missing, "
                        "shipping refused")
        binding = {}
    matrix_binding = record.get("matrix_binding")
    if matrix_binding is None:
        problems.append("matrix binding artefact missing, shipping "
                        "refused")
    else:
        problems += _evidence_problems(
            "matrix binding", matrix_binding, binding)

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
                "issue %s proof" % name, state["proof"], binding)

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
                    row["evidence"], binding)
            if matrix_binding is not None:
                problems += _evidence_problems(
                    "matrix binding row %s" % name, matrix_binding,
                    binding, required_text=name)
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
        if not _is_text(ruling.get("exact_words")):
            problems.append("%s carries no exact Peter words, "
                            "shipping refused" % label)
        problems += _decision_time_problems(
            label, ruling.get("decided_at_wat"), issued, now)
        scope = ruling.get("scope")
        if not isinstance(scope, list) \
                or not all(isinstance(s, str) for s in scope) \
                or name not in scope:
            problems.append(
                "%s scope must be a list of exact strings naming "
                "row %s, shipping refused" % (label, name))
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
                required_text=ruling.get("exact_words")
                if _is_text(ruling.get("exact_words")) else None)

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
                "cron audit evidence", audit["evidence"], binding)

    if record.get("halt_flag_proof") is None:
        problems.append("halt flag proof evidence not recorded, "
                        "shipping refused")
    else:
        problems += _evidence_problems(
            "halt flag proof", record["halt_flag_proof"], binding)

    lift = record.get("lift")
    if not isinstance(lift, dict):
        problems.append("no recorded Peter lift decision")
        return problems
    if lift.get("decided_by") != "Peter Archibong":
        problems.append("lift decision is not recorded as Peter "
                        "Archibong")
    if not _is_text(lift.get("exact_words")):
        problems.append("lift decision carries no exact Peter words")
    problems += _decision_time_problems(
        "lift", lift.get("decided_at_wat"), issued, now)
    scope = lift.get("scope")
    allowed_scopes = set(SHIPPING_ACTIONS) | {"all_shipping"}
    if not isinstance(scope, list) or not scope \
            or not all(isinstance(s, str) for s in scope) \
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
            required_text=lift.get("exact_words")
            if _is_text(lift.get("exact_words")) else None)
    return problems


def _evaluate(action, record, now):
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
            + _lift_problems(record, action, now))
    problems = _lift_problems(record, action, now)
    if problems:
        return False, (["halt record inactive without a lawful "
                        "lift, shipping refused"] + problems)
    return True, ["Peter lift recorded with verified decision "
                  "source, all eight issues closed with verified "
                  "proof, matrix rows proven or ruled with verified "
                  "evidence, cron audit decision and halt flag "
                  "proof verified against artefact hashes, head "
                  "and generation"]


def evaluate_for_tests(action, record, now=None):
    """Explicit test entry for alternate records.

    Shipping callers must never import this. Production uses
    require_allowed() with a hard-coded action and the pinned
    canonical record only.
    """
    now = now or datetime.now(timezone.utc)
    return _evaluate(action, record, now)


def require_allowed(action, now=None):
    """Production guard. Hard-coded action, canonical record only.

    Raises HaltRefusal, returns reasons list. No environment
    override and no caller-supplied record path exists.
    """
    now = now or datetime.now(timezone.utc)
    if action in BOUNDARY_ACTIONS:
        return _evaluate(action, {}, now)[1]
    record = load_canonical_record()
    allowed, reasons = _evaluate(action, record, now)
    if not allowed:
        raise HaltRefusal(reasons)
    return reasons


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--action", required=True)
    parser.add_argument("--now", default=None,
                        help="ISO time with offset, for dry replay")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    now = _parse_time(args.now) if args.now else None
    if args.now and now is None:
        print("HALT GATE: --now unreadable, shipping refused")
        return 3
    try:
        reasons = require_allowed(args.action, now=now)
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
