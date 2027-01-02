#!/usr/bin/env python3
"""Producer stamping for one board generation, at source.

Lane 120 proved that the eight governing records can agree on
one frozen generation, and named the limit plainly: agreement
on hashes alone cannot tell a record stamped by its producer
when the gate ran from a pass record forged after the fact and
stamped later. This module is the producer side of that proof.

Stamping is two phase because the gates do not all run after
the report exists. The release gate, for example, runs before
the report renders, so it cannot bind report bytes that do not
exist yet.

Phase one happens at source, immediately after the real gate
produces its record. The producer appends a chained entry to
the generation stamp ledger naming the producer, the record,
the generation and the exact content hash of the record the
gate produced. The record carries a producer gate stamp
pointing at that ledger entry.

Phase two happens when the artefact set is frozen. Binding
requires the phase one ledger entry to match the record
content and the judged board fingerprint exactly, then stamps
the full generation fingerprint and artefact hashes through
board_generation_agreement and appends a chained binding
entry. A record with no phase one entry is refused. A record
altered after its gate ran no longer matches its content hash
and is refused. A ledger entry altered after the fact breaks
the entry chain and is refused. A gate rerun on the same
generation appends a visible superseding entry, and only the
latest gate entry for a record can bind.

Honest limit: this is a procedural record inside the run
folder trust boundary, not external proof. A hand with code
and folder write access can invoke these producer functions
with fabricated gate output, or rewrite the whole ledger,
every record and every artefact together. The chain makes
order, supersession and tampering visible and refuses the
quiet routes: stamping a record that was never recorded,
altering a recorded record, and binding a record to a board
it did not judge. It is not a signature. Agreement is still not booking
permission. Peter gate rulings, the exact head suite, booking
journal proof, reload proof and delivery receipts remain
separate gates.
"""
import copy
try:
    import fcntl
except ImportError:  # pragma: no cover - non Unix host
    fcntl = None
import datetime
import hashlib
import html
import json
import os
import re

import board_generation
import board_generation_agreement as agreement


LEDGER_NAME = "generation_stamp_ledger.jsonl"
QUALITY_CONTROL_NAME = "quality_control.json"
ARTEFACT_FILES = {
    "verdicts": "verdicts.json",
    "slips": "slips.json",
    "report": "report.html",
    "quality_control": QUALITY_CONTROL_NAME,
}
# The registered producer name for each governing record. A
# stamp naming any other producer is refused. This is a
# procedural record inside the run folder trust boundary: a
# hand with code and folder access can still invoke these
# functions, and the ledger makes that supersession visible
# instead of preventing it.
PRODUCERS = {
    "validator": "validate_board.main",
    "arbiter_verifier": "arbiter_board_verifier.verify_board",
    "self_check": "engine_selfcheck.main",
    "checklist": "run_checklist.main",
    "release": "build_report._run_release_gate",
    "coverage": "coverage_manifest.main",
    "acceptance": "board_acceptance_gate.main",
    "sequencer": "worker_sequencer.gate_before_booking",
}
QUALITY_CONTROL_PRODUCER = (
    "generation_producers.build_quality_control_artefact")
REPORT_MARKER_PRODUCER = (
    "generation_producers.ensure_report_generation_marker")
_ZERO_HASH = "0" * 64
_WAT = datetime.timezone(datetime.timedelta(hours=1))


def _now_wat():
    return datetime.datetime.now(_WAT).isoformat()


def _canonical_bytes(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False).encode("utf-8")


def _sha256_bytes(value):
    return hashlib.sha256(bytes(value)).hexdigest()


def record_content_sha256(record):
    """Hash of the record the gate produced.

    Stamp fields, producer stamps and the derived board counts
    are excluded because binding adds them later. Every other
    field the gate wrote is bound, so altering a verdict, a
    failure list, a receipt or a check after the gate ran
    changes this hash. The derived board counts are checked
    against the artefact bytes by the agreement assessor.
    """
    if not isinstance(record, dict):
        raise ValueError("governing record must be an object")
    content = copy.deepcopy(record)
    for field in agreement.STAMP_FIELDS:
        content.pop(field, None)
    content.pop("producer_gate_stamp", None)
    content.pop("producer_stamp", None)
    counts = content.get("counts")
    if isinstance(counts, dict):
        counts = dict(counts)
        for key in agreement.COUNT_KEYS:
            counts.pop(key, None)
        if counts:
            content["counts"] = counts
        else:
            content.pop("counts", None)
    return _sha256_bytes(_canonical_bytes(content))


def _entry_sha256(entry):
    body = {key: value for key, value in entry.items()
            if key != "entry_sha256"}
    return _sha256_bytes(_canonical_bytes(body))


def load_ledger(ledger_path):
    """Read the stamp ledger. A corrupt line is a named error."""
    entries = []
    if not ledger_path or not os.path.exists(ledger_path):
        return entries
    with open(ledger_path, encoding="utf-8") as handle:
        for number, line in enumerate(handle, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except ValueError as exc:
                raise ValueError(
                    "generation stamp ledger line %d is corrupt: %s"
                    % (number, exc))
            if not isinstance(entry, dict):
                raise ValueError(
                    "generation stamp ledger line %d is not an "
                    "object" % number)
            entries.append(entry)
    return entries


def verify_ledger_chain(entries):
    """Failures for a broken, reordered or altered ledger."""
    failures = []
    previous = _ZERO_HASH
    for index, entry in enumerate(entries, start=1):
        if entry.get("sequence") != index:
            failures.append(
                "generation stamp ledger entry %d carries sequence "
                "%r; entries were removed or reordered"
                % (index, entry.get("sequence")))
        if entry.get("previous_entry_sha256") != previous:
            failures.append(
                "generation stamp ledger entry %d does not chain "
                "to the entry before it" % index)
        if entry.get("entry_sha256") != _entry_sha256(entry):
            failures.append(
                "generation stamp ledger entry %d was altered "
                "after it was recorded" % index)
        previous = str(entry.get("entry_sha256") or "")
    return failures


def _append_ledger_entry(ledger_path, entry):
    if not ledger_path:
        raise ValueError(
            "generation stamp ledger path is required; a stamp "
            "with no ledger entry cannot prove the gate ran")
    folder = os.path.dirname(os.path.abspath(ledger_path))
    os.makedirs(folder, exist_ok=True)
    # Producers can finish close together. The chain read and
    # append hold one file lock so two producers can never
    # claim the same sequence or fork the chain.
    lock_handle = open(ledger_path + ".lock", "a+",
                       encoding="utf-8")
    try:
        if fcntl is not None:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX)
        entries = load_ledger(ledger_path)
        failures = verify_ledger_chain(entries)
        if failures:
            raise ValueError(
                "refusing to append to a broken generation stamp "
                "ledger: %s" % "; ".join(failures))
        entry = dict(entry)
        entry["sequence"] = len(entries) + 1
        entry["previous_entry_sha256"] = (
            entries[-1]["entry_sha256"] if entries else _ZERO_HASH)
        entry["entry_sha256"] = _entry_sha256(entry)
        with open(ledger_path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        return entry
    finally:
        if fcntl is not None:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)
        lock_handle.close()


