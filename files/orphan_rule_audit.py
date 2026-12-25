#!/usr/bin/env python3
"""Orphan rule audit: every enforced rule needs a named source.

Solution S4, 25 Dec 2026 WAT. Parallel lanes invented rules that no
directive gave: a league base rate fence, an audit label fencing
signed Arbiter finals, a maximum legs per league cap, a captcha stop
rule, a provisional funnel census gate. Each looked sensible in its
lane. None traced to Peter's words.

This audit scans a diff, or named code surfaces, for rule bearing
lines: caps, filters, demotions, watchlist moves, gates, fences,
thresholds and exclusion reasons. A rule bearing line passes only
when a nearby annotation maps it to a directive registry row that is
a Peter directive or a Peter decision:

    # rule-map: D05 effect=finality
    # rule-map: D09 effect=rank

A named lane choice may explain ranking, logging, printing or
labelling. It never authorises an enforced rule. Provisional rows,
unknown identifiers and unmapped lines block merge and print as a
Peter decision packet: keep, narrow, or remove, or map the rule to a
registry row carrying Peter's exact words.

A line that is not a rule at all may say so, with a reason a reviewer
can check. It is listed in the packet, never silently dropped:

    # rule-map: none-not-a-rule effect=log reason=counts printed rows

Decision log schema, validated by --decision-log: every entry has
id, kind, date_wat and scope. Peter entries carry exact_words. Lane
choices carry owner and review date and must not claim rule
authority. superseded_by and supersedes must name known entries and
must not cycle.

Usage:
    python3 orphan_rule_audit.py --registry registry.json \
        [--diff change.diff] [--path files/slip_builder.py ...] \
        [--decision-log decisions.json] [--json] [--fail-on-warn]

Exit 0 no block, 1 block found, 2 usage error.
"""
import argparse
import json
import os
import re
import sys

RULE_WORDS = re.compile(
    r"(league_below_floor|below_floor|not_supported|watchlist|demot\w*"
    r"|fence|gate|cap|capped|ceiling|floor|threshold|exclud\w*"
    r"|maximum|max_\w+|limit|stop_rule|provisional|filter)",
    re.IGNORECASE)
ENFORCING = re.compile(
    r"(=|<=|>=|<|>|return|raise|assert|continue|break|append|add\(|discard"
    r"|remove\(|block|withhold|skip|reject|refuse|drop|empty)",
    re.IGNORECASE)
STRING_LITERAL = re.compile(r"""(['"])(?:(?!\1).){2,}\1""")
ANNOTATION = re.compile(
    r"rule-map:\s*([A-Za-z0-9_,\- ]+?)(?:\s+effect=(\w+))?"
    r"(?:\s+reason=(\S.*?))?\s*$")
ENFORCED_EFFECTS = {
    "exclude", "cap", "gate", "fence", "demote", "watchlist",
    "filter", "threshold", "stop", "finality", "block", "withhold",
}
PETER_KINDS = {"peter_directive", "peter_decision"}
KNOWN_KINDS = PETER_KINDS | {"lane_choice", "provisional"}


def load_registry(data):
    """Registry entries by id, from registry or matrix json shape."""
    entries = {}
    rows = []
    if isinstance(data, dict):
        rows = data.get("entries") or data.get("rows") or []
    elif isinstance(data, list):
        rows = data
    for row in rows:
        if not isinstance(row, dict) or not row.get("id"):
            continue
        kind = row.get("kind") or "peter_directive"
        entries[row["id"]] = dict(row, kind=kind)
    return entries


