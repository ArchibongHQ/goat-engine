#!/usr/bin/env python3
"""S2 consumption proof standard (25 Dec 2026, lane 233).

Peter directive, 14:42 Nigerian time, 25 Dec 2026: fix the six
causes permanently. Cause two: lane stage claims were accepted, so
present but not consumed work was reported as done.

This checker is the gate for that claim. One ledger row per
mechanism. A row is done only when all of these hold on the same
generation and the same code head:

- status is consumed_proven. The words present, merged, shadow and
  wired name real stages, and none of them means done.
- a caller trace names the entrypoint and the production path that
  calls the mechanism. A file existing in the tree is not a caller.
- an artefact path and field name where the value lands.
- board reflection names the board artefact and field, with a real
  value. A null reflection is the lawful pool defect: the pool was
  computed, the manifest stayed empty, and nothing shipped.
- counts carry every layer: gap, queried, answered, returned,
  preserved, parsed, accepted, joined, consumed, affected, missing.
  Consumed above zero is required. Zero consumed fails the gate
  unless a Peter ruling for that exact row, with date, scope and
  expiry or review date, is recorded in the row. A ruled row passes
  the gate as disclosed and ruled. It never counts as done.
- a mutation or removal control names its target, the expected
  effect, the observed effect, and passed true. Removing the value
  must move the output, or consumption is not proven.

The checker judges records. It never invents a count, a caller or a
ruling, and a missing field fails by name instead of passing quietly.
"""
import json
import sys
from datetime import date

__all__ = ["check_consumption_ledger", "COUNT_FIELDS", "STATUS_WORDS"]

SCHEMA = "consumption-ledger-v1"
COUNT_FIELDS = (
    "gap", "queried", "answered", "returned", "preserved", "parsed",
    "accepted", "joined", "consumed", "affected", "missing",
)
# Each layer can only hold what the layer before it handed over.
CHAIN = (
    "queried", "answered", "returned", "preserved", "parsed",
    "accepted", "joined", "consumed", "affected",
)
STATUS_WORDS = ("present", "merged", "shadow", "wired",
                "consumed_proven", "not_done")


def _fail(failures, mechanism_id, code, message):
    failures.append({"mechanism_id": mechanism_id, "code": code,
                     "message": message})


def _is_count(value):
    return isinstance(value, int) and not isinstance(value, bool) \
        and value >= 0


def _ruling_valid(row, mechanism_id, failures):
    """Return True only for a complete ruling on this exact row."""
    ruling = row.get("ruling")
    if not isinstance(ruling, dict):
        return False
    ok = True
    if ruling.get("mechanism_id") != mechanism_id:
        _fail(failures, mechanism_id, "ruling_row_mismatch",
              "The ruling names a different row, so it cannot excuse "
              "this mechanism.")
        ok = False
    if "Peter" not in str(ruling.get("decided_by") or ""):
        _fail(failures, mechanism_id, "ruling_decider_missing",
              "The ruling does not name Peter as the decider.")
        ok = False
    for field in ("date", "scope"):
        if not str(ruling.get(field) or "").strip():
            _fail(failures, mechanism_id, "ruling_field_missing",
                  "The ruling is missing its %s." % field)
            ok = False
    expiry = ruling.get("expiry") or ruling.get("review_date")
    if not str(expiry or "").strip():
        _fail(failures, mechanism_id, "ruling_expiry_missing",
              "The ruling has no expiry or review date.")
        ok = False
    else:
        try:
            date.fromisoformat(str(expiry)[:10])
        except ValueError:
            _fail(failures, mechanism_id, "ruling_expiry_invalid",
                  "The ruling expiry is not a readable date.")
            ok = False
    return ok