def _check_record_name(name):
    if name not in PRODUCERS:
        raise ValueError(
            "unknown governing record %r; the producer registry "
            "names exactly %s"
            % (name, ", ".join(agreement.REQUIRED_RECORDS)))


def judged_board_fingerprint(verdicts_doc, slips_doc):
    """Board content fingerprint a gate judged, or None.

    Uses the lane 112 board content identity, which binds
    selection and slip identities and ignores price drift and
    byte formatting, so a record can bind later to the same
    board after the report build rewrites slips.json, and can
    never bind to changed selections under one generation. A
    lawful late rebuild whose slips are honestly zero-leg after
    the kickoff cutoff still stamps its real verdict and slip
    row identities through the board judgment fingerprint;
    booking content fingerprint remains strict and still
    refuses every zero-leg board. Empty or malformed boards
    return None and fail closed.
    """
    fingerprint = board_generation.board_judgment_fingerprint(
        verdicts_doc, slips_doc)
    if not isinstance(fingerprint, dict):
        return None
    return fingerprint.get("sha256")


def _judged_artefact_files(variant):
    """Verdicts and slips filenames a variant stamp judges.

    The early pass board lives in early_verdicts.json and
    early_slips.json. Judging the main board files for an
    early variant stamp refused every early record while the
    main board did not exist yet, 2 Jan 2027.
    """
    if variant == "early":
        return (("verdicts", "early_verdicts.json"),
                ("slips", "early_slips.json"))
    return (("verdicts", ARTEFACT_FILES["verdicts"]),
            ("slips", ARTEFACT_FILES["slips"]))


def _judged_fingerprint_from_run_dir(run_dir, variant="main"):
    try:
        docs = [_read_json_file(os.path.join(run_dir, filename))
                for _key, filename in _judged_artefact_files(
                    variant)]
    except Exception:
        return None
    return judged_board_fingerprint(docs[0], docs[1])


def record_gate_at_source(name, record, *, generation_id,
                          ledger_path, producer, recorded_at=None,
                          variant="main",
                          judged_board_fingerprint_sha256=None,
                          judged_artefact_sha256=None):
    """Phase one: record the gate result the moment it exists.

    The producer must be named explicitly and must be the
    registered producer for the record. The judged board
    fingerprint binds the selections and slips the gate saw;
    binding later refuses a different board. A gate rerun on
    the same generation appends a visible superseding entry.
    Returns a copy of the record carrying the producer gate
    stamp. The source record is never changed.
    """
    _check_record_name(name)
    if not isinstance(record, dict):
        raise ValueError("governing record must be an object")
    generation = str(generation_id or "").strip()
    if not generation:
        raise ValueError("board generation identity is missing")
    expected_producer = PRODUCERS[name]
    if producer != expected_producer:
        raise ValueError(
            "%s record producer %r is not the registered "
            "producer %r" % (name, producer, expected_producer))
    if "producer_gate_stamp" in record \
            or "producer_stamp" in record:
        raise ValueError(
            "%s record already carries a producer stamp; "
            "regenerate the record at its gate instead of "
            "recording it again" % name)
    if record.get("generation_id") not in (None, generation):
        raise ValueError(
            "%s record generation identity %r does not equal "
            "%r; the record judged another generation"
            % (name, record.get("generation_id"), generation))
    if not judged_board_fingerprint_sha256:
        raise ValueError(
            "%s gate record must name the judged board fingerprint; "
            "a null or empty judged fingerprint fails closed" % name)
    judged_hashes = judged_artefact_sha256 or {}
    if (not isinstance(judged_hashes, dict) or not judged_hashes
            or not {"verdicts", "slips"} <= set(judged_hashes)):
        raise ValueError(
            "%s gate record must name judged verdicts and slips "
            "artefact hashes; empty judged hashes fail closed" % name)
    content_hash = record_content_sha256(record)
    stamp_time = str(recorded_at or _now_wat())
    prior = [entry for entry in load_ledger(ledger_path)
             if entry.get("kind") == "gate"
             and entry.get("record_name") == name
             and entry.get("generation_id") == generation
             and entry.get("variant", "main") == variant]
    entry = _append_ledger_entry(ledger_path, {
        "kind": "gate",
        "record_name": name,
        "variant": variant,
        "producer": expected_producer,
        "generation_id": generation,
        "record_content_sha256": content_hash,
        "judged_board_fingerprint_sha256":
            judged_board_fingerprint_sha256,
        "judged_artefact_sha256": judged_artefact_sha256 or {},
        "supersedes_entry_sha256":
            prior[-1]["entry_sha256"] if prior else None,
        "recorded_at": stamp_time,
    })
    stamped = copy.deepcopy(record)
    stamped["producer_gate_stamp"] = {
        "producer": expected_producer,
        "variant": variant,
        "recorded_at": stamp_time,
        "record_content_sha256": content_hash,
        "judged_board_fingerprint_sha256":
            judged_board_fingerprint_sha256,
        "judged_artefact_sha256": judged_artefact_sha256 or {},
        "supersedes_entry_sha256":
            prior[-1]["entry_sha256"] if prior else None,
        "ledger_entry_sha256": entry["entry_sha256"],
        "ledger_sequence": entry["sequence"],
    }
    return stamped


def _find_entry(entries, *, kind, name, entry_sha256):
    for entry in entries:
        if entry.get("kind") == kind \
                and entry.get("record_name") == name \
                and entry.get("entry_sha256") == entry_sha256:
            return entry
    return None


def _final_board_fingerprint(artefacts):
    try:
        verdicts = json.loads(
            bytes(artefacts["verdicts"]).decode("utf-8"))
        slips = json.loads(bytes(artefacts["slips"]).decode("utf-8"))
    except Exception:
        return None
    return judged_board_fingerprint(verdicts, slips)


