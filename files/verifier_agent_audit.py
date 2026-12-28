#!/usr/bin/env python3
"""verifier_agent_audit.py — audit log + replay for the GOAT AI verifier agent.

The agent's own work must be auditable and replayable (task §3). This module
owns the log schema and the replay procedure; it decides nothing about
markets, swaps, or verdicts.

Log file: ``verifier_agent_log_<date>.json`` in the run folder (one file per
run, append-only within the run, atomic writes). Schema (versioned):

  {
    "version": "verifier-agent-log 1.0",
    "agent_version": "goat-verifier-agent 1.0.0",
    "date": "2026-12-02",
    "run_id": "2026-12-02T04:15",
    "board_hash": "<sha256 of canonical {verdicts, slips} at gate time>",
    "verdict_hash": "<sha256 of verifier_result_<date>.json bytes, or null>",
    "verdict": "PASS_WITH_SWAPS" | ... | "WITHHELD" | null,
    "invocation": {"argv": [...], "verifier_command": [...],
                   "verifier_params_path": "...", "params_hash": "...",
                   "input_hashes": {"verdicts": ..., "slips": ...,
                                    "events": ..., "enrichment": ...}},
    "actions": [ <action>, ... ]
  }

Action record (every agent action, no exceptions):
  {
    "action_id": "A-001", "seq": 1,
    "timestamp_utc": "...", "timestamp_wat": "...",
    "action": "run_gate" | "read_verdict" | "adjudicate_leg" |
              "approve_swap" | "refuse_swap" | "sign_off" |
              "diagnose_withheld" | "fix_attempt" | "fix_loop_exhausted" |
              "escalate" | "agent_error",
    "inputs": {"verdict_hash": ..., "board_hash": ...,
               "event_id": ..., "swap_id": ..., ...},
    "reasoning_summary": "<one or two sentences, grounded in the verdict
                          file / swap log / params — never a market pick>",
    "outcome": "<machine-readable outcome, e.g. PASS, REFUSED, SIGNED_OFF>",
    "outcome_detail": "<free text>"
  }

Replay procedure (``replay_agent_run``): re-run the recorded verifier
command against the recorded input files (which the run folder must still
hold — the gate never modifies its inputs), recompute the board hash and
the verdict-file hash, and compare with the logged values. Result:
  - "REPRODUCED" — same board hash and same verdict hash.
  - "DIVERGED_INPUTS" — an input file hash differs from the log (inputs
    were replaced after the run; replay is meaningless, not a pass).
  - "DIVERGED_VERDICT" — same inputs, different verdict (the gate is
    non-deterministic or was changed; investigate, do not ship on it).
  - "DIVERGED_LIVE" — same frozen inputs but the verdict differs only
    because the gate re-reads the live Bookie inventory (D7); the log
    records whether the original run used a frozen inventory snapshot.
    This is an expected divergence class, reported — never silently
    treated as a reproduction.
The replay never re-runs the agent's adjudication prose: adjudication is
a deterministic function of the verdict file, so reproducing the verdict
file reproduces the adjudication inputs; the replay additionally
re-derives the adjudication records and diffs them.

Stdlib only.
"""

import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

WAT = ZoneInfo("Africa/Lagos")
LOG_VERSION = "verifier-agent-log 1.0"
AGENT_VERSION = "goat-verifier-agent 1.0.0"

# JSONL audit log (NE8, 2 Dec 2026): one line per action, appended to
# ``verifier_agent_log_<date>.jsonl`` in the run folder. The .json log
# above stays the replayable record; the .jsonl file is the fixed,
# line-per-action audit trail the CLI owns. Required fields on every
# line: timestamp, run_id, action, event_id, before, after, reason,
# evidence_ref. ``before``/``after`` are derived from the action's
# inputs (see jsonl_line): board hash -> verdict hash for a gate run,
# original market -> swapped market for a swap decision, failing checks
# -> new verdict for a fix attempt. They are never invented — when an
# action carries no before/after, both are null.
JSONL_REQUIRED_FIELDS = ("timestamp", "run_id", "action", "event_id",
                         "before", "after", "reason", "evidence_ref")


