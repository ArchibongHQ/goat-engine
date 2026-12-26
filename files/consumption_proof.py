#!/usr/bin/env python3
"""S2 consumption proof standard (25 Dec 2026, lanes 233 and 254).

Peter directive, 14:42 Nigerian time, 25 Dec 2026: fix the six
causes permanently. Cause two: lane stage claims were accepted, so
present but not consumed work was reported as done.

One ledger row per mechanism, bound to one generation and one code
head. A row counts as done only when every part holds:

- status is consumed_proven outright. Present, merged, shadow,
  wired and not_done are stages. Any of them fails the gate as
  status_not_done unless a valid Peter ruling covers the row, and
  a ruled row is disclosed, never done.
- the ledger carries a producer stamp. The producer that froze the
  board artefacts stamps the ledger with its name, the source
  artefacts and their hashes, and a stamp hash over the ledger
  bytes. A hand-written ledger with no stamp, or a ledger edited
  after stamping, refuses by name.
- evidence is structured, never bare text. Caller trace carries an
  evidence kind and hash. Artefact and board reflection carry the
  artefact hash and the readback value. The mutation control
  carries a replay artefact hash and before and after hashes that
  differ. The checker judges these records; the wiring contract
  below is what makes them producer-generated rather than asserted.
- counts carry every layer and one unit: gap, queried, answered,
  returned, preserved, parsed, accepted, joined, consumed,
  affected, missing. Missing equals gap minus consumed. Queried
  cannot exceed gap plus the named requery count.
- zero consumed fails unless a ruling on that exact row names
  Peter Archibong exactly as decider, a ruling date that parses
  and is not in the future, a scope naming the generation, and an
  expiry or review date today or later in Nigerian time. A ruled
  row needs mechanism, counts, unit, ruling and a disclosed reader
  sentence. The verdict prints which proof fields are absent under
  the ruling, so the gap stays visible.
- the caller supplies the expected generation and head from the
  board generation record. A ledger binding only to itself refuses.

Wiring contract, merge train, serialised behind the suite owner.
The board producer writes consumption_ledger.json beside
board_generation.json from frozen artefacts, with hashes, readback
field values, census counts and the mutation replay hash, then
stamps it with stamp_ledger. Release gate imports this checker
beside the AI Mode census, adds a consumption_proof check bound to
the expected generation and head, and withholds naming mechanism
and failure code. The checklist reads the same verdict file and
hash and never recomputes a second verdict. The booker refuses
through release gate composition before journal entry or code
minting when the verdict failed or is absent. Receipts carry the
ledger hash beside the generation identity. Until that wiring
lands and a fresh held board carries the ledger, this is a proven
checker, not a proven gate, and permanent is not claimed.
"""
import copy
import hashlib
import json
import re
import sys
from datetime import date, datetime
from zoneinfo import ZoneInfo

__all__ = ["check_consumption_ledger", "stamp_ledger",
           "COUNT_FIELDS", "STATUS_WORDS"]

SCHEMA = "consumption-ledger-v1"
COUNT_FIELDS = (
    "gap", "queried", "answered", "returned", "preserved", "parsed",
    "accepted", "joined", "consumed", "affected", "missing",
)
CHAIN = (
    "queried", "answered", "returned", "preserved", "parsed",
    "accepted", "joined", "consumed", "affected",
)
STATUS_WORDS = ("present", "merged", "shadow", "wired",
                "consumed_proven", "not_done")
PROOF_FIELDS = ("caller_trace", "artefact", "board_reflection",
                "mutation_control")
_HASH = re.compile(r"^[0-9a-f]{64}$")


def _fail(failures, mechanism_id, code, message):
    failures.append({"mechanism_id": mechanism_id, "code": code,
                     "message": message})


def _is_count(value):
    return isinstance(value, int) and not isinstance(value, bool) \
        and value >= 0


def _is_hash(value):
    return isinstance(value, str) and bool(_HASH.match(value))


def _today_lagos():
    return datetime.now(ZoneInfo("Africa/Lagos")).date()


