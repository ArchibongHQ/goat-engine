"""Halt gate checker: refuse every shipping job unless a valid lift scope allows it.

Purpose: shipping job bodies will run this first once body application lands;
this module alone wires no job and enforces nothing until then. It fails
closed. No record, a stale record, another job, another date, an expired
scope, a hash mismatch, an override environment name present, or
GOAT_SHA_GATE not exactly "refuse" all refuse with exit 2 and codes zero.
Only a lift scope record beside this file (halt_lift_scope.json in the live
files directory) naming this literal job, today's Lagos board date, exactly
the actions the job needs, a full frozen head, and an unexpired scope whose
hash recomputes allows the job to proceed.
"""
import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timedelta, timezone

LAGOS = timezone(timedelta(hours=1))
RECORD_NAME = "halt_lift_scope.json"
FORBIDDEN_ENV = ("GOAT_SHA_GATE_OVERRIDE", "GOAT_SHA_GATE_OVERRIDE_LOG",
                 "GOAT_RELEASE_SHA", "GOAT_RELEASE_DIGEST")
# Actions each known job needs; a scope must grant exactly these, no wider
# and no narrower, or the checker refuses here before the hash is checked.
JOB_ACTIONS = {
    "daily-oracle-prep": ("acquire", "prepare"),
    "daily-oracle-early-pass": ("analyse", "report_coordinator"),
    "daily-oracle-pipeline": ("generate_board", "book", "deliver"),
    "daily-oracle-midday-refresh": ("refresh_board", "report_coordinator"),
    "goat-withheld-watcher-morning": ("watch", "report_coordinator"),
    "goat-withheld-watcher-evening": ("watch", "report_coordinator"),
    "goat-feeling-lucky": ("build_slip", "book", "send_whatsapp"),
    "goat-closing-snapshot-t30": ("capture_closing",),
    "goat-closing-sweep-t20": ("capture_closing",),
    "goat-closing-retry-t10": ("capture_closing",),
}
SCOPE_FIELDS = ("job", "board_date", "generation_id", "frozen_head",
                "actions", "expires_at")


class HaltRefusal(Exception):
    """Raised with a named reason whenever the gate refuses a job."""


def _no_duplicate_keys(pairs):
    """Build a JSON object, refusing any duplicate key by name."""
    record = {}
    for key, value in pairs:
        if key in record:
            raise HaltRefusal(f"lift scope record repeats field {key!r}")
        record[key] = value
    return record


def scope_hash(record):
    """Return the sha256 of the canonical scope fields, excluding the hash itself.

    Inputs: a record mapping. Output: 64 character hex digest. Missing or
    placeholder fields raise HaltRefusal so a hash never blesses a blank scope.
    """
    if not isinstance(record, dict):
        raise HaltRefusal("lift scope record is not an object")
    scope = {}
    for field in SCOPE_FIELDS:
        value = record.get(field)
        if field == "actions":
            if (not isinstance(value, list) or not value
                    or any(not isinstance(a, str) or not a for a in value)):
                raise HaltRefusal("lift scope field actions is not a plain list")
        elif (not isinstance(value, str) or not value.strip()
                or not value.isprintable()
                or any(c.isspace() for c in value)):
            raise HaltRefusal(f"lift scope field {field} is missing or not text")
        elif "<" in value or ">" in value:
            raise HaltRefusal(f"lift scope field {field} is an unbound placeholder")
        scope[field] = value
    canonical = json.dumps(scope, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def require_job_allowed(job, record_path=None, now=None, env=None):
    """Return the lift scope record if this job may run, else raise HaltRefusal.

    Inputs: literal job id; optional record path (default beside this file),
    aware now (default Lagos wall clock), environment mapping (default os
    environ). Failure behaviour: every doubt raises HaltRefusal with a named
    reason; nothing here books, sends, writes, or enables anything.
    """
    env = os.environ if env is None else env
    if not hasattr(env, "get") or env.get("GOAT_SHA_GATE") != "refuse":
        raise HaltRefusal("GOAT_SHA_GATE is not exactly refuse")
    for name in FORBIDDEN_ENV:
        if name in env:
            raise HaltRefusal(f"{name} is present; overrides never pass this gate")
    if not isinstance(job, str) or job not in JOB_ACTIONS:
        raise HaltRefusal(f"unknown job {job!r}")
    if record_path is None:
        record_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   RECORD_NAME)
    try:
        with open(record_path, "r", encoding="utf-8") as handle:
            record = json.load(handle, object_pairs_hook=_no_duplicate_keys)
    except HaltRefusal:
        raise
    except (OSError, ValueError, RecursionError) as exc:
        raise HaltRefusal(f"lift scope record unreadable: {exc}") from exc
    if not isinstance(record, dict):
        raise HaltRefusal("lift scope record is not an object")
    if set(record) != set(SCOPE_FIELDS) | {"lift_scope_hash"}:
        raise HaltRefusal("lift scope record fields are not exactly the scope")
    if record.get("job") != job:
        raise HaltRefusal("lift scope names another job")
    now = now or datetime.now(LAGOS)
    if (not isinstance(now, datetime) or now.tzinfo is None
            or now.utcoffset() is None):
        raise HaltRefusal("checker clock is not timezone aware")
    if record.get("board_date") != now.astimezone(LAGOS).date().isoformat():
        raise HaltRefusal("lift scope board date is not today in Lagos")
    try:
        expires = datetime.fromisoformat(str(record.get("expires_at")))
    except ValueError as exc:
        raise HaltRefusal("lift scope expiry is unparseable") from exc
    if expires.tzinfo is None or expires <= now:
        raise HaltRefusal("lift scope is expired or timezone naive")
    try:
        expiry_date = expires.astimezone(LAGOS).date().isoformat()
    except (OverflowError, ValueError) as exc:
        raise HaltRefusal("lift scope expiry is out of range") from exc
    if expiry_date != record.get("board_date"):
        raise HaltRefusal("lift scope expiry is not on the board date")
    head = record.get("frozen_head")
    if (not isinstance(head, str) or len(head) != 40
            or any(c not in "0123456789abcdef" for c in head)):
        raise HaltRefusal("lift scope frozen head is not a full hash")
    actions = record.get("actions") or []
    if (not isinstance(actions, list)
            or any(not isinstance(a, str) for a in actions)
            or len(actions) != len(set(actions))):
        raise HaltRefusal("lift scope actions are not a plain unique list")
    missing = [a for a in JOB_ACTIONS[job] if a not in actions]
    if missing:
        raise HaltRefusal(f"lift scope does not grant {missing}")
    wider = [a for a in actions if a not in JOB_ACTIONS[job]]
    if wider:
        raise HaltRefusal(f"lift scope grants wider than the job table {wider}")
    if record.get("lift_scope_hash") != scope_hash(record):
        raise HaltRefusal("lift scope hash mismatch")
    return record


def main(argv=None):
    """CLI entry: print one HALT_GATE line, exit 0 allow or 2 refuse."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job", required=True, help="literal job id")
    args = parser.parse_args(argv)
    try:
        record = require_job_allowed(args.job)
    except HaltRefusal as exc:
        print(f"HALT_GATE: REFUSE job={args.job!r} reason={exc} codes=0")
        return 2
    print(f"HALT_GATE: ALLOW job={args.job!r} "
          f"board_date={record['board_date']} scope={record['lift_scope_hash']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