def stamp_at_source(name, record, *, artefacts, generation_id,
                    code_head, run_date, ledger_path,
                    recorded_at=None):
    """Phase two: bind a gate record to the frozen artefacts.

    Refuses a record with no phase one ledger entry, a record
    altered after its gate ran, a record whose gate entry was
    superseded by a later gate run, a record that judged a
    different board fingerprint, and a record already bound.
    """
    _check_record_name(name)
    if not isinstance(record, dict):
        raise ValueError("governing record must be an object")
    if "producer_stamp" in record:
        raise ValueError(
            "%s record is already bound to a generation; "
            "regenerate the board instead of restamping it" % name)
    gate_stamp = record.get("producer_gate_stamp")
    if not isinstance(gate_stamp, dict):
        raise ValueError(
            "%s record carries no producer gate stamp; it was "
            "not recorded at its gate and cannot be bound after "
            "the fact" % name)
    generation = str(generation_id or "").strip()
    variant = gate_stamp.get("variant", "main")
    content_hash = record_content_sha256(record)
    if gate_stamp.get("producer") != PRODUCERS[name] \
            or gate_stamp.get("record_content_sha256") \
            != content_hash:
        raise ValueError(
            "%s record content no longer matches the content "
            "its producer recorded at the gate" % name)
    entries = load_ledger(ledger_path)
    failures = verify_ledger_chain(entries)
    if failures:
        raise ValueError(
            "generation stamp ledger chain is broken: %s"
            % "; ".join(failures))
    gate_entries = [entry for entry in entries
                    if entry.get("kind") == "gate"
                    and entry.get("record_name") == name
                    and entry.get("generation_id") == generation
                    and entry.get("variant", "main") == variant]
    gate_entry = gate_entries[-1] if gate_entries else None
    if gate_entry is None \
            or gate_entry.get("entry_sha256") \
            != gate_stamp.get("ledger_entry_sha256") \
            or gate_entry.get("producer") != PRODUCERS[name] \
            or gate_entry.get("record_content_sha256") \
            != content_hash \
            or gate_entry.get("sequence") \
            != gate_stamp.get("ledger_sequence") \
            or gate_entry.get("recorded_at") \
            != gate_stamp.get("recorded_at"):
        raise ValueError(
            "%s record gate entry is missing or was superseded "
            "by a later gate run; bind the latest gate record "
            "or regenerate the board" % name)
    judged_artefacts = gate_entry.get(
        "judged_artefact_sha256") or {}
    if (not isinstance(judged_artefacts, dict) or not judged_artefacts
            or not {"verdicts", "slips"} <= set(judged_artefacts)):
        raise ValueError(
            "%s record judged artefact hashes are empty or "
            "incomplete; empty judged hashes fail closed" % name)
    judged = gate_entry.get("judged_board_fingerprint_sha256")
    final_fingerprint = _final_board_fingerprint(artefacts)
    if not judged or judged != final_fingerprint:
        raise ValueError(
            "%s record judged board fingerprint %r does not "
            "equal the frozen board fingerprint %r; the record "
            "judged another board and cannot bind to this one"
            % (name, judged, final_fingerprint))
    hashes = agreement.artefact_hashes(artefacts)
    for artefact, digest in judged_artefacts.items():
        if hashes.get(artefact) != digest:
            raise ValueError(
                "%s record judged %s bytes that do not equal "
                "the frozen artefact bytes" % (name, artefact))
    if any(entry.get("kind") == "binding"
           and entry.get("record_name") == name
           and entry.get("generation_id") == generation
           and entry.get("variant", "main") == variant
           for entry in entries):
        raise ValueError(
            "%s record already has a binding entry for this "
            "generation; regenerate the board instead of "
            "binding twice" % name)
    stamped = agreement.stamp_record(
        record, generation_id=generation, artefacts=artefacts,
        code_head=code_head, run_date=run_date)
    stamp_time = str(recorded_at or _now_wat())
    entry = _append_ledger_entry(ledger_path, {
        "kind": "binding",
        "record_name": name,
        "variant": variant,
        "producer": PRODUCERS[name],
        "generation_id": generation,
        "record_content_sha256": content_hash,
        "judged_board_fingerprint_sha256": judged,
        "gate_entry_sha256": gate_entry["entry_sha256"],
        "generation_fingerprint":
            stamped["generation_fingerprint"],
        "artefact_sha256": stamped["artefact_sha256"],
        "code_head": str(code_head),
        "run_date": str(run_date),
        "recorded_at": stamp_time,
    })
    stamped["producer_stamp"] = {
        "producer": PRODUCERS[name],
        "variant": variant,
        "bound_at": stamp_time,
        "record_content_sha256": content_hash,
        "judged_board_fingerprint_sha256": judged,
        "gate_entry_sha256": gate_entry["entry_sha256"],
        "ledger_entry_sha256": entry["entry_sha256"],
        "ledger_sequence": entry["sequence"],
    }
    return stamped


def _derived_board_counts(verdicts_bytes, slips_bytes):
    try:
        verdicts = json.loads(bytes(verdicts_bytes).decode("utf-8"))
        slips = json.loads(bytes(slips_bytes).decode("utf-8"))
    except (TypeError, UnicodeDecodeError, ValueError) as exc:
        raise ValueError(
            "verdict or slip bytes cannot be read to build the "
            "quality control artefact: %s" % exc)
    rows = verdicts.get("verdicts") if isinstance(
        verdicts, dict) else None
    slip_rows = slips.get("slips") if isinstance(slips, dict) \
        else None
    if not isinstance(rows, list) or not isinstance(slip_rows, list):
        raise ValueError(
            "verdict and slip bytes do not carry row lists to "
            "build the quality control artefact")
    return {
        "fixture_count": len(rows),
        "selection_count": sum(
            1 for row in rows
            if isinstance(row, dict)
            and str(row.get("verdict") or "").upper()
            == "SELECTION"),
        "slip_category_count": len(slip_rows),
        "leg_entries": sum(
            len(slip.get("legs") or [])
            for slip in slip_rows if isinstance(slip, dict)),
    }


