#!/usr/bin/env python3
"""Delivery gate (weekly-review fix item 10, 6 Dec 2026) — the hard choke
point between the checklist and delivery.

The hole it closes: the WITHHELD policy (Peter, 1 Dec 2026 ~18:03 WAT)
already required a WITHHELD page on any failed gate, and
run_checklist.py --final already exited 1 on the 5 Dec board (12
blocking FAILs, validator exit -9) — but nothing in code consumed that
result. The run agent was supposed to emit the WITHHELD page manually,
and on 5 Dec the board shipped anyway: report.html built 18:04 WAT,
after the 17:39 checklist failure, with the duplicate codes and the
unvalidated board inside it. The 6 Dec board is blocked the same way
right now (validator exit -9 in its checklist, verifier WITHHELD) and
correctly did NOT ship — because a human held it, not because code did.

This gate is the code that holds it. The pipeline MUST call it after
run_checklist.py --final and before build_report.py / any delivery:

    python3 delivery_gate.py <run-dir> --emit-withheld

Exit 0 = SHIP (validator completed cleanly and no blocking gate failed).
Exit 3 = WITHHELD (do NOT build or deliver the normal board; with
--emit-withheld the WITHHELD event + page are emitted via
emit_withheld.py, and the delivery step sends withheld.html instead).

Fail-closed: a missing or corrupt checklist.json, a missing validator
result (validator_exit null / no validator_complete flag and no
evidence the validator ran), a non-zero validator exit (including
killed/OOM, e.g. exit -9), or a validator that produced no RESULT line
all mean WITHHELD. No validator result = no normal board, no exceptions.

Scope: the validator-incomplete rule is the item-10 hard gate. The
blocking-FAIL / blocking-PENDING rule is NOT new — it is the
pre-existing WITHHELD policy, now enforced mechanically instead of by
a manual agent step (rep-deliver PENDING stays exempt: it is PENDING
by design at checklist time and closes at delivery).
"""
# Weekly-review fix 10 (6 Dec 2026).
import json
import os
import sys

# Checklist items whose FAIL evidence names the validator not completing.
# Used only as a fallback for checklists written before run_checklist.py
# recorded validator_complete (5/6 Dec checklists predate the field).
_VALIDATOR_ITEM_IDS = ("an-no-under", "an-dnb", "an-halves", "an-rule21",
                       "an-score", "slip-validate", "slip-build")
_INCOMPLETE_MARKERS = ("did not complete", "did not run", "no RESULT line")


def load_checklist(run_dir):
    """(checklist dict, error or None). Error is a WITHHELD reason."""
    path = os.path.join(run_dir, "checklist.json")
    if not os.path.exists(path):
        return None, "no checklist.json in %s — the gate never ran" % run_dir
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (ValueError, UnicodeDecodeError, OSError) as exc:
        return None, "checklist.json unreadable (%s)" % exc
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        return None, "checklist.json has no 'items' list"
    return data, None


def validator_incomplete_reasons(checklist):
    """Reasons the validator did not complete, [] when it completed.

    Completed means: validator_exit == 0 AND the run recorded
    validator_complete (new field, written by the fixed
    run_checklist.py). For older checklists without the field, fall
    back to the evidence: a non-zero exit, or any validator item
    FAILing with a did-not-complete marker, means incomplete.
    A null/missing validator_exit is incomplete, never a pass.
    """
    reasons = []
    val_exit = checklist.get("validator_exit")
    if val_exit is None:
        reasons.append("no validator result recorded (validator_exit is "
                       "null) — fail-closed: no normal board")
        return reasons
    if val_exit != 0:
        reasons.append("validator exit %s (non-zero — killed/OOM/failed; "
                       "-9 is the OOM kill seen on 5/6 Dec)" % (val_exit,))
    complete = checklist.get("validator_complete")
    if complete is False:
        reasons.append("validator did not complete (no RESULT line)")
    elif complete is None:
        # Pre-field checklist: infer from the validator items' evidence.
        for item in checklist.get("items", []):
            if not isinstance(item, dict):
                continue
            if item.get("id") in _VALIDATOR_ITEM_IDS \
                    and item.get("status") == "FAIL":
                ev = str(item.get("evidence") or "")
                if any(m in ev for m in _INCOMPLETE_MARKERS):
                    reasons.append(
                        "validator did not complete (%s: %s)"
                        % (item.get("id"), ev[:120]))
                    break
    return reasons


