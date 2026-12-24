#!/usr/bin/env python3
"""Directive-to-live trace gate (Slice C, 15 Dec 2026 WAT).

The failure this gate exists to stop: a directive is recorded, code
is written, a box is ticked, and the shipped board still does not do
it. Recorded is not built, built is not merged, merged is not live.

Rule: a directive counts as live only when a shipped artefact proves
it. The register (directive_trace_register.json) names each
directive, its status, and the artefact checks that prove it.
Code references may be recorded for humans, but they are never
evidence: check kinds that inspect source code, grep for a string,
or read a tick are forbidden and FAIL the gate.

Statuses:
- live: every artefact check must pass on the supplied artefacts.
  A missing artefact or a failed check is a FAIL.
- shadow or pending: checks are evaluated when artefacts are
  supplied; failure or absence is a WARN, never a silent pass.
- retired: not evaluated; the register keeps the record.

Artefacts are the shipped outputs a caller supplies by name, for
example slips (slips.json), pool (the eligible priority pool),
board (verdicts.json), or a scan report file. This gate reads no
source file and no register tick as proof.

Usage:
    python3 directive_trace_gate.py [--register register.json]
        [--slips slips.json] [--pool pool.json]
        [--artefact name=path ...] [--json] [--fail-on-warn]

Exit 0 pass or warn, 1 FAIL (or warn with --fail-on-warn), 2 usage.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import slip_league_audit as sla  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_REGISTER = os.path.join(HERE, "directive_trace_register.json")

# Check kinds that prove nothing about the shipped artefact. Naming
# one in the register is itself a FAIL, so the tick path cannot be
# reintroduced quietly.
FORBIDDEN_KINDS = {
    "code_contains", "code_presence", "grep", "source_contains",
    "file_contains", "tick", "checkbox", "register_entry",
    "merged", "pr_merged", "commit_exists",
}

KNOWN_KINDS = {
    "artefact_present", "text_contains", "json_path_equals",
    "json_path_exists", "json_path_sha256",
    "artefact_count_at_least", "slip_leg_stamp",
    "slip_priority_audit", "slip_max_legs", "no_under_legs",
    "board_verdicts_sound",
}


def _finding(severity, code, directive_id, message):
    return {"severity": severity, "code": code,
            "directive": directive_id, "message": message}


def _dotted(data, path):
    cur = data
    for part in str(path or "").split("."):
        if not part:
            continue
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() \
                and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return None, False
    return cur, True


def _under_leg(leg):
    # Slice G (16 Dec 2026): Under_2.5 and under-1.5 are Under too;
    # a word boundary after "under" missed both forms.
    # Adversarial review (16 Dec 2026): outcome alone missed the
    # market-carried forms R17 catches, so a Both Halves Under Yes
    # or GG/NG No leg passed this gate while failing the board.
    market = str(leg.get("market") or leg.get("market_name")
                 or "").strip().lower()
    outcome = str(leg.get("outcome")
                  or leg.get("selection_desc") or "").strip().lower()
    if re.match(r"under(?![a-z])", outcome):
        return True
    if "or under" in market and not (
            "over or under" in market
            and outcome.startswith("over")):
        return True
    if "both halves under" in market and outcome == "yes":
        return True
    if "both halves over" in market and outcome == "no":
        return True
    if any(m in market for m in ("gg/ng", "btts", "both teams")):
        compact = outcome.replace(" ", "")
        if compact == "no" or compact.endswith("&no"):
            return True
    if "to score in both halves" in market and outcome == "no":
        return True
    if "to win either half" in market and outcome == "no":
        return True
    if "under" in outcome and any(
            m in market for m in ("total", "over/under", "o/u")):
        return True
    return False


def _run_check(check, artefacts):
    """(ok, message) for one artefact check."""
    kind = check.get("kind")
    name = check.get("artefact")
    if name not in artefacts or artefacts[name] is None:
        return None, "artefact %r not supplied" % name
    data = artefacts[name]
    if kind == "artefact_present":
        return bool(data), "artefact %r present and non-empty" % name
    if kind == "text_contains":
        text = data if isinstance(data, str) else json.dumps(data)
        needle = str(check.get("contains") or "")
        if not needle.strip():
            return False, "text_contains with an empty needle " \
                "proves nothing"
        return needle in text, "artefact %r contains %r" % (name, needle)
    if kind == "json_path_exists":
        if not str(check.get("path") or "").strip("."):
            return False, "json_path_exists with an empty path " \
                "proves nothing"
        _val, found = _dotted(data, check.get("path"))
        return found, "path %r exists in %r" % (check.get("path"), name)
    if kind == "json_path_sha256":
        if not str(check.get("path") or "").strip("."):
            return False, "json_path_sha256 with an empty path " \
                "proves nothing"
        val, found = _dotted(data, check.get("path"))
        ok = bool(found and isinstance(val, str)
                  and re.fullmatch(r"[0-9a-f]{64}", val))
        return ok, "path %r holds a sha256 (found %r)" % (
            check.get("path"), val)
    if kind == "json_path_equals":
        if not str(check.get("path") or "").strip("."):
            return False, "json_path_equals with an empty path " \
                "proves nothing"
        if "equals" not in check:
            return False, "json_path_equals without an equals " \
                "value proves nothing"
        val, found = _dotted(data, check.get("path"))
        return (found and val == check.get("equals")
                and type(val) is type(check.get("equals")),
                "path %r equals %r (found %r)"
                % (check.get("path"), check.get("equals"), val))
    if kind == "artefact_count_at_least":
        if isinstance(data, dict) and "verdicts" in data \
                and not isinstance(data.get("verdicts"), list):
            return False, "artefact %r verdicts is not a list" % name
        count = len(data) if isinstance(data, (list, dict)) else 0
        if isinstance(data, dict) and isinstance(
                data.get("verdicts"), list):
            count = len(data["verdicts"])
        wanted = check.get("count")
        if isinstance(wanted, bool) or not isinstance(wanted, int):
            wanted = 0
        if wanted <= 0:
            return False, "artefact_count_at_least with count %r " \
                "proves nothing" % (check.get("count"),)
        return count >= wanted, \
            "artefact %r holds %d item(s)" % (name, count)
    if kind == "board_verdicts_sound":
        rows = data.get("verdicts") if isinstance(data, dict) else data
        if not isinstance(rows, list) or not rows:
            return False, "artefact %r holds no verdict rows" % name
        ids = [r.get("eventId") if isinstance(r, dict) else None
               for r in rows]
        if not all(isinstance(i, str) and i for i in ids):
            return False, "artefact %r has a verdict row with no " \
                "eventId" % name
        if len(set(ids)) != len(ids):
            return False, "artefact %r repeats an eventId; one " \
                "fixture analysed twice is not every fixture" % name
        bad = [r.get("verdict") for r in rows
               if r.get("verdict") not in ("SELECTION", "NO_BET")]
        if bad:
            return False, "artefact %r holds verdicts outside " \
                "SELECTION/NO_BET: %r" % (name, bad[:3])
        return True, "artefact %r holds %d unique verdict rows" % (
            name, len(rows))
    if kind in ("slip_leg_stamp", "slip_max_legs", "no_under_legs",
                "slip_priority_audit"):
        # Shipped slips use display names; register checks name
        # category ids. Canonicalise so the check binds to the
        # real artefact instead of silently missing it.
        cats = {sla.canonical_category(name): legs
                for name, legs in sla.slip_categories(data)}
        if kind == "slip_priority_audit":
            pool_name = check.get("pool_artefact") or "pool"
            if pool_name not in artefacts \
                    or artefacts[pool_name] is None:
                return None, "artefact %r not supplied; bypass " \
                    "cannot be judged without the eligible pool" \
                    % pool_name
            pool = artefacts.get(pool_name)
            pool_rows = pool.get("verdicts") if isinstance(
                pool, dict) else pool
            if not isinstance(pool_rows, list) or not pool_rows:
                return False, "pool artefact %r is empty; bypass " \
                    "judged against no pool proves nothing" \
                    % pool_name
            if isinstance(pool, dict) and isinstance(
                    pool.get("verdicts"), list):
                pool = pool["verdicts"]
            report = sla.audit_slips(data, pool=pool)
            ok = report["verdict"] == "PASS" or (
                check.get("allow_warn") and report["verdict"] == "WARN")
            detail = "; ".join(f["message"] for f in report["findings"]
                               if f["severity"] == "FAIL")
            return ok, "slip league audit %s%s" % (
                report["verdict"], (": " + detail) if detail else "")
        wanted = check.get("slips")
        names = wanted if wanted else sorted(cats)
        missing = [n for n in names if n not in cats]
        if missing and wanted:
            return False, "slip(s) %s absent from artefact %r" \
                % (missing, name)
        if not names:
            return False, "no slips in artefact %r; the check " \
                "proves nothing" % name
        legs = [(n, leg) for n in names for leg in cats.get(n, [])
                if isinstance(leg, dict)]
        if kind in ("no_under_legs", "slip_leg_stamp") and not legs:
            return False, "no shipped legs in scope in artefact " \
                "%r; the check proves nothing" % name
        if kind == "slip_max_legs":
            maximum = check.get("max", 50)
            if isinstance(maximum, bool) \
                    or not isinstance(maximum, int):
                maximum = 0
            if maximum <= 0:
                return False, "slip_max_legs with max %r proves " \
                    "nothing" % (check.get("max"),)
            over = [n for n in names
                    if len(cats.get(n, [])) > maximum]
            return not over, "slips over %s legs: %s" \
                % (check.get("max"), over)
        if kind == "no_under_legs":
            bad = ["%s/%s" % (n, leg.get("eventId"))
                   for n, leg in legs if _under_leg(leg)]
            return not bad, "Under legs shipped: %s" % bad
        # slip_leg_stamp
        bad = ["%s/%s" % (n, leg.get("eventId")) for n, leg in legs
               if not (isinstance(leg.get("goals_rich"), dict)
                       and leg["goals_rich"].get("priority_class")
                       is not None
                       and leg["goals_rich"].get("priority_reason"))]
        return not bad, "legs without a goals_rich stamp: %s" % bad
    return False, "unknown check kind %r" % kind


def trace(register, artefacts=None):
    """Evaluate every directive in the register against artefacts.
    Returns {verdict, directives, findings}."""
    artefacts = artefacts or {}
    findings = []
    results = {}
    directives = (register or {}).get("directives")
    # Slice G (16 Dec 2026): the register itself is validated. An
    # empty register passed vacuously, a duplicate id hid a result,
    # and a mistyped status downgraded a live FAIL to a WARN.
    if not isinstance(directives, list) or not directives:
        findings.append(_finding(
            "FAIL", "empty_register", "?",
            "register names no directives; an empty register "
            "proves nothing"))
        return {"verdict": "FAIL", "directives": {},
                "findings": findings}
    seen_ids = set()
    for entry in directives:
        if not isinstance(entry, dict):
            findings.append(_finding(
                "FAIL", "bad_register_entry", "?",
                "register entry %r is not an object" % (entry,)))
            continue
        # Adversarial review (16 Dec 2026): a missing id read as
        # "?", a missing status defaulted to pending (a WARN), a
        # missing directive text and malformed checks crashed or
        # passed. Every field the register promises is required.
        did = entry.get("id")
        if not isinstance(did, str) or not did.strip():
            findings.append(_finding(
                "FAIL", "bad_register_entry", "?",
                "register entry %r names no directive id"
                % (entry,)))
            continue
        if not str(entry.get("directive") or "").strip():
            findings.append(_finding(
                "FAIL", "bad_register_entry", did,
                "%s names no directive text" % did))
            results[did] = {"status": str(
                entry.get("status") or "?"), "verdict": "FAIL"}
            continue
        if did in seen_ids:
            findings.append(_finding(
                "FAIL", "duplicate_directive_id", did,
                "%s appears more than once in the register" % did))
        seen_ids.add(did)
        status = str(entry.get("status") or "").strip().lower()
        if status not in ("live", "shadow", "pending", "retired"):
            findings.append(_finding(
                "FAIL", "unknown_status", did,
                "%s has unknown status %r; a mistyped status must "
                "not downgrade a live directive to a warning"
                % (did, entry.get("status"))))
            results[did] = {"status": status, "verdict": "FAIL"}
            continue
        checks = entry.get("artefact_checks")
        if checks is None:
            checks = []
        if not isinstance(checks, list) or any(
                not isinstance(c, dict)
                or (c.get("kind") not in FORBIDDEN_KINDS
                    and not str(c.get("artefact") or "").strip())
                for c in checks):
            findings.append(_finding(
                "FAIL", "bad_register_entry", did,
                "%s artefact_checks must be a list of checks "
                "each naming an artefact" % did))
            results[did] = {"status": status, "verdict": "FAIL"}
            continue
        if status == "retired":
            results[did] = {"status": status, "verdict": "SKIPPED"}
            continue
        severity = "FAIL" if status == "live" else "WARN"
        if not checks:
            findings.append(_finding(
                severity, "no_artefact_check", did,
                "%s is %s but names no artefact check; a register "
                "entry, a tick, or code presence cannot prove it "
                "live" % (did, status)))
            results[did] = {"status": status, "verdict": severity}
            continue
        verdict = "PASS"
        for check in checks:
            kind = check.get("kind")
            if kind in FORBIDDEN_KINDS:
                findings.append(_finding(
                    "FAIL", "forbidden_check_kind", did,
                    "%s uses forbidden check kind %r; proof must "
                    "come from a shipped artefact, never from code "
                    "presence or a tick" % (did, kind)))
                verdict = "FAIL"
                continue
            if kind not in KNOWN_KINDS:
                findings.append(_finding(
                    "FAIL", "unknown_check_kind", did,
                    "%s uses unknown check kind %r" % (did, kind)))
                verdict = "FAIL"
                continue
            ok, message = _run_check(check, artefacts)
            if ok is None:
                findings.append(_finding(
                    severity, "artefact_missing", did,
                    "%s: %s; a %s directive without its shipped "
                    "artefact is not proven live"
                    % (did, message, status)))
                verdict = severity if verdict != "FAIL" else verdict
            elif not ok:
                findings.append(_finding(
                    severity, "artefact_check_failed", did,
                    "%s: %s check failed: %s" % (did, kind, message)))
                verdict = severity if verdict != "FAIL" else verdict
        results[did] = {"status": status, "verdict": verdict}
    if any(f["severity"] == "FAIL" for f in findings):
        verdict = "FAIL"
    elif findings:
        verdict = "WARN"
    else:
        verdict = "PASS"
    return {"verdict": verdict, "directives": results,
            "findings": findings}


def _load_artefact(path):
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    try:
        return json.loads(text)
    except ValueError:
        return text


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    register_path = DEFAULT_REGISTER
    artefacts = {}
    as_json = "--json" in argv
    fail_on_warn = "--fail-on-warn" in argv
    argv = [a for a in argv if a not in ("--json", "--fail-on-warn")]
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--register" and i + 1 < len(argv):
            register_path = argv[i + 1]
            i += 2
        elif arg in ("--slips", "--pool", "--board") and i + 1 < len(argv):
            artefacts[arg[2:]] = _load_artefact(argv[i + 1])
            i += 2
        elif arg == "--artefact" and i + 1 < len(argv) \
                and "=" in argv[i + 1]:
            name, path = argv[i + 1].split("=", 1)
            artefacts[name] = _load_artefact(path)
            i += 2
        else:
            print("directive_trace_gate: unknown option %s" % arg)
            return 2
    with open(register_path, encoding="utf-8") as fh:
        register = json.load(fh)
    report = trace(register, artefacts)
    if as_json:
        print(json.dumps(report, indent=1, sort_keys=True))
    else:
        for did, row in sorted(report["directives"].items()):
            print("%s [%s]: %s" % (did, row["status"], row["verdict"]))
        for f in report["findings"]:
            print("  %s %s %s" % (f["severity"], f["code"], f["message"]))
        print("RESULT: %s" % report["verdict"])
    if report["verdict"] == "FAIL":
        return 1
    if report["verdict"] == "WARN" and fail_on_warn:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