def build_quality_control_artefact(
        verdicts, slips, report, *, generation_id, code_head,
        run_date, failures, warnings=(), ledger_path=None,
        recorded_at=None):
    """Build the quality control artefact bytes at source.

    Counts are derived from the verdict and slip bytes, never
    trusted from the caller. A failing quality control record
    says so plainly and can never pass agreement. When a
    ledger path is given, the artefact creation is recorded
    in the chained ledger so a quality control file written
    later by another hand has no producer entry.
    """
    generation = str(generation_id or "").strip()
    if not generation:
        raise ValueError("board generation identity is missing")
    if not str(code_head or "").strip():
        raise ValueError("quality control code head is missing")
    try:
        datetime.date.fromisoformat(str(run_date or ""))
    except ValueError:
        raise ValueError(
            "run date %r is not a real calendar date" % run_date)
    for label, value in (("verdicts", verdicts),
                         ("slips", slips), ("report", report)):
        if not isinstance(value, (bytes, bytearray, memoryview)) \
                or not bytes(value):
            raise ValueError(
                "quality control %s artefact must be nonempty "
                "exact bytes" % label)
    failure_list = [str(item) for item in failures]
    document = {
        "status": "pass" if not failure_list else "fail",
        "generation_id": generation,
        "run_date": str(run_date),
        "code_head": str(code_head),
        "counts": _derived_board_counts(verdicts, slips),
        "failures": failure_list,
        "warnings": [str(item) for item in warnings],
        "withheld": bool(failure_list),
        "blocked": bool(failure_list),
        "artefact_sha256": {
            "verdicts": _sha256_bytes(verdicts),
            "slips": _sha256_bytes(slips),
            "report": _sha256_bytes(report),
        },
    }
    if not document["warnings"]:
        # The agreement shape carries no warnings field on a
        # clean record. Keep the clean bytes exactly the shape
        # the assessor and sequencer already judge.
        document.pop("warnings")
    encoded = (json.dumps(document, indent=2, sort_keys=True)
               + "\n").encode("utf-8")
    if ledger_path:
        _append_ledger_entry(ledger_path, {
            "kind": "quality_control",
            "record_name": "quality_control",
            "producer": QUALITY_CONTROL_PRODUCER,
            "generation_id": generation,
            "quality_control_sha256": _sha256_bytes(encoded),
            "artefact_sha256": document["artefact_sha256"],
            "code_head": str(code_head),
            "run_date": str(run_date),
            "recorded_at": str(recorded_at or _now_wat()),
        })
    return encoded


def write_quality_control_artefact(path, verdicts, slips, report,
                                   **kwargs):
    """Build and atomically write the quality control artefact."""
    encoded = build_quality_control_artefact(
        verdicts, slips, report, **kwargs)
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    tmp = "%s.tmp.%d" % (path, os.getpid())
    with open(tmp, "wb") as handle:
        handle.write(encoded)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)
    return encoded


_META_TAG_RE = re.compile(r"<meta\b[^>]*>", re.IGNORECASE)
_ATTR_RE = re.compile(
    r"([a-zA-Z][a-zA-Z0-9_-]*)\s*=\s*[\"']([^\"']*)[\"']")


def _report_markers(text):
    """Generation markers in any attribute order or spelling.

    Reads name and content in either order, spaces around the
    equals sign, and the data-board-generation-id attribute
    the acceptance gate reads, so a conflicting marker cannot
    hide behind attribute order.
    """
    found = {}
    for tag in _META_TAG_RE.findall(text):
        attrs = {key.lower(): value
                 for key, value in _ATTR_RE.findall(tag)}
        name = attrs.get("name", "").lower()
        if name in ("board-generation", "board-generation-id"):
            found.setdefault(name, []).append(
                attrs.get("content", ""))
        if "data-board-generation-id" in attrs:
            found.setdefault("board-generation-id", []).append(
                attrs["data-board-generation-id"])
    return found


def ensure_report_generation_marker(report, generation_id):
    """Return report bytes carrying this generation identity.

    Both marker spellings are written because the report
    producer and acceptance gate read board-generation-id
    while the agreement assessor reads board-generation. An
    existing marker naming another generation is refused in
    any attribute order or spelling: restamping an old report
    onto a fresh board is exactly the stale artefact failure.
    The call is idempotent.
    """
    generation = str(generation_id or "").strip()
    if not generation:
        raise ValueError("board generation identity is missing")
    was_bytes = isinstance(report, (bytes, bytearray, memoryview))
    text = bytes(report).decode("utf-8") if was_bytes else str(report)
    found = _report_markers(text)
    for name, values in found.items():
        for value in values:
            if value != generation:
                raise ValueError(
                    "report already carries %s marker %r, not "
                    "this generation %r; regenerate the report "
                    "instead of restamping old bytes"
                    % (name, value, generation))
    missing = [name for name in ("board-generation",
                                 "board-generation-id")
               if name not in found]
    if missing:
        markers = "".join(
            '<meta name="%s" content="%s">'
            % (name, html.escape(generation, quote=True))
            for name in missing)
        head = re.search(r"<head[^>]*>", text, re.IGNORECASE)
        if head:
            text = text[:head.end()] + markers + text[head.end():]
        else:
            text = markers + text
    return text.encode("utf-8") if was_bytes else text


EXPECTED_VARIANTS = {"checklist": "final", "self_check": "main"}


