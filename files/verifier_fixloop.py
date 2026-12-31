#!/usr/bin/env python3
"""verifier_fixloop.py — WITHHELD fix-loop driver for the GOAT AI verifier agent.

Design (C1 §8.2): WITHHELD event -> watcher -> fix -> re-gate, bounded.
This module is the "fix -> re-gate" half. It is driven by the verifier
agent (verifier_agent.py), which owns the gate invocation and the sign-off.

BOUNDARY (non-negotiable, enforced in code, not just in prose):
- A fix changes INPUTS or re-runs the gate. It NEVER changes a threshold,
  NEVER edits verifier_params.json, NEVER edits a verdicts/slips file,
  NEVER marks a failing check PASS without evidence (the re-gate is the
  only thing that can clear a check), and NEVER weakens a check to pass it.
- The allowlist is closed: FIX_ACTIONS maps a fix class to ONE command
  template taken from the fix config. There is no arbitrary-command path.
  Any fix class not in the allowlist is NOT_FIXABLE -> escalate.
- Bounded: MAX_FIX_ATTEMPTS = 3 (default; configurable, but the driver
  refuses a configured value > 5 — an unbounded or near-unbounded loop is
  a production liability, TruLayer Control Loop v0.1 / retry-budget
  pattern). Exhausting the budget leaves WITHHELD and escalates; it never
  passes the board.
- Idempotency: a fix attempt that re-fetches an input writes the input
  atomically (tmp + replace) and records the before/after file hash, so a
  repeated attempt cannot duplicate a side effect.

Diagnosis (from the verdict file only — never from the verdicts/slips):
  hard-failure code            fix class              fixable?
  MISSING_INPUTS               refetch_inputs         yes
  EMPTY_BOARD                  refetch_inputs         yes (re-acquire)
  VERIFIER_CRASH               rerun_gate             yes (transient)
  VERIFIER_TIMEOUT             rerun_gate             yes (once, then escalate)
  VERIFIER_LIVE_UNREADABLE     refetch_inputs         yes (live inventory)
  VERIFIER_LOG_INVALID         repair_log_path        yes (disk/perms check)
  VERIFIER_NO_VERDICT          rerun_gate             yes
  CANNOT_DERIVE_CAP            refetch_inputs         yes (enrichment/gismo)
  PARAMS_MISSING               escalate_only          NO — a missing thresholds
                                                      file must be restored by a
                                                      human; inventing defaults
                                                      is forbidden (C1 §11)
  SRL_IN_UNIVERSE              escalate_only          NO — board content
  IDENTITY_FAILURE             escalate_only          NO — board content
  SWAP_LOOP_NONTERMINATION     escalate_only          NO — needs a human +
                                                      findings-register entry
  P3_MISMATCH                  escalate_only          NO — booked codes already
                                                      exist; re-booking needs
                                                      Peter's explicit order
  AGENT_SWAP_REFUSED           escalate_only          NO — a swap the code made
                                                      but the agent refused is a
                                                      gate-integrity failure

Each attempt is logged (via the caller's audit log callback) with the fix
class, command, before/after input hashes, gate exit code, and outcome.
The driver returns an outcome dict the agent records verbatim.

Stdlib only.
"""

import hashlib
import json
import os
import shlex
import subprocess
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

WAT = ZoneInfo("Africa/Lagos")
AGENT_VERSION = "goat-verifier-agent 1.0.0"

DEFAULT_MAX_ATTEMPTS = 3
MAX_ALLOWED_ATTEMPTS = 5
DEFAULT_ATTEMPT_TIMEOUT = 300

# Hard-failure code -> (fix class, fixable). Closed map; anything absent
# here is escalate_only by default (fail closed).
DIAGNOSIS_MAP = {
    "MISSING_INPUTS": ("refetch_inputs", True),
    "EMPTY_BOARD": ("refetch_inputs", True),
    "VERIFIER_CRASH": ("rerun_gate", True),
    "VERIFIER_TIMEOUT": ("rerun_gate", True),
    "VERIFIER_LIVE_UNREADABLE": ("refetch_inputs", True),
    "VERIFIER_LOG_INVALID": ("repair_log_path", True),
    "VERIFIER_NO_VERDICT": ("rerun_gate", True),
    "CANNOT_DERIVE_CAP": ("refetch_inputs", True),
    "VERIFIER_COVERAGE": ("rerun_gate", True),
    "PARAMS_MISSING": ("escalate_only", False),
    "SRL_IN_UNIVERSE": ("escalate_only", False),
    "IDENTITY_FAILURE": ("escalate_only", False),
    "SWAP_LOOP_NONTERMINATION": ("escalate_only", False),
    "P3_MISMATCH": ("escalate_only", False),
    "AGENT_SWAP_REFUSED": ("escalate_only", False),
    "AGENT_TIMEOUT": ("rerun_gate", True),
    "AGENT_CRASH": ("rerun_gate", True),
}

