"""Halt lift record writer: second fence behind the halt gate checker.

Purpose: write the one lift scope record the checker reads, only from a
complete lift form that matches the frozen head and generation identity
the caller supplies. Landing this module writes no record and lifts
nothing; who may call it, and on whose grant, is decided outside it.
It fails closed. A blank, placeholder, wrongly typed, wider, narrower,
stale, or mismatched form refuses by name, writes nothing, and leaves no
temporary file. The writer never enables, disables, or edits a job, and
never books, sends, or generates a board. Codes stay zero either way.
"""
import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from halt_gate import JOB_ACTIONS, RECORD_NAME, SCOPE_FIELDS, scope_hash  # noqa: E402

LAGOS = timezone(timedelta(hours=1))


class WriterRefusal(Exception):
    """Raised with a named reason whenever the writer refuses to write."""


def _no_duplicate_keys(pairs):
    """Build a JSON object, refusing any duplicate key by name."""
    record = {}
    for key, value in pairs:
        if key in record:
            raise WriterRefusal(f"lift form repeats field {key!r}")
        record[key] = value
    return record


def _parse_json_bytes(raw, what):
    """Parse JSON bytes into a value, refusing duplicates and deep nesting."""
    try:
        return json.loads(raw, object_pairs_hook=_no_duplicate_keys)
    except WriterRefusal:
        raise
    except (ValueError, RecursionError) as exc:
        raise WriterRefusal(f"{what} is unreadable: {exc}") from exc


def _validate_form(form, now, expected_head, expected_generation_id):
    """Return the canonical record for a lawful form, else raise WriterRefusal.

    Inputs: form mapping, aware now, frozen head and generation identity
    read fresh from the lift grant. Failure behaviour: every doubt raises
    WriterRefusal with a named reason before anything is written.
    """
    if not isinstance(form, dict):
        raise WriterRefusal("lift form is not an object")
    if set(form) != set(SCOPE_FIELDS):
        raise WriterRefusal("lift form fields are not exactly the scope")
    job = form.get("job")
    if not isinstance(job, str) or job not in JOB_ACTIONS:
        raise WriterRefusal(f"unknown job {job!r}")
    if (not isinstance(now, datetime) or now.tzinfo is None
            or now.utcoffset() is None):
        raise WriterRefusal("writer clock is not timezone aware")
    if form.get("board_date") != now.astimezone(LAGOS).date().isoformat():
        raise WriterRefusal("lift form board date is not today in Lagos")
    try:
        expires = datetime.fromisoformat(str(form.get("expires_at")))
    except ValueError as exc:
        raise WriterRefusal("lift form expiry is unparseable") from exc
    if expires.tzinfo is None or expires.utcoffset() is None:
        raise WriterRefusal("lift form expiry is timezone naive")
    if expires <= now:
        raise WriterRefusal("lift form expiry is past")
    try:
        expiry_date = expires.astimezone(LAGOS).date().isoformat()
    except (OverflowError, ValueError) as exc:
        raise WriterRefusal("lift form expiry is out of range") from exc
    if expiry_date != form.get("board_date"):
        raise WriterRefusal("lift form expiry is not on the board date")
    head = form.get("frozen_head")
    if (not isinstance(head, str) or len(head) != 40
            or any(c not in "0123456789abcdef" for c in head)):
        raise WriterRefusal("lift form frozen head is not a full hash")
    if head != expected_head:
        raise WriterRefusal("lift form frozen head has moved")
    if form.get("generation_id") != expected_generation_id:
        raise WriterRefusal("lift form generation identity does not match")
    actions = form.get("actions")
    if (not isinstance(actions, list)
            or any(not isinstance(a, str) for a in actions)
            or len(actions) != len(set(actions))):
        raise WriterRefusal("lift form actions are not a plain unique list")
    missing = [a for a in JOB_ACTIONS[job] if a not in actions]
    if missing:
        raise WriterRefusal(f"lift form does not grant {missing}")
    wider = [a for a in actions if a not in JOB_ACTIONS[job]]
    if wider:
        raise WriterRefusal(f"lift form grants wider than the job table {wider}")
    # Canonical record: table order for actions, checker hash over the scope.
    # scope_hash also refuses blank, invisible, and placeholder text fields.
    record = {field: form[field] for field in SCOPE_FIELDS}
    record["actions"] = list(JOB_ACTIONS[job])
    try:
        record["lift_scope_hash"] = scope_hash(record)
    except Exception as exc:
        raise WriterRefusal(str(exc)) from exc
    return record