def validate_decision_log(data):
    """Schema errors for a decision log. Empty list means valid."""
    errors = []
    entries = data.get("entries") if isinstance(data, dict) else data
    if not isinstance(entries, list):
        return ["decision log must be a list or an object with entries"]
    by_id = {}
    for entry in entries:
        if not isinstance(entry, dict) or not entry.get("id"):
            errors.append("entry without id: %r" % (entry,))
            continue
        if entry["id"] in by_id:
            errors.append("%s: duplicate id" % entry["id"])
        by_id[entry["id"]] = entry
    for entry in entries:
        if not isinstance(entry, dict) or not entry.get("id"):
            continue
        eid, kind = entry["id"], entry.get("kind")
        if kind not in KNOWN_KINDS:
            errors.append("%s: kind %r is not one of %s"
                          % (eid, kind, sorted(KNOWN_KINDS)))
        for field in ("date_wat", "scope"):
            if not str(entry.get(field) or "").strip():
                errors.append("%s: missing %s" % (eid, field))
        if kind in PETER_KINDS and not str(
                entry.get("exact_words") or "").strip():
            errors.append(
                "%s: Peter entry without exact_words; a summary "
                "never substitutes" % eid)
        if kind == "lane_choice":
            if entry.get("authorises_rule"):
                errors.append(
                    "%s: lane choice claims rule authority; lane "
                    "choices never become rules silently" % eid)
            for field in ("owner", "review_date"):
                if not str(entry.get(field) or "").strip():
                    errors.append("%s: lane choice missing %s"
                                  % (eid, field))
        for field in ("superseded_by", "supersedes"):
            target = entry.get(field)
            if target and target not in by_id:
                errors.append("%s: %s names unknown entry %r"
                              % (eid, field, target))
    for entry in by_id.values():
        seen, cur = set(), entry
        while cur.get("superseded_by"):
            nxt = cur["superseded_by"]
            if nxt in seen:
                errors.append("%s: superseded chain cycles at %s"
                              % (entry["id"], nxt))
                break
            seen.add(nxt)
            cur = by_id.get(nxt) or {}
    return errors


def _annotation(lines, index):
    """Nearest rule-map annotation on this line or three lines above."""
    for back in range(index, max(-1, index - 4), -1):
        match = ANNOTATION.search(lines[back])
        if match:
            ids = [part.strip() for part in match.group(1).split(",")
                   if part.strip()]
            return ids, (match.group(2) or "").lower(), match.group(3)
    return None, "", None


def _is_rule_line(line):
    stripped = line.strip()
    if stripped.startswith(("#", "import ", "from ")):
        return False
    if re.search(r"=\s*None\s*(#.*)?$", stripped):
        return False
    if not RULE_WORDS.search(line):
        return False
    if "rule-map:" in line and not RULE_WORDS.search(
            line.split("rule-map:")[0]):
        return False
    return bool(ENFORCING.search(line) or STRING_LITERAL.search(line))


def _judge(path, number, line, lines, index, registry):
    ids, effect, reason = _annotation(lines, index)
    base = {"path": path, "line": number, "text": line.strip()[:200],
            "effect": effect or None, "mapped_to": ids or []}
    if ids is None:
        code = ("provisional_unmapped" if "provisional" in line.lower()
                else "unmapped_rule")
        return dict(base, verdict="block", code=code, message=(
            "rule bearing line maps to no registry row; Peter "
            "decision needed: keep, narrow, or remove, or map it to "
            "a registry row carrying his exact words"))
    if ids == ["none-not-a-rule"]:
        if not reason:
            return dict(base, verdict="block", code="unmapped_rule",
                        message="none-not-a-rule without a checkable "
                                "reason")
        return dict(base, verdict="warn", code="declared_not_a_rule",
                    message="declared not a rule: %s" % reason)
    for rid in ids:
        entry = registry.get(rid)
        if entry is None:
            return dict(base, verdict="block", code="unknown_registry_id",
                        message="maps to %s, which no registry row "
                                "defines" % rid)
        if entry["kind"] == "provisional":
            return dict(base, verdict="block", code="provisional_rule",
                        message="maps to %s, a provisional row; a "
                                "provisional value is not a Peter "
                                "approved gate" % rid)
        if entry["kind"] == "lane_choice":
            if effect in ENFORCED_EFFECTS or not effect:
                return dict(base, verdict="block",
                            code="lane_choice_enforced",
                            message="lane choice %s cannot authorise "
                                    "an enforced rule (effect %s); "
                                    "Peter decision needed"
                                    % (rid, effect or "unstated"))
            return dict(base, verdict="warn", code="lane_choice_nonrule",
                        message="lane choice %s explains %s only, "
                                "never a rule" % (rid, effect))
        if entry["kind"] not in PETER_KINDS:
            return dict(base, verdict="block", code="unknown_registry_id",
                        message="registry row %s has kind %r"
                                % (rid, entry["kind"]))
    return dict(base, verdict="pass", code="mapped_to_peter_row",
                message="mapped to %s" % ", ".join(ids))