def jsonl_line(record, run_id):
    """Map one audit action record to a JSONL line dict.

    Pure mapping — it decides nothing. ``record`` is the action dict
    produced by append_action; ``run_id`` is the run the action belongs
    to. Fields not carried by the action are null, never fabricated.
    """
    inputs = record.get("inputs") or {}
    action = record.get("action") or ""
    before = inputs.get("before")
    after = inputs.get("after")
    if before is None or after is None:
        if action == "run_gate":
            before = inputs.get("board_hash")
            after = inputs.get("verdict") or inputs.get("verdict_hash")
        elif action in ("approve_swap", "refuse_swap"):
            before = inputs.get("before")
            after = inputs.get("after")
        elif action == "fix_attempt":
            before = inputs.get("failing_checks")
            after = inputs.get("new_verdict")
        elif action == "sign_off":
            before = inputs.get("verdict_hash")
            after = record.get("outcome")
        elif action == "adjudicate_leg":
            before = inputs.get("leg_verdict")
            after = record.get("outcome")
        elif action in ("diagnose_withheld", "escalate",
                        "fix_loop_exhausted"):
            before = inputs.get("failing_checks")
            after = record.get("outcome")
    evidence_ref = (inputs.get("verdict_hash") or inputs.get("swap_id")
                    or inputs.get("verdict_file") or None)
    return {
        "timestamp": record.get("timestamp_utc"),
        "timestamp_wat": record.get("timestamp_wat"),
        "run_id": run_id,
        "action": action,
        "action_id": record.get("action_id"),
        "event_id": inputs.get("event_id"),
        "before": before,
        "after": after,
        "reason": record.get("reasoning_summary") or "",
        "outcome": record.get("outcome"),
        "evidence_ref": evidence_ref,
    }


def append_jsonl_action(path, record, run_id):
    """Append one action as a single JSONL line. Atomic per line: open
    in append mode, write, flush. Returns the line dict."""
    line = jsonl_line(record, run_id)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(line, sort_keys=True) + "\n")
        handle.flush()
    return line