def _stamp_hash(ledger):
    body = copy.deepcopy(ledger)
    stamp = body.get("producer_stamp")
    if isinstance(stamp, dict):
        stamp.pop("stamp_sha256", None)
    raw = json.dumps(body, sort_keys=True,
                     separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def stamp_ledger(ledger, producer, generated_from):
    """Producer side: stamp a ledger built from frozen artefacts.

    generated_from names each source artefact with its sha256.
    The stamp hash covers the whole ledger, so any later edit to a
    row, count or binding refuses at check time.
    """
    stamped = copy.deepcopy(ledger)
    stamped["producer_stamp"] = {
        "producer": producer,
        "generated_from": generated_from,
    }
    stamped["producer_stamp"]["stamp_sha256"] = _stamp_hash(stamped)
    return stamped


def _check_stamp(ledger, failures):
    stamp = ledger.get("producer_stamp")
    if not isinstance(stamp, dict) \
            or not str(stamp.get("producer") or "").strip():
        _fail(failures, "", "producer_stamp_missing",
              "The ledger has no producer stamp, so it reads as "
              "hand-written. Only the board producer stamps a "
              "ledger, from frozen artefacts.")
        return
    sources = stamp.get("generated_from")
    if not isinstance(sources, list) or not sources or any(
            not isinstance(s, dict)
            or not str(s.get("path") or "").strip()
            or not _is_hash(s.get("sha256")) for s in sources):
        _fail(failures, "", "producer_stamp_sources_invalid",
              "The producer stamp does not name source artefacts "
              "with sha256 hashes.")
    if stamp.get("stamp_sha256") != _stamp_hash(ledger):
        _fail(failures, "", "producer_stamp_mismatch",
              "The stamp hash does not match the ledger bytes. "
              "The ledger was edited after stamping, or the stamp "
              "was copied from another ledger.")


def _parse_date(value):
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def _ruling_valid(row, mechanism_id, ledger, today, failures):
    """True only for a complete, live ruling on this exact row."""
    ruling = row.get("ruling")
    if not isinstance(ruling, dict):
        return False
    ok = True
    if ruling.get("mechanism_id") != mechanism_id:
        _fail(failures, mechanism_id, "ruling_row_mismatch",
              "The ruling names a different row, so it cannot "
              "excuse this mechanism.")
        ok = False
    if ruling.get("decided_by") != "Peter Archibong":
        _fail(failures, mechanism_id, "ruling_decider_invalid",
              "The ruling decider is not exactly Peter Archibong. "
              "A lane cannot rule its own gap away.")
        ok = False
    ruling_date = _parse_date(ruling.get("date"))
    if ruling_date is None:
        _fail(failures, mechanism_id, "ruling_date_invalid",
              "The ruling date does not parse as a date.")
        ok = False
    elif ruling_date > today:
        _fail(failures, mechanism_id, "ruling_date_future",
              "The ruling date is in the future, so the ruling "
              "cannot cover this board.")
        ok = False
    scope = str(ruling.get("scope") or "")
    if str(ledger.get("generation_id") or "") not in scope:
        _fail(failures, mechanism_id, "ruling_scope_unbound",
              "The ruling scope does not name this generation, so "
              "it does not cover this board.")
        ok = False
    expiry = _parse_date(ruling.get("expiry")
                         or ruling.get("review_date"))
    if expiry is None:
        _fail(failures, mechanism_id, "ruling_expiry_invalid",
              "The ruling has no readable expiry or review date.")
        ok = False
    elif expiry < today:
        _fail(failures, mechanism_id, "ruling_expired",
              "The ruling expired before today in Nigerian time, "
              "so zero consumed stands unexcused.")
        ok = False
    return ok


def _check_counts(row, mechanism_id, failures):
    counts = row.get("counts") or {}
    if not str(row.get("unit") or "").strip():
        _fail(failures, mechanism_id, "unit_missing",
              "The counts carry no unit, so the denominator "
              "cannot be read. Name what one count means.")
    for field in COUNT_FIELDS:
        if field not in counts:
            _fail(failures, mechanism_id, "count_missing",
                  "The counts have no %s layer." % field)
        elif not _is_count(counts[field]):
            _fail(failures, mechanism_id, "count_invalid",
                  "The %s count is not a whole number at or above "
                  "zero." % field)
    for earlier, later in zip(CHAIN, CHAIN[1:]):
        if _is_count(counts.get(earlier)) \
                and _is_count(counts.get(later)) \
                and counts[later] > counts[earlier]:
            _fail(failures, mechanism_id, "count_chain_broken",
                  "%s is %d and %s before it is %d. A later layer "
                  "cannot hold more than the layer before it."
                  % (later, counts[later], earlier, counts[earlier]))
    requeries = counts.get("requeries", 0)
    if not _is_count(requeries):
        _fail(failures, mechanism_id, "count_invalid",
              "The requeries count is not a whole number at or "
              "above zero.")
        requeries = 0
    if _is_count(counts.get("gap")) and _is_count(counts.get("queried")) \
            and counts["queried"] > counts["gap"] + requeries:
        _fail(failures, mechanism_id, "queried_exceeds_gap",
              "Queried is %d, gap is %d and named requeries are "
              "%d. Queries cannot exceed the gap they fill plus "
              "named requeries."
              % (counts["queried"], counts["gap"], requeries))
    if _is_count(counts.get("gap")) \
            and _is_count(counts.get("consumed")) \
            and _is_count(counts.get("missing")) \
            and counts["missing"] != counts["gap"] - counts["consumed"]:
        _fail(failures, mechanism_id, "missing_denominator_broken",
              "Missing is %d, gap is %d and consumed is %d. "
              "Missing must equal gap minus consumed, in the "
              "named unit."
              % (counts["missing"], counts["gap"],
                 counts["consumed"]))
    return counts


def _absent_proof_fields(row):
    absent = []
    trace = row.get("caller_trace") or {}
    if not str(trace.get("entrypoint") or "").strip():
        absent.append("caller_trace")
    artefact = row.get("artefact") or {}
    if not str(artefact.get("path") or "").strip():
        absent.append("artefact")
    reflection = row.get("board_reflection") or {}
    if not str(reflection.get("artefact") or "").strip() \
            or reflection.get("value") in (None, "", 0, False):
        absent.append("board_reflection")
    if not isinstance(row.get("mutation_control"), dict):
        absent.append("mutation_control")
    return absent


def _check_proof_fields(row, mechanism_id, failures):
    trace = row.get("caller_trace") or {}
    path = trace.get("production_path") or []
    if not str(trace.get("entrypoint") or "").strip() \
            or not [p for p in path if str(p).strip()]:
        _fail(failures, mechanism_id, "caller_trace_missing",
              "No caller trace names an entrypoint and a "
              "production path, so nothing proves the mechanism "
              "is called.")
    elif trace.get("evidence_kind") not in ("runtime_trace",
                                            "import_graph") \
            or not _is_hash(trace.get("evidence_sha256")):
        _fail(failures, mechanism_id, "caller_trace_evidence_missing",
              "The caller trace carries no evidence kind and hash. "
              "Asserted paths are not a trace.")

    artefact = row.get("artefact") or {}
    if not str(artefact.get("path") or "").strip() \
            or not str(artefact.get("field") or "").strip():
        _fail(failures, mechanism_id, "artefact_field_missing",
              "No artefact path and field name where the value "
              "lands.")
    elif not _is_hash(artefact.get("sha256")) \
            or artefact.get("readback_value") in (None, ""):
        _fail(failures, mechanism_id, "artefact_hash_missing",
              "The artefact carries no sha256 and readback value, "
              "so the field claim cannot be checked against the "
              "frozen bytes.")

    reflection = row.get("board_reflection") or {}
    if not str(reflection.get("artefact") or "").strip() \
            or not str(reflection.get("field") or "").strip():
        _fail(failures, mechanism_id, "board_reflection_missing",
              "No board artefact and field name where the reader "
              "sees the value.")
    elif reflection.get("value") in (None, "", 0, False):
        _fail(failures, mechanism_id, "board_reflection_null",
              "The board reflection value is empty, zero or "
              "false. The value was computed and never reached "
              "the board.")
    elif not _is_hash(reflection.get("sha256")):
        _fail(failures, mechanism_id, "board_reflection_hash_missing",
              "The board reflection carries no artefact sha256, "
              "so the reader value cannot be checked against "
              "the frozen board bytes.")

    control = row.get("mutation_control")
    if not isinstance(control, dict):
        _fail(failures, mechanism_id, "mutation_control_missing",
              "No mutation or removal control is recorded, so "
              "consumption is claimed and not proven.")
        return
    for field in ("kind", "target", "expected_effect",
                  "observed_effect"):
        if not str(control.get(field) or "").strip():
            _fail(failures, mechanism_id,
                  "mutation_control_field_missing",
                  "The mutation control is missing its %s." % field)
    if control.get("kind") not in ("removal", "mutation"):
        _fail(failures, mechanism_id, "mutation_control_kind",
              "The control kind must be removal or mutation.")
    if not str(control.get("replay_artefact") or "").strip() \
            or not _is_hash(control.get("replay_sha256")) \
            or not _is_hash(control.get("before_sha256")) \
            or not _is_hash(control.get("after_sha256")):
        _fail(failures, mechanism_id, "mutation_replay_hash_missing",
              "The mutation control carries no replay artefact "
              "hash and before and after hashes. An observed "
              "effect in words alone is an assertion.")
    elif control["before_sha256"] == control["after_sha256"]:
        _fail(failures, mechanism_id, "mutation_control_failed",
              "Before and after hashes are identical, so removing "
              "the value moved nothing.")
    if control.get("passed") is not True \
            or str(control.get("observed_effect") or "").strip() \
            .lower() in ("", "no change", "nothing changed"):
        _fail(failures, mechanism_id, "mutation_control_failed",
              "Removing or mutating the value did not move the "
              "output, so the value is not consumed.")


def _check_row(row, ledger, today, failures):
    mechanism_id = str(row.get("mechanism_id") or "").strip()
    if not mechanism_id:
        _fail(failures, "", "mechanism_id_missing",
              "A ledger row has no mechanism name.")
        return "failed", []
    before = len(failures)

    claimed = row.get("claimed_done")
    if "claimed_done" in row and not isinstance(claimed, bool):
        _fail(failures, mechanism_id, "claimed_done_not_boolean",
              "claimed_done must be a real boolean. A string "
              "that reads false is not a stage record.")

    if row.get("generation_id") != ledger.get("generation_id"):
        _fail(failures, mechanism_id, "generation_mismatch",
              "The row binds generation %r and the ledger binds %r."
              % (row.get("generation_id"), ledger.get("generation_id")))
    if row.get("head") != ledger.get("head"):
        _fail(failures, mechanism_id, "head_mismatch",
              "The row binds head %r and the ledger binds %r."
              % (row.get("head"), ledger.get("head")))

    counts = _check_counts(row, mechanism_id, failures)
    consumed = counts.get("consumed")
    status = row.get("status")
    if status not in STATUS_WORDS:
        _fail(failures, mechanism_id, "status_unknown",
              "Status %r is not in the agreed vocabulary." % (status,))

    ruled = False
    if _is_count(consumed) and consumed == 0:
        ruled = _ruling_valid(row, mechanism_id, ledger, today,
                              failures)
        if ruled and (claimed is True or status == "consumed_proven"):
            _fail(failures, mechanism_id, "ruled_row_claimed_done",
                  "A ruled zero-consumed row is disclosed, never "
                  "done.")
            ruled = False
        if ruled and not str(row.get("disclosed_sentence")
                             or "").strip():
            _fail(failures, mechanism_id, "disclosed_sentence_missing",
                  "A ruled row needs the reader sentence that "
                  "discloses the gap on the board.")
            ruled = False
        if not ruled:
            _fail(failures, mechanism_id, "zero_consumed",
                  "Consumed is zero and no complete live Peter "
                  "ruling for this exact row and generation is "
                  "recorded. The gate fails.")
    elif "ruling" in row:
        _ruling_valid(row, mechanism_id, ledger, today, failures)

    if ruled:
        absent = _absent_proof_fields(row)
        if len(failures) > before:
            return "failed", absent
        return "ruled", absent

    if status in STATUS_WORDS and status != "consumed_proven":
        _fail(failures, mechanism_id, "status_not_done",
              "Status %s is a stage, not done. Done requires "
              "consumed_proven outright, claimed or not." % status)
    if status == "consumed_proven" and claimed is False:
        _fail(failures, mechanism_id, "claimed_done_contradiction",
              "Status claims consumed_proven and claimed_done "
              "says false. The row contradicts itself.")
    _check_proof_fields(row, mechanism_id, failures)

    if len(failures) > before:
        return "failed", []
    return "done", []


def check_consumption_ledger(ledger, expected_generation_id=None,
                             expected_head=None, today=None):
    """Judge one consumption ledger. Returns a plain verdict dict.

    expected_generation_id and expected_head come from the board
    generation record, supplied by the gate caller. today defaults
    to the Nigerian date and is injectable for replay tests.
    """
    failures = []
    if today is None:
        today = _today_lagos()
    if not isinstance(ledger, dict) or ledger.get("schema") != SCHEMA:
        _fail(failures, "", "schema_mismatch",
              "The ledger schema is not %s." % SCHEMA)
        return {"passed": False, "done": [], "ruled": [],
                "ruled_absent_proof_fields": {},
                "failures": failures}
    for field in ("generation_id", "head"):
        if not str(ledger.get(field) or "").strip():
            _fail(failures, "", "ledger_binding_missing",
                  "The ledger does not bind its %s." % field)
    if expected_generation_id is not None \
            and ledger.get("generation_id") != expected_generation_id:
        _fail(failures, "", "expected_generation_mismatch",
              "The ledger binds generation %r and the board "
              "generation record binds %r."
              % (ledger.get("generation_id"), expected_generation_id))
    if expected_head is not None \
            and ledger.get("head") != expected_head:
        _fail(failures, "", "expected_head_mismatch",
              "The ledger binds head %r and the board generation "
              "record binds %r."
              % (ledger.get("head"), expected_head))
    _check_stamp(ledger, failures)
    rows = ledger.get("rows")
    if not isinstance(rows, list) or not rows:
        _fail(failures, "", "rows_missing",
              "The ledger has no mechanism rows.")
        rows = []
    seen = set()
    done, ruled, ruled_absent = [], [], {}
    for row in rows:
        if not isinstance(row, dict):
            _fail(failures, "", "row_invalid",
                  "A ledger row is not a record.")
            continue
        mechanism_id = str(row.get("mechanism_id") or "").strip()
        if mechanism_id and mechanism_id in seen:
            _fail(failures, mechanism_id, "mechanism_duplicated",
                  "The mechanism appears twice in one ledger.")
            continue
        seen.add(mechanism_id)
        verdict, absent = _check_row(row, ledger, today, failures)
        if verdict == "done":
            done.append(mechanism_id)
        elif verdict == "ruled":
            ruled.append(mechanism_id)
            ruled_absent[mechanism_id] = absent
    return {"passed": not failures, "done": done, "ruled": ruled,
            "ruled_absent_proof_fields": ruled_absent,
            "failures": failures}


def main(argv):
    if len(argv) not in (2, 4):
        print("Usage: consumption_proof.py LEDGER.json "
              "[EXPECTED_GENERATION EXPECTED_HEAD]")
        return 2
    try:
        with open(argv[1], encoding="utf-8") as handle:
            ledger = json.load(handle)
    except (OSError, ValueError) as error:
        print("The ledger could not be read: %s" % error)
        return 2
    expected = {}
    if len(argv) == 4:
        expected = {"expected_generation_id": argv[2],
                    "expected_head": argv[3]}
    result = check_consumption_ledger(ledger, **expected)
    for name in result["done"]:
        print("Done and consumed: %s." % name)
    for name in result["ruled"]:
        absent = ", ".join(
            result["ruled_absent_proof_fields"].get(name) or []) \
            or "none"
        print("Zero consumed, disclosed under a Peter ruling, "
              "not done: %s. Absent proof fields under the "
              "ruling: %s." % (name, absent))
    for failure in result["failures"]:
        print("Fail %s: %s" % (failure["mechanism_id"] or "ledger",
                               failure["message"]))
    print("Consumption gate %s." % ("passed" if result["passed"]
                                   else "failed"))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