def verify_producer_stamps(records, artefacts, ledger_entries,
                           *, generation_id, expected_head=None,
                           run_date=None,
                           expected_variants=None):
    """Failures when any record lacks producer record proof.

    Hash agreement can pass on a forged set. Producer record
    proof also requires the chained latest gate entry and the
    one binding entry recorded at source, in order, for the
    exact record content, judged board fingerprint and
    artefact bytes being judged, at the expected code head
    and run date. Superseded gate and quality control entries
    stay visible in the ledger and are counted by the caller
    as warnings, never silently dropped.
    """
    failures = list(verify_ledger_chain(ledger_entries))
    generation = str(generation_id or "").strip()
    try:
        hashes = agreement.artefact_hashes(artefacts)
        fingerprint = agreement.board_fingerprint(
            generation, hashes)
    except ValueError as exc:
        return failures + [str(exc)]
    final_fingerprint = _final_board_fingerprint(artefacts)
    quality_entries = [
        entry for entry in ledger_entries
        if entry.get("kind") == "quality_control"
        and entry.get("generation_id") == generation]
    latest_quality = quality_entries[-1] if quality_entries else None
    if latest_quality is None \
            or latest_quality.get("producer") \
            != QUALITY_CONTROL_PRODUCER \
            or latest_quality.get("quality_control_sha256") \
            != hashes["quality_control"] \
            or latest_quality.get("artefact_sha256") != {
                name: hashes[name]
                for name in ("verdicts", "slips", "report")} \
            or (expected_head is not None
                and latest_quality.get("code_head")
                != str(expected_head)) \
            or (run_date is not None
                and latest_quality.get("run_date")
                != str(run_date)):
        failures.append(
            "quality control artefact has no latest producer "
            "entry in the generation stamp ledger for these "
            "exact bytes, code head and run date")
    if not isinstance(records, dict):
        return failures + ["governing records must be an object"]
    for name in agreement.REQUIRED_RECORDS:
        record = records.get(name)
        if not isinstance(record, dict):
            failures.append(
                "%s record is missing or malformed, so producer "
                "record proof cannot pass" % name)
            continue
        gate_stamp = record.get("producer_gate_stamp")
        stamp = record.get("producer_stamp")
        if not isinstance(gate_stamp, dict) \
                or not isinstance(stamp, dict):
            failures.append(
                "%s record carries no producer stamps; it was "
                "not recorded at its gate and bound at source"
                % name)
            continue
        variant = gate_stamp.get("variant", "main")
        expected_variant = (expected_variants
                            or EXPECTED_VARIANTS).get(name)
        if expected_variant and variant != expected_variant:
            failures.append(
                "%s record variant %r is not the %r pass this "
                "agreement requires; a pre-booking or early "
                "record cannot bind as the final record"
                % (name, variant, expected_variant))
        try:
            content_hash = record_content_sha256(record)
        except ValueError as exc:
            failures.append("%s record content: %s" % (name, exc))
            continue
        gate_entries = [
            entry for entry in ledger_entries
            if entry.get("kind") == "gate"
            and entry.get("record_name") == name
            and entry.get("generation_id") == generation
            and entry.get("variant", "main") == variant]
        binding_entries = [
            entry for entry in ledger_entries
            if entry.get("kind") == "binding"
            and entry.get("record_name") == name
            and entry.get("generation_id") == generation
            and entry.get("variant", "main") == variant]
        gate_entry = gate_entries[-1] if gate_entries else None
        binding_entry = binding_entries[-1] \
            if binding_entries else None
        if len(binding_entries) != 1:
            failures.append(
                "%s record carries %d binding entries for this "
                "generation; exactly one binding is lawful"
                % (name, len(binding_entries)))
        if gate_stamp.get("producer") != PRODUCERS[name] \
                or stamp.get("producer") != PRODUCERS[name] \
                or stamp.get("variant", "main") != variant \
                or gate_stamp.get("record_content_sha256") \
                != content_hash \
                or stamp.get("record_content_sha256") \
                != content_hash \
                or gate_stamp.get(
                    "judged_board_fingerprint_sha256") \
                != final_fingerprint \
                or stamp.get(
                    "judged_board_fingerprint_sha256") \
                != final_fingerprint:
            failures.append(
                "%s record producer stamps do not bind the "
                "record content and judged board being assessed"
                % name)
        judged_hashes = (gate_entry or {}).get(
            "judged_artefact_sha256") or {}
        if gate_entry is not None and (
                not isinstance(judged_hashes, dict)
                or not judged_hashes
                or any(hashes.get(k) != v
                       for k, v in judged_hashes.items())):
            failures.append(
                "%s record judged artefact hashes are empty or do "
                "not match the frozen artefact bytes" % name)
        if gate_entry is None \
                or gate_entry.get("entry_sha256") \
                != gate_stamp.get("ledger_entry_sha256") \
                or gate_entry.get("sequence") \
                != gate_stamp.get("ledger_sequence") \
                or gate_entry.get("recorded_at") \
                != gate_stamp.get("recorded_at") \
                or gate_entry.get("producer") != PRODUCERS[name] \
                or gate_entry.get("record_content_sha256") \
                != content_hash \
                or gate_entry.get(
                    "judged_board_fingerprint_sha256") \
                != final_fingerprint:
            failures.append(
                "%s record has no latest matching gate entry "
                "in the generation stamp ledger" % name)
        if binding_entry is None \
                or binding_entry.get("entry_sha256") \
                != stamp.get("ledger_entry_sha256") \
                or binding_entry.get("sequence") \
                != stamp.get("ledger_sequence") \
                or binding_entry.get("recorded_at") \
                != stamp.get("bound_at") \
                or binding_entry.get("producer") != PRODUCERS[name] \
                or binding_entry.get("record_content_sha256") \
                != content_hash \
                or binding_entry.get(
                    "judged_board_fingerprint_sha256") \
                != final_fingerprint \
                or binding_entry.get("gate_entry_sha256") \
                != gate_stamp.get("ledger_entry_sha256") \
                or stamp.get("gate_entry_sha256") \
                != gate_stamp.get("ledger_entry_sha256") \
                or binding_entry.get("generation_fingerprint") \
                != fingerprint \
                or binding_entry.get("artefact_sha256") != hashes \
                or (expected_head is not None
                    and binding_entry.get("code_head")
                    != str(expected_head)) \
                or (run_date is not None
                    and binding_entry.get("run_date")
                    != str(run_date)):
            failures.append(
                "%s record has no matching binding entry in the "
                "generation stamp ledger for these exact "
                "artefact bytes, code head and run date" % name)
        elif gate_entry is not None and (
                binding_entry.get("sequence", 0)
                <= gate_entry.get("sequence", 0)):
            failures.append(
                "%s binding entry was recorded before its gate "
                "entry; producer order is broken" % name)
    return failures


def superseded_entry_count(ledger_entries, generation_id):
    """Gate and quality entries superseded by a later rerun."""
    generation = str(generation_id or "").strip()
    seen = {}
    superseded = 0
    for entry in ledger_entries:
        if entry.get("generation_id") != generation:
            continue
        if entry.get("kind") == "gate":
            key = ("gate", entry.get("record_name"),
                   entry.get("variant", "main"))
        elif entry.get("kind") == "quality_control":
            key = ("quality_control",)
        else:
            continue
        if key in seen:
            superseded += 1
        seen[key] = entry
    return superseded


def assess_fresh_generation(*, generation_id, artefacts, records,
                            expected_head, run_date,
                            ledger_entries):
    """Agreement plus producer proof for one fresh generation.

    Passed only when the lane 120 agreement assessor passes
    and every record carries producer proof. Still not
    booking permission on its own.
    """
    result = agreement.assess_generation_agreement(
        generation_id=generation_id, artefacts=artefacts,
        records=records, expected_head=expected_head,
        run_date=run_date)
    producer_failures = verify_producer_stamps(
        records, artefacts, ledger_entries,
        generation_id=generation_id,
        expected_head=expected_head, run_date=run_date)
    result = dict(result)
    result["producer_failures"] = producer_failures
    result["ledger_entry_count"] = len(ledger_entries)
    superseded = superseded_entry_count(
        ledger_entries, generation_id)
    result["superseded_entry_count"] = superseded
    if superseded:
        result["warnings"] = list(result["warnings"]) + [
            "%d gate or quality control ledger entries were "
            "superseded by a later rerun on this generation; "
            "only the latest entries bind" % superseded]
        result["clean_passed"] = False
    if producer_failures:
        result["failures"] = list(result["failures"]) \
            + producer_failures
        result["passed"] = False
        result["clean_passed"] = False
    return result