def _refuse_unexpired_existing(record_path, now):
    """Refuse when an unexpired record already holds this single slot.

    One job and one window per record: restore sequences writer calls per
    job, so a second write while a scope is live would silently move the
    grant. An expired record may be replaced; an unreadable one may not.
    """
    if not os.path.lexists(record_path):
        return
    if os.path.islink(record_path):
        raise WriterRefusal("lift scope record path is a symlink")
    try:
        with open(record_path, "rb") as handle:
            existing = _parse_json_bytes(handle.read(), "existing lift record")
    except OSError as exc:
        raise WriterRefusal(f"existing lift record unreadable: {exc}") from exc
    if not isinstance(existing, dict):
        raise WriterRefusal("existing lift record is not an object")
    try:
        expires = datetime.fromisoformat(str(existing.get("expires_at")))
    except ValueError as exc:
        raise WriterRefusal("existing lift record expiry is unparseable") from exc
    if expires.tzinfo is None or expires.utcoffset() is None:
        raise WriterRefusal("existing lift record expiry is timezone naive")
    if expires > now:
        raise WriterRefusal(
            "unexpired lift record already holds the slot for "
            f"{existing.get('job')!r} at {existing.get('frozen_head')!r}")


def write_lift_record(form, record_dir=None, now=None,
                      expected_head=None, expected_generation_id=None):
    """Validate the form and atomically write the lift scope record.

    Inputs: form mapping with exactly the scope fields; record directory
    (default beside this file); aware now (default Lagos wall clock);
    frozen head and generation identity read fresh from the grant.
    Output: the written record. Failure behaviour: every doubt raises
    WriterRefusal and writes nothing; a filesystem failure during the
    atomic write propagates as OSError after the temporary file is
    removed. Either way no temporary file is left behind. The
    readback recomputes the hash from bytes on disk, so a record that
    differs from what was validated never claims success.
    """
    if now is None:
        now = datetime.now(LAGOS)
    record = _validate_form(form, now, expected_head, expected_generation_id)
    if record_dir is None:
        record_dir = os.path.dirname(os.path.abspath(__file__))
    if (not isinstance(record_dir, str) or not os.path.isdir(record_dir)
            or os.path.islink(record_dir)
            or os.path.realpath(record_dir) != os.path.abspath(record_dir)):
        raise WriterRefusal("lift record directory is not a plain directory")
    record_path = os.path.join(record_dir, RECORD_NAME)
    _refuse_unexpired_existing(record_path, now)
    payload = json.dumps(record, sort_keys=True, separators=(",", ":")).encode()
    fd, tmp_path = tempfile.mkstemp(dir=record_dir, prefix=".halt-lift-")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, record_path)
    except BaseException:
        if os.path.lexists(tmp_path):
            os.unlink(tmp_path)
        raise
    try:
        with open(record_path, "rb") as handle:
            on_disk = _parse_json_bytes(handle.read(), "written lift record")
        if on_disk != record or on_disk.get("lift_scope_hash") != scope_hash(on_disk):
            raise WriterRefusal("written lift record readback does not match")
    except BaseException:
        if os.path.lexists(record_path):
            os.unlink(record_path)
        raise
    return record


def main(argv=None):
    """CLI entry: print one HALT_LIFT_WRITER line, exit 0 wrote or 2 refuse."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--form", required=True, help="lift form JSON file")
    parser.add_argument("--record-dir", default=None,
                        help="record directory, default beside this file")
    parser.add_argument("--expected-head", required=True,
                        help="frozen head read fresh from the grant")
    parser.add_argument("--expected-generation-id", required=True,
                        help="generation identity read fresh from the grant")
    args = parser.parse_args(argv)
    try:
        with open(args.form, "rb") as handle:
            form = _parse_json_bytes(handle.read(), "lift form")
        record = write_lift_record(
            form, record_dir=args.record_dir,
            expected_head=args.expected_head,
            expected_generation_id=args.expected_generation_id)
    except (WriterRefusal, OSError) as exc:
        print(f"HALT_LIFT_WRITER: REFUSE reason={exc} codes=0")
        return 2
    print(f"HALT_LIFT_WRITER: WROTE job={record['job']!r} "
          f"board_date={record['board_date']} "
          f"scope={record['lift_scope_hash']} codes=0")
    return 0


if __name__ == "__main__":
    sys.exit(main())