def _check_row(row, ledger, failures):
    mechanism_id = str(row.get("mechanism_id") or "").strip()
    if not mechanism_id:
        _fail(failures, "", "mechanism_id_missing",
              "A ledger row has no mechanism name.")
        return "failed"
    before = len(failures)

    status = row.get("status")
    if status not in STATUS_WORDS:
        _fail(failures, mechanism_id, "status_unknown",
              "Status %r is not in the agreed vocabulary." % (status,))
    elif status != "consumed_proven" and row.get("claimed_done"):
        _fail(failures, mechanism_id, "status_not_done",
              "Status %s is a stage, not done. Present, merged, "
              "shadow and wired never count as done." % status)

    if row.get("generation_id") != ledger.get("generation_id"):
        _fail(failures, mechanism_id, "generation_mismatch",
              "The row binds generation %r and the ledger binds %r."
              % (row.get("generation_id"), ledger.get("generation_id")))
    if row.get("head") != ledger.get("head"):
        _fail(failures, mechanism_id, "head_mismatch",
              "The row binds head %r and the ledger binds %r."
              % (row.get("head"), ledger.get("head")))

    trace = row.get("caller_trace") or {}
    path = trace.get("production_path") or []
    if not str(trace.get("entrypoint") or "").strip() \
            or not [p for p in path if str(p).strip()]:
        _fail(failures, mechanism_id, "caller_trace_missing",
              "No caller trace names an entrypoint and a production "
              "path, so nothing proves the mechanism is called.")

    artefact = row.get("artefact") or {}
    if not str(artefact.get("path") or "").strip() \
            or not str(artefact.get("field") or "").strip():
        _fail(failures, mechanism_id, "artefact_field_missing",
              "No artefact path and field name where the value lands.")

    reflection = row.get("board_reflection") or {}
    if not str(reflection.get("artefact") or "").strip() \
            or not str(reflection.get("field") or "").strip():
        _fail(failures, mechanism_id, "board_reflection_missing",
              "No board artefact and field name where the reader "
              "sees the value.")
    elif reflection.get("value") is None \
            or reflection.get("value") == "":
        _fail(failures, mechanism_id, "board_reflection_null",
              "The board reflection value is empty. The value was "
              "computed and never reached the board.")

    counts = row.get("counts") or {}
    for field in COUNT_FIELDS:
        if field not in counts:
            _fail(failures, mechanism_id, "count_missing",
                  "The counts have no %s layer." % field)
        elif not _is_count(counts[field]):
            _fail(failures, mechanism_id, "count_invalid",
                  "The %s count is not a whole number at or above "
                  "zero." % field)
    for earlier, later in zip(CHAIN, CHAIN[1:]):
        if _is_count(counts.get(earlier)) and _is_count(counts.get(later)) \
                and counts[later] > counts[earlier]:
            _fail(failures, mechanism_id, "count_chain_broken",
                  "%s is %d and %s before it is %d. A later layer "
                  "cannot hold more than the layer before it."
                  % (later, counts[later], earlier, counts[earlier]))

    control = row.get("mutation_control")
    if not isinstance(control, dict):
        _fail(failures, mechanism_id, "mutation_control_missing",
              "No mutation or removal control is recorded, so "
              "consumption is claimed and not proven.")
    else:
        for field in ("kind", "target", "expected_effect",
                      "observed_effect"):
            if not str(control.get(field) or "").strip():
                _fail(failures, mechanism_id,
                      "mutation_control_field_missing",
                      "The mutation control is missing its %s." % field)
        if control.get("kind") not in ("removal", "mutation"):
            _fail(failures, mechanism_id, "mutation_control_kind",
                  "The control kind must be removal or mutation.")
        if control.get("passed") is not True \
                or str(control.get("observed_effect") or "").strip() \
                .lower() in ("", "no change", "nothing changed"):
            _fail(failures, mechanism_id, "mutation_control_failed",
                  "Removing or mutating the value did not move the "
                  "output, so the value is not consumed.")

    consumed = counts.get("consumed")
    ruled = False
    if _is_count(consumed) and consumed == 0:
        ruled = _ruling_valid(row, mechanism_id, failures)
        if not ruled:
            _fail(failures, mechanism_id, "zero_consumed",
                  "Consumed is zero and no complete Peter ruling for "
                  "this exact row is recorded. The gate fails.")
        elif row.get("claimed_done") or status == "consumed_proven":
            _fail(failures, mechanism_id, "ruled_row_claimed_done",
                  "A ruled zero-consumed row is disclosed, never done.")
            ruled = False
    elif "ruling" in row:
        _ruling_valid(row, mechanism_id, failures)

    if len(failures) > before:
        return "failed"
    return "ruled" if ruled else "done"


def check_consumption_ledger(ledger):
    """Judge one consumption ledger. Returns a plain verdict dict."""
    failures = []
    if not isinstance(ledger, dict) or ledger.get("schema") != SCHEMA:
        _fail(failures, "", "schema_mismatch",
              "The ledger schema is not %s." % SCHEMA)
        return {"passed": False, "done": [], "ruled": [],
                "failures": failures}
    for field in ("generation_id", "head"):
        if not str(ledger.get(field) or "").strip():
            _fail(failures, "", "ledger_binding_missing",
                  "The ledger does not bind its %s." % field)
    rows = ledger.get("rows")
    if not isinstance(rows, list) or not rows:
        _fail(failures, "", "rows_missing",
              "The ledger has no mechanism rows.")
        rows = []
    seen = set()
    done, ruled = [], []
    for row in rows:
        if not isinstance(row, dict):
            _fail(failures, "", "row_invalid", "A ledger row is not "
                  "a record.")
            continue
        mechanism_id = str(row.get("mechanism_id") or "").strip()
        if mechanism_id and mechanism_id in seen:
            _fail(failures, mechanism_id, "mechanism_duplicated",
                  "The mechanism appears twice in one ledger.")
            continue
        seen.add(mechanism_id)
        verdict = _check_row(row, ledger, failures)
        if verdict == "done":
            done.append(mechanism_id)
        elif verdict == "ruled":
            ruled.append(mechanism_id)
    return {"passed": not failures, "done": done, "ruled": ruled,
            "failures": failures}


def main(argv):
    if len(argv) != 2:
        print("Usage: consumption_proof.py LEDGER.json")
        return 2
    try:
        with open(argv[1], encoding="utf-8") as handle:
            ledger = json.load(handle)
    except (OSError, ValueError) as error:
        print("The ledger could not be read: %s" % error)
        return 2
    result = check_consumption_ledger(ledger)
    for name in result["done"]:
        print("Done and consumed: %s." % name)
    for name in result["ruled"]:
        print("Zero consumed, disclosed under a Peter ruling, "
              "not done: %s." % name)
    for failure in result["failures"]:
        print("Fail %s: %s" % (failure["mechanism_id"] or "ledger",
                               failure["message"]))
    print("Consumption gate %s." % ("passed" if result["passed"]
                                   else "failed"))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