def blocking_failure_reasons(checklist):
    """Blocking FAIL / PENDING items (WITHHELD policy, pre-existing)."""
    reasons = []
    for item in checklist.get("items", []):
        if not isinstance(item, dict):
            continue
        if not item.get("blocking"):
            continue
        if item.get("status") == "FAIL":
            reasons.append("blocking FAIL %s: %s"
                           % (item.get("id"),
                              str(item.get("evidence") or "")[:160]))
        elif item.get("status") == "PENDING" and item.get("id") != "rep-deliver":
            reasons.append("blocking PENDING %s: %s"
                           % (item.get("id"),
                              str(item.get("evidence") or "")[:160]))
    return reasons


def decide(run_dir):
    """("SHIP"|"WITHHELD", [reasons]). Pure decision over checklist.json.

    Fix-round M2: malformed items never crash the gate — a non-dict
    entry is a WITHHELD reason, not an AttributeError — and an empty
    items list with a clean validator is WITHHELD (SHIP on zero
    evidence would certify a board nothing checked).
    """
    checklist, err = load_checklist(run_dir)
    if err:
        return "WITHHELD", [err]
    items = checklist.get("items", [])
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            return "WITHHELD", [
                "checklist item %d is not an object (%s) — the checklist "
                "is malformed; fail-closed: no normal board"
                % (i, type(item).__name__)]
    if not items:
        return "WITHHELD", [
            "checklist has no items — zero evidence the board was "
            "checked; fail-closed: no normal board"]
    reasons = validator_incomplete_reasons(checklist)
    reasons += blocking_failure_reasons(checklist)
    if reasons:
        return "WITHHELD", reasons
    return "SHIP", []


def main(argv=None):
    ap = __import__("argparse").ArgumentParser(
        description="Delivery gate: SHIP (exit 0) or WITHHELD (exit 3). "
                    "Run after run_checklist.py --final, before delivery.")
    ap.add_argument("run_dir")
    ap.add_argument("--emit-withheld", action="store_true",
                    help="on WITHHELD, also emit the WITHHELD event + page "
                         "via emit_withheld.py (same dir)")
    ap.add_argument("--run-date", default=None)
    ap.add_argument("--ledger", default=None,
                    help="delivery ledger file for the WITHHELD notice "
                         "(default: emit_withheld's default)")
    args = ap.parse_args(argv)
    decision, reasons = decide(args.run_dir)
    if decision == "SHIP":
        print("DELIVERY GATE: SHIP — validator completed (exit 0), no "
              "blocking gate failed")
        return 0
    print("DELIVERY GATE: WITHHELD — normal board must NOT ship:")
    for r in reasons:
        print("  - " + r)
    if args.emit_withheld:
        here = os.path.dirname(os.path.abspath(__file__))
        sys.path.insert(0, here)
        try:
            import emit_withheld as ew
            rc = ew.cmd_emit(args.run_dir,
                             args.run_date or os.path.basename(
                                 os.path.abspath(args.run_dir)),
                             "report.html", None,
                             ledger_path=args.ledger)
            print("emit_withheld exit: %s (0 = WITHHELD page emitted; "
                  "2 = no gate failure found in checklist)" % rc)
            if rc in (1, 2):
                # Fix-round M3: the gate says WITHHELD but the checklist
                # carries no failing items (missing/corrupt checklist, or
                # all-PASS items with a null validator exit). Emit a
                # generic WITHHELD page from the gate's own reasons so
                # the delivery step still has a page to send.
                rc2 = ew.cmd_emit_generic(
                    args.run_dir,
                    args.run_date or os.path.basename(
                        os.path.abspath(args.run_dir)),
                    "report.html", reasons, ledger_path=args.ledger)
                print("generic WITHHELD emit exit: %s (0 = page emitted)"
                      % rc2)
        except Exception as exc:  # noqa: BLE001 - gate must still exit 3
            print("WARNING: could not emit WITHHELD page: %s: %s"
                  % (type(exc).__name__, exc), file=sys.stderr)
    return 3


if __name__ == "__main__":
    raise SystemExit(main())