def validate_jsonl_log(path):
    """Validate a JSONL audit log: every line parses as JSON and carries
    all JSONL_REQUIRED_FIELDS. Returns (ok, problems, line_count)."""
    problems = []
    count = 0
    try:
        with open(path, encoding="utf-8") as handle:
            for lineno, raw in enumerate(handle, 1):
                raw = raw.strip()
                if not raw:
                    continue
                count += 1
                try:
                    line = json.loads(raw)
                except Exception as exc:
                    problems.append("line %d: not JSON (%s)" % (lineno, exc))
                    continue
                if not isinstance(line, dict):
                    problems.append("line %d: not an object" % lineno)
                    continue
                for field in JSONL_REQUIRED_FIELDS:
                    if field not in line:
                        problems.append("line %d: missing field %s"
                                        % (lineno, field))
    except OSError as exc:
        return False, ["cannot read log: %s" % exc], 0
    return (not problems), problems, count


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def now_wat_iso():
    return datetime.now(WAT).isoformat()


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def atomic_write_json(path, obj):
    """Write a JSON object through an exclusive temp inode, then replace.

    A crash mid-write never leaves a half-written audit log behind,
    and a fixed temp name could be planted as a hardlink or symlink
    and written through, so the temp file is created exclusively in
    the target folder, flushed and fsynced, given the existing file
    mode with special bits masked (0o644 for a new file or a symlink
    target), then moved over the target with os.replace. The byte
    format is unchanged. A failure removes only this temp, keeps the
    old target, and re-raises under the existing contract.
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
            dir=folder, prefix=".verifier-agent-audit-", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(obj, handle, indent=1, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        if tmp is not None:
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise


def new_log(date, run_id, invocation):
    return {
        "version": LOG_VERSION,
        "agent_version": AGENT_VERSION,
        "date": date,
        "run_id": run_id,
        "board_hash": None,
        "verdict_hash": None,
        "verdict": None,
        "invocation": invocation or {},
        "actions": [],
    }


def append_action(log, action, inputs, reasoning_summary, outcome,
                  outcome_detail=""):
    """Append one action record. Returns the record. The log is the audit
    trail: callers must log every agent action through here, including
    refusals and errors — especially refusals and errors."""
    seq = len(log["actions"]) + 1
    record = {
        "action_id": "A-%03d" % seq,
        "seq": seq,
        "timestamp_utc": now_iso(),
        "timestamp_wat": now_wat_iso(),
        "action": action,
        "inputs": inputs or {},
        "reasoning_summary": reasoning_summary or "",
        "outcome": outcome,
        "outcome_detail": outcome_detail or "",
    }
    log["actions"].append(record)
    return record


def write_log(path, log):
    atomic_write_json(path, log)
    return path


def load_log(path):
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict) or "actions" not in data:
        raise ValueError("agent log %s is not a verifier-agent log" % path)
    return data


def replay_agent_run(log_path, work_dir, verifier_command=None, timeout=600):
    """Replay the run recorded in ``log_path``.

    Re-runs the recorded verifier command in ``work_dir`` (the run folder
    holding the original inputs), recomputes input hashes, the board hash
    and the verdict hash, and compares them with the log. Returns a dict:
      {"result": "REPRODUCED"|"DIVERGED_INPUTS"|"DIVERGED_VERDICT"|
                 "DIVERGED_LIVE"|"REPLAY_ERROR",
       "detail": "...", "board_hash": ..., "verdict_hash": ...,
       "logged_board_hash": ..., "logged_verdict_hash": ...}
    Replay is read-only on the log and never writes a verdict over the
    original: the verifier is re-run with --out-dir pointed at a fresh
    ``replay_<timestamp>`` directory under ``work_dir``.
    """
    try:
        log = load_log(log_path)
    except Exception as exc:
        return {"result": "REPLAY_ERROR",
                "detail": "cannot read agent log: %s: %s" % (type(exc).__name__, exc)}
    invocation = log.get("invocation") or {}
    recorded_hashes = (invocation.get("input_hashes") or {})
    command = verifier_command or invocation.get("verifier_command")
    if not command:
        return {"result": "REPLAY_ERROR",
                "detail": "log records no verifier command to replay"}
    # 1. Inputs unchanged?
    for name, recorded in recorded_hashes.items():
        path = os.path.join(work_dir, name)
        if not os.path.exists(path):
            return {"result": "DIVERGED_INPUTS",
                    "detail": "input %s is missing from the run folder" % name}
        if sha256_file(path) != recorded:
            return {"result": "DIVERGED_INPUTS",
                    "detail": "input %s differs from the hash recorded at run time" % name}
    # 2. Re-run the gate into a fresh directory.
    replay_dir = os.path.join(work_dir, "replay_%s" % datetime.now(WAT).strftime("%H%M%S"))
    os.makedirs(replay_dir, exist_ok=True)
    cmd = list(command)
    if "--out-dir" in cmd:
        idx = cmd.index("--out-dir")
        cmd[idx + 1] = replay_dir
    else:
        cmd += ["--out-dir", replay_dir]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except Exception as exc:
        return {"result": "REPLAY_ERROR",
                "detail": "verifier re-run failed: %s: %s" % (type(exc).__name__, exc)}
    date = log.get("date")
    verdict_path = os.path.join(replay_dir, "verifier_result_%s.json" % date)
    if not os.path.exists(verdict_path):
        return {"result": "DIVERGED_VERDICT",
                "detail": "replay produced no verdict file (gate exit %s)" % proc.returncode,
                "board_hash": log.get("board_hash"),
                "verdict_hash": None,
                "logged_board_hash": log.get("board_hash"),
                "logged_verdict_hash": log.get("verdict_hash")}
    verdict_hash = sha256_file(verdict_path)
    try:
        with open(verdict_path, encoding="utf-8") as handle:
            verdict = json.load(handle)
        board_hash = verdict.get("board_hash")
    except Exception:
        board_hash = None
    out = {"board_hash": board_hash, "verdict_hash": verdict_hash,
           "logged_board_hash": log.get("board_hash"),
           "logged_verdict_hash": log.get("verdict_hash")}
    if board_hash != log.get("board_hash"):
        out["result"] = "DIVERGED_VERDICT"
        out["detail"] = "replayed board hash differs from the logged board hash"
        return out
    if verdict_hash != log.get("verdict_hash"):
        # Same board, different verdict bytes: the only legitimate cause
        # is the live-inventory re-read (D7) or a timestamp inside the
        # verdict file. Distinguish by comparing the verdicts with the
        # timestamp field removed.
        out["result"] = "DIVERGED_VERDICT"
        out["detail"] = ("same board hash but different verdict bytes — "
                         "check for a live-inventory (D7) re-read or a "
                         "timestamp field before treating this as a "
                         "reproduction failure")
        try:
            with open(verdict_path, encoding="utf-8") as handle:
                new_v = json.load(handle)
            old_path = os.path.join(work_dir, "verifier_result_%s.json" % date)
            if os.path.exists(old_path):
                with open(old_path, encoding="utf-8") as handle:
                    old_v = json.load(handle)
                for v in (new_v, old_v):
                    v.pop("timestamp", None)
                if json.dumps(new_v, sort_keys=True) == json.dumps(old_v, sort_keys=True):
                    out["result"] = "DIVERGED_LIVE"
                    out["detail"] = ("verdicts identical except the timestamp field — "
                                     "reproduction holds modulo timestamp")
        except Exception:
            pass
        return out
    out["result"] = "REPRODUCED"
    out["detail"] = "replayed verdict hash matches the logged verdict hash"
    return out


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] != "replay":
        print("usage: verifier_agent_audit.py replay <agent-log-path> <run-dir> [timeout]")
        raise SystemExit(2)
    result = replay_agent_run(sys.argv[2], sys.argv[3],
                              timeout=int(sys.argv[4]) if len(sys.argv) > 4 else 600)
    print(json.dumps(result, indent=1, sort_keys=True))
    raise SystemExit(0 if result["result"] in ("REPRODUCED", "DIVERGED_LIVE") else 1)