def normalise_self_check_record(record, slips_doc, verdict_rows):
    """Agreement shape from the real verifier result file.

    The verifier writes swap, correction and label counts in
    its summary and verifier_counts, and no support
    composition. The producer completes its own record from
    those real fields and the final slips and verdict rows,
    using the same counting rules the checklist uses, before
    the record is recorded at source. Nothing is invented: a
    missing count stays missing and agreement fails by name.
    """
    import engine_selfcheck
    enriched = copy.deepcopy(record)
    enriched["counts"] = \
        engine_selfcheck.verifier_reporting_counts(record)
    enriched["support_composition"] = \
        engine_selfcheck.support_composition(
            slips_doc, verdict_rows)
    if "status" not in enriched:
        enriched["status"] = (
            "pass" if record.get("exit_code") == 0
            and not record.get("would_block") else "fail")
    if "failures" not in enriched:
        enriched["failures"] = list(
            record.get("hard_failures") or [])
    enriched["withheld"] = bool(
        record.get("would_block")
        or str(record.get("verdict") or "").upper() == "WITHHELD")
    return enriched


def normalise_acceptance_record(result):
    """Agreement shape from the real acceptance result.

    The acceptance gate returns passed, failures, warnings,
    metrics and the stage matrix. The producer record adds
    the withheld flag derived from passed and the generation
    identity the metrics proved, before recording at source.
    """
    record = copy.deepcopy(result)
    record["withheld"] = not bool(result.get("passed"))
    metrics = result.get("metrics") or {}
    identities = metrics.get("generation_ids") or {}
    values = {str(value) for value in identities.values() if value}
    if len(values) == 1 and metrics.get(
            "generation_identity_proven"):
        record.setdefault("generation_id", values.pop())
    return record


def build_quality_control_from_run_dir(run_dir, *, code_head,
                                       run_date=None,
                                       generation_id=None):
    """Build and write the quality control artefact for a run.

    Failures are gathered from the governing records already
    in the run folder, never from a caller claim: a failing
    validator, release, checklist or acceptance record puts
    its failures into the quality control artefact, which
    then reads fail and withheld. Counts and hashes derive
    from the artefact bytes. The report artefact must already
    exist, so this runs after the final report build.
    """
    artefacts, missing = _load_artefacts(run_dir)
    needed = [name for name in missing
              if name != ARTEFACT_FILES["quality_control"]]
    if needed:
        raise ValueError(
            "quality control artefacts missing: %s"
            % ", ".join(needed))
    generation = generation_id or _generation_from_run_dir(run_dir)
    if not generation:
        raise ValueError("board generation identity is missing")
    date = run_date
    if not date:
        match = re.search(
            r"(\d{4}-\d{2}-\d{2})",
            os.path.basename(os.path.abspath(run_dir)))
        date = match.group(1) if match else None
    if not date:
        raise ValueError("run date is missing")
    failures = []
    for filename in ("validator_record.json", "release_gate.json",
                     "checklist.json", "acceptance_record.json",
                     "engine_selfcheck_result_%s.json" % date):
        path = os.path.join(run_dir, filename)
        if not os.path.exists(path):
            continue
        try:
            record = _read_json_file(path)
        except Exception:
            failures.append("%s is unreadable" % filename)
            continue
        if not isinstance(record, dict):
            continue
        passed = record.get("passed")
        if passed is None and isinstance(
                record.get("final_gate"), dict):
            passed = record["final_gate"].get("pass")
        if passed is None:
            passed = record.get("checklist_pass")
        if passed is None and record.get("verdict"):
            passed = str(record["verdict"]).upper() in (
                "PASS", "PASS_LABELLED", "PASS_WITH_SWAPS")
        if passed is False or record.get("withheld") is True \
                or record.get("would_block") is True:
            named = record.get("failures") or []
            failures.extend(
                "%s: %s" % (filename, item) for item in named)
            if not named:
                failures.append(
                    "%s records a failing or withheld board"
                    % filename)
    path = os.path.join(
        run_dir, ARTEFACT_FILES["quality_control"])
    encoded = write_quality_control_artefact(
        path, artefacts["verdicts"], artefacts["slips"],
        artefacts["report"], generation_id=generation,
        code_head=code_head, run_date=date, failures=failures,
        ledger_path=os.path.join(run_dir, LEDGER_NAME))
    return json.loads(encoded.decode("utf-8"))


