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
    except (ValueError, OSError) as exc:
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
    def __init__(self, state_dir, run_date, lease_seconds=600, now=None):
        self.path = os.path.join(state_dir, "run.lock")
        self.run_date = run_date
        self.lease_seconds = lease_seconds
        self.now = now
        self.token = secrets.token_hex(8)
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
        state = read_json(self.path, {})
        if state.get(run_date, 0) >= 1:
            return False
        state[run_date] = state.get(run_date, 0) + 1
        atomic_write_json(self.path, state)
        return True


class AlertDedupe:
    def __init__(self, state_dir):
        self.path = os.path.join(state_dir, "alert-dedupe.json")

    def should_send(self, run_date, problem):
        key = "%s:%s" % (run_date, problem)
        state = read_json(self.path, {})
        entry = state.get(key, {"count": 0, "sent": False,
                                "healed_sent": False})
        entry["count"] += 1
        send = not entry["sent"]
        entry["sent"] = True
        state[key] = entry
        atomic_write_json(self.path, state)
        return send

    def healed_note(self, run_date, problem):
        key = "%s:%s" % (run_date, problem)
        state = read_json(self.path, {})
        entry = state.get(key)
        if not entry or entry.get("healed_sent"):
            return False
        entry["healed_sent"] = True
        state[key] = entry
        atomic_write_json(self.path, state)
        return True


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


def main(argv=None):
    parser = argparse.ArgumentParser(description="Worker sequencer")
    parser.add_argument("--state-dir", required=True)
    parser.add_argument("--run-date", required=True)
    parser.add_argument("--check-only", action="store_true",
                        help="print startup dump, run no steps")
    args = parser.parse_args(argv)  # unknown flags fail loudly
    if args.check_only:
        print(json.dumps({"state_dir": args.state_dir,
                          "run_date": args.run_date,
                          "timezone": "Africa/Lagos"}, sort_keys=True))
        return 0
    print("no steps registered in this entrypoint; WITHHELD",
          file=sys.stderr)
    return EXIT_WITHHELD


if __name__ == "__main__":
    sys.exit(main())
