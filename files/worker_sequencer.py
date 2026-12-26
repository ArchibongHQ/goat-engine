#!/usr/bin/env python3
"""Worker sequencer (GOAT v2 Phase 1 slice 8, Servy worker).

Named steps in dependency order, run lock with owner and lease,
atomic state, heartbeat verdict, rerun once, bounded restart.
Fail closed: gate failure or missing QC is WITHHELD, never a pass,
never a fallback board. No unbounded restart shape lives here.
"""
import argparse
import fcntl
import hashlib
import json
import os
import re
import secrets
import sys
from datetime import datetime, timedelta, timezone

WAT = timezone(timedelta(hours=1))
BACKOFF_SECONDS = (5, 15, 45, 120, 300)
RESTART_CAP = 5
RESTART_WINDOW_SECONDS = 1800
CLEAN_RUN_RESET_SECONDS = 1800
EXIT_LOCK_HELD = 3
EXIT_WITHHELD = 4
EXIT_CORRUPT_STATE = 5
EXIT_STALE_BUILD = 6


class CorruptState(Exception):
    """A state file that cannot be read. Named fault, never fresh start."""


class LockHeld(Exception):
    def __init__(self, owner):
        super().__init__("run lock held by %s" % owner)
        self.owner = owner


def now_wat(now=None):
    return now or datetime.now(WAT)