def _atomic_write_json(path, document):
    tmp = "%s.tmp.%d" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(document, handle, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def _read_json_file(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _generation_from_run_dir(run_dir):
    try:
        verdicts = _read_json_file(
            os.path.join(run_dir, ARTEFACT_FILES["verdicts"]))
    except (OSError, ValueError):
        return None
    if isinstance(verdicts, dict):
        return verdicts.get("generation_id")
    return None


def quarantine_stale_record(path):
    """Move a stale governing record aside before its gate runs.

    An early return before the producer writes its record then
    leaves no record to bind, instead of an older stamped
    record that binding could still use. The stale bytes stay
    in the run folder under a named suffix for audit.
    """
    if path and os.path.exists(path):
        os.replace(path, str(path) + ".stale")
        return True
    return False


def record_gate_file(name, path, run_dir, *, generation_id=None,
                     ledger_path=None, variant="main"):
    """Phase one for a producer that writes its record file.

    Returns a named status and never raises into the gate
    that just ran. A refused or missing stamp leaves the
    record without producer proof, so agreement later fails
    closed by name instead of passing on hash agreement.
    """
    try:
        record = _read_json_file(path)
        generation = generation_id or (
            record.get("generation_id")
            if isinstance(record, dict) else None) \
            or _generation_from_run_dir(run_dir)
        if isinstance(record, dict) \
                and "producer_gate_stamp" in record:
            return {"status": "already_recorded", "record": name}
        judged_hashes = {}
        missing_judged = []
        for key, filename in _judged_artefact_files(variant):
            artefact_path = os.path.join(run_dir, filename)
            if os.path.isfile(artefact_path):
                with open(artefact_path, "rb") as handle:
                    judged_hashes[key] = hashlib.sha256(
                        handle.read()).hexdigest()
            else:
                missing_judged.append(filename)
        if missing_judged:
            # Staged shape, 2 Jan 2027: coverage and other gate
            # records are produced before canonical slips exist
            # on a withheld board, so there is no judged board
            # to fingerprint yet. Defer by name with no ledger
            # entry. Agreement still fails closed until the
            # same record stamps after the board is written,
            # and a present but malformed board still refuses
            # in record_gate_at_source below.
            return {"status": "deferred", "record": name,
                    "reason": "judged board artefact(s) absent: "
                              "%s; stamp deferred until the "
                              "board is written, no ledger "
                              "entry recorded"
                              % ", ".join(missing_judged)}
        stamped = record_gate_at_source(
            name, record, generation_id=generation,
            ledger_path=ledger_path
            or os.path.join(run_dir, LEDGER_NAME),
            producer=PRODUCERS[name], variant=variant,
            judged_board_fingerprint_sha256=
            _judged_fingerprint_from_run_dir(run_dir, variant),
            judged_artefact_sha256=judged_hashes)
        _atomic_write_json(path, stamped)
        return {"status": "recorded", "record": name,
                "ledger_sequence":
                    stamped["producer_gate_stamp"]
                    ["ledger_sequence"]}
    except Exception as exc:  # noqa: BLE001 - named status
        return {"status": "refused", "record": name,
                "reason": "%s: %s" % (type(exc).__name__, exc)}


def _load_artefacts(run_dir):
    artefacts = {}
    missing = []
    for artefact, filename in ARTEFACT_FILES.items():
        path = os.path.join(run_dir, filename)
        if not os.path.exists(path):
            missing.append(filename)
        else:
            with open(path, "rb") as handle:
                artefacts[artefact] = handle.read()
    return artefacts, missing

def stamp_record_file(name, path, run_dir, *, code_head=None,
                      run_date=None, ledger_path=None):
    """Phase two for a record file once artefacts are frozen.

    Missing artefacts, missing code head or a record with no
    gate entry return a named not ready or refused status and
    write nothing. The record is never laundered onto bytes
    its gate did not judge.
    """
    artefacts, missing = _load_artefacts(run_dir)
    if missing:
        return {"status": "not_ready", "record": name,
                "missing": missing}
    try:
        record = _read_json_file(path)
        if isinstance(record, dict) \
                and "producer_stamp" in record:
            generation = _generation_from_run_dir(run_dir) or \
                record.get("generation_id")
            date_text = run_date or record.get("run_date")
            if not date_text:
                match = re.search(
                    r"(\d{4}-\d{2}-\d{2})",
                    os.path.basename(os.path.abspath(run_dir)))
                date_text = match.group(1) if match else None
            head = code_head or os.environ.get("GOAT_CODE_HEAD") \
                or record.get("code_head")
            failures = verify_producer_stamps(
                {name: record}, artefacts,
                load_ledger(ledger_path
                            or os.path.join(run_dir, LEDGER_NAME)),
                generation_id=generation,
                expected_head=head, run_date=date_text)
            own = [failure for failure in failures
                   if not any(
                       failure.startswith(other + " ")
                       for other in agreement.REQUIRED_RECORDS
                       if other != name)]
            if not own:
                return {"status": "already_stamped",
                        "record": name}
            return {"status": "refused", "record": name,
                    "reason": "; ".join(own)}
        generation = _generation_from_run_dir(run_dir) or (
            record.get("generation_id")
            if isinstance(record, dict) else None)
        date_text = run_date or (
            record.get("run_date")
            if isinstance(record, dict) else None)
        if not date_text:
            match = re.search(
                r"(\d{4}-\d{2}-\d{2})",
                os.path.basename(os.path.abspath(run_dir)))
            date_text = match.group(1) if match else None
        head = code_head or os.environ.get("GOAT_CODE_HEAD") or (
            record.get("code_head")
            if isinstance(record, dict) else None)
        if not generation or not date_text or not head:
            return {"status": "not_ready", "record": name,
                    "missing": [
                        label for label, value in (
                            ("generation_id", generation),
                            ("run_date", date_text),
                            ("code_head", head)) if not value]}
        stamped = stamp_at_source(
            name, record, artefacts=artefacts,
            generation_id=generation, code_head=head,
            run_date=date_text,
            ledger_path=ledger_path
            or os.path.join(run_dir, LEDGER_NAME))
        _atomic_write_json(path, stamped)
        return {"status": "stamped", "record": name,
                "ledger_sequence":
                    stamped["producer_stamp"]["ledger_sequence"]}
    except Exception as exc:  # noqa: BLE001 - named status
        return {"status": "refused", "record": name,
                "reason": "%s: %s" % (type(exc).__name__, exc)}


def build_sequencer_record(receipt, required_receipt, *,
                           run_date, gate_exit_code,
                           require_exit_code, counts=None):
    """Assemble the sequencer governing record at its producer."""
    passed = gate_exit_code == 0 and require_exit_code == 0
    record = {
        "status": "pass" if passed else "fail",
        "exit_code": gate_exit_code,
        "require_exit_code": require_exit_code,
        "run_date": str(run_date),
        "withheld": not passed,
        "failures": [] if passed else [
            "sequencer gate or receipt requirement failed"],
        "qc_sha256": (receipt or {}).get("qc_sha256"),
        "receipt": receipt,
        "required_receipt": required_receipt,
    }
    if counts is not None:
        record["counts"] = dict(counts)
    return record


# Public alias for producer callers that write a record file
# before recording it at source.
atomic_write_json = _atomic_write_json

RECORD_FILE_CANDIDATES = {
    "validator": ("validator_record.json",
                  "validation_record.json"),
    "arbiter_verifier": ("arbiter_verification.json",
                         "board_verification.json"),
    "self_check": ("engine_selfcheck_result_{date}.json",
                   "early_engine_selfcheck_result_{date}.json",
                   "self_check_record.json"),
    # The agreement checklist is the final pass. The named
    # pre-booking pass carries six lawful pending items and
    # governs booking through release composition instead.
    "checklist": ("checklist.json", "early_checklist.json"),
    "release": ("release_gate.json",),
    "coverage": ("coverage_manifest.json",),
    "acceptance": ("acceptance_record.json", "acceptance.json"),
    "sequencer": ("sequencer_record.json",),
}


def _record_candidates(name, run_dir, run_date):
    paths = []
    for pattern in RECORD_FILE_CANDIDATES[name]:
        paths.append(os.path.join(
            run_dir, pattern.format(date=run_date or "")))
    return paths


def _load_record_for_assessment(name, run_dir, run_date):
    for path in _record_candidates(name, run_dir, run_date):
        if os.path.exists(path):
            return _read_json_file(path)
    if name == "arbiter_verifier":
        arbiter_path = os.path.join(run_dir, "arbiter_record.json")
        if os.path.exists(arbiter_path):
            document = _read_json_file(arbiter_path)
            if isinstance(document, dict) and isinstance(
                    document.get("board_verification"), dict):
                return document["board_verification"]
    return None


def bind_run_dir(run_dir, *, code_head=None, run_date=None):
    """Bind every governing record file in one run folder.

    This is the pipeline binding step to run after the
    artefact set is frozen and before delivery. The final
    checklist and acceptance records judge booked codes, so
    this is a pre-delivery proof, never a claim that every
    governing gate passed before booking. Each record
    must already carry its phase one gate entry. Missing,
    not ready and refused records are named per record and
    nothing is laundered. The Arbiter verifier record may
    live nested inside arbiter_record.json, where its
    producer wrote it, and is bound in place there.
    """
    date_text = run_date
    if not date_text:
        match = re.search(
            r"(\d{4}-\d{2}-\d{2})",
            os.path.basename(os.path.abspath(run_dir)))
        date_text = match.group(1) if match else None
    results = {}
    for name in agreement.REQUIRED_RECORDS:
        path = next(
            (candidate for candidate in _record_candidates(
                name, run_dir, date_text)
             if os.path.exists(candidate)), None)
        if path is not None:
            results[name] = stamp_record_file(
                name, path, run_dir, code_head=code_head,
                run_date=date_text)
            continue
        if name == "arbiter_verifier":
            arbiter_path = os.path.join(
                run_dir, "arbiter_record.json")
            if os.path.exists(arbiter_path):
                try:
                    document = _read_json_file(arbiter_path)
                    nested = document.get("board_verification") \
                        if isinstance(document, dict) else None
                    if not isinstance(nested, dict):
                        raise ValueError(
                            "arbiter record carries no nested "
                            "board verification record")
                    artefacts, missing = _load_artefacts(run_dir)
                    if missing:
                        results[name] = {
                            "status": "not_ready", "record": name,
                            "missing": missing}
                        continue
                    generation = _generation_from_run_dir(run_dir)
                    head = code_head or os.environ.get(
                        "GOAT_CODE_HEAD")
                    if not generation or not date_text or not head:
                        results[name] = {
                            "status": "not_ready", "record": name,
                            "missing": [
                                label for label, value in (
                                    ("generation_id", generation),
                                    ("run_date", date_text),
                                    ("code_head", head))
                                if not value]}
                        continue
                    if "producer_stamp" in nested:
                        failures = verify_producer_stamps(
                            {name: nested}, artefacts,
                            load_ledger(os.path.join(
                                run_dir, LEDGER_NAME)),
                            generation_id=generation,
                            expected_head=head,
                            run_date=date_text)
                        own = [failure for failure in failures
                               if not any(
                                   failure.startswith(other + " ")
                                   for other in
                                   agreement.REQUIRED_RECORDS
                                   if other != name)]
                        if own:
                            raise ValueError("; ".join(own))
                        results[name] = {
                            "status": "already_stamped",
                            "record": name,
                            "nested_in": "arbiter_record.json"}
                        continue
                    document["board_verification"] = \
                        stamp_at_source(
                            name, nested, artefacts=artefacts,
                            generation_id=generation,
                            code_head=head, run_date=date_text,
                            ledger_path=os.path.join(
                                run_dir, LEDGER_NAME))
                    _atomic_write_json(arbiter_path, document)
                    results[name] = {
                        "status": "stamped", "record": name,
                        "nested_in": "arbiter_record.json"}
                    continue
                except Exception as exc:  # noqa: BLE001
                    results[name] = {
                        "status": "refused", "record": name,
                        "reason": "%s: %s"
                        % (type(exc).__name__, exc)}
                    continue
        results[name] = {"status": "missing", "record": name}
    return results


def assess_run_dir(run_dir, *, code_head, run_date=None):
    """Assess agreement plus producer proof in one run folder."""
    date_text = run_date
    if not date_text:
        match = re.search(
            r"(\d{4}-\d{2}-\d{2})",
            os.path.basename(os.path.abspath(run_dir)))
        date_text = match.group(1) if match else None
    artefacts, _missing = _load_artefacts(run_dir)
    records = {}
    for name in agreement.REQUIRED_RECORDS:
        record = _load_record_for_assessment(
            name, run_dir, date_text)
        if record is not None:
            records[name] = record
    try:
        entries = load_ledger(os.path.join(run_dir, LEDGER_NAME))
    except ValueError as exc:
        return {"passed": False, "clean_passed": False,
                "failures": [str(exc)], "producer_failures":
                [str(exc)], "warnings": []}
    return assess_fresh_generation(
        generation_id=_generation_from_run_dir(run_dir),
        artefacts=artefacts, records=records,
        expected_head=code_head, run_date=date_text,
        ledger_entries=entries)


def main(argv=None):
    """Bind or assess one run folder from the command line."""
    import argparse
    parser = argparse.ArgumentParser(
        description="Producer stamping for one board generation")
    parser.add_argument("command", choices=(
        "bind", "assess", "quality-control"))
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--code-head", required=True)
    parser.add_argument("--run-date")
    args = parser.parse_args(argv)
    if args.command == "quality-control":
        try:
            result = build_quality_control_from_run_dir(
                args.run_dir, code_head=args.code_head,
                run_date=args.run_date)
        except ValueError as exc:
            print(json.dumps(
                {"passed": False, "reason": str(exc)},
                indent=2, sort_keys=True))
            return 1
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0 if result.get("status") == "pass" else 1
    if args.command == "bind":
        results = bind_run_dir(
            args.run_dir, code_head=args.code_head,
            run_date=args.run_date)
        print(json.dumps(results, indent=2, sort_keys=True))
        return 0 if all(
            result.get("status") in ("stamped", "already_stamped")
            for result in results.values()) else 1
    result = assess_run_dir(
        args.run_dir, code_head=args.code_head,
        run_date=args.run_date)
    print(json.dumps(result, indent=2, sort_keys=True,
                     default=str))
    return 0 if result.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
