"""Issue 1 serial slot gate judge, coordinator proof tool.

This tool judges evidence, it does not create it. The slot lane runs
each gate for real and records the result in one evidence record.
This judge checks that record in the bound gate order and stops at
the first red gate, so a later pass can never cover an earlier
failure. A go verdict means the recorded evidence is complete and
in order. It never merges, pushes, books, delivers, generates a
board, changes a job, or lifts the halt. Those stay with the slot
lane and with Peter.

Bound order, lane 2476: exact head and base tree, scanner active
zero, manifest recount by name, health bound in advance, targeted
tests below load1 8, exact suite sole heavy with two workers in an
isolated exact head checkout, merge, push, origin readback, live
sync drift zero, held reflection codes zero.

Fail closed: missing, malformed, unknown, or duplicate evidence
refuses. Booleans never count as numbers, counts must be whole
numbers, and not-a-number or infinite values refuse. The evidence
file is capped at one megabyte, read with that bound, and never
written.
"""

import json
import math
import sys

EXPECTED_HEAD = "18be08a80d2205b5051b6c866c6e3e7eeb613374"
EXPECTED_BASE_TREE = "a0076e7f"
EXPECTED_MANIFEST_UNION = 393
EXPECTED_MANIFEST_ADDED = ["oracle_native_slips.py"]
MAX_EVIDENCE_BYTES = 1024 * 1024

GATE_ORDER = [
    "exact_head",
    "scanner",
    "manifest",
    "health",
    "targeted",
    "exact_suite",
    "merge",
    "push",
    "origin_readback",
    "live_sync",
    "held_reflection",
]

TOP_KEYS = {"head", "base_tree", "codes", "gates"}

SEVERITIES = {"critical", "high", "medium", "low"}

GATE_KEYS = {
    "scanner": {"status", "dirty", "active_findings"},
    "manifest": {"status", "union", "added", "removed"},
    "health": {"status", "bound_in_advance", "drift"},
    "targeted": {"status", "load1_before", "tests", "failures"},
    "exact_suite": {"status", "workers", "isolated_checkout", "sole_heavy",
                    "tests", "failures", "errors"},
    "merge": {"status"},
    "push": {"status"},
    "origin_readback": {"status", "readback_head"},
    "live_sync": {"status", "drift"},
    "held_reflection": {"status", "codes", "three_odds", "enhanced",
                        "free_trial_reveals"},
}


def _is_number(value):
    if type(value) is int:
        return True
    return type(value) is float and math.isfinite(value)


def _is_count(value):
    return type(value) is int


def _is_zero(value):
    return type(value) is int and value == 0


def _safe_key(key):
    text = key if isinstance(key, str) else repr(key)
    if text and all(ch.isalnum() or ch in "_.-" for ch in text):
        return text
    return json.dumps(text, ensure_ascii=True)


def _safe_keys(keys):
    return ", ".join(_safe_key(key) for key in keys)


def _one_line(text):
    return "".join(ch if ch.isprintable() else "?" for ch in text)