def config_hash(config):
    blob = json.dumps(config, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()


def atomic_write_json(path, data):
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    tmp = "%s.tmp.%d" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, sort_keys=True)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)
    try:
        fd = os.open(folder, os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        pass


def read_json(path, default=None):
    if not os.path.exists(path):
        return default
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (ValueError, OSError, RecursionError) as exc:
        raise CorruptState("corrupt state file %s: %s" % (path, exc))


def update_json_locked(path, mutate, default=None):
    """Read, change, write under a short file lock. No lost keys."""
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    lock_path = path + ".flock"
    with open(lock_path, "a+") as lock_fh:
        fcntl.flock(lock_fh, fcntl.LOCK_EX)
        data = read_json(path, default if default is not None else {})
        data = mutate(data)
        atomic_write_json(path, data)
        return data


class RunLock:
    def __init__(self, state_dir, run_date, lease_seconds=600, now=None,
                 token=None):
        self.path = os.path.join(state_dir, "run.lock")
        self.run_date = run_date
        self.lease_seconds = lease_seconds
        self.now = now
        self.token = token or secrets.token_hex(8)
        self.took_over_from = None

    def acquire(self):
        os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        now = now_wat(self.now)
        existing = read_json(self.path, None)
        if existing:
            expiry = datetime.fromisoformat(existing["lease_expiry_wat"])
            if expiry > now:
                raise LockHeld(existing.get("owner", "unknown"))
            self.took_over_from = existing.get("owner")
        payload = {
            "owner": self.token, "pid": os.getpid(),
            "host": os.uname().nodename, "run_date": self.run_date,
            "started_wat": now.isoformat(),
            "lease_expiry_wat": (now + timedelta(
                seconds=self.lease_seconds)).isoformat(),
            "took_over_from": self.took_over_from,
        }
        # Create-if-absent when free; atomic replace only on takeover
        # of an expired lease, after recording the old owner above.
        if existing is None:
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                raise LockHeld("racing owner")
            with os.fdopen(fd, "w") as fh:
                json.dump(payload, fh, sort_keys=True)
        else:
            atomic_write_json(self.path, payload)
        return payload

    def renew(self, now=None):
        current = read_json(self.path, None)
        if not current or current.get("owner") != self.token:
            raise LockHeld("lease lost")
        moment = now_wat(now)
        current["lease_expiry_wat"] = (moment + timedelta(
            seconds=self.lease_seconds)).isoformat()
        atomic_write_json(self.path, current)

    def release(self):
        current = read_json(self.path, None)
        if current and current.get("owner") == self.token:
            os.unlink(self.path)
            return True
        return False


class Step:
    def __init__(self, name, func, depends_on=(), timeout_seconds=600,
                 idempotent=True, delivery_path=False):
        self.name = name
        self.func = func
        self.depends_on = tuple(depends_on)
        self.timeout_seconds = timeout_seconds
        self.idempotent = idempotent
        self.delivery_path = delivery_path


def order_steps(steps):
    by_name = {}
    for step in steps:
        if step.name in by_name:
            raise ValueError("duplicate step %s" % step.name)
        by_name[step.name] = step
    ordered, seen, visiting = [], set(), set()

    def visit(step):
        if step.name in seen:
            return
        if step.name in visiting:
            raise ValueError("step cycle at %s" % step.name)
        visiting.add(step.name)
        for dep in step.depends_on:
            if dep not in by_name:
                raise ValueError("step %s needs missing %s" % (step.name, dep))
            visit(by_name[dep])
        visiting.discard(step.name)
        seen.add(step.name)
        ordered.append(step)

    for step in steps:
        visit(step)
    # Gate before booking is structural, not prose.
    names = [s.name for s in ordered]
    if "book" in names:
        if "gate" not in names or names.index("gate") > names.index("book"):
            raise ValueError("book step requires gate before it")
    return ordered


def startup_dump(config, steps, build_hash, recorded_release_hash=None):
    dump = {
        "config_hash": config_hash(config),
        "timezone": config.get("timezone", "Africa/Lagos"),
        "steps": [s.name for s in order_steps(steps)],
        "build_hash": build_hash,
    }
    if recorded_release_hash and build_hash != recorded_release_hash:
        raise CorruptState(
            "stale build: hash %s does not match recorded release %s; "
            "refusing to run" % (build_hash, recorded_release_hash))
    return dump


def heartbeat_verdict(ledger_receipt_hash, board_hash, withheld_delivered):
    if ledger_receipt_hash and board_hash and \
            ledger_receipt_hash == board_hash:
        return "delivered"
    if withheld_delivered:
        return "withheld"
    return "missing"


class RerunGuard:
    """Rerun once per run date (D34A). Never rerun until delivered."""

    def __init__(self, state_dir):
        self.path = os.path.join(state_dir, "rerun-state.json")

    def claim(self, run_date):
        claimed = []

        def mutate(state):
            if state.get(run_date, 0) >= 1:
                claimed.append(False)
                return state
            state[run_date] = state.get(run_date, 0) + 1
            claimed.append(True)
            return state

        update_json_locked(self.path, mutate, {})
        return claimed[0]


class AlertDedupe:
    def __init__(self, state_dir):
        self.path = os.path.join(state_dir, "alert-dedupe.json")

    def _key(self, run_date, problem):
        return "%s:%s" % (run_date, problem)

    def peek(self, run_date, problem):
        """True if an alert may be sent. Marks nothing.

        A failed send must stay retryable, so the sent mark is
        written only by mark_sent after a delivery receipt.
        """
        state = read_json(self.path, {})
        return not state.get(self._key(run_date, problem),
                             {}).get("sent")

    def mark_sent(self, run_date, problem):
        key = self._key(run_date, problem)

        def mutate(state):
            entry = state.get(key, {"count": 0, "sent": False,
                                    "healed_sent": False})
            entry["count"] += 1
            entry["sent"] = True
            state[key] = entry
            return state

        update_json_locked(self.path, mutate, {})

    def should_send(self, run_date, problem):
        if not self.peek(run_date, problem):
            return False
        self.mark_sent(run_date, problem)
        return True

    def healed_note(self, run_date, problem):
        key = self._key(run_date, problem)
        result = []

        def mutate(state):
            entry = state.get(key)
            if not entry or entry.get("healed_sent"):
                result.append(False)
                return state
            entry["healed_sent"] = True
            state[key] = entry
            result.append(True)
            return state

        update_json_locked(self.path, mutate, {})
        return result[0]


class BoundedRestart:
    """Backoff 5, 15, 45, 120, 300 then stop. Cap 5 in 30 minutes."""

    def __init__(self):
        self.crashes = []

    def record_crash(self, at_seconds, clean_run_seconds=0):
        if clean_run_seconds >= CLEAN_RUN_RESET_SECONDS:
            self.crashes = []
        self.crashes = [t for t in self.crashes
                        if at_seconds - t < RESTART_WINDOW_SECONDS]
        if len(self.crashes) >= RESTART_CAP:
            return {"action": "stop", "page": True,
                    "reason": "restart cap %d in %ds reached"
                              % (RESTART_CAP, RESTART_WINDOW_SECONDS)}
        delay = BACKOFF_SECONDS[len(self.crashes)]
        self.crashes.append(at_seconds)
        return {"action": "restart", "delay_seconds": delay, "page": False}


def run_chain(steps, state_dir, run_date, config=None, qc_path=None,
              ledger_codes_minted=None, now=None):
    """Run steps once under the lock. Returns (exit_code, heartbeat)."""
    config = config or {}
    ordered = order_steps(steps)
    lock = RunLock(state_dir, run_date, now=now)
    heartbeat = {
        "run_date": run_date, "verdict": "missing", "steps": {},
        "config_hash": config_hash(config),
        "timezone": config.get("timezone", "Africa/Lagos"),
        "written_wat": now_wat(now).isoformat(),
    }
    try:
        lock.acquire()
    except LockHeld as exc:
        heartbeat["verdict"] = "missing"
        heartbeat["fault"] = "lock held by %s" % exc.owner
        return EXIT_LOCK_HELD, heartbeat
    state_path = os.path.join(state_dir, "run-state.json")
    try:
        run_state = read_json(state_path, {})
        done = run_state.get(run_date, {})
        if qc_path is not None and not os.path.exists(qc_path):
            heartbeat["verdict"] = "withheld"
            heartbeat["fault"] = "missing QC file: WITHHELD, never a pass"
            atomic_write_json(os.path.join(state_dir, "heartbeat.json"),
                              heartbeat)
            return EXIT_WITHHELD, heartbeat
        for step in ordered:
            prior = done.get(step.name, {})
            if prior.get("exit_code") == 0:
                heartbeat["steps"][step.name] = "already done, skipped"
                continue
            if not step.idempotent and prior.get("attempts", 0) >= 1:
                if ledger_codes_minted is None or ledger_codes_minted > 0:
                    heartbeat["verdict"] = "withheld"
                    heartbeat["fault"] = (
                        "non-idempotent step %s already attempted and "
                        "ledger does not prove zero codes minted"
                        % step.name)
                    atomic_write_json(
                        os.path.join(state_dir, "heartbeat.json"), heartbeat)
                    return EXIT_WITHHELD, heartbeat
            attempts = prior.get("attempts", 0) + 1
            try:
                code = step.func()
            except Exception as exc:  # named fault, fail closed
                code = 1
                heartbeat["fault"] = "step %s raised %s" % (
                    step.name, type(exc).__name__)
            done[step.name] = {"attempts": attempts, "exit_code": code}
            run_state[run_date] = done
            atomic_write_json(state_path, run_state)
            heartbeat["steps"][step.name] = "pass" if code == 0 else "fail"
            if code != 0:
                if step.name == "gate" or step.delivery_path:
                    heartbeat["verdict"] = "withheld"
                    heartbeat.setdefault(
                        "fault", "step %s failed: WITHHELD" % step.name)
                    atomic_write_json(
                        os.path.join(state_dir, "heartbeat.json"), heartbeat)
                    return EXIT_WITHHELD, heartbeat
                heartbeat["fault"] = "step %s failed" % step.name
                atomic_write_json(
                    os.path.join(state_dir, "heartbeat.json"), heartbeat)
                return 1, heartbeat
        heartbeat["verdict"] = "delivered"
        atomic_write_json(os.path.join(state_dir, "heartbeat.json"),
                          heartbeat)
        return 0, heartbeat
    except CorruptState as exc:
        heartbeat["verdict"] = "withheld"
        heartbeat["fault"] = str(exc)
        return EXIT_CORRUPT_STATE, heartbeat
    finally:
        lock.release()


def _file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_heartbeat(state_dir, run_date, verdict, stage=None,
                    fault=None, gate_receipt=None, now=None):
    if verdict not in ("delivered", "withheld", "missing"):
        raise ValueError("unknown heartbeat verdict %s" % verdict)
    heartbeat = {"run_date": run_date, "verdict": verdict,
                 "stage": stage, "fault": fault,
                 "timezone": "Africa/Lagos",
                 "written_wat": now_wat(now).isoformat()}
    if gate_receipt:
        heartbeat["gate_qc_path"] = gate_receipt.get("qc_path")
        heartbeat["gate_qc_sha256"] = gate_receipt.get("qc_sha256")
        heartbeat["gate_receipt_written_wat"] = gate_receipt.get(
            "written_wat")
    atomic_write_json(os.path.join(state_dir, "heartbeat.json"),
                      heartbeat)
    return heartbeat


_QC_PASS_WORDS = ("pass", "passed", "ok", "green")
_QC_FAILURE_WORDS = ("fail", "failed", "failure", "withheld",
                     "error", "blocked", "red")
_VERIFIER_PASS_WORDS = ("PASS", "PASS_WITH_SWAPS", "PASS_LABELLED")


def _qc_word_failures(record, label):
    failures = []
    status = ""
    for field in ("status", "verdict", "result"):
        value = record.get(field)
        if value is None or value == "":
            continue
        word = str(value).strip().lower()
        if word in _QC_FAILURE_WORDS:
            failures.append("%s %s is %s" % (label, field, word))
        elif word in _QC_PASS_WORDS:
            status = word
        else:
            failures.append(
                "%s %s is unproven %r" % (label, field, value))
    return status, failures


def _qc_scalar_failures(record, label):
    """Structured contradiction fields shared by QC record shapes."""
    failures = []
    if "passed" in record and record.get("passed") is not True:
        failures.append("%s passed is not proven true" % label)
    if record.get("withheld"):
        failures.append("%s withheld is true" % label)
    if record.get("generation_conflict"):
        failures.append(
            "%s generation identity conflicts: %s"
            % (label, record["generation_conflict"]))
    for field in ("ok", "success"):
        if field in record and record.get(field) is not True:
            failures.append("%s %s is not proven true" % (label, field))
    for field in ("exit_code", "validator_exit", "verifier_exit"):
        if field in record and record.get(field) is not None:
            value = record.get(field)
            if not isinstance(value, int) \
                    or isinstance(value, bool) or value != 0:
                failures.append(
                    "%s %s is not proven zero" % (label, field))
    if record.get("failures"):
        failures.append("%s failures list is not empty" % label)
    if record.get("errors"):
        failures.append("%s errors list is not empty" % label)
    if record.get("error"):
        failures.append("%s error is not empty" % label)
    for field in ("dirty", "working_tree_dirty", "repo_dirty",
                  "is_dirty"):
        if field in record and record.get(field) is not False:
            failures.append("%s %s is not proven clean" % (label, field))
    return failures


def _qc_release_failures(qc, _depth=0):
    if _depth > 20:
        return ["release diagnostics nested too deeply to prove"]
    failures = []
    checks = qc.get("checks")
    if checks is not None:
        if not isinstance(checks, dict) or not checks:
            failures.append("release checks are not a named record")
        else:
            for name, check in sorted(checks.items()):
                label = "release check %s" % name
                if isinstance(check, bool):
                    if check is not True:
                        failures.append("%s is not proven true" % label)
                    continue
                if not isinstance(check, dict):
                    failures.append("%s is not a record" % label)
                    continue
                _status, word_failures = _qc_word_failures(check, label)
                failures.extend(word_failures)
                failures.extend(_qc_scalar_failures(check, label))
                if check.get("passed") is not True:
                    failures.append("%s passed is not proven true" % label)
    release_gates = qc.get("release_gates")
    if release_gates is not None:
        if not isinstance(release_gates, dict) or not release_gates:
            failures.append("release gates are not a named record")
        else:
            for name, value in sorted(release_gates.items()):
                if value is not True:
                    failures.append(
                        "release gate %s is not proven true" % name)
    diagnostics = qc.get("diagnostics")
    if isinstance(diagnostics, dict):
        # Exclusions are the flattened release check failures, so
        # a non-empty exclusions list beside a pass is a direct
        # contradiction. Funnel and AI Mode census alarms are
        # withholding defects in the release producer. Macro floor
        # breaches ride in census warnings, never alarms, so
        # warnings and quarantined rows alone do not withhold.
        failures.extend(_qc_scalar_failures(
            diagnostics, "release diagnostics"))
        if diagnostics.get("exclusions"):
            failures.append(
                "release diagnostics exclusions list is not empty")
        for census_name in ("funnel_census",
                            "aimode_consumption_census"):
            census = diagnostics.get(census_name)
            if census is None:
                continue
            if not isinstance(census, dict):
                failures.append(
                    "release diagnostics %s is not a record"
                    % census_name)
                continue
            if "passed" in census and census.get("passed") is not True:
                failures.append(
                    "release diagnostics %s passed is not proven true"
                    % census_name)
            if census.get("alarms"):
                failures.append(
                    "release diagnostics %s alarms list is not empty"
                    % census_name)
        for key in ("release_gate", "checklist", "validator"):
            nested = diagnostics.get(key)
            if isinstance(nested, dict):
                _status, nested_failures = _qc_assess(
                    nested, _depth + 1)
                failures.extend(
                    "release diagnostics %s: %s" % (key, failure)
                    for failure in nested_failures)
        if isinstance(diagnostics.get("checks"), dict) or \
                isinstance(diagnostics.get("release_gates"), dict):
            failures.extend(_qc_release_failures(
                diagnostics, _depth + 1))
        if isinstance(diagnostics.get("final_gate"), dict) or \
                isinstance(diagnostics.get("items"), list):
            failures.extend(_qc_checklist_failures(diagnostics))
    elif diagnostics is not None and not isinstance(diagnostics, dict):
        failures.append("release diagnostics are not a record")
    return failures


def _qc_checklist_failures(qc):
    failures = []
    final_gate = qc.get("final_gate")
    if final_gate is not None and not isinstance(final_gate, dict):
        failures.append("checklist final gate is not a record")
        final_gate = {}
    final_gate = final_gate or {}
    if "blocked" in final_gate and final_gate.get("blocked") is not False:
        failures.append("checklist final gate is blocked")
    checklist_shape = bool(final_gate) or "items" in qc \
        or "summary" in qc
    if checklist_shape and final_gate.get("final") is not True:
        failures.append(
            "checklist final gate is not a final gate")
    if final_gate.get("final") is True and "blocked" not in final_gate:
        failures.append("checklist final gate blocked state is missing")
    if final_gate.get("generation_conflict"):
        failures.append(
            "checklist final gate generation identity conflicts: %s"
            % final_gate["generation_conflict"])
    verifier_result = qc.get("verifier_result")
    if verifier_result not in (None, ""):
        word = str(verifier_result).strip().upper()
        if word not in _VERIFIER_PASS_WORDS:
            failures.append(
                "checklist verifier result is %r" % verifier_result)
    nonblocking = final_gate.get("nonblocking_fails")
    if nonblocking is not None and not isinstance(nonblocking, list):
        failures.append("checklist nonblocking fails are not a list")
        nonblocking = []
    nonblocking = [str(item) for item in (nonblocking or [])]
    reason = str(final_gate.get("ship_with_fail_reason") or "").strip()
    disclosed = bool(final_gate.get("shipped_with_fail_disclosure"))
    items = qc.get("items")
    item_failures = []
    if checklist_shape:
        if not isinstance(items, list) or not items:
            failures.append(
                "checklist items are missing or empty")
        if not isinstance(qc.get("summary"), dict):
            failures.append("checklist summary is missing")
    if items is not None:
        if not isinstance(items, list):
            failures.append("checklist items are not a list")
            items = []
        counts = {"PASS": 0, "FAIL": 0, "WARN": 0,
                  "N/A": 0, "PENDING": 0}
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                failures.append("checklist item %d is not a record" % index)
                continue
            item_id = str(item.get("id") or "item-%d" % index)
            status = str(item.get("status") or "").strip().upper()
            if status not in counts:
                failures.append(
                    "checklist item %s status is unproven %r"
                    % (item_id, item.get("status")))
                continue
            counts[status] += 1
            if status == "FAIL":
                item_failures.append(item_id)
                if item.get("blocking"):
                    failures.append(
                        "checklist blocking item %s failed" % item_id)
                elif item_id.startswith("funnel"):
                    failures.append(
                        "checklist funnel item %s failed" % item_id)
                elif item_id not in nonblocking:
                    failures.append(
                        "checklist nonblocking fail %s is not named "
                        "in the final gate" % item_id)
                elif item_id != "rep-fixtures" and not reason \
                        and not disclosed:
                    failures.append(
                        "checklist nonblocking fail %s has no "
                        "ship with fail reason or disclosure" % item_id)
            if status == "PENDING" and item.get("blocking") \
                    and final_gate.get("final") is True \
                    and item_id not in ("rep-deliver", "wa-deliver"):
                failures.append(
                    "checklist blocking item %s is pending in the "
                    "final gate" % item_id)
        summary = qc.get("summary")
        if summary is not None:
            if not isinstance(summary, dict):
                failures.append("checklist summary is not a record")
            else:
                for status, count in counts.items():
                    if summary.get(status) != count:
                        failures.append(
                            "checklist summary %s count %r does not "
                            "reconcile with %d items"
                            % (status, summary.get(status), count))
        unnamed = [item_id for item_id in nonblocking
                   if item_id not in item_failures]
        if unnamed:
            failures.append(
                "checklist final gate names nonblocking fails that "
                "did not fail: %s" % ", ".join(sorted(unnamed)))
    else:
        summary = qc.get("summary")
        if isinstance(summary, dict):
            fail_count = summary.get("FAIL")
            if isinstance(fail_count, int) and fail_count > 0:
                if len(nonblocking) < fail_count:
                    failures.append(
                        "checklist summary has %d fails but the final "
                        "gate names %d nonblocking fails"
                        % (fail_count, len(nonblocking)))
                elif set(nonblocking) != {"rep-fixtures"} \
                        and not reason and not disclosed:
                    failures.append(
                        "checklist summary fails have no ship with "
                        "fail reason or disclosure")
    return failures


def _qc_suite_failures(qc):
    failures = []
    result_line = qc.get("result_line")
    if result_line not in (None, ""):
        line = str(result_line).strip()
        if not re.fullmatch(
                r"OK(?: \(skipped=\d+\))?|PASS|PASSED",
                line, flags=re.IGNORECASE):
            failures.append(
                "suite result line is not a proven pass: %r"
                % result_line)
    suite_shape = any(key in qc for key in (
        "result_line", "manifest_digest", "suite_log_sha256",
        "suite_dir", "ran_line"))
    repo_head = qc.get("repo_head")
    if repo_head is not None:
        if not isinstance(repo_head, str) or not re.fullmatch(
                r"[0-9a-fA-F]{40}", repo_head):
            failures.append("suite repository head is not a full "
                            "commit identity")
    elif suite_shape:
        failures.append("suite repository head is missing")
    for field in ("manifest_digest", "suite_log_sha256"):
        value = qc.get(field)
        if value is not None:
            if not isinstance(value, str) or not re.fullmatch(
                    r"[0-9a-fA-F]{64}", value):
                failures.append(
                    "suite %s is not a full digest" % field)
        elif suite_shape and field in qc:
            failures.append("suite %s is missing" % field)
    return failures


def _qc_generation_conflicts(value, path="QC"):
    """Every truthy generation_conflict path inside a QC record."""
    found = []
    stack = [(value, path)]
    while stack:
        current, current_path = stack.pop()
        if isinstance(current, dict):
            if current.get("generation_conflict"):
                found.append(
                    "%s generation identity conflicts: %s"
                    % (current_path, current["generation_conflict"]))
            for key in sorted(current, key=str, reverse=True):
                if key == "generation_conflict":
                    continue
                stack.append((current[key],
                              "%s.%s" % (current_path, key)))
        elif isinstance(current, (list, tuple)):
            for index in range(len(current) - 1, -1, -1):
                stack.append((current[index],
                              "%s[%d]" % (current_path, index)))
    return found


def _qc_assess(qc, _depth=0):
    if _depth > 20:
        return None, ["QC record is nested too deeply to prove"]
    """Return (pass_status, failures) for one QC record.

    A top level pass word never outranks nested release checks,
    checklist items, validator exits or suite result lines. A real
    checklist has no top level pass field, so its pass is derived
    only when the final gate is unblocked and every nested truth
    reconciles.
    """
    if not isinstance(qc, dict):
        return "", ["QC artefact is not a record"]
    status, failures = _qc_word_failures(qc, "QC")
    failures.extend(_qc_generation_conflicts(qc))
    failures.extend(_qc_scalar_failures(qc, "QC"))
    failures.extend(_qc_release_failures(qc, _depth))
    failures.extend(_qc_checklist_failures(qc))
    failures.extend(_qc_suite_failures(qc))
    if not status and qc.get("passed") is True:
        status = "pass"
    if not status:
        final_gate = qc.get("final_gate")
        checklist_shape = isinstance(final_gate, dict) \
            and final_gate.get("final") is True \
            and isinstance(qc.get("items"), list) \
            and bool(qc.get("items")) \
            and isinstance(qc.get("summary"), dict)
        if checklist_shape and final_gate.get("blocked") is False \
                and not failures:
            status = "pass"
    return status, failures


def gate_before_booking(state_dir, run_date, qc_path, now=None):
    """Live gate. Pass writes a receipt bound to the QC file hash.

    Missing QC, unreadable QC, or a QC status that is not a pass
    is WITHHELD. Nested release, checklist, validator and suite
    failures withhold even beside a planted top level pass.
    Booking must call require_gate_receipt first. The optional
    now injects a fixture clock for rehearsal tests. Production
    callers pass nothing and keep the real Nigerian clock.
    """
    fault = None
    if not qc_path or not os.path.exists(qc_path):
        fault = "missing QC file: WITHHELD, never a pass"
    else:
        try:
            qc = read_json(qc_path, None)
        except CorruptState as exc:
            fault = "unreadable QC file: WITHHELD (%s)" % exc
            qc = None
        if fault is None:
            try:
                status, failures = _qc_assess(qc)
            except RecursionError:
                status, failures = None, [
                    "QC record is nested too deeply to prove"]
            if failures:
                fault = ("contradictory or failed QC artefact (%s): "
                         "WITHHELD" % ", ".join(failures))
            elif status not in _QC_PASS_WORDS:
                fault = ("QC status %r is not a pass: WITHHELD"
                         % (status or "missing"))
    if fault:
        # A failed refresh must invalidate any older pass receipt.
        # Otherwise require-gate could still pass on the old QC file
        # after the current QC artefact has failed.
        try:
            os.remove(os.path.join(state_dir, "gate-receipt.json"))
        except FileNotFoundError:
            pass
        write_heartbeat(state_dir, run_date, "withheld",
                        stage="gate", fault=fault, now=now)
        return EXIT_WITHHELD, {"verdict": "withheld", "fault": fault}
    receipt = {"run_date": run_date, "qc_path": os.path.abspath(qc_path),
               "qc_sha256": _file_sha256(qc_path),
               "written_wat": now_wat(now).isoformat(),
               "timezone": "Africa/Lagos"}
    atomic_write_json(os.path.join(state_dir, "gate-receipt.json"),
                      receipt)
    write_heartbeat(state_dir, run_date, "missing", stage="gate",
                    now=now)
    return 0, receipt


def require_gate_receipt(state_dir, run_date):
    """Booking guard. No matching gate receipt means no booking."""
    receipt = read_json(os.path.join(state_dir, "gate-receipt.json"),
                        None)
    fault = None
    if not receipt:
        fault = "no gate receipt: WITHHELD, booking refused"
    elif receipt.get("run_date") != run_date:
        fault = "gate receipt date mismatch: WITHHELD"
    elif not os.path.exists(receipt.get("qc_path", "")):
        fault = "gate QC file gone: WITHHELD"
    elif _file_sha256(receipt["qc_path"]) != receipt.get("qc_sha256"):
        fault = "gate QC file changed after gate: WITHHELD"
    if fault:
        write_heartbeat(state_dir, run_date, "withheld",
                        stage="book", fault=fault)
        return EXIT_WITHHELD, {"verdict": "withheld", "fault": fault}
    return 0, receipt


def refresh_gate_and_heartbeat(state_dir, run_date, qc_path,
                               verdict="missing", stage="gate-refresh",
                               fault=None, ledger_receipt_hash=None,
                               board_hash=None,
                               withheld_delivered=False):
    """Rebind Servy to the current QC artefact, then heartbeat.

    Suite, checklist and release artefacts are rewritten during a
    correction. The old gate receipt then points at an old hash and
    the old heartbeat still says missing, even after delivery.
    Callers run this after the final QC artefact is written and
    again at delivery. A delivered heartbeat is computed here from
    the ledger receipt hash and the board hash. Caller assertion
    alone never writes delivered. A failed current QC file
    withholds and never writes a delivered heartbeat.
    """
    if verdict not in ("delivered", "withheld", "missing"):
        raise ValueError("unknown heartbeat verdict %s" % verdict)
    code, receipt = gate_before_booking(state_dir, run_date, qc_path)
    if code != 0:
        return code, receipt
    proven_verdict = heartbeat_verdict(
        ledger_receipt_hash, board_hash, withheld_delivered)
    if verdict == "delivered" and proven_verdict != "delivered":
        proof_fault = fault or (
            "delivered heartbeat refused: ledger receipt hash and "
            "board hash do not prove delivery")
        heartbeat = write_heartbeat(
            state_dir, run_date, proven_verdict, stage=stage,
            fault=proof_fault, gate_receipt=receipt)
        return EXIT_WITHHELD, dict(
            receipt, heartbeat=heartbeat, fault=proof_fault)
    if ledger_receipt_hash or board_hash or withheld_delivered:
        verdict = proven_verdict
    heartbeat = write_heartbeat(
        state_dir, run_date, verdict, stage=stage, fault=fault,
        gate_receipt=receipt)
    return 0, dict(receipt, heartbeat=heartbeat)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    commands = ("acquire", "renew", "release", "heartbeat", "gate",
                "require-gate", "refresh-gate", "verdict",
                "rerun-claim")
    if argv and argv[0] in commands:
        command = argv[0]
        parser = argparse.ArgumentParser(
            description="Servy worker sequencer, live")
        parser.add_argument("command")
        parser.add_argument("--state-dir", required=True)
        parser.add_argument("--run-date", required=True)
        parser.add_argument("--token")
        parser.add_argument("--lease-seconds", type=int, default=600)
        parser.add_argument("--verdict",
                            choices=("delivered", "withheld",
                                     "missing"))
        parser.add_argument("--stage")
        parser.add_argument("--fault")
        parser.add_argument("--qc-path")
        parser.add_argument("--ledger-receipt-hash")
        parser.add_argument("--board-hash")
        parser.add_argument("--withheld-delivered",
                            action="store_true")
        parser.add_argument("--record-out")
        parser.add_argument("--generation-id")
        parser.add_argument("--stamp-ledger")
        args = parser.parse_args(argv)
        try:
            if command == "acquire":
                lock = RunLock(args.state_dir, args.run_date,
                               lease_seconds=args.lease_seconds)
                payload = lock.acquire()
                print(json.dumps(payload, sort_keys=True))
                return 0
            if command in ("renew", "release"):
                if not args.token:
                    print("--token is required", file=sys.stderr)
                    return 2
                lock = RunLock(args.state_dir, args.run_date,
                               lease_seconds=args.lease_seconds,
                               token=args.token)
                if command == "renew":
                    lock.renew()
                    print(json.dumps({"renewed": True}))
                    return 0
                released = lock.release()
                print(json.dumps({"released": released}))
                return 0 if released else EXIT_LOCK_HELD
            if command == "heartbeat":
                if not args.verdict:
                    print("--verdict is required", file=sys.stderr)
                    return 2
                if args.verdict == "delivered":
                    print("delivered heartbeat is computed from the "
                          "ledger receipt hash and board hash; use "
                          "the verdict or refresh-gate command",
                          file=sys.stderr)
                    return 2
                print(json.dumps(write_heartbeat(
                    args.state_dir, args.run_date, args.verdict,
                    stage=args.stage, fault=args.fault),
                    sort_keys=True))
                return 0
            if command == "gate":
                if args.record_out:
                    try:
                        import generation_producers as _gp_q
                        _gp_q.quarantine_stale_record(
                            args.record_out)
                    except Exception:
                        pass
                code, record = gate_before_booking(
                    args.state_dir, args.run_date, args.qc_path)
                if args.record_out:
                    # Producer stamping phase one (lane 133):
                    # assemble the sequencer governing record at
                    # its producer and record it in the stamp
                    # ledger. Default output is unchanged.
                    try:
                        import generation_producers as _gp
                        _require_code, _required = \
                            require_gate_receipt(
                                args.state_dir, args.run_date)
                        _assembled = _gp.build_sequencer_record(
                            record, _required,
                            run_date=args.run_date,
                            gate_exit_code=code,
                            require_exit_code=_require_code)
                        _ledger = args.stamp_ledger or os.path.join(
                            os.path.dirname(os.path.abspath(
                                args.record_out)),
                            _gp.LEDGER_NAME)
                        _generation = args.generation_id
                        if not _generation and args.qc_path:
                            try:
                                _generation = read_json(
                                    args.qc_path, {}).get(
                                        "generation_id")
                            except Exception:
                                _generation = None
                        _run_dir = os.path.dirname(
                            os.path.abspath(args.record_out))
                        _assembled = _gp.record_gate_at_source(
                            "sequencer", _assembled,
                            generation_id=_generation,
                            ledger_path=_ledger,
                            producer=_gp.PRODUCERS["sequencer"],
                            judged_board_fingerprint_sha256=
                            _gp._judged_fingerprint_from_run_dir(
                                _run_dir))
                        _gp.atomic_write_json(
                            args.record_out, _assembled)
                    except Exception as _stamp_exc:
                        print("worker_sequencer: producer stamp "
                              "failed: %s" % _stamp_exc,
                              file=sys.stderr)
                        code = 2
                print(json.dumps(record, sort_keys=True))
                return code
            if command == "require-gate":
                code, record = require_gate_receipt(
                    args.state_dir, args.run_date)
                print(json.dumps(record, sort_keys=True))
                return code
            if command == "refresh-gate":
                code, record = refresh_gate_and_heartbeat(
                    args.state_dir, args.run_date, args.qc_path,
                    verdict=args.verdict or "missing",
                    stage=args.stage or "gate-refresh",
                    fault=args.fault,
                    ledger_receipt_hash=args.ledger_receipt_hash,
                    board_hash=args.board_hash,
                    withheld_delivered=args.withheld_delivered)
                print(json.dumps(record, sort_keys=True))
                return code
            if command == "verdict":
                verdict = heartbeat_verdict(
                    args.ledger_receipt_hash, args.board_hash,
                    args.withheld_delivered)
                write_heartbeat(args.state_dir, args.run_date,
                                verdict, stage=args.stage)
                print(json.dumps({"verdict": verdict}))
                return 0 if verdict == "delivered" else 2
            if command == "rerun-claim":
                claimed = RerunGuard(args.state_dir).claim(
                    args.run_date)
                print(json.dumps({"rerun_claimed": claimed,
                                  "run_date": args.run_date}))
                return 0 if claimed else 2
        except LockHeld as exc:
            write_heartbeat(args.state_dir, args.run_date, "missing",
                            stage=command,
                            fault="lock held by %s" % exc.owner)
            print(json.dumps({"verdict": "missing",
                              "fault": "lock held"}))
            return EXIT_LOCK_HELD
        except CorruptState as exc:
            write_heartbeat(args.state_dir, args.run_date, "withheld",
                            stage=command, fault=str(exc))
            print(json.dumps({"verdict": "withheld",
                              "fault": str(exc)}))
            return EXIT_CORRUPT_STATE
    parser = argparse.ArgumentParser(description="Worker sequencer")
    parser.add_argument("--state-dir", required=True)
    parser.add_argument("--run-date", required=True)
    parser.add_argument("--check-only", action="store_true",
                        help="print startup dump, run no steps")
    args = parser.parse_args(argv)
    if args.check_only:
        print(json.dumps({"state_dir": args.state_dir,
                          "run_date": args.run_date,
                          "timezone": "Africa/Lagos",
                          "mode": "live"}, sort_keys=True))
        return 0
    print("no steps registered in this entrypoint; WITHHELD",
          file=sys.stderr)
    return EXIT_WITHHELD


if __name__ == "__main__":
    sys.exit(main())