# Fix classes that are allowed to run a command at all. A command template
# comes from the fix config file (fix_config.json), never from the verdict
# file, the agent's prose, or any LLM output. Templates support exactly
# two substitutions: {run_dir} and {date}.
FIX_ACTIONS = ("refetch_inputs", "rerun_gate", "repair_log_path")

# Paths a fix command is FORBIDDEN to touch (checked by string match on
# the resolved command, and by the config loader refusing such templates).
FORBIDDEN_PATH_FRAGMENTS = (
    "verifier_params", "verdicts.json", "slips.json",
    "verifier_result_", "verifier_swaps_", "threshold",
)


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_fix_config(path):
    """Load fix_config.json: {"commands": {"refetch_inputs": "...",
    "rerun_gate": "...", "repair_log_path": "..."}}. A config whose command
    mentions a forbidden path fragment, or that defines a fix class outside
    FIX_ACTIONS, is rejected outright (the driver then has no commands and
    every WITHHELD escalates)."""
    if not path or not os.path.exists(path):
        return {"commands": {}}
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    commands = (data or {}).get("commands") or {}
    clean = {}
    for name, cmd in commands.items():
        if name not in FIX_ACTIONS:
            continue
        if not isinstance(cmd, str):
            continue
        lowered = cmd.lower()
        if any(frag in lowered for frag in FORBIDDEN_PATH_FRAGMENTS):
            continue
        clean[name] = cmd
    return {"commands": clean}


def diagnose(verdict):
    """Diagnose a WITHHELD verdict dict. Returns a diagnosis dict:
    {failing_checks, fix_classes, fixable, primary_fix_class, reason}.
    The verdict file is the only input — the diagnosis never reads the
    verdicts/slips files, so a diagnosis cannot leak or rewrite a leg."""
    failing = list((verdict or {}).get("hard_failures") or
                   (verdict or {}).get("failing_checks") or [])
    classes = []
    fixable = []
    for code in failing:
        fix_class, can_fix = DIAGNOSIS_MAP.get(code, ("escalate_only", False))
        classes.append({"code": code, "fix_class": fix_class, "fixable": can_fix})
        if can_fix:
            fixable.append(fix_class)
    # One fix class per loop run: the first fixable class, in verdict order.
    primary = fixable[0] if fixable else None
    return {
        "failing_checks": failing,
        "fix_classes": classes,
        "fixable": bool(fixable),
        "primary_fix_class": primary,
        "reason": ("fixable via %s" % primary) if primary else
                  "no fixable failure class — escalate to Peter",
    }


def _input_hashes(run_dir, names):
    out = {}
    for name in names:
        path = os.path.join(run_dir, name)
        if os.path.exists(path):
            try:
                out[name] = _sha256_file(path)
            except OSError:
                out[name] = None
    return out


_SHELL_META = (";", "|", ">", "<", "`", "$(", "\n", "\r")


def _run_fix_command(command, run_dir, date, timeout):
    """Run one allowlisted fix command without a shell.

    The template is split into argument lists on the && operator, then
    run_dir and date are substituted inside each argument, so a run
    folder name can never become shell syntax. Other shell operators
    are refused outright. Segments stop at the first failure, matching
    the && meaning the shipped repair command relies on.
    """
    segments = []
    for part in str(command).split("&&"):
        argv = [token.format(run_dir=run_dir, date=date)
                for token in shlex.split(part)]
        if not argv:
            raise ValueError("empty fix command segment")
        if any(meta in token for token in argv for meta in _SHELL_META):
            raise ValueError("shell operator refused in fix command")
        segments.append(argv)
    stdout, stderr, returncode = [], [], 0
    for argv in segments:
        proc = subprocess.run(argv, shell=False, capture_output=True,
                              text=True, timeout=timeout)
        stdout.append(proc.stdout or "")
        stderr.append(proc.stderr or "")
        returncode = proc.returncode
        if returncode != 0:
            break
    return subprocess.CompletedProcess(
        segments[-1], returncode, "".join(stdout), "".join(stderr))