def _gate_failures(name, gate):
    """Return the list of reasons one gate record is red."""
    if not isinstance(gate, dict):
        return ["gate record is not an object"]
    if gate.get("status") != "pass":
        return ["status is not pass"]
    reasons = []
    unknown = sorted(set(gate) - GATE_KEYS[name], key=repr)
    if unknown:
        reasons.append("unknown keys " + _safe_keys(unknown))
    if name == "scanner":
        active = gate.get("active_findings")
        if not isinstance(active, dict) or set(active) != SEVERITIES:
            reasons.append("active findings severities are not exactly critical, high, medium, low")
        elif any(not _is_zero(v) for v in active.values()):
            reasons.append("active findings are not zero at every severity")
        if gate.get("dirty") is not False:
            reasons.append("scanner tree was not clean")
    elif name == "manifest":
        if not _is_count(gate.get("union")) or gate.get("union") != EXPECTED_MANIFEST_UNION:
            reasons.append("manifest union is not 393")
        if gate.get("added") != EXPECTED_MANIFEST_ADDED:
            reasons.append("manifest added names are not exactly oracle_native_slips.py")
        if gate.get("removed") != []:
            reasons.append("manifest removed names are not empty")
    elif name == "health":
        if gate.get("bound_in_advance") is not True:
            reasons.append("health command was not bound in advance")
        if not _is_zero(gate.get("drift")):
            reasons.append("health drift is not zero")
    elif name == "targeted":
        load = gate.get("load1_before")
        if not _is_number(load) or load < 0 or load >= 8:
            reasons.append("targeted tests did not start below load1 8")
        if not _is_count(gate.get("tests")) or gate["tests"] <= 0:
            reasons.append("targeted test count is missing")
        if not _is_zero(gate.get("failures")):
            reasons.append("targeted failures are not zero")
    elif name == "exact_suite":
        if not _is_count(gate.get("workers")) or gate.get("workers") != 2:
            reasons.append("exact suite workers are not two")
        if gate.get("isolated_checkout") is not True:
            reasons.append("exact suite did not run in an isolated checkout")
        if gate.get("sole_heavy") is not True:
            reasons.append("exact suite was not the sole heavy work")
        if not _is_zero(gate.get("failures")) or not _is_zero(gate.get("errors")):
            reasons.append("exact suite failures or errors are not zero")
        if not _is_count(gate.get("tests")) or gate["tests"] < 3000:
            reasons.append("exact suite test count is below 3000")
    elif name == "origin_readback":
        if gate.get("readback_head") != EXPECTED_HEAD:
            reasons.append("origin readback head is not the exact Issue 1 head")
    elif name == "live_sync":
        if not _is_zero(gate.get("drift")):
            reasons.append("live sync drift is not zero")
    elif name == "held_reflection":
        if not _is_zero(gate.get("codes")):
            reasons.append("held reflection codes are not zero")
        if gate.get("three_odds") not in ("filled", "honestly_short"):
            reasons.append("held 3 odds state is not filled or honestly short")
        if gate.get("enhanced") not in ("different", "empty_identical"):
            reasons.append("held Enhanced state is not different or empty identical")
        if gate.get("free_trial_reveals") != 1 or type(gate.get("free_trial_reveals")) is not int:
            reasons.append("held Free Trial reveal count is not exactly one")
    return reasons


def judge(evidence):
    """Judge one evidence record. Return (verdict, lines).

    Verdict is GO only when every gate passes in bound order.
    Otherwise the verdict is STOP and the lines name the first red
    gate. Gates after the first red gate are not judged.
    """
    if not isinstance(evidence, dict):
        return "STOP", ["STOP evidence: record is not an object"]
    unknown = sorted(set(evidence) - TOP_KEYS, key=repr)
    if unknown:
        return "STOP", ["STOP evidence: unknown keys " + _safe_keys(unknown)]
    if evidence.get("head") != EXPECTED_HEAD:
        return "STOP", ["STOP exact_head: head is not the exact Issue 1 head"]
    if evidence.get("base_tree") != EXPECTED_BASE_TREE:
        return "STOP", ["STOP exact_head: base tree is not the reliance merge tree"]
    if not _is_zero(evidence.get("codes")):
        return "STOP", ["STOP codes: booking codes are not zero"]
    gates = evidence.get("gates")
    if not isinstance(gates, dict):
        return "STOP", ["STOP evidence: gates record is missing"]
    unknown_gates = sorted(set(gates) - set(GATE_ORDER[1:]), key=repr)
    if unknown_gates:
        return "STOP", ["STOP evidence: unknown gates " + _safe_keys(unknown_gates)]
    lines = ["PASS exact_head"]
    for name in GATE_ORDER[1:]:
        if name not in gates:
            lines.append("STOP " + name + ": gate evidence is missing")
            return "STOP", lines
        reasons = _gate_failures(name, gates[name])
        if reasons:
            lines.append("STOP " + name + ": " + "; ".join(reasons))
            return "STOP", lines
        lines.append("PASS " + name)
    lines.append("GO issue1 slot evidence complete, halt still stands until Peter lifts it")
    return "GO", lines


def _no_duplicates(pairs):
    record = {}
    for key, value in pairs:
        if key in record:
            raise ValueError("duplicate key " + _safe_key(key))
        record[key] = value
    return record


def _refuse_constant(spelling):
    raise ValueError("non-finite number " + spelling + " is not lawful evidence")


def load_evidence(path):
    with open(path, "rb") as handle:
        raw = handle.read(MAX_EVIDENCE_BYTES + 1)
    if len(raw) > MAX_EVIDENCE_BYTES:
        raise ValueError("evidence file is over one megabyte")
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_no_duplicates,
                          parse_constant=_refuse_constant)
    except RecursionError:
        raise ValueError("evidence nesting is too deep") from None


def main(argv):
    if len(argv) != 2:
        print("usage: issue1_slot_gate.py <evidence.json>")
        return 2
    try:
        evidence = load_evidence(argv[1])
    except (OSError, ValueError, UnicodeDecodeError, RecursionError) as error:
        print("STOP evidence: " + _one_line(str(error)))
        return 2
    verdict, lines = judge(evidence)
    for line in lines:
        print(line)
    return 0 if verdict == "GO" else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