def scan_lines(path, lines, registry, numbers=None):
    findings = []
    for index, line in enumerate(lines):
        if _is_rule_line(line):
            number = numbers[index] if numbers else index + 1
            findings.append(_judge(path, number, line, lines, index,
                                   registry))
    return findings


def scan_text(path, text, registry):
    return scan_lines(path, text.splitlines(), registry)


def scan_diff(diff_text, registry, include_tests=False):
    """Rule bearing added lines only, with diff context for mapping."""
    findings, path, number = [], None, 0
    context, numbers = [], []
    for raw in diff_text.splitlines():
        if raw.startswith("+++ "):
            path = raw[4:].strip()
            if path.startswith("b/"):
                path = path[2:]
            context, numbers = [], []
            continue
        if raw.startswith("@@"):
            match = re.search(r"\+(\d+)", raw)
            number = int(match.group(1)) if match else 0
            context, numbers = [], []
            continue
        if path is None or raw.startswith(("---", "diff ", "index ")):
            continue
        if _skip_path(path, include_tests):
            continue
        if raw.startswith("+"):
            context.append(raw[1:])
            numbers.append(number)
            if _is_rule_line(raw[1:]):
                findings.append(_judge(path, number, raw[1:], context,
                                       len(context) - 1, registry))
            number += 1
        elif raw.startswith("-"):
            continue
        else:
            context.append(raw[1:] if raw.startswith(" ") else raw)
            numbers.append(number)
            number += 1
    return findings


def _skip_path(path, include_tests):
    name = os.path.basename(path or "")
    if name == "orphan_rule_audit.py":
        return True
    if include_tests:
        return False
    return "/tests/" in (path or "") or name.startswith("test_")


def audit(registry, diff_text=None, paths=(), include_tests=False):
    findings = []
    if diff_text is not None:
        findings.extend(scan_diff(diff_text, registry, include_tests))
    for path in paths:
        if _skip_path(path, include_tests):
            continue
        with open(path, encoding="utf-8", errors="replace") as handle:
            findings.extend(scan_text(path, handle.read(), registry))
    blocks = [f for f in findings if f["verdict"] == "block"]
    warns = [f for f in findings if f["verdict"] == "warn"]
    return {"verdict": "block" if blocks else "pass",
            "blocks": blocks, "warns": warns,
            "passes": [f for f in findings if f["verdict"] == "pass"]}


def render_packet(result):
    lines = ["Orphan rule audit: %s, %d block, %d warn, %d mapped pass"
             % (result["verdict"], len(result["blocks"]),
                len(result["warns"]), len(result["passes"]))]
    for finding in result["blocks"] + result["warns"]:
        lines.append("%s %s:%d [%s] %s" % (
            finding["verdict"].upper(), finding["path"],
            finding["line"], finding["code"], finding["message"]))
        lines.append("    %s" % finding["text"])
    if result["blocks"]:
        lines.append(
            "Merge blocked. Each block needs a Peter decision "
            "(keep, narrow, or remove) recorded with exact words, "
            "date and scope, or removal of the rule. A lane choice "
            "cannot clear a block.")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry")
    parser.add_argument("--diff")
    parser.add_argument("--path", action="append", default=[])
    parser.add_argument("--decision-log")
    parser.add_argument("--include-tests", action="store_true")
    parser.add_argument("--fail-on-warn", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    registry = {}
    if args.registry:
        with open(args.registry, encoding="utf-8") as handle:
            registry = load_registry(json.load(handle))
    errors = []
    if args.decision_log:
        with open(args.decision_log, encoding="utf-8") as handle:
            errors = validate_decision_log(json.load(handle))
    diff_text = None
    if args.diff:
        with open(args.diff, encoding="utf-8",
                  errors="replace") as handle:
            diff_text = handle.read()
    if diff_text is None and not args.path and not args.decision_log:
        parser.error("give --diff, --path, or --decision-log")
    result = audit(registry, diff_text, args.path, args.include_tests)
    result["decision_log_errors"] = errors
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        print(render_packet(result))
        for error in errors:
            print("BLOCK decision-log: %s" % error)
    if result["blocks"] or errors:
        return 1
    if args.fail_on_warn and result["warns"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