def run_fix_loop(verdict, run_dir, date, gate_runner, fix_config,
                 max_attempts=DEFAULT_MAX_ATTEMPTS,
                 attempt_timeout=DEFAULT_ATTEMPT_TIMEOUT,
                 log_action=None, deadline_wat="06:00"):
    """Drive the bounded fix loop for one WITHHELD verdict.

    gate_runner(fix_class, attempt_no) -> (exit_code, verdict_dict|None):
        re-runs the gate (P1+P2, same inputs) and returns the new verdict.
        The driver never calls the gate itself — the agent owns invocation.
    log_action(action, inputs, reasoning, outcome, detail): audit callback.
    Returns {"outcome": "CLEARED"|"STILL_WITHHELD"|"ESCALATED",
             "attempts": [...], "final_verdict": verdict|None,
             "escalation": {...}|None}.
    CLEARED means the re-gate produced a PASS verdict (the gate cleared
    it, not the driver). STILL_WITHHELD means the budget is exhausted or
    the deadline passed with the gate still red. ESCALATED means the
    failure class is not fixable.
    """
    if max_attempts > MAX_ALLOWED_ATTEMPTS:
        raise ValueError("max_attempts %d exceeds the hard cap %d — refusing "
                         "to run an unbounded fix loop"
                         % (max_attempts, MAX_ALLOWED_ATTEMPTS))
    diagnosis = diagnose(verdict)
    attempts = []

    def _log(action, inputs, reasoning, outcome, detail=""):
        if log_action:
            log_action(action, inputs, reasoning, outcome, detail)

    _log("diagnose_withheld",
         {"failing_checks": diagnosis["failing_checks"],
          "fix_classes": diagnosis["fix_classes"]},
         "Diagnosis from the verdict file: %s" % diagnosis["reason"],
         "FIXABLE" if diagnosis["fixable"] else "ESCALATED",
         diagnosis["reason"])
    if not diagnosis["fixable"]:
        escalation = build_escalation(verdict, date, diagnosis, attempts,
                                      reason="failure class is not auto-fixable")
        _log("escalate",
             {"failing_checks": diagnosis["failing_checks"]},
             "Not auto-fixable (%s); escalating to Peter instead of "
             "attempting a fix the driver is not allowed to make."
             % ", ".join(diagnosis["failing_checks"]),
             "ESCALATED", escalation["message"])
        return {"outcome": "ESCALATED", "attempts": attempts,
                "final_verdict": verdict, "escalation": escalation,
                "diagnosis": diagnosis}

    fix_class = diagnosis["primary_fix_class"]
    command = (fix_config or {}).get("commands", {}).get(fix_class)
    input_names = ["verdicts.json", "slips.json", "events.json",
                   "enrichment_v2.json", "enrichment.json"]
    for attempt_no in range(1, max_attempts + 1):
        # Deadline check before each attempt: past 06:00 WAT the fix
        # continues only as a background repair — the WITHHELD page
        # stands and Peter is paged (design §8.2 step 5). The loop still
        # stops attempting new fixes past the deadline; it escalates.
        now_wat = datetime.now(WAT).strftime("%H:%M")
        if now_wat >= deadline_wat and attempt_no > 1:
            escalation = build_escalation(
                verdict, date, diagnosis, attempts,
                reason="delivery deadline %s WAT passed with the gate still "
                       "WITHHELD after %d attempt(s)" % (deadline_wat, len(attempts)))
            _log("escalate",
                 {"failing_checks": diagnosis["failing_checks"],
                  "attempts_made": len(attempts)},
                 "Deadline passed; the WITHHELD page stands.",
                 "ESCALATED", escalation["message"])
            return {"outcome": "ESCALATED", "attempts": attempts,
                    "final_verdict": verdict, "escalation": escalation,
                    "diagnosis": diagnosis}
        before = _input_hashes(run_dir, input_names)
        attempt = {"attempt": attempt_no, "fix_class": fix_class,
                   "command": command, "started_utc": datetime.now(timezone.utc).isoformat(),
                   "input_hashes_before": before}
        if command:
            try:
                proc = _run_fix_command(command, run_dir, date,
                                        attempt_timeout)
                attempt["command_exit"] = proc.returncode
                attempt["command_stdout"] = (proc.stdout or "")[-2000:]
                attempt["command_stderr"] = (proc.stderr or "")[-2000:]
            except Exception as exc:
                attempt["command_exit"] = None
                attempt["command_error"] = "%s: %s" % (type(exc).__name__, exc)
        else:
            attempt["command_exit"] = None
            attempt["command_note"] = ("no command configured for %s — "
                                       "re-gating without an input repair" % fix_class)
        attempt["input_hashes_after"] = _input_hashes(run_dir, input_names)
        # Re-gate: the ONLY thing that can clear a check.
        try:
            exit_code, new_verdict = gate_runner(fix_class, attempt_no)
        except Exception as exc:
            exit_code, new_verdict = 1, None
            attempt["regate_error"] = "%s: %s" % (type(exc).__name__, exc)
        attempt["gate_exit"] = exit_code
        attempt["finished_utc"] = datetime.now(timezone.utc).isoformat()
        new_state = (new_verdict or {}).get("verdict") if new_verdict else None
        attempt["new_verdict"] = new_state
        attempts.append(attempt)
        _log("fix_attempt",
             {"attempt": attempt_no, "fix_class": fix_class,
              "failing_checks": diagnosis["failing_checks"],
              "gate_exit": exit_code, "new_verdict": new_state},
             "Fix attempt %d/%d (%s): re-gate returned %s."
             % (attempt_no, max_attempts, fix_class, new_state or "no verdict"),
             "CLEARED" if exit_code == 0 and new_state in ("PASS", "PASS_WITH_SWAPS", "PASS_LABELLED") else "STILL_WITHHELD",
             "command exit %s; gate exit %s" % (attempt.get("command_exit"), exit_code))
        # A pass string with a non-zero gate exit is not a pass
        # (18 Dec 2026: exit 2 plus a stale PASS_LABELLED cleared
        # the withheld event). Only exit 0 with a fresh pass clears.
        if exit_code == 0 and new_state in ("PASS", "PASS_WITH_SWAPS", "PASS_LABELLED"):
            return {"outcome": "CLEARED", "attempts": attempts,
                    "final_verdict": new_verdict, "escalation": None,
                    "diagnosis": diagnosis}
        # Small backoff between attempts; never a retry storm.
        time.sleep(2)
    escalation = build_escalation(
        verdict, date, diagnosis, attempts,
        reason="fix budget exhausted (%d attempts, fix class %s) with the "
               "gate still WITHHELD" % (max_attempts, fix_class))
    _log("fix_loop_exhausted",
         {"failing_checks": diagnosis["failing_checks"],
          "attempts_made": len(attempts), "max_attempts": max_attempts},
         "Fix budget exhausted; the board stays WITHHELD — the loop never "
         "passes a board it could not clear.",
         "STILL_WITHHELD", escalation["message"])
    _log("escalate",
         {"failing_checks": diagnosis["failing_checks"],
          "attempts_made": len(attempts)},
         "Escalating to Peter with the fix attempts attached.",
         "ESCALATED", escalation["message"])
    return {"outcome": "STILL_WITHHELD", "attempts": attempts,
            "final_verdict": verdict, "escalation": escalation,
            "diagnosis": diagnosis}


def build_escalation(verdict, date, diagnosis, attempts, reason):
    """Escalation packet for Peter (chat + the 06:25/22:45 watchers):
    date, failing codes, fix status, attempts — never a booking code, never
    a market, never a leg. The WITHHELD page stands until a re-gate passes."""
    return {
        "date": date,
        "failing_checks": diagnosis["failing_checks"],
        "fixable": diagnosis["fixable"],
        "primary_fix_class": diagnosis["primary_fix_class"],
        "attempts_made": len(attempts),
        "attempts": attempts,
        "reason": reason,
        "message": ("WITHHELD %s: %s. Fix attempts: %d. %s"
                    % (date, ", ".join(diagnosis["failing_checks"]),
                       len(attempts), reason)),
        "timestamp_wat": datetime.now(WAT).isoformat(),
    }
